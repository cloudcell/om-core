"""plan-09 unified set/seq ops — stage 4 verification tests.

Covers ADR-003 D3/D4: grouped-dim reorder semantics, and the
``_root_order_override`` deprecation (legacy field loads but is inert;
writer no longer emits it).
"""

from __future__ import annotations

import pytest

from lib_openm.api import Engine
from lib_openm.model import Workspace
from lib_openm.graph_mutation import (
    compute_dim_items_graph_order,
    sync_dim_items_from_graph,
)


def _engine_with_items(dim_type: str = "set", names=("a", "b", "c", "d")):
    ws = Workspace.create("W")
    eng = Engine(ws)
    dim = eng.create_dimension("D", dim_type=dim_type)
    for n in names:
        eng.create_dimension_item(dim.id, n)
    return ws, eng, dim


def _names(dim):
    return [it.name for it in dim.items]


def _ids_by_name(dim):
    return {it.name: it.id for it in dim.items}


class TestSeqReorderLegal:
    def test_seq_dim_reorder_accepted(self):
        ws, eng, dim = _engine_with_items(dim_type="seq", names=("y1", "y2", "y3"))
        it = _ids_by_name(dim)
        eng.set_dimension_item_order(dim.id, [it["y3"], it["y1"], it["y2"]])
        assert _names(dim) == ["y3", "y1", "y2"]

    def test_technical_dim_reorder_rejected(self):
        ws, eng, dim = _engine_with_items()
        at = ws.get_dimension("@")
        with pytest.raises(ValueError):
            eng.set_dimension_item_order("@", [it.id for it in at.items])

    def test_technical_dim_graph_ops_rejected(self):
        ws, eng, dim = _engine_with_items()
        with pytest.raises(ValueError):
            eng.create_group("@", "G", None, [])


class TestItemsGraphSync:
    def test_group_syncs_items(self):
        ws, eng, dim = _engine_with_items()
        it = _ids_by_name(dim)
        eng.create_group(dim.id, "G", None, [it["c"], it["a"]])
        assert _names(dim) == ["c", "a", "b", "d"]

    def test_seq_dim_group_syncs_items(self):
        ws, eng, dim = _engine_with_items(dim_type="seq", names=("y1", "y2", "y3"))
        it = _ids_by_name(dim)
        eng.create_group(dim.id, "G", None, [it["y3"], it["y1"]])
        assert _names(dim) == ["y3", "y1", "y2"]

    def test_move_between_groups_reparents(self):
        """D9: moving a grouped item into a new group detaches prior
        membership atomically — no PartialGroupMembership error."""
        ws, eng, dim = _engine_with_items()
        it = _ids_by_name(dim)
        g1 = eng.create_group(dim.id, "G1", None, [it["b"], it["c"]])
        g2 = eng.create_group(dim.id, "G2", None, [it["b"]])
        order = compute_dim_items_graph_order(dim.id, ws)
        assert order == [it.id for it in dim.items]

    def test_grouped_reorder_membership_wins(self):
        """D3: flat permutation reorders ungrouped roots; grouped items
        emit at their group's position."""
        ws, eng, dim = _engine_with_items()
        it = _ids_by_name(dim)
        eng.create_group(dim.id, "G", None, [it["a"], it["b"]])
        eng.set_dimension_item_order(dim.id, [it["d"], it["c"], it["a"], it["b"]])
        # Group G{a,b} stays at its root position; d,c reorder per the
        # permutation; items == flatten+tail invariant holds.
        order = compute_dim_items_graph_order(dim.id, ws)
        assert [i.id for i in dim.items] == order
        assert _names(dim) == ["a", "b", "d", "c"]

    def test_ungroup_syncs_items(self):
        ws, eng, dim = _engine_with_items()
        it = _ids_by_name(dim)
        gid = eng.create_group(dim.id, "G", None, [it["b"], it["c"]])
        eng.ungroup_items(dim.id, [it["b"]])
        order = compute_dim_items_graph_order(dim.id, ws)
        assert [i.id for i in dim.items] == order


class TestRootOrderOverrideDeprecation:
    def test_legacy_override_loads_inert(self):
        """A file carrying root_order_override loads the field but the
        consumer is gone — effective order ignores it (ADR-003 D4)."""
        ws, eng, dim = _engine_with_items()
        object.__setattr__(dim, "_root_order_override", {dim.items[0].id: 99, dim.items[1].id: 98})
        eff = eng._dimension_effective_order(dim.id)
        assert eff == [it.id for it in dim.items]

    def test_writer_omits_override(self):
        """Save path no longer writes root_order_override."""
        from lib_openm.persistence import _dimension_to_dict
        ws, eng, dim = _engine_with_items()
        object.__setattr__(dim, "_root_order_override", {dim.items[0].id: 5})
        result = _dimension_to_dict(dim)
        assert "root_order_override" not in result

    def test_reorder_clears_stale_override(self):
        ws, eng, dim = _engine_with_items()
        it = _ids_by_name(dim)
        object.__setattr__(dim, "_root_order_override", {it["a"]: 99})
        eng.set_dimension_item_order(dim.id, [it["d"], it["a"], it["b"], it["c"]])
        assert not getattr(dim, "_root_order_override", None)
        assert _names(dim) == ["d", "a", "b", "c"]
