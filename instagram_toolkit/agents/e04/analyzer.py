"""Deterministic asynchronous label propagation on observed edges."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from instagram_toolkit.core.ego import EGO
from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.graph import DirectedGraph


@dataclass(frozen=True)
class Result:
    graph: DirectedGraph
    groups: tuple[tuple[str, ...], ...]
    iterations: int
    max_iterations: int
    converged: bool

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if (type(self.graph) is not DirectedGraph
                or type(self.max_iterations) is not int or self.max_iterations < 1
                or type(self.iterations) is not int
                or not 0 <= self.iterations <= self.max_iterations
                or type(self.converged) is not bool
                or (not self.converged and self.iterations != self.max_iterations)
                or (self.iterations == 0) != (self.graph.edge_count == 0)):
            raise ValidationError("invalid iteration metadata")
        if type(self.groups) is not tuple:
            raise ValidationError("invalid partition")
        unseen = set(self.graph.outgoing)
        previous = ""
        for group in self.groups:
            if (type(group) is not tuple or not group
                    or any(type(v) is not str for v in group)
                    or group[0] <= previous or tuple(sorted(group)) != group):
                raise ValidationError("invalid community")
            previous = group[0]
            for v in group:
                if v not in unseen:
                    raise ValidationError("invalid membership")
                unseen.remove(v)
                if len(group) > 1 and not (self.graph.incoming[v] or self.graph.outgoing[v]):
                    raise ValidationError("isolates must remain singletons")
        if unseen:
            raise ValidationError("incomplete partition")

    def as_dict(self) -> dict:
        self.validate()
        neighbors = _projection(self.graph)
        m = sum(map(len, neighbors.values())) // 2
        communities = []
        numerator = 0
        for index, group in enumerate(self.groups, 1):
            members = set(group)
            size = len(group)
            volume = sum(len(neighbors[v]) for v in group)
            internal = sum(w in members for v in group for w in neighbors[v]) // 2
            numerator += 4 * m * internal - volume ** 2
            communities.append({
                "id": f"C{index}", "members": group, "size": size,
                "internal_edge_count": internal,
                "density": 2 * internal / (size * (size - 1)) if size > 1 else None,
            })
        warnings = ["Observed edges only. Missing relationships are unknown. "
                    "Communities are provisional algorithmic groupings."]
        if EGO in neighbors or (m and any(len(row) == m for row in neighbors.values())):
            warnings.append("Ego-centric or star-shaped evidence is insufficient "
                            "for meaningful third-party community inference.")
        if not self.converged:
            warnings.append("Iteration limit reached before stability was verified.")
        return {
            "agent": "E04", "schema_version": 1, "provisional": True,
            "vertex_count": len(neighbors), "undirected_edge_count": m,
            "communities": communities, "community_count": len(communities),
            "isolated_vertices": [v for v in neighbors if not neighbors[v]],
            "modularity": numerator / (4 * m * m) if m else None,
            "iterations": self.iterations, "max_iterations": self.max_iterations,
            "converged": self.converged, "warnings": warnings,
        }


def _projection(graph: DirectedGraph) -> dict[str, frozenset[str]]:
    return {v: graph.incoming[v] | graph.outgoing[v] for v in graph.vertices}


def analyze(graph: DirectedGraph, max_iterations: int = 100) -> Result:
    if type(graph) is not DirectedGraph or type(max_iterations) is not int or max_iterations < 1:
        raise ValidationError("expected graph and positive iteration limit")
    neighbors = _projection(graph)
    order = sorted((v for v in neighbors if neighbors[v]),
                   key=lambda v: (len(neighbors[v]), v))
    labels = {v: v for v in neighbors}
    iterations = 0
    changed = bool(order)
    while changed and iterations < max_iterations:
        iterations += 1
        changed = False
        for v in order:
            votes = Counter(labels[w] for w in neighbors[v])
            best = max(votes.values())
            # Keep a tied incumbent. Every change strictly increases agreement.
            if votes[labels[v]] < best:
                labels[v] = min(k for k, count in votes.items() if count == best)
                changed = True
    groups = defaultdict(list)
    for v, label in labels.items():
        groups[label].append(v)
    partition = tuple(tuple(group) for group in groups.values())
    return Result(graph, partition, iterations, max_iterations, not changed)
