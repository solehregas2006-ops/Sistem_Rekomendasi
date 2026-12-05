"""Safely import the approved 104-destination CSV into the configured database.

Run explicitly from the project root with:
    python database/seed_destinations.py

This command only inserts missing categories and destinations. It never updates
or deletes existing destination rows and never accesses user/interactions tables.
"""
from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from app import create_app, db
from app.models.destination import Category, Destination


ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = ROOT / "dataset_hasil" / "final" / "wisata_final.csv"
EXPECTED_ROWS = 104

# These are the dataset's actual columns. `kategori` maps to the model's
# `kategori_slug`; `category_id` is resolved from Category.slug.
REQUIRED_COLUMNS = (
    "id",
    "nama_wisata",
    "kabupaten_kota",
    "alamat",
    "kategori",
    "deskripsi",
    "harga_tiket",
    "rating",
    "jumlah_ulasan",
    "fasilitas",
    "access_score",
    "access_label",
    "latitude",
    "longitude",
    "jam_operasional",
    "waktu_terbaik",
    "durasi_kunjungan",
    "foto_url",
    "website_resmi",
    "sumber_data",
    "provinsi",
    "is_rating_verified",
    "is_ulasan_verified",
    "data_quality",
    "rating_asli",
    "koordinat_status",
)

# Reuse the category metadata already defined by the project initializer.
CATEGORY_DEFAULTS = {
    "alam": ("Alam", "mountain"),
    "pantai": ("Pantai", "waves"),
    "sejarah": ("Sejarah", "landmark"),
    "rekreasi": ("Rekreasi", "ticket"),
    "religi": ("Religi", "star"),
    "budaya": ("Budaya", "palette"),
}

DATA_QUALITY_VALUES = {
    "terverifikasi",
    "estimasi_ai",
    "tidak_valid_dikoreksi",
    "belum_diverifikasi",
}
COORDINATE_STATUS_VALUES = {
    "estimasi_ai",
    "terkoreksi_ketik",
    "terverifikasi_gps",
    "tidak_tersedia",
}

STRING_COLUMNS = (
    "nama_wisata",
    "provinsi",
    "kabupaten_kota",
    "alamat",
    "kategori_slug",
    "deskripsi",
    "harga_tiket",
    "fasilitas",
    "access_label",
    "jam_operasional",
    "waktu_terbaik",
    "durasi_kunjungan",
    "foto_url",
    "website_resmi",
    "sumber_data",
    "data_quality",
    "koordinat_status",
)
INTEGER_COLUMNS = ("id", "jumlah_ulasan", "access_score")
DECIMAL_COLUMNS = ("rating", "latitude", "longitude", "rating_asli")
BOOLEAN_COLUMNS = ("is_rating_verified", "is_ulasan_verified")


class DatasetConflictError(RuntimeError):
    """Raised when an existing destination ID has different source data."""

    def __init__(self, conflicts: dict[int, list[str]]):
        self.conflicts = conflicts
        ids = ", ".join(str(destination_id) for destination_id in sorted(conflicts))
        super().__init__(f"Dataset conflicts with existing destination ID(s): {ids}")


def _optional_text(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def _required_text(value: str | None, *, row_number: int, column: str) -> str:
    result = _optional_text(value)
    if result is None:
        raise ValueError(f"CSV row {row_number}: required value '{column}' is empty.")
    return result


def _optional_integer(value: str | None, *, row_number: int, column: str) -> int | None:
    value = _optional_text(value)
    if value is None:
        return None
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"CSV row {row_number}: '{column}' is not an integer.") from exc
    if not number.is_finite() or number != number.to_integral_value():
        raise ValueError(f"CSV row {row_number}: '{column}' is not an integer.")
    return int(number)


def _optional_decimal(value: str | None, *, row_number: int, column: str) -> Decimal | None:
    value = _optional_text(value)
    if value is None:
        return None
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"CSV row {row_number}: '{column}' is not numeric.") from exc
    if not number.is_finite():
        raise ValueError(f"CSV row {row_number}: '{column}' is not finite.")
    return number


def _parse_boolean(value: str | None, *, row_number: int, column: str) -> bool:
    normalized = (value or "").strip().lower()
    if normalized in {"true", "1", "yes"}:
        return True
    if normalized in {"false", "0", "no"}:
        return False
    raise ValueError(f"CSV row {row_number}: '{column}' must be true or false.")


