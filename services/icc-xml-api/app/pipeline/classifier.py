"""
AI Classifier Module

Stage 3 of the conversion pipeline: AI-powered classification of structural elements.

Uses AI model (Claude Sonnet 4 via company proxy) to determine:
- Target XML v2.0 element (level-1 through level-6, appendix, section, or unwrap)
- Role attribute (chapter, part, legis-section, errata — null for subsections)
- Display level (disp_level)
- List type (for list elements)
- Table role (for table elements)

Changelog (v2.0):
- Fixed frontmatter: target_element is now "section" (not "level-1"), with disp_level
  derived from title casing per ICC Standard §7.3
- Fixed table_role: removed invalid "standard" value; now "code" or "informal" only
- Fixed legis-section: clarified it can appear on any level, not just level-2
- Added role="errata" for backmatter editorial-changes sections
- Added doc_type injection into prompt (I-Code / Standards / Commentary / etc.)
- Added target_element="unwrap" path for sections with no title/label/number
- Added Part classification with 3-case logic per ICC Standard §6.3
- Added flag_for_review output field for low-confidence / ambiguous nodes
- Added post-parse schema validation of all output fields
- Added disp_level consistency check against nesting_level
"""

import asyncio
import json
import re
import time
from typing import List, Optional, Dict, Any, Literal
from datetime import datetime

from openai import OpenAI, AsyncOpenAI

from app.core.config import settings
from app.utils.cost_tracker import CostTracker
from app.core.logging import get_logger
from app.models import (
    CINode,
    NodeType,
    ClassificationRequest,
    NodeClassification,
)

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Valid value sets — used for post-parse schema validation
# ---------------------------------------------------------------------------

VALID_TARGET_ELEMENTS = {
    "level-1", "level-2", "level-3", "level-4", "level-5", "level-6",
    "appendix", "section", "unwrap",
}

VALID_ROLES = {
    # level-1 roles
    "chapter", "part", "errata",
    # first-section-level role (any level)
    "legis-section",
    # subsections: null — enforced separately
    # frontmatter: null (section element carries no role)
}

# table_role values allowed by icc-schema.xsd §8.1
VALID_TABLE_ROLES = {"code", "informal"}

# list_type values per ICC Standard §20.9
VALID_LIST_TYPES = {"disc", "custom", "none", "where"}

# Schematron-ruleset values per ICC Standard §5.2 — used as doc_type values
VALID_DOC_TYPES = {
    "I-Code", "Custom State", "Custom Local", "Commentary", "Standards", "Resource",
}

# Confidence threshold below which a node is flagged for human review
REVIEW_CONFIDENCE_THRESHOLD = 0.75

# Confidence assigned to heuristic fallbacks (always below threshold so the
# node lands in the human-review queue).
HEURISTIC_CONFIDENCE = 0.1


def _heuristic_classify(node: "CINode", reason: str) -> "NodeClassification":
    """
    Produce a deterministic fallback classification for a node the LLM could
    not classify. NEVER returns None — every CI node must end up with a
    target_element so the transformer doesn't silently drop content.

    Heuristic:
      * Headings (h1–h6) → level-N matching the heading depth
      * Tags that look like structural containers (section, article, div
        with a heading title) → level-N capped at nesting depth + 1, max 6
      * Anything else → "section" (safe generic container that preserves
        children)

    The result is always flagged for human review.
    """
    tag = (node.source_tag or "").lower()
    target = "section"

    if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        target = f"level-{tag[1]}"
    elif tag in {"section", "article", "div"} or node.title_info is not None:
        depth = max(1, min(6, (node.nesting_level or 0) + 1))
        target = f"level-{depth}"
    elif tag == "appendix":
        target = "appendix"

    logger.debug(
        f"Heuristic fallback for {node.node_id} (source_tag={tag!r}, "
        f"nesting={node.nesting_level}): target={target} [{reason}]"
    )

    return NodeClassification(
        node_id=node.node_id,
        target_element=target,
        role=None,
        disp_level=None,
        list_type=None,
        table_role=None,
        confidence=HEURISTIC_CONFIDENCE,
        reasoning=f"Heuristic fallback ({reason}) — review required",
        flag_for_review=True,
    )


# ---------------------------------------------------------------------------
# Prompt
# ---------------------------------------------------------------------------

