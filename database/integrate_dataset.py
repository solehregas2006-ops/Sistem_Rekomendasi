"""Idempotent, manifest-driven integration of the approved tourism dataset.

This script never deletes rows. The three ambiguous entries are inserted with
their own manifest IDs while their legacy rows remain untouched. Run from the project root:
    python database/integrate_dataset.py
"""
from __future__ import annotations

import csv
import re
import sys
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app, db

MANIFEST = ROOT / "docs" / "manifest_integrasi_final.csv"
NEW_DATA_QUALITY = "belum_diverifikasi"
NEW_COORDINATE_STATUS = "tidak_tersedia"


def load_manifest() -> list[dict[str, str]]:
    with MANIFEST.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    excel_rows = [r for r in rows if r["record_type"] == "excel"]
    legacy_ids = {int(r["legacy_id"]) for r in rows if r["legacy_id"]}
    target_ids = [int(r["destination_id"]) for r in rows]
    excel_rows_ids = [int(r["excel_sheet_row"]) for r in excel_rows]
    if len(excel_rows) != 348 or sorted(excel_rows_ids) != list(range(2, 350)):
        raise RuntimeError("Manifest harus berisi seluruh 348 baris sheet satu kali.")
    if len(rows) != 379 or len(set(target_ids)) != len(target_ids):
        raise RuntimeError("Manifest harus memiliki 379 baris dan ID target unik.")
    if legacy_ids != set(range(1, 105)):
        raise RuntimeError("Manifest tidak mencakup seluruh ID destinasi lama 1-104.")
    return rows


def parse_rating(raw: str) -> Decimal | None:
    match = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*/\s*(\d+)\s*", raw or "")
    if not match or int(match.group(2)) != 5:
        return None
    value = Decimal(match.group(1).replace(",", "."))
    return value if Decimal("1") <= value <= Decimal("5") else None


def parse_reviews(raw: str) -> int | None:
    if not (raw or "").strip():
        return None
    value = Decimal(raw.strip().replace(",", ""))
    if value < 0 or value != value.to_integral_value():
        raise ValueError(f"Jumlah ulasan bukan bilangan bulat non-negatif: {raw!r}")
    return int(value)


def ensure_additive_enum_values(connection) -> None:
    """MariaDB/MySQL DDL commits implicitly; values are added before DML."""
    expected = {
        "data_quality": [
            "terverifikasi", "estimasi_ai", "tidak_valid_dikoreksi",
            "belum_diverifikasi",
        ],
        "koordinat_status": [
            "estimasi_ai", "terkoreksi_ketik", "terverifikasi_gps",
            "tidak_tersedia",
        ],
    }
    for column, values in expected.items():
        column_type = connection.execute(text(
            "SELECT COLUMN_TYPE FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='destinations' "
            "AND COLUMN_NAME=:column"
        ), {"column": column}).scalar_one()
        if all(value in column_type for value in values):
            continue
        enum_sql = ",".join("'" + value.replace("'", "''") + "'" for value in values)
        default = "estimasi_ai"
        connection.exec_driver_sql(
            f"ALTER TABLE destinations MODIFY COLUMN `{column}` "
            f"ENUM({enum_sql}) NOT NULL DEFAULT '{default}'"
        )


def table_counts(connection) -> dict[str, int]:
    names = ("destinations", "categories", "users", "ratings",
             "rating_history", "favorites", "user_interactions")
    return {name: connection.execute(text(f"SELECT COUNT(*) FROM `{name}`")).scalar_one()
            for name in names}


