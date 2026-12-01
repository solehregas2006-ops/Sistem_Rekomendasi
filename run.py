"""
run.py — Entry point Flask development server
"""
import os
from app import create_app, db
from app.services.cbf_service import get_cbf, reset_cbf
from app.services.cf_service  import get_cf, reset_cf

app = create_app(os.getenv("FLASK_ENV", "development"))


@app.cli.command("init-db")
def init_db_command():
    """Inisialisasi tabel database (tanpa import dataset)."""
    db.create_all()
    print("Tabel berhasil dibuat.")


@app.cli.command("rebuild-cbf")
def rebuild_cbf():
    """Rebuild model Content-Based Filtering."""
    from app.models.destination import Destination
    with app.app_context():
        dests = Destination.query.all()
        reset_cbf()
        get_cbf().fit(dests)
        print(f"CBF dibangun dari {len(dests)} destinasi.")


@app.context_processor
def inject_globals():
    """Injeksi variabel global ke semua template."""
    from flask_login import current_user
    return {
        "app_name": "Jelajah Jatim",
        "app_version": "1.0",
    }


# ── Startup: load ML models ───────────────────────────────────────────────────
with app.app_context():
    try:
        from app.models.destination import Destination
        from app.models.interaction import Rating

        dests = Destination.query.all()
        if dests:
            reset_cbf()
            get_cbf().fit(dests)
            print(f"[startup] CBF siap: {len(dests)} destinasi.")
        else:
            print("[startup] Belum ada destinasi — jalankan: python database/init_db.py")

        ratings = Rating.query.all()
        reset_cf()
        status = get_cf().fit(ratings)
        print(f"[startup] CF: {status['reason']}")

    except Exception as e:
        print(f"[startup] DB belum siap atau tabel belum ada: {e}")
        print("[startup] Jalankan: python database/init_db.py")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True, use_reloader=False)
