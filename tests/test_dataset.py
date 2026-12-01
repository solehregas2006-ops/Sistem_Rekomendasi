"""
tests/test_dataset.py — Validasi dataset wisata_final.csv
"""
import sys
from pathlib import Path
import pandas as pd
import numpy as np
import pytest

ROOT = Path(__file__).parent.parent
CSV  = ROOT / "dataset_hasil" / "final" / "wisata_final.csv"


@pytest.fixture(scope="module")
def df():
    assert CSV.exists(), f"Dataset tidak ditemukan: {CSV}"
    return pd.read_csv(CSV, dtype={"id": int}, low_memory=False)


def test_jumlah_baris(df):
    assert len(df) == 104, f"Expected 104 baris, got {len(df)}"


def test_kolom_wajib(df):
    wajib = ["id", "nama_wisata", "kabupaten_kota", "kategori",
             "latitude", "longitude", "data_quality"]
    for col in wajib:
        assert col in df.columns, f"Kolom wajib hilang: {col}"


def test_id_unik(df):
    dupes = df[df.duplicated("id")]
    assert len(dupes) == 0, f"Duplikasi id: {dupes['id'].tolist()}"


def test_id_range(df):
    assert df["id"].min() == 1
    assert df["id"].max() == 104


def test_kategori_valid(df):
    valid = {"alam", "pantai", "sejarah", "rekreasi", "religi", "budaya"}
    # kolom bisa bernama 'kategori' atau 'kategori_slug'
    col = "kategori" if "kategori" in df.columns else "kategori_slug"
    invalid = df[~df[col].isin(valid)][col].dropna().unique()
    assert len(invalid) == 0, f"Kategori tidak valid: {invalid}"


def test_rating_valid(df):
    """Rating harus antara 1-5 jika tidak NULL."""
    if "rating" not in df.columns:
        pytest.skip("Kolom rating tidak ada")
    rated = df["rating"].dropna()
    invalid = rated[(rated < 1) | (rated > 5)]
    assert len(invalid) == 0, f"Rating di luar rentang 1-5: {invalid.to_dict()}"


def test_puncak_b29_rating_null(df):
    """ID 29 (Puncak B29) harus memiliki rating NULL (koreksi audit)."""
    b29 = df[df["id"] == 29]
    assert len(b29) == 1
    assert pd.isna(b29.iloc[0]["rating"]), \
        "Rating Puncak B29 harus NULL (nilai asli 7.4 tidak valid)"


def test_koordinat_kota_batu(df):
    """ID 81-84 harus punya longitude ~112.5 (koreksi dari 122.5)."""
    kota_batu_ids = [81, 82, 83, 84]
    for dest_id in kota_batu_ids:
        row = df[df["id"] == dest_id]
        if len(row):
            lon = float(row.iloc[0]["longitude"])
            assert 112.0 < lon < 114.0, \
                f"Longitude ID {dest_id} masih salah: {lon} (harus ~112.5)"


def test_koordinat_dalam_jatim(df):
    """Semua koordinat harus dalam batas geografis Jawa Timur."""
    LAT_MIN, LAT_MAX = -9.5, -6.0
    LON_MIN, LON_MAX = 110.5, 115.5
    invalid = []
    for _, row in df.iterrows():
        lat = row.get("latitude")
        lon = row.get("longitude")
        if pd.notna(lat) and pd.notna(lon):
            if not (LAT_MIN <= float(lat) <= LAT_MAX) or \
               not (LON_MIN <= float(lon) <= LON_MAX):
                invalid.append({"id": row["id"], "lat": lat, "lon": lon})
    assert len(invalid) == 0, f"Koordinat di luar Jawa Timur: {invalid}"


def test_jumlah_ulasan_integer(df):
    """jumlah_ulasan tidak boleh berformat desimal."""
    if "jumlah_ulasan" not in df.columns:
        pytest.skip()
    has_dot = df["jumlah_ulasan"].dropna().astype(str).str.contains(r"\.")
    assert not has_dot.any(), "jumlah_ulasan masih berformat desimal"


def test_kolom_data_quality(df):
    valid = {"terverifikasi", "estimasi_ai", "tidak_valid_dikoreksi"}
    vals  = set(df["data_quality"].dropna().unique())
    invalid = vals - valid
    assert not invalid, f"data_quality tidak valid: {invalid}"


def test_distribusi_kategori(df):
    col = "kategori" if "kategori" in df.columns else "kategori_slug"
    dist = df[col].value_counts().to_dict()
    assert dist.get("alam", 0) >= 25, "Kategori alam terlalu sedikit"
    assert dist.get("pantai", 0) >= 15, "Kategori pantai terlalu sedikit"
