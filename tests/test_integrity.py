"""Synthetic adversarial checks for dataset and snapshot boundaries."""

import hashlib
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from instagram_toolkit.core.exceptions import (
    IncompleteDataset, SnapshotError, ValidationError,
)
from instagram_toolkit.core.export_parser import parse
from instagram_toolkit.core.models import (
    Completeness, Dataset, Issue, Kind, State,
)
from instagram_toolkit.core.snapshots import (
    capture, deserialize, load, save, serialize,
)
from instagram_toolkit.core.validation import require_usable

F = "followers_1.json"
ROW = b'{"string_list_data":[{"value":"it02_synthetic","timestamp":1}]}'
GOOD = {F: b"[" + ROW + b"]"}
BAD = {F: b"{"}
GAP = {"followers_2.json": b"[]"}
WHEN = datetime(2025, 1, 1, tzinfo=UTC)


def signed(data: dict) -> bytes:
    def encode() -> bytes:
        return json.dumps(data, sort_keys=True, ensure_ascii=False,
                          separators=(",", ":")).encode()

    data.pop("sha256")
    data["sha256"] = hashlib.sha256(encode()).hexdigest()
    return encode()


class IntegrityTests(unittest.TestCase):
    def setUp(self) -> None:
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(chdir(root))
        self.item = capture("synthetic", parse(GOOD), WHEN)

    def test_relabel_empty(self) -> None:
        for files in ({}, BAD, GAP):
            data = parse(files).followers
            with self.subTest(state=data.state):
                with self.assertRaises(ValidationError):
                    replace(data, state=State.EMPTY)

    def test_resigned_empty(self) -> None:
        for files in (BAD, GAP):
            item = capture("synthetic", parse(files), WHEN)
            payload = json.loads(serialize(item))
            self.assertEqual(signed(payload), serialize(item))
            dataset = payload["export"]["followers"]
            with self.subTest(state=dataset["state"]):
                dataset.update(state="empty", completeness="unknown")
                with self.assertRaises(SnapshotError):
                    deserialize(signed(payload))

    def test_direct_without_evidence(self) -> None:
        with self.assertRaises(ValidationError):
            Dataset(Kind.FOLLOWERS, State.EMPTY, (F,), (), ())

    def test_invalid_replacements(self) -> None:
        valid = self.item.export.followers
        for changes in (
            dict(state=State.EMPTY), dict(records=()), dict(files=()),
            dict(state="valid"), dict(records=list(valid.records)),
            dict(warnings=(Issue("invalid_row", F, 0),)),
            dict(warnings=(Issue("unrecognized", F, 0),)),
            dict(kind=Kind.FOLLOWING),
        ):
            with self.subTest(fields=tuple(changes)):
                with self.assertRaises(ValidationError):
                    replace(valid, **changes)

    def test_consumption_rechecks_evidence(self) -> None:
        for files in ({}, BAD, GAP, {F: b"[" + ROW + b",{}]"}):
            data = parse(files).followers
            with self.subTest(original=data.state):
                with self.assertRaises(IncompleteDataset):
                    require_usable(data)
                # Simulate a caller bypassing frozen dataclass construction.
                state = State.VALID if data.records else State.EMPTY
                object.__setattr__(data, "state", state)
                with self.assertRaises(ValidationError):
                    require_usable(data)

    def test_snapshot_boundaries(self) -> None:
        item = capture("synthetic", parse(BAD), WHEN)
        object.__setattr__(item.export.followers, "state", State.EMPTY)
        for action in (lambda: capture("synthetic", item.export, WHEN),
                       lambda: serialize(item), lambda: save(item)):
            with self.subTest(action=action):
                with self.assertRaises(SnapshotError):
                    action()
        self.assertFalse(Path("snapshots").exists())

    def test_resigned_completeness(self) -> None:
        for files in ({}, BAD, GAP, GOOD, {F: b"[]"}):
            item = capture("synthetic", parse(files), WHEN)
            path = save(item)
            payload = json.loads(path.read_bytes())
            dataset = payload["export"]["followers"]
            with self.subTest(state=dataset["state"]):
                dataset["completeness"] = "complete"
                path.write_bytes(signed(payload))
                with self.assertRaises(SnapshotError):
                    load("synthetic", item.snapshot_id)

    def test_diagnostic_round_trips(self) -> None:
        for files in ({}, BAD, GAP, {F: b"[{}]"}, {F: b"[" + ROW + b",{}]"},
                      {F: b"[]", "followers_2.json": b"{"}):
            item = capture("synthetic", parse(files), WHEN)
            with self.subTest(state=item.export.followers.state):
                save(item)
                loaded = load("synthetic", item.snapshot_id)
                self.assertEqual(item, loaded)
                data = loaded.export.followers
                self.assertEqual(data.completeness, Completeness.INCOMPLETE)
                with self.assertRaises(IncompleteDataset):
                    require_usable(data)

    def test_usable_unknown(self) -> None:
        duplicate = {F: b"[" + ROW + b"," + ROW + b"]"}
        for files, count in (({F: b"[]"}, 0), (GOOD, 1), (duplicate, 1)):
            item = capture("synthetic", parse(files), WHEN)
            data = deserialize(serialize(item)).export.followers
            self.assertEqual(data.completeness, Completeness.UNKNOWN)
            self.assertEqual(len(require_usable(data)), count)
        self.assertEqual(data.warnings[0].code, "duplicate")
        self.assertEqual(data.records[0].occurred_at,
                         datetime.fromtimestamp(1, UTC))
        self.assertEqual(item.acquired_at, WHEN)

    def test_concurrent_publication(self) -> None:
        gate = Barrier(6)

        def publish(i: int) -> bool:
            item = replace(self.item, acquired_at=WHEN + timedelta(days=i))
            gate.wait(timeout=10)
            try:
                save(item)
            except SnapshotError as exc:
                self.assertIn("already exists", str(exc))
                return False
            return True

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(publish, range(6)))
        self.assertEqual(sum(results), 1)
        winner = load("synthetic", self.item.snapshot_id)
        self.assertEqual(winner.acquired_at,
                         WHEN + timedelta(days=results.index(True)))
        files = Path("snapshots").rglob("*")
        self.assertEqual(sum(p.is_file() for p in files), 1)

    def test_unsupported_links(self) -> None:
        for error in (OSError(), NotImplementedError()):
            with self.subTest(error=type(error).__name__):
                with patch("instagram_toolkit.core.snapshots.link",
                           side_effect=error):
                    with self.assertRaises(SnapshotError):
                        save(self.item)
                self.assertFalse(any(p.is_file() for p in
                                     Path("snapshots").rglob("*")))

    def test_resigned_row_evidence(self) -> None:
        for changes in (
            {"row_counts": []}, {"row_counts": [None]},
            {"row_counts": [True]}, {"row_counts": [2]},
            {"state": "empty", "records": []},
            {"files": ["followers_2.json"]},
            {"warnings": [{"code": "invalid_row", "source": F, "index": 1}],
             "row_counts": [2]},
        ):
            with self.subTest(changes=changes):
                payload = json.loads(serialize(self.item))
                payload["export"]["followers"].update(changes)
                with self.assertRaises(SnapshotError):
                    deserialize(signed(payload))

    def test_empty_requires_every_source(self) -> None:
        data = parse({F: b"[]", "followers_2.json": b"[]"}).followers
        self.assertEqual(data.row_counts, (0, 0))
        self.assertEqual(require_usable(data), ())
        for counts in ((0,), (None, 0), (0, -1), (0, 1), (False, 0)):
            with self.subTest(counts=counts):
                with self.assertRaises(ValidationError):
                    replace(data, row_counts=counts)
        with self.assertRaises(ValidationError):
            replace(data, files=(F, "followers_3.json"))

    def test_conflicting_duplicates_block_analysis(self) -> None:
        files = {F: b"[" + ROW + b"]",
                 "followers_2.json": b"[" + ROW.replace(b":1", b":2") + b"]"}
        data = parse(files).followers
        self.assertEqual(data.state, State.PARTIAL)
        self.assertEqual(data.row_counts, (1, 1))
        with self.assertRaises(ValidationError):
            replace(data, state=State.VALID)
        with self.assertRaises(IncompleteDataset):
            require_usable(data)

    def test_child_models(self) -> None:
        export = self.item.export
        record, = export.followers.records
        for model, fields in (
            (record.account, dict(username="mismatched")),
            (record, dict(index=True)),
            (record, dict(occurred_at=datetime(2025, 1, 1))),
            (export, dict(followers=export.following)),
            (export, dict(source_type="unknown")),
        ):
            with self.subTest(model=type(model).__name__):
                with self.assertRaises(ValidationError):
                    replace(model, **fields)
        with self.assertRaises(SnapshotError):
            replace(self.item, acquired_at=datetime(2025, 1, 1))

    def test_no_implicit_evidence_upgrade(self) -> None:
        payload = json.loads(serialize(self.item))
        del payload["export"]["followers"]["row_counts"]
        with self.assertRaises(SnapshotError):
            deserialize(signed(payload))
