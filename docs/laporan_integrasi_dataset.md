# Laporan implementasi integrasi dataset wisata

Tanggal: 2026-12-01. Integrasi dijalankan menggunakan `docs/manifest_integrasi_final.csv`.

## Hasil

- Backup database dibuat sebelum perubahan: `backups/jelajah_jatim_20261201_173828.sql` (125,996 bytes), mencakup skema dan isi ketujuh tabel; validasi struktur, INSERT, dan ukuran berhasil.
- 73 baris lama dipetakan ke ID lama dan diperbarui hanya pada nama, wilayah, alamat, kategori, rating katalog, jumlah ulasan, dan flag verifikasi/kualitas.
- 272 destinasi baru dan 3 kandidat ambigu dimasukkan memakai ID manifest. Kandidat ambigu tetap terpisah; ID legacy-nya juga dipertahankan.
- 28 destinasi lama yang tidak ditemukan tetap dipertahankan.
- Database akhir: 379 destinasi, 9 kategori.
- Rating invalid Candi Sawentar (`4.4/6`) dan Pantai Prigi (`4.3/4`) disimpan NULL. Ulasan Bukit Brukoh disimpan NULL.
- Semua 348 nama/baris Excel ditemukan pada ID tujuan manifest. Tidak ada ID ganda.
- Enam kategori lama tetap ada; kategori baru: Wisata Edukasi, Agrowisata, Wisata Petualangan.

## Validasi database

| Tabel/validasi | Hasil akhir |
|---|---:|
| destinations | 379; ID unik; rentang ID 1–379 |
| ID lama 1–104 | 104/104 ditemukan |
| categories | 9 |
| users | 3 (sama dengan sebelum integrasi) |
| ratings | 3 (sama dengan sebelum integrasi) |
| rating_history | 0 (sama dengan sebelum integrasi) |
| favorites | 1 (sama dengan sebelum integrasi) |
| user_interactions | 29 (sama dengan sebelum integrasi) |
| Foreign key tujuan→destinations orphan | 0 pada ratings, rating_history, favorites, user_interactions |
| Foreign key database | 9 |
| Rating katalog di luar 1–5 | 0 |
| Rating Excel invalid yang bernilai NULL | 2/2 |
| Ulasan kosong yang bernilai NULL | 1/1 |
| Fitur opsional yang tidak disediakan pada 275 destinasi baru | seluruhnya NULL |

Tiga kategori baru memperoleh slug unik `wisata-edukasi`, `agrowisata`, dan `wisata-petualangan`.

## Rekomendasi dan aplikasi

CBF sekarang memakai teks kategori, wilayah, deskripsi, dan fasilitas; nilai access score kosong tidak diisi dengan angka default. Rating katalog tetap terpisah dari CF. CF tetap berbasis rating pengguna dan saat ini belum aktif karena hanya ada 3 rating dari 1 pengguna, di bawah ambang minimal 20 rating/5 pengguna; rekomendasi tetap berjalan melalui CBF fallback.

Pemeriksaan aplikasi: beranda, katalog, filter kategori baru, pencarian, detail, rekomendasi, dashboard admin, daftar destinasi admin, form tambah/edit, daftar pengguna, dan evaluasi rekomendasi merender tanpa HTTP 500. Server development berjalan di `http://127.0.0.1:5000`.

## Catatan transaksi

Seluruh perubahan data kategori/destinasi dijalankan dalam satu transaksi dan skrip berhasil dijalankan ulang tanpa insert duplikat. Perluasan ENUM dilakukan dengan ALTER TABLE aditif sebelum transaksi data karena MariaDB melakukan implicit commit untuk DDL; backup tersedia untuk pemulihan skema/data.
