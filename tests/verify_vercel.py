"""verify_vercel.py — cek lokal sebelum push ke Vercel."""
import os, json, pathlib, sys

# Pastikan root proyek ada di sys.path
ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

for k in ("DB_HOST","DB_USER","DB_PASSWORD","DB_NAME","DB_PORT"):
    os.environ.pop(k, None)
os.environ["FLASK_ENV"] = "production"
os.environ["SECRET_KEY"] = "test-key-xxxxxxxxxxxxxxxxxxxxxxxx"

passed = []
failed = []

def chk(label, cond, detail=""):
    if cond:
        passed.append(label)
        print(f"  OK   {label} {detail}")
    else:
        failed.append(label)
        print(f"  FAIL {label} {detail}")

# 1. index.py import
try:
    from index import app
    n = len(list(app.url_map.iter_rules()))
    chk("index.py import", True, f"({n} routes)")
except Exception as e:
    chk("index.py import", False, str(e))
    sys.exit(1)

# 2. vercel.json format
with open("vercel.json") as f:
    vj = json.load(f)
chk("vercel.json no builds key", "builds" not in vj)
chk("vercel.json no routes key", "routes" not in vj)
chk("vercel.json has functions", "functions" in vj)
chk("vercel.json version=2", vj.get("version") == 2)

# 3. public/ structure
critical = [
    "public/static/css/main.css",
    "public/static/js/main.js",
    "public/static/img/placeholder/default.svg",
    "public/static/img/avatars/avatar-penjelajah-alam.svg",
    "public/static/img/destinasi/kawah-ijen-banyuwangi.webp",
    "public/static/img/destinasi/gunung-bromo.webp",
]
for c in critical:
    chk(f"file {c}", pathlib.Path(c).exists())

total_files = len(list(pathlib.Path("public").rglob("*")))
chk("public/ has 100+ files", total_files >= 100, f"(total: {total_files})")

# 4. HTTP test tanpa DB
with app.test_client() as c:
    for path in ["/", "/katalog/", "/auth/login", "/tentang", "/rekomendasi/"]:
        r = c.get(path)
        chk(f"GET {path}", r.status_code == 200, f"(HTTP {r.status_code})")

print(f"\n{'='*50}")
print(f"HASIL: {len(passed)} PASS, {len(failed)} FAIL")
if failed:
    print("GAGAL:")
    for f in failed:
        print(f"  - {f}")
sys.exit(1 if failed else 0)
