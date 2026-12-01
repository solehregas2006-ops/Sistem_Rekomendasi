# Jelajah Jatim — Sistem Rekomendasi Wisata Jawa Timur

Proyek mata kuliah **Big Data** — website sistem rekomendasi destinasi wisata Jawa Timur menggunakan pendekatan **Hybrid Recommendation** (Content-Based Filtering + Collaborative Filtering).

---

## Fitur Utama

| Fitur | Keterangan |
|---|---|
| **Katalog Wisata** | 379 destinasi dari 38 kabupaten/kota Jawa Timur |
| **Pencarian & Filter** | Cari nama, filter kategori, kabupaten, harga, rating |
| **Content-Based Filtering** | TF-IDF + Cosine Similarity berdasarkan deskripsi, kategori, fasilitas |
| **Collaborative Filtering** | Item-based CF adaptif; aktif mulai 1 pengguna ber-rating |
| **Hybrid Recommendation** | Kombinasi bobot adaptif `S = α·CBF + (1−α)·CF` |
| **Google Maps** | Tombol buka lokasi di Google Maps pada setiap halaman detail |
| **Akun Pengguna** | Registrasi, login, favorit, rating, riwayat interaksi |
| **Pilihan Avatar** | 8 avatar persona wisata lokal (SVG, disimpan per akun) |
| **Dashboard Admin** | CRUD destinasi, kelola pengguna, status CF real-time, rebuild model |
| **Foto Destinasi** | 91 foto destinasi lokal (target ~190) |

---

## Teknologi

- **Backend** — Python 3.13 · Flask 3.x · Flask-Login · Flask-SQLAlchemy
- **Database** — MySQL 8 / MariaDB 10.4
- **ML / Rekomendasi** — Scikit-learn (TF-IDF) · NumPy · Pandas
- **Frontend** — Tailwind CSS (CDN) · Alpine.js · Leaflet.js · Chart.js
- **ORM** — SQLAlchemy 2.x · PyMySQL

---

## Struktur Folder

```
sitem_rekomendasi/
├── app/
│   ├── models/          # ORM: Destination, User, Rating, Favorite, …
│   ├── routes/          # Blueprint: main, auth, catalog, rekomendasi, user, admin, api
│   ├── services/        # cbf_service.py, cf_service.py, hybrid_service.py
│   ├── static/
│   │   ├── css/         # main.css
│   │   ├── js/          # main.js
│   │   └── img/
│   │       ├── avatars/ # 9 SVG avatar persona
│   │       ├── destinasi/ # foto destinasi .webp
│   │       └── placeholder/
│   └── templates/       # Jinja2: base, index, catalog, rekomendasi, user, admin
├── database/
│   ├── schema.sql       # DDL database
│   ├── init_db.py       # Inisialisasi + import dataset ke MySQL
│   └── restore_photos.py
├── tests/               # Unit test & end-to-end test
├── config.py            # Konfigurasi Flask (dev / prod)
├── run.py               # Entry point dev server
└── requirements.txt
```

---

## Cara Menjalankan

### 1. Prasyarat

- Python 3.11+
- MySQL 8.0 atau MariaDB 10.4+
- Git

### 2. Clone & install dependensi

```bash
git clone https://github.com/solehregas2006-ops/Sistem_Rekomendasi.git
cd Sistem_Rekomendasi
pip install -r requirements.txt
```

### 3. Konfigurasi database

Buat file `.env` di root proyek:

```env
FLASK_ENV=development
SECRET_KEY=ganti-dengan-secret-key-yang-kuat

DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=password_anda
DB_NAME=jelajah_jatim
```

Buat database kosong di MySQL:

```sql
CREATE DATABASE jelajah_jatim CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### 4. Inisialisasi database & import dataset

```bash
python database/init_db.py
```

Script ini membuat semua tabel, mengisi kategori awal, membuat akun admin, dan mengimpor dataset wisata.

**Akun admin default:** `admin` / `Admin@123` — **segera ganti password setelah login pertama.**

### 5. Jalankan server

```bash
python run.py
```

Buka browser: [http://localhost:5000](http://localhost:5000)

---

## Algoritma Rekomendasi

### Content-Based Filtering (CBF)

Menggunakan TF-IDF pada gabungan teks (kategori × 3 bobot, deskripsi, fasilitas, kabupaten) + normalisasi fitur numerik (rating, access_score). Similarity dihitung dengan Cosine Similarity.

### Collaborative Filtering (CF)

Item-based CF dengan deviasi dari rating netral (3). Ambang adaptif:
- `MIN_USERS = 1`, `MIN_RATINGS = 4` — CF mulai aktif dari data kecil
- Co-rater minimum: 1 (saat < 3 pengguna), 2 (saat ≥ 3 pengguna)
- Rating 1–2 = sinyal negatif, 3 = netral, 4–5 = sinyal positif

### Hybrid

```
S_hybrid = cbf_weight × S_CBF + cf_weight × S_CF
```

Bobot CF tumbuh seiring bertambahnya data pengguna dan rating (skala maturity: 10 user / 40 rating). Jika CF belum mencukupi, sistem otomatis fallback ke CBF.

---

## Dataset

- **379 destinasi** wisata di **38 kabupaten/kota** Jawa Timur
- 6 kategori: Alam, Pantai, Sejarah, Rekreasi, Religi, Budaya
- 51 rating terverifikasi dari Google Maps; sisanya estimasi (dilabeli `data_quality`)
- Dataset tidak disertakan di repositori karena ukuran dan privasi data

---

## Pengujian

```bash
# Unit test dataset & rekomendasi
python -m pytest tests/test_dataset.py tests/test_recommendation.py -v

# Pengujian integrasi revisi (CF, avatar, Google Maps)
python tests/test_revisi.py

# Pengujian end-to-end (login, avatar, admin)
python tests/test_e2e_revisi.py
```

---

## Keterbatasan

- Koordinat destinasi adalah estimasi — belum diverifikasi dengan GPS atau Places API
- 52 rating (ID 53–104) merupakan estimasi AI, bukan data terukur; diberi label `estimasi_ai`
- CF optimal saat ≥ 10 pengguna aktif ber-rating
- Dataset interaksi pengguna (untuk CF) perlu dikumpulkan secara aktif dari pengguna nyata

---

## Lisensi

Proyek ini dibuat untuk keperluan akademik mata kuliah Big Data.
