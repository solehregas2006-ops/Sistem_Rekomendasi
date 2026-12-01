"""
tests/test_recommendation.py — Unit test CBF, CF, dan Hybrid Service
"""
import sys
from pathlib import Path
import numpy as np
import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))


# ── Mock Destination ──────────────────────────────────────────────────────────
class MockDest:
    def __init__(self, id, kategori, kabupaten, deskripsi="", fasilitas="",
                 access_score=3, rating=4.0, is_rating_verified=True):
        self.id                 = id
        self.kategori_slug      = kategori
        self.kabupaten_kota     = kabupaten
        self.deskripsi          = deskripsi
        self.fasilitas          = fasilitas
        self.access_score       = access_score
        self.rating             = rating
        self.is_rating_verified = is_rating_verified
        self.jumlah_ulasan      = 100


class MockRating:
    def __init__(self, user_id, destination_id, rating):
        self.user_id        = user_id
        self.destination_id = destination_id
        self.rating         = rating


# ── Fixtures ──────────────────────────────────────────────────────────────────
@pytest.fixture
def sample_dests():
    return [
        MockDest(1,  "alam",    "Kab. A", "gunung hiking"),
        MockDest(2,  "alam",    "Kab. A", "kawah vulkanik"),
        MockDest(3,  "pantai",  "Kab. B", "pasir putih ombak"),
        MockDest(4,  "pantai",  "Kab. B", "surfing pantai"),
        MockDest(5,  "sejarah", "Kab. C", "candi majapahit"),
        MockDest(6,  "sejarah", "Kab. C", "benteng belanda"),
        MockDest(7,  "religi",  "Kab. D", "makam wali songo"),
        MockDest(8,  "rekreasi","Kab. E", "taman hiburan wahana"),
        MockDest(9,  "alam",    "Kab. F", "air terjun hutan"),
        MockDest(10, "pantai",  "Kab. G", "snorkeling terumbu karang"),
    ]


@pytest.fixture
def cbf_service(sample_dests):
    from app.services.cbf_service import CBFService
    svc = CBFService()
    svc.fit(sample_dests)
    return svc


@pytest.fixture
def sample_ratings():
    return [
        MockRating(1, 1, 5.0), MockRating(1, 2, 4.0), MockRating(1, 9, 4.5),
        MockRating(2, 3, 5.0), MockRating(2, 4, 4.5), MockRating(2, 10, 4.0),
        MockRating(3, 1, 4.0), MockRating(3, 5, 5.0), MockRating(3, 6, 4.0),
        MockRating(4, 7, 5.0), MockRating(4, 8, 3.5), MockRating(4, 1, 4.0),
        MockRating(5, 2, 5.0), MockRating(5, 3, 4.0), MockRating(5, 9, 4.5),
        # tambahan untuk mencapai MIN_RATINGS=20
        MockRating(1, 3, 3.0), MockRating(2, 1, 4.0), MockRating(3, 2, 4.5),
        MockRating(4, 3, 4.0), MockRating(5, 4, 4.5),
    ]


# ── CBF Tests ─────────────────────────────────────────────────────────────────
class TestCBFService:

    def test_fit_builds_matrix(self, cbf_service):
        assert cbf_service.is_ready
        assert cbf_service.destination_count() == 10

    def test_similar_returns_results(self, cbf_service):
        recs = cbf_service.get_similar(1, top_n=3)
        assert len(recs) > 0
        assert all("id" in r and "score" in r for r in recs)

    def test_similar_excludes_self(self, cbf_service):
        recs = cbf_service.get_similar(1, top_n=5)
        ids  = [r["id"] for r in recs]
        assert 1 not in ids, "Diri sendiri tidak boleh ada dalam rekomendasi"

    def test_same_category_higher_similarity(self, cbf_service):
        """Destinasi berkategori sama harus memiliki skor lebih tinggi."""
        recs = cbf_service.get_similar(1, top_n=9)  # ID 1 = alam Kab. A
        # ID 2 dan 9 juga alam, harus lebih tinggi dari ID 3 (pantai)
        scores = {r["id"]: r["score"] for r in recs}
        if 2 in scores and 3 in scores:
            assert scores[2] >= scores[3], \
                "Destinasi kategori sama harus skor lebih tinggi"

    def test_user_profile_recommendation(self, cbf_service):
        recs = cbf_service.get_recommendations_for_user_profile([1, 2], top_n=3)
        assert isinstance(recs, list)

    def test_unknown_id_returns_empty(self, cbf_service):
        recs = cbf_service.get_similar(999, top_n=5)
        assert recs == []

    def test_exclude_ids(self, cbf_service):
        recs = cbf_service.get_similar(1, top_n=5, exclude_ids=[2, 9])
        ids  = [r["id"] for r in recs]
        assert 2 not in ids
        assert 9 not in ids


