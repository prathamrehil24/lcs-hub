"""
Pipeline Orchestrator Module

Orchestrates the complete XML v1.0 to v2.0 conversion pipeline using LangGraph.

This module coordinates all 6 stages:
1. Parse - XML v1.0 parsing
2. Normalize - Create Canonical Intermediate (CI) tree  
3. Classify - AI-powered element classification
4. Transform - Build XML v2.0 structure
5. Enrich - AI-powered content enhancement (optional)
6. Validate - XSD and Schematron validation

Author: ICC XML Conversion System
"""

import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, TypedDict, Union
from uuid import uuid4

from langgraph.graph import StateGraph, END
from lxml import etree

from ..models import (
    CINode,
    ConversionJob,
    ConversionMetrics,
    ConversionStatus,
    PipelineStage,
    StageResult,
    ValidationReport,
)
from .parser import XMLParser, XMLParserError
from .normalizer import XMLNormalizer, NormalizerError
from .classifier import AIClassifier, ClassifierError
from .transformer import XMLTransformer, TransformerError
from .enricher import XMLEnricher, EnricherError
from .validator import XMLValidator, ValidatorError
from ..core.config import get_settings
from ..utils.cost_tracker import track_conversion_cost
from ..utils.classification_cache import get_classification_cache
from ..utils.structure_validator import check_classified_tree, StructureCheckResult, repair_structure

logger = logging.getLogger(__name__)


class PipelineState(TypedDict, total=False):
    """
    State container for pipeline execution.
    
    This state is passed between nodes in the LangGraph and tracks
    all intermediate results and progress.
    """
    # Input
    job_id: str
    input_path: Optional[str]
    input_xml: Optional[str]
    output_path: Optional[str]
    
    # Stage results
    parsed_tree: Optional[etree._ElementTree]
    ci_tree: Optional[CINode]
    classified_tree: Optional[CINode]
    transformed_element: Optional[etree._Element]
    validation_report: Optional[ValidationReport]
    
    # Metadata
    metadata: Dict[str, Any]
    
    # Progress tracking
    current_stage: str  # Use string instead of PipelineStage for flexibility
    progress_percent: int
    status: ConversionStatus
    error: Optional[str]
    
    # Statistics
    stats: Dict[str, Any]
    cost_report: Optional[Dict[str, Any]]  # Token usage and cost tracking
    
    # Cache control
    use_cache: bool  # Whether to use cached classification
    cache_key: Optional[str]  # Cache key for classification
    
    # Conversion job
    job: Optional[ConversionJob]


class OrchestratorError(Exception):
    """Base exception for orchestrator errors."""
    pass


