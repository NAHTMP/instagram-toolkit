"""Run A02 against a local export or an existing snapshot."""

import json
import logging
import os  # Retain the existing publication test patch point.
import sys
from dataclasses import asdict
from pathlib import Path

from instagram_toolkit.core.acquisition import load_export
from instagram_toolkit.core.cli import (
    configure_logging, relationship_arguments, write_report as _write,
)
from instagram_toolkit.core.exceptions import (
    ExportError, SnapshotError, ValidationError,
)
from instagram_toolkit.core.snapshots import load

from .analyzer import Result, analyze


def _render(result: Result, fmt: str | None) -> str:
    if type(result) is not Result:
        raise ValidationError("expected A02 result")
    result.validate()
    if fmt == "json":
        return json.dumps(asdict(result), sort_keys=True, ensure_ascii=False,
                          default=lambda dt: dt.isoformat()) + "\n"
    lines = [
        "A02 - Non-Mutual Tracker (provisional)",
        f"Source: {result.source_type}",
        f"Followers: {result.follower_count}",
        f"Following: {result.following_count}",
        f"Observed mutual: {result.mutual_count}",
        f"Observed non-mutual: {result.non_mutual_count}",
        f"Completeness: followers={result.followers_completeness}, "
        f"following={result.following_completeness}",
        result.uncertainty,
    ]
    if result.warnings:
        lines.append(f"Validation warnings: {len(result.warnings)} duplicates")
    lines.append("Following usernames absent from supplied followers:")
    lines.extend(r.account.username for r in result.non_mutual)
    if not result.non_mutual:
        lines.append("(none observed)")
    return "\n".join(lines) + "\n"


def main() -> int:
    args = relationship_arguments(
        "A02 - Non-Mutual Tracker (observed records only)"
    )
    configure_logging(args.log_level)
    logger = logging.getLogger(__package__)
    if args.export is None and args.snapshot_id is None:
        logger.info("No input selected.")
        return 0
    try:
        snapshot = None
        if args.export is not None:
            export = load_export(args.export)
        else:
            snapshot = load(args.account, args.snapshot_id,
                            root=args.snapshot_dir or Path("snapshots"))
            export = snapshot.export
        result = analyze(export.followers, export.following,
                         account_label=args.account,
                         source_type=export.source_type, snapshot=snapshot)
    except (ExportError, SnapshotError, ValidationError, OSError):
        print("A02: input rejected. Check both datasets, snapshot identity "
              "and schema.", file=sys.stderr)
        return 3
    try:
        content = _render(result, args.format)
        if args.output is None:
            sys.stdout.buffer.write(content.encode("utf-8"))
            sys.stdout.buffer.flush()
        else:
            _write(args.output, content)
    except ValidationError:
        print("A02: inconsistent result rejected.", file=sys.stderr)
        return 3
    except (OSError, NotImplementedError, UnicodeError):
        print("A02: cannot publish result. Check the destination, permissions "
              "and hard-link support. Existing files are protected.",
              file=sys.stderr)
        return 4
    logger.info("Provisional analysis completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
