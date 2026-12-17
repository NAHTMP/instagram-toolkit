"""Run A03 against two saved snapshots."""

import json
import logging
from dataclasses import asdict

from instagram_toolkit.core.temporal_cli import run_comparison

from .analyzer import Result, analyze


def _render(result: Result, fmt: str) -> str:
    result.validate()
    if fmt == "json":
        return json.dumps(asdict(result), sort_keys=True, ensure_ascii=False,
                          default=lambda dt: dt.isoformat()) + "\n"
    lines = [
        "A03 - New Follower Tracker (provisional)",
        f"Previous: {result.previous_snapshot_id} "
        f"acquired {result.previous_acquired_at.isoformat()}",
        f"Current: {result.current_snapshot_id} "
        f"acquired {result.current_acquired_at.isoformat()}",
        f"Previous followers: {result.previous_follower_count}",
        f"Current followers: {result.current_follower_count}",
        f"Observed new followers: {result.observed_new_follower_count}",
        result.uncertainty,
    ]
    lines.extend(row.account.username for row in result.observed_new_followers)
    return "\n".join(lines) + "\n"


def main() -> int:
    return run_comparison(
        "A03 - New Follower Tracker (observed differences)",
        logging.getLogger(__package__),
        lambda old, new, fmt: _render(analyze(old, new), fmt),
    )


if __name__ == "__main__":
    raise SystemExit(main())