class ConversionOrchestrator:
    """
    Pipeline orchestrator using LangGraph.
    
    Coordinates all stages of the XML conversion pipeline with
    state management, error handling, and progress tracking.
    
    Example:
        >>> orchestrator = ConversionOrchestrator()
        >>> result = await orchestrator.convert_file("input.xml", "output.xml")
        >>> if result.status == ConversionStatus.COMPLETED:
        ...     print(f"Conversion successful! {result.progress_percent}% complete")
    """
    
    def __init__(
        self,
        enable_validation: bool = True,
        enable_enrichment: bool = True,
    ):
        """
        Initialize conversion orchestrator.
        
        Args:
            enable_validation: Whether to run validation stage
            enable_enrichment: Whether to run enrichment stage (optional AI enhancement)
        """
        self.settings = get_settings()
        self.enable_validation = enable_validation
        self.enable_enrichment = enable_enrichment
        
        # Initialize pipeline components
        self.parser = XMLParser()
        self.normalizer = XMLNormalizer()
        self.classifier = AIClassifier()
        self.transformer = None  # Will be initialized with source filename in run()
        self.enricher = XMLEnricher() if enable_enrichment else None
        self.validator = XMLValidator() if enable_validation else None
        
        # Build LangGraph
        self.graph = self._build_graph()

        # Progress callback stored on the instance — NOT in LangGraph state,
        # because LangGraph 1.x strips TypedDict keys it doesn't recognise.
        self._progress_callback = None

        # Statistics
        self.stats = {
            "conversions_started": 0,
            "conversions_completed": 0,
            "conversions_failed": 0,
        }
    
    def _build_graph(self) -> StateGraph:
        """
        Build LangGraph state graph for pipeline.
        
        Returns:
            Compiled state graph
        """
        # Create state graph
        workflow = StateGraph(PipelineState)
        
        # Add nodes for each stage
        workflow.add_node("parse", self._parse_stage)
        workflow.add_node("normalize", self._normalize_stage)
        workflow.add_node("classify", self._classify_stage)
        workflow.add_node("transform", self._transform_stage)

        if self.enable_enrichment:
            workflow.add_node("enrich", self._enrich_stage)

        if self.enable_validation:
            workflow.add_node("validate", self._validate_stage)

        # Define edges (pipeline flow)
        workflow.set_entry_point("parse")
        workflow.add_edge("parse", "normalize")
        workflow.add_edge("normalize", "classify")
        workflow.add_edge("classify", "transform")

        # transform → enrich (optional) → validate (optional) → END
        after_transform = "enrich" if self.enable_enrichment else (
            "validate" if self.enable_validation else END
        )
        workflow.add_edge("transform", after_transform)

        if self.enable_enrichment:
            after_enrich = "validate" if self.enable_validation else END
            workflow.add_edge("enrich", after_enrich)

        if self.enable_validation:
            workflow.add_edge("validate", END)
        
        # Compile graph
        return workflow.compile()
    
    async def _fire_progress(
        self,
        state: PipelineState,
        stage: str,
        progress: int,
        detail: str = None,
        *,
        input_tokens: int = None,
        output_tokens: int = None,
        cost_usd: float = None,
    ) -> None:
        """Await the job's progress_callback so DB writes complete before the next stage starts."""
        # Prefer the instance-level callback (survives LangGraph state transitions).
        # Fall back to state dict for backward compat with convert_string callers.
        cb = self._progress_callback or state.get("progress_callback")
        if cb is None:
            return
        try:
            result = cb(
                stage, progress, detail,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost_usd,
            )
            if asyncio.iscoroutine(result):
                await result
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Post-classification structural coherence check
    # ------------------------------------------------------------------

    def _run_structure_check(self, job_id: str, ci_tree: CINode) -> StructureCheckResult:
        """
        Check the classified CI tree for cross-node structural coherence.
        Returns the result dict merged into stats["structure_check"].
        Never raises — issues are warnings/errors in the result, not exceptions.
        """
        # Best-effort auto-repair first — fills in missing legis-section roles
        # so chapters with a clear candidate child no longer fail the check.
        repair_summary = repair_structure(ci_tree)
        if repair_summary.get("legis_section_promotions"):
            logger.info(
                f"[{job_id}] Structure repair: promoted "
                f"{repair_summary['legis_section_promotions']} node(s) to "
                f"role='legis-section' "
                f"(node_ids={repair_summary['promoted_node_ids'][:10]}"
                + ("..." if repair_summary['legis_section_promotions'] > 10 else "")
                + ")"
            )

        result = check_classified_tree(ci_tree)
        # Attach repair info so it surfaces in pipeline stats
        result.repair_summary = repair_summary
        if not result.has_issues:
            logger.info(f"[{job_id}] Structure check passed — no issues found")
        else:
            log = logger.error if result.has_errors else logger.warning
            log(
                f"[{job_id}] Structure check: {result.error_count} error(s), "
                f"{result.warning_count} warning(s)"
            )
            for issue in result.issues:
                logger.warning(
                    f"[{job_id}] [{issue.severity.upper()}] {issue.issue_type}: "
                    f"{issue.description}"
                )
        return result

    # ------------------------------------------------------------------
    # Rule-based pre-classification
    # ------------------------------------------------------------------

    def _rule_classify_nodes(
        self, nodes: list
    ) -> tuple:
        """
        Split nodes into (ai_needed, rule_classified).

        Nodes whose target mapping is fully deterministic (tables, lists,
        images, paragraphs, metadata) are classified by rule so they never
        consume an AI API call.  Only <section> elements and structural
        <div>s with level-determining CSS classes are sent to AI.
        """
        from ..models import NodeType, ListType, TableRole

        _STRUCTURAL_DIV_CLASSES = {
            "chapter", "section", "level1", "level2", "level3",
            "level4", "level5", "appendix", "part", "errata",
            "editorial_changes",
        }

        ai_needed = []
        rule_classified = []

        for node in nodes:
            nt = node.node_type
            tag = node.source_tag.lower()
            classes = set(node.source_classes)

            # ── Tables ──────────────────────────────────────────────────
            if nt == NodeType.TABLE or tag in (
                "table", "tbody", "thead", "tr", "td", "th"
            ):
                if tag == "table":
                    has_number = bool(
                        node.title_info and node.title_info.number
                    )
                    node.table_role = (
                        TableRole.CODE if has_number else TableRole.INFORMAL
                    )
                node.classification_confidence = 1.0
                rule_classified.append(node)
                continue

            # ── Lists ────────────────────────────────────────────────────
            if nt in (NodeType.LIST, NodeType.LIST_ITEM) or tag in (
                "ul", "ol", "li"
            ):
                if tag in ("ul", "li") or nt == NodeType.LIST_ITEM:
                    if "where" in classes or "where-list" in classes:
                        node.list_type = ListType.WHERE
                    else:
                        node.list_type = ListType.DISC
                elif tag == "ol":
                    node.list_type = ListType.CUSTOM
                node.classification_confidence = 1.0
                rule_classified.append(node)
                continue

            # ── Images ──────────────────────────────────────────────────
            if nt == NodeType.IMAGE or tag in ("figure", "img", "figcaption"):
                node.target_element = "image"
                node.classification_confidence = 1.0
                rule_classified.append(node)
                continue

            # ── Metadata / headings ──────────────────────────────────────
            if nt == NodeType.METADATA or tag in (
                "h1", "h2", "h3", "h4", "h5", "h6", "header",
                "title", "link", "nav",
            ):
                node.classification_confidence = 1.0
                rule_classified.append(node)
                continue

            # ── Structural nodes ─────────────────────────────────────────
            if nt == NodeType.STRUCTURAL:
                if tag == "section":
                    # Only sections need AI (level-1 vs level-2 vs appendix…)
                    ai_needed.append(node)
                elif tag == "p":
                    # Paragraphs never change element name
                    node.classification_confidence = 1.0
                    rule_classified.append(node)
                elif tag == "div" and classes & _STRUCTURAL_DIV_CLASSES:
                    # Structural divs that mirror section semantics
                    ai_needed.append(node)
                else:
                    # aside, nav, div without structural class, etc.
                    node.classification_confidence = 1.0
                    rule_classified.append(node)
                continue

            # ── Default: let AI decide ───────────────────────────────────
            ai_needed.append(node)

        return ai_needed, rule_classified

    async def _parse_stage(self, state: PipelineState) -> PipelineState:
        """
        Stage 1: Parse XML v1.0 file.
        
        Args:
            state: Current pipeline state
            
        Returns:
            Updated state with parsed tree
        """
        logger.info(f"[{state['job_id']}] Starting parse stage")

        try:
            state["current_stage"] = "parsing"
            state["progress_percent"] = 10
            await self._fire_progress(state, "parsing", 10)

            # Parse XML
            if state.get("input_path"):
                tree = self.parser.parse(state["input_path"])
            elif state.get("input_xml"):
                tree = self.parser.parse(state["input_xml"])
            else:
                raise OrchestratorError("No input XML provided")

            # Extract metadata
            metadata = self.parser.extract_metadata(tree)

            state["parsed_tree"] = tree
            state["metadata"] = metadata
            state["progress_percent"] = 20
            state["stats"] = {
                **state.get("stats", {}),
                "parser": self.parser.get_statistics(tree),
            }

            await self._fire_progress(state, "parsing", 20)
            logger.info(f"[{state['job_id']}] Parse stage complete")
            return state

        except Exception as e:
            logger.error(f"[{state['job_id']}] Parse stage failed: {e}")
            state["status"] = ConversionStatus.FAILED
            state["error"] = str(e)
            raise

    async def _normalize_stage(self, state: PipelineState) -> PipelineState:
        """
        Stage 2: Normalize to Canonical Intermediate tree.
        
        Args:
            state: Current pipeline state
            
        Returns:
            Updated state with CI tree
        """
        logger.info(f"[{state['job_id']}] Starting normalize stage")

        try:
            state["current_stage"] = "normalizing"
            state["progress_percent"] = 25
            await self._fire_progress(state, "normalizing", 25)

            ci_tree = self.normalizer.normalize(state["parsed_tree"])

            state["ci_tree"] = ci_tree
            state["progress_percent"] = 35
            state["stats"] = {
                **state.get("stats", {}),
                "normalizer": self.normalizer.get_statistics(ci_tree),
            }

            await self._fire_progress(state, "normalizing", 35)
            logger.info(f"[{state['job_id']}] Normalize stage complete")
            return state

        except Exception as e:
            logger.error(f"[{state['job_id']}] Normalize stage failed: {e}")
            state["status"] = ConversionStatus.FAILED
            state["error"] = str(e)
            raise

    async def _classify_stage(self, state: PipelineState) -> PipelineState:
        """
        Stage 3: AI-powered element classification.
        
        Args:
            state: Current pipeline state
            
        Returns:
            Updated state with classified tree
        """
        logger.info(f"[{state['job_id']}] Starting classify stage")

        try:
            state["current_stage"] = "classifying"
            state["progress_percent"] = 40
            await self._fire_progress(state, "classifying", 40)
            
            # Check if we should use cached classification
            cache = get_classification_cache()
            use_cache = state.get("use_cache", True)
            input_path = state.get("input_path")
            
            logger.info(f"[{state['job_id']}] Cache settings: use_cache={use_cache}, input_path={input_path}")
            
            if use_cache and input_path:
                cached_data = cache.load_by_file(input_path)
                
                if cached_data:
                    logger.info(
                        f"[{state['job_id']}] Using cached classification "
                        f"(saved ${cached_data['classification_stats'].get('total_cost', 0):.4f})"
                    )
                    
                    cached_tree = cached_data["classified_tree"]
                    state["classified_tree"] = cached_tree
                    state["progress_percent"] = 60

                    structure_check = self._run_structure_check(
                        state["job_id"], cached_tree
                    )
                    state["stats"] = {
                        **state.get("stats", {}),
                        "classifier": {
                            **cached_data["classification_stats"],
                            "from_cache": True,
                            "cache_key": cached_data["metadata"]["cache_key"],
                        },
                        "structure_check": structure_check.to_dict(),
                    }

                    await self._fire_progress(state, "classifying", 60)
                    logger.info(f"[{state['job_id']}] Classify stage complete (from cache)")
                    return state
            
            # No cache or force fresh classification
            if not use_cache:
                logger.info(f"[{state['job_id']}] Force fresh classification (cache disabled)")
            
            # Collect all nodes from the CI tree
            ci_tree = state["ci_tree"]
            all_nodes = ci_tree.collect_all_nodes()
            
            # CRITICAL: Filter to only structural nodes that need classification
            # Inline elements (spans, emphasis, etc.) don't need AI classification
            from app.models import NodeType
            structural_nodes = [
                node for node in all_nodes
                if node.node_type in [
                    NodeType.STRUCTURAL,
                    NodeType.METADATA,
                    NodeType.LIST,
                    NodeType.TABLE,
                    NodeType.IMAGE,
                ]
            ]
            
            logger.info(
                f"[{state['job_id']}] Collected {len(all_nodes)} total nodes, "
                f"pre-filtering to {len(structural_nodes)} non-inline nodes"
            )

            # Split: rule-classify deterministic nodes; only send ambiguous
            # structural section elements to AI.
            ai_nodes, rule_nodes = self._rule_classify_nodes(structural_nodes)
            logger.info(
                f"[{state['job_id']}] Rule-classified {len(rule_nodes)} nodes instantly; "
                f"sending {len(ai_nodes)} section nodes to AI"
            )

            if len(ai_nodes) == 0:
                logger.warning(f"[{state['job_id']}] No section nodes to classify, skipping AI classification")
                state["classified_tree"] = ci_tree
                state["progress_percent"] = 60
                return state

            # Use ai_nodes for AI classification (replaces structural_nodes below)
            structural_nodes = ai_nodes
            
            # Compute checkpoint key (SHA256 of input file) for per-batch resume
            checkpoint_key = None
            if input_path:
                try:
                    checkpoint_key = cache.get_cache_key(input_path)
                    from app.utils.batch_checkpoint import get_batch_checkpoint_manager
                    _ckpt_mgr = get_batch_checkpoint_manager()
                    already = len(_ckpt_mgr.completed_batch_indices(checkpoint_key))
                    if already:
                        logger.info(
                            f"[{state['job_id']}] Found {already} checkpointed batches "
                            f"— resuming from batch {already}"
                        )
                except Exception as e:
                    logger.warning(f"[{state['job_id']}] Could not compute checkpoint key: {e}")

            # Build a per-batch progress adapter for the classifier (async so DB is updated per batch)
            async def _on_batch(completed: int, total: int) -> None:
                pct = 40 + int((completed / total) * 20) if total else 40
                detail = f"Batch {completed}/{total} ({int(completed / total * 100)}%)" if total else None
                # Read running token totals from the classifier and push them to the DB
                stats = self.classifier.get_statistics()
                await self._fire_progress(
                    state, "classifying", pct, detail,
                    input_tokens=stats.get("total_input_tokens", 0),
                    output_tokens=stats.get("total_output_tokens", 0),
                    cost_usd=stats.get("total_cost", 0.0),
                )

            # Classify using AI (only structural nodes)
            classifications = await self.classifier.classify_all_async(
                structural_nodes,
                on_progress=_on_batch,
                checkpoint_key=checkpoint_key,
            )
            
            # Apply classifications back to the tree
            for node_id, classification in classifications.items():
                # Find the node by ID and update it
                for node in all_nodes:
                    if node.node_id == node_id:
                        node.target_element = classification.target_element
                        node.role = classification.role
                        node.disp_level = classification.disp_level
                        node.list_type = classification.list_type
                        node.table_role = classification.table_role
                        node.classification_confidence = classification.confidence
                        node.classification_reasoning = classification.reasoning
                        break
            
            state["classified_tree"] = ci_tree
            state["progress_percent"] = 60

            classification_stats = self.classifier.get_statistics()
            structure_check = self._run_structure_check(state["job_id"], ci_tree)
            state["stats"] = {
                **state.get("stats", {}),
                "classifier": classification_stats,
                "structure_check": structure_check.to_dict(),
            }

            # Save full classification cache and clean up per-batch checkpoints
            if input_path:
                try:
                    cache_key = cache.save(
                        file_path=input_path,
                        classified_tree=ci_tree,
                        source_metadata=state.get("metadata", {}),
                        classification_stats=classification_stats
                    )
                    state["cache_key"] = cache_key
                    logger.info(f"[{state['job_id']}] Classification cached (key: {cache_key[:12]}...)")
                    # Full cache written — batch checkpoints are no longer needed
                    if checkpoint_key:
                        try:
                            get_batch_checkpoint_manager().clear(checkpoint_key)
                        except Exception:
                            pass
                except Exception as e:
                    logger.warning(f"[{state['job_id']}] Failed to cache classification: {e}")
            
            await self._fire_progress(state, "classifying", 60)
            logger.info(f"[{state['job_id']}] Classify stage complete")
            return state

        except Exception as e:
            logger.error(f"[{state['job_id']}] Classify stage failed: {e}")
            state["status"] = ConversionStatus.FAILED
            state["error"] = str(e)
            raise
    
    async def _transform_stage(self, state: PipelineState) -> PipelineState:
        """
        Stage 4: Transform to XML v2.0.
        
        Args:
            state: Current pipeline state
            
        Returns:
            Updated state with transformed XML
        """
        logger.info(f"[{state['job_id']}] Starting transform stage")
        
        try:
            state["current_stage"] = "transforming"
            state["progress_percent"] = 65
            await self._fire_progress(state, "transforming", 65)
            
            # Initialize transformer with source filename if not already done
            if self.transformer is None:
                input_path = state.get("input_path")
                if input_path:
                    source_filename = Path(input_path).name if isinstance(input_path, str) else input_path.name
                else:
                    source_filename = None
                self.transformer = XMLTransformer(source_file_name=source_filename)
            
            # Use source-driven transform_v2 path (correct skeleton + element mapping).
            # Falls back to legacy CI-tree path only if parsed_tree is unavailable.
            classified_tree = state["classified_tree"]
            parsed_tree = state.get("parsed_tree")
            if parsed_tree is not None:
                logger.info(f"[{state['job_id']}] Transforming via transform_v2 (source-driven path)")
                transformed_element = self.transformer.transform_v2(parsed_tree, classified_tree)
            else:
                logger.warning(
                    f"[{state['job_id']}] parsed_tree not in state — falling back to "
                    "legacy transform_and_update_references"
                )
                transformed_element = self.transformer.transform_and_update_references(classified_tree)
            
            # Save output if path provided
            if state.get("output_path"):
                self.transformer.save_to_file(transformed_element, state["output_path"])
                logger.info(f"[{state['job_id']}] Saved output to {state['output_path']}")
            
            # Update state
            state["transformed_element"] = transformed_element
            state["progress_percent"] = 80
            state["stats"] = {
                **state.get("stats", {}),
                "transformer": self.transformer.get_statistics(),
            }

            await self._fire_progress(state, "transforming", 80)
            logger.info(f"[{state['job_id']}] Transform stage complete")
            return state

        except Exception as e:
            logger.error(f"[{state['job_id']}] Transform stage failed: {e}")
            state["status"] = ConversionStatus.FAILED
            state["error"] = str(e)
            raise

    async def _enrich_stage(self, state: PipelineState) -> PipelineState:
        """
        Stage 5: Rule-based structural enrichment of XML v2.0.

        Applies deterministic fixes (no AI) to the transformed tree:
          - Wrap stray content in <body> elements
          - Flatten nested <titlegroup> elements
          - Split correlated section numbers
          - Convert where-list markup to <where-list> / <where-list-item>
        """
        logger.info(f"[{state['job_id']}] Starting enrich stage")

        try:
            state["current_stage"] = "enriching"
            state["progress_percent"] = 82
            await self._fire_progress(state, "enriching", 82)

            transformed_element = state["transformed_element"]
            enriched_element, report = self.enricher.enrich(transformed_element)

            state["transformed_element"] = enriched_element
            state["progress_percent"] = 84
            state["stats"] = {
                **state.get("stats", {}),
                "enricher": report.to_dict(),
            }

            await self._fire_progress(state, "enriching", 84)
            logger.info(
                f"[{state['job_id']}] Enrich stage complete: "
                f"{report.total_fixes} fixes applied"
            )
            return state

        except Exception as e:
            logger.error(f"[{state['job_id']}] Enrich stage failed: {e}")
            state["status"] = ConversionStatus.FAILED
            state["error"] = str(e)
            raise

    async def _validate_stage(self, state: PipelineState) -> PipelineState:
        """
        Stage 6: Validate XML v2.0.
        
        Args:
            state: Current pipeline state
            
        Returns:
            Updated state with validation report
        """
        logger.info(f"[{state['job_id']}] Starting validate stage")
        
        try:
            state["current_stage"] = "validating"
            state["progress_percent"] = 85
            await self._fire_progress(state, "validating", 85)
            
            # Validate
            transformed_element = state["transformed_element"]
            validation_report = self.validator.validate_tree(transformed_element)
            
            # Update state
            state["validation_report"] = validation_report
            state["progress_percent"] = 95
            state["stats"] = {
                **state.get("stats", {}),
                "validator": self.validator.get_statistics(),
            }
            
            # Check if validation passed
            if validation_report.valid:
                state["status"] = ConversionStatus.COMPLETED
                state["progress_percent"] = 100
                logger.info(f"[{state['job_id']}] Validation passed - conversion complete!")
            else:
                state["status"] = ConversionStatus.COMPLETED_WITH_WARNINGS
                state["progress_percent"] = 100
                logger.warning(
                    f"[{state['job_id']}] Validation failed with "
                    f"{validation_report.total_errors} errors, "
                    f"{validation_report.total_warnings} warnings"
                )
            
            logger.info(f"[{state['job_id']}] Validate stage complete")
            return state
            
        except Exception as e:
            logger.error(f"[{state['job_id']}] Validate stage failed: {e}")
            state["status"] = ConversionStatus.FAILED
            state["error"] = str(e)
            raise
    
    async def convert_file(
        self,
        input_path: Union[str, Path],
        output_path: Optional[Union[str, Path]] = None,
        job_id: Optional[str] = None,
        use_cache: bool = True,
        progress_callback=None,
    ) -> PipelineState:
        """
        Convert XML v1.0 file to v2.0.
        
        Args:
            input_path: Path to input XML v1.0 file
            output_path: Optional path to save output XML v2.0 file
            job_id: Optional job ID (generated if not provided)
            use_cache: Whether to use cached classification (default: True)
            
        Returns:
            Final pipeline state
            
        Raises:
            OrchestratorError: If conversion fails
        """
        # Generate job ID
        if job_id is None:
            job_id = str(uuid4())
        
        logger.info(f"[{job_id}] Starting conversion: {input_path} -> {output_path}")
        self.stats["conversions_started"] += 1

        # Store callback on instance so _fire_progress can reach it regardless of
        # what LangGraph does to keys it doesn't recognise in the state TypedDict.
        self._progress_callback = progress_callback

        # Initialize state
        initial_state: PipelineState = {
            "job_id": job_id,
            "input_path": str(input_path),
            "input_xml": None,
            "output_path": str(output_path) if output_path else None,
            "parsed_tree": None,
            "ci_tree": None,
            "classified_tree": None,
            "transformed_element": None,
            "validation_report": None,
            "metadata": {},
            "current_stage": "pending",
            "progress_percent": 0,
            "status": ConversionStatus.PENDING,
            "error": None,
            "stats": {},
            "job": None,
            "use_cache": use_cache,
            "progress_callback": progress_callback,
        }
        
        try:
            # Run pipeline
            final_state = await self.graph.ainvoke(initial_state)

            # When validation is disabled the validate stage never runs, so status
            # stays at the last pipeline stage value (PENDING/ENRICHING/…).
            # Promote to COMPLETED here as long as no error was recorded.
            _terminal = {
                ConversionStatus.COMPLETED,
                ConversionStatus.COMPLETED_WITH_WARNINGS,
                ConversionStatus.FAILED,
                ConversionStatus.CANCELLED,
            }
            if final_state.get("status") not in _terminal and not final_state.get("error"):
                final_state["status"] = ConversionStatus.COMPLETED
                final_state["progress_percent"] = 100

            # Update statistics
            if final_state["status"] in {
                ConversionStatus.COMPLETED,
                ConversionStatus.COMPLETED_WITH_WARNINGS,
            }:
                self.stats["conversions_completed"] += 1

                # Track token usage and costs
                try:
                    cost_report = track_conversion_cost(
                        job_id=job_id,
                        input_filename=Path(input_path).name,
                        conversion_stats=final_state.get("stats", {})
                    )

                    # Add cost report to final state
                    final_state["cost_report"] = cost_report

                    logger.info(
                        f"[{job_id}] Cost tracking: {cost_report['tokens']['total']} tokens, "
                        f"${cost_report['costs']['total_usd']:.6f}"
                    )
                except Exception as e:
                    logger.error(f"[{job_id}] Cost tracking failed: {e}", exc_info=True)
            else:
                self.stats["conversions_failed"] += 1

            logger.info(f"[{job_id}] Conversion complete: {final_state['status']}")
            return final_state

        except Exception as e:
            self.stats["conversions_failed"] += 1
            logger.error(f"[{job_id}] Conversion failed: {e}")
            raise OrchestratorError(f"Conversion failed: {e}")
    
    async def convert_string(
        self,
        xml_string: str,
        output_path: Optional[Union[str, Path]] = None,
        job_id: Optional[str] = None,
    ) -> PipelineState:
        """
        Convert XML v1.0 string to v2.0.
        
        Args:
            xml_string: XML v1.0 content as string
            output_path: Optional path to save output XML v2.0 file
            job_id: Optional job ID (generated if not provided)
            
        Returns:
            Final pipeline state
            
        Raises:
            OrchestratorError: If conversion fails
        """
        # Generate job ID
        if job_id is None:
            job_id = str(uuid4())
        
        logger.info(f"[{job_id}] Starting conversion from string")
        self.stats["conversions_started"] += 1
        
        # Initialize state
        initial_state: PipelineState = {
            "job_id": job_id,
            "input_path": None,
            "input_xml": xml_string,
            "output_path": str(output_path) if output_path else None,
            "parsed_tree": None,
            "ci_tree": None,
            "classified_tree": None,
            "transformed_element": None,
            "validation_report": None,
            "metadata": {},
            "current_stage": "pending",
            "progress_percent": 0,
            "status": ConversionStatus.PENDING,
            "error": None,
            "stats": {},
            "job": None,
        }
        
        try:
            # Run pipeline
            final_state = await self.graph.ainvoke(initial_state)

            # Promote status when validation was skipped (same logic as convert_file)
            _terminal = {
                ConversionStatus.COMPLETED,
                ConversionStatus.COMPLETED_WITH_WARNINGS,
                ConversionStatus.FAILED,
                ConversionStatus.CANCELLED,
            }
            if final_state.get("status") not in _terminal and not final_state.get("error"):
                final_state["status"] = ConversionStatus.COMPLETED
                final_state["progress_percent"] = 100

            # Update statistics
            if final_state["status"] in {
                ConversionStatus.COMPLETED,
                ConversionStatus.COMPLETED_WITH_WARNINGS,
            }:
                self.stats["conversions_completed"] += 1
            else:
                self.stats["conversions_failed"] += 1

            logger.info(f"[{job_id}] Conversion complete: {final_state['status']}")
            return final_state

        except Exception as e:
            self.stats["conversions_failed"] += 1
            logger.error(f"[{job_id}] Conversion failed: {e}")
            raise OrchestratorError(f"Conversion failed: {e}")
    
    def get_statistics(self) -> Dict[str, int]:
        """
        Get orchestrator statistics.
        
        Returns:
            Dictionary of statistics
        """
        return self.stats.copy()


# Convenience functions

async def convert_xml_file(
    input_path: Union[str, Path],
    output_path: Union[str, Path],
    enable_validation: bool = True,
) -> PipelineState:
    """
    Convert XML v1.0 file to v2.0 (convenience function).
    
    Args:
        input_path: Path to input XML v1.0 file
        output_path: Path to save output XML v2.0 file
        enable_validation: Whether to validate output
        
    Returns:
        Final pipeline state
    """
    orchestrator = ConversionOrchestrator(enable_validation=enable_validation)
    return await orchestrator.convert_file(input_path, output_path)


async def convert_xml_string(
    xml_string: str,
    output_path: Optional[Union[str, Path]] = None,
    enable_validation: bool = True,
) -> PipelineState:
    """
    Convert XML v1.0 string to v2.0 (convenience function).
    
    Args:
        xml_string: XML v1.0 content as string
        output_path: Optional path to save output XML v2.0 file
        enable_validation: Whether to validate output
        
    Returns:
        Final pipeline state
    """
    orchestrator = ConversionOrchestrator(enable_validation=enable_validation)
    return await orchestrator.convert_string(xml_string, output_path)
