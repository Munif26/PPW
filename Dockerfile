FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt

COPY .streamlit/ ./.streamlit/
COPY tugas/dashboard.py ./tugas/dashboard.py
COPY tugas/pagerank_app.py ./tugas/pagerank_app.py
COPY tugas/crawler.py ./tugas/crawler.py
COPY tugas/pages/ ./tugas/pages/

COPY ["Network Analiysis dari referensi/1_skrip_python/app_smart_parking.py", "/app/Network Analiysis dari referensi/1_skrip_python/app_smart_parking.py"]
COPY ["Network Analiysis dari referensi/1_skrip_python/slr_fetch.py", "/app/Network Analiysis dari referensi/1_skrip_python/slr_fetch.py"]
COPY ["Network Analiysis dari referensi/1_skrip_python/kueri.py", "/app/Network Analiysis dari referensi/1_skrip_python/kueri.py"]
COPY ["Network Analiysis dari referensi/1_skrip_python/co_citation_network.py", "/app/Network Analiysis dari referensi/1_skrip_python/co_citation_network.py"]

RUN mkdir -p "/app/Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking"
COPY ["Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/hasil_dashboard.csv", "/app/Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/hasil_gabungan.csv"]
COPY ["Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/artikel_dengan_referensi.csv", "/app/Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/"]
COPY ["Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/referensi_terekstrak.csv", "/app/Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/"]
COPY ["Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/co_citation_nodes.csv", "/app/Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/"]
COPY ["Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/co_citation_edges.csv", "/app/Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/"]
COPY ["Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/co_citation.graphml", "/app/Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/"]
COPY ["Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/paper_citation_edges.csv", "/app/Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/"]
COPY ["Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/paper_citation.graphml", "/app/Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/"]
COPY ["Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/journal_co_citation_nodes.csv", "/app/Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/"]
COPY ["Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/journal_co_citation_edges.csv", "/app/Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/"]
COPY ["Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/journal_co_citation.graphml", "/app/Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/"]

RUN adduser --disabled-password --gecos "" app \
    && chown -R app:app /app

USER app

EXPOSE 8501

CMD ["streamlit", "run", "tugas/dashboard.py", "--server.address=0.0.0.0", "--server.port=8501"]
