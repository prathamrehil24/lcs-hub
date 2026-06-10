"""
Pipeline package.

Contains the 6-stage conversion pipeline:
1. Parse    - XML v1.0 parsing
2. Normalize - Create Canonical Intermediate (CI) tree
3. Classify  - AI-powered element classification (GPT-5 Mini)
4. Transform - Build XML v2.0 structure (lxml)
5. Enrich   - Rule-based structural enrichment (no AI — deterministic fixes)
6. Validate  - XSD and Schematron validation
"""

from .parser import XMLParser, XMLParserError, parse_xml
from .normalizer import XMLNormalizer, NormalizerError, normalize_xml
from .classifier import AIClassifier, ClassifierError, classify_nodes, classify_nodes_async
from .transformer import XMLTransformer, TransformerError, transform_to_xml_v2
from .enricher import XMLEnricher, EnricherError, EnrichmentReport, enrich_xml
from .validator import XMLValidator, ValidatorError, validate_xml_file, validate_xml_string
from .orchestrator import (
    ConversionOrchestrator,
    OrchestratorError,
    PipelineState,
    convert_xml_file,
    convert_xml_string,
)

__all__ = [
    # Parser
    "XMLParser",
    "XMLParserError",
    "parse_xml",
    # Normalizer
    "XMLNormalizer",
    "NormalizerError",
    "normalize_xml",
    # Classifier
    "AIClassifier",
    "ClassifierError",
    "classify_nodes",
    "classify_nodes_async",
    # Transformer
    "XMLTransformer",
    "TransformerError",
    "transform_to_xml_v2",
    # Enricher
    "XMLEnricher",
    "EnricherError",
    "EnrichmentReport",
    "enrich_xml",
    # Validator
    "XMLValidator",
    "ValidatorError",
    "validate_xml_file",
    "validate_xml_string",
    # Orchestrator
    "ConversionOrchestrator",
    "OrchestratorError",
    "PipelineState",
    "convert_xml_file",
    "convert_xml_string",
]
