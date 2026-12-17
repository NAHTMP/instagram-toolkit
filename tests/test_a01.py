"""Synthetic temporal comparisons and local capture workflow."""

import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from instagram_toolkit.agents.a01.analyzer import analyze
from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.export_parser import parse
from instagram_toolkit.core.models import Snapshot
from instagram_toolkit.core.snapshots import capture

ROOT = Path(__file__).resolve().parents[1]
WHEN = datetime(2025, 1, 1, tzinfo=UTC)
A, B, C = "it05_fake_a", "it05_fake_b", "it05_fake_c"


def rows(*names: str) -> bytes:
    return json.dumps([{"string_list_data": [{"value": n, "timestamp": 1}]}
                       for n in names]).encode()


def snapshot(day: int, *names: str) -> Snapshot:
    return capture("synthetic", parse({"followers.json": rows(*names)}),
                   WHEN + timedelta(days=day))


class TemporalTests(unittest.TestCase):
    def test_disappearances(self) -> None:
        old = snapshot(0, C, " IT05_FAKE_A ", B, B)
        new = snapshot(1, B.upper(), "it05_fake_d")
        result = analyze(old, new)
        self.assertEqual(result.previous_snapshot_id, old.snapshot_id)
        self.assertEqual(result.current_snapshot_id, new.snapshot_id)
        self.assertEqual(result.previous_follower_count, 3)
        self.assertEqual(result.current_follower_count, 2)
        self.assertEqual(result.observed_unfollower_count, 2)
        x, y = result.observed_unfollowers
        self.assertEqual((x.account.username, y.account.username), (A, C))
        self.assertEqual(x.account.original, " IT05_FAKE_A ")
        self.assertEqual(x.occurred_at, datetime.fromtimestamp(1, UTC))
        self.assertTrue(result.provisional)
        with self.assertRaises(ValidationError):
            replace(result, observed_unfollowers=(y, x))
        with self.assertRaises(ValidationError):
            replace(result, previous_follower_count=1)

    def test_empty_and_unchanged(self) -> None:
        for before, after, count in (
            ((A,), (A,), 0), ((), (), 0), ((), (B,), 0), ((A,), (), 1),
        ):
            with self.subTest(before=before, after=after):
                result = analyze(snapshot(0, *before), snapshot(1, *after))
                self.assertEqual(result.observed_unfollower_count, count)
                self.assertTrue(result.provisional)
                self.assertIn("unknown", result.uncertainty)

    def test_identity_and_order(self) -> None:
        old, new = snapshot(0, A), snapshot(1, B)
        for pair in ((old, old), (new, old), (old, snapshot(0, C)),
                     (old, replace(new, snapshot_id=old.snapshot_id)),
                     (old, replace(new, account_label="other"))):
            with self.assertRaises(ValidationError):
                analyze(*pair)

    def test_unusable_followers(self) -> None:
        for files in ({}, {"followers.json": b"{"},
                      {"followers_2.json": b"[]"}):
            bad = capture("synthetic", parse(files), WHEN)
            with self.assertRaises(ValidationError):
                analyze(snapshot(-1, A), bad)
            with self.assertRaises(ValidationError):
                analyze(bad, snapshot(1, A))

    def test_capture_and_compare(self) -> None:
        def run(module, *args, code=0, warning=None):
            result = subprocess.run(
                [sys.executable, "-m", "instagram_toolkit." + module,
                 "--account", "synthetic", "--snapshot-dir", str(storage),
                 *map(str, args)], cwd=ROOT, capture_output=True,
                text=True, encoding="utf-8", timeout=15,
            )
            self.assertEqual(result.returncode, code, result.stderr)
            if warning:
                self.assertIn(warning, result.stderr)
                self.assertNotIn(B, result.stderr)
            return result.stdout.strip()

        with tempfile.TemporaryDirectory() as folder:
            storage = Path(folder) / "snapshots"
            source = Path(folder) / "followers_1.json"
            source.write_bytes(rows(A, B))
            old = run("core.capture", "--export", source)
            source.write_bytes(rows(B))
            new = run("core.capture", "--export", source)
            args = ("agents.a01", "--previous-snapshot-id", old,
                    "--current-snapshot-id", new)
            data = json.loads(run(*args, "--format", "json"))
            self.assertEqual(data["observed_unfollower_count"], 1)
            self.assertTrue(data["provisional"])
            target = Path(folder) / "report.txt"
            self.assertEqual(run(*args, "--output", target), "")
            self.assertIn(A, target.read_text(encoding="utf-8"))
            run(*args, "--output", target, code=4)
            run(*args[:-1], old, code=3)
            run("agents.a01", "--previous-snapshot-id", old, code=2)

            # Preserve usable followers and keep diagnostics off stdout.
            (source.parent / "following.json").write_bytes(b"{")
            repeated = run("core.capture", "--export", source.parent,
                           warning="damaged following data")
            unchanged = run("agents.a01", "--previous-snapshot-id", new,
                            "--current-snapshot-id", repeated, "--format",
                            "json", warning="identical follower datasets")
            self.assertEqual(json.loads(unchanged)["observed_unfollower_count"],
                             0)
