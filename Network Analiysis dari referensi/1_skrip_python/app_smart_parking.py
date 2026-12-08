#!/usr/bin/env python3
"""Local Streamlit dashboard for searching papers and exploring co-citation."""

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import streamlit as st
from streamlit_agraph import Config, Edge, Node, agraph


APP_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = APP_DIR / "hasil_smart_parking"
FETCH_SCRIPT = APP_DIR / "slr_fetch.py"
NETWORK_SCRIPT = APP_DIR / "co_citation_network.py"
MAX_PREVIEW_EDGES = 150


def parse_terms(value):
    return [term.strip().strip('"') for term in value.split(",") if term.strip()]


def or_group(value):
    terms = parse_terms(value)
    if not terms:
        raise ValueError("Setiap kelompok kata kunci harus memiliki minimal satu istilah.")
    return "(" + " OR ".join(f'"{term}"' for term in terms) + ")"


def build_search_config(parking_terms, plate_terms, iot_terms, year_start, year_end):
    parking = or_group(parking_terms)
    plate = or_group(plate_terms)
    iot = or_group(iot_terms)
    scopus_query = (
        f"TITLE-ABS-KEY({parking} AND {plate} AND {iot}) "
        "AND (DOCTYPE(ar) OR DOCTYPE(cp)) AND LANGUAGE(english)"
    )
    wos_query = f"TS={parking} AND TS={plate} AND TS={iot}"
    science_direct = [{
        "title": " OR ".join(f'"{term}"' for term in parse_terms(parking_terms)),
        "qs": f"{plate} AND {iot}",
    }]
    if len(science_direct[0]["title"]) > 250 or len(science_direct[0]["qs"]) > 250:
        raise ValueError(
            "Kueri ScienceDirect melebihi batas 250 karakter pada field title atau qs. "
            "Kurangi istilah dalam kelompok kata kunci."
        )
    return {
        "tahun_mulai": year_start,
        "tahun_akhir": year_end,
        "scopus": scopus_query,
        "wos": wos_query,
        "sciencedirect": science_direct,
    }


