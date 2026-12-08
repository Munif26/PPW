import unittest
from unittest.mock import patch

import networkx as nx

from pagerank_app import _show_graph


class PageRankGraphTests(unittest.TestCase):
    def test_renders_draggable_directed_graph_with_page_rank_labels(self):
        graph = nx.DiGraph()
        graph.add_edge("https://example.com/", "https://example.com/about")
        scores = {
            "https://example.com/": 0.6,
            "https://example.com/about": 0.4,
        }

        with (
            patch("pagerank_app.agraph") as render_graph,
            patch("pagerank_app.st.caption"),
        ):
            _show_graph(graph, scores)

        nodes, edges = render_graph.call_args.kwargs["nodes"], render_graph.call_args.kwargs["edges"]
        config = render_graph.call_args.kwargs["config"]
        self.assertEqual({node.id for node in nodes}, set(scores))
        self.assertIn("PageRank: 0.60000000", nodes[0].title)
        self.assertEqual(
            [(edge.source, edge.to) for edge in edges],
            [("https://example.com/", "https://example.com/about")],
        )
        self.assertTrue(config.edges["arrows"]["to"]["enabled"])
        self.assertEqual(config.groups, {})


if __name__ == "__main__":
    unittest.main()
