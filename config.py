"""Flask configuration for Jelajah Jatim."""
import os
import ssl

from dotenv import load_dotenv
from sqlalchemy import URL


# Keep local .env support for development. Production values on Vercel are read
# from its environment and must be provided explicitly.
load_dotenv()


def _database_url(*, require_complete: bool) -> URL | None:
    """Build a SQLAlchemy URL without interpolating credentials into a string."""
    defaults = {} if require_complete else {
        "DB_HOST": "localhost",
        "DB_PORT": "3306",
        "DB_USER": "root",
        "DB_PASSWORD": "",
        "DB_NAME": "jelajah_jatim",
    }
    values = {name: os.getenv(name, defaults.get(name)) for name in (
        "DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME"
    )}
    required_names = tuple(name for name in values if name != "DB_PASSWORD")
    if any(values[name] is None or values[name] == "" for name in required_names):
        return None
    if require_complete and not values["DB_PASSWORD"]:
        return None

    try:
        port = int(values["DB_PORT"])
    except (TypeError, ValueError):
        return None

    return URL.create(
        drivername="mysql+pymysql",
        username=values["DB_USER"],
        password=values["DB_PASSWORD"],
        host=values["DB_HOST"],
        port=port,
        database=values["DB_NAME"],
        query={"charset": "utf8mb4"},
    )


def _production_ssl_context() -> ssl.SSLContext:
    """Require encrypted connections and verify the TiDB server identity."""
    ca_path = os.getenv("DB_SSL_CA")
    context = ssl.create_default_context(cafile=ca_path or None)
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def validate_production_config(config) -> None:
    """Reject production startup when required credentials are incomplete."""
    required = (
        "SECRET_KEY", "DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME"
    )
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise RuntimeError(
            "Production configuration is incomplete. Set environment variable(s): "
            + ", ".join(missing)
        )
    try:
        port = int(os.environ["DB_PORT"])
    except ValueError as exc:
        raise RuntimeError("DB_PORT must be an integer.") from exc
    if not 1 <= port <= 65535:
        raise RuntimeError("DB_PORT must be between 1 and 65535.")
    if config.get("SQLALCHEMY_DATABASE_URI") is None:
        raise RuntimeError("Could not construct the production database URL.")


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = True

    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_PORT = os.getenv("DB_PORT", "3306")
    DB_NAME = os.getenv("DB_NAME", "jelajah_jatim")
    SQLALCHEMY_DATABASE_URI = _database_url(require_complete=False)

    # Recommendation settings
    CBF_ALPHA = 0.6
    TOP_N_RECS = 10


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False
    SECRET_KEY = os.getenv("SECRET_KEY")
    DB_USER = os.getenv("DB_USER")
    DB_PASSWORD = os.getenv("DB_PASSWORD")
    DB_HOST = os.getenv("DB_HOST")
    DB_PORT = os.getenv("DB_PORT")
    DB_NAME = os.getenv("DB_NAME")
    SQLALCHEMY_DATABASE_URI = _database_url(require_complete=True)
    WTF_CSRF_ENABLED = True
    SQLALCHEMY_ENGINE_OPTIONS = {
        # Keep warm Vercel instances from reusing stale or multiplying connections.
        "pool_pre_ping": True,
        "pool_recycle": 300,
        "pool_size": 1,
        "max_overflow": 0,
        "pool_timeout": 10,
        "connect_args": {
            "connect_timeout": 10,
            "ssl": _production_ssl_context(),
        },
    }


config_map = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "default": DevelopmentConfig,
}
