"""Tombstone ledger — deleted/unresolvable-component identity behind bare
``#REF!`` markers in rule text (error-tracking MVP, plan-20261213-1330--02).

Design points:

- Markers stay bare ``#REF!`` (old engines still parse); each tombstone
  lists the *sites* it serves as ``[rule_id, marker_byte_pos]`` pairs —
  ``marker_byte_pos`` is a UTF-8 byte offset in the stored rule expression.
- Created when rule text is rewritten to a marker (positional poison /
  attach mark-mode); dead-name refs (`Month.Feb` with Feb deleted) keep
  their names inline and need no tombstone.
- Persisted as the ``tombstones.json`` ``.omz`` member via
  ``serialize_tombstones`` / ``load_tombstones`` — never inside model.json.
- Load validation: sites that no longer land on a ``#REF!`` marker are
  pruned; a tombstone whose last site dies is pruned. External edits must
  not fault the load.
"""
from __future__ import annotations

import secrets
from typing import Any, Iterable


def new_tombstone_id() -> str:
    return "tb_" + secrets.token_hex(8)


def record_tombstone(
    ws: Any,
    component_kind: str,
    component_name: str | None,
    detail: str,
    sites: Iterable[tuple[str, int]],
) -> dict:
    """Create a tombstone serving the given (rule_id, marker_byte_pos) sites.

    If a tombstone for the same (component_kind, component_name) already
    exists, the sites merge into it — one cause, one group.
    """
    sites_list = [[rid, int(pos)] for rid, pos in sites]
    for t in ws.tombstones:
        if (t.get("component_kind") == component_kind
                and t.get("component_name") == component_name):
            existing = {(s[0], s[1]) for s in t.get("sites", [])}
            for s in sites_list:
                if (s[0], s[1]) not in existing:
                    t["sites"].append(s)
            return t
    t = {
        "id": new_tombstone_id(),
        "component_kind": component_kind,
        "component_name": component_name,
        "detail": detail,
        "sites": sites_list,
    }
    ws.tombstones.append(t)
    return t


def tombstone_for_site(ws: Any, rule_id: str, marker_byte_pos: int) -> dict | None:
    for t in ws.tombstones:
        for s in t.get("sites", []):
            if s[0] == rule_id and s[1] == marker_byte_pos:
                return t
    return None


def marker_positions(expr: str) -> list[int]:
    """UTF-8 byte offsets of every ``#REF!`` marker in a rule expression."""
    out: list[int] = []
    start = 0
    while True:
        i = expr.find("#REF!", start)
        if i < 0:
            break
        out.append(len(expr[:i].encode("utf-8")))
        start = i + 1
    return out


def relink_sites(ws: Any, rule_id: str, expr: str) -> None:
    """Re-link tombstone sites for a rule whose text changed: the rule's
    recorded sites (in recorded position order, across all tombstones)
    re-attach to the current markers positionally — n-th site gets the n-th
    live marker. Sites beyond the live-marker count die; a tombstone whose
    last site dies is pruned."""
    current = sorted(marker_positions(expr))
    holders: list[tuple[dict, int]] = []  # (tombstone, site index)
    for t in ws.tombstones:
        for idx, s in enumerate(t.get("sites", [])):
            if s[0] == rule_id:
                holders.append((t, idx))
    holders.sort(key=lambda h: h[0]["sites"][h[1]][1])
    it = iter(current)
    for t, idx in holders:
        nxt = next(it, None)
        t["sites"][idx] = [rule_id, nxt] if nxt is not None else None
    for t in list(ws.tombstones):
        sites = [s for s in t.get("sites", []) if s is not None]
        if len(sites) != len(t.get("sites", [])):
            if sites:
                t["sites"] = sites
            else:
                ws.tombstones.remove(t)


