"""A02 tests using synthetic relationship rows and disposable local files."""

import hashlib
import json
import subprocess
import sys
import tempfile
import tracemalloc
import unittest
import zipfile
from contextlib import chdir
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from instagram_toolkit.agents.a02 import analyzer
from instagram_toolkit.agents.a02.__main__ import _write
from instagram_toolkit.agents.a02.analyzer import analyze
from instagram_toolkit.core.acquisition import load_export
from instagram_toolkit.core.exceptions import SnapshotError, ValidationError
from instagram_toolkit.core.export_parser import parse
from instagram_toolkit.core.models import Completeness, Dataset, Relationship, State
from instagram_toolkit.core.snapshots import capture, load, save
from instagram_toolkit.core.validation import require_usable

ROOT = Path(__file__).resolve().parents[1]
F = "followers_1.json"
G = "following.json"
A, B, C = "it03_fake_a", "it03_fake_b", "it03_fake_c"
WHEN = datetime(2024, 1, 1, tzinfo=UTC)


def files(incoming: tuple = (A,), outgoing: tuple = (A, B)) -> dict[str, bytes]:
    def rows(names: tuple) -> list:
        return [{"string_list_data": [{"value": n, "timestamp": 1}]}
                for n in names]

    return {
        F: json.dumps(rows(incoming)).encode(),
        G: json.dumps({"relationships_following": rows(outgoing)}).encode(),
    }


