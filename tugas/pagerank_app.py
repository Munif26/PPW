# Masukkan URL dan batas crawling

from __future__ import annotations

import csv
from io import StringIO
from urllib.parse import urlsplit

import networkx as nx
import streamlit as st
from streamlit_agraph import Config, Edge, Node, agraph

from crawler import (
    MAX_CRAWL_DEPTH,
    MAX_CRAWL_PAGES,
    CrawlError,
    calculate_pagerank,
    crawl_site,
)


def _page_label(url: str) -> str:
    """Buat label node ringkas agar URL panjang tetap terbaca pada graf."""
    parsed = urlsplit(url)
    path = parsed.path or "/"
    if len(path) > 28:
        path = path[:25] + "..."
    return f"{parsed.hostname}\n{path}"


def _rank_csv(ranked_pages: list[tuple[str, float]]) -> str:
    """Ubah daftar URL dan skor yang sudah diurutkan menjadi CSV."""
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["peringkat", "url", "pagerank"])
    for rank, (url, score) in enumerate(ranked_pages, start=1):
        writer.writerow([rank, url, f"{score:.10f}"])
    return output.getvalue()


def _show_graph(
    graph: nx.DiGraph,
    scores: dict[str, float],
    edge_limit: int = 350,
) -> None:
    """Render a draggable directed graph with PageRank encoded on each node."""
    largest_score = max(scores.values(), default=0.0)
    graph_nodes = [
        Node(
            id=url,
            label=_page_label(url),
            title=f"{url}\nPageRank: {scores[url]:.8f}",
            size=14 + (22 * scores[url] / largest_score if largest_score else 0),
            color="#2f8065" if scores[url] >= largest_score * 0.6 else "#78b99a",
            font={"color": "#20352d", "size": 13},
        )
        for url in graph.nodes
    ]
    visible_edges = sorted(
        graph.edges,
        key=lambda edge: (
            -scores.get(edge[1], 0.0),
            -scores.get(edge[0], 0.0),
            edge[0],
            edge[1],
        ),
    )[:edge_limit]
    graph_edges = [
        Edge(
            source=source,
            target=target,
            color="#9aaca3",
            width=1,
        )
        for source, target in visible_edges
    ]
    config = Config(
        width=1100,
        height=680,
        directed=True,
        physics=True,
        hierarchical=False,
        groups={},
        edges={"arrows": {"to": {"enabled": True}}},
    )
    config.width = "100%"
    agraph(nodes=graph_nodes, edges=graph_edges, config=config)
    st.caption(
        f"Menampilkan {graph.number_of_nodes()} halaman dan "
        f"{len(visible_edges)} dari {graph.number_of_edges()} tautan. "
        "Seret node untuk mengatur posisi; gunakan scroll untuk zoom dan drag "
        "area kosong untuk menggeser kanvas."
    )


