"""
index.py — Vercel entrypoint untuk Jelajah Jatim.

Vercel mengenali file ini secara otomatis dan mencari objek `app` di sini.
Hanya memanggil create_app() dari app/__init__.py — tidak ada duplikasi logika.

Perbedaan dengan run.py:
- Tidak ada blok startup ML (get_cbf().fit / get_cf().fit)
  karena Vercel serverless tidak mempertahankan state antar invocation.
  Model akan di-load secara lazy saat pertama kali dibutuhkan (get_cbf / get_cf
  sudah menggunakan pola lazy initialization).
- Tidak ada perintah CLI (flask commands) — hanya objek app yang diekspos.
- run.py tetap tidak diubah dan tetap dipakai untuk pengembangan lokal.
"""
import os
from app import create_app

app = create_app(os.getenv("FLASK_ENV", "production"))
