"""
restore_photos.py — Pemetaan dan pemasangan foto destinasi dari aset lokal.

AMAN:
- Tidak mengubah data apa pun selain kolom foto_url.
- Tidak menimpa foto_url yang sudah terisi.
- Hanya memasang foto yang file-nya benar-benar ada.
- Setiap pemetaan dicatat ke log untuk direview.
"""
import sys, os, re, csv
from pathlib import Path

if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import pymysql

ROOT   = Path(__file__).parent.parent
PHOTO_DIR = ROOT / "app" / "static" / "img" / "destinasi"
LOG_FILE   = ROOT / "backups" / "photo_install_log.csv"

def slugify(text: str) -> str:
    text = text.lower()
    # hapus isi kurung (mis. "Jawa Timur Park 2 (Batu Secret Zoo...)" → jawa timur park 2)
    text = re.sub(r"\(.*?\)", " ", text)
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")

def main():
    conn = pymysql.connect(host="localhost", user="root", password="", database="jelajah_jatim", charset="utf8mb4")
    cur = conn.cursor()

    # 1. Ambil semua destinasi
    cur.execute("SELECT id, nama_wisata, kabupaten_kota, kategori_slug, foto_url FROM destinations")
    dests = cur.fetchall()
    print(f"Destinasi di DB: {len(dests)}")

    # 2. Ambil semua file foto di folder
    photo_files = sorted(PHOTO_DIR.glob("*.webp"))
    print(f"File foto di folder: {len(photo_files)}")

    # 3. Status foto terpasang saat ini
    terpasang = [d for d in dests if d[4]]
    print(f"Foto terpasang sebelum pemulihan: {len(terpasang)}")

    # 4. Slug-kan destinasi (beberapa varian nama)
    dest_slugs = {}
    for d in dests:
        did, nama, kab, kat, foto = d
        s = slugify(nama)
        # varian: tanpa bagian "& xxx"
        s2 = slugify(nama.split("&")[0])
        dest_slugs[did] = {"nama": nama, "kab": kab, "kat": kat,
                           "foto": foto, "slugs": {s, s2}}

    # 5. Map file → destinasi
    installs = []
    unmatched = []
    for f in photo_files:
        fname = f.stem  # tanpa .webp
        # pisahkan kemungkinan suffix kabupaten: coba potong token terakhir
        # contoh: pantai-balekambang-malang, candi-penataran-blitar, keraton-sumenep
        candidates = [fname]
        parts = fname.rsplit("-", 1)
        if len(parts) == 2:
            candidates.append(parts[0])
        parts3 = fname.rsplit("-", 2)
        if len(parts3) == 3:
            candidates.append(parts3[0])

        matched_id = None
        for cand in candidates:
            cs = slugify(cand)
            for did, info in dest_slugs.items():
                if cs and (cs in info["slugs"] or
                           any(cs == s for s in info["slugs"])):
                    matched_id = did
                    break
            if matched_id:
                break
            # substring match: slug nama destinasi mengandung kandidat atau sebaliknya
            if len(cand) > 5:
                for did, info in dest_slugs.items():
                    if any(cs and (cs in s or s in cs) for s in info["slugs"]):
                        matched_id = did
                        break
                if matched_id:
                    break

        if matched_id is not None:
            # Pemetaan otomatis berhasil
            info = dest_slugs[matched_id]
            if info["foto"]:
                unmatched.append(f"{fname} (sudah terpasang: {info['nama']})")
            else:
                url = f"/static/img/destinasi/{f.name}"
                installs.append((matched_id, info["nama"], url, fname))
        else:
            # Pemetaan manual untuk nama khusus
            manual = {
                "gua-tabuhan-pacitan": 283,   # Goa Tabuhan, Kab. Pacitan
            }
            matched_id = manual.get(fname)
            if matched_id is None:
                unmatched.append(fname)
                continue
            info = dest_slugs[matched_id]
            if info["foto"]:
                unmatched.append(f"{fname} (sudah terpasang: {info['nama']})")
                continue
            url = f"/static/img/destinasi/{f.name}"
            installs.append((matched_id, info["nama"], url, fname))

    # 6. Review manual: tampilkan pemetaan
    print(f"\n=== PEMETAAN ({len(installs)}) ===")
    for did, nama, url, fname in installs:
        print(f"  ID {did:3d} | {nama[:50]:52s} | {fname}")

    print(f"\n=== TIDAK COCOK ({len(unmatched)}) ===")
    for u in unmatched:
        print(f"  {u}")

    # 7. Pasang
    if "--apply" in sys.argv:
        cur2 = conn.cursor()
        n = 0
        for did, nama, url, fname in installs:
            cur2.execute(
                "UPDATE destinations SET foto_url=%s WHERE id=%s AND (foto_url IS NULL OR foto_url='')",
                (url, did))
            n += cur2.rowcount
        conn.commit()
        print(f"\n[APPLY] {n} foto terpasang.")

        cur2.execute("SELECT COUNT(*) FROM destinations WHERE foto_url IS NOT NULL AND foto_url != ''")
        total = cur2.fetchone()[0]
        print(f"[APPLY] Total foto terpasang sekarang: {total}")
    else:
        print("\n[DRY-RUN] Tambahkan --apply untuk benar-benar memasang.")

    # 8. Log
    with open(LOG_FILE, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["id_destinasi", "nama_wisata", "foto_url", "file_sumber"])
        for row in installs:
            w.writerow(row)
    print(f"Log pemetaan: {LOG_FILE}")

    conn.close()

if __name__ == "__main__":
    main()
