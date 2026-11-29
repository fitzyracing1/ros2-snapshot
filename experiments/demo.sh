#!/usr/bin/env bash
# Run an official demo headless and capture ros2-snapshot snapshots. Usage: demo.sh nav2|moveit
set -uo pipefail
DEMO="$1"; OUT="${OUT:-$PWD/out}"; mkdir -p "$OUT"
export PIP_BREAK_SYSTEM_PACKAGES=1 DEBIAN_FRONTEND=noninteractive
D="$ROS_DISTRO"
apt-get update -qq
COMMON="git python3-pip xvfb mesa-utils libgl1-mesa-dri"
if [ "$DEMO" = nav2 ]; then
  PKGS="ros-$D-navigation2 ros-$D-nav2-bringup"
else
  PKGS="ros-$D-moveit ros-$D-moveit-resources-panda-moveit-config ros-$D-ros2-control ros-$D-ros2-controllers"
fi
apt-get install -y -qq $COMMON $PKGS >"$OUT/apt.log" 2>&1 || { tail -50 "$OUT/apt.log"; exit 1; }
[ "$D" = humble ] && python3 -m pip install -q -U pip
python3 -m pip install -q "git+https://github.com/fitzyracing1/ros2-snapshot@fix/param-nan-and-unreadable"
dpkg -l | grep -E "ros-$D-(nav2|navigation2|moveit|turtlebot3|ros2-control|controller)" | awk '{print $2, $3}' > "$OUT/versions.txt"
set +u; source /opt/ros/$D/setup.bash
export TURTLEBOT3_MODEL=waffle LIBGL_ALWAYS_SOFTWARE=1
if [ "$DEMO" = nav2 ]; then
  # No simulator: identical static TF tree on both distros so every lifecycle node can activate.
  MAPS=$(ros2 pkg prefix nav2_bringup)/share/nav2_bringup/maps; ls "$MAPS" > "$OUT/maps.txt"
  MAP=$(ls "$MAPS"/turtlebot3_world.yaml "$MAPS"/tb3_sandbox.yaml 2>/dev/null | head -1); echo "map: $MAP" | tee -a "$OUT/maps.txt"
  ros2 run tf2_ros static_transform_publisher --frame-id map --child-frame-id odom >/dev/null 2>&1 &
  ros2 run tf2_ros static_transform_publisher --frame-id odom --child-frame-id base_link >/dev/null 2>&1 &
  ros2 run tf2_ros static_transform_publisher --frame-id base_link --child-frame-id base_scan >/dev/null 2>&1 &
  ros2 launch nav2_bringup bringup_launch.py use_sim_time:=False autostart:=True map:="$MAP" > "$OUT/launch.log" 2>&1 &
  sleep 90
else
  # No display on purpose: rviz exits, everything else keeps running.
  ros2 launch moveit_resources_panda_moveit_config demo.launch.py use_rviz:=false > "$OUT/launch.log" 2>&1 &
  sleep 75
fi
ros2 node list --no-daemon --spin-time 5 > "$OUT/nodes.txt" 2>&1
for n in /move_group /controller_server /bt_navigator; do echo "== $n"; timeout 90 ros2 param list --no-daemon $n 2>&1 | wc -l; done > "$OUT/param_counts.txt"
ros2 lifecycle nodes > "$OUT/lifecycle_nodes.txt" 2>&1 || true
for n in $(cat "$OUT/lifecycle_nodes.txt" 2>/dev/null); do echo "$n $(ros2 lifecycle get $n 2>&1)"; done > "$OUT/lifecycle_states.txt"
ros2-snapshot save "$OUT/$DEMO-$D.yaml" --wait 5 --max-wait 60 --timeout 30 2>&1 | tee "$OUT/save.log"
sleep 10
ros2-snapshot save "$OUT/$DEMO-$D-2.yaml" --wait 5 --max-wait 60 --timeout 30 2>&1 | tee -a "$OUT/save.log"
grep -iE "error|fatal|died|exception" "$OUT/launch.log" | head -40 > "$OUT/launch-errors.txt"
test -s "$OUT/$DEMO-$D.yaml"