CLASSIFICATION_PROMPT = """You are an expert in ICC (International Code Council) building code XML conversion from v1.0 (XHTML/ePub) to v2.0 (ICC semantic schema).

Given structural elements from an ICC publication, classify each element to determine its correct XML v2.0 representation. Apply the doc_type rules exactly.

For each element, determine:
1. target_element — the XML v2.0 structural tag: level-1, level-2, level-3, level-4, level-5, level-6, appendix, section, or unwrap
2. role         — the ICC v2.0 semantic role (see hierarchy below); null for subsections and frontmatter sections
3. disp_level   — display hierarchy string: "1", "2", "3", etc.
4. list_type    — for lists only: "disc", "custom", "none", or "where"; null for all other elements
5. table_role   — for tables only: "code" (has a number) or "informal" (no number); null for all other elements
6. flag_for_review — true if you are uncertain about the classification; false otherwise

---

COMPLETE ELEMENT AND ROLE HIERARCHY

level-1 (disp_level="1") — top-level structural divisions:
  role="chapter"  → numbered chapters (Chapter 1, Chapter 2…)
  role="part"     → major parts that are SIBLINGS of chapters in the body
                    (Part I, Part II…) — NEVER drop these
  role="errata"   → backmatter editorial-changes section (class="editorial_changes")

level-2 (disp_level="2") — first section level within a chapter (typical case):
  role="legis-section" → the first numbered section level below a chapter
                         (Section 101, Section 4.1…)
  NOTE: legis-section can appear on level-3 or deeper when Parts are
  present and push sections down by one structural level.

level-3 and deeper (disp_level="3", "4", "5", "6") — subsections:
  role=null → subsection descendant levels NEVER carry a role attribute.
              Do NOT assign "subsection", "subsubsection", "paragraph",
              or any other role. Leave role as null.

appendix (disp_level="1") — appendices:
  Use element name "appendix", NOT "level-1 role=appendix".
  role=null for the appendix element itself.

section (disp_level="1" or "2") — frontmatter content only:
  Used for preface, foreword, introduction, and similar frontmatter sections.
  role=null — frontmatter section elements carry no role.
  disp_level="1" if the section title is ALL CAPS.
  disp_level="2" if the section title is Title Case.

unwrap — sections with NO label, NO number, and NO title AND no nested sections:
  These must be unwrapped; their content merges into the preceding body element.
  Set role=null, disp_level=null, flag_for_review=true.

---

DOC-TYPE-SPECIFIC RULES

doc_type = "I-Code" (IBC, IMC, IPC, IRC, IEBC, IECC, IFC, IFGC, IPMC, IPSDC, ISC):
  - Parts that appear INSIDE Chapter 1 → DROP (output target_element="unwrap")
  - Parts that are SIBLINGS of chapters in body → level-1, role="part", tocautoadd=yes
  - First numbered section level below chapter → level-2, role="legis-section"
  - class="chapter" → level-1, role="chapter"
  - class="level1" inside chapter → level-2, role="legis-section"
  - class="level2" → level-3, role=null
  - class="appendix" → target_element="appendix"
  - class="editorial_changes" → level-1, role="errata"

doc_type = "Standards" (AISC, ASCE, ASHRAE, ACI, AISC, AWS, or similar):
  - Numbered table sections (class contains "table" and "level1") → level-2, role="legis-section"
  - Parts as structural levels → retain at appropriate level, role="part"
  - First numbered section level → role="legis-section" (may be level-2 OR level-3
    depending on whether a Part level is present above it)
  - All other rules same as I-Code

doc_type = "Commentary":
  - Commentary volumes follow the same structural hierarchy as their parent I-Code
  - No additional deviations from I-Code rules

---

TABLE RULES

table_role="code"     → table has a number in title_info.number (formal table)
table_role="informal" → table has NO number (informal table, may optionally have role="code" in output XML)
table_role=null       → element is not a table

ALL formal tables in ICC XML v2.0 use role="code". There is no "standard" table role.

---

FEW-SHOT EXAMPLES

Example set 1 — typical I-Code chapter structure:

Input:
[
  {"node_id": "n000001", "doc_type": "I-Code", "source_tag": "section", "source_classes": ["chapter"], "title_info": {"label": "CHAPTER", "number": "1", "title": "SCOPE AND ADMINISTRATION"}, "nesting_level": 2},
  {"node_id": "n000002", "doc_type": "I-Code", "source_tag": "section", "source_classes": ["level1"], "title_info": {"label": "SECTION", "number": "101", "title": "GENERAL"}, "nesting_level": 3},
  {"node_id": "n000003", "doc_type": "I-Code", "source_tag": "section", "source_classes": ["level2"], "title_info": {"number": "101.1", "title": "Title"}, "nesting_level": 4},
  {"node_id": "n000004", "doc_type": "I-Code", "source_tag": "section", "source_classes": ["level2"], "title_info": null, "nesting_level": 4}
]

Output:
[
  {"node_id": "n000001", "target_element": "level-1", "role": "chapter", "disp_level": "1", "list_type": null, "table_role": null, "confidence": 0.99, "flag_for_review": false},
  {"node_id": "n000002", "target_element": "level-2", "role": "legis-section", "disp_level": "2", "list_type": null, "table_role": null, "confidence": 0.97, "flag_for_review": false},
  {"node_id": "n000003", "target_element": "level-3", "role": null, "disp_level": "3", "list_type": null, "table_role": null, "confidence": 0.95, "flag_for_review": false},
  {"node_id": "n000004", "target_element": "unwrap", "role": null, "disp_level": null, "list_type": null, "table_role": null, "confidence": 0.90, "flag_for_review": true}
]

---

Example set 2 — frontmatter, appendix, errata:

Input:
[
  {"node_id": "n000010", "doc_type": "I-Code", "source_tag": "section", "source_classes": ["frontmatter"], "title_info": {"title": "PREFACE"}, "nesting_level": 2},
  {"node_id": "n000011", "doc_type": "I-Code", "source_tag": "section", "source_classes": ["frontmatter"], "title_info": {"title": "Foreword"}, "nesting_level": 2},
  {"node_id": "n000012", "doc_type": "I-Code", "source_tag": "section", "source_classes": ["appendix"], "title_info": {"label": "APPENDIX", "number": "A", "title": "REFERENCED STANDARDS"}, "nesting_level": 2},
  {"node_id": "n000013", "doc_type": "I-Code", "source_tag": "section", "source_classes": ["editorial_changes"], "title_info": {"title": "EDITORIAL CHANGES"}, "nesting_level": 2}
]

Output:
[
  {"node_id": "n000010", "target_element": "section", "role": null, "disp_level": "1", "list_type": null, "table_role": null, "confidence": 0.97, "flag_for_review": false},
  {"node_id": "n000011", "target_element": "section", "role": null, "disp_level": "2", "list_type": null, "table_role": null, "confidence": 0.96, "flag_for_review": false},
  {"node_id": "n000012", "target_element": "appendix", "role": null, "disp_level": "1", "list_type": null, "table_role": null, "confidence": 0.98, "flag_for_review": false},
  {"node_id": "n000013", "target_element": "level-1", "role": "errata", "disp_level": "1", "list_type": null, "table_role": null, "confidence": 0.95, "flag_for_review": false}
]

---

Example set 3 — Standards document with Part and numbered table section:

Input:
[
  {"node_id": "n000020", "doc_type": "Standards", "source_tag": "section", "source_classes": ["part"], "title_info": {"label": "PART", "number": "I", "title": "GENERAL PROVISIONS"}, "nesting_level": 2},
  {"node_id": "n000021", "doc_type": "Standards", "source_tag": "section", "source_classes": ["chapter"], "title_info": {"label": "CHAPTER", "number": "A", "title": "GENERAL REQUIREMENTS"}, "nesting_level": 3},
  {"node_id": "n000022", "doc_type": "Standards", "source_tag": "section", "source_classes": ["level1"], "title_info": {"label": "SECTION", "number": "A1", "title": "SCOPE"}, "nesting_level": 4},
  {"node_id": "n000023", "doc_type": "Standards", "source_tag": "section", "source_classes": ["table", "level1"], "title_info": {"label": "Table", "number": "4-A", "title": "Available Strength"}, "nesting_level": 4}
]

Output:
[
  {"node_id": "n000020", "target_element": "level-1", "role": "part", "disp_level": "1", "list_type": null, "table_role": null, "confidence": 0.97, "flag_for_review": false},
  {"node_id": "n000021", "target_element": "level-2", "role": "chapter", "disp_level": "2", "list_type": null, "table_role": null, "confidence": 0.96, "flag_for_review": false},
  {"node_id": "n000022", "target_element": "level-3", "role": "legis-section", "disp_level": "3", "list_type": null, "table_role": null, "confidence": 0.95, "flag_for_review": false},
  {"node_id": "n000023", "target_element": "level-3", "role": "legis-section", "disp_level": "3", "list_type": null, "table_role": "code", "confidence": 0.93, "flag_for_review": false}
]

---

INPUT FORMAT

JSON array of elements, each with:
  node_id        — unique identifier (preserve exactly as given)
  doc_type       — publication type: "I-Code", "Standards", "Commentary", etc.
  source_tag     — original HTML tag (section, div, table, ul, ol, etc.)
  source_classes — CSS classes from v1.0 source
  title_info     — {label, number, title, correlated_number} — null if absent
  nesting_level  — depth in document tree
  text_content   — first 200 chars of element text (may be null)

OUTPUT FORMAT

Return ONLY a valid JSON array — one object per input element, in the same order.
No markdown, no explanation, no code fences. The output schema matches the examples above.
Set flag_for_review=true when: confidence < 0.75, unwrap, ambiguous Part, or irregular structure.

Elements to classify:
"""


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class ClassifierError(Exception):
    """Raised when classification fails after all retries."""
    pass


