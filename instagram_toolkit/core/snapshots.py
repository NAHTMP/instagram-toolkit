"""Versioned, account-scoped local JSON snapshots."""

import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime
from os import fstat, fsync, link
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

from .exceptions import CompatibilityError, SnapshotError
from .models import Dataset, Export, Issue, Kind, Relationship, Snapshot, State
from .normalization import normalize_username
from .validation import document

MAX_BYTES = 128 << 20


def _label(label: str) -> str:
    if not isinstance(label, str) or not label.strip() or len(label) > 256:
        raise SnapshotError("invalid label")
    try:
        return hashlib.sha256(label.encode()).hexdigest()
    except UnicodeError:
        raise SnapshotError("invalid label encoding") from None


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise SnapshotError("timezone required")
    try:
        return value.astimezone(UTC)
    except OverflowError:
        raise SnapshotError("invalid UTC time") from None


def capture(label: str, export: Export, acquired_at: datetime) -> Snapshot:
    _label(label)
    return Snapshot(uuid4().hex, label, _utc(acquired_at), export)


def _encode(data: dict) -> bytes:
    return json.dumps(data, sort_keys=True, ensure_ascii=False,
                      default=lambda dt: _utc(dt).isoformat(),
                      separators=(",", ":")).encode()


def serialize(snapshot: Snapshot) -> bytes:
    snapshot.validate()
    payload = asdict(snapshot)
    for kind in Kind:
        dataset = getattr(snapshot.export, kind)
        payload["export"][kind]["completeness"] = dataset.completeness
    payload["sha256"] = hashlib.sha256(_encode(payload)).hexdigest()
    return _encode(payload)


def _decode_dataset(data: dict, kind: Kind) -> Dataset:
    if "row_counts" not in data:
        raise CompatibilityError("missing source evidence")
    files = tuple(data["files"])
    state = State(data["state"])
    records = []
    for row in data["records"]:
        account = normalize_username(row["account"]["original"])
        value = row["occurred_at"]
        when = None if value is None else _utc(datetime.fromisoformat(value))
        record = Relationship(account, when, row["source"], row["index"])
        records.append(record)
    warnings = tuple(Issue(**item) for item in data["warnings"])
    dataset = Dataset(kind, state, files, tuple(records), warnings,
                      tuple(data["row_counts"]))
    if data["completeness"] != dataset.completeness:
        raise SnapshotError("inconsistent completeness")
    return dataset


def deserialize(raw: bytes) -> Snapshot:
    if len(raw) > MAX_BYTES:
        raise SnapshotError("snapshot exceeds limit")
    try:
        data = document(raw)
        version = data["schema_version"]
        if type(version) is not int or version != 1:
            raise CompatibilityError("unsupported schema version")
        source = data["export"]
        mode = source["source_type"]
        if mode not in ("directory", "file", "zip", "memory"):
            raise ValueError
        export = Export(mode, *(_decode_dataset(source[k], k) for k in Kind))
        label = data["account_label"]
        _label(label)
        snapshot = Snapshot(UUID(data["snapshot_id"]).hex, label,
                            _utc(datetime.fromisoformat(data["acquired_at"])),
                            export)
        if serialize(snapshot) != _encode(data):
            raise ValueError
        return snapshot
    except (KeyError, ValueError, TypeError, AttributeError,
            OverflowError, RecursionError):
        raise SnapshotError("corrupt snapshot") from None


def _directory(label: str, root: Path = Path("snapshots")) -> Path:
    folder = root / _label(label)
    for path in (root, folder):
        if path.is_symlink() or path.is_junction():
            raise SnapshotError("linked snapshot directory")
    return folder


def save(snapshot: Snapshot, *, root: Path = Path("snapshots")) -> Path:
    """Publish under the same account-scoped root used by load()."""
    folder = _directory(snapshot.account_label, root)
    raw = serialize(snapshot)
    deserialize(raw)
    target = folder / f"{snapshot.snapshot_id}.json"
    temporary = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        try:
            with NamedTemporaryFile(dir=folder, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(raw)
                stream.flush()
                fsync(stream.fileno())
            link(temporary, target)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    except FileExistsError:
        raise SnapshotError("snapshot already exists") from None
    except (OSError, NotImplementedError):
        raise SnapshotError("snapshot write or cleanup failed") from None
    return target


def load(
    label: str, snapshot_id: str, *, root: Path = Path("snapshots")
) -> Snapshot:
    """Read an account-scoped snapshot from the specified storage root."""
    folder = _directory(label, root)
    try:
        if UUID(snapshot_id).hex != snapshot_id:
            raise ValueError
        path = folder / f"{snapshot_id}.json"
        if path.is_symlink() or not path.is_file():
            raise SnapshotError("missing or unsafe snapshot")
        with path.open("rb") as stream:
            # Bound allocation by the open file, even for tiny snapshots.
            size = fstat(stream.fileno()).st_size
            if size > MAX_BYTES:
                raise SnapshotError("snapshot exceeds limit")
            raw = stream.read(size + 1)
            if len(raw) != size:
                raise SnapshotError("snapshot size changed during read")
            snapshot = deserialize(raw)
    except (ValueError, OSError, TypeError, AttributeError):
        raise SnapshotError("invalid ID or unreadable snapshot") from None
    if snapshot.account_label != label or snapshot.snapshot_id != snapshot_id:
        raise SnapshotError("snapshot identity mismatch")
    return snapshot
