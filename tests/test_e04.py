"""Focused synthetic community and CLI checks."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from instagram_toolkit.agents.e04.analyzer import analyze
from instagram_toolkit.core.ego import build_ego
from instagram_toolkit.core.export_parser import parse
from instagram_toolkit.core.graph import DirectedGraph

EDGES = [("a", "b"), ("b", "c"), ("c", "a"), ("c", "d"),
         ("d", "e"), ("e", "f"), ("f", "d"), ("b", "a")]


class CommunityTests(unittest.TestCase):
    def test_bridged_triangles(self):
        result = analyze(DirectedGraph(EDGES))
        self.assertEqual(result.groups, (("a", "b", "c"), ("d", "e", "f")))
        report = result.as_dict()
        self.assertEqual(report["undirected_edge_count"], 7)
        self.assertAlmostEqual(report["modularity"], 5 / 14)
        for group in report["communities"]:
            self.assertEqual(group["size"], 3)
            self.assertEqual(group["internal_edge_count"], 3)
            self.assertEqual(group["density"], 1)

    def test_order_and_limit(self):
        graph = DirectedGraph(EDGES)
        other = DirectedGraph((b, a) for a, b in reversed(EDGES))
        self.assertEqual(analyze(graph).as_dict(), analyze(other).as_dict())
        self.assertTrue(analyze(graph).converged)
        limited = analyze(graph, 1)
        self.assertFalse(limited.converged)
        self.assertEqual(limited.iterations, 1)

    def test_disconnected_and_isolated(self):
        graph = DirectedGraph([("a", "b"), ("c", "d")], vertices=["z"])
        report = analyze(graph).as_dict()
        self.assertEqual(report["community_count"], 3)
        self.assertEqual(report["isolated_vertices"], ["z"])
        self.assertIsNone(report["communities"][-1]["density"])
        self.assertEqual(report["modularity"], 0.5)

    def test_empty(self):
        for vertices in ([], ["x"]):
            report = analyze(DirectedGraph(vertices=vertices)).as_dict()
            self.assertEqual(report["community_count"], len(vertices))
            self.assertIsNone(report["modularity"])
            self.assertTrue(report["converged"])
            self.assertEqual(report["iterations"], 0)

    def test_ego_limitations(self):
        data = parse({
            "followers_1.json": b'[{"string_list_data":[{"value":"fake_x","timestamp":1}]}]',
            "following.json": b'{"relationships_following":[]}',
        })
        graph, _, _ = build_ego(data)
        report = analyze(graph).as_dict()
        self.assertTrue(report["provisional"])
        self.assertIn("insufficient", " ".join(report["warnings"]))

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "graph.json"
            source.write_text(json.dumps(DirectedGraph(EDGES).as_dict()),
                              encoding="utf-8")

            def run(*args, code=0):
                proc = subprocess.run(
                    [sys.executable, "-m", "instagram_toolkit.agents.e04",
                     "--graph", str(source), *args],
                    cwd=Path(__file__).resolve().parents[1], capture_output=True,
                    text=True, encoding="utf-8", timeout=15,
                )
                self.assertEqual(proc.returncode, code, proc.stderr)
                return proc.stdout

            self.assertIn("Communities: 2", run())
            report = json.loads(run("--format", "json", "--max-iterations", "1"))
            self.assertFalse(report["converged"])
            self.assertEqual(report["communities"][0]["members"], ["a", "b", "c"])
            self.assertEqual(run("--max-iterations", "0", code=2), "")
            self.assertEqual(run("--output", str(source), code=4), "")
            source.write_text('{"vertices":[],"edges":[["a","b"]]}', encoding="utf-8")
            self.assertEqual(run(code=3), "")