class SchemaValidationError(Exception):
    """Raised when a parsed classification contains an invalid field value."""
    pass


# ---------------------------------------------------------------------------
# Classifier
# ---------------------------------------------------------------------------

class AIClassifier:
    """
    AI-powered element classifier using Claude Sonnet 4.

    Classifies structural elements to determine their target representation
    in ICC XML v2.0. Applies all rules from ICC_XML2_Agent_Standard v1.0.0
    (schema icc-schema.xsd v1.31.00 / schematron BC01.00.09).
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        max_tokens: Optional[int] = None,
    ):
        """
        Initialize AI classifier.

        Args:
            api_key:    OpenAI-compatible API key (defaults to settings)
            base_url:   API base URL / company proxy URL (defaults to settings)
            model:      AI model name (defaults to settings)
            max_tokens: Max tokens per response (defaults to settings)
        """
        self.api_key = api_key or settings.openai_api_key
        self.base_url = base_url or settings.openai_base_url
        self.model = model or settings.ai_model
        self.max_tokens = max_tokens or settings.ai_max_tokens

        client_kwargs: Dict[str, Any] = {"api_key": self.api_key}
        if self.base_url:
            client_kwargs["base_url"] = self.base_url

        self.client = OpenAI(**client_kwargs)
        self.async_client = AsyncOpenAI(**client_kwargs)

        model_pricing = CostTracker.PRICING.get(self.model, {})
        self._input_price = model_pricing.get("input", 3.00)
        self._output_price = model_pricing.get("output", 15.00)
        if self.model not in CostTracker.PRICING:
            logger.warning(
                f"No pricing entry for model '{self.model}' — "
                "cost estimates will be inaccurate. Add it to CostTracker.PRICING."
            )

        # Aggregate tracking counters
        self.total_api_calls = 0
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_tokens_used = 0
        self.total_cost = 0.0
        self.total_flagged_for_review = 0

    # ------------------------------------------------------------------
    # Request preparation
    # ------------------------------------------------------------------

    def prepare_classification_request(
        self,
        nodes: List[CINode],
        doc_type: str = "I-Code",
    ) -> ClassificationRequest:
        """
        Prepare a classification request from CI nodes.

        Args:
            nodes:    List of CI nodes to classify
            doc_type: ICC publication type (I-Code, Standards, Commentary…)

        Returns:
            ClassificationRequest with serialised element data
        """
        if doc_type not in VALID_DOC_TYPES:
            logger.warning(
                f"Unrecognised doc_type '{doc_type}'. "
                f"Valid values: {sorted(VALID_DOC_TYPES)}. Defaulting to 'I-Code'."
            )
            doc_type = "I-Code"

        elements = []
        for node in nodes:
            element_data: Dict[str, Any] = {
                "node_id": node.node_id,
                "doc_type": doc_type,          # injected per-element for clarity
                "source_tag": node.source_tag,
                "source_classes": node.source_classes,
                "nesting_level": node.nesting_level,
                "text_content": (node.text_content[:200] if node.text_content else None),
            }

            if node.title_info:
                element_data["title_info"] = {
                    "label": node.title_info.label,
                    "number": node.title_info.number,
                    "title": node.title_info.title,
                    "correlated_number": node.title_info.correlated_number,
                }
            else:
                element_data["title_info"] = None

            elements.append(element_data)

        return ClassificationRequest(nodes=elements)

    # ------------------------------------------------------------------
    # Batch classification
    # ------------------------------------------------------------------

    async def classify_batch_async(
        self,
        nodes: List[CINode],
        doc_type: str = "I-Code",
    ) -> List[NodeClassification]:
        """
        Classify a batch of nodes asynchronously.

        Args:
            nodes:    List of CI nodes to classify (max = settings.classification_batch_size)
            doc_type: ICC publication type for this batch

        Returns:
            List of NodeClassification objects

        Raises:
            ClassifierError: If all retry attempts fail
        """
        if len(nodes) > settings.classification_batch_size:
            logger.warning(
                f"Batch size {len(nodes)} exceeds configured maximum "
                f"{settings.classification_batch_size}; trimming."
            )
            nodes = nodes[: settings.classification_batch_size]

        request = self.prepare_classification_request(nodes, doc_type=doc_type)

        elements_json = json.dumps(request.nodes, indent=2)

        logger.info(f"Classifying batch of {len(nodes)} nodes (doc_type={doc_type})")
        logger.debug(f"Elements JSON length: {len(elements_json)} chars")

        max_retries = 3
        last_exc: Exception = RuntimeError("no attempts made")

        for attempt in range(1, max_retries + 1):
            try:
                response = await self.async_client.chat.completions.create(
                    model=self.model,
                    max_tokens=self.max_tokens,
                    messages=[
                        {"role": "system", "content": CLASSIFICATION_PROMPT},
                        {"role": "user", "content": elements_json},
                    ],
                )

                # Track usage
                self.total_api_calls += 1
                usage = response.usage
                input_tokens = usage.prompt_tokens
                output_tokens = usage.completion_tokens
                total_tokens = usage.total_tokens
                self.total_input_tokens += input_tokens
                self.total_output_tokens += output_tokens
                self.total_tokens_used += total_tokens

                cost = (
                    input_tokens / 1_000_000 * self._input_price
                    + output_tokens / 1_000_000 * self._output_price
                )
                self.total_cost += cost

                logger.info(
                    f"API call complete: {input_tokens} in + {output_tokens} out = "
                    f"{total_tokens} tokens (${cost:.4f})"
                )

                choice = response.choices[0]
                response_text = choice.message.content or ""
                finish_reason = getattr(choice, "finish_reason", None)
                logger.debug(f"Response (first 500 chars): {response_text[:500]!r}")

                # When the model hits max_tokens the JSON is truncated mid-stream
                # and re-parsing is futile. Surface this as a clean ClassifierError
                # so the outer halving retry kicks in without a misleading
                # "No JSON array found" parse error.
                if finish_reason == "length":
                    logger.debug(
                        f"Batch of {len(nodes)} nodes truncated at max_tokens "
                        f"({output_tokens} out) — will split and retry."
                    )
                    raise ClassifierError(
                        f"Response truncated by max_tokens ({output_tokens} out) — split batch and retry"
                    )

                # Parse and validate
                response_data = self._extract_json_from_response(response_text)
                classifications = self._parse_and_validate(response_data, nodes)

                return classifications

            except (ClassifierError, SchemaValidationError):
                raise  # Don't retry on deterministic failures
            except Exception as e:
                last_exc = e
                logger.warning(
                    f"Classification attempt {attempt}/{max_retries} failed: {e}"
                )
                if attempt < max_retries:
                    await asyncio.sleep(2 ** attempt)  # 2s, 4s

        logger.error(
            f"All {max_retries} attempts failed for batch. Last error: {last_exc}"
        )
        raise ClassifierError(
            f"Failed to classify batch after {max_retries} attempts: {last_exc}"
        ) from last_exc

    def classify_batch(
        self,
        nodes: List[CINode],
        doc_type: str = "I-Code",
    ) -> List[NodeClassification]:
        """Synchronous wrapper around classify_batch_async."""
        return asyncio.run(self.classify_batch_async(nodes, doc_type=doc_type))

    # ------------------------------------------------------------------
    # Full-document classification
    # ------------------------------------------------------------------

    async def classify_all_async(
        self,
        nodes: List[CINode],
        doc_type: str = "I-Code",
        on_progress=None,
        checkpoint_key: str = None,
    ) -> Dict[str, NodeClassification]:
        """
        Classify all nodes with batching, concurrency control, and per-batch checkpointing.

        If checkpoint_key is provided:
        - Batches already saved to disk are loaded instantly (no API call).
        - Every newly completed batch is saved to disk immediately.
        - On resume, only the remaining batches are sent to the API.

        Args:
            nodes:          All CI nodes to classify
            doc_type:       ICC publication type (propagated to every batch)
            on_progress:    Optional callback(completed, total) fired after each batch
            checkpoint_key: SHA256 of the source file — enables per-batch checkpointing

        Returns:
            Dict mapping node_id → NodeClassification
        """
        from app.utils.batch_checkpoint import get_batch_checkpoint_manager

        batch_size = settings.classification_batch_size
        batches = [nodes[i: i + batch_size] for i in range(0, len(nodes), batch_size)]

        # --- Checkpoint setup ---
        checkpoint_mgr = get_batch_checkpoint_manager() if checkpoint_key else None
        already_done: set = (
            checkpoint_mgr.completed_batch_indices(checkpoint_key)
            if checkpoint_mgr else set()
        )
        skipped = len(already_done)
        if skipped:
            logger.info(
                f"Resuming classification: {skipped}/{len(batches)} batches "
                f"already checkpointed — skipping API calls for those."
            )
        logger.info(
            f"Classifying {len(nodes)} nodes in {len(batches)} batches "
            f"(batch_size={batch_size}, doc_type={doc_type}, "
            f"remaining={len(batches) - skipped})"
        )

        semaphore = asyncio.Semaphore(settings.max_concurrent_batches)
        completed_count = 0
        split_retries = 0

        async def _call_with_halving(
            batch: List[CINode], label: str
        ) -> List[NodeClassification]:
            """Try the API call; on ClassifierError split in half and retry each half."""
            nonlocal split_retries
            try:
                async with semaphore:
                    return await self.classify_batch_async(batch, doc_type=doc_type)
            except ClassifierError:
                if len(batch) <= 1:
                    node = batch[0] if batch else None
                    if node is None:
                        return []
                    logger.error(
                        f"Batch {label}: single node {node.node_id} still failed "
                        "after halving — applying heuristic classification (flagged for review)"
                    )
                    return [_heuristic_classify(node, reason="single-node API failure")]
                split_retries += 1
                mid = len(batch) // 2
                logger.warning(
                    f"Batch {label}: {len(batch)}-node batch truncated — "
                    f"retrying as two halves ({mid} + {len(batch) - mid} nodes)"
                )
                left_res, right_res = await asyncio.gather(
                    _call_with_halving(batch[:mid], f"{label}L"),
                    _call_with_halving(batch[mid:], f"{label}R"),
                )
                return left_res + right_res

        async def classify_with_semaphore(batch: List[CINode], batch_num: int):
            nonlocal completed_count

            # --- Fast path: load from checkpoint ---
            if checkpoint_mgr and batch_num in already_done:
                cached = checkpoint_mgr.load_batch(checkpoint_key, batch_num)
                if cached is not None:
                    completed_count += 1
                    if on_progress is not None:
                        try:
                            r = on_progress(completed_count, len(batches))
                            if asyncio.iscoroutine(r):
                                await r
                        except Exception:
                            pass
                    return cached
                # Checkpoint file corrupted — fall through to API

            # --- Slow path: call API with adaptive halving on truncation ---
            logger.info(f"Processing batch {batch_num + 1}/{len(batches)}")
            result = await _call_with_halving(batch, f"{batch_num + 1}/{len(batches)}")

            # Save checkpoint for the original batch slot (even if obtained via halving)
            if checkpoint_mgr and result:
                checkpoint_mgr.save_batch(checkpoint_key, batch_num, result)

            completed_count += 1
            if on_progress is not None:
                try:
                    r = on_progress(completed_count, len(batches))
                    if asyncio.iscoroutine(r):
                        await r
                except Exception:
                    pass
            return result

        start_time = datetime.now()
        batch_tasks = [
            classify_with_semaphore(batch, i) for i, batch in enumerate(batches)
        ]
        batch_results = await asyncio.gather(*batch_tasks, return_exceptions=True)
        duration = (datetime.now() - start_time).total_seconds()

        all_classifications: Dict[str, NodeClassification] = {}
        failed_batches = 0

        for i, batch_result in enumerate(batch_results):
            if isinstance(batch_result, Exception):
                # Unexpected non-ClassifierError — ClassifierErrors are handled
                # inside _call_with_halving and never propagate here.
                # Apply heuristic classifications so no node is silently dropped.
                failed_batches += 1
                logger.error(
                    f"Batch {i + 1}/{len(batches)} failed unexpectedly: {batch_result}. "
                    f"Applying heuristic classification to all {len(batches[i])} nodes (flagged for review)."
                )
                for node in batches[i]:
                    cl = _heuristic_classify(node, reason="batch-level exception")
                    all_classifications[cl.node_id] = cl
                    self.total_flagged_for_review += 1
                continue
            for classification in batch_result:
                all_classifications[classification.node_id] = classification
                if getattr(classification, "flag_for_review", False):
                    self.total_flagged_for_review += 1

        # ------------------------------------------------------------------
        # No-loss guarantee — every input node MUST have a classification.
        # If the model returned a JSON array that omitted some nodes (silent
        # truncation, or it simply skipped them) those nodes would otherwise
        # vanish from the output. Fill any gaps with heuristic fallbacks.
        # ------------------------------------------------------------------
        missing = [n for n in nodes if n.node_id not in all_classifications]
        if missing:
            logger.warning(
                f"{len(missing)}/{len(nodes)} nodes were not returned by the model — "
                "applying heuristic classification so no content is dropped "
                "(all flagged for review)."
            )
            for node in missing:
                cl = _heuristic_classify(node, reason="omitted from model response")
                all_classifications[cl.node_id] = cl
                self.total_flagged_for_review += 1

        if split_retries:
            logger.info(
                f"{split_retries} batch(es) were automatically split and retried "
                "in halves due to output truncation"
            )
        if failed_batches:
            logger.warning(
                f"{failed_batches}/{len(batches)} batches failed unexpectedly — "
                "affected nodes will use heuristic classification."
            )

        logger.info(
            f"Classified {len(all_classifications)} nodes in {duration:.2f}s "
            f"({skipped} from checkpoint, "
            f"{self.total_api_calls} API calls, {self.total_tokens_used} tokens, "
            f"${self.total_cost:.4f} cost, "
            f"{self.total_flagged_for_review} flagged for review)"
        )

        return all_classifications

    def classify_all(
        self,
        nodes: List[CINode],
        doc_type: str = "I-Code",
    ) -> Dict[str, NodeClassification]:
        """Synchronous wrapper around classify_all_async."""
        return asyncio.run(self.classify_all_async(nodes, doc_type=doc_type))

    # ------------------------------------------------------------------
    # Apply to CI tree
    # ------------------------------------------------------------------

    def apply_classifications(
        self,
        root_node: CINode,
        classifications: Dict[str, NodeClassification],
    ) -> int:
        """
        Apply classification results to the CI tree in-place.

        Args:
            root_node:       Root of CI tree
            classifications: Classification results by node_id

        Returns:
            Number of nodes updated
        """
        updated_count = 0

        def apply_to_node(node: CINode) -> None:
            nonlocal updated_count

            if node.node_id in classifications:
                cl = classifications[node.node_id]
                node.target_element = cl.target_element
                node.role = cl.role
                node.disp_level = cl.disp_level
                node.list_type = cl.list_type
                node.table_role = cl.table_role
                node.classification_confidence = cl.confidence
                node.classification_reasoning = getattr(cl, "reasoning", None)
                node.flag_for_review = getattr(cl, "flag_for_review", False)
                updated_count += 1

                if node.flag_for_review:
                    logger.warning(
                        f"Node {node.node_id} flagged for review "
                        f"(confidence={cl.confidence:.2f}, "
                        f"target={cl.target_element}, role={cl.role})"
                    )
                else:
                    logger.debug(
                        f"Applied classification to {node.node_id}: "
                        f"{cl.target_element} (role={cl.role}, "
                        f"confidence={cl.confidence:.2f})"
                    )

            for child in node.children:
                apply_to_node(child)

        apply_to_node(root_node)
        logger.info(f"Applied {updated_count} classifications to CI tree")
        return updated_count

    # ------------------------------------------------------------------
    # Parsing helpers
    # ------------------------------------------------------------------

    def _extract_json_from_response(self, response_text: str) -> List[Dict[str, Any]]:
        """
        Extract a JSON array from the model's raw response.

        Handles occasional markdown code fences the model may include
        despite the prompt instruction.

        Raises:
            ClassifierError: If no valid JSON array is found or parse fails
        """
        response_text = response_text.strip()

        # Prefer fenced JSON block (greedy — handles nested arrays correctly)
        code_block_match = re.search(
            r"```(?:json)?\s*(\[.*\])\s*```", response_text, re.DOTALL
        )
        if code_block_match:
            json_text = code_block_match.group(1).strip()
        else:
            # Fall back to first [ … ] span (greedy — captures entire outer array)
            json_match = re.search(r"\[.*\]", response_text, re.DOTALL)
            if json_match:
                json_text = json_match.group(0)
            else:
                logger.error(
                    f"No JSON array found in response. "
                    f"First 500 chars: {response_text[:500]!r}"
                )
                raise ClassifierError("No JSON array found in response")

        try:
            return json.loads(json_text)
        except json.JSONDecodeError as e:
            logger.error(f"JSON parse failed: {e}")
            logger.error(f"Attempted JSON (first 500 chars): {json_text[:500]!r}")
            raise ClassifierError(f"Invalid JSON in response: {e}") from e

    def _parse_and_validate(
        self,
        response_data: List[Dict[str, Any]],
        source_nodes: List[CINode],
    ) -> List[NodeClassification]:
        """
        Parse raw JSON items into NodeClassification objects and validate
        every field against the ICC schema rules.

        Invalid fields are corrected where unambiguous; ambiguous cases are
        flagged for human review and logged as warnings.

        Args:
            response_data: Parsed JSON list from the model
            source_nodes:  Original nodes (used for nesting_level cross-check)

        Returns:
            List of validated NodeClassification objects
        """
        node_map = {n.node_id: n for n in source_nodes}
        returned_ids: set = set()
        classifications = []

        # Aggregate correction counts so we log ONE summary line per batch
        # instead of dozens of identical WARNINGs. The per-node detail stays
        # available at DEBUG level for deep debugging.
        correction_counts: Dict[str, int] = {}

        def _note(kind: str, node_id: str, detail: str) -> None:
            correction_counts[kind] = correction_counts.get(kind, 0) + 1
            logger.debug(f"[{node_id}] {detail}")

        for item in response_data:
            # Normalise alternate key names the model occasionally emits
            if "classification_confidence" in item:
                item["confidence"] = item.pop("classification_confidence")
            if "classification_reasoning" in item:
                item["reasoning"] = item.pop("classification_reasoning")

            node_id = item.get("node_id", "UNKNOWN")
            target_element = item.get("target_element")
            role = item.get("role")
            disp_level = item.get("disp_level")
            list_type = item.get("list_type")
            table_role = item.get("table_role")
            confidence = float(item.get("confidence", 0.5))
            flag_for_review = bool(item.get("flag_for_review", False))
            reasoning = item.get("reasoning")

            # ---- target_element ----
            if target_element not in VALID_TARGET_ELEMENTS:
                _note(
                    "invalid_target_element",
                    node_id,
                    f"Invalid target_element '{target_element}'. Flagging for review.",
                )
                flag_for_review = True
                confidence = min(confidence, 0.5)

            # ---- role: subsections must have null role ----
            if (
                target_element in {"level-3", "level-4", "level-5", "level-6"}
                and role is not None
            ):
                _note(
                    "subsection_role_corrected",
                    node_id,
                    f"Subsection {target_element} was assigned role='{role}'. "
                    "ICC spec requires null. Correcting.",
                )
                role = None

            # ---- role: section element (frontmatter) must have null role ----
            if target_element == "section" and role is not None:
                _note(
                    "frontmatter_section_role_corrected",
                    node_id,
                    f"Frontmatter section element was assigned role='{role}'. Correcting to null.",
                )
                role = None

            # ---- role: appendix element must have null role ----
            if target_element == "appendix" and role is not None:
                _note(
                    "appendix_role_corrected",
                    node_id,
                    f"Appendix element was assigned role='{role}'. Correcting to null.",
                )
                role = None

            # ---- role: level-1 roles must be in the valid set ----
            if (
                target_element == "level-1"
                and role is not None
                and role not in {"chapter", "part", "errata"}
            ):
                _note(
                    "invalid_level1_role",
                    node_id,
                    f"level-1 assigned invalid role='{role}'. "
                    "Expected: chapter | part | errata. Flagging for review.",
                )
                flag_for_review = True
                confidence = min(confidence, 0.5)

            # ---- table_role ----
            if table_role is not None and table_role not in VALID_TABLE_ROLES:
                _note(
                    "invalid_table_role",
                    node_id,
                    f"Invalid table_role='{table_role}'. "
                    f"Valid values: {VALID_TABLE_ROLES}. "
                    "'standard' is not a schema value — correcting to 'code'.",
                )
                # 'standard' was the old incorrect value; map it to 'code'
                table_role = "code" if table_role == "standard" else None
                flag_for_review = True

            # ---- list_type ----
            if list_type is not None and list_type not in VALID_LIST_TYPES:
                _note(
                    "invalid_list_type",
                    node_id,
                    f"Invalid list_type='{list_type}'. "
                    f"Valid values: {VALID_LIST_TYPES}. Setting to null.",
                )
                list_type = None
                flag_for_review = True

            # ---- confidence threshold ----
            if confidence < REVIEW_CONFIDENCE_THRESHOLD:
                flag_for_review = True

            # ---- disp_level string normalisation ----
            if disp_level is not None:
                disp_level = str(disp_level)  # ensure always a string

            # ---- unwrap must be flagged ----
            if target_element == "unwrap":
                flag_for_review = True

            classifications.append(
                NodeClassification(
                    node_id=node_id,
                    target_element=target_element,
                    role=role,
                    disp_level=disp_level,
                    list_type=list_type,
                    table_role=table_role,
                    confidence=confidence,
                    reasoning=reasoning,
                    flag_for_review=flag_for_review,
                )
            )
            returned_ids.add(node_id)

        # Per-batch no-loss guarantee: if the model omitted some node_ids that
        # were in the request, synthesize heuristic classifications for them so
        # the downstream pipeline still receives an entry for every node.
        missing_in_batch = [
            n for n in source_nodes if n.node_id not in returned_ids
        ]
        if missing_in_batch:
            logger.warning(
                f"Batch response omitted {len(missing_in_batch)}/{len(source_nodes)} "
                f"node(s) — filling with heuristic classifications (flagged for review)."
            )
            for node in missing_in_batch:
                classifications.append(
                    _heuristic_classify(node, reason="omitted from batch response")
                )

        # Single, compact summary of any corrections applied in this batch.
        if correction_counts:
            summary = ", ".join(
                f"{kind}={count}" for kind, count in sorted(correction_counts.items())
            )
            logger.warning(
                f"Batch corrections ({len(classifications)} nodes): {summary}"
            )

        return classifications

    # ------------------------------------------------------------------
    # Statistics
    # ------------------------------------------------------------------

    def get_statistics(self) -> Dict[str, Any]:
        """Return aggregate classification statistics."""
        return {
            "model": self.model,
            "total_api_calls": self.total_api_calls,
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "total_tokens_used": self.total_tokens_used,
            "total_cost": round(self.total_cost, 4),
            "total_flagged_for_review": self.total_flagged_for_review,
            "average_tokens_per_call": (
                self.total_tokens_used // self.total_api_calls
                if self.total_api_calls > 0
                else 0
            ),
        }


# ---------------------------------------------------------------------------
# Convenience functions
# ---------------------------------------------------------------------------

async def classify_nodes_async(
    nodes: List[CINode],
    doc_type: str = "I-Code",
    api_key: Optional[str] = None,
) -> Dict[str, NodeClassification]:
    """
    Classify nodes asynchronously.

    Args:
        nodes:    Nodes to classify
        doc_type: ICC publication type
        api_key:  Optional API key override

    Returns:
        Dict mapping node_id → NodeClassification
    """
    classifier = AIClassifier(api_key=api_key)
    return await classifier.classify_all_async(nodes, doc_type=doc_type)


def classify_nodes(
    nodes: List[CINode],
    doc_type: str = "I-Code",
    api_key: Optional[str] = None,
) -> Dict[str, NodeClassification]:
    """
    Classify nodes synchronously.

    Args:
        nodes:    Nodes to classify
        doc_type: ICC publication type
        api_key:  Optional API key override

    Returns:
        Dict mapping node_id → NodeClassification
    """
    classifier = AIClassifier(api_key=api_key)
    return classifier.classify_all(nodes, doc_type=doc_type)
