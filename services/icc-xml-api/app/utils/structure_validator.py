"""
Post-Classification Structural Validator

Checks the classified CI tree for cross-node structural coherence BEFORE the
transform stage runs.  Each check catches a class of AI classification errors
that are invisible to per-node schema validation but will either crash the
transformer or produce XSD/Schematron failures at the very end.

Checks performed:
  1. level_gap              — level-N appears under level-M where N > M+1
  2. missing_legis_section  — a chapter has no legis-section anywhere in its subtree
  3. multi_level_legis_section — legis-section role appears at >1 distinct level within one chapter
  4. misplaced_appendix     — appendix element nested inside a chapter (must be at body level)
  5. misplaced_frontmatter_section — target_element="section" (frontmatter type) inside a body chapter

Severity model:
  error   — will definitely cause transform failure or XSD/Schematron errors
  warning — suspicious but may be valid in edge cases (Parts nesting, non-standard layout)

Usage:
    from app.utils.structure_validator import check_classified_tree
    result = check_classified_tree(ci_root)
    if result.has_errors:
        logger.error(f"Structure: {result.error_count} errors, {result.warning_count} warnings")
    stats = result.to_dict()   # merged into pipeline stats["structure_check"]
"""

from dataclasses import dataclass, field
from typing import List, Optional

from app.models import CINode


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class StructureIssue:
    node_id: str
    issue_type: str   # see module docstring for valid values
    severity: str     # "error" | "warning"
    description: str
    parent_id: Optional[str] = None


@dataclass
class StructureCheckResult:
    issues: List[StructureIssue] = field(default_factory=list)
    repair_summary: dict = field(default_factory=dict)

    @property
    def error_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "warning")

    @property
    def has_errors(self) -> bool:
        return self.error_count > 0

    @property
    def has_issues(self) -> bool:
        return len(self.issues) > 0

    def to_dict(self) -> dict:
        by_type: dict = {}
        for i in self.issues:
            by_type[i.issue_type] = by_type.get(i.issue_type, 0) + 1
        return {
            "total_issues": len(self.issues),
            "errors": self.error_count,
            "warnings": self.warning_count,
            "by_type": by_type,
            "repair_summary": self.repair_summary,
            "issues": [
                {
                    "node_id": i.node_id,
                    "issue_type": i.issue_type,
                    "severity": i.severity,
                    "description": i.description,
                    **({"parent_id": i.parent_id} if i.parent_id else {}),
                }
                for i in self.issues
            ],
        }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def check_classified_tree(root: CINode) -> StructureCheckResult:
    """
    Run all structural checks against a fully-classified CI tree.

    Args:
        root: Root node of the classified CI tree (output of classify stage).

    Returns:
        StructureCheckResult with all issues found.
    """
    result = StructureCheckResult()

    # Walk once per check type (each is O(n) and very fast — <1 ms on any real doc)
    _check_level_gaps(root, parent_level=0, issues=result.issues)
    _find_chapters_and_check_legis(root, result.issues)
    _check_appendix_placement(root, inside_chapter=False, issues=result.issues)
    _check_section_placement(root, in_body=False, issues=result.issues)

    return result


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _level_num(target_element: Optional[str]) -> Optional[int]:
    """Return the integer level for a level-N element, None for everything else."""
    if target_element and target_element.startswith("level-"):
        try:
            return int(target_element[6:])
        except ValueError:
            return None
    return None


def _node_label(node: CINode) -> str:
    """Return a human-readable label for use in issue descriptions."""
    if node.title_info:
        parts = [p for p in [node.title_info.number, node.title_info.title] if p]
        if parts:
            return " ".join(parts[:2])  # number + title, truncated to 2 tokens
    return node.node_id


# ---------------------------------------------------------------------------
# Check 1 — level gaps
# ---------------------------------------------------------------------------

def _check_level_gaps(
    node: CINode,
    parent_level: int,
    issues: List[StructureIssue],
) -> None:
    """
    Depth-first walk tracking the nearest level-N ancestor.

    parent_level=0 means we are not yet inside any level-N element.
    Only flags gaps when inside an established level context (parent_level > 0)
    to avoid false positives for the first level-N encountered from the root.
    """
    lnum = _level_num(node.target_element)

    if lnum is not None:
        if parent_level > 0 and lnum > parent_level + 1:
            gap = lnum - parent_level - 1
            issues.append(StructureIssue(
                node_id=node.node_id,
                issue_type="level_gap",
                severity="error",
                description=(
                    f"level-{lnum} appears directly under level-{parent_level} "
                    f"— missing {gap} intermediate level{'s' if gap > 1 else ''} "
                    f"('{_node_label(node)}')"
                ),
                parent_id=node.parent_id,
            ))
        next_level = lnum
    else:
        next_level = parent_level

    for child in node.children:
        _check_level_gaps(child, next_level, issues)


