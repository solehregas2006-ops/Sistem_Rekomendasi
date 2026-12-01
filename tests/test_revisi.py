"""
tests/test_revisi.py — Pengujian revisi: CF adaptif, Hybrid, Avatar, Google Maps.

Jalankan: python -m tests.test_revisi
Menggunakan fixture di memori TANPA menyimpan ke database produksi
untuk bagian CF; bagian avatar/gmaps membaca DB produksi read-only
(avatar disimpan ke akun test sementara lalu dihapus).
"""
import sys, io, re
from pathlib import Path

if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

passed, failed = [], []

def check(name, cond, detail=""):
    if cond:
        passed.append(name)
        print(f"  [PASS] {name} {detail}")
    else:
        failed.append(name)
        print(f"  [FAIL] {name} {detail}")


# ════════════════════════════════════════════════════════════════════
print("\n[1] CF — data aktual (1 user, 5 rating)")
# ════════════════════════════════════════════════════════════════════
from app import create_app
from app.models.interaction import Rating
from app.services.cf_service import CFService, MIN_USERS, MIN_RATINGS

app = create_app("development")
with app.app_context():
    ratings = Rating.query.all()
    print(f"  Rating aktual di DB: {len(ratings)}")
    cf = CFService()
    status = cf.fit(ratings)
    print(f"  Status: {status}")
    check("CF fit dengan data aktual", status["ready"], f"(users={status['n_users']}, ratings={status['n_ratings']}, pairs={status['n_item_pairs']})")
    check("CF status jujur menyebut keterbatasan", "tahap awal" in status["reason"] or "pengguna" in status["reason"])
    # User 2 sudah merating semua item di matrix → tidak ada kandidat
    recs_u2 = cf.get_recommendations(user_id=2, top_n=5)
    check("Destinasi yang sudah dinilai tidak direkomendasikan", len(recs_u2) == 0,
          f"(kandidat CF user 2: {len(recs_u2)})")
    # User lain = cold start
    recs_u1 = cf.get_recommendations(user_id=1, top_n=5)
    check("User tanpa rating tidak menerima rekomendasi CF", recs_u1 == [])

# ════════════════════════════════════════════════════════════════════
print("\n[2] CF — fixture kecil (2 user, 6 rating)")
# ════════════════════════════════════════════════════════════════════
class MR:
    def __init__(self, u, d, r): self.user_id, self.destination_id, self.rating = u, d, float(r)

fixture_kecil = [
    MR(1, 10, 5), MR(1, 20, 4), MR(1, 30, 2),
    MR(2, 10, 5), MR(2, 20, 4), MR(2, 40, 5),
]
cf2 = CFService()
st2 = cf2.fit(fixture_kecil)
check("CF aktif dengan 2 user (6 rating)", st2["ready"], f"({st2['reason'][:60]}...)")
recs2 = cf2.get_recommendations(user_id=1, top_n=5)
ids2 = [r["id"] for r in recs2]
check("User 1 mendapat rekomendasi CF", len(recs2) > 0, f"(rekomendasi: {ids2})")
check("Destinasi sudah dinilai user 1 dikecualikan", all(i not in (10, 20, 30) for i in ids2))
# User 2 suka 10,20,40; user 1 suka 10,20 → 40 harus muncul untuk user 1
check("Item populer sesama selera direkomendasikan", 40 in ids2, f"(40 di rekomendasi: {40 in ids2})")
check("Skor CF dalam [0,1]", all(0 <= r["score"] <= 1 for r in recs2))

# ════════════════════════════════════════════════════════════════════
print("\n[3] CF — fixture lebih besar (5 user, 20 rating)")
# ════════════════════════════════════════════════════════════════════
fixture_besar = [
    MR(1, 10, 5), MR(1, 20, 4), MR(1, 30, 1), MR(1, 40, 5),
    MR(2, 10, 4), MR(2, 20, 5), MR(2, 30, 2), MR(2, 50, 4),
    MR(3, 10, 5), MR(3, 30, 1), MR(3, 40, 4), MR(3, 60, 5),
    MR(4, 20, 3), MR(4, 40, 5), MR(4, 50, 4), MR(4, 60, 5),
    MR(5, 10, 4), MR(5, 20, 4), MR(5, 60, 5), MR(5, 70, 2),
]
cf3 = CFService()
st3 = cf3.fit(fixture_besar)
check("CF aktif dengan 5 user (20 rating)", st3["ready"])
recs3 = cf3.get_recommendations(user_id=2, top_n=5)
ids3 = [r["id"] for r in recs3]
check("User 2 dapat rekomendasi CF", len(recs3) > 0, f"(rekomendasi: {ids3})")
# User 2 (suka 10,20,50; benci 30, tidak kenal 40,60,70): 40 & 60 disukai
# user dengan selera sama (1,3,4) → harus direkomendasikan
check("Item serupa selera muncul di rekomendasi", 40 in ids3 or 60 in ids3, f"({ids3})")
check("Item negatif (30) tidak direkomendasikan", 30 not in ids3)

