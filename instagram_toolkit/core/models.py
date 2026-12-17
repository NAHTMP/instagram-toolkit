"""Immutable relationship data and acquisition metadata."""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from .exceptions import SnapshotError, ValidationError


class Kind(StrEnum):
    FOLLOWERS = "followers"
    FOLLOWING = "following"


class State(StrEnum):
    MISSING = "missing"
    MALFORMED = "malformed"
    PARTIAL = "partial"
    EMPTY = "empty"
    VALID = "valid"


class Completeness(StrEnum):
    UNKNOWN = "unknown"
    INCOMPLETE = "incomplete"


@dataclass(frozen=True)
class Account:
    username: str
    original: str

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        from .normalization import username_key

        if type(self.username) is not str or (
                self.username != username_key(self.original)):
            raise ValidationError("invalid account key")


@dataclass(frozen=True)
class Relationship:
    account: Account
    occurred_at: datetime | None
    source: str
    index: int

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if (type(self.account) is not Account or type(self.source) is not str
                or not self.source or type(self.index) is not int
                or self.index < 0):
            raise ValidationError("invalid relationship")
        time = self.occurred_at
        if time is not None and (
                type(time) is not datetime or time.tzinfo is not UTC
                or time.microsecond or time.year < 1970):
            raise ValidationError("invalid relationship time")


@dataclass(frozen=True)
class Issue:
    code: str
    source: str
    index: int | None = None

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if (type(self.code) is not str or not self.code
                or not isinstance(self.source, str) or not self.source
                or (self.index is not None and (
                    type(self.index) is not int or self.index < 0))):
            raise ValidationError("invalid issue")


@dataclass(frozen=True)
class Dataset:
    kind: Kind
    state: State
    files: tuple[str, ...]
    records: tuple[Relationship, ...]
    warnings: tuple[Issue, ...]
    row_counts: tuple[int | None, ...] = ()

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        from .validation import validate_dataset

        validate_dataset(self)

    @property
    def completeness(self) -> Completeness:
        if self.state in (State.EMPTY, State.VALID):
            return Completeness.UNKNOWN
        return Completeness.INCOMPLETE


@dataclass(frozen=True)
class Export:
    source_type: str
    followers: Dataset
    following: Dataset

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if (self.source_type not in ("memory", "zip", "directory", "file")
                or type(self.followers) is not Dataset
                or type(self.following) is not Dataset
                or self.followers.kind is not Kind.FOLLOWERS
                or self.following.kind is not Kind.FOLLOWING):
            raise ValidationError("invalid export provenance")
        if self.source_type == "file" and (
                len(self.followers.files) + len(self.following.files) != 1):
            raise ValidationError("expected one export member")


@dataclass(frozen=True)
class Snapshot:
    snapshot_id: str
    account_label: str
    acquired_at: datetime
    export: Export
    schema_version: int = 1

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        from .validation import validate_dataset

        try:
            identifier = UUID(self.snapshot_id)
            if (identifier.version != 4 or identifier.hex != self.snapshot_id
                    or type(self.schema_version) is not int
                    or self.schema_version != 1
                    or type(self.account_label) is not str
                    or not self.account_label.strip()
                    or len(self.account_label) > 256
                    or type(self.acquired_at) is not datetime
                    or self.acquired_at.utcoffset() is None
                    or type(self.export) is not Export):
                raise SnapshotError("invalid snapshot metadata")
            self.account_label.encode()
            self.acquired_at.astimezone(UTC)
            self.export.validate()
            validate_dataset(self.export.followers)
            validate_dataset(self.export.following)
        except (ValueError, AttributeError, TypeError, OverflowError):
            raise SnapshotError("inconsistent snapshot") from None
