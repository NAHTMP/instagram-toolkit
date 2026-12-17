"""Build only the relationships observed around one account."""

from dataclasses import dataclass

from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.graph import DirectedGraph
from instagram_toolkit.core.models import Export, Snapshot
from instagram_toolkit.core.normalization import username_key
from instagram_toolkit.core.ego import EGO, build_ego

COVERAGE = (
    "Coverage is unknown. Metrics describe observed edges only. "
    "Missing edges, including all third-party connections, are unknown."
)


@dataclass(frozen=True)
class Result:
    graph: DirectedGraph
    source_type: str
    duplicate_count: int
    provisional: bool = True

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if (type(self.graph) is not DirectedGraph or EGO not in self.graph.outgoing
                or self.source_type not in ("snapshot", "memory", "directory", "zip")
                or type(self.duplicate_count) is not int or self.duplicate_count < 0
                or self.provisional is not True):
            raise ValidationError("invalid observed graph")
        for v, targets in self.graph.outgoing.items():
            if v == EGO:
                continue
            sources = self.graph.incoming[v]
            if (username_key(v) != v or not (targets or sources)
                    or not targets <= {EGO} or not sources <= {EGO}):
                raise ValidationError("unsupported third-party evidence")

    @property
    def warnings(self) -> tuple[str, ...]:
        if self.duplicate_count:
            return COVERAGE, f"Duplicate rows excluded: {self.duplicate_count}"
        return (COVERAGE,)


def analyze(data: Export | Snapshot) -> Result:
    return Result(*build_ego(data))
