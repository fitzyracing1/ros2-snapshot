from ros2_snapshot.apply import NODE_MISSING, NOT_ON_NODE, SAME, SET, UNREADABLE, plan


def test_plan_statuses(snap):
    live = {
        "/talker": {"use_sim_time": False, "rate": 5.0},  # frame_id not declared live
        "/listener": None,
    }
    items = plan(snap["nodes"], live)
    got = {(i.node, i.name): i.status for i in items}
    assert got[("/talker", "rate")] == SET
    assert got[("/talker", "use_sim_time")] == SAME
    assert got[("/talker", "frame_id")] == NOT_ON_NODE
    assert got[("/listener", "")] == UNREADABLE
    rate = next(i for i in items if i.name == "rate")
    assert rate.describe() == "/talker rate: 5.0 -> 1.0"


def test_plan_node_missing_and_filters(snap):
    items = plan(snap["nodes"], {"/talker": {"rate": 1, "use_sim_time": True, "frame_id": "base_link"}}, nodes=["/t*"], ignore=["*:use_sim_time"])
    assert [(i.name, i.status) for i in items] == [("frame_id", SAME), ("rate", SET)]
    items = plan(snap["nodes"], {}, nodes=["/listener"])
    assert [(i.node, i.status) for i in items] == [("/listener", NODE_MISSING)]


def test_plan_nan_is_same():
    nodes = {"/arm": {"parameters": {"k": float("nan"), "unset": None}}}
    items = plan(nodes, {"/arm": {"k": float("nan"), "unset": None}})
    assert [(i.name, i.status) for i in items] == [("k", SAME)]
