"""Optional ``ros2 snapshot`` verb, registered via the ``ros2cli.command`` entry point.

Only importable inside a sourced ROS 2 environment; the standalone
``ros2-snapshot`` command does not need it.
"""

from ros2cli.command import CommandExtension

from .cli import add_subcommands


class SnapshotCommand(CommandExtension):
    """Save a live ROS 2 system to one YAML file and diff two snapshots."""

    def add_arguments(self, parser, cli_name):
        add_subcommands(parser)

    def main(self, *, parser, args):
        if not getattr(args, "func", None):
            parser.print_help()
            return 0
        return args.func(args)
