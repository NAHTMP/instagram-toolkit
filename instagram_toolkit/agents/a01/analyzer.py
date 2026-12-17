"""Compare observed followers across two acquisitions."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.models import (
    Completeness, Kind, Relationship, Snapshot,
)
from instagram_toolkit.core.validation import require_usable, source_kind

UNCERTAINTY = (
    "Coverage is unknown. A missing username may reflect an incomplete "
    "export or a username change. It does not confirm an unfollow. "
    "Acquisition times are independent of export generation times."
)


@dataclass(frozen=True)
class Result:
    account_label: str
    previous_snapshot_id: str
    current_snapshot_id: str
    previous_acquired_at: datetime
    current_acquired_at: datetime
    analyzed_at: datetime
    previous_follower_count: int
    current_follower_count: int
    previous_completeness: Completeness
    current_completeness: Completeness
    observed_unfollowers: tuple[Relationship, ...]
    observed_unfollower_count: int = field(init=False)
    agent: str = field(default="A01", init=False)
    schema_version: int = field(default=1, init=False)
    provisional: bool = field(default=True, init=False)
    uncertainty: str = field(default=UNCERTAINTY, init=False)

    def __post_init__(self) -> None:
        if type(self.observed_unfollowers) is not tuple:
            raise ValidationError("expected immutable relationships")
        object.__setattr__(self, "observed_unfollower_count",
                           len(self.observed_unfollowers))
        self.validate()

    def validate(self) -> None:
        if (self.agent != "A01" or type(self.schema_version) is not int
                or self.schema_version != 1 or self.provisional is not True
                or self.uncertainty != UNCERTAINTY
                or self.previous_completeness is not Completeness.UNKNOWN
                or self.current_completeness is not Completeness.UNKNOWN):
            raise ValidationError("inconsistent A01 metadata")
        if (type(self.account_label) is not str or not self.account_label.strip()
                or len(self.account_label) > 256):
            raise ValidationError("invalid account label")
        try:
            self.account_label.encode()
            for value in (self.previous_snapshot_id, self.current_snapshot_id):
                uid = UUID(value)
                if uid.version != 4 or uid.hex != value:
                    raise ValueError
        except (ValueError, TypeError, AttributeError):
            raise ValidationError("invalid snapshot identity") from None
        times = (self.previous_acquired_at, self.current_acquired_at,
                 self.analyzed_at)
        if (any(type(t) is not datetime or t.tzinfo is not UTC for t in times)
                or self.previous_snapshot_id == self.current_snapshot_id
                or self.previous_acquired_at >= self.current_acquired_at):
            raise ValidationError("invalid acquisition order")
        old, new, lost = (self.previous_follower_count,
                          self.current_follower_count,
                          self.observed_unfollower_count)
        if (any(type(n) is not int or n < 0 for n in (old, new, lost))
                or type(self.observed_unfollowers) is not tuple
                or lost != len(self.observed_unfollowers)
                or not 0 <= old - lost <= new):
            raise ValidationError("inconsistent follower counts")
        previous = ""
        positions = set()
        for row in self.observed_unfollowers:
            if type(row) is not Relationship:
                raise ValidationError("invalid relationship")
            row.validate()
            row.account.validate()
            key = row.account.username
            position = (row.source, row.index)
            if (source_kind(row.source) is not Kind.FOLLOWERS
                    or key <= previous or position in positions):
                raise ValidationError("invalid follower order or source")
            positions.add(position)
            previous = key


def analyze(previous: Snapshot, current: Snapshot) -> Result:
    """Return earlier follower rows whose normalized names disappeared."""
    previous.validate()
    current.validate()
    before = previous.acquired_at.astimezone(UTC)
    after = current.acquired_at.astimezone(UTC)
    if (previous.account_label != current.account_label
            or previous.snapshot_id == current.snapshot_id or before >= after):
        raise ValidationError("expected distinct ordered snapshots for one account")

    old = previous.export.followers
    new = current.export.followers
    earlier = require_usable(old)
    later = require_usable(new)
    names = {row.account.username for row in later}
    missing = tuple(row for row in earlier if row.account.username not in names)
    return Result(
        account_label=previous.account_label,
        previous_snapshot_id=previous.snapshot_id,
        current_snapshot_id=current.snapshot_id,
        previous_acquired_at=before, current_acquired_at=after,
        analyzed_at=datetime.now(UTC),
        previous_follower_count=len(earlier), current_follower_count=len(later),
        previous_completeness=old.completeness,
        current_completeness=new.completeness,
        observed_unfollowers=missing,
    )
