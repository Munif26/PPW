# PPW
Pencarian dan Penambangan Web

## Web crawling dan analisis PageRank

Aplikasi crawling tersedia secara terpisah dari aplikasi klasifikasi berita.
Jalankan perintah dari direktori repository, yaitu folder yang berisi README ini.
Jika terminal berada di folder induk `C:\Users\LENOVO\Downloads\PPW`, pindah
dulu ke folder repository:

```powershell
Set-Location .\PPW
```

Kemudian mulai aplikasi:

```bash
streamlit run tugas/pagerank_app.py
```

Untuk menjalankan pada server laboratorium agar dapat dijangkau melalui
jaringan server, gunakan:

```bash
streamlit run tugas/pagerank_app.py --server.address 0.0.0.0 --server.port 8501
```

Batasi akses port tersebut melalui firewall laboratorium atau reverse proxy
yang sesuai.

### Alur aplikasi

1. Masukkan URL awal berprotokol HTTP atau HTTPS dari website publik.
2. Crawler meminta `robots.txt` terlebih dahulu. Jika aturan melarang URL awal,
   proses dihentikan.
3. Halaman dikunjungi secara berurutan menggunakan *breadth-first search* (BFS).
   Tautan relatif diubah menjadi URL lengkap; fragmen `#...` dihapus agar URL
   yang sama tidak dihitung sebagai halaman berbeda.
4. Setiap halaman menjadi **vertex**. Setiap tautan dari halaman asal ke halaman
   tujuan menjadi **sisi berarah**. Hanya tautan pada hostname yang sama dengan
   URL awal yang dimasukkan ke graf.
5. Setelah crawling, PageRank dihitung untuk vertex graf. Hasil ditampilkan
   dari skor tertinggi ke terendah, dan dapat diunduh sebagai CSV.

### Cara membaca PageRank

PageRank memperkirakan kepentingan halaman dari tautan yang mengarah kepadanya.
Tautan dari halaman berskor tinggi memberi kontribusi lebih besar. Secara
ringkas, iterasi menggunakan rumus berikut:

```text
PR(v) = (1 - d) / N
        + d * (sum(PR(u) / out_degree(u) untuk setiap tautan u -> v) + D / N)
```

`N` adalah jumlah vertex, `d` adalah damping factor (`0.85`), dan `D` adalah
jumlah skor dari halaman yang tidak memiliki tautan keluar. Bagian `D / N`
mendistribusikan skor halaman tanpa tautan keluar secara merata. Iterasi berhenti
saat perubahan skor cukup kecil; jumlah seluruh skor mendekati `1`.

### Batas dan perlindungan crawler

- Maksimum **100 vertex/halaman** dan kedalaman maksimum **5**; nilai awal pada
  formulir adalah 30 halaman dan kedalaman 3.
- Ada jeda **1 detik** antarpermintaan, batas waktu koneksi, dan batas ukuran
  respons **2 MiB** per halaman.
- Pengalihan hanya diikuti jika tetap pada hostname awal. Alamat IP nonpublik,
  port nonstandar, dan kredensial dalam URL ditolak.
- Tautan yang dibatasi `robots.txt` tidak diambil. Halaman yang ditemukan tetapi
  tidak diambil karena batas crawl tetap dapat muncul sebagai vertex, sehingga
  jumlah vertex dapat lebih banyak daripada jumlah halaman berhasil di-crawl.
- Karena crawling dibatasi ke satu hostname, graf menunjukkan hubungan antar
  **halaman di dalam website tersebut**, bukan peringkat lintas domain.

## Menjalankan klasifikasi berita

Aplikasi Streamlit untuk mengklasifikasikan artikel Detik.com tersedia di
[`tugas/app.py`](./tugas/app.py). Jalankan dari direktori utama repository:

```bash
streamlit run tugas/app.py
```

