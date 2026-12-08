import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from co_citation_network import (
    GRAPHML_NS,
    build_co_citation_counts,
    make_citation_rows,
    make_journal_network_rows,
    make_network_rows,
    prepare_articles,
    write_graphml,
    write_paper_citation_graphml,
)


class CoCitationNetworkTests(unittest.TestCase):
    def test_counts_reference_frequency_and_co_citation_pairs(self):
        articles = [
            {"id": "S1", "title": "Article A", "references": ["W1", "W2", "W2"]},
            {"id": "S2", "title": "Article B", "references": ["W2", "W3"]},
            {"id": "S1", "title": "Duplicate A", "references": ["W1", "W2"]},
        ]

        cited_by, shared_sources = build_co_citation_counts(articles)

        self.assertEqual(cited_by, {"W1": 1, "W2": 2, "W3": 1})
        self.assertEqual(shared_sources[("W1", "W2")], ["Article A"])
        self.assertEqual(shared_sources[("W2", "W3")], ["Article B"])
        self.assertNotIn(("W1", "W3"), shared_sources)

    def test_prepare_articles_extracts_openalex_reference_ids_and_marks_missing_doi(self):
        records = [
            {"title": "Topic paper", "doi": "https://doi.org/10.1000/topic"},
            {"title": "Without DOI", "doi": ""},
        ]
        works_by_doi = {
            "10.1000/topic": {
                "id": "https://openalex.org/W123",
                "referenced_works": [
                    "https://openalex.org/W2",
                    "https://openalex.org/W1",
                ],
            }
        }

        articles, reference_ids, rows = prepare_articles(records, works_by_doi)

        self.assertEqual(articles[0]["references"], ["W1", "W2"])
        self.assertEqual(articles[0]["year"], "")
        self.assertEqual(articles[0]["journal"], "")
        self.assertEqual(reference_ids, {"W1", "W2"})
        self.assertEqual([row["status"] for row in rows], ["references_found", "missing_doi"])

    def test_builds_paper_citation_rows_and_journal_co_citation_scores(self):
        articles = [
            {
                "id": "C1",
                "title": "Article A",
                "year": 2022,
                "journal": "Corpus Journal",
                "doi": "10.1/c1",
                "references": ["W1", "W2", "W3"],
            },
            {
                "id": "C2",
                "title": "Article B",
                "doi": "10.1/c2",
                "references": ["W1", "W3"],
            },
            {
                "id": "C1",
                "title": "Duplicate A",
                "references": ["W1", "W3"],
            },
        ]
        reference_works = {
            "W1": {
                "title": "Paper one",
                "doi": "10.1/w1",
                "publication_year": 2018,
                "primary_location": {
                    "source": {"display_name": "Journal A"},
                },
            },
            "W2": {
                "title": "Paper two",
                "primary_location": {
                    "source": {"display_name": "Journal A"},
                },
            },
            "W3": {
                "title": "Paper three",
                "primary_location": {
                    "source": {"display_name": "Journal B"},
                },
            },
        }

        citation_rows = make_citation_rows(articles, reference_works)
        journal_nodes, journal_edges = make_journal_network_rows(
            articles, reference_works
        )

        self.assertEqual(len(citation_rows), 5)
        self.assertEqual(citation_rows[0]["cited_journal"], "Journal A")
        self.assertEqual(len(journal_edges), 1)
        self.assertEqual(journal_edges[0]["weight"], 2)
        self.assertEqual(
            {node["weighted_degree"] for node in journal_nodes},
            {2},
        )
        self.assertEqual(
            {node["corpus_citing_articles"] for node in journal_nodes},
            {2},
        )

    def test_graphml_contains_weighted_undirected_edges_and_node_metrics(self):
        articles = [
            {"title": "Article A", "references": ["W1", "W2"]},
            {"title": "Article B", "references": ["W1", "W2", "W3"]},
        ]
        reference_works = {
            "W1": {"title": "First reference", "publication_year": 2020, "doi": "https://doi.org/10.1/1"},
            "W2": {"title": "Second reference", "publication_year": 2021, "doi": ""},
            "W3": {"title": "Third reference", "publication_year": 2022, "doi": ""},
        }

        nodes, edges = make_network_rows(articles, reference_works)
        self.assertEqual(next(edge["weight"] for edge in edges if edge["source"] == "W1" and edge["target"] == "W2"), 2)

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "network.graphml"
            write_graphml(path, nodes, edges)
            graphml = ET.parse(path).getroot()

        graph = graphml.find(f"{{{GRAPHML_NS}}}graph")
        self.assertEqual(graph.attrib["edgedefault"], "undirected")
        self.assertEqual(len(graph.findall(f"{{{GRAPHML_NS}}}edge")), 3)
        first_node = graph.find(f"{{{GRAPHML_NS}}}node[@id='W1']")
        self.assertEqual(
            first_node.find(f"{{{GRAPHML_NS}}}data[@key='corpus_citing_articles']").text,
            "2",
        )

    def test_paper_citation_graphml_is_directed(self):
        articles = [
            {
                "id": "C1",
                "title": "Citing paper",
                "doi": "10.1/c1",
                "references": ["W1"],
            }
        ]
        reference_works = {"W1": {"title": "Cited paper"}}

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "paper_citation.graphml"
            write_paper_citation_graphml(path, articles, reference_works)
            graphml = ET.parse(path).getroot()

        graph = graphml.find(f"{{{GRAPHML_NS}}}graph")
        self.assertEqual(graph.attrib["edgedefault"], "directed")
        edge = graph.find(f"{{{GRAPHML_NS}}}edge")
        self.assertEqual(edge.attrib["source"], "C1")
        self.assertEqual(edge.attrib["target"], "W1")


if __name__ == "__main__":
    unittest.main()
