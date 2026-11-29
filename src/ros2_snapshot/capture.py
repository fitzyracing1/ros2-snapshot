"""Capture a live ROS 2 graph with rclpy.

This is the only module (together with :mod:`ros2_snapshot.apply`) that
imports ROS; everything else works on plain dictionaries.
"""

from __future__ import annotations

import datetime as _dt
import os
import socket
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import __version__
from .snapshot import SNAPSHOT_VERSION, normalize


class RosUnavailableError(RuntimeError):
    pass


def _import_rclpy():
    try:
        import rclpy  # noqa: F401
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise RosUnavailableError(
            "rclpy is not importable. Source your ROS 2 setup first, e.g. "
            "`source /opt/ros/jazzy/setup.bash`."
        ) from exc
    return rclpy


def is_hidden(name: str) -> bool:
    """ROS convention: any path segment starting with '_' is hidden."""
    return any(part.startswith("_") for part in name.split("/") if part)


def fqn(name: str, namespace: str) -> str:
    namespace = namespace or "/"
    return ("/" if namespace == "/" else namespace.rstrip("/") + "/") + name


# Durations at or above this are treated as "infinite" (RMW implementations
# report several different sentinels for an infinite duration).
_INFINITE_NS = 10**18


def duration_to_value(duration: Any) -> Any:
    ns = getattr(duration, "nanoseconds", None)
    if ns is None:
        sec = getattr(duration, "sec", 0)
        nsec = getattr(duration, "nanosec", 0)
        ns = int(sec) * 10**9 + int(nsec)
    ns = int(ns)
    if ns >= _INFINITE_NS:
        return "infinite"
    if ns == 0:
        return "default"
    return f"{ns / 1e9:g}s"


def _policy_name(policy: Any) -> Any:
    name = getattr(policy, "name", None)
    return name.lower() if isinstance(name, str) else str(policy)


def qos_to_dict(qos: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "reliability": _policy_name(qos.reliability),
        "durability": _policy_name(qos.durability),
        "history": _policy_name(qos.history),
        "depth": int(getattr(qos, "depth", 0)),
        "liveliness": _policy_name(qos.liveliness),
        "deadline": duration_to_value(qos.deadline),
        "lifespan": duration_to_value(qos.lifespan),
        "liveliness_lease_duration": duration_to_value(qos.liveliness_lease_duration),
    }
    return out


def parameter_value_to_python(value: Any) -> Any:
    """Convert an rcl_interfaces/ParameterValue message to a YAML-friendly value."""
    t = value.type
    if t == 1:
        return bool(value.bool_value)
    if t == 2:
        return int(value.integer_value)
    if t == 3:
        return float(value.double_value)
    if t == 4:
        return str(value.string_value)
    if t == 5:
        return [b if isinstance(b, int) else ord(b) for b in value.byte_array_value]
    if t == 6:
        return [bool(v) for v in value.bool_array_value]
    if t == 7:
        return [int(v) for v in value.integer_array_value]
    if t == 8:
        return [float(v) for v in value.double_array_value]
    if t == 9:
        return [str(v) for v in value.string_array_value]
    return None  # PARAMETER_NOT_SET


def fetch_values(names: List[str], get: Callable[[List[str]], Optional[List[Any]]]) -> Optional[Dict[str, Any]]:
    """Read parameter values, isolating the ones a node refuses to return.

    ``get(names)`` performs one ``get_parameters`` call and returns the list of
    ``ParameterValue`` messages, or ``None`` if the call failed or returned the
    wrong number of values.

    rclcpp answers a ``get_parameters`` request with an *empty* response if any
    requested name cannot be read. Since Jazzy that happens for parameters
    declared with a type but no default value ("uninitialized", e.g. MoveIt's
    ``joint_limits.*.max_position`` or Nav2's ``docks``), so one such parameter
    made every parameter of the node unreadable. We first ask for everything at
    once (one round trip in the common case), then bisect failing batches; a
    single name that still fails is recorded as ``None`` (not set). Returns
    ``None`` only if no value at all could be read.
    """
    out: Dict[str, Any] = {}
    any_ok = False

    def visit(batch: List[str]) -> None:
        nonlocal any_ok
        if not batch:
            return
        values = get(batch)
        if values is not None and len(values) == len(batch):
            any_ok = True
            for n, v in zip(batch, values):
                out[n] = parameter_value_to_python(v)
            return
        if len(batch) == 1:
            out[batch[0]] = None
            return
        mid = len(batch) // 2
        visit(batch[:mid])
        visit(batch[mid:])

    visit(list(names))
    return out if any_ok else None