def read_csv_rows(path):
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def run_command(command, env):
    try:
        return subprocess.run(
            command,
            cwd=APP_DIR,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3600,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        st.error("Proses melewati batas waktu 60 menit. Periksa koneksi/API dan coba lagi.")
        if exc.stdout:
            st.code(exc.stdout, language="text")
        return None
    except OSError as exc:
        st.error(f"Tidak dapat menjalankan skrip: {exc}")
        return None


def draw_network(nodes, edges, min_weight, max_edges=MAX_PREVIEW_EDGES):
    eligible_edges = sorted(
        (
            row for row in edges
            if int(row.get("weight") or 0) >= min_weight
        ),
        key=lambda row: (
            -int(row.get("weight") or 0),
            row.get("source_title", "").casefold(),
            row.get("target_title", "").casefold(),
        ),
    )[:max_edges]
    if not eligible_edges:
        st.info("Tidak ada edge yang memenuhi bobot minimum ini.")
        return

    node_by_id = {row["id"]: row for row in nodes}
    endpoint_ids = {
        node_id
        for edge in eligible_edges
        for node_id in (edge["source"], edge["target"])
    }
    if len(endpoint_ids) > 100:
        endpoint_ids = set(sorted(
            endpoint_ids,
            key=lambda node_id: (
                -int(node_by_id.get(node_id, {}).get("weighted_degree") or 0),
                node_by_id.get(node_id, {}).get("label", "").casefold(),
            ),
        )[:100])
        eligible_edges = [
            edge for edge in eligible_edges
            if edge["source"] in endpoint_ids and edge["target"] in endpoint_ids
        ]

    graph_nodes = []
    for node_id in sorted(endpoint_ids):
        row = node_by_id.get(node_id, {})
        label = row.get("label") or node_id
        count = int(row.get("corpus_citing_articles") or 0)
        journal = row.get("journal") or "Venue tidak tercatat"
        graph_nodes.append(Node(
            id=node_id,
            label=label[:42],
            title=(
                f"{label}\n{journal}\n"
                f"Artikel korpus yang mengutip: {count}\n"
                f"Weighted degree: {row.get('weighted_degree', 0)}"
            ),
            size=14 + min(24, count * 3),
            color="#2f8065" if count >= 3 else "#82b99f",
            font={"color": "#20352d", "size": 12},
        ))
    graph_edges = [
        Edge(
            source=edge["source"],
            target=edge["target"],
            color="#9aaca3",
            width=1 + min(4, int(edge.get("weight") or 1)),
            title=(
                f"{edge['source_title']} ↔ {edge['target_title']}\n"
                f"Bobot: {edge['weight']}"
            ),
        )
        for edge in eligible_edges
    ]
    config = Config(
        width=1100,
        height=680,
        directed=False,
        physics=True,
        hierarchical=False,
        groups={},
        edges={"arrows": {"to": {"enabled": False}}},
    )
    config.width = "100%"
    agraph(nodes=graph_nodes, edges=graph_edges, config=config)
    st.caption(
        f"Graf dapat digeser, di-zoom, dan node dapat diseret. "
        f"Pratinjau berisi {len(graph_nodes)} node dan {len(graph_edges)} edge."
    )


def draw_citation_network(rows, max_articles):
    rows = [
        row for row in rows
        if row.get("citing_openalex_id") and row.get("cited_openalex_id")
    ]
    if not rows:
        st.info("Tidak ada relasi sitasi dengan ID OpenAlex yang dapat digrafkan.")
        return

    article_counts = {}
    article_titles = {}
    for row in rows:
        article_id = row["citing_openalex_id"]
        article_counts[article_id] = article_counts.get(article_id, 0) + 1
        article_titles[article_id] = row["citing_title"]
    selected_articles = {
        article_id
        for article_id, _ in sorted(
            article_counts.items(),
            key=lambda item: (-item[1], article_titles[item[0]].casefold()),
        )[:max_articles]
    }
    visible_rows = [
        row for row in rows
        if row["citing_openalex_id"] in selected_articles
    ]
    node_data = {}
    graph_edges = []
    for row in visible_rows:
        source_id = row["citing_openalex_id"]
        target_id = row["cited_openalex_id"]
        node_data[source_id] = {
            "label": row["citing_title"],
            "title": (
                f"{row['citing_title']}\n"
                f"{row.get('citing_journal') or 'Venue tidak tercatat'} "
                f"({row.get('citing_year') or 'tahun tidak tercatat'})"
            ),
            "color": "#2f8065",
        }
        node_data.setdefault(target_id, {
            "label": row["cited_title"],
            "title": (
                f"{row['cited_title']}\n"
                f"{row.get('cited_journal') or 'Venue tidak tercatat'} "
                f"({row.get('cited_year') or 'tahun tidak tercatat'})"
            ),
            "color": "#e6b96b",
        })
        graph_edges.append(Edge(
            source=source_id,
            target=target_id,
            color="#a8b8b0",
            title=f"{row['citing_title']} mengutip {row['cited_title']}",
        ))

    graph_nodes = [
        Node(
            id=node_id,
            label=data["label"][:42],
            title=data["title"],
            color=data["color"],
            size=20 if node_id in selected_articles else 14,
            font={"color": "#20352d", "size": 12},
        )
        for node_id, data in node_data.items()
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
        "Panah menunjukkan paper korpus yang mengutip paper referensi. "
        f"Pratinjau memuat {len(selected_articles)} paper korpus teratas, "
        f"{len(graph_nodes)} node, dan {len(graph_edges)} relasi."
    )


def main():
    st.set_page_config(
        page_title="Smart Parking Co-citation",
        page_icon="🅿️",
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
            <h1>Smart Parking &amp; ALPR</h1>
            <p>Telusuri sitasi paper, jaringan ko-sitasi, dan venue jurnal/prosiding
            yang paling terhubung dalam korpus.</p>
        </section>
        """,
        unsafe_allow_html=True,
    )
    st.info(
        "Aplikasi berjalan lokal di browser. API key hanya dikirim ke proses crawling "
        "dan tidak ditulis ke file. Data pencarian disimpan di folder "
        "`hasil_smart_parking`."
    )

    with st.form("search_settings"):
        st.subheader("Pengaturan pencarian")
        year_columns = st.columns(2)
        with year_columns[0]:
            year_start = st.number_input(
                "Tahun mulai", min_value=1900, max_value=2100, value=2016
            )
        with year_columns[1]:
            year_end = st.number_input(
                "Tahun akhir", min_value=1900, max_value=2100, value=2026
            )

        selected_sources = st.multiselect(
            "Database",
            options=["scopus", "wos", "sciencedirect"],
            default=["scopus"],
            format_func={
                "scopus": "Scopus",
                "wos": "Web of Science",
                "sciencedirect": "ScienceDirect",
            }.get,
        )

        keyword_columns = st.columns(3)
        with keyword_columns[0]:
            parking_terms = st.text_input(
                "Smart parking (pisahkan dengan koma)",
                value="smart parking, intelligent parking, parking management",
            )
        with keyword_columns[1]:
            plate_terms = st.text_input(
                "Pengenalan pelat (pisahkan dengan koma)",
                value=(
                    "automatic license plate recognition, automatic number plate recognition, "
                    "license plate recognition, number plate recognition, ALPR, ANPR"
                ),
            )
        with keyword_columns[2]:
            iot_terms = st.text_input(
                "IoT (pisahkan dengan koma)",
                value="Internet of Things, IoT, wireless sensor network, edge computing",
            )

        st.caption(
            "Kueri menggabungkan ketiga kelompok dengan AND dan istilah di dalam "
            "kelompok dengan OR."
        )
        key_columns = st.columns(2)
        with key_columns[0]:
            scopus_key = st.text_input(
                "API key Scopus/Elsevier", type="password"
            )
        with key_columns[1]:
            wos_key = st.text_input(
                "API key Web of Science (opsional)", type="password"
            )

        submitted = st.form_submit_button(
            "Mulai crawling",
            type="primary",
            width="stretch",
        )

    try:
        search_config = build_search_config(
            parking_terms, plate_terms, iot_terms, int(year_start), int(year_end)
        )
    except ValueError as exc:
        search_config = None
        st.error(str(exc))

    with st.expander("Lihat kueri yang akan digunakan"):
        if search_config:
            st.code(search_config["scopus"], language="text")
            st.code(search_config["wos"], language="text")
            sd_query = search_config["sciencedirect"][0]
            st.caption(
                f"ScienceDirect: title {len(sd_query['title'])}/250 karakter; "
                f"qs {len(sd_query['qs'])}/250 karakter."
            )
        else:
            st.caption("Perbaiki kelompok kata kunci untuk melihat kueri.")

    if submitted:
        if not search_config:
            st.error("Perbaiki konfigurasi kueri sebelum memulai crawling.")
        elif year_start > year_end:
            st.error("Tahun mulai harus kurang dari atau sama dengan tahun akhir.")
        elif not selected_sources:
            st.error("Pilih minimal satu database.")
        elif ("scopus" in selected_sources or "sciencedirect" in selected_sources) and not scopus_key:
            st.error("API key Scopus/Elsevier diperlukan untuk sumber yang dipilih.")
        elif "wos" in selected_sources and not wos_key:
            st.error("API key Web of Science diperlukan karena WoS dipilih.")
        else:
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            config_path = OUTPUT_DIR / "kueri_dari_dashboard.json"
            config_path.write_text(
                json.dumps(search_config, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            child_env = os.environ.copy()
            if scopus_key:
                child_env["SCOPUS_API_KEY"] = scopus_key
            if wos_key:
                child_env["WOS_API_KEY"] = wos_key
            command = [
                sys.executable,
                str(FETCH_SCRIPT),
                "--sources",
                *selected_sources,
                "--config",
                str(config_path),
                "--out",
                str(OUTPUT_DIR),
            ]
            if "sciencedirect" in selected_sources:
                st.warning(
                    "ScienceDirect sebelumnya menolak akses dengan HTTP 401. "
                    "Jika hak API belum diaktifkan, hasilnya akan mencatat kegagalan."
                )
            with st.spinner("Menjalankan pencarian. Ini dapat memakan waktu beberapa menit..."):
                result = run_command(command, child_env)
            if result is not None:
                if result.stdout:
                    with st.expander("Log crawling", expanded=result.returncode != 0):
                        st.code(result.stdout, language="text")
                if result.returncode == 0:
                    st.success("Pencarian selesai. Periksa hasil dan log di bawah.")
                else:
                    st.error(
                        f"Crawling berhenti dengan kode {result.returncode}. "
                        "Periksa log; API key dan hak akses database mungkin perlu diperiksa."
                    )
                    if result.stderr:
                        st.code(result.stderr, language="text")

    results_path = OUTPUT_DIR / "hasil_gabungan.csv"
    if not results_path.is_file():
        results_path = OUTPUT_DIR / "hasil_dashboard.csv"
    articles = read_csv_rows(results_path)
    if articles:
        st.divider()
        st.subheader("Korpus artikel")
        st.metric("Artikel hasil pencarian terakhir", len(articles))
        st.dataframe(articles, width="stretch", hide_index=True)
        st.download_button(
            "Unduh metadata artikel (CSV)",
            data=results_path.read_bytes(),
            file_name="hasil_gabungan.csv",
            mime="text/csv",
        )

        if st.button("Ekstrak referensi dan bangun graf", type="primary"):
            command = [
                sys.executable,
                str(NETWORK_SCRIPT),
                "--input",
                str(results_path),
                "--out",
                str(OUTPUT_DIR),
            ]
            with st.spinner("Mengambil daftar referensi dari OpenAlex dan menyusun graf..."):
                result = run_command(command, os.environ.copy())
            if result is not None:
                if result.stdout:
                    st.code(result.stdout, language="text")
                if result.returncode == 0:
                    st.success("Ekstraksi referensi dan pembuatan graf selesai.")
                else:
                    st.error(
                        f"Ekstraksi gagal dengan kode {result.returncode}. "
                        "Periksa koneksi dan respons OpenAlex."
                    )
                    if result.stderr:
                        st.code(result.stderr, language="text")

    nodes_path = OUTPUT_DIR / "co_citation_nodes.csv"
    edges_path = OUTPUT_DIR / "co_citation_edges.csv"
    nodes = read_csv_rows(nodes_path)
    edges = read_csv_rows(edges_path)
    if nodes_path.is_file() and edges_path.is_file():
        st.divider()
        st.subheader("Hasil analisis jaringan")
        citation_path = OUTPUT_DIR / "paper_citation_edges.csv"
        citation_rows = read_csv_rows(citation_path)
        journal_nodes_path = OUTPUT_DIR / "journal_co_citation_nodes.csv"
        journal_edges_path = OUTPUT_DIR / "journal_co_citation_edges.csv"
        journal_nodes = read_csv_rows(journal_nodes_path)
        journal_edges = read_csv_rows(journal_edges_path)
        top_journal = journal_nodes[0] if journal_nodes else None
        venue_coverage = sum(bool(row.get("journal")) for row in nodes)

        metrics = st.columns(4)
        metrics[0].metric("Paper korpus", len(articles))
        metrics[1].metric("Referensi unik", len(nodes))
        metrics[2].metric(
            "Referensi dengan venue",
            f"{venue_coverage} / {len(nodes)}",
        )
        metrics[3].metric(
            "Venue ko-sitasi teratas",
            top_journal["label"] if top_journal else "Belum tersedia",
            help=(
                f"Weighted degree: {top_journal['weighted_degree']}"
                if top_journal else "Metadata venue belum cukup untuk menghitungnya."
            ),
        )

        tabs = st.tabs([
            "Graf sitasi paper",
            "Ko-sitasi referensi",
            "Ko-sitasi jurnal / prosiding",
            "Data & cakupan",
        ])
        with tabs[0]:
            st.markdown(
                "Arah panah menunjukkan paper dalam korpus yang mengutip paper referensi."
            )
            if citation_rows:
                max_articles = st.slider(
                    "Paper korpus untuk pratinjau graf",
                    min_value=5,
                    max_value=max(5, min(30, len({
                        row["citing_openalex_id"] for row in citation_rows
                    }))),
                    value=min(12, max(5, len({
                        row["citing_openalex_id"] for row in citation_rows
                    }))),
                )
                draw_citation_network(citation_rows, max_articles)
                st.download_button(
                    "Unduh relasi sitasi paper (CSV)",
                    data=citation_path.read_bytes(),
                    file_name="paper_citation_edges.csv",
                    mime="text/csv",
                )
                citation_graph_path = OUTPUT_DIR / "paper_citation.graphml"
                if citation_graph_path.is_file():
                    st.download_button(
                        "Unduh graf paper (GraphML)",
                        data=citation_graph_path.read_bytes(),
                        file_name="paper_citation.graphml",
                        mime="application/graphml+xml",
                    )
            else:
                st.info("Graf sitasi paper belum dibuat. Jalankan ekstraksi referensi.")

        with tabs[1]:
            st.markdown(
                "Node adalah karya yang dikutip; edge menghubungkan dua karya yang "
                "dikutip bersama oleh paper dalam korpus."
            )
            metrics = st.columns(3)
            metrics[0].metric("Pasangan ko-sitasi", len(edges))
            metrics[1].metric(
                "Bobot tertinggi",
                max((int(row.get("weight") or 0) for row in edges), default=0),
            )
            metrics[2].metric("Paper korpus dengan referensi", len({
                row["citing_openalex_id"] for row in citation_rows
            }))
            max_weight = max(
                (int(row.get("weight") or 0) for row in edges),
                default=1,
            )
            weight_columns = st.columns(2)
            with weight_columns[0]:
                min_weight = st.slider(
                    "Bobot minimum edge",
                    min_value=1,
                    max_value=max(1, max_weight),
                    value=min(2, max(1, max_weight)),
                    key="reference_min_weight",
                )
            with weight_columns[1]:
                edge_limit = st.slider(
                    "Maksimum edge di pratinjau",
                    min_value=25,
                    max_value=500,
                    value=min(150, max(25, len(edges))),
                    step=25,
                    key="reference_edge_limit",
                )
            draw_network(nodes, edges, min_weight, max_edges=edge_limit)
            st.dataframe(edges[:100], width="stretch", hide_index=True)
            st.download_button(
                "Unduh graf ko-sitasi referensi (GraphML)",
                data=(OUTPUT_DIR / "co_citation.graphml").read_bytes(),
                file_name="co_citation.graphml",
                mime="application/graphml+xml",
            )

        with tabs[2]:
            st.markdown(
                "Venue dijadikan node; bobot edge adalah jumlah paper korpus yang "
                "mengutip referensi dari kedua venue secara bersamaan. Ranking "
                "menggunakan weighted degree jaringan ini."
            )
            if journal_nodes:
                leader = journal_nodes[0]
                st.metric(
                    "Venue dengan ko-sitasi tertinggi",
                    leader["label"],
                    help=(
                        f"Weighted degree {leader['weighted_degree']}; "
                        f"dikutip oleh {leader['corpus_citing_articles']} paper korpus."
                    ),
                )
                if journal_edges:
                    journal_limit = st.slider(
                        "Maksimum edge venue",
                        min_value=25,
                        max_value=500,
                        value=min(150, max(25, len(journal_edges))),
                        step=25,
                        key="journal_edge_limit",
                    )
                    draw_network(
                        journal_nodes,
                        journal_edges,
                        min_weight=1,
                        max_edges=journal_limit,
                    )
                st.dataframe(
                    journal_nodes[:100],
                    width="stretch",
                    hide_index=True,
                )
                journal_graph_path = OUTPUT_DIR / "journal_co_citation.graphml"
                if journal_graph_path.is_file():
                    st.download_button(
                        "Unduh graf ko-sitasi venue (GraphML)",
                        data=journal_graph_path.read_bytes(),
                        file_name="journal_co_citation.graphml",
                        mime="application/graphml+xml",
                    )
            else:
                st.warning(
                    "Venue belum dapat dirangking. Jalankan ulang ekstraksi untuk "
                    "mengambil metadata jurnal/prosiding dari OpenAlex."
                )

        with tabs[3]:
            st.caption(
                "Referensi diambil dari metadata OpenAlex berdasarkan DOI, bukan "
                "ekstraksi teks PDF. Artikel tanpa DOI, tidak ditemukan, atau tanpa "
                "daftar referensi tetap tercatat dalam file status."
            )
            status_rows = read_csv_rows(
                OUTPUT_DIR / "artikel_dengan_referensi.csv"
            )
            st.dataframe(status_rows, width="stretch", hide_index=True)
            st.dataframe(nodes[:100], width="stretch", hide_index=True)
            st.download_button(
                "Unduh node referensi (CSV)",
                data=nodes_path.read_bytes(),
                file_name="co_citation_nodes.csv",
                mime="text/csv",
            )


if __name__ == "__main__":
    main()