def main() -> None:
    """Tampilkan formulir, jalankan crawling setelah dikirim, dan tampilkan hasil."""
    st.set_page_config(
        page_title="Web Crawling & PageRank",
        page_icon="🌐",
        layout="wide",
    )
    st.markdown(
        """
        <style>
        [data-testid="stAppViewContainer"] {
            background: radial-gradient(ellipse at 92% 0%, #e1eee8 0, transparent 34rem), #f5f7f5;
        }
        [data-testid="stHeader"] { background: transparent; }
        .hero {
            padding: 1.6rem 1.8rem;
            border: 1px solid #dce8e1;
            border-radius: 20px;
            background: linear-gradient(120deg, #ffffff 0%, #edf6f1 100%);
            box-shadow: 0 12px 30px rgba(30, 75, 55, .07);
            margin-bottom: 1.25rem;
        }
        .hero h1 { color: #173c2e; margin: 0 0 .45rem; font-size: 2rem; }
        .hero p { color: #53665c; margin: 0; font-size: 1rem; }
        div[data-testid="stMetric"] {
            background: #fff;
            border: 1px solid #e1e9e4;
            padding: 1rem;
            border-radius: 14px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        """
        <section class="hero">
            <h1>Web Crawling &amp; PageRank</h1>
            <p>Jelajahi struktur tautan situs dan temukan halaman yang paling
            berpengaruh melalui graf interaktif.</p>
        </section>
        """,
        unsafe_allow_html=True,
    )
    st.info(
        "Crawler hanya mengikuti hostname yang sama dengan URL awal, mematuhi "
        "robots.txt, membatasi hingga 100 halaman, memberi jeda 1 detik antar "
        "permintaan, dan menolak alamat IP nonpublik."
    )
    with st.expander("Cara kerja crawling dan PageRank"):
        st.markdown(
            """
            - **Vertex** adalah URL halaman; **sisi berarah** menunjukkan tautan
              dari halaman asal menuju halaman tujuan.
            - Crawler memakai *breadth-first search* (BFS), dimulai dari URL awal.
              Hanya tautan pada hostname yang sama yang dimasukkan ke graf.
            - PageRank memberi skor lebih tinggi pada halaman yang menerima
              tautan dari halaman lain yang juga memiliki skor tinggi. Skor
              dihitung berulang dengan damping factor `d = 0.85` sampai stabil.
            - Halaman tanpa tautan keluar membagikan skornya rata ke seluruh
              vertex. Jumlah skor PageRank seluruh vertex mendekati `1`.
            - Jumlah **halaman berhasil di-crawl** dapat lebih kecil daripada
              jumlah **vertex**: halaman mungkin ditemukan, tetapi belum diambil
              karena batas kedalaman, batas jumlah halaman, atau `robots.txt`.
            """
        )

    with st.form("pagerank-crawl-form"):
        seed_url = st.text_input(
            "URL awal",
            placeholder="https://example.com/",
            help="Gunakan URL HTTP/HTTPS dari website publik yang mengizinkan crawling.",
        )
        options = st.columns(2)
        with options[0]:
            max_pages = st.slider(
                "Maksimum halaman",
                min_value=1,
                max_value=MAX_CRAWL_PAGES,
                value=30,
            )
        with options[1]:
            max_depth = st.slider(
                "Kedalaman maksimum",
                min_value=0,
                max_value=MAX_CRAWL_DEPTH,
                value=3,
            )
        submitted = st.form_submit_button(
            "Mulai crawling dan hitung PageRank",
            type="primary",
            use_container_width=True,
        )

    if not submitted:
        st.caption(
            "Halaman pada domain lain tidak dikunjungi atau dimasukkan ke graf. "
            "Alamat harus dapat diakses melalui IP publik."
        )
        return

    try:
        with st.spinner("Mengambil halaman dan membangun graf tautan..."):
            result = crawl_site(
                seed_url,
                max_pages=max_pages,
                max_depth=max_depth,
            )
            scores = calculate_pagerank(result.graph)
    except CrawlError as exc:
        st.error(str(exc))
        return

    ranked_pages = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    metrics = st.columns(3)
    metrics[0].metric("Halaman berhasil di-crawl", result.pages_crawled)
    metrics[1].metric("Vertex dalam graf", result.graph.number_of_nodes())
    metrics[2].metric("Tautan internal", result.graph.number_of_edges())

    if result.errors:
        st.warning(
            f"{len(result.errors)} halaman tidak dapat diproses. "
            "Detail beberapa kegagalan pertama:"
        )
        for error in result.errors[:10]:
            st.write(f"- {error}")

    st.subheader("Peringkat PageRank")
    st.dataframe(
        [
            {"Peringkat": rank, "URL": url, "PageRank": score}
            for rank, (url, score) in enumerate(ranked_pages, start=1)
        ],
        use_container_width=True,
        hide_index=True,
    )
    st.download_button(
        "Unduh hasil PageRank (CSV)",
        data=_rank_csv(ranked_pages),
        file_name="hasil_pagerank.csv",
        mime="text/csv",
    )

    st.subheader("Graf tautan")
    st.caption("Ukuran dan warna node menonjolkan halaman dengan PageRank tinggi.")
    edge_limit = st.slider(
        "Maksimum tautan yang ditampilkan",
        min_value=50,
        max_value=min(1000, max(50, result.graph.number_of_edges())),
        value=min(350, max(50, result.graph.number_of_edges())),
        step=50,
    )
    _show_graph(result.graph, scores, edge_limit=edge_limit)


if __name__ == "__main__":
    main()
