import streamlit as st


st.set_page_config(
    page_title="PPW — Crawling & Bibliometrik",
    page_icon="🌐",
    layout="wide",
)
st.markdown(
    """
    <style>
    [data-testid="stAppViewContainer"] {
        background: radial-gradient(ellipse at 92% 0%, #e1eee8 0, transparent 34rem), #f5f7f5;
    }
    .home-card {
        padding: 1.5rem;
        height: 100%;
        border: 1px solid #dce8e1;
        border-radius: 18px;
        background: #fff;
        box-shadow: 0 10px 24px rgba(30, 75, 55, .06);
    }
    .home-card h3 { color: #173c2e; }
    </style>
    """,
    unsafe_allow_html=True,
)
st.title("Pencarian dan Penambangan Web")
st.markdown(
    "Pilih salah satu proyek dari menu di samping untuk membuka alat analisis."
)
left, right = st.columns(2)
with left:
    st.markdown(
        """
        <section class="home-card">
            <h3>Web Crawling &amp; PageRank</h3>
            <p>Crawl tautan internal website, hitung peringkat halaman,
            lalu eksplorasi graf berarah yang dapat digeser dan di-zoom.</p>
        </section>
        """,
        unsafe_allow_html=True,
    )
with right:
    st.markdown(
        """
        <section class="home-card">
            <h3>Smart Parking &amp; ALPR</h3>
            <p>Telusuri referensi paper, visualisasikan hubungan sitasi,
            dan bandingkan jurnal/prosiding berdasarkan skor ko-sitasi.</p>
        </section>
        """,
        unsafe_allow_html=True,
    )
