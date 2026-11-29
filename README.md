# ros2-snapshot

Save a live ROS 2 system (nodes, topics, QoS, services, actions, parameters) to **one YAML file**, and later **diff two snapshots in plain English**.

> "What changed between yesterday's working robot and today's broken one?"

`ros2 param dump` gives you one node's parameters. `ros2 node info` and `ros2 topic info -v` give you one thing at a time. `ros2-snapshot` captures the whole running graph in a single, sorted, diff-friendly file and tells you what is different.

Tested in CI against live demo nodes on **ROS 2 Humble and Jazzy**. The diff logic is plain Python (no ROS needed) and runs on Python 3.10–3.13.

## Install

Install from PyPI into the same Python environment as your ROS 2 install:

```bash
source /opt/ros/jazzy/setup.bash       # or humble, etc.
pip install ros2-snapshot
# On Ubuntu 24.04 system Python you may need: pip install --break-system-packages ros2-snapshot
```

`save` and `apply` need `rclpy` (from your sourced ROS 2 setup). `diff` only needs Python and PyYAML, so you can compare snapshots on any machine, including a laptop without ROS.

## Quick start

```bash
# On the robot, while it works:
ros2-snapshot save good.yaml

# ...later, when it doesn't:
ros2-snapshot save broken.yaml

# Anywhere:
ros2-snapshot diff good.yaml broken.yaml
```

`diff` exits `0` when the snapshots match, `1` when they differ and `2` on errors, so it drops straight into scripts and CI checks.

### Example