class AnalysisTests(unittest.TestCase):
    def test_difference(self) -> None:
        for incoming, outgoing, expected in (
            ((A,), (C, B), (B, C)), ((A, B), (B, A), ()),
            ((A, B), (B, C), (C,)), ((), (), ()),
            ((), (A,), (A,)), ((A,), (), ()),
        ):
            with self.subTest(incoming=incoming, outgoing=outgoing):
                export = parse(files(incoming, outgoing))
                original = deepcopy(export)
                result = analyze(export.followers, export.following)
                self.assertEqual(export, original)
                self.assertEqual(result.follower_count, len(incoming))
                self.assertEqual(result.following_count, len(outgoing))
                self.assertEqual(result.non_mutual_count, len(expected))
                self.assertEqual(result.mutual_count,
                                 len(outgoing) - len(expected))
                self.assertEqual(tuple(r.account.username
                                       for r in result.non_mutual), expected)
                self.assertTrue(result.provisional)
                self.assertIs(result.followers_completeness,
                              Completeness.UNKNOWN)
                self.assertIs(result.following_completeness,
                              Completeness.UNKNOWN)
                self.assertIn("unknown", result.uncertainty)
                self.assertIs(result.analyzed_at.tzinfo, UTC)

    def test_metadata_and_duplicates(self) -> None:
        raw = " IT03_FAKE_B "
        export = parse(files((A, A.upper()), (A.upper(), raw, B)))
        result = analyze(export.followers, export.following)
        self.assertEqual((result.follower_count, result.following_count),
                         (1, 2))
        self.assertEqual([w.code for w in result.warnings], ["duplicate"] * 2)
        record, = result.non_mutual
        self.assertEqual(record.account.original, raw)
        self.assertEqual(record.account.username, B)
        self.assertEqual(record.occurred_at, datetime.fromtimestamp(1, UTC))
        self.assertEqual((record.source, record.index), (G, 1))
        with self.assertRaises(ValidationError):
            replace(result, mutual_count=0)

    def test_order_is_independent_of_input_order(self) -> None:
        for order in ((C, B, A), (A, B, C), (B, A, C)):
            export = parse(files((B,), order))
            result = analyze(export.followers, export.following)
            self.assertEqual([r.account.username for r in result.non_mutual],
                             [A, C])

    def test_bad_inputs(self) -> None:
        for name in (F, G):
            for state in (State.MISSING, State.MALFORMED, State.PARTIAL):
                with self.subTest(name=name, state=state):
                    data = files()
                    if state is State.MISSING:
                        del data[name]
                    elif state is State.MALFORMED:
                        data[name] = b"{"
                    else:
                        data[name] = data[name].replace(b"[{", b"[{},{", 1)
                    export = parse(data)
                    bad = export.followers if name == F else export.following
                    self.assertIs(bad.state, state)
                    with self.assertRaises(ValidationError):
                        analyze(export.followers, export.following)
                    object.__setattr__(bad, "state",
                                       State.VALID if bad.records else State.EMPTY)
                    with self.assertRaises(ValidationError):
                        analyze(export.followers, export.following)

    def test_directions(self) -> None:
        export = parse(files())
        a, b = export.followers, export.following
        for pair in ((a, a), (b, b), (b, a)):
            with self.assertRaises(ValidationError):
                analyze(*pair)

    def test_provenance(self) -> None:
        export = parse(files())
        item = capture("synthetic", export, WHEN)
        with self.assertRaises(ValidationError):
            analyze(export.followers, export.following, snapshot=item,
                    account_label="other")
        with self.assertRaises(ValidationError):
            analyze(export.followers, parse(files((), ())).following,
                    snapshot=item)

    def test_both_guards(self) -> None:
        export = parse(files())
        with patch.object(analyzer, "require_usable",
                          wraps=require_usable) as guard:
            analyze(export.followers, export.following)
        self.assertEqual([c.args[0] for c in guard.call_args_list],
                         [export.followers, export.following])


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "data"
        self.source.mkdir()
        for name, body in files().items():
            (self.source / name).write_bytes(body)

    def cli(self, *args: object, code: int = 0) -> subprocess.CompletedProcess:
        result = subprocess.run(
            [sys.executable, "-m", "instagram_toolkit.agents.a02",
             *map(str, args)], cwd=ROOT, capture_output=True, timeout=20,
            text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, code, result.stderr)
        if code:
            self.assertFalse(result.stdout)
            self.assertTrue(result.stderr)
        return result

    def test_help(self) -> None:
        out = self.cli("--help").stdout
        for flag in ("--account", "--snapshot-id", "--snapshot-dir",
                     "--export", "--format", "--output", "--log-level"):
            self.assertIn(flag, out)

    def test_text(self) -> None:
        text = self.cli("--export", self.source).stdout
        for phrase in ("provisional", "unknown", "Followers: 1",
                       "Following: 2", "Observed mutual: 1",
                       "Observed non-mutual: 1", B):
            self.assertIn(phrase, text)

    def test_zip_json(self) -> None:
        archive = self.root / "synthetic.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for name, body in files().items():
                z.writestr("sub/" + name, body)
        proc = self.cli("--export", archive, "--format", "json",
                        "--log-level", "INFO", "--account", "synthetic")
        data = json.loads(proc.stdout)
        self.assertIn("INFO", proc.stderr)
        self.assertNotIn(B, proc.stderr)
        self.assertEqual(data["agent"], "A02")
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["source_type"], "zip")
        self.assertEqual(data["account_label"], "synthetic")
        self.assertEqual(data["non_mutual"][0]["account"]["username"], B)
        self.assertTrue(data["provisional"])
        self.assertIsNone(data["acquired_at"])
        self.assertIsNone(data["snapshot_id"])

    def test_zero_observed(self) -> None:
        (self.source / G).write_bytes(files((), (A,))[G])
        text = self.cli("--export", self.source).stdout
        self.assertIn("none observed", text)
        self.assertIn("do not prove", text)
        data = json.loads(self.cli("--export", self.source,
                                   "--format", "json").stdout)
        self.assertTrue(data["provisional"])
        self.assertEqual(data["followers_completeness"], "unknown")
        self.assertEqual(data["non_mutual"], [])

    def test_arguments(self) -> None:
        for args in ((), ("--snapshot-id", "id"), ("--account", "label"),
                     ("--export", self.source, "--snapshot-id", "id"),
                     ("--export", self.source, "--snapshot-dir", self.root),
                     ("--format", "xml"), ("--export", "")):
            with self.subTest(args=args):
                self.cli(*args, code=2)

    def test_argument_privacy(self) -> None:
        for args in (("--format", B), ("--log-level", B), (B,)):
            proc = self.cli(*args, code=2)
            self.assertNotIn(B, proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)

    def test_input_failure(self) -> None:
        for path in (self.source / F, self.source / G, self.root / "absent"):
            self.cli("--export", path, code=3)
        (self.source / F).write_bytes(b"{")
        proc = self.cli("--export", self.source, "--log-level", "DEBUG",
                        code=3)
        self.assertNotIn(B, proc.stderr)
        self.assertNotIn(str(self.source), proc.stderr)

    def snapshot(self) -> tuple[Path, list]:
        item = capture("synthetic", parse(files()), WHEN)
        with chdir(self.root):
            path = save(item).absolute()
        folder = self.root / "alternate"
        path.parents[1].rename(folder)
        return folder / path.parent.name / path.name, [
            "--snapshot-id", item.snapshot_id, "--snapshot-dir", folder,
            "--account", item.account_label,
        ]

    def test_snapshot(self) -> None:
        path, args = self.snapshot()
        data = json.loads(self.cli(*args, "--format", "json").stdout)
        self.assertEqual(data["snapshot_id"], path.stem)
        self.assertEqual(data["source_type"], "snapshot")
        self.assertEqual(data["acquired_at"], WHEN.isoformat())
        self.assertNotEqual(data["acquired_at"], data["analyzed_at"])
        self.assertEqual(data["non_mutual"][0]["occurred_at"],
                         "1970-01-01T00:00:01+00:00")
        self.cli(*args[:-1], "different", code=3)
        with self.assertRaises(SnapshotError):
            load("different", path.stem, root=path.parents[1])

    def test_snapshot_semantics(self) -> None:
        path, args = self.snapshot()
        original = json.loads(path.read_bytes())
        for change in ("version", "state", "label"):
            data = deepcopy(original)
            if change == "version":
                data["schema_version"] = 99
            elif change == "state":
                data["export"]["followers"]["state"] = "empty"
            else:
                data["account_label"] = "other"
            del data["sha256"]
            raw = json.dumps(data, sort_keys=True, separators=(",", ":"))
            data["sha256"] = hashlib.sha256(raw.encode()).hexdigest()
            path.write_text(json.dumps(data), encoding="utf-8")
            self.cli(*args, code=3)

    def test_report(self) -> None:
        path = self.root / "reports" / "private.json"
        args = ("--export", self.source, "--format", "json",
                "--account", "synthetic-\u00e9", "--output", path)
        self.assertFalse(self.cli(*args).stdout)
        raw = path.read_bytes()
        self.assertEqual(json.loads(raw)["account_label"], "synthetic-\u00e9")
        self.cli(*args, code=4)
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_file_failure(self) -> None:
        self.cli("--export", self.source, "--output", self.source / F / "bad",
                 code=4)
        path = self.root / "report"
        before = set(self.root.iterdir())
        with patch("os.link", side_effect=NotImplementedError):
            with self.assertRaises(NotImplementedError):
                _write(path, "synthetic")
        self.assertEqual(set(self.root.iterdir()), before)


