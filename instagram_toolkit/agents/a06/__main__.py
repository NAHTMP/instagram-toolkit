"""Run a local relationship audit."""

import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path

from instagram_toolkit.core.acquisition import load_export
from instagram_toolkit.core.cli import (
    configure_logging, relationship_arguments, write_report,
)
from instagram_toolkit.core.exceptions import (
    ExportError, SnapshotError, ValidationError,
)
from instagram_toolkit.core.snapshots import load

from .analyzer import Result, analyze


def _render(result: Result, fmt: str | None) -> str:
    result.validate()
    ratio = result.follower_to_following_ratio
    rate = result.following_reciprocity_rate
    if fmt == "json":
        payload = dict(
            asdict(result), agent="A06", schema_version=1,
            non_mutual_following_count=result.non_mutual_following_count,
            non_mutual_follower_count=result.non_mutual_follower_count,
            follower_to_following_ratio=ratio, following_reciprocity_rate=rate,
            follower_growth=result.follower_growth, warnings=result.warnings,
        )
        return json.dumps(payload, sort_keys=True, allow_nan=False) + "\n"
    lines = [
        "A06 - Account Auditor (provisional)",
        f"Source: {result.source_type}",
        f"Observed followers: {result.follower_count}",
        f"Observed following: {result.following_count}",
        f"Mutual: {result.mutual_count}",
        f"Non-mutual following: {result.non_mutual_following_count}",
        f"Non-mutual followers: {result.non_mutual_follower_count}",
        "Follower-to-following ratio: " + (
            "unavailable" if ratio is None else f"{ratio:.4g}"),
        "Following reciprocity: " + (
            "unavailable" if rate is None else f"{rate:.2%}"),
        f"Completeness: followers={result.followers_completeness}, "
        f"following={result.following_completeness}",
    ]
    if result.follower_growth is not None:
        lines.append(f"Previous followers: {result.previous_follower_count}")
        lines.append(f"Observed net follower change: {result.follower_growth:+d}")
    return "\n".join([*lines, *result.warnings]) + "\n"


def main() -> int:
    args = relationship_arguments("A06 - Account Auditor", history=True)
    configure_logging(args.log_level)
    if args.export is None and args.snapshot_id is None:
        logging.getLogger(__package__).info("No input selected.")
        return 0
    try:
        if args.export is not None:
            result = analyze(load_export(args.export))
        else:
            root = args.snapshot_dir or Path("snapshots")
            current = load(args.account, args.snapshot_id, root=root)
            previous = None
            if args.previous_snapshot_id is not None:
                previous = load(args.account, args.previous_snapshot_id, root=root)
            result = analyze(current, previous)
        content = _render(result, args.format)
    except (ExportError, SnapshotError, ValidationError, OSError):
        print("A06: check both lists, snapshot identity and acquisition order.",
              file=sys.stderr)
        return 3
    try:
        if args.output is None:
            sys.stdout.buffer.write(content.encode("utf-8"))
            sys.stdout.buffer.flush()
        else:
            write_report(args.output, content)
    except (OSError, NotImplementedError, UnicodeError):
        print("A06: report could not be published. Check destination and "
              "hard-link support.", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
