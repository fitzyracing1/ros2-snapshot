import json

from ros2_snapshot.diff import diff
from ros2_snapshot.formatting import format_json, format_markdown, format_text


def messages(result):
    return [c.message for c in result.changes]


def test_identical(snap, snap2):
    res = diff(snap, snap2)
    assert res.identical
    assert "No differences." in format_text(res)


def test_metadata_is_ignored(snap, snap2):
    snap2["metadata"] = {"ros_distro": "humble", "created": "later"}
    assert diff(snap, snap2).identical


def test_node_added_and_removed(snap, snap2):
    del snap2["nodes"]["/listener"]
    snap2["nodes"]["/camera"] = {"parameters": {"fps": 30}, "publishers": {"/image": ["sensor_msgs/msg/Image"]}}
    res = diff(snap, snap2)
    msgs = messages(res)
    assert "node /camera added (1 param; publishes /image)" in msgs
    assert "node /listener removed (was: 1 param; subscribes to /chatter)" in msgs
    assert {c.category for c in res.changes} == {"node"}


def test_param_changes(snap, snap2):
    p = snap2["nodes"]["/talker"]["parameters"]
    p["rate"] = 5.0
    p["new_one"] = [1, 2]
    del p["frame_id"]
    msgs = messages(diff(snap, snap2))
    assert "/talker param rate: 1.0 -> 5.0" in msgs
    assert "/talker param new_one added = [1, 2]" in msgs
    assert '/talker param frame_id removed (was "base_link")' in msgs


def test_param_type_change_int_vs_float(snap, snap2):
    snap2["nodes"]["/talker"]["parameters"]["rate"] = 1
    assert messages(diff(snap, snap2)) == ["/talker param rate: 1.0 -> 1"]


def test_unreadable_params(snap, snap2):
    snap2["nodes"]["/talker"]["parameters"] = None
    res = diff(snap, snap2)
    assert len(res.changes) == 1
    assert "could not be read in the after snapshot" in res.changes[0].message


def test_connection_changes(snap, snap2):
    t = snap2["nodes"]["/talker"]
    del t["publishers"]["/chatter"]
    t["publishers"]["/rosout"] = ["rcl_interfaces/msg/Log2"]
    t["subscribers"] = {"/cmd": ["std_msgs/msg/Empty"]}
    t["action_servers"] = {"/fibonacci": ["example_interfaces/action/Fibonacci"]}
    msgs = messages(diff(snap, snap2, ignore=["topic:*", "qos:*"]))
    assert "/talker no longer publishes /chatter [std_msgs/msg/String]" in msgs
    assert "/talker publishes /rosout with type rcl_interfaces/msg/Log2 (was rcl_interfaces/msg/Log)" in msgs
    assert "/talker now subscribes to /cmd [std_msgs/msg/Empty]" in msgs
    assert "/talker now provides action /fibonacci [example_interfaces/action/Fibonacci]" in msgs


def test_topic_and_qos_changes(snap, snap2):
    snap2["topics"]["/chatter"]["subscribers"]["/listener"]["reliability"] = "best_effort"
    snap2["topics"]["/chatter"]["types"] = ["std_msgs/msg/Header"]
    del snap2["topics"]["/rosout"]
    snap2["topics"]["/new"] = {"types": ["std_msgs/msg/Empty"]}
    msgs = messages(diff(snap, snap2))
    assert "topic /chatter type: std_msgs/msg/String -> std_msgs/msg/Header" in msgs
    assert 'topic /chatter subscriber /listener qos reliability: "reliable" -> "best_effort"' in msgs
    assert "topic /rosout removed [rcl_interfaces/msg/Log]" in msgs
    assert "topic /new added [std_msgs/msg/Empty]" in msgs


def test_endpoint_churn_not_double_reported_as_qos(snap, snap2):
    del snap2["topics"]["/chatter"]["subscribers"]["/listener"]
    assert diff(snap, snap2).identical


def test_ignore_globs(snap, snap2):
    snap2["nodes"]["/talker"]["parameters"]["use_sim_time"] = True
    snap2["nodes"]["/listener"]["parameters"]["use_sim_time"] = True
    assert len(diff(snap, snap2).changes) == 2
    assert diff(snap, snap2, ignore=["param:*:use_sim_time"]).identical


def test_categories_are_ordered(snap, snap2):
    snap2["topics"]["/new"] = {"types": ["x/msg/Y"]}
    snap2["nodes"]["/talker"]["parameters"]["rate"] = 2.0
    snap2["nodes"]["/zzz"] = {}
    cats = [c.category for c in diff(snap, snap2).changes]
    assert cats == ["node", "parameter", "topic"]


def test_formatters(snap, snap2):
    snap2["nodes"]["/talker"]["parameters"]["rate"] = 2.0
    res = diff(snap, snap2)
    text = format_text(res, "a.yaml", "b.yaml")
    assert "Parameters:\n  ~ /talker param rate: 1.0 -> 2.0" in text
    assert text.rstrip().endswith("1 difference: 1 parameter.")
    assert "before: a.yaml (jazzy on robot at 2026-11-28T09:00:00Z)" in text

    data = json.loads(format_json(res, "a.yaml", "b.yaml"))
    assert data["identical"] is False
    assert data["summary"] == {"parameter": 1}
    assert data["changes"][0]["old"] == 1.0 and data["changes"][0]["new"] == 2.0
    assert data["changes"][0]["path"] == "param:/talker:rate"

    md = format_markdown(res, "a.yaml", "b.yaml")
    assert md.startswith("## ros2-snapshot diff")
    assert "### Parameters" in md and "- `~` /talker param rate: 1.0 -> 2.0" in md


def test_markdown_escapes_pipes(snap, snap2):
    snap2["nodes"]["/talker"]["parameters"]["frame_id"] = "a|b"
    assert "a\\|b" in format_markdown(diff(snap, snap2))


def test_nan_params_are_not_reported_as_changed(snap, snap2):
    nan = float("nan")
    snap["nodes"]["/talker"]["parameters"]["limit"] = nan
    snap2["nodes"]["/talker"]["parameters"]["limit"] = float("nan")
    snap["nodes"]["/talker"]["parameters"]["limits"] = [1.0, nan]
    snap2["nodes"]["/talker"]["parameters"]["limits"] = [1.0, float("nan")]
    assert diff(snap, snap2).identical


def test_nan_survives_yaml_round_trip(snap):
    from ros2_snapshot.snapshot import dumps, loads

    snap["nodes"]["/talker"]["parameters"]["limit"] = float("nan")
    text = dumps(snap)
    assert "limit: .nan" in text
    assert dumps(loads(text)) == text
    assert diff(snap, loads(text)).identical


def test_nan_vs_number_and_type_changes_still_reported(snap, snap2):
    snap["nodes"]["/talker"]["parameters"]["limit"] = float("nan")
    snap2["nodes"]["/talker"]["parameters"]["limit"] = 1.0
    snap["nodes"]["/talker"]["parameters"]["ints"] = [1, 2]
    snap2["nodes"]["/talker"]["parameters"]["ints"] = [1, 2.0]
    msgs = messages(diff(snap, snap2))
    assert "/talker param limit: NaN -> 1.0" in msgs
    assert "/talker param ints: [1, 2] -> [1, 2.0]" in msgs