def apply_manifest(connection, rows: list[dict[str, str]]) -> dict[str, int]:
    categories = {
        "alam": ("Alam", "mountain", "Wisata alam"),
        "pantai": ("Pantai", "waves", "Destinasi bahari dan pesisir"),
        "sejarah": ("Sejarah", "landmark", "Destinasi sejarah"),
        "rekreasi": ("Rekreasi", "ticket", "Destinasi rekreasi"),
        "religi": ("Religi", "star", "Destinasi religi"),
        "budaya": ("Budaya", "palette", "Destinasi budaya"),
        "wisata-edukasi": ("Wisata Edukasi", "book-open", "Destinasi wisata edukasi"),
        "agrowisata": ("Agrowisata", "leaf", "Destinasi pertanian dan perkebunan"),
        "wisata-petualangan": ("Wisata Petualangan", "compass", "Destinasi wisata petualangan"),
    }
    for row in rows:
        slug = row["target_category_slug"]
        if slug and slug not in categories:
            raise RuntimeError(f"Slug kategori tidak dikenal di manifest: {slug}")

    # Ensure all nine categories exist using the unique slug as idempotency key.
    for slug, (name, icon, description) in categories.items():
        existing = connection.execute(text(
            "SELECT id, nama FROM categories WHERE slug=:slug"
        ), {"slug": slug}).first()
        if existing:
            if existing.nama != name:
                raise RuntimeError(f"Slug kategori {slug} sudah dipakai nama {existing.nama!r}.")
            continue
        connection.execute(text(
            "INSERT INTO categories (nama, slug, icon, deskripsi) "
            "VALUES (:name, :slug, :icon, :description)"
        ), {"name": name, "slug": slug, "icon": icon, "description": description})
    category_ids = dict(connection.execute(text(
        "SELECT slug, id FROM categories"
    )).all())

    # All legacy IDs must still exist before touching any mapped row.
    missing_old = [int(r["legacy_id"]) for r in rows if r["legacy_id"] and
                   connection.execute(text("SELECT 1 FROM destinations WHERE id=:id"),
                                      {"id": int(r["legacy_id"])}).first() is None]
    if missing_old:
        raise RuntimeError(f"Destinasi lama hilang sebelum integrasi: {missing_old}")

    stats = {"updated_legacy": 0, "updated_new": 0, "inserted_new": 0,
             "inserted_ambiguous_separately": 0, "preserved_legacy_only": 0}
    for row in rows:
        if row["record_type"] == "legacy_preservation_only":
            stats["preserved_legacy_only"] += 1
            continue

        target_id = int(row["destination_id"])
        status = row["match_status"]
        mapped_legacy = status.startswith(("A.", "B."))
        existing = connection.execute(text(
            "SELECT nama_wisata FROM destinations WHERE id=:id"
        ), {"id": target_id}).first()
        expected_names = {row["new_name"]}
        if mapped_legacy and row["legacy_name"]:
            expected_names.add(row["legacy_name"])
        if existing and existing.nama_wisata not in expected_names:
            raise RuntimeError(
                f"ID {target_id} berisi {existing.nama_wisata!r}, tidak sesuai manifest."
            )
        rating = parse_rating(row["rating_raw"])
        reviews = parse_reviews(row["reviews_raw"])
        category_id = category_ids[row["target_category_slug"]]
        values = {
            "id": target_id, "name": row["new_name"],
            "region": row["new_region"], "address": row["new_address"] or None,
            "category_id": category_id, "slug": row["target_category_slug"],
            "rating": rating, "reviews": reviews,
            "data_quality": NEW_DATA_QUALITY,
        }
        if existing:
            connection.execute(text(
                "UPDATE destinations SET nama_wisata=:name, kabupaten_kota=:region, "
                "alamat=:address, category_id=:category_id, kategori_slug=:slug, "
                "rating=:rating, jumlah_ulasan=:reviews, is_rating_verified=0, "
                "is_ulasan_verified=0, data_quality=:data_quality "
                "WHERE id=:id"
            ), values)
            stats["updated_legacy"] += int(mapped_legacy)
            if not mapped_legacy:
                stats["updated_new"] += 1
        else:
            if mapped_legacy:
                raise RuntimeError(f"ID lama {target_id} tidak ditemukan untuk update.")
            connection.execute(text(
                "INSERT INTO destinations (id, nama_wisata, provinsi, kabupaten_kota, "
                "alamat, category_id, kategori_slug, rating, jumlah_ulasan, "
                "is_rating_verified, is_ulasan_verified, data_quality, koordinat_status) "
                "VALUES (:id, :name, 'Jawa Timur', :region, :address, :category_id, "
                ":slug, :rating, :reviews, 0, 0, :data_quality, :coordinate_status)"
            ), {**values, "coordinate_status": NEW_COORDINATE_STATUS})
            stats["inserted_new"] += 1
            if status.startswith("C."):
                stats["inserted_ambiguous_separately"] += 1
    return stats


def main() -> None:
    rows = load_manifest()
    app = create_app("development")
    with app.app_context():
        # DDL is additive and precedes the single transactional data phase.
        with db.engine.connect() as connection:
            ensure_additive_enum_values(connection)
            connection.commit()

        with db.engine.begin() as connection:
            before = table_counts(connection)
            stats = apply_manifest(connection, rows)
            after = table_counts(connection)
            for table in ("users", "ratings", "rating_history", "favorites", "user_interactions"):
                if before[table] != after[table]:
                    raise RuntimeError(f"Tabel histori {table} berubah selama integrasi.")
            expected = before["destinations"] + stats["inserted_new"]
            if after["destinations"] != expected:
                raise RuntimeError("Jumlah destinasi tidak sesuai hasil manifest.")
            print("INTEGRATION_STATS", stats)
            print("COUNTS_BEFORE", before)
            print("COUNTS_AFTER", after)


if __name__ == "__main__":
    main()
