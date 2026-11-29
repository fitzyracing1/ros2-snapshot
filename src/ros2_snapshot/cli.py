"""Command-line interface: ``ros2-snapshot {save,diff,apply}``."""

from __future__ import annotations

import argparse
import fnmatch
import sys
from typing import List, Optional

from . import __version__
from .apply import SAME, SET, execute, plan
from .diff import diff
from .formatting import FORMATTERS
from .snapshot import SnapshotError, dump, load

EXIT_SAME, EXIT_DIFFERENT, EXIT_ERROR = 0, 1, 2


def add_subcommands(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="command", metavar="{save,diff,apply}")
    sub.required = True

    p = sub.add_parser("save", help="capture the live ROS 2 system into a YAML snapshot")
    p.add_argument("output", help="snapshot file to write ('-' for stdout)")
    p.add_argument("--wait", type=float, default=2.0, help="minimum seconds to let discovery run (default 2)")
    p.add_argument("--max-wait", type=float, default=15.0, help="give up waiting for the graph to stop changing after this many seconds (default 15)")
    p.add_argument("--timeout", type=float, default=5.0, help="per-node parameter service timeout (default 5)")
    p.add_argument("--include-hidden", action="store_true", help="include hidden nodes/topics (names starting with _)")
    p.add_argument("--no-params", action="store_true", help="skip reading parameters")
    p.set_defaults(func=cmd_save)

    p = sub.add_parser("diff", help="compare two snapshots in plain English")
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--format", "-f", choices=sorted(FORMATTERS), default="text")
    p.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="GLOB",
        help="skip changes whose path matches, e.g. 'param:*:use_sim_time' or 'node:/rviz*' (repeatable)",
    )
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser("apply", help="push parameters from a snapshot to running nodes (dry run unless --execute)")
    p.add_argument("snapshot")
    p.add_argument("--execute", action="store_true", help="actually set the parameters (default: dry run)")
    p.add_argument("--node", action="append", default=[], metavar="GLOB", help="only these nodes (repeatable)")
    p.add_argument("--ignore", action="append", default=[], metavar="NODE:PARAM", help="skip matching params, e.g. '*:use_sim_time'")
    p.add_argument("--wait", type=float, default=2.0)
    p.add_argument("--max-wait", type=float, default=15.0)
    p.add_argument("--timeout", type=float, default=5.0)
    p.set_defaults(func=cmd_apply)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ros2-snapshot",
        description="Save a live ROS 2 system to one YAML file and diff two snapshots.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    add_subcommands(parser)
    return parser


def cmd_save(args: argparse.Namespace) -> int:
    from .capture import RosUnavailableError, capture

    try:
        snap = capture(timeout=args.timeout, wait=args.wait, include_hidden=args.include_hidden, with_params=not args.no_params, max_wait=args.max_wait)
    except RosUnavailableError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    dump(snap, args.output)
    if args.output != "-":
        unreadable = [n for n, v in snap["nodes"].items() if v["parameters"] is None and not args.no_params]
        print(f"saved {len(snap['nodes'])} nodes and {len(snap['topics'])} topics to {args.output}", file=sys.stderr)
        if unreadable:
            print(f"note: parameters unavailable for {', '.join(unreadable)}", file=sys.stderr)
    return EXIT_SAME


def cmd_diff(args: argparse.Namespace) -> int:
    try:
        a, b = load(args.before), load(args.after)
    except (OSError, SnapshotError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    result = diff(a, b, ignore=args.ignore)
    sys.stdout.write(FORMATTERS[args.format](result, args.before, args.after))
    return EXIT_SAME if result.identical else EXIT_DIFFERENT


def cmd_apply(args: argparse.Namespace) -> int:
    from .capture import LiveGraph, RosUnavailableError

    try:
        snap = load(args.snapshot)
    except (OSError, SnapshotError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    try:
        graph = LiveGraph(timeout=args.timeout, wait=args.wait, include_hidden=True, max_wait=args.max_wait)
    except RosUnavailableError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    with graph:
        wanted = [n for n in snap["nodes"] if not args.node or any(fnmatch.fnmatchcase(n, pat) for pat in args.node)]
        graph.wait_for_nodes(wanted, args.max_wait)
        live = graph.live_parameters()
        items = plan(snap["nodes"], live, nodes=args.node, ignore=args.ignore)
        to_set = [i for i in items if i.status == SET]
        for item in items:
            if item.status != SAME:
                prefix = ("setting " if args.execute else "would set ") if item.status == SET else ""
                print(prefix + item.describe())
        print(f"{len(to_set)} parameter(s) differ from the snapshot.")
        if not args.execute:
            if to_set:
                print("dry run: nothing was changed. Re-run with --execute to apply.")
            return EXIT_SAME
        failures = 0
        for node, results in execute(items, graph).items():
            for name, (ok, reason) in sorted(results.items()):
                if ok:
                    print(f"set {node} {name}")
                else:
                    failures += 1
                    print(f"FAILED {node} {name}: {reason or 'rejected'}")
        return EXIT_ERROR if failures else EXIT_SAME


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
