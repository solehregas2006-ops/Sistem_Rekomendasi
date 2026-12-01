"""Item based collaborative filtering from observed user ratings.

Item similarity is cosine similarity over ratings centered at neutral (3).
Pairs need multiple co-raters; missing ratings are never imputed as zero.
"""
from __future__ import annotations

import logging
import numpy as np
from flask import has_app_context

logger = logging.getLogger(__name__)
# Adaptive CF thresholds. A model may be attempted from as little as one
# rating-bearing user, but item similarity needs a real co-rating pair:
# with a single user every pair shares that one rater (weak but genuine
# evidence); once two or more users exist, pairs need two co-raters.
MIN_USERS = 1
MIN_RATINGS = 4
MIN_CO_RATERS = 2
MATURITY_USERS = 10
MATURITY_RATINGS = 40

_cf_instance: "CFService | None" = None


def get_cf() -> "CFService":
    global _cf_instance
    if _cf_instance is None:
        _cf_instance = CFService()
        if has_app_context():
            try:
                from app.models.interaction import Rating
                _cf_instance.fit(Rating.query.all())
            except Exception as exc:
                # Keep CBF available if the database is not initialized or is
                # temporarily unreachable; the admin status will be rebuilt on
                # dashboard load and can be refreshed explicitly.
                logger.warning("CF belum dapat membaca rating database: %s", exc)
    return _cf_instance


def reset_cf():
    global _cf_instance
    _cf_instance = None


