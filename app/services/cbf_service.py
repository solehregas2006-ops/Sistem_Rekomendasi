"""
app/services/cbf_service.py
Content-Based Filtering menggunakan TF-IDF + Cosine Similarity.

Fitur yang digunakan:
  - kategori (bobot tinggi)
  - kabupaten_kota (bobot sedang)
  - deskripsi (TF-IDF)
  - fasilitas (TF-IDF)

Nilai yang tidak tersedia dibiarkan kosong; CBF tidak mengimputasi access_score.
Rating katalog bukan preferensi personal dan tidak menjadi fitur kemiripan.

Singleton: matrix dan model diinisialisasi sekali dan di-cache.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import logging

logger = logging.getLogger(__name__)

_cbf_instance: "CBFService | None" = None


def get_cbf() -> "CBFService":
    global _cbf_instance
    if _cbf_instance is None:
        _cbf_instance = CBFService()
    return _cbf_instance


def reset_cbf():
    """Panggil setelah dataset diperbarui."""
    global _cbf_instance
    _cbf_instance = None


class CBFService:
    """Content-Based Filtering Service."""

    MIN_INTERACTIONS_FOR_PROFILE = 1   # minimal 1 rating untuk membuat profil

    def __init__(self):
        self._df: pd.DataFrame | None = None
        self._sim_matrix: np.ndarray | None = None
        self._id_to_idx: dict[int, int] = {}
        self._fitted: bool = False

    # ── Build ─────────────────────────────────────────────────────────────────

    def fit(self, destinations: list) -> None:
        """
        Bangun similarity matrix dari daftar Destination ORM objects.
        """
        if not destinations:
            logger.warning("CBF: tidak ada destinasi untuk di-fit.")
            return

        rows = []
        for d in destinations:
            rows.append({
                "id":           d.id,
                "kategori":     d.kategori_slug or "",
                "kabupaten":    d.kabupaten_kota or "",
                "deskripsi":    d.deskripsi or "",
                "fasilitas":    d.fasilitas or "",
            })

        df = pd.DataFrame(rows)
        self._df = df
        self._id_to_idx = {row["id"]: idx for idx, row in df.iterrows()}

        # --- Teks gabungan -------------------------------------------------------
        # Kategori diulang 3x agar bobotnya lebih tinggi
        df["text_combined"] = (
            (df["kategori"] + " ") * 3
            + df["kabupaten"] + " "
            + df["deskripsi"].fillna("") + " "
            + df["fasilitas"].fillna("")
        )

        tfidf = TfidfVectorizer(
            analyzer="word",
            ngram_range=(1, 2),
            max_features=3000,
            sublinear_tf=True,
        )
        tfidf_matrix = tfidf.fit_transform(df["text_combined"])

        # --- Hitung similarity ---------------------------------------------------
        self._sim_matrix = cosine_similarity(tfidf_matrix, tfidf_matrix)
        self._fitted = True
        logger.info(f"CBF: matrix {self._sim_matrix.shape} berhasil dibangun "
                    f"dari {len(df)} destinasi.")

    # ── Recommend ─────────────────────────────────────────────────────────────

    def get_similar(self, destination_id: int, top_n: int = 10,
                    exclude_ids: list[int] | None = None) -> list[dict]:
        """
        Kembalikan top-N destinasi paling mirip dengan destination_id.
        Returns: list of {"id": int, "score": float, "reason": str}
        """
        if not self._fitted:
            return []

        idx = self._id_to_idx.get(destination_id)
        if idx is None:
            return []

        scores = self._sim_matrix[idx].copy()
        scores[idx] = 0.0  # exclude diri sendiri

        if exclude_ids:
            for eid in exclude_ids:
                eidx = self._id_to_idx.get(eid)
                if eidx is not None:
                    scores[eidx] = 0.0

        top_indices = np.argsort(scores)[::-1][:top_n]
        result = []
        for i in top_indices:
            if scores[i] > 0:
                dest_id = int(self._df.iloc[i]["id"])
                reason  = self._build_reason(destination_id, dest_id)
                result.append({
                    "id":     dest_id,
                    "score":  round(float(scores[i]), 4),
                    "reason": reason,
                    "method": "cbf",
                })
        return result

    def get_recommendations_for_user_profile(
        self,
        liked_ids: list[int],
        top_n: int = 10,
        exclude_ids: list[int] | None = None
    ) -> list[dict]:
        """
        Buat profil pengguna dari rata-rata vektor destinasi yang disukai,
        kemudian temukan N destinasi terdekat.
        """
        if not self._fitted or not liked_ids:
            return []

        valid_indices = [self._id_to_idx[i] for i in liked_ids
                         if i in self._id_to_idx]
        if not valid_indices:
            return []

        # Profil = rata-rata baris similarity dari destinasi yang disukai
        profile_scores = self._sim_matrix[valid_indices].mean(axis=0)

        exclude_set = set(liked_ids)
        if exclude_ids:
            exclude_set.update(exclude_ids)

        for eid in exclude_set:
            eidx = self._id_to_idx.get(eid)
            if eidx is not None:
                profile_scores[eidx] = 0.0

        top_indices = np.argsort(profile_scores)[::-1][:top_n]
        result = []
        for i in top_indices:
            if profile_scores[i] > 0:
                dest_id = int(self._df.iloc[i]["id"])
                result.append({
                    "id":     dest_id,
                    "score":  round(float(profile_scores[i]), 4),
                    "reason": "Cocok dengan preferensi kategori dan lokasi Anda",
                    "method": "cbf",
                })
        return result

    def get_recommendations_for_user_ratings(self, ratings, interactions=None,
                                             top_n=10, exclude_ids=None):
        """Build a signed content profile from this user's own ratings."""
        if not self._fitted:
            return []
        score = np.zeros(len(self._df), dtype=float)
        denominator = 0.0
        negative_weight_total = 0.0
        rated_ids = set()
        positive_anchors, negative_anchors = [], []
        for rating in ratings or []:
            dest_id = int(rating.destination_id)
            idx = self._id_to_idx.get(dest_id)
            if idx is None:
                continue
            rated_ids.add(dest_id)
            value = float(rating.rating)
            if value >= 4:
                weight = value - 3.0
                score += self._sim_matrix[idx] * weight
                denominator += weight
                positive_anchors.append((idx, value, weight))
            elif value <= 2:
                weight = 3.0 - value
                score -= self._sim_matrix[idx] * weight
                denominator += weight
                negative_weight_total += weight
                negative_anchors.append((idx, value, weight))
            # A rating of 3 is neutral and contributes no direction.

        for event in interactions or []:
            if event.destination_id is None:
                continue
            dest_id = int(event.destination_id)
            idx = self._id_to_idx.get(dest_id)
            if idx is None or dest_id in rated_ids:
                continue
            weight = 0.2 if event.action == "favorite" else 0.1 if event.action == "view" else 0
            if weight:
                score += self._sim_matrix[idx] * weight
                denominator += weight

        if denominator <= 0:
            return []
        if not positive_anchors and negative_anchors:
            # With only negative feedback, rank content that is dissimilar to
            # disliked destinations instead of treating them as positive seeds.
            score += negative_weight_total
        score /= denominator
        excluded = rated_ids | set(exclude_ids or ())
        for dest_id in excluded:
            idx = self._id_to_idx.get(dest_id)
            if idx is not None:
                score[idx] = -1

        ranked = np.argsort(score)[::-1]
        result = []
        for idx in ranked:
            if score[idx] <= 0:
                continue
            dest_id = int(self._df.iloc[idx]["id"])
            positive_match = max((self._sim_matrix[idx, anchor] * weight
                                  for anchor, _, weight in positive_anchors), default=0)
            negative_match = max((self._sim_matrix[idx, anchor] * weight
                                  for anchor, _, weight in negative_anchors), default=0)
            if positive_match > negative_match:
                reason = "Karakteristik serupa dengan destinasi yang Anda beri rating positif"
            elif negative_match > 0:
                reason = "Cocok dengan preferensi Anda dan menghindari kemiripan wisata berating rendah"
            else:
                reason = "Karakteristik serupa dengan destinasi yang Anda jelajahi"
            result.append({"id": dest_id, "score": round(float(score[idx]), 4),
                           "reason": reason, "method": "cbf"})
            if len(result) >= top_n:
                break
        return result

    def get_cold_start_recommendations(self, top_n=10, exclude_ids=None):
        """Return transparent content representatives when no profile exists."""
        if not self._fitted:
            return []
        excluded = set(exclude_ids or ())
        scores = self._sim_matrix.mean(axis=1)
        candidates = []
        for idx, row in self._df.iterrows():
            dest_id = int(row["id"])
            if dest_id in excluded:
                continue
            score = float(scores[idx])
            candidates.append({"id": dest_id, "score": round(score, 4),
                               "reason": "Pilihan awal berdasarkan kemiripan fitur katalog",
                               "method": "cbf"})
        candidates.sort(key=lambda rec: rec["score"], reverse=True)
        return candidates[:max(0, top_n)]

    def get_personalized_groups(self, ratings, interactions=None, top_n=10,
                                collaborative_recs=None, collaborative_weight=0.0):
        """Rank unseen destinations from this user's ratings and view history.

        Personal ratings are the only rating signal here; catalog-wide ratings
        are deliberately excluded from the preference profile.
        """
        if not self._fitted:
            return {}
        ratings = [r for r in ratings if r.destination_id in self._id_to_idx]
        rated_ids = {r.destination_id for r in ratings}
        view_weights = {}
        collaborative_raw = {int(r["id"]): float(r["score"])
                             for r in (collaborative_recs or [])}
        if collaborative_raw:
            low, high = min(collaborative_raw.values()), max(collaborative_raw.values())
            collaborative = ({key: 1.0 for key in collaborative_raw} if high == low else
                             {key: (value - low) / (high - low)
                              for key, value in collaborative_raw.items()})
        else:
            collaborative = {}
        collaborative_weight = min(1.0, max(0.0, float(collaborative_weight)))
        for event in (interactions or []):
            if event.action == "view" and event.destination_id in self._id_to_idx:
                view_weights[event.destination_id] = min(
                    1.0, view_weights.get(event.destination_id, 0.0) + 0.15
                )

        # Browsing is a weak positive signal; ratings carry substantially more
        # weight, while low ratings subtract similarity to the same features.
        signals = []
        for rating in ratings:
            strength = (float(rating.rating) - 3.0) / 2.0
            signals.append((rating.destination_id, strength * 2.0))
        for dest_id, weight in view_weights.items():
            if dest_id not in rated_ids:
                signals.append((dest_id, weight))
        if not signals:
            return {}

        labels = {5: "Sangat disukai", 4: "Disukai", 3: "Netral", 2: "Kurang disukai", 1: "Kurang disukai"}
        buckets = {}
        for rating in ratings:
            score = float(rating.rating)
            bucket = 5 if score == 5 else 4 if score == 4 else 3 if score == 3 else 2
            buckets.setdefault(bucket, []).append(rating)

        groups = {}
        for bucket, anchors in buckets.items():
            # Cohort relevance is driven by similarity to its own personal
            # ratings; negative cohorts explain avoidance preferences.
            weights = [(r.destination_id, max(0.25, abs(float(r.rating) - 3.0)))
                       for r in anchors]
            scores = np.zeros(len(self._df), dtype=float)
            total_weight = sum(w for _, w in weights) or 1.0
            for dest_id, weight in weights:
                anchor_sim = self._sim_matrix[self._id_to_idx[dest_id]]
                if bucket == 2:
                    scores += (1.0 - anchor_sim) * weight / total_weight
                else:
                    scores += anchor_sim * weight / total_weight
            # Suppress candidates resembling low-rated destinations.
            for rating in ratings:
                if float(rating.rating) <= 2:
                    scores -= self._sim_matrix[self._id_to_idx[rating.destination_id]] * 0.8
            for dest_id, weight in view_weights.items():
                if dest_id not in rated_ids:
                    scores += self._sim_matrix[self._id_to_idx[dest_id]] * weight
            for dest_id in rated_ids:
                scores[self._id_to_idx[dest_id]] = -1
            order = np.argsort(scores)[::-1]
            if collaborative and collaborative_weight > 0:
                scale = max(float(np.max(scores)), 1e-12)
                content_scores = np.maximum(scores, 0.0) / scale
                scores = (1.0 - collaborative_weight) * content_scores + collaborative_weight * np.array([
                    collaborative.get(int(dest_id), 0.0)
                    for dest_id in self._df["id"]
                ])
                order = np.argsort(scores)[::-1]
            items = []
            for i in order:
                if scores[i] <= 0:
                    continue
                dest_id = int(self._df.iloc[i]["id"])
                reason = ("Menghindari karakteristik wisata yang Anda beri rating rendah"
                          if bucket == 2 else
                          f"Karakteristik serupa dengan wisata yang Anda beri rating {bucket}")
                items.append({"id": dest_id, "score": round(float(scores[i]), 4),
                              "reason": reason,
                              "method": "hybrid" if dest_id in collaborative else "cbf",
                              "score_label": "Skor hybrid" if dest_id in collaborative else
                                  ("Skor personal" if bucket == 2 else "Skor kemiripan")})
                if len(items) >= top_n:
                    break
            if items:
                groups[bucket] = {"title": labels[bucket], "items": items}
        return groups

    # ── Utils ─────────────────────────────────────────────────────────────────

    def _build_reason(self, source_id: int, target_id: int) -> str:
        src_idx = self._id_to_idx.get(source_id)
        tgt_idx = self._id_to_idx.get(target_id)
        if src_idx is None or tgt_idx is None:
            return "Destinasi serupa"

        src = self._df.iloc[src_idx]
        tgt = self._df.iloc[tgt_idx]
        reasons = []

        if src["kategori"] == tgt["kategori"]:
            reasons.append(f"kategori {tgt['kategori']}")
        if src["kabupaten"] == tgt["kabupaten"]:
            reasons.append("kabupaten/kota sama")
        if not reasons:
            reasons.append("karakteristik serupa")

        return "Sama " + " & ".join(reasons)

    @property
    def is_ready(self) -> bool:
        return self._fitted

    def destination_count(self) -> int:
        return len(self._df) if self._df is not None else 0
