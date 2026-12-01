"""Safely extend interaction capture without rebuilding existing tables.

Run from the project root with: python database/migrate_interaction_analytics.py
Existing rating, favorite, and interaction rows are never deleted or rewritten.
"""
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import inspect

from app import create_app, db
from app.models.interaction import UserInteraction


def main():
    app = create_app("development")
    # Fail promptly if the configured local database is unavailable.
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"connect_args": {"connect_timeout": 5}}
    with app.app_context():
        engine = db.engine
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        if "user_interactions" not in tables:
            raise RuntimeError("Tabel user_interactions tidak ditemukan; inisialisasi database terlebih dahulu.")
        if not {"users", "destinations"}.issubset(tables):
            raise RuntimeError("Tabel users atau destinations tidak ditemukan.")

        before_count = db.session.query(UserInteraction.id).count()
        # Close the ORM read transaction before DDL. MySQL metadata locks are
        # held until transaction end and would otherwise block ALTER TABLE.
        db.session.rollback()
        columns = {column["name"]: column
                   for column in inspector.get_columns("user_interactions")}
        if "destination_id" in columns and not columns["destination_id"]["nullable"]:
            destination_type = columns["destination_id"]["type"].compile(dialect=engine.dialect)
            with engine.begin() as connection:
                connection.exec_driver_sql(
                    "ALTER TABLE user_interactions "
                    f"MODIFY COLUMN destination_id {destination_type} NULL"
                )
        if "query" not in columns:
            with engine.begin() as connection:
                connection.exec_driver_sql(
                    "ALTER TABLE user_interactions ADD COLUMN query VARCHAR(255) NULL"
                )

        if "rating_history" not in tables:
            users_id_type = next(c["type"] for c in inspect(engine).get_columns("users") if c["name"] == "id")
            destination_id_type = next(c["type"] for c in inspect(engine).get_columns("destinations") if c["name"] == "id")
            users_id_sql = users_id_type.compile(dialect=engine.dialect)
            destination_id_sql = destination_id_type.compile(dialect=engine.dialect)
            # Match the actual parent key types (including UNSIGNED on older
            # schema.sql installs) so foreign keys remain valid everywhere.
            with engine.begin() as connection:
                connection.exec_driver_sql(f"""
                    CREATE TABLE rating_history (
                        id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                        user_id {users_id_sql} NOT NULL,
                        destination_id {destination_id_sql} NOT NULL,
                        rating DECIMAL(2,1) NOT NULL,
                        komentar TEXT NULL,
                        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        CONSTRAINT fk_rating_history_user FOREIGN KEY (user_id)
                            REFERENCES users(id) ON DELETE CASCADE,
                        CONSTRAINT fk_rating_history_dest FOREIGN KEY (destination_id)
                            REFERENCES destinations(id) ON DELETE CASCADE,
                        INDEX idx_rating_history_user_dest_time (user_id, destination_id, created_at)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """)
        after_count = db.session.query(UserInteraction.id).count()
        db.session.rollback()
        if before_count != after_count:
            raise RuntimeError("Jumlah interaksi berubah selama migrasi; periksa database sebelum melanjutkan.")
        print("Migrasi interaksi selesai.")
        print(f"Baris user_interactions dipertahankan: {after_count}")
        print("Kolom query dan event search tersedia; tabel rating_history tersedia.")


if __name__ == "__main__":
    main()
