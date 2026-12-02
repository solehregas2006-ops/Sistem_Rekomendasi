"""
api/index.py — Vercel Serverless Function entry point untuk Jelajah Jatim.

Vercel mencari Python functions di dalam folder api/. File ini mengimport
Flask app dari package app/ yang berada di root proyek (satu level di atas).

Path root proyek ditambahkan ke sys.path secara eksplisit agar semua module
(app/, config.py, dsb.) dapat diimport dari sini tanpa memindahkan file.
"""
import os
import sys
from pathlib import Path

# Root proyek = satu folder di atas api/
# Vercel mengeksekusi fungsi ini dari direktori root proyek,
# tapi sys.path tidak selalu mencakupnya — tambahkan secara eksplisit.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app

app = create_app(os.getenv("FLASK_ENV", "production"))
