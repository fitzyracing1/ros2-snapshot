"""Push parameters from a snapshot back onto a live system.

:func:`plan` is pure Python and unit-tested; :func:`execute` needs rclpy.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence

from .diff import fmt_value

# Plan statuses
SET = "set"  # live value differs; will be set
SAME = "same"  # already matches
NOT_ON_NODE = "not-declared"  # snapshot has it, live node does not (cannot set undeclared params)
NODE_MISSING = "node-missing"  # node is not running
UNREADABLE = "unreadable"  # live or snapshot parameters could not be read


@dataclass
class PlanItem:
    node: str
    name: str
    status: str
    current: Any = None
    target: Any = None

    def describe(self) -> str:
        if self.status == SET:
            return f"{self.node} {self.name}: {fmt_value(self.current)} -> {fmt_value(self.target)}"
        if self.status == NOT_ON_NODE:
            return f"{self.node} {self.name}: skipped, not declared on the running node"
        if self.status == NODE_MISSING:
            return f"{self.node}: skipped, node is not running"
        if self.status == UNREADABLE:
            return f"{self.node}: skipped, parameters could not be read"
        return f"{self.node} {self.name}: already {fmt_value(self.current)}"


def plan(
    snapshot_nodes: Mapping[str, Any],
    live_params: Mapping[str, Optional[Mapping[str, Any]]],
    nodes: Sequence[str] = (),
    ignore: Sequence[str] = (),
) -> List[PlanItem]:
    """Work out which parameters need setting.

    ``snapshot_nodes`` is ``snapshot["nodes"]``; ``live_params`` maps each
    running node to its current parameters (``None`` if unreadable).
    ``nodes`` optionally restricts to node-name globs; ``ignore`` skips
    ``node:param`` globs (e.g. ``*:use_sim_time``).
    """
    items: List[PlanItem] = []
    for node in sorted(snapshot_nodes):
        if nodes and not any(fnmatch.fnmatchcase(node, pat) for pat in nodes):
            continue
        wanted = (snapshot_nodes[node] or {}).get("parameters")
        if node not in live_params:
            items.append(PlanItem(node, "", NODE_MISSING))
            continue
        live = live_params[node]
        if wanted is None or live is None:
            items.append(PlanItem(node, "", UNREADABLE))
            continue
        for name in sorted(wanted):
            if any(fnmatch.fnmatchcase(f"{node}:{name}", pat) for pat in ignore):
                continue
            target = wanted[name]
            if target is None:  # PARAMETER_NOT_SET in the snapshot; nothing to push
                continue
            if name not in live:
                items.append(PlanItem(node, name, NOT_ON_NODE, None, target))
            elif live[name] == target and type(live[name]) is type(target):
                items.append(PlanItem(node, name, SAME, live[name], target))
            else:
                items.append(PlanItem(node, name, SET, live[name], target))
    return items


def execute(items: Sequence[PlanItem], graph: Any) -> Dict[str, Dict[str, Any]]:
    """Apply the SET items using a :class:`ros2_snapshot.capture.LiveGraph`.

    Returns ``{node: {param: (ok, reason)}}``.
    """
    by_node: Dict[str, Dict[str, Any]] = {}
    for item in items:
        if item.status == SET:
            by_node.setdefault(item.node, {})[item.name] = item.target
    results: Dict[str, Dict[str, Any]] = {}
    for node, values in sorted(by_node.items()):
        results[node] = graph.set_parameters(node, values)
    return results
