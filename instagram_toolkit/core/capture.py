"""Create an account-scoped snapshot of a local relationship export."""

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from .acquisition import load_export
from .cli import _path, configure_logging, create_parser
from .exceptions import ExportError, SnapshotError, ValidationError
from .models import State
from .snapshots import capture, save
from .validation import require_usable


def main() -> int:
    parser = create_parser("Save a local follower snapshot and print its ID")
    parser.add_argument("--export", type=_path, required=True,
                        help="Export directory, ZIP or follower JSON file")
    parser.add_argument("--account", required=True, help="Stable account label")
    parser.add_argument("--snapshot-dir", type=_path, default=Path("snapshots"))
    parser.allow_abbrev = False
    parser.exit_on_error = False
    try:
        args = parser.parse_args()
    except argparse.ArgumentError:
        parser.error("invalid arguments. See --help")
    if not args.account.strip():
        parser.error("provide a nonblank account label")
    configure_logging(args.log_level)
    try:
        export = load_export(args.export)
        require_usable(export.followers)
        item = capture(args.account, export, datetime.now(UTC))
    except (ExportError, SnapshotError, ValidationError, OSError):
        print("Capture rejected. Check the account label and follower data.",
              file=sys.stderr)
        return 3
    try:
        save(item, root=args.snapshot_dir)
    except (SnapshotError, OSError):
        print("Cannot save snapshot. Check storage and hard-link support.",
              file=sys.stderr)
        return 4
    if export.following.state in (State.MALFORMED, State.PARTIAL):
        print("Warning: snapshot saved with damaged following data. "
              "A01 and A03 can use followers. Analyses requiring both "
              "lists need a fresh export.",
              file=sys.stderr)
    print(item.snapshot_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
