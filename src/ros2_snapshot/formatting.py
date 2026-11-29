"""Render a DiffResult as text, JSON or Markdown (no ROS needed)."""

from __future__ import annotations

import json
from typing import Any, Dict

from .diff import CATEGORIES, DiffResult

_MARK = {"added": "+", "removed": "-", "changed": "~"}
_NOUNS = {
    "node": ("node", "nodes"),
    "parameter": ("parameter", "parameters"),
    "connection": ("connection", "connections"),
    "topic": ("topic", "topics"),
    "qos": ("QoS setting", "QoS settings"),
}


def _describe(meta: Dict[str, Any]) -> str:
    bits = []
    if meta.get("ros_distro"):
        bits.append(str(meta["ros_distro"]))
    if meta.get("hostname"):
        bits.append(f"on {meta['hostname']}")
    if meta.get("created"):
        bits.append(f"at {meta['created']}")
    return " ".join(bits) or "no metadata"


def _summary_line(result: DiffResult) -> str:
    if result.identical:
        return "No differences."
    counts = result.summary()
    parts = [f"{n} {_NOUNS.get(cat, (cat, cat))[0 if n == 1 else 1]}" for cat, n in counts.items()]
    total = len(result.changes)
    return f"{total} difference{'s' if total != 1 else ''}: " + ", ".join(parts) + "."


def format_text(result: DiffResult, a_name: str = "a", b_name: str = "b") -> str:
    lines = [
        f"before: {a_name} ({_describe(result.a_meta)})",
        f"after:  {b_name} ({_describe(result.b_meta)})",
        "",
    ]
    for cat, heading in CATEGORIES:
        items = result.by_category().get(cat) or []
        if not items:
            continue
        lines.append(f"{heading}:")
        lines.extend(f"  {_MARK.get(c.action, '*')} {c.message}" for c in items)
        lines.append("")
    lines.append(_summary_line(result))
    return "\n".join(lines) + "\n"


def format_markdown(result: DiffResult, a_name: str = "a", b_name: str = "b") -> str:
    lines = [
        f"## ros2-snapshot diff: `{a_name}` → `{b_name}`",
        "",
        f"- **before:** `{a_name}` ({_describe(result.a_meta)})",
        f"- **after:** `{b_name}` ({_describe(result.b_meta)})",
        "",
        f"**{_summary_line(result)}**",
    ]
    for cat, heading in CATEGORIES:
        items = result.by_category().get(cat) or []
        if not items:
            continue
        lines += ["", f"### {heading}", ""]
        lines.extend("- `" + _MARK.get(c.action, "*") + "` " + c.message.replace("|", "\\|") for c in items)
    return "\n".join(lines) + "\n"


def format_json(result: DiffResult, a_name: str = "a", b_name: str = "b") -> str:
    payload = {
        "identical": result.identical,
        "before": {"file": a_name, "metadata": result.a_meta},
        "after": {"file": b_name, "metadata": result.b_meta},
        "summary": result.summary(),
        "changes": [c.to_dict() for c in result.changes],
    }
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False, default=str) + "\n"


FORMATTERS = {"text": format_text, "json": format_json, "markdown": format_markdown}
