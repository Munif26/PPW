#!/usr/bin/env python3
"""Extract OpenAlex reference lists and create a co-citation network."""

import argparse
import csv
import hashlib
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("Modul 'requests' belum terpasang. Jalankan: pip install requests")


OPENALEX_URL = "https://api.openalex.org/works"
BATCH_SIZE = 50
ARTICLE_FIELDS = [
    "title", "year", "journal", "doi", "openalex_id", "reference_count", "status",
]
REFERENCE_FIELDS = [
    "citing_title", "citing_doi", "cited_openalex_id", "cited_title",
    "cited_year", "cited_journal", "cited_doi",
]
NODE_FIELDS = [
    "id", "label", "title", "year", "doi", "corpus_citing_articles",
    "journal", "degree", "weighted_degree",
]
EDGE_FIELDS = [
    "source", "target", "source_title", "target_title", "weight",
    "shared_citing_articles",
]
CITATION_FIELDS = [
    "citing_openalex_id", "citing_title", "citing_year", "citing_journal",
    "citing_doi", "cited_openalex_id", "cited_title", "cited_year",
    "cited_journal", "cited_doi",
]
JOURNAL_NODE_FIELDS = [
    "id", "label", "corpus_citing_articles", "degree", "weighted_degree",
]
JOURNAL_EDGE_FIELDS = [
    "source", "target", "source_title", "target_title", "weight",
    "shared_citing_articles",
]
GRAPHML_NS = "http://graphml.graphdrawing.org/xmlns"
ET.register_namespace("", GRAPHML_NS)


def norm_doi(doi):
    doi = (doi or "").strip().lower()
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", doi)
    return doi.rstrip(" .")


def norm_openalex_id(openalex_id):
    if not openalex_id:
        return ""
    return openalex_id.rstrip("/").rsplit("/", 1)[-1]


