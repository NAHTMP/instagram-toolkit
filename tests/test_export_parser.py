"""Synthetic data only. ZIPs and directories are built at test time."""

import json
import tempfile
import unittest
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from instagram_toolkit.core.acquisition import Limits, load_export
from instagram_toolkit.core.exceptions import (
    ExportError, IncompleteDataset, UnsupportedFormat, ValidationError,
)
from instagram_toolkit.core.export_parser import parse
from instagram_toolkit.core.models import Completeness, State
from instagram_toolkit.core.normalization import normalize_username, timestamp
from instagram_toolkit.core.validation import require_usable

F = "followers_1.json"
G = "following.json"


def row(name: str = " IT02.Fiction_001 ", seconds: object = 1) -> dict:
    return {"string_list_data": [{"value": name, "timestamp": seconds}]}


def encode(value: object) -> bytes:
    return json.dumps(value).encode()


class ParserTests(unittest.TestCase):
    def test_followers(self) -> None:
        data = parse({F: encode([row()])}).followers
        self.assertEqual(data.state, State.VALID)
        self.assertEqual(data.completeness, Completeness.UNKNOWN)
        record, = require_usable(data)
        self.assertEqual(record.account.original, " IT02.Fiction_001 ")
        self.assertEqual(record.account.username, "it02.fiction_001")
        self.assertEqual(record.occurred_at, datetime.fromtimestamp(1, UTC))

    def test_wrapped_followers(self) -> None:
        raw = encode({"relationships_followers": [row()]})
        self.assertEqual(parse({"followers.json": raw}).followers.state,
                         State.VALID)

    def test_following(self) -> None:
        title = {"title": "it02_fiction_002", "string_list_data": [{}]}
        raw = encode({"relationships_following": [title, row()]})
        data = parse({G: raw}).following
        self.assertEqual(len(require_usable(data)), 2)
        self.assertIsNone(data.records[1].occurred_at)

    def test_duplicate_order(self) -> None:
        inputs = {"followers_2.json": encode([row("it02.fiction_001", "1")]),
                  F: encode([row("zzz_it02_synthetic"), row()])}
        data = parse(inputs).followers
        self.assertEqual(data, parse(dict(reversed(inputs.items()))).followers)
        self.assertEqual(data.records[0].source, F)
        self.assertEqual(len(data.records), 2)
        self.assertEqual(data.warnings[0].code, "duplicate")

    def test_conflict(self) -> None:
        data = parse({F: encode([row(), row(seconds=2)])}).followers
        self.assertEqual(data.state, State.PARTIAL)

    def test_missing_and_empty(self) -> None:
        data = parse({F: b"[]"})
        self.assertEqual(data.followers.state, State.EMPTY)
        self.assertEqual(require_usable(data.followers), ())
        self.assertEqual(data.following.state, State.MISSING)
        with self.assertRaises(IncompleteDataset):
            require_usable(data.following)

    def test_json_errors(self) -> None:
        for raw in (b"{", b"\xff", b"[NaN]", b'{"a":1,"a":2}'):
            with self.subTest(raw=raw):
                data = parse({F: raw}).followers
                self.assertEqual(data.warnings[0].code, "malformed_json")
                with self.assertRaises(IncompleteDataset):
                    require_usable(data)

    def test_schemas(self) -> None:
        for raw in (b"null", b"{}", b'{"relationships_followers":{}}'):
            data = parse({F: raw}).followers
            self.assertEqual(data.state, State.MALFORMED)
            self.assertEqual(data.warnings[0].code, "unsupported_schema")

    def test_required_fields(self) -> None:
        for bad in (None, {}, {"string_list_data": [{}]}, row(""), row("@")):
            data = parse({F: encode([bad])}).followers
            self.assertEqual(data.state, State.MALFORMED)
            self.assertEqual(data.warnings[0].index, 0)

    def test_utc_limit_is_platform_independent(self) -> None:
        last = 253402300799
        data = parse({F: encode([row(seconds=last)])}).followers
        record, = require_usable(data)
        self.assertEqual(record.occurred_at,
                         datetime(9999, 12, 31, 23, 59, 59, tzinfo=UTC))
        with self.assertRaises(ValidationError):
            timestamp(last + 1)

    def test_bad_timestamp(self) -> None:
        for value in (-1, True, 0.2, "?", 10**13, None):
            data = parse({F: encode([row(), row(seconds=value)])}).followers
            self.assertEqual(data.state, State.PARTIAL)
            self.assertEqual(data.warnings[0].code, "invalid_timestamp")
            with self.assertRaises(IncompleteDataset):
                require_usable(data)

    def test_normalization(self) -> None:
        self.assertEqual(timestamp("123"), timestamp(123))
        for value in ("..", "x" * 31, " .x", "a b", "a.", "x..y"):
            with self.assertRaises(ValidationError):
                normalize_username(value)

    def test_gap_and_bad_part(self) -> None:
        for name in ("followers_2.json", "followers_3.json"):
            data = parse({F: b"[]", name: b"{"}).followers
            self.assertEqual(data.state, State.PARTIAL)
        data = parse({"followers_2.json": b"[]"}).followers
        self.assertEqual(data.state, State.PARTIAL)
        self.assertEqual(data.completeness, Completeness.INCOMPLETE)

    def test_ambiguous(self) -> None:
        with self.assertRaises(UnsupportedFormat):
            parse({F: b"[]", "followers.json": b"[]"})


class AcquisitionTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.archive = self.root / "example.zip"

    def test_directory(self) -> None:
        nested = self.root / "a" / "b"
        nested.mkdir(parents=True)
        (nested / F).write_bytes(encode([row()]))
        (nested / "followers_2.json").write_bytes(encode([row("it02_fake")]))
        self.assertEqual(len(load_export(self.root).followers.records), 2)
        self.assertEqual(len(load_export(nested / F).followers.records), 1)
        (self.root / F).write_bytes(b"[]")
        with self.assertRaises(UnsupportedFormat):
            load_export(self.root)

    def test_missing(self) -> None:
        self.assertEqual(load_export(self.root).followers.state, State.MISSING)
        with self.assertRaises(ExportError):
            load_export(self.root / F)

    def test_zip(self) -> None:
        with zipfile.ZipFile(self.archive, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("private/ignored.txt", b"not json")
            z.writestr("a/b/" + F, encode([row()]))
            z.writestr("a/b/" + G, b'{"relationships_following":[]}')
        data = load_export(self.archive)
        self.assertEqual(data.followers.state, State.VALID)
        self.assertEqual(data.following.state, State.EMPTY)
        self.assertEqual(list(self.root.iterdir()), [self.archive])

    def test_limits(self) -> None:
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr(F, b"[]")
            z.writestr(G, b"{}")
        for limits in (Limits(archive=1), Limits(member=1), Limits(total=3),
                       Limits(entries=1)):
            with self.assertRaises(ExportError):
                load_export(self.archive, limits)

    def test_paths(self) -> None:
        for name in ("../x", "/root", "C:/x", "a\\b", "a/./x"):
            with zipfile.ZipFile(self.archive, "w") as z:
                z.writestr(name, b"[]")
            if "\\" in name:
                # Windows ZipFile normalizes separators on write. Restore
                # the literal backslash in both local and central headers.
                raw = self.archive.read_bytes().replace(b"a/b", b"a\\b")
                self.archive.write_bytes(raw)
            with self.subTest(name=name), self.assertRaises(ExportError):
                load_export(self.archive)

    def test_duplicate_archive_names(self) -> None:
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr(F, b"[]")
            with self.assertWarns(UserWarning):
                z.writestr(F, b"[]")
        with self.assertRaises(UnsupportedFormat):
            load_export(self.archive)

    def test_corrupt(self) -> None:
        self.archive.write_bytes(b"broken")
        with self.assertRaises(ExportError):
            load_export(self.archive)

    def test_unsupported_compression(self) -> None:
        with zipfile.ZipFile(self.archive, "w", zipfile.ZIP_BZIP2) as z:
            z.writestr(F, b"[]")
        with self.assertRaises(UnsupportedFormat):
            load_export(self.archive)
