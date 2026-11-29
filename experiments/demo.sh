#!/usr/bin/env bash
# Run an official demo headless and capture ros2-snapshot snapshots. Usage: demo.sh nav2|moveit
set -uo pipefail
DEMO="$1"; OUT="${OUT:-$PWD/out}"; mkdir -p "$OUT"
export PIP_BREAK_SYSTEM_PACKAGES=1 DEBIAN_FRONTEND=noninteractive
D="$ROS_DISTRO"
apt-get update -qq
COMMON="python3-pip xvfb mesa-utils libgl1-mesa-dri"
if [ "$DEMO" = nav2 ]; then
  PKGS="ros-$D-navigation2 ros-$D-nav2-bringup"
  if [ "$D" = humble ]; then PKGS="$PKGS ros-$D-turtlebot3-gazebo ros-$D-gazebo-ros-pkgs"; else PKGS="$PKGS ros-$D-nav2-minimal-tb3-sim ros-$D-ros-gz"; fi
else
  PKGS="ros-$D-moveit ros-$D-moveit-resources-panda-moveit-config ros-$D-ros2-control ros-$D-ros2-controllers"
fi
apt-get install -y -qq $COMMON $PKGS >"$OUT/apt.log" 2>&1 || { tail -50 "$OUT/apt.log"; exit 1; }
[ "$D" = humble ] && python3 -m pip install -q -U pip
python3 -m pip install -q ros2-snapshot==0.1.0
dpkg -l | grep -E "ros-$D-(nav2|navigation2|moveit|turtlebot3|ros2-control|controller)" | awk '{print $2, $3}' > "$OUT/versions.txt"
set +u; source /opt/ros/$D/setup.bash; set -u
export TURTLEBOT3_MODEL=waffle LIBGL_ALWAYS_SOFTWARE=1
if [ "$DEMO" = nav2 ]; then
  [ "$D" = humble ] && source /usr/share/gazebo/setup.sh 2>/dev/null
  xvfb-run -a ros2 launch nav2_bringup tb3_simulation_launch.py headless:=True use_rviz:=False > "$OUT/launch.log" 2>&1 &
  sleep 60
  ros2 topic pub --once -w 0 /initialpose geometry_msgs/msg/PoseWithCovarianceStamped \
    "{header: {frame_id: map}, pose: {pose: {position: {x: -2.0, y: -0.5}, orientation: {w: 1.0}}}}" || true
  sleep 60
else
  xvfb-run -a ros2 launch moveit_resources_panda_moveit_config demo.launch.py use_rviz:=false > "$OUT/launch.log" 2>&1 &
  sleep 75
fi
ros2 node list > "$OUT/nodes.txt" 2>&1
ros2 lifecycle nodes > "$OUT/lifecycle_nodes.txt" 2>&1 || true
for n in $(cat "$OUT/lifecycle_nodes.txt" 2>/dev/null); do echo "$n $(ros2 lifecycle get $n 2>&1)"; done > "$OUT/lifecycle_states.txt"
ros2-snapshot save "$OUT/$DEMO-$D.yaml" --wait 5 --max-wait 60 --timeout 10 2>&1 | tee "$OUT/save.log"
sleep 10
ros2-snapshot save "$OUT/$DEMO-$D-2.yaml" --wait 5 --max-wait 60 --timeout 10 2>&1 | tee -a "$OUT/save.log"
grep -iE "error|fatal|died|exception" "$OUT/launch.log" | head -40 > "$OUT/launch-errors.txt"
test -s "$OUT/$DEMO-$D.yaml"
