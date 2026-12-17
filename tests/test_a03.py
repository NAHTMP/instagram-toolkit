"""Focused synthetic checks for new follower appearances."""

import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from instagram_toolkit.agents.a03.__main__ import _render
from instagram_toolkit.agents.a03.analyzer import analyze
from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.export_parser import parse
from instagram_toolkit.core.models import Completeness, Snapshot
from instagram_toolkit.core.snapshots import capture, save

ROOT = Path(__file__).resolve().parents[1]
START = datetime(2025, 1, 1, tzinfo=UTC)
A, B, C = "it06_fake_a", "it06_fake_b", "it06_fake_c"


def snapshot(day: int, *names: str) -> Snapshot:
    rows = [{"string_list_data": [{"value": name, "timestamp": 123}]}
            for name in names]
    export = parse({"followers_1.json": json.dumps(rows).encode()})
    return capture("synthetic", export, START + timedelta(days=day))


class NewFollowerTests(unittest.TestCase):
    def test_new_appearances(self) -> None:
        old = snapshot(0, A, "it06_fake_gone")
        original = f" {B.upper()} "
        new = snapshot(1, C, A.upper(), original, B)
        result = analyze(old, new)
        self.assertEqual(result.previous_snapshot_id, old.snapshot_id)
        self.assertEqual(result.current_snapshot_id, new.snapshot_id)
        self.assertEqual(result.previous_follower_count, 2)
        self.assertEqual(result.current_follower_count, 3)
        self.assertEqual(result.observed_new_follower_count, 2)
        first, second = result.observed_new_followers
        self.assertEqual((first.account.username, second.account.username),
                         (B, C))
        self.assertEqual(first.account.original, original)
        self.assertEqual((first.source, first.index), ("followers_1.json", 2))
        self.assertEqual(first.occurred_at, datetime.fromtimestamp(123, UTC))

    def test_empty_and_zero(self) -> None:
        for earlier, later, count in (
            ((A, B), (B,), 0), ((A,), (A,), 0), ((), (), 0),
            ((A,), (), 0), ((), (A,), 1),
        ):
            with self.subTest(earlier=earlier, later=later):
                result = analyze(snapshot(0, *earlier), snapshot(1, *later))
                self.assertEqual(result.observed_new_follower_count, count)
                self.assertTrue(result.provisional)
                self.assertIn("unknown", result.uncertainty)

    def test_invalid_pairs(self) -> None:
        old, new = snapshot(0, A), snapshot(1, B)
        for pair in ((old, old), (new, old), (old, snapshot(0, B)),
                     (old, replace(new, account_label="another"))):
            with self.assertRaises(ValidationError):
                analyze(*pair)
        for files in ({}, {"followers.json": b"{"},
                      {"followers_2.json": b"[]"}):
            bad = capture("synthetic", parse(files), START)
            with self.assertRaises(ValidationError):
                analyze(bad, new)
            with self.assertRaises(ValidationError):
                analyze(snapshot(-1, A), bad)

    def test_result_integrity(self) -> None:
        result = analyze(snapshot(0), snapshot(1, A, B))
        a, b = result.observed_new_followers
        for changes in (dict(observed_new_followers=(b, a)),
                        dict(observed_new_followers=(a, a)),
                        dict(current_follower_count=1),
                        dict(current_completeness=Completeness.INCOMPLETE)):
            with self.assertRaises(ValidationError):
                replace(result, **changes)
        object.__setattr__(result, "provisional", False)
        with self.assertRaises(ValidationError):
            _render(result, "json")

    def test_cli_report(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            storage = Path(folder) / "snapshots"
            old, new = snapshot(0, A), snapshot(1, A, B)
            for item in (old, new):
                save(item, root=storage)
            command = [
                sys.executable, "-m", "instagram_toolkit.agents.a03",
                "--account", old.account_label, "--snapshot-dir", str(storage),
                "--previous-snapshot-id", old.snapshot_id,
                "--current-snapshot-id", new.snapshot_id,
            ]

            def run(*args: str, code: int = 0) -> str:
                proc = subprocess.run(command + list(args), cwd=ROOT,
                                      capture_output=True, text=True,
                                      encoding="utf-8", timeout=15)
                self.assertEqual(proc.returncode, code, proc.stderr)
                return proc.stdout

            self.assertIn(B, run().splitlines())
            report = Path(folder) / "report.json"
            options = ("--format", "json", "--output", str(report))
            self.assertEqual(run(*options), "")
            raw = report.read_bytes()
            data = json.loads(raw)
            self.assertEqual(data["agent"], "A03")
            self.assertEqual(data["observed_new_follower_count"], 1)
            self.assertTrue(data["provisional"])
            run(*options, code=4)
            self.assertEqual(report.read_bytes(), raw)
