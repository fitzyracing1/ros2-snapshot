import enum
from types import SimpleNamespace

from ros2_snapshot.capture import duration_to_value, fetch_values, fqn, is_hidden, parameter_value_to_python, qos_to_dict


def test_is_hidden_and_fqn():
    assert is_hidden("/_ros2cli_daemon_0")
    assert is_hidden("/fibonacci/_action/feedback")
    assert not is_hidden("/chatter")
    assert fqn("talker", "/") == "/talker"
    assert fqn("talker", "/robot1") == "/robot1/talker"
    assert fqn("talker", "") == "/talker"


def test_duration_to_value():
    assert duration_to_value(SimpleNamespace(nanoseconds=0)) == "default"
    assert duration_to_value(SimpleNamespace(nanoseconds=500_000_000)) == "0.5s"
    assert duration_to_value(SimpleNamespace(nanoseconds=2**63 - 1)) == "infinite"
    assert duration_to_value(SimpleNamespace(nanoseconds=2147483651294967295)) == "infinite"
    assert duration_to_value(SimpleNamespace(sec=2, nanosec=0)) == "2s"


def test_parameter_value_conversion():
    def pv(t, **kw):
        base = dict(
            bool_value=False, integer_value=0, double_value=0.0, string_value="",
            byte_array_value=[], bool_array_value=[], integer_array_value=[],
            double_array_value=[], string_array_value=[],
        )
        base.update(kw)
        return SimpleNamespace(type=t, **base)

    assert parameter_value_to_python(pv(0)) is None
    assert parameter_value_to_python(pv(1, bool_value=True)) is True
    assert parameter_value_to_python(pv(2, integer_value=7)) == 7
    assert parameter_value_to_python(pv(3, double_value=2.5)) == 2.5
    assert parameter_value_to_python(pv(4, string_value="x")) == "x"
    assert parameter_value_to_python(pv(5, byte_array_value=[b"\x01", 2])) == [1, 2]
    assert parameter_value_to_python(pv(8, double_array_value=(1.0, 2.0))) == [1.0, 2.0]
    assert parameter_value_to_python(pv(9, string_array_value=("a",))) == ["a"]


def test_qos_to_dict():
    class Rel(enum.IntEnum):
        BEST_EFFORT = 2

    class Dur(enum.IntEnum):
        TRANSIENT_LOCAL = 1

    inf = SimpleNamespace(nanoseconds=2**63 - 1)
    qos = SimpleNamespace(
        reliability=Rel.BEST_EFFORT, durability=Dur.TRANSIENT_LOCAL, history=Rel.BEST_EFFORT,
        depth=10, liveliness=Dur.TRANSIENT_LOCAL, deadline=inf, lifespan=inf,
        liveliness_lease_duration=SimpleNamespace(nanoseconds=1_000_000_000),
    )
    d = qos_to_dict(qos)
    assert d["reliability"] == "best_effort"
    assert d["durability"] == "transient_local"
    assert d["depth"] == 10
    assert d["deadline"] == "infinite"
    assert d["liveliness_lease_duration"] == "1s"


def _dv(x):
    return SimpleNamespace(type=3, double_value=x)


def test_fetch_values_single_call_when_all_readable():
    calls = []

    def get(batch):
        calls.append(list(batch))
        return [_dv(float(i)) for i, _ in enumerate(batch)]

    assert fetch_values(["a", "b", "c"], get) == {"a": 0.0, "b": 1.0, "c": 2.0}
    assert calls == [["a", "b", "c"]]


def test_fetch_values_isolates_uninitialized_params():
    # rclpp returns an empty response if *any* requested name is unreadable
    # (Jazzy: declared-but-uninitialized parameters), so bisect around it.
    bad = {"docks", "joint.max_position"}
    values = {n: float(i) for i, n in enumerate("abcdefgh")}

    def get(batch):
        if bad & set(batch):
            return []
        return [_dv(values[n]) for n in batch]

    names = sorted(list(values) + list(bad))
    got = fetch_values(names, get)
    assert got["docks"] is None and got["joint.max_position"] is None
    assert {k: v for k, v in got.items() if k not in bad} == values


def test_fetch_values_none_when_nothing_readable():
    assert fetch_values(["a", "b"], lambda batch: None) is None
    assert fetch_values([], lambda batch: []) is None
