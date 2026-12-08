# =============================================================================
# kueri.py — Smart parking IoT dengan pengenalan pelat nomor (ALPR/ANPR)
# Tulis kueri seperti biasa: tanda kutip ganda di dalam kueri TIDAK perlu di-escape.
# Setiap baris diapit tanda kutip tunggal '...', dan baris-baris itu otomatis tersambung.
# =============================================================================

TAHUN_MULAI = 2016
TAHUN_AKHIR = 2026

# --- Scopus (LIMIT-TO tidak berlaku di API; pakai DOCTYPE() dan LANGUAGE()) ---
SCOPUS = (
    'TITLE-ABS-KEY(("smart parking" OR "intelligent parking" OR "parking management") '
    'AND ("automatic license plate recognition" OR "automatic number plate recognition" '
    'OR "license plate recognition" OR "number plate recognition" OR ALPR OR ANPR) '
    'AND ("Internet of Things" OR IoT OR "wireless sensor network" OR "edge computing")) '
    'AND (DOCTYPE(ar) OR DOCTYPE(cp)) AND LANGUAGE(english)'
)

# --- Web of Science (TS = Topic) ---
WOS = (
    'TS=("smart parking" OR "intelligent parking" OR "parking management") '
    'AND TS=("automatic license plate recognition" OR "automatic number plate recognition" '
    'OR "license plate recognition" OR "number plate recognition" OR ALPR OR ANPR) '
    'AND TS=("Internet of Things" OR IoT OR "wireless sensor network" OR "edge computing")'
)

# --- ScienceDirect: field title dan qs masing-masing maks 250 karakter.
#     API ini tidak bisa merepresentasikan semua kelompok kueri dalam satu pencarian.
#     Periksa hasil dan catat keterbatasan field dalam metode.
SCIENCEDIRECT = [
    {
        "title": '"smart parking" OR "intelligent parking" OR "parking management"',
        "qs": (
            '("license plate recognition" OR "number plate recognition" OR ALPR OR ANPR) '
            'AND ("Internet of Things" OR IoT OR "edge computing")'
        ),
    },
]