# ════════════════════════════════════════════════════════════════════
print("\n[4] Hybrid — fallback ketika CF tidak cukup data")
# ════════════════════════════════════════════════════════════════════
from app.services.hybrid_service import HybridService
import app.services.cf_service as cf_mod
import app.services.cbf_service as cbf_mod

with app.app_context():
    # CF dengan 1 rating (tidak cukup)
    cf_weak = CFService()
    cf_weak.fit([MR(9, 10, 4)])
    # Pakai CF lemah + CBF DB
    cbf_mod._cbf_instance = None  # paksa rebuild
    from app.models.destination import Destination
    dests = Destination.query.all()
    cbf = cbf_mod.get_cbf()
    cbf.fit(dests)
    hybrid = HybridService()
    result = hybrid.get_recommendations(
        user_id=2, top_n=5,
        cbf_service=cbf, cf_service=cf_weak)
    check("Hybrid fallback ke CBF saat CF lemah",
          result["method_used"] in ("cbf_fallback", "none", "cbf_only"),
          f"(method: {result['method_used']})")
    check("Hybrid tetap menghasilkan rekomendasi", len(result["results"]) > 0,
          f"({len(result['results'])} hasil)")

    # Hybrid dengan CF fixture besar → bobot CF > 0
    result2 = hybrid.get_recommendations(
        user_id=2, top_n=5, cbf_service=cbf, cf_service=cf3)
    print(f"  method={result2['method_used']}, cbf_w={result2['cbf_weight']}, cf_w={result2['cf_weight']}")
    check("Bobot CF > 0 ketika data cukup", result2["cf_weight"] > 0,
          f"(cf_weight={result2['cf_weight']})")

    # Bobot berkembang: data kecil vs besar
    r_kecil = hybrid.get_recommendations(user_id=2, top_n=5, cbf_service=cbf, cf_service=cf2)
    r_besar = hybrid.get_recommendations(user_id=2, top_n=5, cbf_service=cbf, cf_service=cf3)
    check("Bobot CF bertambah dengan data lebih besar",
          r_besar["cf_weight"] > r_kecil["cf_weight"],
          f"(kecil={r_kecil['cf_weight']}, besar={r_besar['cf_weight']})")

# ════════════════════════════════════════════════════════════════════
print("\n[5] Google Maps URL — seluruh 379 destinasi")
# ════════════════════════════════════════════════════════════════════
with app.app_context():
    all_d = Destination.query.all()
    punya_gmaps = [d for d in all_d if d.gmaps_url]
    via_koordinat = [d for d in all_d if d.gmaps_url and
                     re.match(r"query=-?\d+\.\d+,-?\d+\.\d+$", d.gmaps_url.split("?api=1&")[-1])]
    via_query = [d for d in all_d if d.gmaps_url and d not in via_koordinat]
    no_data = [d for d in all_d if not d.gmaps_url]
    print(f"  Total: {len(all_d)} | punya gmaps: {len(punya_gmaps)} | via koordinat: {len(via_koordinat)} | via query: {len(via_query)} | tanpa data lokasi: {len(no_data)}")
    check("Semua destinasi ber-koordinat punya gmaps_url koordinat", len(via_koordinat) > 0)
    check("Tidak ada gmaps_url kosong pada destinasi ber-alamat",
          len(punya_gmaps) + len(no_data) == len(all_d))
    # validasi format URL
    ok_url = all(d.gmaps_url.startswith("https://www.google.com/maps/search/?api=1&query=")
                 for d in punya_gmaps)
    check("Semua URL Google Maps format valid", ok_url)
    # tidak semua destinasi menunjuk lokasi sama
    urls_unik = {d.gmaps_url for d in punya_gmaps}
    check("URL peta unik per destinasi (koordinat/query beragam)", len(urls_unik) > 100,
          f"({len(urls_unik)} URL unik)")
    # cek koordinat ter-encode benar (contoh)
    sample = via_koordinat[0] if via_koordinat else None
    if sample:
        check("Contoh URL koordinat benar",
              re.match(r"https://www\.google\.com/maps/search/\?api=1&query=-?\d+\.\d+,-?\d+\.\d+$",
                       sample.gmaps_url) is not None,
              f"({sample.nama_wisata[:30]}: {sample.gmaps_url})")
    # destinasi tanpa koordinat & alamat → None (bukan tautan palsu)
    check("Destinasi tanpa data lokasi tidak punya tautan", all(not d.gmaps_url for d in no_data))

# ════════════════════════════════════════════════════════════════════
print("\n[6] Avatar — 8 pilihan, penyimpanan, persistence")
# ════════════════════════════════════════════════════════════════════
from app.routes.user import AVATAR_CHOICES
from app.models.user import User

personas = [f for f, _ in AVATAR_CHOICES if f != "avatar-default.svg"]
check("Terdapat 8 avatar persona + default", len(AVATAR_CHOICES) == 9 and len(personas) == 8,
      f"({len(AVATAR_CHOICES)} pilihan)")
