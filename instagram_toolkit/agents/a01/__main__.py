"""Run A01 against two saved snapshots."""

import argparse
import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path

from instagram_toolkit.core.cli import (
    _path, configure_logging, create_parser, write_report,
)
from instagram_toolkit.core.exceptions import SnapshotError, ValidationError
from instagram_toolkit.core.snapshots import load

from .analyzer import Result, analyze


def _render(result: Result, fmt: str) -> str:
    result.validate()
    if fmt == "json":
        return json.dumps(asdict(result), sort_keys=True, ensure_ascii=False,
                          default=lambda dt: dt.isoformat()) + "\n"
    lines = [
        "A01 - Unfollower Tracker (provisional)",
        f"Previous: {result.previous_snapshot_id} "
        f"acquired {result.previous_acquired_at.isoformat()}",
        f"Current: {result.current_snapshot_id} "
        f"acquired {result.current_acquired_at.isoformat()}",
        f"Previous followers: {result.previous_follower_count}",
        f"Current followers: {result.current_follower_count}",
        f"Observed disappearances: {result.observed_unfollower_count}",
        result.uncertainty,
    ]
    lines.extend(row.account.username for row in result.observed_unfollowers)
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = create_parser("A01 - Unfollower Tracker (observed differences)")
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
    logger = logging.getLogger(__package__)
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
        content = _render(analyze(previous, current), args.format)
        if previous.export.followers == current.export.followers:
            print("Warning: identical follower datasets. Check that you "
                  "imported two different exports.", file=sys.stderr)
    except (SnapshotError, ValidationError, OSError):
        print("A01: check account, follower data and snapshot IDs. "
              "Previous acquisition must be strictly earlier.", file=sys.stderr)
        return 3
    try:
        if args.output is None:
            sys.stdout.buffer.write(content.encode("utf-8"))
            sys.stdout.buffer.flush()
        else:
            write_report(args.output, content)
    except (OSError, NotImplementedError, UnicodeError):
        print("A01: cannot publish report. Check destination and hard-link "
              "support. Existing files are protected.", file=sys.stderr)
        return 4
    logger.info("Provisional comparison completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
