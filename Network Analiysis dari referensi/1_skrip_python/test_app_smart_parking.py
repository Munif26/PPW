import unittest
from unittest.mock import patch

from app_smart_parking import (
    build_search_config,
    draw_citation_network,
    draw_network,
    or_group,
    parse_terms,
)


class DashboardQueryTests(unittest.TestCase):
    def test_builds_database_queries_from_keyword_groups(self):
        config = build_search_config(
            "smart parking, intelligent parking",
            "ALPR, license plate recognition",
            "IoT, Internet of Things",
            2018,
            2025,
        )

        self.assertIn("TITLE-ABS-KEY", config["scopus"])
        self.assertIn("TS=", config["wos"])
        self.assertIn("ALPR", config["sciencedirect"][0]["qs"])
        self.assertEqual(config["tahun_mulai"], 2018)
        self.assertEqual(config["tahun_akhir"], 2025)

    def test_rejects_empty_keyword_group_and_long_sciencedirect_query(self):
        with self.assertRaises(ValueError):
            or_group(" , ")

        with self.assertRaises(ValueError):
            build_search_config(
                "smart parking",
                ", ".join(["plate recognition phrase"] * 15),
                "IoT",
                2020,
                2025,
            )

    def test_parses_comma_separated_phrases(self):
        self.assertEqual(
            parse_terms('"smart parking", IoT, '),
            ["smart parking", "IoT"],
        )

    def test_interactive_graphs_have_the_expected_edge_direction(self):
        citation_rows = [{
            "citing_openalex_id": "W1",
            "citing_title": "Paper one",
            "citing_year": "2023",
            "citing_journal": "Journal A",
            "cited_openalex_id": "W2",
            "cited_title": "Paper two",
            "cited_year": "2020",
            "cited_journal": "Journal B",
        }]
        journal_nodes = [
            {"id": "J1", "label": "Journal A", "corpus_citing_articles": 1},
            {"id": "J2", "label": "Journal B", "corpus_citing_articles": 1},
        ]
        journal_edges = [{
            "source": "J1",
            "target": "J2",
            "source_title": "Journal A",
            "target_title": "Journal B",
            "weight": 1,
        }]

        with (
            patch("app_smart_parking.agraph") as render_graph,
            patch("app_smart_parking.st.caption"),
        ):
            draw_citation_network(citation_rows, max_articles=5)
        directed_config = render_graph.call_args.kwargs["config"]
        self.assertTrue(directed_config.edges["arrows"]["to"]["enabled"])
        self.assertEqual(directed_config.groups, {})

        with (
            patch("app_smart_parking.agraph") as render_graph,
            patch("app_smart_parking.st.caption"),
        ):
            draw_network(journal_nodes, journal_edges, min_weight=1)
        undirected_config = render_graph.call_args.kwargs["config"]
        self.assertFalse(undirected_config.edges["arrows"]["to"]["enabled"])
        self.assertEqual(undirected_config.groups, {})


if __name__ == "__main__":
    unittest.main()
