import unittest
from unittest.mock import patch

import networkx as nx

from crawler import CrawlError, calculate_pagerank, crawl_site, normalize_url


class FakeResponse:
    def __init__(
        self,
        status_code: int,
        body: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.body = body
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def iter_content(self, chunk_size: int):
        if self.body:
            yield self.body


class FakeSession:
    def __init__(self, responses: dict[str, FakeResponse]) -> None:
        self.responses = responses
        self.requested_urls: list[str] = []
        self.trust_env = True

    def get(self, url: str, **kwargs):
        self.requested_urls.append(url)
        return self.responses[url]

    def close(self) -> None:
        pass


def html_response(body: str) -> FakeResponse:
    encoded = body.encode("utf-8")
    return FakeResponse(
        200,
        encoded,
        {"Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(encoded))},
    )


class UrlValidationTests(unittest.TestCase):
    def test_normalizes_fragment_and_hostname(self):
        self.assertEqual(
            normalize_url(" HTTPS://Example.COM/berita#bagian "),
            "https://example.com/berita",
        )

    def test_rejects_non_http_urls_credentials_and_nonstandard_ports(self):
        for url in (
            "file:///etc/passwd",
            "https://user:pass@example.com/",
            "https://example.com:8443/",
        ):
            with self.subTest(url=url), self.assertRaises(CrawlError):
                normalize_url(url)


class CrawlSiteTests(unittest.TestCase):
    def setUp(self):
        self.public_dns = patch(
            "crawler.socket.getaddrinfo",
            return_value=[
                (2, 1, 6, "", ("8.8.8.8", 443)),
            ],
        )
        self.public_dns.start()
        self.addCleanup(self.public_dns.stop)

    def _run_crawler(self, responses, seed="https://example.com/", **kwargs):
        session = FakeSession(responses)
        with patch("crawler.requests.Session", return_value=session):
            result = crawl_site(seed, request_delay=0, **kwargs)
        return result, session

    def test_crawls_internal_links_and_ranks_the_result(self):
        responses = {
            "https://example.com/robots.txt": FakeResponse(404),
            "https://example.com/": html_response(
                '<a href="/about#section">About</a>'
                '<a href="https://other.example/page">External</a>'
            ),
            "https://example.com/about": html_response('<a href="/">Home</a>'),
        }

        result, session = self._run_crawler(responses)

        self.assertEqual(result.pages_crawled, 2)
        self.assertEqual(
            set(result.graph.edges),
            {
                ("https://example.com/", "https://example.com/about"),
                ("https://example.com/about", "https://example.com/"),
            },
        )
        self.assertNotIn("https://other.example/page", result.graph)
        self.assertEqual(
            session.requested_urls,
            [
                "https://example.com/robots.txt",
                "https://example.com/",
                "https://example.com/about",
            ],
        )
        scores = calculate_pagerank(result.graph)
        self.assertAlmostEqual(sum(scores.values()), 1.0)
        self.assertAlmostEqual(scores["https://example.com/"], 0.5)

    def test_pagerank_redistributes_rank_from_dangling_pages(self):
        graph = nx.DiGraph()
        graph.add_edge("start", "sink")

        scores = calculate_pagerank(graph)

        self.assertAlmostEqual(sum(scores.values()), 1.0)
        self.assertGreater(scores["sink"], scores["start"])

    def test_does_not_fetch_robots_disallowed_urls(self):
        responses = {
            "https://example.com/robots.txt": FakeResponse(
                200,
                b"User-agent: *\nDisallow: /blocked\n",
                {"Content-Type": "text/plain"},
            ),
            "https://example.com/": html_response('<a href="/blocked">Blocked</a>'),
        }

        result, session = self._run_crawler(responses)

        self.assertEqual(result.pages_crawled, 1)
        self.assertIn(
            ("https://example.com/", "https://example.com/blocked"),
            result.graph.edges,
        )
        self.assertNotIn("https://example.com/blocked", session.requested_urls)

    def test_stops_before_requesting_a_nonpublic_address(self):
        private_dns = patch(
            "crawler.socket.getaddrinfo",
            return_value=[
                (2, 1, 6, "", ("10.0.0.1", 443)),
            ],
        )
        private_dns.start()
        self.addCleanup(private_dns.stop)
        session = FakeSession({})

        with patch("crawler.requests.Session", return_value=session):
            with self.assertRaisesRegex(CrawlError, "alamat IP publik"):
                crawl_site("https://example.com/", request_delay=0)

        self.assertEqual(session.requested_urls, [])

    def test_rejects_redirects_to_another_hostname(self):
        redirect = FakeResponse(
            302,
            headers={"Location": "https://other.example/page"},
        )
        responses = {
            "https://example.com/robots.txt": FakeResponse(404),
            "https://example.com/": redirect,
        }

        result, session = self._run_crawler(responses)

        self.assertEqual(result.pages_crawled, 0)
        self.assertTrue(any("hostname lain" in error for error in result.errors))
        self.assertEqual(
            session.requested_urls,
            ["https://example.com/robots.txt", "https://example.com/"],
        )

    def test_caps_graph_size_at_the_requested_page_limit(self):
        responses = {
            "https://example.com/robots.txt": FakeResponse(404),
            "https://example.com/": html_response(
                '<a href="/first">First</a><a href="/second">Second</a>'
            ),
            "https://example.com/first": html_response("<p>No links</p>"),
        }

        result, session = self._run_crawler(responses, max_pages=2)

        self.assertEqual(result.pages_crawled, 2)
        self.assertEqual(result.graph.number_of_nodes(), 2)
        self.assertNotIn("https://example.com/second", session.requested_urls)


if __name__ == "__main__":
    unittest.main()
