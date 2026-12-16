"""Data models for rule evaluation."""
from __future__ import annotations

from dataclasses import dataclass


# Dimension item selectors (Stage 1, plan-20261211-0930--01): sentinel
# values stored in ``addr_mask`` slots. A sentinel is resolved against the
# dimension's *current* DET/AGG classification at match/eval time — never
# expanded to item ids at rule-set time — so membership stays live across
# outline mutations. Item ids never contain '%', so the sentinels cannot
# collide with a real id.
MASK_SELECTOR_DET = "%DET"
MASK_SELECTOR_AGG = "%AGG"
MASK_SELECTOR_TOKENS = frozenset({MASK_SELECTOR_DET, MASK_SELECTOR_AGG})


def is_selector_token(value: object) -> bool:
    """True if ``value`` is a %DET/%AGG mask sentinel (any spelling case)."""
    return isinstance(value, str) and value.strip().upper() in MASK_SELECTOR_TOKENS


@dataclass(frozen=True)
class Rule:
    """A rule applied to some subset of a cube's address space.

    Rules are defined by an ``addr_mask`` that records constraints across all
    dimensions. The mask is aligned to ``Cube.dimension_ids`` for the owning cube:

    - ``None``   → wildcard on that dimension (rule applies to all items)
    - ``item_id`` → rule only applies when that dimension's item matches
    - ``%DET``/``%AGG`` sentinel → rule applies when the item's DET/AGG
      classification matches at eval time (see MASK_SELECTOR_TOKENS)
    """

    id: str
    cube_id: str
    expression: str
    addr_mask: tuple[str | None, ...] | None = None
    # Original parsed targets preserving sequential keywords like [THIS], [PREV]
    targets: tuple[tuple[str, str], ...] | None = None
    # True if this is an anchored rule - uses default items for new dimensions
    is_anchored: bool = False