# ---------------------------------------------------------------------------
# Check 2 & 3 — legis-section presence and uniqueness per chapter
# ---------------------------------------------------------------------------

def _find_chapters_and_check_legis(root: CINode, issues: List[StructureIssue]) -> None:
    """Find every node with role='chapter' at any level and validate its subtree."""
    _walk_for_chapters(root, issues)


def _walk_for_chapters(node: CINode, issues: List[StructureIssue]) -> None:
    if node.role == "chapter":
        _check_chapter_legis(node, issues)
    # Always recurse — chapters can be nested inside parts (Standards docs)
    for child in node.children:
        _walk_for_chapters(child, issues)


def _check_chapter_legis(chapter: CINode, issues: List[StructureIssue]) -> None:
    """
    Within a single chapter subtree:
      - At least one descendant must have role='legis-section'  (error if missing)
      - role='legis-section' must appear at only one distinct level number (warning if multiple)
    """
    legis_nodes: List[CINode] = []
    _collect_legis_nodes(chapter, legis_nodes)

    if not legis_nodes:
        issues.append(StructureIssue(
            node_id=chapter.node_id,
            issue_type="missing_legis_section",
            severity="error",
            description=(
                f"Chapter '{_node_label(chapter)}' has no descendant with "
                "role='legis-section' — ICC schema requires it on the first section level"
            ),
        ))
        return

    levels_used = {_level_num(n.target_element) for n in legis_nodes}
    levels_used.discard(None)
    if len(levels_used) > 1:
        issues.append(StructureIssue(
            node_id=chapter.node_id,
            issue_type="multi_level_legis_section",
            severity="warning",
            description=(
                f"Chapter '{_node_label(chapter)}' has role='legis-section' at "
                f"multiple level numbers: {sorted(levels_used)} — "
                "should only appear at one consistent level within a chapter"
            ),
        ))


def _collect_legis_nodes(node: CINode, result: List[CINode]) -> None:
    for child in node.children:
        if child.role == "legis-section":
            result.append(child)
        _collect_legis_nodes(child, result)


# ---------------------------------------------------------------------------
# Check 4 — misplaced appendix
# ---------------------------------------------------------------------------

def _check_appendix_placement(
    node: CINode,
    inside_chapter: bool,
    issues: List[StructureIssue],
) -> None:
    """
    Appendix elements must be at the body level (siblings of chapters).
    An appendix nested inside a chapter is always wrong.
    """
    if node.target_element == "appendix" and inside_chapter:
        issues.append(StructureIssue(
            node_id=node.node_id,
            issue_type="misplaced_appendix",
            severity="warning",
            description=(
                f"appendix '{_node_label(node)}' is nested inside a chapter — "
                "appendices must appear at the body level alongside chapters"
            ),
            parent_id=node.parent_id,
        ))

    # Track when we enter a chapter or part (both mark the body structure)
    is_body_container = (
        node.target_element in ("level-1", "level-2", "level-3",
                                "level-4", "level-5", "level-6")
        and node.role in ("chapter", "part")
    )
    for child in node.children:
        _check_appendix_placement(child, inside_chapter or is_body_container, issues)


# ---------------------------------------------------------------------------
# Check 5 — misplaced frontmatter section
# ---------------------------------------------------------------------------

def _check_section_placement(
    node: CINode,
    in_body: bool,
    issues: List[StructureIssue],
) -> None:
    """
    target_element='section' is the frontmatter type (preface, foreword, intro).
    It must not appear inside a body-level chapter or part.
    """
    if node.target_element == "section" and in_body:
        issues.append(StructureIssue(
            node_id=node.node_id,
            issue_type="misplaced_frontmatter_section",
            severity="warning",
            description=(
                f"frontmatter section '{_node_label(node)}' appears inside a body "
                "chapter or part — target_element='section' is reserved for frontmatter "
                "(preface, foreword, introduction)"
            ),
            parent_id=node.parent_id,
        ))

    # Body starts when we enter a chapter or part at any level
    enters_body = (
        node.role in ("chapter", "part")
        and _level_num(node.target_element) is not None
    )
    for child in node.children:
        _check_section_placement(child, in_body or enters_body, issues)


# ---------------------------------------------------------------------------
# Auto-repair — fill in missing legis-section roles
# ---------------------------------------------------------------------------

