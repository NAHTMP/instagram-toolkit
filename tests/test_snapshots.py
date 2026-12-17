"""Run persistence checks in disposable local directories."""

import json
import tempfile
import unittest
from contextlib import chdir
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone

from instagram_toolkit.core.exceptions import CompatibilityError, SnapshotError
from instagram_toolkit.core.export_parser import parse
from instagram_toolkit.core.snapshots import (
    capture, deserialize, load, save, serialize,
)


class SnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(chdir(root))
        raw = b'[{"string_list_data":[{"value":"IT_FAKE","timestamp":1}]},{}]'
        export = parse({"followers_1.json": raw})
        self.when = datetime(2020, 1, 1, tzinfo=timezone(timedelta(hours=-5)))
        self.item = capture("synthetic-A", export, self.when)

    def test_times(self) -> None:
        expected = datetime(2020, 1, 1, 5, tzinfo=UTC)
        self.assertEqual(self.item.acquired_at, expected)
        with self.assertRaises(SnapshotError):
            capture("synthetic", self.item.export, datetime(2020, 1, 1))

    def test_offset_snapshot_analysis(self) -> None:
        from instagram_toolkit.agents.a02.analyzer import analyze as difference
        from instagram_toolkit.agents.a04.analyzer import analyze as intersection

        export = parse({"followers.json": b"[]",
                        "following.json": b'{"relationships_following":[]}'})
        item = replace(self.item, export=export, acquired_at=self.when)
        for analyze in (difference, intersection):
            with self.subTest(agent=analyze.__module__):
                result = analyze(export.followers, export.following, snapshot=item)
                self.assertIs(result.acquired_at.tzinfo, UTC)
                self.assertEqual(result.acquired_at, self.when)

    def test_round_trip(self) -> None:
        raw = serialize(self.item)
        self.assertEqual(deserialize(raw), self.item)
        self.assertEqual(serialize(deserialize(raw)), raw)
        path = save(self.item)
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(load("synthetic-A", self.item.snapshot_id), self.item)

    def test_oversized_file_rejected_before_decode(self) -> None:
        from unittest.mock import patch

        save(self.item)
        with (patch("instagram_toolkit.core.snapshots.MAX_BYTES", 1),
              patch("instagram_toolkit.core.snapshots.deserialize") as decode):
            with self.assertRaises(SnapshotError):
                load(self.item.account_label, self.item.snapshot_id)
            decode.assert_not_called()

    def test_duplicate(self) -> None:
        path = save(self.item)
        with self.assertRaises(SnapshotError):
            save(replace(self.item, acquired_at=self.when + timedelta(days=1)))
        self.assertEqual(path.read_bytes(), serialize(self.item))
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_corrupt(self) -> None:
        path = save(self.item)
        edited = path.read_bytes().replace(b"FAKE", b"EDIT")
        for raw in (b"{", b"[]", b"{}", edited):
            path.write_bytes(raw)
            with self.assertRaises(SnapshotError):
                load("synthetic-A", self.item.snapshot_id)

    def test_version(self) -> None:
        data = json.loads(serialize(self.item))
        data["schema_version"] = 2
        with self.assertRaises(CompatibilityError):
            deserialize(json.dumps(data).encode())

    def test_isolation(self) -> None:
        first = save(self.item)
        with self.assertRaises(SnapshotError):
            load("synthetic-B", self.item.snapshot_id)
        second = save(replace(self.item, account_label="synthetic-B"))
        self.assertNotEqual(first.parent, second.parent)
        second.write_bytes(first.read_bytes())
        with self.assertRaises(SnapshotError):
            load("synthetic-B", self.item.snapshot_id)

    def test_invalid_id(self) -> None:
        with self.assertRaises(SnapshotError):
            load("synthetic-A", "../example")

    def test_unique(self) -> None:
        other = capture("synthetic-A", self.item.export, self.when)
        self.assertNotEqual(self.item.snapshot_id, other.snapshot_id)
