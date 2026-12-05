"""Additive, rerunnable schema migration for interaction analytics.

Run explicitly from the project root with the production/TiDB environment set:
    python database/migrate_interaction_analytics.py

The migration never drops tables/columns or writes application data. MySQL/TiDB
DDL can commit independently, so every operation is guarded by schema inspection
and can be safely retried if a later additive step fails.
"""
from pathlib import Path
import re
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import BigInteger, DateTime, Numeric, String, Text, inspect, text

from app import create_app, db


REQUIRED_PARENT_TABLES = {"users", "destinations"}
PROTECTED_TABLES = ("users", "ratings", "favorites", "user_interactions", "rating_history")
HISTORY_COLUMNS = {"id", "user_id", "destination_id", "rating", "komentar", "created_at"}
HISTORY_INDEX_NAME = "idx_rating_history_user_dest_time"
HISTORY_INDEX_COLUMNS = ["user_id", "destination_id", "created_at"]
HISTORY_FOREIGN_KEYS = (
    ("fk_rating_history_user", "user_id", "users"),
    ("fk_rating_history_dest", "destination_id", "destinations"),
)
INTERACTION_FOREIGN_KEYS = (
    ("fk_inter_user", "user_id", "users"),
    ("fk_inter_dest", "destination_id", "destinations"),
)


def _column_type(engine, table: str, column: str):
    columns = {item["name"]: item for item in inspect(engine).get_columns(table)}
    if column not in columns:
        raise RuntimeError(f"Kolom {table}.{column} tidak ditemukan.")
    return columns[column]


def _compiled_type(engine, column_info) -> str:
    return column_info["type"].compile(dialect=engine.dialect)


def _protected_counts(engine, tables: set[str]) -> dict[str, int]:
    counts = {}
    with engine.connect() as connection:
        for table in PROTECTED_TABLES:
            if table not in tables:
                counts[table] = 0
                continue
            counts[table] = connection.execute(
                text(f"SELECT COUNT(*) FROM `{table}`")
            ).scalar_one()
    return counts


def _require_tidb_foreign_key_support(engine) -> None:
    with engine.connect() as connection:
        version = connection.exec_driver_sql("SELECT VERSION()").scalar_one()
    if "tidb" not in version.lower():
        return
    match = re.search(r"tidb-v?(\d+)\.(\d+)\.(\d+)", version, re.IGNORECASE)
    if not match:
        raise RuntimeError("Versi TiDB tidak dapat diverifikasi; migrasi foreign key dibatalkan.")
    tidb_version = tuple(int(part) for part in match.groups())
    if tidb_version < (6, 6, 0):
        raise RuntimeError(
            "Foreign key TiDB memerlukan TiDB 6.6.0 atau lebih baru; "
            "migrasi berhenti tanpa perubahan."
        )


def _make_nullable(engine, column_info) -> None:
    """Relax nullability without changing the reflected column type/default/comment."""
    if column_info["nullable"]:
        return
    if column_info.get("computed") or column_info.get("identity") or column_info.get("autoincrement"):
        raise RuntimeError(
            "destination_id memiliki atribut terhitung/identity/autoincrement; "
            "migrasi berhenti agar definisi kolom tidak berubah di luar nullability."
        )

    definition = _compiled_type(engine, column_info) + " NULL"
    default = column_info.get("default")
    if default is not None:
        definition += f" DEFAULT {default}"
    comment = column_info.get("comment")
    if comment is not None:
        definition += " COMMENT '" + str(comment).replace("'", "''") + "'"

    # MySQL/TiDB MODIFY COLUMN needs the full type declaration. The reflected
    # type is retained; only NOT NULL is relaxed to match UserInteraction.
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE `user_interactions` "
            f"MODIFY COLUMN `destination_id` {definition}"
        )


