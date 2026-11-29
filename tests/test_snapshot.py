import pytest

from ros2_snapshot.snapshot import SnapshotError, dumps, loads, normalize


def test_dumps_is_deterministic_regardless_of_input_order(snap):
    shuffled = dict(reversed(list(snap.items())))
    shuffled["nodes"] = dict(reversed(list(snap["nodes"].items())))
    shuffled["nodes"]["/talker"]["publishers"] = {
        "/rosout": ["rcl_interfaces/msg/Log"],
        "/chatter": ["std_msgs/msg/String"],
    }
    assert dumps(snap) == dumps(shuffled)


def test_round_trip(snap):
    text = dumps(snap)
    assert loads(text) == normalize(snap)
    assert dumps(loads(text)) == text


def test_keys_are_sorted_in_output(snap):
    text = dumps(snap)
    assert text.index("/listener:") < text.index("/talker:")
    talker = text[text.index("  /talker:"):]
    assert talker.index("frame_id") < talker.index("rate") < talker.index("use_sim_time")


def test_normalize_fills_missing_sections():
    out = normalize({"nodes": {"/a": {}}, "topics": {"/t": {}}})
    assert out["nodes"]["/a"]["parameters"] is None
    assert out["nodes"]["/a"]["publishers"] == {}
    assert out["nodes"]["/a"]["action_clients"] == {}
    assert out["topics"]["/t"] == {"types": [], "publishers": {}, "subscribers": {}}


def test_bad_version_rejected():
    with pytest.raises(SnapshotError):
        normalize({"snapshot_version": 99})


@pytest.mark.parametrize("text", ["", "- 1\n- 2\n", "nodes: [1, 2]\n", "a: [\n"])
def test_invalid_files_rejected(text):
    with pytest.raises(SnapshotError):
        loads(text)


def test_float_and_int_kept_distinct(snap):
    snap["nodes"]["/talker"]["parameters"]["rate"] = 1
    back = loads(dumps(snap))
    assert back["nodes"]["/talker"]["parameters"]["rate"] == 1
    assert isinstance(back["nodes"]["/talker"]["parameters"]["rate"], int)
