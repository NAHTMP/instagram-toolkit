"""Aggregate observed relationships without retaining account lists."""

from dataclasses import dataclass
from uuid import UUID

from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.models import Completeness, Export, Snapshot
from instagram_toolkit.core.temporal import ordered_followers
from instagram_toolkit.core.validation import require_usable


@dataclass(frozen=True)
class Result:
    follower_count: int
    following_count: int
    mutual_count: int
    source_type: str
    followers_completeness: Completeness
    following_completeness: Completeness
    follower_duplicates: int
    following_duplicates: int
    snapshot_id: str | None = None
    previous_snapshot_id: str | None = None
    previous_follower_count: int | None = None
    previous_follower_duplicates: int | None = None
    provisional: bool = True

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        counts = (self.follower_count, self.following_count, self.mutual_count,
                  self.follower_duplicates, self.following_duplicates)
        history = (self.previous_follower_count, self.previous_follower_duplicates)
        if self.previous_snapshot_id is not None:
            if not self.snapshot_id or self.snapshot_id == self.previous_snapshot_id:
                raise ValidationError("expected distinct snapshots")
            counts += history
        elif history != (None, None):
            raise ValidationError("missing previous snapshot")
        if (any(type(n) is not int or n < 0 for n in counts)
                or self.mutual_count > min(self.follower_count, self.following_count)):
            raise ValidationError("inconsistent audit counts")
        if (self.followers_completeness is not Completeness.UNKNOWN
                or self.following_completeness is not Completeness.UNKNOWN
                or self.provisional is not True):
            raise ValidationError("inconsistent coverage")
        if (self.source_type not in ("memory", "directory", "zip", "snapshot")
                or (self.source_type == "snapshot") != (self.snapshot_id is not None)):
            raise ValidationError("inconsistent audit source")
        for key in (self.snapshot_id, self.previous_snapshot_id):
            if key is not None:
                try:
                    uid = UUID(key)
                    if uid.version != 4 or uid.hex != key:
                        raise ValueError
                except (ValueError, TypeError, AttributeError):
                    raise ValidationError("invalid snapshot identity") from None

    @property
    def non_mutual_following_count(self) -> int:
        return self.following_count - self.mutual_count

    @property
    def non_mutual_follower_count(self) -> int:
        return self.follower_count - self.mutual_count

    @property
    def follower_to_following_ratio(self) -> float | None:
        return self.follower_count / self.following_count if self.following_count else None

    @property
    def following_reciprocity_rate(self) -> float | None:
        return self.mutual_count / self.following_count if self.following_count else None

    @property
    def follower_growth(self) -> int | None:
        if self.previous_follower_count is None:
            return None
        return self.follower_count - self.previous_follower_count

    @property
    def warnings(self) -> tuple[str, ...]:
        messages = ["Coverage is unknown. Counts describe supplied records only."]
        for label, count in (("Followers", self.follower_duplicates),
                             ("Following", self.following_duplicates),
                             ("Previous followers", self.previous_follower_duplicates)):
            if count:
                messages.append(f"{label}: {count} duplicate rows excluded.")
        if self.previous_snapshot_id:
            messages.append("Acquisition order may differ from export order. "
                            "Net change does not establish follow actions.")
        return tuple(messages)


def analyze(current: Export | Snapshot, previous: Snapshot | None = None) -> Result:
    """Compare normalized identities and optionally measure observed net growth."""
    before = None
    snapshot = current if type(current) is Snapshot else None
    if previous is not None:
        if snapshot is None or type(previous) is not Snapshot:
            raise ValidationError("history requires two snapshots")
        before, followers = ordered_followers(previous, snapshot)
        export = snapshot.export
    else:
        if snapshot is not None:
            snapshot.validate()
            export = snapshot.export
        elif type(current) is Export:
            current.validate()
            export = current
        else:
            raise ValidationError("expected an export or snapshot")
        followers = require_usable(export.followers)
    following = require_usable(export.following)
    names = {row.account.username for row in followers}
    return Result(
        follower_count=len(followers), following_count=len(following),
        mutual_count=sum(row.account.username in names for row in following),
        source_type="snapshot" if snapshot else export.source_type,
        followers_completeness=export.followers.completeness,
        following_completeness=export.following.completeness,
        follower_duplicates=len(export.followers.warnings),
        following_duplicates=len(export.following.warnings),
        snapshot_id=snapshot.snapshot_id if snapshot else None,
        previous_snapshot_id=previous.snapshot_id if previous else None,
        previous_follower_count=len(before) if before is not None else None,
        previous_follower_duplicates=(
            len(previous.export.followers.warnings) if previous else None
        ),
    )