class CFService:
    """Collaborative recommendation using co-rated item neighborhoods."""

    def __init__(self):
        self._user_map: dict[int, int] = {}
        self._item_map: dict[int, int] = {}
        self._rev_item: dict[int, int] = {}
        self._matrix: np.ndarray | None = None
        self._similarity: np.ndarray | None = None
        self._predicted: np.ndarray | None = None
        self._fitted = False
        self._n_users = 0
        self._n_ratings = 0
        self._n_pairs = 0
        self._reason = "Belum ada data rating pengguna."

    def fit(self, ratings: list) -> dict:
        self.__init__()
        valid_ratings = []
        for rating in ratings or ():
            try:
                value = float(getattr(rating, "rating", 0) or 0)
            except (TypeError, ValueError):
                continue
            if 1.0 <= value <= 5.0:
                valid_ratings.append(rating)
        ratings = valid_ratings
        if not ratings:
            self._reason = "CF belum tersedia: tidak ada rating aktual valid (skala 1–5)."
            return self._status()

        user_ids = sorted({int(r.user_id) for r in ratings})
        item_ids = sorted({int(r.destination_id) for r in ratings})
        self._n_users, self._n_ratings = len(user_ids), len(ratings)
        if self._n_users < MIN_USERS or self._n_ratings < MIN_RATINGS:
            self._reason = (f"Data CF belum cukup untuk mencoba model: perlu sedikitnya "
                            f"{MIN_USERS} pengguna dan {MIN_RATINGS} rating valid; "
                            f"tersedia {self._n_users} pengguna dan {self._n_ratings} rating. "
                            "Hybrid memakai fallback CBF.")
            return self._status()

        # Adaptive co-rater threshold. Every similarity must come from real
        # co-ratings. With 1-2 users a single shared rater is the strongest
        # evidence available (weak but genuine); with 3+ users each pair
        # needs two distinct co-raters as usual. Hybrid confidence keeps
        # scaling the contribution down while evidence is thin.
        co_raters_needed = MIN_CO_RATERS if self._n_users >= 3 else 1

        self._user_map = {uid: idx for idx, uid in enumerate(user_ids)}
        self._item_map = {iid: idx for idx, iid in enumerate(item_ids)}
        self._rev_item = {idx: iid for iid, idx in self._item_map.items()}
        matrix = np.zeros((len(user_ids), len(item_ids)), dtype=np.float32)
        for rating in ratings:
            matrix[self._user_map[int(rating.user_id)],
                   self._item_map[int(rating.destination_id)]] = float(rating.rating)

        # Center at 3: positive ratings support an item, negative ratings oppose it,
        # and a neutral rating contributes no direction. Zero means missing.
        deviations = np.where(matrix > 0, matrix - 3.0, 0.0)
        similarity = np.zeros((len(item_ids), len(item_ids)), dtype=np.float32)
        valid_pairs = 0
        for left in range(len(item_ids)):
            for right in range(left + 1, len(item_ids)):
                overlap = (matrix[:, left] > 0) & (matrix[:, right] > 0)
                if int(overlap.sum()) < co_raters_needed:
                    continue
                a, b = deviations[overlap, left], deviations[overlap, right]
                denom = float(np.linalg.norm(a) * np.linalg.norm(b))
                if denom <= 1e-12:
                    continue
                score = float(np.dot(a, b) / denom)
                similarity[left, right] = similarity[right, left] = score
                valid_pairs += 1

        self._n_pairs = valid_pairs
        if valid_pairs == 0:
            self._reason = ("CF belum dapat menghitung kemiripan: belum ada pasangan "
                            "destinasi yang memiliki pengguna penilai bersama.")
            return self._status()

        predicted = np.full(matrix.shape, 3.0, dtype=np.float32)
        for user_idx in range(len(user_ids)):
            rated = np.flatnonzero(matrix[user_idx] > 0)
            for candidate_idx in range(len(item_ids)):
                if matrix[user_idx, candidate_idx] > 0 or not len(rated):
                    continue
                weights = similarity[candidate_idx, rated]
                evidence = np.abs(weights) > 1e-8
                if not evidence.any():
                    continue
                weights = weights[evidence]
                source_items = rated[evidence]
                preference = float(np.dot(weights, deviations[user_idx, source_items]) /
                                   np.abs(weights).sum())
                predicted[user_idx, candidate_idx] = np.clip(3.0 + preference, 1.0, 5.0)

        self._matrix = matrix
        self._similarity = similarity
        self._predicted = predicted
        self._fitted = True
        if self._n_users < 2:
            self._reason = (f"CF aktif ( tahap awal ): {self._n_users} pengguna, "
                            f"{self._n_ratings} rating, {self._n_pairs} pasangan item. "
                            "Bukti masih terbatas pada penilaian satu pengguna; "
                            "kontribusi hybrid tetap kecil dan meningkat seiring data.")
        elif self._n_users < 3:
            self._reason = (f"CF aktif ( tahap awal ): {self._n_users} pengguna, "
                            f"{self._n_ratings} rating, {self._n_pairs} pasangan item. "
                            "Kemiripan dihitung dari penilaian bersama yang tersedia; "
                            "kontribusi hybrid meningkat seiring bertambahnya pengguna.")
        else:
            self._reason = (f"CF aktif: {self._n_users} pengguna, {self._n_ratings} rating, "
                            f"{self._n_pairs} pasangan item yang memiliki co-rater.")
        logger.info(self._reason)
        return self._status()

    def _status(self) -> dict:
        return {"ready": self._fitted, "reason": self._reason,
                "n_users": self._n_users, "n_ratings": self._n_ratings,
                "n_item_pairs": self._n_pairs}

    def get_recommendations(self, user_id: int, top_n: int = 10,
                            exclude_ids: list[int] | None = None) -> list[dict]:
        if not self._fitted or self._matrix is None or self._predicted is None:
            return []
        user_idx = self._user_map.get(int(user_id))
        if user_idx is None:
            return []
        rated_indices = np.flatnonzero(self._matrix[user_idx] > 0)
        excluded = set(exclude_ids or ())
        excluded.update(self._rev_item[idx] for idx in rated_indices)

        candidates = []
        for item_idx, dest_id in self._rev_item.items():
            prediction = float(self._predicted[user_idx, item_idx])
            if dest_id in excluded or prediction <= 3.0:
                continue
            candidates.append((dest_id, prediction))
        candidates.sort(key=lambda row: row[1], reverse=True)

        results = []
        for dest_id, prediction in candidates[:max(0, top_n)]:
            results.append({
                "id": dest_id,
                "score": round(min(1.0, max(0.0, (prediction - 3.0) / 2.0)), 4),
                "predicted_rating": round(prediction, 3),
                "reason": "Pola rating pengguna lain pada destinasi serupa mendukung pilihan ini",
                "method": "cf",
            })
        return results

    def rating_count_for_user(self, user_id: int) -> int:
        idx = self._user_map.get(int(user_id))
        if idx is None or self._matrix is None:
            return 0
        return int(np.count_nonzero(self._matrix[idx] > 0))

    @property
    def is_ready(self) -> bool:
        return self._fitted

    def status_message(self) -> str:
        return self._reason