class PerformanceTests(unittest.TestCase):
    def test_large(self) -> None:
        def rows(start: int) -> bytes:
            return b"[" + b",".join(
                b'{"string_list_data":[{"value":"it03_synth_%06d"}]}' % i
                for i in range(start, start + 100_000)
            ) + b"]"

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / F).write_bytes(rows(0))
            (root / G).write_bytes(b'{"relationships_following":'
                                   + rows(50_000) + b"}")
            parse_time = 0.0

            def timed_parse(*args):
                nonlocal parse_time
                start = perf_counter()
                export = parse(*args)
                parse_time = perf_counter() - start
                return export

            with patch("instagram_toolkit.core.acquisition.parse", timed_parse):
                start = perf_counter()
                export = load_export(root)
            ingest = perf_counter() - start
        times = []

        def checked(dataset: Dataset) -> tuple[Relationship, ...]:
            start = perf_counter()
            result = require_usable(dataset)
            times.append(perf_counter() - start)
            return result

        with patch.object(analyzer, "require_usable", checked):
            start = perf_counter()
            result = analyze(export.followers, export.following)
            elapsed = perf_counter() - start
        self.assertEqual((result.follower_count, result.following_count),
                         (100_000, 100_000))
        self.assertEqual((result.mutual_count, result.non_mutual_count),
                         (50_000, 50_000))
        self.assertEqual(len(times), 2)
        tracemalloc.start()
        try:
            observed = analyzer._difference(export.followers.records,
                                            export.following.records)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertEqual(observed, result.non_mutual)
        print(f"read={ingest - parse_time:.6f}s parse={parse_time:.6f}s "
              f"guards={sum(times):.6f}s "
              f"analysis={elapsed - sum(times):.6f}s total={elapsed:.6f}s "
              f"difference_peak={peak} bytes", file=sys.stderr)
