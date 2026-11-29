#!/usr/bin/env bash
# Live integration test. Runs inside a ros:<distro> container (see CI).
# Starts demo nodes, captures snapshots, changes the system, and checks
# that save/diff/apply and the `ros2 snapshot` verb behave.
set -euo pipefail

OUT="${OUT:-$PWD/integration-out}"
mkdir -p "$OUT"
export PIP_BREAK_SYSTEM_PACKAGES=1 DEBIAN_FRONTEND=noninteractive

apt-get update -qq
apt-get install -y -qq "ros-${ROS_DISTRO}-demo-nodes-cpp" "ros-${ROS_DISTRO}-action-tutorials-cpp" \
  python3-pip python3-pytest python3-yaml >/dev/null
# Ubuntu 22.04's pip 22.0 mis-builds PEP 621 projects (installs "UNKNOWN"); upgrade it there.
if [ "$ROS_DISTRO" = "humble" ]; then python3 -m pip install -q -U pip; fi
python3 -m pip install -q --no-deps .
python3 -c "import ros2_snapshot; print('installed ros2_snapshot', ros2_snapshot.__version__)"

set +u
# shellcheck disable=SC1090
source "/opt/ros/${ROS_DISTRO}/setup.bash"
set -u

echo "== unit tests with rclpy importable =="
python3 -m pytest -q tests --ignore=tests/integration

LIB="/opt/ros/${ROS_DISTRO}/lib"
PIDS=()
start() { "$@" >/dev/null 2>&1 & PIDS+=($!); echo $!; }
cleanup() { kill "${PIDS[@]}" 2>/dev/null || true; }
trap cleanup EXIT

fail() { echo "FAIL: $*" >&2; exit 1; }
# Make sure the demo system is really in the expected state before capturing,
# so a slow-starting demo process is not mistaken for a ros2-snapshot bug.
wait_nodes() {
  local i list missing
  for i in $(seq 1 30); do
    list=$(ros2 node list --no-daemon --spin-time 1 2>/dev/null || true)
    missing=""
    for n in "$@"; do grep -qx -- "$n" <<<"$list" || missing="$missing $n"; done
    [ -z "$missing" ] && { echo "nodes up: $*"; return 0; }
    sleep 1
  done
  echo "nodes still missing:$missing; ros2 node list saw:" >&2; echo "$list" >&2; return 1
}
wait_gone() {
  local i list
  for i in $(seq 1 30); do
    list=$(ros2 node list --no-daemon --spin-time 1 2>/dev/null || true)
    local still=""
    for n in "$@"; do grep -qx -- "$n" <<<"$list" && still="$still $n"; done
    [ -z "$still" ] && { echo "nodes gone: $*"; return 0; }
    sleep 1
  done
  echo "nodes still present:$still" >&2; return 1
}
# `ros2 param` sometimes reports "Node not found" while the CLI daemon's graph
# cache catches up; retry a few times.
param() {
  local i out
  for i in 1 2 3 4 5; do
    if out=$(ros2 param "$@" 2>&1) && ! grep -q "Node not found" <<<"$out"; then
      echo "$out"; return 0
    fi
    sleep 1
  done
  echo "$out" >&2; return 1
}

start "$LIB/demo_nodes_cpp/talker" >/dev/null
LISTENER=$(start "$LIB/demo_nodes_cpp/listener")
start "$LIB/demo_nodes_cpp/parameter_blackboard" --ros-args -p robot_speed:=1.0 -p mode:=auto >/dev/null
FIB=$(start "$LIB/action_tutorials_cpp/fibonacci_action_server")
start python3 "$(dirname "$0")/uninit_param_node.py" >/dev/null
wait_nodes /talker /listener /parameter_blackboard /fibonacci_action_server /uninit_params

echo "== save twice: must be identical =="
ros2-snapshot save "$OUT/before.yaml"
ros2-snapshot save "$OUT/before-again.yaml"
ros2-snapshot diff "$OUT/before.yaml" "$OUT/before-again.yaml" || fail "two captures of an unchanged system differ"

