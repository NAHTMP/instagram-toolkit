"""Synthetic regression cases for A02 result and publication integrity."""

import hashlib
import io
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir, redirect_stderr
from dataclasses import fields, replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from instagram_toolkit.agents.a02 import __main__ as cli
from instagram_toolkit.agents.a02.analyzer import Result, analyze
from instagram_toolkit.core.exceptions import SnapshotError, ValidationError
from instagram_toolkit.core.export_parser import parse
from instagram_toolkit.core.models import Completeness, Issue
from instagram_toolkit.core.snapshots import capture, load, save

WHEN = datetime(2025, 1, 1, tzinfo=UTC)
LOCAL = WHEN.astimezone(timezone(timedelta(hours=-5)))
ID = "11111111111141118111111111111111"
G = "following.json"


def example():
    def rows(n):
        return [{"string_list_data": [{"value": f"it031_synth_{i}"}]}
                for i in range(n)]

    return parse({
        "followers_1.json": json.dumps(rows(1)).encode(),
        G: json.dumps({"relationships_following": rows(3)}).encode(),
    })


class ResultTests(unittest.TestCase):
    def setUp(self) -> None:
        data = example()
        self.result = analyze(data.followers, data.following)

    def reject(self, **changes) -> None:
        args = {f.name: getattr(self.result, f.name)
                for f in fields(Result) if f.init}
        for method in ("constructor", "replace"):
            with self.subTest(method=method):
                with self.assertRaises(ValidationError):
                    if method == "constructor":
                        Result(**(args | changes))
                    else:
                        replace(self.result, **changes)

    def test_original_eight(self) -> None:
        x, y = self.result.non_mutual
        cases = {
            "duplicate": dict(non_mutual=(x, x)),
            "invalid object": dict(non_mutual=(None, y)),
            "ordering": dict(non_mutual=(y, x)),
            "coverage": dict(followers_completeness=Completeness.INCOMPLETE),
            "no identity": dict(source_type="snapshot"),
            "foreign provenance": dict(snapshot_id="../invalid"),
            "naive time": dict(analyzed_at=datetime(2025, 1, 1)),
            "null time": dict(analyzed_at=None),
        }
        for defect, changes in cases.items():
            with self.subTest(defect=defect):
                self.reject(**changes)

    def test_counts(self) -> None:
        for key in ("follower_count", "following_count", "mutual_count"):
            for value in (-1, True, False, None, "1", 1.0, 3.0):
                with self.subTest(key=key, value=value):
                    self.reject(**{key: value})
        self.reject(mutual_count=2, following_count=4)
        self.reject(following_count=2)

    def test_relationships(self) -> None:
        x, y = self.result.non_mutual
        self.reject(non_mutual=[x, y])
        self.reject(non_mutual=(x, replace(y, source="followers.json")))
        self.reject(non_mutual=(x, replace(y, index=x.index)))
        self.reject(non_mutual=(x, replace(y, account=x.account)))
        self.reject(non_mutual=(x, replace(y, index=99)))

    def test_nested_tampering(self) -> None:
        x, y = self.result.non_mutual
        object.__setattr__(x, "occurred_at", LOCAL)
        self.reject(non_mutual=(x, y))
        object.__setattr__(x, "occurred_at", None)
        object.__setattr__(x.account, "username", "mismatch")
        self.reject(non_mutual=(x, y))

    def test_provenance(self) -> None:
        valid = dict(source_type="snapshot", account_label="synthetic",
                     snapshot_id=ID, acquired_at=WHEN)
        replace(self.result, **valid)
        for key, values in (
            ("account_label", (None, "", "  ", 1, "x" * 257, "\ud800")),
            ("snapshot_id", (None, "bad", "../bad", "0" * 32, 1)),
            ("acquired_at", (None, WHEN.replace(tzinfo=None), LOCAL, 1)),
        ):
            for value in values:
                with self.subTest(key=key, value=value):
                    self.reject(**(valid | {key: value}))
        for source in ("zip", "directory", "memory"):
            replace(self.result, source_type=source)
            self.reject(source_type=source, acquired_at=WHEN)
            self.reject(source_type=source, snapshot_id=ID)
        for source in ("file", None, "network"):
            self.reject(source_type=source)
        self.reject(account_label=" ")
        self.reject(analyzed_at=LOCAL)
        self.reject(analyzed_at="invalid")

    def test_warning_integrity(self) -> None:
        duplicate = Issue("duplicate", G, 3)
        replace(self.result, warnings=(duplicate,))
        for warnings in (
            [duplicate], (None,), (Issue("invalid_timestamp", G, 3),),
            (Issue("duplicate", "other.json", 3),),
            (Issue("duplicate", G),), (duplicate, duplicate),
            (Issue("duplicate", G, 1),), (Issue("duplicate", G, 100),),
        ):
            with self.subTest(warnings=warnings):
                self.reject(warnings=warnings)

    def test_coverage(self) -> None:
        for value in ("unknown", "complete", None, Completeness.INCOMPLETE):
            self.reject(following_completeness=value)
        data = parse({"followers.json": b"[]",
                      G: b'{"relationships_following":[]}'})
        for export in (data, example()):
            result = analyze(export.followers, export.following)
            self.assertTrue(result.provisional)
            self.assertIn("unknown", result.uncertainty)
            payload = json.loads(cli._render(result, "json"))
            self.assertTrue(payload["provisional"])
        self.assertEqual(analyze(data.followers, data.following).non_mutual, ())

    def test_derived_fields_cannot_be_supplied(self) -> None:
        args = {f.name: getattr(self.result, f.name)
                for f in fields(Result) if f.init}
        for key, value in (("agent", "X"), ("schema_version", True),
                           ("non_mutual_count", False),
                           ("provisional", False), ("uncertainty", "")):
            with self.subTest(field=key):
                with self.assertRaises(TypeError):
                    Result(**args, **{key: value})
                with self.assertRaises((ValueError, TypeError)):
                    replace(self.result, **{key: value})

    def test_zero_observed_with_mutual_records(self) -> None:
        data = example()
        empty = replace(self.result, following_count=1, non_mutual=())
        self.assertEqual(empty.mutual_count, 1)
        self.assertTrue(empty.provisional)
        self.assertIn("unknown", cli._render(empty, "text"))
        self.assertEqual(empty.non_mutual_count, 0)
        with self.assertRaises(ValidationError):
            analyze(data.followers, data.following, source_type="snapshot")

    def test_fixed_fields_and_rendering(self) -> None:
        for key, value in (
            ("schema_version", True), ("schema_version", 2), ("agent", "X"),
            ("uncertainty", ""), ("provisional", False),
            ("non_mutual_count", 1), ("non_mutual_count", 2.0),
            ("following_count", 0), ("non_mutual", (None, None)),
        ):
            altered = replace(self.result)
            object.__setattr__(altered, key, value)
            for fmt in ("text", "json"):
                with self.subTest(field=key, value=value, fmt=fmt):
                    with self.assertRaises(ValidationError):
                        cli._render(altered, fmt)


class PublicationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "result.json"
        self.data = example()
        self.result = analyze(self.data.followers, self.data.following)

    def invoke(self, output: bool, fmt: str = "json") -> int:
        argv = ["a02", "--export", "synthetic", "--format", fmt]
        if output:
            argv.extend(["--output", str(self.path)])
        errors = io.StringIO()
        with (patch("sys.argv", argv), patch("sys.stdout") as out,
              redirect_stderr(errors), patch.object(cli, "configure_logging"),
              patch.object(cli, "load_export", return_value=self.data),
              patch.object(cli, "analyze", return_value=self.result)):
            code = cli.main()
            out.buffer.write.assert_not_called()
        self.assertNotIn("it031_synth_", errors.getvalue())
        self.assertTrue(errors.getvalue())
        return code

    def test_invalid_result_no_output(self) -> None:
        object.__setattr__(self.result, "provisional", False)
        for fmt in ("json", "text"):
            self.assertEqual(self.invoke(False, fmt), 3)
            self.assertEqual(self.invoke(True, fmt), 3)
            self.assertFalse(self.path.exists())
        self.path.write_bytes(b"preserved")
        self.assertEqual(self.invoke(True), 3)
        self.assertEqual(self.path.read_bytes(), b"preserved")

    def test_link_failures(self) -> None:
        for exc in (OSError("it031_synth_0"), NotImplementedError()):
            with patch.object(cli.os, "link", side_effect=exc):
                self.assertEqual(self.invoke(True), 4)
            self.assertEqual(list(self.root.iterdir()), [])

    def test_concurrent_publication(self) -> None:
        gate = Barrier(6)
        reports = [cli._render(replace(self.result, account_label=f"case-{i}"),
                               "json") for i in range(6)]
        self.assertEqual(len(set(reports)), 6)

        def publish(report: str) -> bool:
            gate.wait(timeout=15)
            try:
                cli._write(self.path, report)
            except FileExistsError:
                return False
            return True

        with ThreadPoolExecutor(max_workers=6) as pool:
            winners = list(pool.map(publish, reports))
        self.assertEqual(sum(winners), 1)
        expected = reports[winners.index(True)].encode()
        self.assertEqual(self.path.read_bytes(), expected)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_snapshot_roots(self) -> None:
        item = capture("synthetic", self.data, WHEN)
        with chdir(self.root):
            path = save(item).absolute()
            self.assertEqual(load(item.account_label, item.snapshot_id), item)
        root = path.parents[1]
        cwd = Path.cwd()
        self.assertEqual(load("synthetic", item.snapshot_id, root=root), item)
        for label, identifier in (("other", item.snapshot_id),
                                  ("synthetic", "../" + item.snapshot_id),
                                  ("synthetic", "..\\" + item.snapshot_id)):
            with self.assertRaises(SnapshotError):
                load(label, identifier, root=root)
        data = json.loads(path.read_bytes())
        data["acquired_at"] = "2020-01-01T00:00:00+00:00"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(SnapshotError):
            load("synthetic", item.snapshot_id, root=root)
        data["export"]["followers"]["state"] = "empty"
        del data["sha256"]
        raw = json.dumps(data, sort_keys=True, separators=(",", ":"))
        data["sha256"] = hashlib.sha256(raw.encode()).hexdigest()
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(SnapshotError):
            load("synthetic", item.snapshot_id, root=root)
        self.assertEqual(Path.cwd(), cwd)
