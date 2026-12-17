"""Observed mutual relationships in two validated local datasets."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.models import (
    Completeness, Dataset, Issue, Kind, Relationship, Snapshot,
)
from instagram_toolkit.core.validation import require_usable, source_kind

UNCERTAINTY = (
    "Coverage is unknown. Matches reflect only the supplied records. "
    "Zero matches do not rule out mutual relationships."
)


@dataclass(frozen=True)
class Mutual:
    follower: Relationship
    following: Relationship

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        for record, kind in ((self.follower, Kind.FOLLOWERS),
                             (self.following, Kind.FOLLOWING)):
            if type(record) is not Relationship:
                raise ValidationError("invalid mutual relationship")
            record.validate()
            record.account.validate()
            if source_kind(record.source) is not kind:
                raise ValidationError("incorrect source direction")
        if self.follower.account.username != self.following.account.username:
            raise ValidationError("different normalized usernames")


@dataclass(frozen=True)
class Result:
    follower_count: int
    following_count: int
    mutual: tuple[Mutual, ...]
    followers_completeness: Completeness
    following_completeness: Completeness
    warnings: tuple[Issue, ...]
    analyzed_at: datetime
    source_type: str
    account_label: str | None = None
    snapshot_id: str | None = None
    acquired_at: datetime | None = None
    mutual_count: int = field(init=False)
    agent: str = field(default="A04", init=False)
    schema_version: int = field(default=1, init=False)
    provisional: bool = field(default=True, init=False)
    uncertainty: str = field(default=UNCERTAINTY, init=False)

    def __post_init__(self) -> None:
        if type(self.mutual) is not tuple:
            raise ValidationError("expected immutable matches")
        object.__setattr__(self, "mutual_count", len(self.mutual))
        self.validate()

    def validate(self) -> None:
        counts = (self.follower_count, self.following_count, self.mutual_count)
        if (any(type(n) is not int or n < 0 for n in counts)
                or type(self.mutual) is not tuple
                or self.mutual_count != len(self.mutual)
                or self.mutual_count > min(counts[:2])):
            raise ValidationError("inconsistent mutual counts")
        if (self.agent != "A04" or type(self.schema_version) is not int
                or self.schema_version != 1 or self.provisional is not True
                or self.uncertainty != UNCERTAINTY
                or self.followers_completeness is not Completeness.UNKNOWN
                or self.following_completeness is not Completeness.UNKNOWN):
            raise ValidationError("invalid result metadata")
        self._validate_source()
        if type(self.warnings) is not tuple:
            raise ValidationError("expected immutable warnings")
        positions = set()
        for warning in self.warnings:
            if type(warning) is not Issue:
                raise ValidationError("invalid issue")
            warning.validate()
            pos = (warning.source, warning.index)
            if (warning.code != "duplicate" or warning.index is None
                    or source_kind(warning.source) is None or pos in positions):
                raise ValidationError("inconsistent warning")
            positions.add(pos)
        previous = ""
        for pair in self.mutual:
            if type(pair) is not Mutual:
                raise ValidationError("invalid mutual pair")
            pair.validate()
            key = pair.follower.account.username
            if key <= previous:
                raise ValidationError("expected sorted unique usernames")
            previous = key
            for record in (pair.follower, pair.following):
                pos = (record.source, record.index)
                if pos in positions:
                    raise ValidationError("reused source row")
                positions.add(pos)

    def _validate_source(self) -> None:
        if (type(self.analyzed_at) is not datetime
                or self.analyzed_at.tzinfo is not UTC):
            raise ValidationError("UTC analysis time required")
        label = self.account_label
        if label is not None:
            if type(label) is not str or not label.strip() or len(label) > 256:
                raise ValidationError("invalid account label")
            try:
                label.encode()
            except UnicodeError:
                raise ValidationError("invalid account label") from None
        if self.source_type == "snapshot":
            if (label is None or type(self.snapshot_id) is not str
                    or type(self.acquired_at) is not datetime
                    or self.acquired_at.tzinfo is not UTC):
                raise ValidationError("missing snapshot provenance")
            try:
                uid = UUID(self.snapshot_id)
            except ValueError:
                raise ValidationError("invalid snapshot ID") from None
            if uid.hex != self.snapshot_id or uid.version != 4:
                raise ValidationError("invalid snapshot ID")
        elif (self.source_type not in ("memory", "directory", "zip")
              or self.snapshot_id is not None or self.acquired_at is not None):
            raise ValidationError("invalid export provenance")


def analyze(
    followers: Dataset,
    following: Dataset,
    *,
    account_label: str | None = None,
    source_type: str = "memory",
    snapshot: Snapshot | None = None,
) -> Result:
    """Pair the original rows for each common normalized username."""
    if (followers.kind is not Kind.FOLLOWERS
            or following.kind is not Kind.FOLLOWING):
        raise ValidationError("incorrect relationship directions")
    if snapshot is not None:
        snapshot.validate()
        if (snapshot.export.followers != followers
                or snapshot.export.following != following
                or account_label not in (None, snapshot.account_label)
                or source_type not in (
                    "memory", "snapshot", snapshot.export.source_type)):
            raise ValidationError("snapshot provenance mismatch")
        account_label = snapshot.account_label
        source_type = "snapshot"

    incoming = require_usable(followers)
    outgoing = require_usable(following)
    by_name = {r.account.username: r for r in outgoing}
    # A dictionary key lookup computes the intersection in follower order.
    matches = tuple(Mutual(r, by_name[r.account.username]) for r in incoming
                    if r.account.username in by_name)
    return Result(
        follower_count=len(incoming), following_count=len(outgoing),
        mutual=matches, followers_completeness=followers.completeness,
        following_completeness=following.completeness,
        warnings=followers.warnings + following.warnings,
        analyzed_at=datetime.now(UTC), source_type=source_type,
        account_label=account_label,
        snapshot_id=snapshot.snapshot_id if snapshot else None,
        acquired_at=snapshot.acquired_at.astimezone(UTC) if snapshot else None,
    )