python3 - "$OUT/before.yaml" <<'PY'
import sys
from ros2_snapshot.snapshot import load
s = load(sys.argv[1])
n = s["nodes"]
for node in ("/talker", "/listener", "/parameter_blackboard", "/fibonacci_action_server"):
    assert node in n, f"{node} missing; got {sorted(n)}"
assert n["/talker"]["publishers"]["/chatter"] == ["std_msgs/msg/String"]
assert "/chatter" in n["/listener"]["subscribers"]
assert n["/parameter_blackboard"]["parameters"]["robot_speed"] == 1.0
assert n["/parameter_blackboard"]["parameters"]["mode"] == "auto"
assert "/fibonacci" in n["/fibonacci_action_server"]["action_servers"], n["/fibonacci_action_server"]
qos = s["topics"]["/chatter"]["publishers"]["/talker"]
assert qos["reliability"] == "reliable", qos
assert not any(k.startswith("/_") for k in n), "hidden nodes leaked"
u = n["/uninit_params"]["parameters"]
assert u is not None, "an uninitialized parameter made the whole node unreadable"
assert u["speed"] == 1.5 and u.get("needs_value") is None, u
assert u["limit"] != u["limit"], u  # NaN; 'save twice' above proves it does not diff
print("snapshot content OK")
PY

echo "== change the system =="
kill "$LISTENER" "$FIB"
wait_gone /listener /fibonacci_action_server
start "$LIB/demo_nodes_cpp/listener_best_effort" >/dev/null
start "$LIB/demo_nodes_cpp/talker" --ros-args -r __node:=status_talker -r chatter:=robot_status >/dev/null
param set /parameter_blackboard robot_speed 2.5
param set /parameter_blackboard mode manual
wait_nodes /talker /listener /parameter_blackboard /status_talker /uninit_params
ros2-snapshot save "$OUT/after.yaml"

echo "== diff (expect exit 1) =="
set +e
ros2-snapshot diff "$OUT/before.yaml" "$OUT/after.yaml" | tee "$OUT/diff.txt"
rc=${PIPESTATUS[0]}
ros2-snapshot diff -f markdown "$OUT/before.yaml" "$OUT/after.yaml" > "$OUT/diff.md"
ros2-snapshot diff -f json "$OUT/before.yaml" "$OUT/after.yaml" > "$OUT/diff.json"
set -e
[ "$rc" = 1 ] || fail "diff exit code was $rc, expected 1"
grep -q '/parameter_blackboard param robot_speed: 1.0 -> 2.5' "$OUT/diff.txt" || fail "param change not reported"
grep -q '/parameter_blackboard param mode: "auto" -> "manual"' "$OUT/diff.txt" || fail "string param change not reported"
grep -q 'best_effort' "$OUT/diff.txt" || fail "QoS / best-effort listener change not reported"
grep -q 'node /status_talker added' "$OUT/diff.txt" || fail "added node not reported"
grep -q 'node /fibonacci_action_server removed' "$OUT/diff.txt" || fail "removed node not reported"
grep -q 'topic /robot_status added' "$OUT/diff.txt" || fail "added topic not reported"

echo "== apply: dry run then execute =="
ros2-snapshot apply "$OUT/before.yaml" --node /parameter_blackboard | tee "$OUT/apply-dry.txt"
grep -q 'would set /parameter_blackboard robot_speed: 2.5 -> 1.0' "$OUT/apply-dry.txt" || fail "dry run plan wrong"
param get /parameter_blackboard robot_speed | grep -q '2.5' || fail "dry run changed something"
ros2-snapshot apply "$OUT/before.yaml" --node /parameter_blackboard --execute | tee "$OUT/apply.txt"
param get /parameter_blackboard robot_speed | tee /dev/stderr | grep -q '1.0' || fail "apply did not restore robot_speed"
param get /parameter_blackboard mode | grep -q 'auto' || fail "apply did not restore mode"

echo "== ros2 verb extension =="
ros2 snapshot --help >/dev/null || fail "ros2 snapshot verb not registered"
ros2 snapshot diff "$OUT/before.yaml" "$OUT/before-again.yaml" || fail "ros2 snapshot diff failed"

echo "ALL INTEGRATION CHECKS PASSED"
