"""
app/__init__.py — Application Factory untuk Jelajah Jatim
"""
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect, generate_csrf
from config import config_map

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()
login_manager.login_view = "auth.login"
login_manager.login_message = "Silakan login terlebih dahulu."
login_manager.login_message_category = "warning"


def create_app(config_name: str = "default") -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    cfg = config_map.get(config_name, config_map["default"])
    app.config.from_object(cfg)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    # Templates use a consistent explicit hidden field across regular forms.
    @app.context_processor
    def inject_csrf_token():
        return {"csrf_token": generate_csrf}

    @app.context_processor
    def inject_navigation_categories():
        """Kategori navbar; tahan banting saat database belum siap
        (mis. environment Vercel belum dikonfigurasi) agar halaman
        tetap dirender dengan navbar tanpa kategori."""
        try:
            from app.models.destination import Category
            return {"nav_categories": Category.query.order_by(Category.nama).all()}
        except Exception:
            return {"nav_categories": []}

    # Import routes
    from app.routes.main    import main_bp
    from app.routes.auth    import auth_bp
    from app.routes.catalog import catalog_bp
    from app.routes.rekomendasi import rekomendasi_bp
    from app.routes.user    import user_bp
    from app.routes.admin   import admin_bp
    from app.routes.api     import api_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp,         url_prefix="/auth")
    app.register_blueprint(catalog_bp,      url_prefix="/katalog")
    app.register_blueprint(rekomendasi_bp,  url_prefix="/rekomendasi")
    app.register_blueprint(user_bp,         url_prefix="/profil")
    app.register_blueprint(admin_bp,        url_prefix="/admin")
    app.register_blueprint(api_bp,          url_prefix="/api")

    return app