The two files in [`examples/`](https://github.com/fitzyracing1/ros2-snapshot/tree/main/examples) were captured by this repo's CI on ROS 2 Jazzy (see [`tests/integration/run.sh`](https://github.com/fitzyracing1/ros2-snapshot/blob/main/tests/integration/run.sh)): `before.yaml` with `talker`, `listener`, `parameter_blackboard` and `fibonacci_action_server` running; `after.yaml` after swapping the listener for `listener_best_effort`, stopping the action server, starting a second talker and changing two parameters. Running

```bash
ros2-snapshot diff examples/before.yaml examples/after.yaml
```

prints:

```text
before: examples/before.yaml (jazzy on 427eb3512ba0 at 2026-11-29T06:53:42Z)
after:  examples/after.yaml (jazzy on 427eb3512ba0 at 2026-11-29T06:53:53Z)

Nodes:
  - node /fibonacci_action_server removed (was: 6 params; publishes /parameter_events, /rosout; subscribes to /parameter_events; provides action /fibonacci)
  + node /status_talker added (6 params; publishes /parameter_events, /robot_status, /rosout; subscribes to /parameter_events)

Parameters:
  ~ /parameter_blackboard param mode: "auto" -> "manual"
  ~ /parameter_blackboard param robot_speed: 1.0 -> 2.5

Topics:
  + topic /robot_status added [std_msgs/msg/String]

QoS:
  ~ topic /chatter subscriber /listener qos reliability: "reliable" -> "best_effort"

6 differences: 2 nodes, 2 parameters, 1 topic, 1 QoS setting.
```

Note the last line of the diff: the new listener kept the node name `/listener`, so nothing looks different in `ros2 node list`, but its subscription silently became best-effort.

### Output formats and filtering

```bash
ros2-snapshot diff a.yaml b.yaml --format markdown   # for PR comments / issues
ros2-snapshot diff a.yaml b.yaml --format json       # for scripts
ros2-snapshot diff a.yaml b.yaml --ignore 'param:*:use_sim_time' --ignore 'node:/rviz*'
```

Every change has a stable `path` (shown in the JSON output) that `--ignore` globs match against:

| change | path |
| --- | --- |
| node added/removed | `node:/talker` |
| parameter | `param:/talker:rate` |
| node connection | `publishers:/talker:/chatter` (also `subscribers`, `services`, `service_clients`, `action_servers`, `action_clients`) |
| topic added/removed/type | `topic:/chatter` |
| QoS | `qos:/chatter:subscriber:/listener:reliability` |

For example, `--ignore 'qos:*' --ignore 'node:/status_talker' -f markdown` on the example files gives:

```markdown
## ros2-snapshot diff: `before.yaml` → `after.yaml`

- **before:** `before.yaml` (jazzy on 427eb3512ba0 at 2026-11-29T06:53:42Z)
- **after:** `after.yaml` (jazzy on 427eb3512ba0 at 2026-11-29T06:53:53Z)

**4 differences: 1 node, 2 parameters, 1 topic.**

### Nodes

- `-` node /fibonacci_action_server removed (was: 6 params; publishes /parameter_events, /rosout; subscribes to /parameter_events; provides action /fibonacci)

### Parameters

- `~` /parameter_blackboard param mode: "auto" -> "manual"
- `~` /parameter_blackboard param robot_speed: 1.0 -> 2.5

### Topics

- `+` topic /robot_status added [std_msgs/msg/String]
```

## Restoring parameters: `apply`

`apply` pushes parameter values from a snapshot back onto the running nodes. It is a **dry run unless you pass `--execute`**:

```bash
ros2-snapshot apply good.yaml --node /parameter_blackboard
```

Output from the CI run, after the parameters had been changed:

```text
would set /parameter_blackboard mode: "manual" -> "auto"
would set /parameter_blackboard robot_speed: 2.5 -> 1.0
2 parameter(s) differ from the snapshot.
dry run: nothing was changed. Re-run with --execute to apply.
```

and with `--execute`:

```text
setting /parameter_blackboard mode: "manual" -> "auto"
setting /parameter_blackboard robot_speed: 2.5 -> 1.0
2 parameter(s) differ from the snapshot.
set /parameter_blackboard mode
set /parameter_blackboard robot_speed
```

`apply` only sets parameters that are already declared on the running node (it reports the others as skipped), restricts to nodes with `--node GLOB`, skips `--ignore 'NODE:PARAM'` globs, and exits `2` if any set is rejected (e.g. a read-only parameter). It does not start or stop nodes or change topics.

## `ros2 snapshot` verb

If the package is installed in the same environment as `ros2cli`, the same commands are also available as a `ros2` verb:

```bash
ros2 snapshot save now.yaml
ros2 snapshot diff good.yaml now.yaml
```

The standalone `ros2-snapshot` command always works and is what the docs above use.

## What is captured

```yaml
metadata:            # not compared by diff
  created: '2026-11-29T06:53:42Z'
  hostname: 427eb3512ba0
  rmw_implementation: rmw_fastrtps_cpp
  ros_distro: jazzy
  ros_domain_id: 0
  tool_version: 0.1.0
nodes:
  /parameter_blackboard:
    action_clients: {}
    action_servers: {}
    parameters:
      mode: auto
      robot_speed: 1.0
      use_sim_time: false
      # ...
    publishers:
      /parameter_events:
      - rcl_interfaces/msg/ParameterEvent
    # subscribers, services, service_clients ...
topics:
  /chatter:
    publishers:
      /talker:
        deadline: infinite
        depth: 0
        durability: volatile
        history: unknown
        lifespan: infinite
        liveliness: automatic
        liveliness_lease_duration: infinite
        reliability: reliable
    subscribers:
      /listener: { ... }
    types:
    - std_msgs/msg/String
snapshot_version: 1
```

(Excerpt of [`examples/before.yaml`](https://github.com/fitzyracing1/ros2-snapshot/blob/main/examples/before.yaml); a few keys trimmed here for space.)

- **Every node**: all parameters (via the node's parameter services), publishers, subscribers, services, service clients, action servers and action clients, each with message types.
- **Every topic**: types, and the QoS of every publisher and subscriber endpoint as reported by DDS discovery.
- Keys are sorted, so capturing an unchanged system twice gives identical `nodes`/`topics` sections (CI checks this). Snapshots are friendly to `git diff` too.

Options for `save`: `--wait` (minimum discovery time, default 2 s), `--max-wait` (stop waiting for the graph to settle, default 15 s), `--timeout` (per parameter-service call, default 5 s), `--include-hidden` (names with a `_` segment, e.g. the ros2cli daemon and `/_action/` topics), `--no-params`.

### Limitations

- QoS comes from discovery, and DDS does not share a remote endpoint's **history/depth**, so those usually show as `unknown`/`0`. Reliability, durability, liveliness, deadline and lifespan are reported.
- Nodes that disable parameter services get `parameters: null` (shown as "could not be read" in diffs, never as a false change).
- Discovery is asynchronous: `save` waits until the graph stops changing, but on large or lossy networks you may want a larger `--wait`.
- Multiple endpoints from the same node on the same topic are keyed `/node`, `/node#2`, ...

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[test]'
pytest -q --ignore=tests/integration
```

The diff, formatting, snapshot I/O and `apply` planning code is pure Python and unit-tested without ROS. `tests/integration/run.sh` is the live test: CI runs it inside `ros:humble` and `ros:jazzy` containers with `demo_nodes_cpp` and `action_tutorials_cpp`, checking `save` determinism, `diff` output and exit codes, `apply` dry run and `--execute`, and the `ros2 snapshot` verb. Its snapshots and outputs are uploaded as CI artifacts.

## License

MIT, see [LICENSE](https://github.com/fitzyracing1/ros2-snapshot/blob/main/LICENSE).
