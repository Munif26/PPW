"""Crawling halaman dalam satu hostname dan menghitung PageRank grafnya."""

from __future__ import annotations

import ipaddress
import socket
import time
from collections import deque
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import networkx as nx
import requests


MAX_CRAWL_PAGES = 100
MAX_CRAWL_DEPTH = 5
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 5
REQUEST_TIMEOUT = (4, 12)
REQUEST_DELAY_SECONDS = 1.0
USER_AGENT = "PPW-Lab-LinkGraph/1.0"
REDIRECT_STATUSES = {301, 302, 303, 307, 308}


class CrawlError(ValueError):
    """Kesalahan crawling yang dapat ditampilkan sebagai pesan bagi pengguna."""

    pass


@dataclass(frozen=True)
class CrawlResult:
    """Hasil crawling: graf tautan, jumlah halaman yang berhasil, dan kendala."""

    graph: nx.DiGraph
    pages_crawled: int
    errors: list[str]


class _LinkParser(HTMLParser):
    """Mengumpulkan nilai href dari elemen tautan <a> pada HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        href = next((value for name, value in attrs if name.lower() == "href"), None)
        if href:
            self.links.append(href)


def normalize_url(url: str) -> str:
    """Normalisasi URL HTTP(S), hilangkan fragmen, dan tolak port khusus."""
    try:
        parsed = urlsplit(url.strip())
        hostname = parsed.hostname
        port = parsed.port
    except (AttributeError, ValueError) as exc:
        raise CrawlError("Format URL tidak valid.") from exc

    scheme = parsed.scheme.lower()
    if (
        scheme not in {"http", "https"}
        or hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 80 if scheme == "http" else 443)
    ):
        raise CrawlError("URL harus menggunakan HTTP/HTTPS tanpa kredensial atau port khusus.")

    hostname = hostname.rstrip(".").lower()
    try:
        ipaddress.ip_address(hostname)
        netloc = f"[{hostname}]" if ":" in hostname else hostname
    except ValueError:
        netloc = hostname

    path = parsed.path or "/"
    return urlunsplit((scheme, netloc, path, parsed.query, ""))


def _ensure_public_host(hostname: str, port: int) -> None:
    """Pastikan semua alamat hasil DNS adalah alamat IP publik."""
    try:
        addresses = [ipaddress.ip_address(hostname)]
    except ValueError:
        try:
            records = socket.getaddrinfo(
                hostname,
                port,
                type=socket.SOCK_STREAM,
            )
        except OSError as exc:
            raise CrawlError("Domain tidak dapat di-resolve.") from exc
        addresses = [
            ipaddress.ip_address(record[4][0].split("%", maxsplit=1)[0])
            for record in records
        ]

    if not addresses or any(not address.is_global for address in addresses):
        raise CrawlError("Crawler hanya dapat mengakses alamat IP publik.")


def _read_limited_response(response: requests.Response) -> bytes:
    """Baca respons sedikit demi sedikit agar ukuran halaman tetap terbatas."""
    content_length = response.headers.get("Content-Length")
    if content_length:
        try:
            if int(content_length) > MAX_RESPONSE_BYTES:
                raise CrawlError("Halaman terlalu besar untuk diproses.")
        except ValueError as exc:
            raise CrawlError("Ukuran respons halaman tidak valid.") from exc

    chunks: list[bytes] = []
    received_bytes = 0
    for chunk in response.iter_content(chunk_size=64 * 1024):
        if not chunk:
            continue
        received_bytes += len(chunk)
        if received_bytes > MAX_RESPONSE_BYTES:
            raise CrawlError("Halaman terlalu besar untuk diproses.")
        chunks.append(chunk)
    return b"".join(chunks)


def _fetch_document(
    session: requests.Session,
    url: str,
    site_host: str,
    before_request,
) -> tuple[int, str, bytes, str]:
    """Ambil satu halaman dan hanya ikuti pengalihan pada hostname yang sama."""
    current_url = url

    for redirect_count in range(MAX_REDIRECTS + 1):
        parsed = urlsplit(current_url)
        hostname = parsed.hostname
        if hostname is None or hostname.lower() != site_host:
            raise CrawlError("Pengalihan keluar dari hostname awal ditolak.")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        _ensure_public_host(hostname, port)
        before_request()

        try:
            with session.get(
                current_url,
                headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.8"},
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                stream=True,
            ) as response:
                if response.status_code in REDIRECT_STATUSES:
                    location = response.headers.get("Location")
                    if not location or redirect_count == MAX_REDIRECTS:
                        raise CrawlError("Batas pengalihan tercapai atau URL tujuan kosong.")
                    redirected_url = normalize_url(urljoin(current_url, location))
                    redirected_host = urlsplit(redirected_url).hostname
                    if redirected_host is None or redirected_host.lower() != site_host:
                        raise CrawlError("Pengalihan ke hostname lain ditolak.")
                    current_url = redirected_url
                    continue

                if response.status_code not in (200, 404):
                    return response.status_code, "", b"", current_url

                content_type = response.headers.get("Content-Type", "").lower()
                if response.status_code == 404:
                    return 404, content_type, b"", current_url
                body = _read_limited_response(response)
                return 200, content_type, body, current_url
        except requests.RequestException as exc:
            raise CrawlError("Tidak dapat mengakses halaman. Periksa koneksi atau coba lagi.") from exc

    raise CrawlError("Terlalu banyak pengalihan.")


def crawl_site(
    seed_url: str,
    max_pages: int = 30,
    max_depth: int = 3,
    request_delay: float = REQUEST_DELAY_SECONDS,
) -> CrawlResult:
    """Telusuri tautan internal dengan BFS, aturan robots, dan batas sumber daya.

    Setiap halaman menjadi vertex dan setiap tautan internal menjadi sisi berarah.
    Halaman yang ditemukan tetap dapat tercatat sebagai vertex meskipun batas
    kedalaman atau aturan robots.txt mencegah crawler mengambil halamannya.
    """
    if not isinstance(max_pages, int) or isinstance(max_pages, bool) or not 1 <= max_pages <= MAX_CRAWL_PAGES:
        raise CrawlError(f"Batas halaman harus antara 1 dan {MAX_CRAWL_PAGES}.")
    if not isinstance(max_depth, int) or isinstance(max_depth, bool) or not 0 <= max_depth <= MAX_CRAWL_DEPTH:
        raise CrawlError(f"Kedalaman crawling harus antara 0 dan {MAX_CRAWL_DEPTH}.")
    if not isinstance(request_delay, (int, float)) or not 0 <= request_delay <= 5:
        raise CrawlError("Jeda permintaan harus antara 0 dan 5 detik.")

    seed_url = normalize_url(seed_url)
    parsed_seed = urlsplit(seed_url)
    site_host = (parsed_seed.hostname or "").lower()
    if not site_host:
        raise CrawlError("Hostname pada URL seed tidak valid.")

    graph = nx.DiGraph()
    graph.add_node(seed_url)
    errors: list[str] = []
    pages_crawled = 0
    last_request_at: float | None = None

    def before_request() -> None:
        nonlocal last_request_at
        now = time.monotonic()
        if last_request_at is not None:
            time.sleep(max(0.0, request_delay - (now - last_request_at)))
        last_request_at = time.monotonic()

    session = requests.Session()
    session.trust_env = False
    try:
        seed_origin = urlunsplit(
            (parsed_seed.scheme, parsed_seed.netloc, "/robots.txt", "", "")
        )
        robots_status, _, robots_body, _ = _fetch_document(
            session,
            seed_origin,
            site_host,
            before_request,
        )
        if robots_status not in (200, 404):
            raise CrawlError(f"robots.txt tidak dapat dibaca (HTTP {robots_status}); crawling dihentikan.")

        robots = RobotFileParser()
        robots.set_url(seed_origin)
        robots.parse(
            robots_body.decode("utf-8", errors="replace").splitlines()
            if robots_status == 200
            else []
        )
        if not robots.can_fetch(USER_AGENT, seed_url):
            raise CrawlError("robots.txt melarang crawling pada URL seed.")

        queue = deque([(seed_url, 0)])
        queued = {seed_url}
        visited: set[str] = set()

        while queue and pages_crawled < max_pages:
            current_url, depth = queue.popleft()
            if current_url in visited:
                continue
            visited.add(current_url)
            if not robots.can_fetch(USER_AGENT, current_url):
                continue

            try:
                status, content_type, body, final_url = _fetch_document(
                    session,
                    current_url,
                    site_host,
                    before_request,
                )
                if status != 200:
                    errors.append(f"{current_url}: HTTP {status}.")
                    continue
                if content_type and "html" not in content_type:
                    errors.append(f"{current_url}: respons bukan halaman HTML.")
                    continue
            except CrawlError as exc:
                errors.append(f"{current_url}: {exc}")
                continue

            pages_crawled += 1
            parser = _LinkParser()
            parser.feed(body.decode("utf-8", errors="replace"))
            for href in parser.links:
                try:
                    target_url = normalize_url(urljoin(final_url, href))
                except CrawlError:
                    continue

                target_host = urlsplit(target_url).hostname
                if target_host is None or target_host.lower() != site_host:
                    continue
                if target_url not in graph and graph.number_of_nodes() >= max_pages:
                    break

                graph.add_edge(current_url, target_url)
                if (
                    depth < max_depth
                    and target_url not in queued
                    and robots.can_fetch(USER_AGENT, target_url)
                ):
                    queued.add(target_url)
                    queue.append((target_url, depth + 1))
    finally:
        session.close()

    return CrawlResult(graph=graph, pages_crawled=pages_crawled, errors=errors)


def calculate_pagerank(graph: nx.DiGraph, damping_factor: float = 0.85) -> dict[str, float]:
    """Hitung PageRank iteratif tanpa dependensi SciPy.

    Skor halaman tanpa tautan keluar dibagikan rata ke seluruh vertex. Iterasi
    berhenti saat perubahan total skor lebih kecil dari toleransi, atau gagal
    dengan CrawlError jika belum konvergen setelah 1.000 iterasi.
    """
    if not 0 < damping_factor < 1:
        raise CrawlError("Damping factor harus lebih besar dari 0 dan lebih kecil dari 1.")
    nodes = list(graph.nodes)
    if not nodes:
        return {}

    node_count = len(nodes)
    scores = {node: 1.0 / node_count for node in nodes}
    out_degrees = dict(graph.out_degree())

    for _ in range(1000):
        # Vertex tanpa tautan keluar membagikan skornya rata ke semua vertex.
        dangling_score = sum(scores[node] for node in nodes if out_degrees[node] == 0)
        base_score = (1.0 - damping_factor) / node_count
        base_score += damping_factor * dangling_score / node_count
        next_scores = {node: base_score for node in nodes}

        for source in nodes:
            out_degree = out_degrees[source]
            if out_degree == 0:
                continue
            contribution = damping_factor * scores[source] / out_degree
            for target in graph.successors(source):
                next_scores[target] += contribution

        difference = sum(abs(next_scores[node] - scores[node]) for node in nodes)
        scores = next_scores
        # Toleransi diskalakan terhadap jumlah vertex agar cocok untuk graf kecil maupun besar.
        if difference < node_count * 1e-8:
            return scores

    raise CrawlError("Perhitungan PageRank tidak konvergen.")