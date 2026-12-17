"""Synthetic graph operations and E03 integration."""

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from instagram_toolkit.agents.e03.analyzer import EGO, analyze
from instagram_toolkit.core.exceptions import ValidationError
from instagram_toolkit.core.export_parser import parse
from instagram_toolkit.core.graph import DirectedGraph
from instagram_toolkit.core.snapshots import capture, save

A, B, C = "graph_fake_a", "graph_fake_b", "graph_fake_c"


def files(followers=(B, A, B.upper()), following=(C, B)) -> dict[str, bytes]:
    def rows(names):
        return [{"string_list_data": [{"value": n, "timestamp": 1}]}
                for n in names]

    return {
        "followers_1.json": json.dumps(rows(followers)).encode(),
        "following.json": json.dumps({
            "relationships_following": rows(following)
        }).encode(),
    }


class GraphTests(unittest.TestCase):
    def test_directed_degrees(self):
        graph = DirectedGraph([(A, B), (A, B), (B, A), (C, B)])
        self.assertEqual((graph.vertex_count, graph.edge_count), (3, 3))
        self.assertEqual(graph.incoming[B], {A, C})
        self.assertEqual(graph.outgoing[B], {A})
        self.assertEqual((graph.in_degree(B), graph.out_degree(B)), (2, 1))
        self.assertEqual(graph.degree_centrality(B), 0.75)

    def test_reciprocity_and_density(self):
        graph = DirectedGraph([(A, B), (B, A), (C, B)])
        self.assertEqual(graph.reciprocal_pairs, ((A, B),))
        self.assertEqual(graph.reciprocity_rate, 2 / 3)
        self.assertEqual(graph.density, 0.5)

    def test_components_and_serialization(self):
        edges = [(B, A), (C, B)]
        graph = DirectedGraph(edges, vertices=("isolated",))
        self.assertEqual(graph.weak_components(), ((A, B, C), ("isolated",)))
        other = DirectedGraph(reversed(edges), vertices=("isolated",))
        self.assertEqual(json.dumps(graph.as_dict()), json.dumps(other.as_dict()))
        self.assertEqual(DirectedGraph().weak_components(), ())


class AnalyzerTests(unittest.TestCase):
    def test_only_observed_edges(self):
        result = analyze(parse(files()))
        self.assertEqual(result.graph.edges,
                         ((EGO, B), (EGO, C), (A, EGO), (B, EGO)))
        self.assertTrue(result.provisional)
        self.assertEqual(result.duplicate_count, 1)

    def test_empty_and_invalid(self):
        graph = analyze(parse(files((), ()))).graph
        self.assertEqual(graph.vertices, (EGO,))
        self.assertEqual(graph.edges, ())
        self.assertIsNone(graph.degree_centrality(EGO))
        self.assertIsNone(graph.density)
        self.assertIsNone(graph.reciprocity_rate)
        for bad in ({"followers_1.json": b"[]"},
                    files() | {"followers_1.json": b"{"}):
            with self.assertRaises(ValidationError):
                analyze(parse(bad))

    def test_cli(self):
        def run(*args, code=0):
            proc = subprocess.run(
                [sys.executable, "-m", "instagram_toolkit.agents.e03",
                 *map(str, args)], cwd=Path(__file__).resolve().parents[1],
                capture_output=True, text=True, encoding="utf-8", timeout=15,
            )
            self.assertEqual(proc.returncode, code, proc.stderr)
            return proc.stdout

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, raw in files().items():
                (root / name).write_bytes(raw)
            self.assertIn("Observed directed edges: 4", run("--export", root))
            item = capture("demo", parse(files()), datetime.now(UTC))
            save(item, root=root)
            args = ("--snapshot-id", item.snapshot_id, "--account", "demo",
                    "--snapshot-dir", root, "--format", "json")
            report = json.loads(run(*args))
            self.assertTrue(report["provisional"])
            self.assertEqual([v["id"] for v in report["vertices"]], [EGO, A, B, C])
            self.assertEqual(report["edges"], [[EGO, B], [EGO, C], [A, EGO], [B, EGO]])
            output = root / "private.json"
            run(*args, "--output", output)
            self.assertEqual(run(*args, "--output", output, code=4), "")
            self.assertEqual(json.loads(output.read_bytes()), report)
