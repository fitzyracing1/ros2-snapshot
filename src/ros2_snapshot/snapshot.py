"""Snapshot file format: loading, normalising and writing (no ROS needed).

A snapshot is a plain mapping::

    snapshot_version: 1
    metadata: {ros_distro, created, hostname, ros_domain_id, rmw_implementation, tool_version}
    nodes:
      /talker:
        parameters: {use_sim_time: false}
        publishers: {/chatter: [std_msgs/msg/String]}
        subscribers: {}
        services: {}
        service_clients: {}
        action_servers: {}
        action_clients: {}
    topics:
      /chatter:
        types: [std_msgs/msg/String]
        publishers: {/talker: {reliability: reliable, durability: volatile, ...}}
        subscribers: {/listener: {...}}

Everything is written with sorted keys so that two captures of the same
system produce byte-identical files (apart from ``metadata``).
"""

from __future__ import annotations

import io
from typing import Any, Dict, Mapping

import yaml

SNAPSHOT_VERSION = 1

NODE_SECTIONS = (
    "publishers",
    "subscribers",
    "services",
    "service_clients",
    "action_servers",
    "action_clients",
)


class SnapshotError(ValueError):
    """Raised when a file is not a valid snapshot."""


def _sorted(value: Any) -> Any:
    """Recursively sort mappings by key and leave lists in their given order."""
    if isinstance(value, Mapping):
        return {str(k): _sorted(value[k]) for k in sorted(value, key=str)}
    if isinstance(value, (list, tuple)):
        return [_sorted(v) for v in value]
    return value


def normalize(data: Mapping[str, Any]) -> Dict[str, Any]:
    """Validate a loaded snapshot and fill in missing sections."""
    if not isinstance(data, Mapping):
        raise SnapshotError("snapshot must be a mapping at the top level")
    version = data.get("snapshot_version", SNAPSHOT_VERSION)
    if version != SNAPSHOT_VERSION:
        raise SnapshotError(f"unsupported snapshot_version {version!r} (expected {SNAPSHOT_VERSION})")
    nodes = data.get("nodes") or {}
    topics = data.get("topics") or {}
    if not isinstance(nodes, Mapping) or not isinstance(topics, Mapping):
        raise SnapshotError("'nodes' and 'topics' must be mappings")

    out_nodes: Dict[str, Any] = {}
    for name, node in nodes.items():
        node = dict(node or {})
        entry: Dict[str, Any] = {}
        params = node.get("parameters")
        # ``None`` means "could not be read" and is kept distinct from "{}".
        entry["parameters"] = None if params is None else dict(params)
        for section in NODE_SECTIONS:
            entry[section] = {k: sorted(v) for k, v in dict(node.get(section) or {}).items()}
        out_nodes[str(name)] = entry

    out_topics: Dict[str, Any] = {}
    for name, topic in topics.items():
        topic = dict(topic or {})
        out_topics[str(name)] = {
            "types": sorted(topic.get("types") or []),
            "publishers": dict(topic.get("publishers") or {}),
            "subscribers": dict(topic.get("subscribers") or {}),
        }

    return _sorted(
        {
            "snapshot_version": SNAPSHOT_VERSION,
            "metadata": dict(data.get("metadata") or {}),
            "nodes": out_nodes,
            "topics": out_topics,
        }
    )


class _Dumper(yaml.SafeDumper):
    pass


def _str_presenter(dumper: yaml.SafeDumper, data: str) -> yaml.Node:
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _str_presenter)


def dumps(snapshot: Mapping[str, Any]) -> str:
    """Serialise a snapshot to deterministic YAML."""
    buf = io.StringIO()
    yaml.dump(
        normalize(snapshot),
        buf,
        Dumper=_Dumper,
        sort_keys=True,
        default_flow_style=False,
        allow_unicode=True,
        width=1000,
    )
    return buf.getvalue()


def loads(text: str) -> Dict[str, Any]:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise SnapshotError(f"not valid YAML: {exc}") from exc
    if data is None:
        raise SnapshotError("file is empty")
    return normalize(data)


def load(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        return loads(fh.read())


def dump(snapshot: Mapping[str, Any], path: str) -> None:
    text = dumps(snapshot)
    if path == "-":
        import sys

        sys.stdout.write(text)
        return
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
