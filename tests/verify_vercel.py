"""
verify_vercel.py — Verifikasi deployment Vercel sebelum push.
Jalankan: python tests/verify_vercel.py
"""
import os, json, pathlib, sys

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

# Simulasi kondisi Vercel: tanpa env vars DB
for k in ("DB_HOST", "DB_USER", "DB_PASSWORD", "DB_NAME", "DB_PORT"):
    os.environ.pop(k, None)
os.environ["FLASK_ENV"] = "production"
os.environ["SECRET_KEY"] = "test-key-xxxxxxxxxxxxxxxxxxxxxxxx"

passed, failed = [], []

def chk(label, cond, detail=""):
    (passed if cond else failed).append(label)
    print(f"  {'OK  ' if cond else 'FAIL'} {label} {detail}")


# ── 1. Import api/index.py ────────────────────────────────────────────────────
try:
    # Simulasi persis import Vercel: tambahkan api/ ke path
    api_dir = ROOT / "api"
    sys.path.insert(0, str(api_dir))
    import importlib.util
    spec = importlib.util.spec_from_file_location("api_index", ROOT / "api" / "index.py")
    mod  = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    app = mod.app
    n_routes = len(list(app.url_map.iter_rules()))
    chk("api/index.py import", True, f"({n_routes} routes)")
except Exception as e:
    import traceback; traceback.print_exc()
    chk("api/index.py import", False, str(e))
    sys.exit(1)

# ── 2. vercel.json format ─────────────────────────────────────────────────────
with open("vercel.json") as f:
    vj = json.load(f)
chk("vercel.json version=2",          vj.get("version") == 2)
chk("vercel.json functions key",       "functions" in vj)
chk("vercel.json points to api/",      "api/index.py" in vj.get("functions", {}))
chk("vercel.json no builds key",       "builds" not in vj)
chk("vercel.json rewrites present",    "rewrites" in vj)

# ── 3. public/static/ ada ────────────────────────────────────────────────────
critical = [
    "public/static/css/main.css",
    "public/static/js/main.js",
    "public/static/img/placeholder/default.svg",
    "public/static/img/avatars/avatar-penjelajah-alam.svg",
    "public/static/img/destinasi/kawah-ijen-banyuwangi.webp",
]
for c in critical:
    chk(f"file {c}", pathlib.Path(c).exists())
n_public = len(list(pathlib.Path("public").rglob("*")))
chk("public/ ≥100 files", n_public >= 100, f"({n_public})")

# ── 4. HTTP smoke test tanpa DB ───────────────────────────────────────────────
with app.test_client() as c:
    for path, expected in [
        ("/",             200),
        ("/katalog/",     200),
        ("/auth/login",   200),
        ("/tentang",      200),
        ("/rekomendasi/", 200),
        ("/auth/register",200),
    ]:
        r = c.get(path)
        chk(f"GET {path}", r.status_code == expected, f"(HTTP {r.status_code})")

# ── 5. Blueprint check ────────────────────────────────────────────────────────
bp_names = {bp.name for bp in app.blueprints.values()}
for expected_bp in ("main", "auth", "catalog", "rekomendasi", "user", "admin", "api"):
    chk(f"blueprint '{expected_bp}'", expected_bp in bp_names)

print(f"\n{'='*55}")
print(f"HASIL: {len(passed)} PASS, {len(failed)} FAIL")
if failed:
    print("Gagal:")
    for f in failed: print(f"  - {f}")
sys.exit(1 if failed else 0)
