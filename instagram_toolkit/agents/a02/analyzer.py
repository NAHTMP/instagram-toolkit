"""Observed differences between validated relationship datasets."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.models import (
    Completeness, Dataset, Issue, Kind, Relationship, Snapshot,
)
from instagram_toolkit.core.validation import (
    part_number, require_usable, source_kind,
)

UNCERTAINTY = (
    "Coverage is unknown. Absence from these records does not establish "
    "that an account does not follow you. Zero matches do not prove "
    "all relationships are mutual."
)


@dataclass(frozen=True)
class Result:
    analyzed_at: datetime
    source_type: str
    account_label: str | None
    snapshot_id: str | None
    acquired_at: datetime | None
    follower_count: int
    following_count: int
    mutual_count: int
    non_mutual: tuple[Relationship, ...]
    followers_completeness: Completeness
    following_completeness: Completeness
    warnings: tuple[Issue, ...]
    non_mutual_count: int = field(init=False)
    agent: str = field(default="A02", init=False)
    schema_version: int = field(default=1, init=False)
    provisional: bool = field(default=True, init=False)
    uncertainty: str = field(default=UNCERTAINTY, init=False)

    def __post_init__(self) -> None:
        if type(self.non_mutual) is not tuple:
            raise ValidationError("expected immutable relationships")
        object.__setattr__(self, "non_mutual_count", len(self.non_mutual))
        self.validate()

    def validate(self) -> None:
        """Verify evidence retained in this result, including nested models."""
        if (type(self.agent) is not str or self.agent != "A02"
                or type(self.schema_version) is not int
                or self.schema_version != 1):
            raise ValidationError("invalid A02 result identity")
        if (self.followers_completeness is not Completeness.UNKNOWN
                or self.following_completeness is not Completeness.UNKNOWN
                or self.provisional is not True
                or type(self.uncertainty) is not str
                or self.uncertainty != UNCERTAINTY):
            raise ValidationError("invalid A02 coverage")
        counts = (self.follower_count, self.following_count,
                  self.mutual_count, self.non_mutual_count)
        if (any(type(n) is not int or n < 0 for n in counts)
                or self.mutual_count > self.follower_count
                or self.following_count - self.mutual_count != self.non_mutual_count
                or type(self.non_mutual) is not tuple
                or self.non_mutual_count != len(self.non_mutual)):
            raise ValidationError("inconsistent A02 counts")
        self._validate_provenance()
        self._validate_rows()

    def _validate_provenance(self) -> None:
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
        if type(self.source_type) is not str:
            raise ValidationError("invalid source type")
        if self.source_type == "snapshot":
            if (label is None or type(self.snapshot_id) is not str
                    or type(self.acquired_at) is not datetime
                    or self.acquired_at.tzinfo is not UTC):
                raise ValidationError("missing or invalid snapshot provenance")
            try:
                identifier = UUID(self.snapshot_id)
            except ValueError:
                raise ValidationError("invalid snapshot ID") from None
            if identifier.version != 4 or identifier.hex != self.snapshot_id:
                raise ValidationError("invalid snapshot ID")
        elif (self.source_type not in ("memory", "directory", "zip")
              or self.snapshot_id is not None or self.acquired_at is not None):
            raise ValidationError("invalid export provenance")

    def _validate_rows(self) -> None:
        if type(self.warnings) is not tuple:
            raise ValidationError("expected immutable warnings")
        positions = set()
        following_rows = self.following_count
        follower_rows = self.follower_count
        follower_files = set()
        for issue in self.warnings:
            if type(issue) is not Issue:
                raise ValidationError("invalid warning")
            issue.validate()
            kind = source_kind(issue.source)
            position = (issue.source, issue.index)
            if (issue.code != "duplicate" or kind is None
                    or issue.index is None or position in positions
                    or (issue.index == 0 and part_number(issue.source) <= 1)):
                raise ValidationError("incompatible duplicate warning")
            positions.add(position)
            if kind is Kind.FOLLOWING:
                following_rows += 1
            else:
                follower_files.add(issue.source)
                follower_rows += 1
        if "followers.json" in follower_files and len(follower_files) > 1:
            raise ValidationError("mixed follower sources")
        for name, index in positions:
            if source_kind(name) is Kind.FOLLOWING:
                if not self.following_count or index >= following_rows:
                    raise ValidationError("invalid following warning")
            elif not self.follower_count or index >= follower_rows:
                raise ValidationError("invalid follower warning")

        following_indexes = {i for name, i in positions
                             if source_kind(name) is Kind.FOLLOWING}
        # Mutual rows are omitted, so remaining positions may have gaps.
        previous = ""
        for row in self.non_mutual:
            if type(row) is not Relationship:
                raise ValidationError("invalid non-mutual relationship")
            row.validate()
            row.account.validate()
            key = row.account.username
            if (key <= previous or source_kind(row.source) is not Kind.FOLLOWING
                    or row.index >= following_rows
                    or row.index in following_indexes):
                raise ValidationError("invalid relationship order or source")
            previous = key
            following_indexes.add(row.index)


def _difference(
    followers: tuple[Relationship, ...], following: tuple[Relationship, ...]
) -> tuple[Relationship, ...]:
    names = {r.account.username for r in followers}
    # Core verifies unique, sorted records. Filtering preserves that order.
    return tuple(r for r in following if r.account.username not in names)


def analyze(
    followers: Dataset,
    following: Dataset,
    *,
    account_label: str | None = None,
    source_type: str = "memory",
    snapshot: Snapshot | None = None,
) -> Result:
    """Compare supplied records without assuming full account coverage."""
    if (followers.kind is not Kind.FOLLOWERS
            or following.kind is not Kind.FOLLOWING):
        raise ValidationError("incorrect relationship directions")
    if snapshot is not None:
        snapshot.validate()
        if (source_type not in ("memory", "snapshot", snapshot.export.source_type)
                or snapshot.export.followers != followers
                or snapshot.export.following != following
                or account_label not in (None, snapshot.account_label)):
            raise ValidationError("snapshot provenance mismatch")
        account_label = snapshot.account_label
        source_type = "snapshot"

    incoming = require_usable(followers)
    outgoing = require_usable(following)
    observed = _difference(incoming, outgoing)
    return Result(
        analyzed_at=datetime.now(UTC),
        source_type=source_type,
        account_label=account_label,
        snapshot_id=snapshot.snapshot_id if snapshot else None,
        acquired_at=snapshot.acquired_at.astimezone(UTC) if snapshot else None,
        follower_count=len(incoming),
        following_count=len(outgoing),
        mutual_count=len(outgoing) - len(observed),
        non_mutual=observed,
        followers_completeness=followers.completeness,
        following_completeness=following.completeness,
        warnings=followers.warnings + following.warnings,
    )