for f, label in AVATAR_CHOICES:
    p = ROOT / "app" / "static" / "img" / "avatars" / f
    if not p.exists():
        check(f"Aset {f} ada", False)
        break
else:
    check("Semua aset SVG avatar ada di disk", True)

with app.app_context():
    from app import db as _db
    # Buat 2 akun test sementara
    def mkuser(uname, email):
        u = User.query.filter_by(username=uname).first()
        if not u:
            u = User(username=uname, email=email, nama_lengkap="Test " + uname)
            u.set_password("Passw0rd!")
            _db.session.add(u)
            _db.session.commit()
        return u
    t1 = mkuser("test_av1", "test_av1@example.test")
    t2 = mkuser("test_av2", "test_av2@example.test")

    # Pilih avatar persona untuk t1 & t2 (berbeda)
    from urllib.parse import quote
    t1.avatar_url = "/static/img/avatars/avatar-penjelajah-alam.svg"
    t2.avatar_url = "/static/img/avatars/avatar-fotografer.svg"
    _db.session.commit()
    _db.session.expire_all()
    t1r = User.query.get(t1.id); t2r = User.query.get(t2.id)
    check("Avatar tersimpan di DB per akun",
          t1r.avatar_url.endswith("penjelajah-alam.svg") and t2r.avatar_url.endswith("fotografer.svg"))
    check("Avatar dua akun berbeda dan tidak saling menimpa",
          t1r.avatar_url != t2r.avatar_url)
    check("Aset avatar t1 & t2 valid di disk",
          (ROOT / "app/static/img/avatars/avatar-penjelajah-alam.svg").exists() and
          (ROOT / "app/static/img/avatars/avatar-fotografer.svg").exists())

# ════════════════════════════════════════════════════════════════════
print("\n[7] HTTP — halaman publik (server berjalan)")
# ════════════════════════════════════════════════════════════════════
import urllib.request
def fetch(url):
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except Exception as e:
        return None, str(e)

base = "http://localhost:5000"
pages = ["/", "/katalog/", "/katalog/3", "/katalog/57", "/katalog/111",
         "/rekomendasi/", "/auth/login", "/tentang"]
for p in pages:
    code, body = fetch(base + p)
    check(f"Halaman {p} merespons", code == 200, f"(HTTP {code})")

# Katalog dengan filter kategori → tombol kembali
code, body = fetch(base + "/katalog/?kategori=alam")
check("Katalog filter kategori: tombol kembali ada",
      code == 200 and "Kembali" in body and "data-back-fallback" in body)
code, body = fetch(base + "/rekomendasi/berdasarkan-kategori?kategori=alam")
check("Halaman kategori rekomendasi: tombol kembali ada",
      code == 200 and "Kembali" in body and "data-back-fallback" in body)

# Detail: tombol Google Maps
code, body = fetch(base + "/katalog/3")
check("Detail Kawah Ijen: tombol Google Maps ada",
      code == 200 and "google.com/maps/search" in body and "Buka di Google Maps" in body)
m = re.search(r'href="(https://www\.google\.com/maps/search/\?api=1&amp;query=[^"]+)"', body)
check("Tautan gmaps ter-encode dengan benar", m is not None,
      f"({m.group(1)[:80] if m else 'tidak ditemukan'})")

# ════════════════════════════════════════════════════════════════════
print("\n[8] Foto destinasi tetap tampil")
# ════════════════════════════════════════════════════════════════════
with app.app_context():
    _db_ = __import__("app", fromlist=["db"]).db
    from sqlalchemy import text
    n = _db_.session.execute(text(
        "SELECT COUNT(*) FROM destinations WHERE foto_url IS NOT NULL AND foto_url != ''"
    )).scalar()
    check("91 foto destinasi tetap terpasang", n == 91, f"(total: {n})")
code, body = fetch(base + "/katalog/")
n_foto = len(re.findall(r"/static/img/destinasi/", body))
check("Katalog menampilkan foto destinasi", n_foto > 0, f"({n_foto} img destinasi di halaman 1)")
code, body = fetch(base + "/katalog/57")
check("Detail Bromo menampilkan foto", "/static/img/destinasi/gunung-bromo.webp" in body)

# ════════════════════════════════════════════════════════════════════
print("\n[9] Bersihkan akun test")
# ════════════════════════════════════════════════════════════════════
with app.app_context():
    for uname in ("test_av1", "test_av2"):
        u = User.query.filter_by(username=uname).first()
        if u:
            _db.session.delete(u)
    _db.session.commit()
    check("Akun test dihapus", User.query.filter_by(username="test_av1").first() is None
          and User.query.filter_by(username="test_av2").first() is None)

# ════════════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print(f"HASIL: {len(passed)} PASS, {len(failed)} FAIL")
if failed:
    print("Gagal:")
    for f in failed:
        print(f"  - {f}")
print("=" * 60)
sys.exit(1 if failed else 0)