def drop_rule_sites(ws: Any, rule_id: str) -> None:
    """Rule deleted — every site it served dies; empty tombstones prune."""
    for t in list(ws.tombstones):
        sites = [s for s in t.get("sites", []) if s[0] != rule_id]
        if len(sites) != len(t.get("sites", [])):
            if sites:
                t["sites"] = sites
            else:
                ws.tombstones.remove(t)


_RECOVERED_DETAIL = "identity not recorded — recovered marker"


def ensure_marker_tombstones(ws: Any) -> None:
    """Rebuild anonymous tombstones for ``#REF!`` markers not claimed by any
    existing site — recovers problem identity after loading a model saved
    before the ledger existed (legacy .omz, plain model.json). A poisoned
    rule is a problem whether or not its cells have been evaluated; sites
    carry rule_id + marker byte pos so attribution still works.

    Slot classification mirrors the zig engine: ``#REF!::X`` → dead cube,
    ``#REF!.X`` → dead dim, ``D.#REF!`` → dead item in dim D, bare →
    unclassifiable. The deleted name is unrecoverable from text — anonymous
    names group all markers sharing a container (item markers per dim), the
    best available dedup. Idempotent: claimed sites are skipped; a real
    ``load`` replaces the anonymous ledger wholesale.
    """
    for rule in ws.rules.values():
        expr = getattr(rule, "expression", "") or ""
        if "#REF!" not in expr:
            continue
        expr_b = expr.encode("utf-8")
        for pos in marker_positions(expr):
            if tombstone_for_site(ws, rule.id, pos) is not None:
                continue
            if expr_b[pos + 5:pos + 7] == b"::":
                kind, name = "cube", "(deleted cube)"
            elif expr_b[pos + 5:pos + 6] == b".":
                kind, name = "dim", "(deleted dimension)"
            elif pos > 0 and expr_b[pos - 1:pos] == b".":
                # Container = the identifier run ending just before the dot —
                # "Month.#REF!", "Sales::Month.#REF!" → dim token "Month".
                i = pos - 1
                while i > 0 and (expr_b[i - 1:i].isalnum() or expr_b[i - 1:i] in (b"_", b"%")):
                    i -= 1
                cont = expr_b[i:pos - 1].decode("utf-8", "replace")
                kind = "item"
                name = f"{cont}.(deleted item)" if cont else "(deleted item)"
            else:
                kind, name = None, "(dead reference)"
            record_tombstone(ws, kind, name, _RECOVERED_DETAIL, [(rule.id, pos)])


def serialize(ws: Any) -> dict:
    return {
        "schema": "om.tombstones/1",
        "tombstones": [
            {
                "id": t["id"],
                "component_kind": t.get("component_kind"),
                "component_name": t.get("component_name"),
                "detail": t.get("detail", ""),
                "sites": [list(s) for s in t.get("sites", [])],
            }
            for t in ws.tombstones
        ],
    }


def load(ws: Any, payload: dict, rules_by_id: dict[str, Any]) -> int:
    """Install tombstones from a serialized payload, validating sites against
    actual rule text. Returns the number of tombstones installed."""
    ws.tombstones.clear()
    count = 0
    for t in (payload or {}).get("tombstones", []):
        sites: list[list] = []
        for s in t.get("sites", []):
            if len(s) != 2:
                continue
            rid, pos = s[0], s[1]
            r = rules_by_id.get(rid)
            if r is None:
                continue
            expr = getattr(r, "expression", "") or ""
            # The recorded byte offset must still land on a marker.
            expr_bytes = expr.encode("utf-8")
            if not (0 <= int(pos) < len(expr_bytes)
                    and expr_bytes[int(pos):int(pos) + 5] == b"#REF!"):
                continue
            sites.append([rid, int(pos)])
        if not sites:
            continue  # last site died — prune the tombstone
        ws.tombstones.append({
            "id": t.get("id") or new_tombstone_id(),
            "component_kind": t.get("component_kind"),
            "component_name": t.get("component_name"),
            "detail": t.get("detail", ""),
            "sites": sites,
        })
        count += 1
    return count
