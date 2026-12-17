"""Simple directed graphs with explicit isolates and no self-loops."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from .exceptions import ValidationError


@dataclass(frozen=True, init=False)
class DirectedGraph:
    incoming: Mapping[str, frozenset[str]]
    outgoing: Mapping[str, frozenset[str]]

    def __init__(self, edges: Iterable[tuple[str, str]] = (),
                 *, vertices: Iterable[str] = ()) -> None:
        incoming: dict[str, set[str]] = {}
        outgoing: dict[str, set[str]] = {}

        def add(vertex: str) -> None:
            if type(vertex) is not str or not vertex.strip():
                raise ValidationError("invalid vertex")
            if vertex not in incoming:
                incoming[vertex] = set()
                outgoing[vertex] = set()

        for vertex in vertices:
            add(vertex)
        for source, target in edges:
            add(source)
            add(target)
            if source == target:
                raise ValidationError("self-loop unsupported")
            outgoing[source].add(target)
            incoming[target].add(source)
        for name, adjacency in (("incoming", incoming), ("outgoing", outgoing)):
            frozen = {v: frozenset(neighbors) for v, neighbors in adjacency.items()}
            object.__setattr__(self, name, MappingProxyType(frozen))

    @property
    def vertices(self) -> tuple[str, ...]:
        return tuple(sorted(self.outgoing))

    @property
    def edges(self) -> tuple[tuple[str, str], ...]:
        return tuple((v, w) for v in self.vertices for w in sorted(self.outgoing[v]))

    @property
    def vertex_count(self) -> int:
        return len(self.outgoing)

    @property
    def edge_count(self) -> int:
        return sum(map(len, self.outgoing.values()))

    def in_degree(self, vertex: str) -> int:
        return len(self.incoming[vertex])

    def out_degree(self, vertex: str) -> int:
        return len(self.outgoing[vertex])

    def degree_centrality(self, vertex: str) -> float | None:
        degree = self.in_degree(vertex) + self.out_degree(vertex)
        possible = 2 * (self.vertex_count - 1)
        return degree / possible if possible else None

    @property
    def reciprocal_pairs(self) -> tuple[tuple[str, str], ...]:
        return tuple(sorted((v, w) for v, neighbors in self.outgoing.items()
                            for w in neighbors if v < w and v in self.outgoing[w]))

    @property
    def reciprocity_rate(self) -> float | None:
        count = self.edge_count
        return 2 * len(self.reciprocal_pairs) / count if count else None

    @property
    def density(self) -> float | None:
        n = self.vertex_count
        return self.edge_count / (n * (n - 1)) if n > 1 else None

    def weak_components(self) -> tuple[tuple[str, ...], ...]:
        unseen = set(self.outgoing)
        components = []
        for start in self.vertices:
            if start not in unseen:
                continue
            unseen.remove(start)
            stack = [start]
            members = []
            while stack:
                v = stack.pop()
                members.append(v)
                for neighbors in (self.incoming[v], self.outgoing[v]):
                    for w in neighbors:
                        if w in unseen:
                            unseen.remove(w)
                            stack.append(w)
            components.append(tuple(sorted(members)))
        return tuple(components)

    def as_dict(self) -> dict[str, object]:
        """Return canonical JSON-ready collections, including isolated vertices."""
        return {
            "vertices": [
                {"id": v, "in_degree": self.in_degree(v),
                 "out_degree": self.out_degree(v),
                 "degree_centrality": self.degree_centrality(v)}
                for v in self.vertices
            ],
            "edges": self.edges,
            "vertex_count": self.vertex_count,
            "edge_count": self.edge_count,
            "reciprocal_pairs": self.reciprocal_pairs,
            "reciprocity_rate": self.reciprocity_rate,
            "density": self.density,
            "weak_components": self.weak_components(),
        }