# ── CF Tests ──────────────────────────────────────────────────────────────────
class TestCFService:

    def test_not_ready_before_fit(self):
        from app.services.cf_service import CFService
        cf = CFService()
        assert not cf.is_ready

    def test_ready_after_sufficient_ratings(self, sample_ratings):
        from app.services.cf_service import CFService
        cf = CFService()
        status = cf.fit(sample_ratings)
        assert status["ready"], f"CF harus ready: {status['reason']}"
        assert cf.is_ready

    def test_not_ready_with_few_ratings(self):
        from app.services.cf_service import CFService
        cf = CFService()
        few = [MockRating(1, 1, 5.0), MockRating(2, 2, 4.0)]
        status = cf.fit(few)
        assert not status["ready"]

    def test_recommendations_for_known_user(self, sample_ratings):
        from app.services.cf_service import CFService
        cf = CFService()
        cf.fit(sample_ratings)
        recs = cf.get_recommendations(user_id=1, top_n=3)
        assert isinstance(recs, list)
        # User 1 sudah rating 1, 2, 9, 3 → rekomendasi tidak boleh include itu
        rated_by_1 = {1, 2, 9, 3}
        for r in recs:
            assert r["id"] not in rated_by_1

    def test_new_user_returns_empty(self, sample_ratings):
        from app.services.cf_service import CFService
        cf = CFService()
        cf.fit(sample_ratings)
        recs = cf.get_recommendations(user_id=999, top_n=5)
        assert recs == [], "New user harus return []"


# ── Hybrid Tests ──────────────────────────────────────────────────────────────
class TestHybridService:

    def test_cbf_fallback_when_cf_not_ready(self, cbf_service):
        """Jika CF tidak siap, hybrid harus fallback ke CBF."""
        from app.services.hybrid_service import HybridService
        from app.services.cbf_service import reset_cbf, _cbf_instance
        import app.services.cbf_service as cbf_mod
        # Inject CBF yang sudah fit
        cbf_mod._cbf_instance = cbf_service

        from app.services.cf_service import reset_cf
        reset_cf()  # CF tidak di-fit → not ready

        from flask import Flask
        from config import DevelopmentConfig
        test_app = Flask(__name__)
        test_app.config.from_object(DevelopmentConfig)
        with test_app.app_context():
            svc = HybridService()
            result = svc.get_recommendations(
                user_id=1,
                liked_ids=[1, 2],
                top_n=5,
            )
        assert result["method_used"] in ("cbf_fallback", "cbf_only"), \
            f"Harus fallback ke CBF, bukan {result['method_used']}"
        assert len(result["results"]) > 0

    def test_popular_destinations_fallback(self, sample_dests):
        """Popular destinations harus mengembalikan destinasi terverifikasi."""
        from flask import Flask
        from config import DevelopmentConfig
        from app.services.hybrid_service import HybridService
        test_app = Flask(__name__)
        test_app.config.from_object(DevelopmentConfig)
        with test_app.app_context():
            svc = HybridService()
            pop = svc.popular_destinations(sample_dests, top_n=5)
        assert len(pop) <= 5
        assert all(d.is_rating_verified for d in pop)