def _map_csv_row(row: dict[str, str], *, row_number: int) -> dict:
    """Map source CSV columns to fields actually declared by Destination."""
    values = {
        name: _optional_text(row.get(name))
        for name in STRING_COLUMNS
    }
    values.update({
        name: _optional_integer(row.get(name), row_number=row_number, column=name)
        for name in INTEGER_COLUMNS
    })
    values.update({
        name: _optional_decimal(row.get(name), row_number=row_number, column=name)
        for name in DECIMAL_COLUMNS
    })
    values.update({
        name: _parse_boolean(row.get(name), row_number=row_number, column=name)
        for name in BOOLEAN_COLUMNS
    })

    values["nama_wisata"] = _required_text(
        row.get("nama_wisata"), row_number=row_number, column="nama_wisata"
    )
    values["provinsi"] = _required_text(
        row.get("provinsi"), row_number=row_number, column="provinsi"
    )
    values["kabupaten_kota"] = _required_text(
        row.get("kabupaten_kota"), row_number=row_number, column="kabupaten_kota"
    )
    values["kategori_slug"] = _required_text(
        row.get("kategori"), row_number=row_number, column="kategori"
    )
    values["id"] = _optional_integer(row.get("id"), row_number=row_number, column="id")
    if values["id"] is None or values["id"] <= 0:
        raise ValueError(f"CSV row {row_number}: 'id' must be a positive integer.")
    if values["kategori_slug"] not in CATEGORY_DEFAULTS:
        raise ValueError(
            f"CSV row {row_number}: unsupported category slug "
            f"'{values['kategori_slug']}'."
        )
    if values["data_quality"] not in DATA_QUALITY_VALUES:
        raise ValueError(f"CSV row {row_number}: invalid 'data_quality'.")
    if values["koordinat_status"] not in COORDINATE_STATUS_VALUES:
        raise ValueError(f"CSV row {row_number}: invalid 'koordinat_status'.")
    return values


def load_dataset(path: Path = DATASET_PATH) -> list[dict]:
    """Read and fully validate the CSV before any database transaction starts."""
    if not path.is_file():
        raise FileNotFoundError(f"Dataset file not found: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)):
            raise ValueError("Dataset contains duplicate column names.")
        missing = sorted(set(REQUIRED_COLUMNS) - set(headers))
        unknown = sorted(set(headers) - set(REQUIRED_COLUMNS))
        if missing or unknown:
            details = []
            if missing:
                details.append("missing: " + ", ".join(missing))
            if unknown:
                details.append("unsupported: " + ", ".join(unknown))
            raise ValueError("Dataset columns do not match the expected schema (" + "; ".join(details) + ").")

        mapped_rows = []
        for row_number, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f"CSV row {row_number}: unexpected extra field(s).")
            if any(value is None for value in row.values()):
                raise ValueError(f"CSV row {row_number}: missing field value(s).")
            mapped_rows.append(_map_csv_row(row, row_number=row_number))

    if len(mapped_rows) != EXPECTED_ROWS:
        raise ValueError(
            f"Dataset must contain exactly {EXPECTED_ROWS} destinations; "
            f"found {len(mapped_rows)}."
        )

    ids = [row["id"] for row in mapped_rows]
    if len(ids) != len(set(ids)):
        duplicates = sorted(destination_id for destination_id in set(ids) if ids.count(destination_id) > 1)
        raise ValueError("Dataset contains duplicate destination ID(s): " + ", ".join(map(str, duplicates)))
    return mapped_rows


def _find_conflicts(
    rows: list[dict], categories_by_slug: dict[str, Category]
) -> tuple[dict[int, list[str]], dict[int, Destination]]:
    ids = [row["id"] for row in rows]
    existing = Destination.query.filter(Destination.id.in_(ids)).with_for_update().all()
    existing_by_id = {destination.id: destination for destination in existing}
    conflicts = {}
    for row in rows:
        destination = existing_by_id.get(row["id"])
        if destination is None:
            continue
        differing_fields = [
            field for field, expected in row.items()
            if getattr(destination, field) != expected
        ]
        expected_category = categories_by_slug.get(row["kategori_slug"])
        if expected_category is None or destination.category_id != expected_category.id:
            differing_fields.append("category_id (derived from kategori)")
        if differing_fields:
            conflicts[row["id"]] = differing_fields
    return conflicts, existing_by_id


def seed_destinations(rows: list[dict]) -> tuple[int, int]:
    """Insert missing categories/destinations inside the caller's transaction."""
    slugs = sorted({row["kategori_slug"] for row in rows})
    categories = Category.query.filter(Category.slug.in_(slugs)).with_for_update().all()
    categories_by_slug = {category.slug: category for category in categories}

    conflicts, existing_by_id = _find_conflicts(rows, categories_by_slug)
    if conflicts:
        raise DatasetConflictError(conflicts)

    for slug in slugs:
        if slug in categories_by_slug:
            continue
        name, icon = CATEGORY_DEFAULTS[slug]
        category = Category(nama=name, slug=slug, icon=icon)
        db.session.add(category)
        categories_by_slug[slug] = category
    db.session.flush()

    added = 0
    skipped = 0
    for row in rows:
        if row["id"] in existing_by_id:
            skipped += 1
            continue
        destination_values = dict(row)
        destination_values["category_id"] = categories_by_slug[row["kategori_slug"]].id
        db.session.add(Destination(**destination_values))
        added += 1
    return added, skipped


def main() -> int:
    rows = load_dataset()
    app = create_app("production")
    try:
        with app.app_context():
            with db.session.begin():
                added, skipped = seed_destinations(rows)
    except DatasetConflictError as exc:
        print("Import dibatalkan; tidak ada perubahan yang disimpan.")
        for destination_id, fields in sorted(exc.conflicts.items()):
            print(f"ID {destination_id}: berbeda pada kolom model: {', '.join(fields)}")
        return 1

    print(f"Import selesai: {added} destinasi ditambahkan, {skipped} destinasi identik dilewati.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
