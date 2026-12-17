"""Synthetic A06 audit checks."""

import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from instagram_toolkit.agents.a06.analyzer import analyze
from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.export_parser import parse
from instagram_toolkit.core.snapshots import capture, save

START = datetime(2025, 1, 1, tzinfo=UTC)
A, B, C, D = ("audit_fake_" + suffix for suffix in "abcd")


def files(incoming=(A, B, C), outgoing=(B, D)):
    def rows(names):
        return [{"string_list_data": [{"value": name, "timestamp": 1}]}
                for name in names]

    return {
        "followers_1.json": json.dumps(rows(incoming)).encode(),
        "following.json": json.dumps({
            "relationships_following": rows(outgoing)
        }).encode(),
    }


class AuditTests(unittest.TestCase):
    def test_counts_rates_and_quality(self):
        result = analyze(parse(files((A, B.upper(), B, C))))
        self.assertEqual((result.follower_count, result.following_count,
                          result.mutual_count), (3, 2, 1))
        self.assertEqual(result.non_mutual_follower_count, 2)
        self.assertEqual(result.non_mutual_following_count, 1)
        self.assertEqual(result.follower_to_following_ratio, 1.5)
        self.assertEqual(result.following_reciprocity_rate, 0.5)
        self.assertIsNone(result.follower_growth)
        self.assertTrue(result.provisional)
        self.assertIn("duplicate", " ".join(result.warnings))
        with self.assertRaises(ValidationError):
            replace(result, mutual_count=3)

    def test_unavailable_vs_zero(self):
        for followers in ((), (A,)):
            result = analyze(parse(files(followers, ())))
            self.assertIsNone(result.follower_to_following_ratio)
            self.assertIsNone(result.following_reciprocity_rate)
        result = analyze(parse(files((), (B,))))
        self.assertEqual(result.follower_to_following_ratio, 0)
        self.assertEqual(result.following_reciprocity_rate, 0)

    def test_history(self):
        old = capture("demo", parse(files()), START)
        new = capture("demo", parse(files((A,))), START + timedelta(days=1))
        self.assertEqual(analyze(new, old).follower_growth, -2)
        for invalid in (new, replace(old, account_label="other")):
            with self.assertRaises(ValidationError):
                analyze(new, invalid)
        with self.assertRaises(ValidationError):
            analyze(old, new)

    def test_invalid_inputs(self):
        for data in ({"followers_1.json": b"[]"},
                     files() | {"followers_1.json": b"{"}):
            with self.assertRaises(ValidationError):
                analyze(parse(data))

    def test_cli(self):
        def run(*args, code=0):
            proc = subprocess.run(
                [sys.executable, "-m", "instagram_toolkit.agents.a06",
                 *map(str, args)], cwd=Path(__file__).resolve().parents[1],
                capture_output=True, text=True, encoding="utf-8", timeout=15,
            )
            self.assertEqual(proc.returncode, code, proc.stderr)
            return proc.stdout

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, raw in files().items():
                (root / name).write_bytes(raw)
            self.assertIn("50.00%", run("--export", root))
            old = capture("demo", parse({"followers_1.json": b"[]"}), START)
            new = capture("demo", parse(files()), START + timedelta(days=1))
            for item in (old, new):
                save(item, root=root)
            args = ("--account", "demo", "--snapshot-dir", root,
                    "--current-snapshot-id", new.snapshot_id,
                    "--previous-snapshot-id", old.snapshot_id, "--format", "json")
            report = json.loads(run(*args))
            self.assertEqual(report["follower_growth"], 3)
            self.assertEqual(report["following_reciprocity_rate"], 0.5)
            self.assertTrue(report["provisional"])
            output = root / "audit.json"
            run(*args, "--output", output)
            self.assertEqual(json.loads(output.read_bytes()), report)
            self.assertEqual(run(*args, "--output", output, code=4), "")
            self.assertEqual(run("--export", root, "--previous-snapshot-id",
                                 old.snapshot_id, code=2), "")
