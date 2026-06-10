"""
Canonical Intermediate (CI) Node Models

Pydantic models representing the normalized intermediate structure
between XML v1.0 (source) and XML v2.0 (target).

The CI tree decouples parsing from transformation, making the pipeline
easier to test, debug, and modify.
"""

from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


class NodeType(str, Enum):
    """Type of CI node."""
    
    STRUCTURAL = "structural"  # Block-level elements (section, div, etc.)
    INLINE = "inline"  # Inline elements (span, emphasis, etc.)
    METADATA = "metadata"  # Metadata elements (title, label, number)
    CONTENT = "content"  # Text content nodes
    IMAGE = "image"  # Image elements
    TABLE = "table"  # Table elements
    LIST = "list"  # List elements
    LIST_ITEM = "list_item"  # List item elements


class ListType(str, Enum):
    """Type of list in XML v2.0."""
    
    DISC = "disc"  # Bullet list (default)
    CUSTOM = "custom"  # Custom labels (A., 1., etc.)
    NONE = "none"  # No markers
    WHERE = "where"  # Where-list (definitions)


class TableRole(str, Enum):
    """Role attribute for table elements."""

    CODE = "code"      # Formal table with a number
    INFORMAL = "informal"  # Table without a number (ICC schema §8.1)
    NONE = None        # No specific role


class TitleInfo(BaseModel):
    """
    Title information extracted from heading elements.
    
    Example from XML v1.0:
        <h2>
            <span class="label">CHAPTER</span>
            <span class="number">8</span>
            <span class="chapter_title">INTERIOR FINISHES</span>
        </h2>
    
    Maps to:
        TitleInfo(label="CHAPTER", number="8", title="INTERIOR FINISHES")
    """
    
    label: Optional[str] = Field(
        default=None,
        description="Label (CHAPTER, SECTION, etc.)",
    )
    
    number: Optional[str] = Field(
        default=None,
        description="Number (8, 801.1, etc.)",
    )
    
    title: Optional[str] = Field(
        default=None,
        description="Title text",
    )
    
    correlated_number: Optional[str] = Field(
        default=None,
        description="Correlated number (e.g., E802.1 for section 802.1)",
    )
    
    subtitle: Optional[str] = Field(
        default=None,
        description="Subtitle (if present)",
    )


