"""Pure-Python comparison of two snapshots (no ROS needed)."""

from __future__ import annotations

import fnmatch
import json
import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from .snapshot import NODE_SECTIONS, normalize

# Display order and headings for change categories.
CATEGORIES = (
    ("node", "Nodes"),
    ("parameter", "Parameters"),
    ("connection", "Connections"),
    ("topic", "Topics"),
    ("qos", "QoS"),
)

_VERBS = {
    "publishers": "publishes",
    "subscribers": "subscribes to",
    "services": "provides service",
    "service_clients": "calls service",
    "action_servers": "provides action",
    "action_clients": "calls action",
}

_MISSING = object()


def fmt_value(value: Any) -> str:
    """Render a parameter/QoS value compactly and unambiguously."""
    if value is None:
        return "null"
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def same_value(a: Any, b: Any) -> bool:
    """Parameter equality that treats NaN as equal to NaN and keeps types strict.

    ``float('nan') != float('nan')`` in Python, so a snapshot of a node with a
    NaN parameter (common for "unset" joint limits) would otherwise always
    differ from itself. Types must match too, so ``1`` vs ``1.0`` or ``True``
    vs ``1`` are still reported (ROS parameters are strongly typed).
    """
    if type(a) is not type(b):
        return False
    if isinstance(a, float):
        return a == b or (math.isnan(a) and math.isnan(b))
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(same_value(x, y) for x, y in zip(a, b))
    if isinstance(a, Mapping):
        return set(a) == set(b) and all(same_value(a[k], b[k]) for k in a)
    return a == b


def _types(types: Sequence[str]) -> str:
    return ", ".join(types) if types else "?"


@dataclass
class Change:
    category: str  # node | parameter | connection | topic | qos
    action: str  # added | removed | changed
    path: str  # stable identifier usable with --ignore globs
    message: str  # plain-English description
    old: Any = None
    new: Any = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DiffResult:
    changes: List[Change]
    a_meta: Dict[str, Any]
    b_meta: Dict[str, Any]

    @property
    def identical(self) -> bool:
        return not self.changes

    def by_category(self) -> Dict[str, List[Change]]:
        out: Dict[str, List[Change]] = {c: [] for c, _ in CATEGORIES}
        for ch in self.changes:
            out.setdefault(ch.category, []).append(ch)
        return out

    def summary(self) -> Dict[str, int]:
        return {cat: len(items) for cat, items in self.by_category().items() if items}


def _node_brief(node: Mapping[str, Any]) -> str:
    parts = []
    params = node.get("parameters")
    if params is not None:
        parts.append(f"{len(params)} param{'s' if len(params) != 1 else ''}")
    for section in ("publishers", "subscribers", "action_servers", "action_clients"):
        names = sorted(node.get(section) or {})
        if names:
            parts.append(f"{_VERBS[section]} {', '.join(names)}")
    return "; ".join(parts)


def _diff_nodes(a: Mapping[str, Any], b: Mapping[str, Any]) -> Iterable[Change]:
    for name in sorted(set(a) | set(b)):
        if name not in a:
            brief = _node_brief(b[name])
            yield Change("node", "added", f"node:{name}", f"node {name} added" + (f" ({brief})" if brief else ""))
            continue
        if name not in b:
            brief = _node_brief(a[name])
            yield Change("node", "removed", f"node:{name}", f"node {name} removed" + (f" (was: {brief})" if brief else ""))
            continue
        yield from _diff_params(name, a[name].get("parameters"), b[name].get("parameters"))
        for section in NODE_SECTIONS:
            yield from _diff_connections(name, section, a[name].get(section) or {}, b[name].get(section) or {})