Untuk deploy ke Streamlit Community Cloud, hubungkan repository ini dan pilih
`tugas/app.py` sebagai **Main file path**, lalu pilih Python **3.12** di
**Advanced settings**. Gensim 4.4.0 yang digunakan aplikasi belum dapat
dibangun pada Python 3.14. Dependensi aplikasi tercantum di
[`tugas/requirements.txt`](./tugas/requirements.txt), yaitu file requirements
yang berada di direktori yang sama dengan entry point aplikasi. Pastikan
kedua file model berikut ikut tersedia di repository pada folder `tugas/`:

- `model_skipgram_naive_bayes_skenario2.joblib`
- `model_skipgram_skenario2.model`

Masukkan URL artikel berawalan `https://` dari domain `detik.com` atau
subdomain-nya, lalu pilih **Analisis Berita**.

## Smart Parking ALPR: sitasi dan ko-sitasi

Dashboard bibliometrik tersedia sebagai halaman **Smart Parking & ALPR** dari
menu di samping. Korpus yang disertakan memuat 56 rekaman hasil pencarian
metadata tanpa abstrak dari hasil pencarian Scopus bertopik smart parking,
pengenalan pelat nomor (ALPR/ANPR), dan IoT. File mentah yang memuat abstrak
tetap lokal dan tidak dimasukkan ke repository publik.
Ekstraksi referensi menggunakan DOI dan metadata OpenAlex; ini bukan ekstraksi
teks dari PDF. Status pencocokan setiap paper tetap ditampilkan agar referensi
yang tidak ditemukan atau tidak tersedia tidak dianggap lengkap.

Hasil korpus yang disertakan: **51 dari 56** paper cocok dengan OpenAlex; 46
memiliki daftar referensi, 5 paper cocok tetapi referensinya kosong, 1 tidak
ditemukan, dan 4 tidak memiliki DOI. Dari referensi yang cocok, 718 dari 746
karya memiliki venue teridentifikasi. Jaringan saat ini memiliki 854 relasi
paper→referensi, 11.481 pasangan ko-sitasi karya, serta 7.348 pasangan
ko-sitasi di antara 454 venue. Venue dengan weighted degree tertinggi adalah
**IEEE Transactions on Intelligent Transportation Systems** (305; 14 paper
korpus mengutip venue ini). Hasil ini mencerminkan metadata yang berhasil
dicocokkan, bukan keseluruhan literatur topik.

Analisis menyimpan tiga bentuk hasil:

- `paper_citation.graphml`: graf berarah paper korpus → paper yang dirujuk.
- `co_citation.graphml`: graf tak berarah antarkarya yang dikutip bersama.
  Bobot edge adalah jumlah paper korpus yang mengutip pasangan karya tersebut.
- `journal_co_citation.graphml`: graf venue jurnal/prosiding; ranking tertinggi
  memakai **weighted degree** (jumlah bobot ko-sitasi yang terhubung ke venue).

CSV relasi, node, dan status artikel tersedia di folder
`Network Analiysis dari referensi/1_skrip_python/hasil_smart_parking/`.
Semua pratinjau graf dapat digeser, di-zoom, dan node-nya dapat diseret.

## Menjalankan kedua tugas dengan Docker

Jalankan perintah dari root repository (folder yang berisi `Dockerfile`):

```powershell
docker compose up --build -d
docker compose ps
```

Buka `http://localhost:9019`. Port `9019` adalah nilai awal pada konfigurasi
ini karena port tersebut belum muncul pada daftar teman yang diberikan;
pastikan nilainya sesuai port yang ditetapkan untuk akunmu. Untuk mengubahnya,
set `APP_PORT` sebelum menjalankan Compose, misalnya:

```powershell
$env:APP_PORT = "9020"
docker compose up --build -d
```

Kedua tugas tersedia dalam satu layanan/container dan satu port: **PageRank**
serta **Smart Parking & ALPR** dipilih dari menu sidebar. Data hasil analisis
disimpan di named volume Compose `smart-parking-results`.

Hentikan layanan dengan:

```powershell
docker compose down
```

Untuk menghapus juga volume hasil analisis, jalankan `docker compose down -v`.
Folder PDF, cache API, dan virtual environment tidak disalin ke Docker image.

Repository GitHub yang terkonfigurasi:
[Munif26/PPW](https://github.com/Munif26/PPW).
