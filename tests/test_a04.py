"""Synthetic A04 analysis and CLI checks."""

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import chdir
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from instagram_toolkit.agents.a04.analyzer import analyze
from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.export_parser import parse
from instagram_toolkit.core.models import Completeness
from instagram_toolkit.core.snapshots import capture, save

ROOT = Path(__file__).resolve().parents[1]
A, B, C = "it04_fake_a", "it04_fake_b", "it04_fake_c"


def files(incoming=(A, B), outgoing=(B, C)) -> dict[str, bytes]:
    def rows(names, seconds):
        return [{"string_list_data": [{"value": n, "timestamp": seconds}]}
                for n in names]

    return {
        "followers_1.json": json.dumps(rows(incoming, 1)).encode(),
        "following.json": json.dumps({
            "relationships_following": rows(outgoing, 2)
        }).encode(),
    }


class MutualTests(unittest.TestCase):
    def test_intersection(self) -> None:
        for left, right, expected in (
            ((B, A), (A, B), (A, B)), ((A, B), (B, C), (B,)),
            ((A,), (C,), ()), ((), (), ()), ((B,), (), ()), ((), (A,), ()),
        ):
            with self.subTest(left=left, right=right):
                data = parse(files(left, right))
                result = analyze(data.followers, data.following)
                names = tuple(p.follower.account.username for p in result.mutual)
                self.assertEqual(names, expected)
                self.assertEqual(result.mutual_count, len(expected))
                self.assertTrue(result.provisional)
                self.assertIs(result.followers_completeness,
                              Completeness.UNKNOWN)

    def test_normalization_and_metadata(self) -> None:
        original = f" {B.upper()} "
        data = parse(files((original, B), (B,)))
        result = analyze(data.followers, data.following)
        pair, = result.mutual
        self.assertEqual(pair.follower.account.original, original)
        self.assertEqual(pair.following.account.original, B)
        self.assertEqual(pair.follower.occurred_at.timestamp(), 1)
        self.assertEqual(pair.following.occurred_at.timestamp(), 2)
        self.assertEqual(result.warnings[0].code, "duplicate")

    def test_reject_damaged_or_reversed(self) -> None:
        for sources in ({"following.json": files()["following.json"]},
                        files() | {"following.json": b"{"},
                        files() | {"followers_3.json": b"[]"}):
            data = parse(sources)
            with self.assertRaises(ValidationError):
                analyze(data.followers, data.following)
        data = parse(files())
        with self.assertRaises(ValidationError):
            analyze(data.following, data.followers)

    def test_result_contract(self) -> None:
        data = parse(files((A, B), (A, B)))
        result = analyze(data.followers, data.following)
        x, y = result.mutual
        for changes in (dict(mutual=(y, x)), dict(mutual=(x, x)),
                        dict(follower_count=1), dict(following_count=True),
                        dict(followers_completeness=Completeness.INCOMPLETE)):
            with self.assertRaises(ValidationError):
                replace(result, **changes)
        with self.assertRaises(ValidationError):
            replace(x, following=y.following)

    def test_cli(self) -> None:
        def run(*args, code=0):
            proc = subprocess.run(
                [sys.executable, "-m", "instagram_toolkit.agents.a04",
                 *map(str, args)], cwd=ROOT, capture_output=True,
                text=True, encoding="utf-8", timeout=15,
            )
            self.assertEqual(proc.returncode, code, proc.stderr)
            return proc.stdout

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "example.zip"
            with zipfile.ZipFile(archive, "w") as z:
                for name, raw in files().items():
                    z.writestr("nested/" + name, raw)
                    (root / name).write_bytes(raw)
            self.assertIn("Observed mutual: 1", run("--export", root))
            payload = json.loads(run("--export", archive, "--format", "json",
                                     "--log-level", "INFO"))
            self.assertEqual(payload["agent"], "A04")
            self.assertEqual(payload["mutual_count"], 1)
            self.assertTrue(payload["provisional"])
            item = capture("synthetic", parse(files()), datetime.now(UTC))
            with chdir(root):
                save(item)
            output = root / "report.json"
            args = ("--snapshot-id", item.snapshot_id, "--account", "synthetic",
                    "--snapshot-dir", root / "snapshots", "--format", "json",
                    "--output", output)
            self.assertEqual(run(*args), "")
            raw = output.read_bytes()
            self.assertEqual(json.loads(raw)["snapshot_id"], item.snapshot_id)
            self.assertEqual(run(*args, code=4), "")
            self.assertEqual(output.read_bytes(), raw)
            self.assertEqual(run("--export", root, *args, code=2), "")
            self.assertEqual(run("--export", root / "following.json", code=3),
                             "")