class CINode(BaseModel):
    """
    Canonical Intermediate Node.
    
    Represents a single node in the normalized tree structure.
    Contains both source information (from XML v1.0) and target
    information (for XML v2.0) added during classification.
    """
    
    # ==============================================================================
    # Node Identity
    # ==============================================================================
    
    node_id: str = Field(
        ...,
        description="Unique node identifier (e.g., 'n001')",
    )
    
    node_type: NodeType = Field(
        ...,
        description="Type of node",
    )
    
    # ==============================================================================
    # Source Information (from XML v1.0)
    # ==============================================================================
    
    source_tag: str = Field(
        ...,
        description="Original tag name (e.g., 'section', 'div', 'span')",
    )
    
    source_classes: List[str] = Field(
        default_factory=list,
        description="CSS classes from source element",
    )
    
    source_attrs: Dict[str, str] = Field(
        default_factory=dict,
        description="Original attributes (id, class, etc.)",
    )
    
    # ==============================================================================
    # Content
    # ==============================================================================
    
    text_content: Optional[str] = Field(
        default=None,
        description="Text content (for text nodes and inline elements)",
    )
    
    title_info: Optional[TitleInfo] = Field(
        default=None,
        description="Extracted title information (for headings)",
    )
    
    # ==============================================================================
    # Structure
    # ==============================================================================
    
    children: List["CINode"] = Field(
        default_factory=list,
        description="Child nodes",
    )
    
    parent_id: Optional[str] = Field(
        default=None,
        description="Parent node ID (for traversal)",
    )
    
    nesting_level: int = Field(
        default=0,
        description="Nesting depth from root",
    )
    
    # ==============================================================================
    # Target Information (added by AI classification)
    # ==============================================================================
    
    target_element: Optional[str] = Field(
        default=None,
        description="Target XML v2.0 element name (e.g., 'level-1', 'level-2')",
    )
    
    role: Optional[str] = Field(
        default=None,
        description="Semantic role attribute (e.g., 'chapter', 'appendix')",
    )
    
    disp_level: Optional[str] = Field(
        default=None,
        description="Display level for lists (e.g., '1', '2')",
    )
    
    list_type: Optional[ListType] = Field(
        default=None,
        description="Type of list (for list elements)",
    )
    
    table_role: Optional[TableRole] = Field(
        default=None,
        description="Role for table elements",
    )
    
    # ==============================================================================
    # Classification Metadata
    # ==============================================================================
    
    classification_confidence: Optional[float] = Field(
        default=None,
        description="AI classification confidence (0.0-1.0)",
        ge=0.0,
        le=1.0,
    )
    
    classification_reasoning: Optional[str] = Field(
        default=None,
        description="AI reasoning for classification decision",
    )

    flag_for_review: bool = Field(
        default=False,
        description="True if AI classification is uncertain and needs human review",
    )

    # ==============================================================================
    # Validation
    # ==============================================================================
    
    @field_validator("source_classes", mode="before")
    @classmethod
    def parse_classes(cls, v: Any) -> List[str]:
        """Parse class attribute into list."""
        if isinstance(v, str):
            return [c.strip() for c in v.split() if c.strip()]
        return v if v is not None else []
    
    @field_validator("node_id")
    @classmethod
    def validate_node_id(cls, v: str) -> str:
        """Validate node ID format."""
        if not v:
            raise ValueError("node_id cannot be empty")
        return v
    
    # ==============================================================================
    # Helper Methods
    # ==============================================================================
    
    def add_child(self, child: "CINode") -> None:
        """Add a child node."""
        child.parent_id = self.node_id
        child.nesting_level = self.nesting_level + 1
        self.children.append(child)
    
    def has_children(self) -> bool:
        """Check if node has children."""
        return len(self.children) > 0
    
    def is_classified(self) -> bool:
        """Check if node has been classified by AI."""
        return self.target_element is not None
    
    def get_source_id(self) -> Optional[str]:
        """Get source element ID."""
        return self.source_attrs.get("id")
    
    def has_class(self, class_name: str) -> bool:
        """Check if node has specific CSS class."""
        return class_name in self.source_classes
    
    def collect_all_nodes(self) -> List["CINode"]:
        """
        Collect all nodes in the tree (depth-first traversal).
        
        Returns:
            List of all nodes including this node and all descendants
        """
        nodes = [self]
        for child in self.children:
            nodes.extend(child.collect_all_nodes())
        return nodes
    
    def to_dict(self, include_children: bool = True) -> Dict[str, Any]:
        """
        Convert to dictionary for AI API calls.
        
        Args:
            include_children: Whether to include children in output
            
        Returns:
            Dictionary representation suitable for JSON serialization
        """
        data = {
            "node_id": self.node_id,
            "node_type": self.node_type if isinstance(self.node_type, str) else self.node_type.value,
            "source_tag": self.source_tag,
            "source_classes": self.source_classes,
            "nesting_level": self.nesting_level,
        }
        
        if self.title_info:
            data["title_info"] = self.title_info.model_dump(exclude_none=True)
        
        if self.text_content:
            data["text_content"] = self.text_content[:200]  # Truncate for API
        
        if include_children and self.children:
            data["children_count"] = len(self.children)
        
        return data
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True


# ==============================================================================
# Classification Request/Response Models
# ==============================================================================


class ClassificationRequest(BaseModel):
    """Request model for AI classification."""
    
    nodes: List[Dict[str, Any]] = Field(
        ...,
        description="List of CI nodes to classify (as dictionaries)",
    )
    
    context: Optional[str] = Field(
        default=None,
        description="Additional context for classification",
    )


class NodeClassification(BaseModel):
    """Classification result for a single node."""
    
    node_id: str = Field(
        ...,
        description="Node identifier",
    )
    
    target_element: str = Field(
        ...,
        description="Target XML v2.0 element",
    )
    
    role: Optional[str] = Field(
        default=None,
        description="Semantic role attribute",
    )
    
    disp_level: Optional[str] = Field(
        default=None,
        description="Display level for lists",
    )
    
    list_type: Optional[ListType] = Field(
        default=None,
        description="List type",
    )
    
    table_role: Optional[TableRole] = Field(
        default=None,
        description="Table role",
    )
    
    confidence: float = Field(
        default=1.0,
        description="Classification confidence",
        ge=0.0,
        le=1.0,
    )
    
    reasoning: Optional[str] = Field(
        default=None,
        description="Reasoning for classification",
    )

    flag_for_review: bool = Field(
        default=False,
        description="True if classification is uncertain and needs human review",
    )


class ClassificationResponse(BaseModel):
    """Response model from AI classification."""
    
    classifications: List[NodeClassification] = Field(
        ...,
        description="Classification results for each node",
    )
    
    total_tokens: Optional[int] = Field(
        default=None,
        description="Total tokens used in API call",
    )
    
    cost: Optional[float] = Field(
        default=None,
        description="Estimated cost of API call in USD",
    )


# Rebuild CINode model to resolve forward references
CINode.model_rebuild()