def _ensure_query_column(engine, columns: dict) -> None:
    query_column = columns.get("query")
    if query_column is None:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "ALTER TABLE `user_interactions` "
                "ADD COLUMN `query` VARCHAR(255) NULL"
            )
        return

    query_type = query_column["type"]
    if not isinstance(query_type, String) or query_type.length != 255 or not query_column["nullable"]:
        raise RuntimeError(
            "Kolom user_interactions.query sudah ada tetapi tidak sesuai model "
            "(VARCHAR(255) NULL); migrasi tidak akan mengubahnya."
        )


def _create_history_table(engine, users_id_type: str, destination_id_type: str) -> None:
    with engine.begin() as connection:
        connection.exec_driver_sql(f"""
            CREATE TABLE IF NOT EXISTS `rating_history` (
                `id` BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                `user_id` {users_id_type} NOT NULL,
                `destination_id` {destination_id_type} NOT NULL,
                `rating` DECIMAL(2,1) NOT NULL,
                `komentar` TEXT NULL,
                `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT `fk_rating_history_user` FOREIGN KEY (`user_id`)
                    REFERENCES `users`(`id`) ON DELETE CASCADE,
                CONSTRAINT `fk_rating_history_dest` FOREIGN KEY (`destination_id`)
                    REFERENCES `destinations`(`id`) ON DELETE CASCADE,
                INDEX `idx_rating_history_user_dest_time`
                    (`user_id`, `destination_id`, `created_at`)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)


def _ensure_history_columns(engine) -> None:
    columns = {item["name"]: item for item in inspect(engine).get_columns("rating_history")}
    missing = sorted(HISTORY_COLUMNS - set(columns))
    if missing:
        raise RuntimeError(
            "Tabel rating_history sudah ada tetapi kolom model berikut hilang: "
            + ", ".join(missing)
            + ". Migrasi berhenti tanpa mengubah data atau menebak definisi kolom."
        )

    required_non_null = {"id", "user_id", "destination_id", "rating", "created_at"}
    nullable = sorted(name for name in required_non_null if columns[name]["nullable"])
    if nullable:
        raise RuntimeError(
            "Tabel rating_history memiliki kolom wajib nullable: "
            + ", ".join(nullable)
            + ". Migrasi tidak akan mengubah kolom yang sudah ada."
        )
    if not columns["komentar"]["nullable"]:
        raise RuntimeError(
            "Kolom rating_history.komentar harus nullable; "
            "migrasi tidak akan mengubah kolom yang sudah ada."
        )

    if not isinstance(columns["id"]["type"], BigInteger):
        raise RuntimeError("rating_history.id bukan BIGINT; migrasi tidak akan mengubah tipe kolom.")
    if not isinstance(columns["rating"]["type"], Numeric) or (
        columns["rating"]["type"].precision != 2
        or columns["rating"]["type"].scale != 1
    ):
        raise RuntimeError(
            "rating_history.rating bukan DECIMAL(2,1); migrasi tidak akan mengubah tipe kolom."
        )
    if not isinstance(columns["komentar"]["type"], Text):
        raise RuntimeError("rating_history.komentar bukan TEXT; migrasi tidak akan mengubah tipe kolom.")
    if not isinstance(columns["created_at"]["type"], DateTime):
        raise RuntimeError(
            "rating_history.created_at bukan DATETIME; migrasi tidak akan mengubah tipe kolom."
        )
    if columns["created_at"].get("default") is None:
        raise RuntimeError(
            "rating_history.created_at tidak memiliki default server; "
            "migrasi tidak akan mengubah definisi kolom."
        )

    primary_key = inspect(engine).get_pk_constraint("rating_history")
    if primary_key.get("constrained_columns") != ["id"]:
        raise RuntimeError(
            "Primary key rating_history bukan id; migrasi tidak akan mengubah constraint."
        )

    for child_column, parent_table in (("user_id", "users"), ("destination_id", "destinations")):
        child_type = _compiled_type(engine, columns[child_column])
        parent_type = _compiled_type(engine, _column_type(engine, parent_table, "id"))
        if child_type != parent_type:
            raise RuntimeError(
                f"Tipe rating_history.{child_column} tidak sama dengan "
                f"{parent_table}.id; migrasi tidak akan mengubah tipe kolom."
            )


def _ensure_history_index(engine) -> None:
    indexes = inspect(engine).get_indexes("rating_history")
    named = next((index for index in indexes if index.get("name") == HISTORY_INDEX_NAME), None)
    if named:
        if named.get("column_names") != HISTORY_INDEX_COLUMNS:
            raise RuntimeError(
                f"Indeks {HISTORY_INDEX_NAME} sudah ada dengan kolom berbeda; "
                "migrasi tidak akan menggantinya."
            )
        return

    with engine.begin() as connection:
        connection.exec_driver_sql(
            f"CREATE INDEX `{HISTORY_INDEX_NAME}` ON `rating_history` "
            "(`user_id`, `destination_id`, `created_at`)"
        )


def _has_matching_foreign_key(foreign_keys: list[dict], column: str, parent: str) -> bool:
    matches = [fk for fk in foreign_keys if fk.get("constrained_columns") == [column]
               and fk.get("referred_table") == parent
               and fk.get("referred_columns") == ["id"]]
    if not matches:
        return False
    if any((fk.get("options") or {}).get("ondelete", "").upper() != "CASCADE" for fk in matches):
        raise RuntimeError(
            f"Foreign key rating_history.{column} sudah ada tanpa ON DELETE CASCADE; "
            "migrasi tidak akan menghapus atau mengganti constraint."
        )
    return True


def _ensure_interaction_foreign_keys(engine) -> None:
    foreign_keys = inspect(engine).get_foreign_keys("user_interactions")
    for constraint_name, column, parent in INTERACTION_FOREIGN_KEYS:
        if _has_matching_foreign_key(foreign_keys, column, parent):
            continue
        if any(fk.get("name") == constraint_name for fk in foreign_keys):
            raise RuntimeError(
                f"Nama constraint {constraint_name} sudah dipakai oleh foreign key lain; "
                "migrasi tidak akan menggantinya."
            )

        child_info = _column_type(engine, "user_interactions", column)
        parent_info = _column_type(engine, parent, "id")
        if _compiled_type(engine, child_info) != _compiled_type(engine, parent_info):
            raise RuntimeError(
                f"Tipe user_interactions.{column} tidak sama dengan {parent}.id; "
                "migrasi tidak akan mengubah tipe kolom."
            )

        orphan_sql = (
            f"SELECT 1 FROM `user_interactions` AS child "
            f"LEFT JOIN `{parent}` AS p ON child.`{column}` = p.`id` "
            f"WHERE child.`{column}` IS NOT NULL AND p.`id` IS NULL LIMIT 1"
        )
        with engine.connect() as connection:
            has_orphans = connection.execute(text(orphan_sql)).first() is not None
        if has_orphans:
            raise RuntimeError(
                f"user_interactions.{column} memiliki referensi tanpa pasangan di {parent}; "
                "migrasi tidak akan mengubah atau menghapus baris."
            )

        with engine.begin() as connection:
            connection.exec_driver_sql(
                f"ALTER TABLE `user_interactions` ADD CONSTRAINT `{constraint_name}` "
                f"FOREIGN KEY (`{column}`) REFERENCES `{parent}`(`id`) ON DELETE CASCADE"
            )
        foreign_keys = inspect(engine).get_foreign_keys("user_interactions")


def _ensure_history_foreign_keys(engine) -> None:
    foreign_keys = inspect(engine).get_foreign_keys("rating_history")
    for constraint_name, column, parent in HISTORY_FOREIGN_KEYS:
        if _has_matching_foreign_key(foreign_keys, column, parent):
            continue
        if any(fk.get("name") == constraint_name for fk in foreign_keys):
            raise RuntimeError(
                f"Nama constraint {constraint_name} sudah dipakai oleh foreign key lain; "
                "migrasi tidak akan menggantinya."
            )

        child_info = _column_type(engine, "rating_history", column)
        parent_info = _column_type(engine, parent, "id")
        if _compiled_type(engine, child_info) != _compiled_type(engine, parent_info):
            raise RuntimeError(
                f"Tipe rating_history.{column} tidak sama dengan {parent}.id; "
                "migrasi berhenti tanpa mengubah kolom."
            )

        orphan_sql = (
            f"SELECT 1 FROM `rating_history` AS child "
            f"LEFT JOIN `{parent}` AS p ON child.`{column}` = p.`id` "
            f"WHERE child.`{column}` IS NOT NULL AND p.`id` IS NULL LIMIT 1"
        )
        with engine.connect() as connection:
            has_orphans = connection.execute(text(orphan_sql)).first() is not None
        if has_orphans:
            raise RuntimeError(
                f"rating_history.{column} memiliki referensi tanpa pasangan di {parent}; "
                "migrasi tidak akan mengubah atau menghapus baris."
            )

        with engine.begin() as connection:
            connection.exec_driver_sql(
                f"ALTER TABLE `rating_history` ADD CONSTRAINT `{constraint_name}` "
                f"FOREIGN KEY (`{column}`) REFERENCES `{parent}`(`id`) ON DELETE CASCADE"
            )
        foreign_keys = inspect(engine).get_foreign_keys("rating_history")


def main() -> None:
    # Production config supplies TiDB TLS verification and serverless pool limits.
    # No engine options are replaced here.
    app = create_app("production")
    with app.app_context():
        engine = db.engine
        _require_tidb_foreign_key_support(engine)
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        if "user_interactions" not in tables:
            raise RuntimeError(
                "Tabel user_interactions tidak ditemukan; inisialisasi database terlebih dahulu."
            )
        if not REQUIRED_PARENT_TABLES.issubset(tables):
            raise RuntimeError("Tabel users atau destinations tidak ditemukan.")

        protected_before = _protected_counts(engine, tables)
        interaction_columns = {
            column["name"]: column
            for column in inspector.get_columns("user_interactions")
        }
        if "destination_id" not in interaction_columns:
            raise RuntimeError("Kolom user_interactions.destination_id tidak ditemukan.")

        destination_column = interaction_columns["destination_id"]
        destination_parent = _column_type(engine, "destinations", "id")
        if _compiled_type(engine, destination_column) != _compiled_type(engine, destination_parent):
            raise RuntimeError(
                "Tipe user_interactions.destination_id tidak sama dengan destinations.id; "
                "migrasi tidak akan mengubah tipe atau data."
            )

        _make_nullable(engine, destination_column)
        _ensure_query_column(engine, interaction_columns)
        _ensure_interaction_foreign_keys(engine)

        # Use the real parent key types so legacy signed/unsigned schemas remain FK-compatible.
        users_id_type = _compiled_type(engine, _column_type(engine, "users", "id"))
        destination_id_type = _compiled_type(engine, destination_parent)
        if "rating_history" not in tables:
            _create_history_table(engine, users_id_type, destination_id_type)

        _ensure_history_columns(engine)
        _ensure_history_index(engine)
        _ensure_history_foreign_keys(engine)

        tables_after = set(inspect(engine).get_table_names())
        protected_after = _protected_counts(engine, tables_after)
        changed_counts = {
            table: (protected_before.get(table, 0), protected_after.get(table, 0))
            for table in PROTECTED_TABLES
            if protected_before.get(table, 0) != protected_after.get(table, 0)
        }
        if changed_counts:
            raise RuntimeError(
                "Jumlah baris tabel terlindungi berubah selama migrasi: "
                + ", ".join(
                    f"{table} {before}->{after}"
                    for table, (before, after) in changed_counts.items()
                )
            )

        print("Migrasi interaksi selesai; hanya struktur yang belum tersedia yang ditambahkan.")
        print("Jumlah baris users, ratings, favorites, user_interactions, dan rating_history tetap.")


if __name__ == "__main__":
    main()