def load_records(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def fetch_json(session, params, *, label, email):
    request_params = dict(params)
    if email:
        request_params["mailto"] = email

    for attempt in range(5):
        response = session.get(OPENALEX_URL, params=request_params, timeout=60)
        if response.status_code == 200:
            time.sleep(0.2)
            return response.json()
        if response.status_code == 429 or response.status_code in (500, 502, 503, 504):
            if attempt < 4:
                time.sleep(2 ** attempt)
                continue
        raise RuntimeError(
            f"OpenAlex gagal mengambil {label} (HTTP {response.status_code}): "
            f"{response.text[:400]}"
        )
    raise RuntimeError(f"OpenAlex gagal mengambil {label} setelah beberapa percobaan.")


def cached_results(
    session,
    cache_dir,
    cache_prefix,
    filter_name,
    filter_values,
    email,
    select="id,doi,title,publication_year,referenced_works",
):
    cache_dir.mkdir(parents=True, exist_ok=True)
    filter_value = "|".join(filter_values)
    cache_key = hashlib.sha256(filter_value.encode("utf-8")).hexdigest()
    cache_path = cache_dir / f"{cache_prefix}_{cache_key}.json"
    if cache_path.is_file():
        return json.loads(cache_path.read_text(encoding="utf-8"))

    data = fetch_json(
        session,
        {
            "filter": f"{filter_name}:{filter_value}",
            "per-page": len(filter_values),
            "select": select,
        },
        label=f"{len(filter_values)} works",
        email=email,
    )
    cache_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def fetch_source_works(session, records, cache_dir, email):
    dois = sorted({
        norm_doi(record.get("doi"))
        for record in records
        if norm_doi(record.get("doi"))
    })
    works_by_doi = {}
    for start in range(0, len(dois), BATCH_SIZE):
        batch = dois[start:start + BATCH_SIZE]
        doi_filters = [f"https://doi.org/{doi}" for doi in batch]
        data = cached_results(
            session, cache_dir, "source_works", "doi", doi_filters, email
        )
        for work in data.get("results", []):
            doi = norm_doi(work.get("doi"))
            if doi:
                works_by_doi[doi] = work
    return works_by_doi


def fetch_reference_works(session, openalex_ids, cache_dir, email):
    works_by_id = {}
    ids = sorted({
        norm_openalex_id(value)
        for value in openalex_ids
        if norm_openalex_id(value)
    })
    for start in range(0, len(ids), BATCH_SIZE):
        batch = ids[start:start + BATCH_SIZE]
        data = cached_results(
            session,
            cache_dir,
            "reference_works_with_venue",
            "ids.openalex",
            batch,
            email,
            select=(
                "id,doi,title,publication_year,referenced_works,primary_location"
            ),
        )
        for work in data.get("results", []):
            openalex_id = norm_openalex_id(work.get("id"))
            if openalex_id:
                works_by_id[openalex_id] = work
    return works_by_id


def prepare_articles(records, works_by_doi):
    articles = []
    reference_ids = set()
    article_rows = []

    for record in records:
        title = (record.get("title") or "").strip()
        doi = norm_doi(record.get("doi"))
        work = works_by_doi.get(doi) if doi else None
        if not doi:
            status = "missing_doi"
        elif not work:
            status = "not_found_in_openalex"
        else:
            raw_references = work.get("referenced_works")
            refs = sorted({
                norm_openalex_id(value)
                for value in raw_references
                if norm_openalex_id(value)
            }) if isinstance(raw_references, list) else []
            reference_ids.update(refs)
            status = "references_found" if refs else "no_references_in_openalex"
            articles.append({
                "id": norm_openalex_id(work.get("id")),
                "title": title or work.get("title", ""),
                "year": record.get("year", ""),
                "journal": record.get("journal", ""),
                "doi": doi,
                "references": refs,
            })
            article_rows.append({
                "title": title or work.get("title", ""),
                "year": record.get("year", ""),
                "journal": record.get("journal", ""),
                "doi": doi,
                "openalex_id": norm_openalex_id(work.get("id")),
                "reference_count": len(refs),
                "status": status,
            })
            continue

        article_rows.append({
            "title": title,
            "year": record.get("year", ""),
            "journal": record.get("journal", ""),
            "doi": doi,
            "openalex_id": "",
            "reference_count": 0,
            "status": status,
        })

    return articles, reference_ids, article_rows


def build_co_citation_counts(articles):
    cited_by = Counter()
    shared_sources = defaultdict(list)
    seen_sources = set()

    for article in articles:
        source_key = (
            article.get("id")
            or norm_doi(article.get("doi"))
            or article["title"]
        )
        if source_key in seen_sources:
            continue
        seen_sources.add(source_key)
        refs = sorted(set(article["references"]))
        cited_by.update(refs)
        for first, second in combinations(refs, 2):
            shared_sources[(first, second)].append(article["title"])

    return cited_by, shared_sources


def _journal_name(work):
    location = work.get("primary_location") or {}
    source = location.get("source") or {}
    name = source.get("display_name", "")
    return name.strip() if isinstance(name, str) else ""


def _article_key(article):
    return (
        article.get("id")
        or norm_doi(article.get("doi"))
        or article.get("title", "")
    )


def make_network_rows(articles, reference_works):
    cited_by, shared_sources = build_co_citation_counts(articles)
    degree = Counter()
    weighted_degree = Counter()
    edges = []

    for (first, second), source_titles in shared_sources.items():
        weight = len(source_titles)
        degree[first] += 1
        degree[second] += 1
        weighted_degree[first] += weight
        weighted_degree[second] += weight
        first_work = reference_works.get(first, {})
        second_work = reference_works.get(second, {})
        edges.append({
            "source": first,
            "target": second,
            "source_title": first_work.get("title", "") or first,
            "target_title": second_work.get("title", "") or second,
            "weight": weight,
            "shared_citing_articles": " | ".join(sorted(set(source_titles))),
        })

    nodes = []
    for openalex_id, count in cited_by.items():
        work = reference_works.get(openalex_id, {})
        title = work.get("title", "") or openalex_id
        nodes.append({
            "id": openalex_id,
            "label": title,
            "title": title,
            "year": work.get("publication_year") or "",
            "doi": norm_doi(work.get("doi")),
            "corpus_citing_articles": count,
            "journal": _journal_name(work),
            "degree": degree[openalex_id],
            "weighted_degree": weighted_degree[openalex_id],
        })

    nodes.sort(
        key=lambda row: (
            -row["corpus_citing_articles"],
            -row["weighted_degree"],
            row["label"].lower(),
        )
    )
    edges.sort(
        key=lambda row: (
            -row["weight"],
            row["source_title"].lower(),
            row["target_title"].lower(),
        )
    )
    return nodes, edges


def make_citation_rows(articles, reference_works):
    rows = []
    seen_sources = set()
    for article in articles:
        source_key = _article_key(article)
        if source_key in seen_sources:
            continue
        seen_sources.add(source_key)
        for openalex_id in sorted(set(article["references"])):
            work = reference_works.get(openalex_id, {})
            rows.append({
                "citing_openalex_id": article.get("id", ""),
                "citing_title": article["title"],
                "citing_year": article.get("year", ""),
                "citing_journal": article.get("journal", ""),
                "citing_doi": norm_doi(article.get("doi")),
                "cited_openalex_id": openalex_id,
                "cited_title": work.get("title", "") or openalex_id,
                "cited_year": work.get("publication_year") or "",
                "cited_journal": _journal_name(work),
                "cited_doi": norm_doi(work.get("doi")),
            })
    rows.sort(
        key=lambda row: (
            row["citing_title"].lower(),
            row["cited_title"].lower(),
        )
    )
    return rows


def make_journal_network_rows(articles, reference_works):
    journal_sources = defaultdict(set)
    shared_sources = defaultdict(list)
    seen_sources = set()

    for article in articles:
        source_key = _article_key(article)
        if source_key in seen_sources:
            continue
        seen_sources.add(source_key)
        journals = sorted({
            _journal_name(reference_works.get(openalex_id, {}))
            for openalex_id in article["references"]
        } - {""})
        for journal in journals:
            journal_sources[journal].add(source_key)
        for first, second in combinations(journals, 2):
            shared_sources[(first, second)].append(article["title"])

    degree = Counter()
    weighted_degree = Counter()
    journal_ids = {
        journal: "J" + hashlib.sha256(
            journal.casefold().encode("utf-8")
        ).hexdigest()[:16]
        for journal in journal_sources
    }
    edges = []
    for (first, second), source_titles in shared_sources.items():
        weight = len(source_titles)
        degree[first] += 1
        degree[second] += 1
        weighted_degree[first] += weight
        weighted_degree[second] += weight
        edges.append({
            "source": journal_ids[first],
            "target": journal_ids[second],
            "source_title": first,
            "target_title": second,
            "weight": weight,
            "shared_citing_articles": " | ".join(sorted(set(source_titles))),
        })

    nodes = [
        {
            "id": journal_ids[journal],
            "label": journal,
            "corpus_citing_articles": len(source_keys),
            "degree": degree[journal],
            "weighted_degree": weighted_degree[journal],
        }
        for journal, source_keys in journal_sources.items()
    ]
    nodes.sort(
        key=lambda row: (
            -row["weighted_degree"],
            -row["corpus_citing_articles"],
            row["label"].casefold(),
        )
    )
    edges.sort(
        key=lambda row: (
            -row["weight"],
            row["source_title"].casefold(),
            row["target_title"].casefold(),
        )
    )
    return nodes, edges


def make_reference_rows(articles, reference_works):
    rows = []
    for article in articles:
        for openalex_id in article["references"]:
            work = reference_works.get(openalex_id, {})
            rows.append({
                "citing_title": article["title"],
                "citing_doi": article["doi"],
                "cited_openalex_id": openalex_id,
                "cited_title": work.get("title", ""),
                "cited_year": work.get("publication_year") or "",
                "cited_journal": _journal_name(work),
                "cited_doi": norm_doi(work.get("doi")),
            })
    rows.sort(key=lambda row: (row["citing_title"].lower(), row["cited_title"].lower()))
    return rows


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_graphml(path, nodes, edges):
    graphml = ET.Element(f"{{{GRAPHML_NS}}}graphml")
    keys = [
        ("label", "node", "label", "string"),
        ("title", "node", "title", "string"),
        ("year", "node", "year", "string"),
        ("doi", "node", "doi", "string"),
        ("journal", "node", "journal", "string"),
        ("corpus_citing_articles", "node", "corpus_citing_articles", "int"),
        ("degree", "node", "degree", "int"),
        ("weighted_degree", "node", "weighted_degree", "int"),
        ("weight", "edge", "weight", "int"),
    ]
    for key_id, domain, name, data_type in keys:
        ET.SubElement(
            graphml,
            f"{{{GRAPHML_NS}}}key",
            {"id": key_id, "for": domain, "attr.name": name, "attr.type": data_type},
        )

    graph = ET.SubElement(
        graphml, f"{{{GRAPHML_NS}}}graph", {"id": "co_citation", "edgedefault": "undirected"}
    )
    for node in nodes:
        node_element = ET.SubElement(
            graph, f"{{{GRAPHML_NS}}}node", {"id": node["id"]}
        )
        for key in (
            "label", "title", "year", "doi", "journal", "corpus_citing_articles",
            "degree", "weighted_degree",
        ):
            ET.SubElement(
                node_element,
                f"{{{GRAPHML_NS}}}data",
                {"key": key},
            ).text = str(node.get(key, ""))

    for index, edge in enumerate(edges):
        edge_element = ET.SubElement(
            graph,
            f"{{{GRAPHML_NS}}}edge",
            {"id": f"e{index}", "source": edge["source"], "target": edge["target"]},
        )
        ET.SubElement(edge_element, f"{{{GRAPHML_NS}}}data", {"key": "weight"}).text = str(edge["weight"])

    ET.ElementTree(graphml).write(path, encoding="utf-8", xml_declaration=True)


def write_paper_citation_graphml(path, articles, reference_works):
    graphml = ET.Element(f"{{{GRAPHML_NS}}}graphml")
    keys = [
        ("label", "node", "label", "string"),
        ("node_type", "node", "node_type", "string"),
        ("title", "node", "title", "string"),
        ("year", "node", "year", "string"),
        ("doi", "node", "doi", "string"),
        ("journal", "node", "journal", "string"),
        ("weight", "edge", "weight", "int"),
    ]
    for key_id, domain, name, data_type in keys:
        ET.SubElement(
            graphml,
            f"{{{GRAPHML_NS}}}key",
            {"id": key_id, "for": domain, "attr.name": name, "attr.type": data_type},
        )

    graph = ET.SubElement(
        graphml,
        f"{{{GRAPHML_NS}}}graph",
        {"id": "paper_citations", "edgedefault": "directed"},
    )
    node_data = {}
    for article in articles:
        source_id = article.get("id")
        if not source_id:
            continue
        node_data[source_id] = {
            "node_type": "corpus",
            "label": article["title"],
            "title": article["title"],
            "year": article.get("year", ""),
            "doi": norm_doi(article.get("doi")),
            "journal": article.get("journal", ""),
        }
        for cited_id in article["references"]:
            work = reference_works.get(cited_id, {})
            node_data.setdefault(cited_id, {
                "node_type": "reference",
                "label": work.get("title", "") or cited_id,
                "title": work.get("title", "") or cited_id,
                "year": work.get("publication_year") or "",
                "doi": norm_doi(work.get("doi")),
                "journal": _journal_name(work),
            })

    for node_id, attributes in node_data.items():
        node_element = ET.SubElement(
            graph, f"{{{GRAPHML_NS}}}node", {"id": node_id}
        )
        for key in ("label", "node_type", "title", "year", "doi", "journal"):
            ET.SubElement(
                node_element,
                f"{{{GRAPHML_NS}}}data",
                {"key": key},
            ).text = str(attributes[key])

    for index, row in enumerate(make_citation_rows(articles, reference_works)):
        if not row["citing_openalex_id"]:
            continue
        edge = ET.SubElement(
            graph,
            f"{{{GRAPHML_NS}}}edge",
            {
                "id": f"citation{index}",
                "source": row["citing_openalex_id"],
                "target": row["cited_openalex_id"],
            },
        )
        ET.SubElement(
            edge,
            f"{{{GRAPHML_NS}}}data",
            {"key": "weight"},
        ).text = "1"

    ET.ElementTree(graphml).write(path, encoding="utf-8", xml_declaration=True)


def main():
    parser = argparse.ArgumentParser(
        description="Ekstrak referensi OpenAlex dan buat jaringan co-citation."
    )
    parser.add_argument("--input", default="hasil_slr/hasil_gabungan.csv")
    parser.add_argument("--out", default="hasil_slr")
    parser.add_argument("--email", default="", help="Email untuk OpenAlex (opsional)")
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.is_file():
        sys.exit(f"File metadata tidak ditemukan: {input_path}")

    records = load_records(input_path)
    if not records:
        sys.exit(f"Tidak ada rekaman artikel di {input_path}.")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = out_dir / "cache"
    session = requests.Session()
    session.headers["User-Agent"] = (
        f"network-analysis-cocitation/1.0 (mailto:{args.email or 'unknown'})"
    )
    try:
        source_works = fetch_source_works(session, records, cache_dir, args.email)
        articles, reference_ids, article_rows = prepare_articles(records, source_works)
        reference_works = fetch_reference_works(
            session, reference_ids, cache_dir, args.email
        )
    finally:
        session.close()

    nodes, edges = make_network_rows(articles, reference_works)
    reference_rows = make_reference_rows(articles, reference_works)
    citation_rows = make_citation_rows(articles, reference_works)
    journal_nodes, journal_edges = make_journal_network_rows(
        articles, reference_works
    )

    write_csv(out_dir / "artikel_dengan_referensi.csv", article_rows, ARTICLE_FIELDS)
    write_csv(out_dir / "referensi_terekstrak.csv", reference_rows, REFERENCE_FIELDS)
    write_csv(out_dir / "co_citation_nodes.csv", nodes, NODE_FIELDS)
    write_csv(out_dir / "co_citation_edges.csv", edges, EDGE_FIELDS)
    write_csv(out_dir / "paper_citation_edges.csv", citation_rows, CITATION_FIELDS)
    write_csv(
        out_dir / "journal_co_citation_nodes.csv",
        journal_nodes,
        JOURNAL_NODE_FIELDS,
    )
    write_csv(
        out_dir / "journal_co_citation_edges.csv",
        journal_edges,
        JOURNAL_EDGE_FIELDS,
    )
    write_graphml(out_dir / "co_citation.graphml", nodes, edges)
    write_graphml(
        out_dir / "journal_co_citation.graphml",
        journal_nodes,
        journal_edges,
    )
    write_paper_citation_graphml(
        out_dir / "paper_citation.graphml",
        articles,
        reference_works,
    )

    matched = sum(
        row["status"] in {"references_found", "no_references_in_openalex"}
        for row in article_rows
    )
    with_references = sum(bool(article["references"]) for article in articles)
    print(f"Artikel dalam input                : {len(records)}")
    print(f"Artikel cocok dengan OpenAlex       : {matched}")
    print(f"Artikel dengan daftar referensi     : {with_references}")
    print(f"Referensi unik                      : {len(nodes)}")
    print(f"Pasangan co-citation                : {len(edges)}")
    print(f"Hubungan sitasi paper               : {len(citation_rows)}")
    print(f"Jurnal/prosiding teridentifikasi     : {len(journal_nodes)}")
    print(f"Pasangan co-citation jurnal         : {len(journal_edges)}")
    if journal_nodes:
        top_journal = journal_nodes[0]
        print(
            "Venue dengan skor ko-sitasi tertinggi: "
            f"{top_journal['label']} "
            f"(weighted degree {top_journal['weighted_degree']})"
        )
    print(f"File jaringan untuk Gephi           : {out_dir / 'co_citation.graphml'}")
    print(f"File graf sitasi paper              : {out_dir / 'paper_citation.graphml'}")
    print(f"File referensi terekstrak           : {out_dir / 'referensi_terekstrak.csv'}")
    print("Bobot edge = jumlah artikel dalam korpus yang mengutip kedua referensi bersama.")
    if matched < len(records):
        print(
            f"Periksa artikel_dengan_referensi.csv: "
            f"{len(records) - matched} artikel tidak dapat dicocokkan oleh DOI di OpenAlex."
        )


if __name__ == "__main__":
    main()
