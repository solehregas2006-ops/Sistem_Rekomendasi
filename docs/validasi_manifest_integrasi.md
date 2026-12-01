# Laporan validasi manifest integrasi

Manifest memakai ID lama untuk 73 pasangan A/B, ID baru untuk 272 destinasi D serta tiga kandidat C, dan mempertahankan 31 baris lama yang tidak dipasangkan. Kandidat C disimpan terpisah sesuai instruksi pemilik; tidak ada auto-merge.

## Validasi

- 348 baris Excel tercakup sekali (sheet row 2?349).
- 104 ID lama (1?104) tercakup dan dipertahankan.
- Total baris manifest: 379 (348 sumber Excel + 31 preservasi legacy).
- Seluruh 379 `destination_id` unik; tidak ada duplikasi.
- ID baru untuk 275 baris workbook yang tidak dipetakan ke A/B berada di atas 104.
- Tiga kandidat C memiliki ID baru masing-masing dan ID lama tetap terpisah.
- 2 rating invalid ditandai pending verifikasi: Candi Sawentar `4.4/6`, Pantai Prigi `4.3/4`.
- 1 ulasan kosong ditandai `MISSING`: Bukit Brukoh.
- Semua 348 baris memiliki slug kategori target.

## Estimasi katalog

Dengan tiga kandidat C ditambahkan terpisah, total yang diharapkan adalah **379 destinasi**. Ini estimasi manifest sebelum import.