def _diff_params(node: str, pa: Optional[Mapping[str, Any]], pb: Optional[Mapping[str, Any]]) -> Iterable[Change]:
    if pa is None and pb is None:
        return
    if pa is None or pb is None:
        which = "before" if pa is None else "after"
        yield Change(
            "parameter",
            "changed",
            f"param:{node}:*",
            f"{node} parameters could not be read in the {which} snapshot, so they were not compared",
        )
        return
    for key in sorted(set(pa) | set(pb)):
        old, new = pa.get(key, _MISSING), pb.get(key, _MISSING)
        path = f"param:{node}:{key}"
        if old is _MISSING:
            yield Change("parameter", "added", path, f"{node} param {key} added = {fmt_value(new)}", None, new)
        elif new is _MISSING:
            yield Change("parameter", "removed", path, f"{node} param {key} removed (was {fmt_value(old)})", old, None)
        elif not same_value(old, new):
            yield Change("parameter", "changed", path, f"{node} param {key}: {fmt_value(old)} -> {fmt_value(new)}", old, new)


def _diff_connections(node: str, section: str, a: Mapping[str, Any], b: Mapping[str, Any]) -> Iterable[Change]:
    verb = _VERBS[section]
    for name in sorted(set(a) | set(b)):
        path = f"{section}:{node}:{name}"
        if name not in a:
            yield Change("connection", "added", path, f"{node} now {verb} {name} [{_types(b[name])}]", None, b[name])
        elif name not in b:
            yield Change("connection", "removed", path, f"{node} no longer {verb} {name} [{_types(a[name])}]", a[name], None)
        elif list(a[name]) != list(b[name]):
            yield Change(
                "connection",
                "changed",
                path,
                f"{node} {verb} {name} with type {_types(b[name])} (was {_types(a[name])})",
                a[name],
                b[name],
            )


def _diff_topics(a: Mapping[str, Any], b: Mapping[str, Any]) -> Iterable[Change]:
    for name in sorted(set(a) | set(b)):
        path = f"topic:{name}"
        if name not in a:
            yield Change("topic", "added", path, f"topic {name} added [{_types(b[name]['types'])}]", None, b[name]["types"])
            continue
        if name not in b:
            yield Change("topic", "removed", path, f"topic {name} removed [{_types(a[name]['types'])}]", a[name]["types"], None)
            continue
        ta, tb = a[name]["types"], b[name]["types"]
        if ta != tb:
            yield Change("topic", "changed", path, f"topic {name} type: {_types(ta)} -> {_types(tb)}", ta, tb)
        for role in ("publishers", "subscribers"):
            ea, eb = a[name].get(role) or {}, b[name].get(role) or {}
            # Endpoints appearing/disappearing are reported as node connection
            # changes; here we only compare QoS of endpoints present in both.
            for endpoint in sorted(set(ea) & set(eb)):
                qa, qb = ea[endpoint] or {}, eb[endpoint] or {}
                for key in sorted(set(qa) | set(qb)):
                    old, new = qa.get(key), qb.get(key)
                    if old != new:
                        yield Change(
                            "qos",
                            "changed",
                            f"qos:{name}:{role[:-1]}:{endpoint}:{key}",
                            f"topic {name} {role[:-1]} {endpoint} qos {key}: {fmt_value(old)} -> {fmt_value(new)}",
                            old,
                            new,
                        )


def diff(a: Mapping[str, Any], b: Mapping[str, Any], ignore: Sequence[str] = ()) -> DiffResult:
    """Compare snapshot ``a`` (before) with ``b`` (after).

    ``ignore`` is a list of glob patterns matched against each change's
    ``path`` (e.g. ``param:*:use_sim_time`` or ``node:/rviz*``).
    """
    a, b = normalize(a), normalize(b)
    changes = list(_diff_nodes(a["nodes"], b["nodes"])) + list(_diff_topics(a["topics"], b["topics"]))
    if ignore:
        changes = [c for c in changes if not any(fnmatch.fnmatchcase(c.path, pat) for pat in ignore)]
    order = {cat: i for i, (cat, _) in enumerate(CATEGORIES)}
    changes.sort(key=lambda c: order.get(c.category, len(order)))  # stable: keeps per-category order
    return DiffResult(changes, dict(a.get("metadata") or {}), dict(b.get("metadata") or {}))
