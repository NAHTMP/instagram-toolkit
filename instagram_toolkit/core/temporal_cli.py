"""CLI for comparing two snapshots from one account."""

import argparse
import logging
import sys
from collections.abc import Callable
from pathlib import Path

from .cli import _path, configure_logging, create_parser, write_report
from .exceptions import SnapshotError, ValidationError
from .models import Snapshot
from .snapshots import load


def run_comparison(
    description: str, logger: logging.Logger,
    report: Callable[[Snapshot, Snapshot, str], str],
) -> int:
    agent = description.split()[0]
    parser = create_parser(description)
    parser.add_argument("--previous-snapshot-id", metavar="ID")
    parser.add_argument("--current-snapshot-id", metavar="ID")
    parser.add_argument("--account", metavar="LABEL")
    parser.add_argument("--snapshot-dir", type=_path, default=Path("snapshots"))
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--output", type=_path, metavar="PATH")
    parser.allow_abbrev = False
    parser.exit_on_error = False
    try:
        args = parser.parse_args()
    except argparse.ArgumentError:
        parser.error("invalid arguments. See --help")
    configure_logging(args.log_level)
    if sys.argv[1:] in ([], ["--log-level", args.log_level],
                        [f"--log-level={args.log_level}"]):
        logger.info("No snapshots selected.")
        return 0
    if not (args.account and args.account.strip() and args.previous_snapshot_id
            and args.current_snapshot_id):
        parser.error("supply --account and both snapshot IDs")
    try:
        previous = load(args.account, args.previous_snapshot_id,
                        root=args.snapshot_dir)
        current = load(args.account, args.current_snapshot_id,
                       root=args.snapshot_dir)
        content = report(previous, current, args.format)
        if previous.export.followers == current.export.followers:
            print("Warning: identical follower datasets. Check that you "
                  "imported two different exports.", file=sys.stderr)
    except (SnapshotError, ValidationError, OSError):
        print(f"{agent}: check account, follower data and snapshot IDs. "
              "Previous acquisition must be strictly earlier.", file=sys.stderr)
        return 3
    try:
        if args.output is None:
            sys.stdout.buffer.write(content.encode("utf-8"))
            sys.stdout.buffer.flush()
        else:
            write_report(args.output, content)
    except (OSError, NotImplementedError, UnicodeError):
        print(f"{agent}: cannot publish report. Check destination and hard-link "
              "support. Existing files are protected.", file=sys.stderr)
        return 4
    logger.info("Provisional comparison completed.")
    return 0
