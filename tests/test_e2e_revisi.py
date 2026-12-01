"""
test_e2e_revisi.py — Uji end-to-end via Flask test client:
login, pilih avatar, logout, login ulang (persistence), dashboard admin (status CF),
tombol kembali, dan tautan Google Maps di halaman detail.
"""
import sys, io, re
from pathlib import Path

if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app, db
from app.models.user import User

passed, failed = [], []
def check(name, cond, detail=""):
    (passed if cond else failed).append(name)
    print(f"  [{'PASS' if cond else 'FAIL'}] {name} {detail}")

app = create_app("development")
app.config["WTF_CSRF_ENABLED"] = False  # test client; validasi CSRF tetap diuji produksi

with app.app_context():
    # Siapkan 2 akun uji (jika belum)
    def ensure_user(uname, email, pw="Passw0rd!"):
        u = User.query.filter_by(username=uname).first()
        if not u:
            u = User(username=uname, email=email, nama_lengkap="Uji " + uname)
            u.set_password(pw)
            db.session.add(u); db.session.commit()
        elif not u.check_password(pw):
            u.set_password(pw); db.session.commit()
        return u
    ensure_user("uji_e2e_a", "uji_a@ex.test")
    ensure_user("uji_e2e_b", "uji_b@ex.test")
    # Pastikan admin ada
    admin = User.query.filter_by(username="admin").first()
    if not admin:
        admin = User(username="admin", email="admin@j.local", nama_lengkap="Admin", role="admin")
        admin.set_password("Admin@123")
        db.session.add(admin); db.session.commit()

client = app.test_client()

print("\n[A] Login uji_e2e_a")
r = client.post("/auth/login", data={"identifier": "uji_e2e_a", "password": "Passw0rd!"}, follow_redirects=True)
check("Login sukses", r.status_code == 200 and b"uji_e2e_a" in r.data or b"Uji uji_e2e_a" in r.data)

print("\n[B] Pilih avatar petualang")
r = client.post("/profil/edit", data={
    "avatar_choice": "avatar-petualang.svg",
    "nama_lengkap": "Uji uji_e2e_a",
}, follow_redirects=True)
check("Simpan avatar petualang", r.status_code == 200 and b"Profil berhasil diperbarui" in r.data)
r = client.get("/profil/")
body = r.data.decode()
check("Halaman profil memuat avatar petualang", "avatar-petualang.svg" in body, "")
r = client.get("/profil/edit")
check("Edit profil menandai avatar terpilih", 'value="avatar-petualang.svg"' in r.data.decode()
      and 'checked' in r.data.decode())

print("\n[C] Logout lalu login ulang — avatar tetap")
r = client.get("/auth/logout", follow_redirects=True)
check("Logout", r.status_code == 200)
r = client.post("/auth/login", data={"identifier": "uji_e2e_a", "password": "Passw0rd!"}, follow_redirects=True)
check("Login ulang sukses", r.status_code == 200)
r = client.get("/profil/")
check("Avatar bertahan setelah logout+login", "avatar-petualang.svg" in r.data.decode())

print("\n[D] Akun kedua — avatar berbeda")
client.get("/auth/logout")
client.post("/auth/login", data={"identifier": "uji_e2e_b", "password": "Passw0rd!"}, follow_redirects=True)
r = client.post("/profil/edit", data={
    "avatar_choice": "avatar-pecinta-pantai.svg",
    "nama_lengkap": "Uji uji_e2e_b",
}, follow_redirects=True)
r = client.get("/profil/")
check("Akun B memakai avatar pantai", "avatar-pecinta-pantai.svg" in r.data.decode())
check("Akun B TIDAK memakai avatar akun A", "avatar-petualang.svg" not in r.data.decode())
# kembali ke akun A verifikasi tidak berubah
client.get("/auth/logout")
client.post("/auth/login", data={"identifier": "uji_e2e_a", "password": "Passw0rd!"}, follow_redirects=True)
r = client.get("/profil/")
check("Avatar akun A tidak tertimpa akun B", "avatar-petualang.svg" in r.data.decode())

print("\n[E] Avatar default dapat dipilih kembali")
r = client.post("/profil/edit", data={
    "avatar_choice": "avatar-default.svg",
    "nama_lengkap": "Uji uji_e2e_a",
}, follow_redirects=True)
r = client.get("/profil/")
# default: profil menampilkan inisial (bukan img avatar)
check("Kembali ke avatar default berhasil", r.status_code == 200 and "avatar-default.svg" in r.data.decode())

print("\n[F] Dashboard admin — status CF jujur")
client.get("/auth/logout")
client.post("/auth/login", data={"identifier": "admin", "password": "Admin@123"}, follow_redirects=True)
r = client.get("/admin/")
body = r.data.decode()
check("Dashboard admin terbuka", r.status_code == 200)
check("Status CF tampil di dashboard", "CF" in body or "Collaborative" in body)
# cari teks status CF
m = re.search(r"(CF[^<]{0,160})", body)
print(f"    Cuplikan status: {m.group(1)[:140] if m else 'tidak ketemu'}")
check("Status CF menyebut tahap awal / aktif", ("tahap awal" in body) or ("aktif" in body))

print("\n[G] Tombol kembali & Google Maps di halaman")
r = client.get("/rekomendasi/berdasarkan-kategori?kategori=pantai")
body = r.data.decode()
check("By-category: tombol Kembali", "Kembali" in body and "data-back-fallback" in body)
r = client.get("/katalog/?kategori=sejarah")
body = r.data.decode()
check("Katalog+kategori: tombol Kembali", "Kembali" in body and "data-back-fallback" in body)
# Google maps di beberapa detail
ok_gmaps = 0
for did in (3, 22, 57, 111, 329):
    r = client.get(f"/katalog/{did}")
    if "google.com/maps/search" in r.data.decode():
        ok_gmaps += 1
check("5 contoh detail punya tautan gmaps", ok_gmaps == 5, f"({ok_gmaps}/5)")

print("\n[H] Bersihkan")
with app.app_context():
    for uname in ("uji_e2e_a", "uji_e2e_b"):
        u = User.query.filter_by(username=uname).first()
        if u: db.session.delete(u)
    db.session.commit()
    check("Akun uji dihapus", not User.query.filter_by(username="uji_e2e_a").first())

print("\n" + "=" * 60)
print(f"HASIL E2E: {len(passed)} PASS, {len(failed)} FAIL")
for f in failed: print(f"  - {f}")
print("=" * 60)
sys.exit(1 if failed else 0)
