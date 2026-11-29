import copy

import pytest

QOS = {
    "reliability": "reliable",
    "durability": "volatile",
    "history": "unknown",
    "depth": 0,
    "liveliness": "automatic",
    "deadline": "infinite",
    "lifespan": "infinite",
    "liveliness_lease_duration": "infinite",
}

PARAM_SERVICES = {
    "/talker/describe_parameters": ["rcl_interfaces/srv/DescribeParameters"],
    "/talker/get_parameters": ["rcl_interfaces/srv/GetParameters"],
    "/talker/list_parameters": ["rcl_interfaces/srv/ListParameters"],
    "/talker/set_parameters": ["rcl_interfaces/srv/SetParameters"],
}


def make_snapshot():
    return {
        "snapshot_version": 1,
        "metadata": {"ros_distro": "jazzy", "hostname": "robot", "created": "2026-11-28T09:00:00Z"},
        "nodes": {
            "/talker": {
                "parameters": {"use_sim_time": False, "rate": 1.0, "frame_id": "base_link"},
                "publishers": {"/chatter": ["std_msgs/msg/String"], "/rosout": ["rcl_interfaces/msg/Log"]},
                "services": dict(PARAM_SERVICES),
            },
            "/listener": {
                "parameters": {"use_sim_time": False},
                "subscribers": {"/chatter": ["std_msgs/msg/String"]},
            },
        },
        "topics": {
            "/chatter": {
                "types": ["std_msgs/msg/String"],
                "publishers": {"/talker": dict(QOS)},
                "subscribers": {"/listener": dict(QOS)},
            },
            "/rosout": {"types": ["rcl_interfaces/msg/Log"], "publishers": {"/talker": dict(QOS)}},
        },
    }


@pytest.fixture
def snap():
    return make_snapshot()


@pytest.fixture
def snap2():
    return copy.deepcopy(make_snapshot())