class LiveGraph:
    """Thin wrapper around a private rclpy node used to inspect the graph."""

    def __init__(
        self,
        timeout: float = 5.0,
        wait: float = 2.0,
        include_hidden: bool = False,
        max_wait: float = 15.0,
        stable_for: float = 3.0,
    ):
        self.rclpy = _import_rclpy()
        self.timeout = timeout
        self.max_wait = max(max_wait, wait)
        self.stable_for = stable_for
        self.include_hidden = include_hidden
        self._own_context = not self.rclpy.ok()
        if self._own_context:
            self.rclpy.init()
        self.node = self.rclpy.create_node(f"_ros2_snapshot_{os.getpid()}")
        self._settle(wait)

    # -- lifecycle -------------------------------------------------------
    def close(self) -> None:
        try:
            self.node.destroy_node()
        finally:
            if self._own_context:
                self.rclpy.try_shutdown() if hasattr(self.rclpy, "try_shutdown") else self.rclpy.shutdown()

    def __enter__(self) -> "LiveGraph":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def _graph_signature(self) -> Tuple:
        n = self.node
        nodes = tuple(sorted(n.get_node_names_and_namespaces()))
        topics = []
        for topic, _types in sorted(n.get_topic_names_and_types()):
            try:
                topics.append((topic, n.count_publishers(topic), n.count_subscribers(topic)))
            except Exception:
                topics.append((topic, -1, -1))
        return nodes, tuple(topics)

    def _settle(self, wait: float) -> None:
        """Give DDS discovery time to fill the graph cache.

        Discovery is asynchronous, so we spin for at least ``wait`` seconds and
        then keep going until the graph (nodes, topics and endpoint counts) has
        not changed for ``self.stable_for`` seconds, or ``self.max_wait`` is
        reached. An empty graph is never considered settled before max_wait.
        """
        start = time.monotonic()
        last: Optional[Tuple] = None
        changed_at = start
        while True:
            self.rclpy.spin_once(self.node, timeout_sec=0.1)
            now = time.monotonic()
            sig = self._graph_signature()
            if sig != last:
                last, changed_at = sig, now
            own = self.node.get_fully_qualified_name()
            others = [x for x in sig[0] if fqn(x[0], x[1]) != own and self._visible(fqn(x[0], x[1]))]
            if now - start >= self.max_wait:
                return
            if now - start >= wait and others and now - changed_at >= self.stable_for:
                return

    def wait_for_nodes(self, names: List[str], timeout: float) -> List[str]:
        """Keep discovering until every node in ``names`` is visible (or ``timeout``).

        Returns the names still missing. The generic settle step stops as soon
        as the graph looks stable, which can be before a busy system has been
        fully discovered; ``apply`` uses this to avoid reporting a running
        node as "not running".
        """
        deadline = time.monotonic() + timeout
        while True:
            live = {full for full, _, _ in self.nodes()}
            missing = [n for n in names if n not in live]
            if not missing or time.monotonic() >= deadline:
                return missing
            self.rclpy.spin_once(self.node, timeout_sec=0.1)

    # -- graph queries ---------------------------------------------------
    def _visible(self, name: str) -> bool:
        return self.include_hidden or not is_hidden(name)

    def nodes(self) -> List[Tuple[str, str, str]]:
        out = []
        seen = set()
        for name, ns in self.node.get_node_names_and_namespaces():
            full = fqn(name, ns)
            if full == self.node.get_fully_qualified_name() or full in seen:
                continue
            if not self._visible(full):
                continue
            seen.add(full)
            out.append((full, name, ns))
        return sorted(out)

    def _by_node(self, fn: Any, name: str, ns: str) -> Dict[str, List[str]]:
        try:
            pairs = fn(name, ns)
        except Exception:  # node vanished mid-capture
            return {}
        return {n: sorted(t) for n, t in pairs if self._visible(n)}

    def _actions_by_node(self, kind: str, name: str, ns: str) -> Dict[str, List[str]]:
        try:
            from rclpy.action import graph as action_graph
        except ImportError:  # pragma: no cover
            return {}
        fn = getattr(action_graph, f"get_action_{kind}_names_and_types_by_node", None)
        if fn is None:
            return {}
        try:
            pairs = fn(self.node, name, ns)
        except Exception:
            return {}
        return {n: sorted(t) for n, t in pairs if self._visible(n)}

    def _call(self, srv_type: Any, service: str, request: Any) -> Any:
        client = self.node.create_client(srv_type, service)
        try:
            if not client.wait_for_service(timeout_sec=self.timeout):
                return None
            future = client.call_async(request)
            self.rclpy.spin_until_future_complete(self.node, future, timeout_sec=self.timeout)
            return future.result() if future.done() else None
        finally:
            self.node.destroy_client(client)

    def parameters(self, full: str, services: Dict[str, List[str]]) -> Optional[Dict[str, Any]]:
        """Return all parameters of a node, or None if they cannot be read."""
        from rcl_interfaces.srv import GetParameters, ListParameters

        list_srv, get_srv = f"{full}/list_parameters", f"{full}/get_parameters"
        if list_srv not in services or get_srv not in services:
            return None
        req = ListParameters.Request()
        req.depth = 0  # recursive
        listed = self._call(ListParameters, list_srv, req)
        if listed is None:
            return None
        names = sorted(set(listed.result.names))
        if not names:
            return {}
        def get(batch: List[str]) -> Optional[List[Any]]:
            req = GetParameters.Request()
            req.names = batch
            got = self._call(GetParameters, get_srv, req)
            return None if got is None else list(got.values)

        return fetch_values(names, get)

    def live_parameters(self) -> Dict[str, Optional[Dict[str, Any]]]:
        """Current parameters of every running node (None where unreadable)."""
        out: Dict[str, Optional[Dict[str, Any]]] = {}
        for full, name, ns in self.nodes():
            services = self._by_node(self.node.get_service_names_and_types_by_node, name, ns)
            out[full] = self.parameters(full, services)
        return out

    def set_parameters(self, full: str, values: Dict[str, Any]) -> Dict[str, Tuple[bool, str]]:
        from rcl_interfaces.srv import SetParameters
        from rclpy.parameter import Parameter

        req = SetParameters.Request()
        names = sorted(values)
        req.parameters = [Parameter(n, value=values[n]).to_parameter_msg() for n in names]
        resp = self._call(SetParameters, f"{full}/set_parameters", req)
        if resp is None:
            return {n: (False, "set_parameters service did not answer") for n in names}
        return {n: (bool(r.successful), r.reason or "") for n, r in zip(names, resp.results)}

    # -- whole snapshot --------------------------------------------------
    def snapshot(self, with_params: bool = True) -> Dict[str, Any]:
        n = self.node
        nodes: Dict[str, Any] = {}
        for full, name, ns in self.nodes():
            services = self._by_node(n.get_service_names_and_types_by_node, name, ns)
            nodes[full] = {
                "parameters": self.parameters(full, services) if with_params else None,
                "publishers": self._by_node(n.get_publisher_names_and_types_by_node, name, ns),
                "subscribers": self._by_node(n.get_subscriber_names_and_types_by_node, name, ns),
                "services": services,
                "service_clients": self._by_node(n.get_client_names_and_types_by_node, name, ns),
                "action_servers": self._actions_by_node("server", name, ns),
                "action_clients": self._actions_by_node("client", name, ns),
            }

        own = n.get_fully_qualified_name()
        topics: Dict[str, Any] = {}
        for topic, types in n.get_topic_names_and_types():
            if not self._visible(topic):
                continue
            entry: Dict[str, Any] = {"types": sorted(types), "publishers": {}, "subscribers": {}}
            for role, fn in (("publishers", n.get_publishers_info_by_topic), ("subscribers", n.get_subscriptions_info_by_topic)):
                try:
                    infos = fn(topic)
                except Exception:
                    infos = []
                counts: Dict[str, int] = {}
                for info in infos:
                    who = fqn(info.node_name, info.node_namespace)
                    if who == own or (not self._visible(who)):
                        continue
                    counts[who] = counts.get(who, 0) + 1
                    key = who if counts[who] == 1 else f"{who}#{counts[who]}"
                    entry[role][key] = qos_to_dict(info.qos_profile)
            if not entry["publishers"] and not entry["subscribers"]:
                continue  # only our own capture node uses it (e.g. /parameter_events)
            topics[topic] = entry

        try:
            from rclpy.utilities import get_rmw_implementation_identifier

            rmw = get_rmw_implementation_identifier()
        except Exception:
            rmw = os.environ.get("RMW_IMPLEMENTATION", "")
        metadata = {
            "ros_distro": os.environ.get("ROS_DISTRO", "unknown"),
            "created": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "hostname": socket.gethostname(),
            "ros_domain_id": int(os.environ.get("ROS_DOMAIN_ID", "0") or 0),
            "rmw_implementation": rmw,
            "tool_version": __version__,
        }
        return normalize({"snapshot_version": SNAPSHOT_VERSION, "metadata": metadata, "nodes": nodes, "topics": topics})


def capture(
    timeout: float = 5.0,
    wait: float = 2.0,
    include_hidden: bool = False,
    with_params: bool = True,
    max_wait: float = 15.0,
) -> Dict[str, Any]:
    with LiveGraph(timeout=timeout, wait=wait, include_hidden=include_hidden, max_wait=max_wait) as graph:
        return graph.snapshot(with_params=with_params)