def repair_structure(root: CINode) -> dict:
    """
    Best-effort, in-place repair of common AI-classification omissions BEFORE
    the structural validator runs.

    Currently fixes:
      - missing_legis_section: for every chapter whose subtree contains zero
        nodes with role='legis-section', promote the FIRST descendant whose
        target_element is "level-N" (N = chapter_level + 1) and whose role is
        currently empty to role='legis-section'. If no such candidate exists
        the chapter is left alone (the validator will still log a warning,
        which is correct behaviour because that chapter genuinely has no
        section structure to mark).
      - level_gap: when a level-N node is placed directly under level-M with
        N > M+1, shift the offending node AND every level-K descendant in its
        subtree down by ``N - (M+1)`` so that the hierarchy is contiguous.
        This preserves relative depth (a level-5 grandchild becomes the same
        number of steps below the repaired ancestor as before).

    Returns:
        dict summary with counts and affected node IDs so the orchestrator can
        include it in pipeline stats.
    """
    promoted: list = []
    level_shifts: list = []

    def _walk(node: CINode) -> None:
        if node.role == "chapter":
            _repair_chapter(node, promoted)
        for child in node.children:
            _walk(child)

    _walk(root)

    # Repair level gaps AFTER role-based repairs so target_element changes do
    # not invalidate the legis-section promotion logic above.
    _repair_level_gaps(root, parent_level=0, shifts=level_shifts)

    return {
        "legis_section_promotions": len(promoted),
        "promoted_node_ids": promoted,
        "level_gap_repairs": len(level_shifts),
        "level_gap_shifted_nodes": level_shifts,
    }


def _repair_chapter(chapter: CINode, promoted: list) -> None:
    """Promote the first eligible descendant of a chapter to legis-section."""
    # Skip if chapter already has at least one legis-section in its subtree
    existing: list = []
    _collect_legis_nodes(chapter, existing)
    if existing:
        return

    chapter_level = _level_num(chapter.target_element)
    if chapter_level is None:
        return  # cannot determine the expected child level — leave alone

    target_level = chapter_level + 1

    candidate = _find_first_promotable(chapter, target_level)
    if candidate is None:
        # Fall back: any level-N descendant deeper than chapter_level with
        # empty role. Some sources nest sections one extra level.
        candidate = _find_first_promotable_any(chapter, chapter_level)
    if candidate is None:
        return

    candidate.role = "legis-section"
    promoted.append(candidate.node_id)


def _find_first_promotable(node: CINode, target_level: int) -> Optional[CINode]:
    """Depth-first search for the first level-N child with no role yet."""
    for child in node.children:
        lnum = _level_num(child.target_element)
        if lnum == target_level and not child.role:
            return child
        # Recurse so we still find candidates nested under containers like Parts
        found = _find_first_promotable(child, target_level)
        if found is not None:
            return found
    return None


def _find_first_promotable_any(node: CINode, parent_level: int) -> Optional[CINode]:
    """Fallback: first level-N descendant where N > parent_level and role empty."""
    for child in node.children:
        lnum = _level_num(child.target_element)
        if lnum is not None and lnum > parent_level and not child.role:
            return child
        found = _find_first_promotable_any(child, parent_level)
        if found is not None:
            return found
    return None


def _repair_level_gaps(
    node: CINode,
    parent_level: int,
    shifts: list,
) -> None:
    """
    Walk the tree depth-first and close gaps in the level-N hierarchy.

    Mirrors :func:`_check_level_gaps`: when a level-N child appears under a
    level-M ancestor with ``N > M+1``, decrement every level-K element in the
    offending subtree (for K >= N) by the offset ``N - (M+1)`` so the local
    structure becomes contiguous (M, M+1, M+2, ...).
    """
    lnum = _level_num(node.target_element)

    if lnum is not None:
        if parent_level > 0 and lnum > parent_level + 1:
            offset = lnum - parent_level - 1
            _shift_subtree_levels(node, threshold=lnum, offset=offset, shifts=shifts)
            # The node we just shifted is now at parent_level + 1
            next_level = parent_level + 1
        else:
            next_level = lnum
    else:
        next_level = parent_level

    for child in node.children:
        _repair_level_gaps(child, next_level, shifts)


def _shift_subtree_levels(
    node: CINode,
    threshold: int,
    offset: int,
    shifts: list,
) -> None:
    """Decrement ``target_element`` for every level-K node in subtree where K >= threshold."""
    lnum = _level_num(node.target_element)
    if lnum is not None and lnum >= threshold:
        new_level = max(1, lnum - offset)
        if new_level != lnum:
            node.target_element = f"level-{new_level}"
            shifts.append({"node_id": node.node_id, "from": lnum, "to": new_level})
    for child in node.children:
        _shift_subtree_levels(child, threshold, offset, shifts)
