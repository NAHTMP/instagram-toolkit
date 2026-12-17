"""Shared CLI options and logging conventions."""

import argparse
import logging
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile


def create_parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--log-level",
        choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
        default="WARNING",
        help="Diagnostic verbosity for this run (default: WARNING).",
    )
    return parser


def configure_logging(level: str) -> None:
    logging.basicConfig(level=level, format="%(levelname)s %(name)s %(message)s")


def _path(value: str) -> Path:
    if not value.strip():
        raise argparse.ArgumentTypeError("provide a nonblank path")
    return Path(value)


def relationship_arguments(description: str, *, history: bool = False,
                           graph: bool = False) -> argparse.Namespace:
    parser = create_parser(description)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--export", type=_path, metavar="PATH",
                        help="Local export directory or ZIP with both lists")
    inputs.add_argument("--snapshot-id", metavar="ID",
                        help="Stored snapshot ID (requires --account)")
    if graph:
        inputs.add_argument("--graph", type=_path, metavar="PATH",
                            help="Authorized graph JSON with vertices and edges")
        parser.add_argument("--max-iterations", type=int, default=100,
                            help="Positive label propagation pass limit (default 100)")
    if history:
        inputs.add_argument("--current-snapshot-id", dest="snapshot_id",
                            metavar="ID", help="Alias for --snapshot-id")
        parser.add_argument("--previous-snapshot-id", metavar="ID",
                            help="Earlier snapshot for net follower change")
    parser.add_argument("--account", metavar="LABEL", help="Account label")
    parser.add_argument("--snapshot-dir", type=_path, metavar="PATH",
                        help="Snapshot root (default: snapshots)")
    parser.add_argument("--format", choices=("text", "json"))
    parser.add_argument("--output", type=_path, metavar="PATH",
                        help="Write a new private UTF-8 report")
    # argparse errors may otherwise echo private labels and paths.
    parser.exit_on_error = False
    parser.allow_abbrev = False
    try:
        args = parser.parse_args()
    except argparse.ArgumentError:
        parser.error("invalid arguments. See --help for supported options")
    if args.account is not None and not args.account.strip():
        parser.error("provide a nonblank account label")
    if graph and args.max_iterations < 1:
        parser.error("--max-iterations must be positive")
    if history and args.previous_snapshot_id is not None:
        if not args.snapshot_id or not args.previous_snapshot_id.strip():
            parser.error("history requires previous and current snapshot IDs")
    if args.snapshot_id is not None:
        if not args.snapshot_id or not args.account:
            parser.error("snapshot mode requires an ID and --account")
    elif args.snapshot_dir is not None:
        parser.error("--snapshot-dir requires --snapshot-id")
    elif args.export is None and not (graph and args.graph is not None):
        # Preserve the IT-01 logging-only invocation.
        options = sys.argv[1:]
        if options not in (["--log-level", args.log_level],
                           [f"--log-level={args.log_level}"]):
            choices = "--graph, --export" if graph else "--export"
            parser.error(f"supply {choices} or --snapshot-id with --account")
    return args


def write_report(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as tmp:
        tmp.write(content.encode("utf-8"))
        tmp.flush()
        os.fsync(tmp.fileno())
        tmp.close()
        os.link(tmp.name, path)
