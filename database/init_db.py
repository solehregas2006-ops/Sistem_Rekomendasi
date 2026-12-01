"""
database/init_db.py
-------------------
Inisialisasi database MySQL untuk Jelajah Jatim.

Cara pakai:
  python database/init_db.py [--reset]
  --reset : DROP semua tabel, buat ulang, dan import ulang.
"""
import sys
import os
# Fix Windows console encoding
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
import pandas as pd
import numpy as np
from pathlib import Path

# ── Path setup ────────────────────────────────────────────────────────────────
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

os.chdir(ROOT)

from app import create_app, db
from app.models.destination import Destination, Category
from app.models.user        import User

RESET = "--reset" in sys.argv


def main():
    app = create_app("development")

    with app.app_context():
        if RESET:
            print("⚠️  --reset: menghapus semua tabel...")
            db.drop_all()
            print("   Tabel dihapus.")

        # Buat tabel
        db.create_all()
        print("[OK] Tabel berhasil dibuat / sudah ada.")

        # ── Kategori awal ─────────────────────────────────────────────────────
        default_cats = [
            ("Alam",     "alam",     "mountain"),
            ("Pantai",   "pantai",   "waves"),
            ("Sejarah",  "sejarah",  "landmark"),
            ("Rekreasi", "rekreasi", "ticket"),
            ("Religi",   "religi",   "star"),
            ("Budaya",   "budaya",   "palette"),
        ]
        for nama, slug, icon in default_cats:
            if not Category.query.filter_by(slug=slug).first():
                db.session.add(Category(nama=nama, slug=slug, icon=icon))
        db.session.commit()
        print("[OK] Kategori awal tersedia.")

        # ── Akun admin ────────────────────────────────────────────────────────
        if not User.query.filter_by(username="admin").first():
            admin = User(
                username="admin",
                email="admin@jelajahjatim.local",
                nama_lengkap="Administrator",
                role="admin",
            )
            admin.set_password("Admin@123")
            db.session.add(admin)
            db.session.commit()
            print("[OK] Akun admin dibuat. Username: admin | Password: Admin@123")
        else:
            print("[INFO] Akun admin sudah ada.")

        # ── Import dataset ────────────────────────────────────────────────────
        csv_path = ROOT / "dataset_hasil" / "final" / "wisata_final.csv"
        if not csv_path.exists():
            print(f"[ERROR] Dataset tidak ditemukan: {csv_path}")
            sys.exit(1)

        df = pd.read_csv(csv_path, dtype={"id": int}, low_memory=False)
        print(f"\n[READ] Membaca dataset: {csv_path.name} ({len(df)} baris)")

        # Buat mapping kategori
        cat_map = {c.slug: c.id for c in Category.query.all()}

        imported = 0
        skipped  = 0
        errors   = 0

        for _, row in df.iterrows():
            dest_id = int(row["id"])
            if Destination.query.get(dest_id) is not None:
                skipped += 1
                continue

            def clean(val):
                if pd.isna(val) or val == "" or str(val).strip() == "":
                    return None
                return str(val).strip()

            def clean_float(val):
                try:
                    v = float(val)
                    return None if np.isnan(v) else v
                except (ValueError, TypeError):
                    return None

            def clean_int(val):
                try:
                    v = float(val)
                    return None if np.isnan(v) else int(v)
                except (ValueError, TypeError):
                    return None

            def clean_bool(val):
                if isinstance(val, bool): return val
                if str(val).lower() in ("true","1","yes"): return True
                return False

            kat_slug = clean(row.get("kategori_slug") or row.get("kategori"))

            try:
                d = Destination(
                    id                 = dest_id,
                    nama_wisata        = clean(row["nama_wisata"]),
                    provinsi           = clean(row.get("provinsi")) or "Jawa Timur",
                    kabupaten_kota     = clean(row["kabupaten_kota"]),
                    alamat             = clean(row.get("alamat")),
                    kategori_slug      = kat_slug,
                    category_id        = cat_map.get(kat_slug),
                    deskripsi          = clean(row.get("deskripsi")),
                    harga_tiket        = clean(row.get("harga_tiket")),
                    fasilitas          = clean(row.get("fasilitas")),
                    access_score       = clean_int(row.get("access_score")),
                    access_label       = clean(row.get("access_label")),
                    latitude           = clean_float(row.get("latitude")),
                    longitude          = clean_float(row.get("longitude")),
                    jam_operasional    = clean(row.get("jam_operasional")),
                    waktu_terbaik      = clean(row.get("waktu_terbaik")),
                    durasi_kunjungan   = clean(row.get("durasi_kunjungan")),
                    foto_url           = clean(row.get("foto_url")),
                    website_resmi      = clean(row.get("website_resmi")),
                    sumber_data        = clean(row.get("sumber_data")),
                    is_rating_verified = clean_bool(row.get("is_rating_verified", False)),
                    is_ulasan_verified = clean_bool(row.get("is_ulasan_verified", False)),
                    data_quality       = clean(row.get("data_quality")) or "estimasi_ai",
                    rating_asli        = clean_float(row.get("rating_asli")),
                    koordinat_status   = clean(row.get("koordinat_status")) or "estimasi_ai",
                )
                # Rating: hanya isi jika is_rating_verified dan bukan ID 29
                if dest_id != 29 and d.is_rating_verified:
                    d.rating = clean_float(row.get("rating"))
                elif dest_id != 29:
                    d.rating = clean_float(row.get("rating"))  # estimasi tetap disimpan
                else:
                    d.rating = None  # Puncak B29: tidak valid

                d.jumlah_ulasan = clean_int(row.get("jumlah_ulasan"))

                db.session.add(d)
                imported += 1

            except Exception as e:
                errors += 1
                print(f"  [WARN] Error baris ID {dest_id}: {e}")
                db.session.rollback()
                continue

        db.session.commit()

        print(f"\n[OK] Import selesai: {imported} ditambahkan, {skipped} dilewati, {errors} error.")

        from app.services.cbf_service import get_cbf, reset_cbf
        all_dests = Destination.query.all()
        reset_cbf()
        get_cbf().fit(all_dests)
        print(f"[OK] CBF dibangun dari {len(all_dests)} destinasi.")

        from app.services.cf_service import get_cf, reset_cf
        from app.models.interaction  import Rating as R
        ratings = R.query.all()
        reset_cf()
        status = get_cf().fit(ratings)
        print(f"[INFO] CF: {status['reason']}")

        print("\n" + "=" * 55)
        print("  Jelajah Jatim siap dijalankan!")
        print("  Jalankan: python run.py")
        print("  Buka: http://localhost:5000")
        print("=" * 55)


if __name__ == "__main__":
    main()
