"""Weighted hybrid recommendation combining content and item-CF evidence."""
from __future__ import annotations

import logging
from flask import current_app

from app.services.cbf_service import get_cbf
from app.services.cf_service import get_cf, MATURITY_RATINGS, MATURITY_USERS

logger = logging.getLogger(__name__)


class HybridService:
    def get_recommendations(self, user_id: int | None, destination_id: int | None = None,
                            liked_ids: list[int] | None = None,
                            top_n: int = 10, exclude_ids: list[int] | None = None,
                            ratings=None, interactions=None, cbf_service=None,
                            cf_service=None) -> dict:
        """Rank candidates from CBF and CF; accept local models for leak-free eval."""
        base_cbf_weight = float(current_app.config.get("CBF_ALPHA", 0.6))
        base_cbf_weight = min(1.0, max(0.0, base_cbf_weight))
        cbf = cbf_service or get_cbf()
        cf = cf_service or get_cf()
        excluded = set(exclude_ids or ())
        cbf_recs = []

        if destination_id is not None:
            cbf_recs = cbf.get_similar(destination_id, top_n=top_n * 3,
                                       exclude_ids=list(excluded))
        elif ratings is not None:
            cbf_recs = cbf.get_recommendations_for_user_ratings(
                ratings, interactions=interactions, top_n=top_n * 3,
                exclude_ids=list(excluded))
            if not cbf_recs and liked_ids:
                cbf_recs = cbf.get_recommendations_for_user_profile(
                    liked_ids, top_n=top_n * 3, exclude_ids=list(excluded))
            if not cbf_recs:
                cbf_recs = cbf.get_cold_start_recommendations(
                    top_n=top_n * 3, exclude_ids=list(excluded))
        elif liked_ids:
            cbf_recs = cbf.get_recommendations_for_user_profile(
                liked_ids, top_n=top_n * 3, exclude_ids=list(excluded))
        else:
            cbf_recs = cbf.get_cold_start_recommendations(
                top_n=top_n * 3, exclude_ids=list(excluded))

        cbf_scores = {int(rec["id"]): float(rec["score"]) for rec in cbf_recs}
        cf_status = cf.status_message()
        cf_recs = (cf.get_recommendations(user_id, top_n=top_n * 3,
                                          exclude_ids=list(excluded))
                   if user_id is not None and cf.is_ready else [])
        cf_scores = {int(rec["id"]): float(rec["score"]) for rec in cf_recs}

        cf_available = bool(cf_scores)
        if not cbf_scores and not cf_scores:
            return {"results": [], "method_used": "none", "cf_status": cf_status,
                    "alpha": base_cbf_weight, "cbf_weight": 0.0, "cf_weight": 0.0}

        # CF's influence grows with both actual training evidence and this
        # user's history. A cold/new user therefore receives content-only ranks.
        if cf_available and cbf_scores:
            history_confidence = min(1.0, cf.rating_count_for_user(user_id) / 3.0)
            # Confidence ramps from early CF readiness to a larger, stable
            # evidence target. Readiness still requires valid co-rated pairs.
            data_confidence = min(
                1.0,
                cf._n_users / float(MATURITY_USERS),
                cf._n_ratings / float(MATURITY_RATINGS),
            )
            cf_weight = (1.0 - base_cbf_weight) * history_confidence * data_confidence
            cbf_weight = 1.0 - cf_weight
        elif cf_available:
            cbf_weight, cf_weight = 0.0, 1.0
        else:
            cbf_weight, cf_weight = 1.0, 0.0

        cbf_norm = _normalize(cbf_scores)
        cf_norm = _normalize(cf_scores)
        item_ids = set(cbf_scores) | set(cf_scores)
        scores = {
            item_id: cbf_weight * cbf_norm.get(item_id, 0.0)
                     + cf_weight * cf_norm.get(item_id, 0.0)
            for item_id in item_ids
        }
        ranked_ids = sorted(item_ids, key=lambda item_id: (-scores[item_id], item_id))[:max(0, top_n)]

        cbf_by_id = {int(rec["id"]): rec for rec in cbf_recs}
        cf_by_id = {int(rec["id"]): rec for rec in cf_recs}
        results = []
        for item_id in ranked_ids:
            in_cbf, in_cf = item_id in cbf_by_id, item_id in cf_by_id
            if in_cbf and in_cf:
                method = "hybrid"
                reason = f"CBF: {cbf_by_id[item_id]['reason']}; CF: pola rating pengguna serupa"
            elif in_cf:
                method = "cf"
                reason = cf_by_id[item_id]["reason"]
            else:
                method = "cbf"
                reason = cbf_by_id[item_id]["reason"]
            results.append({"id": item_id, "score": round(scores[item_id], 4),
                            "reason": reason, "method": method,
                            "cbf_score": round(cbf_norm.get(item_id, 0.0), 4),
                            "cf_score": round(cf_norm.get(item_id, 0.0), 4) if in_cf else None})

        if cf_available and cbf_scores:
            method_used = "hybrid"
        elif cf_available:
            method_used = "cf_only"
        else:
            method_used = "cbf_fallback"
        return {"results": results, "method_used": method_used,
                "cf_status": cf_status, "alpha": round(cbf_weight, 4),
                "cbf_weight": round(cbf_weight, 4), "cf_weight": round(cf_weight, 4)}

    def popular_destinations(self, destinations: list, top_n: int = 10,
                             kategori: str | None = None) -> list:
        candidates = [d for d in destinations if d.is_rating_verified]
        if kategori:
            candidates = [d for d in candidates if d.kategori_slug == kategori]
        if not candidates:
            candidates = destinations
        ranked = sorted(candidates, key=lambda d: (d.jumlah_ulasan or 0), reverse=True)
        return ranked[:top_n]


def _normalize(scores: dict[int, float]) -> dict[int, float]:
    if not scores:
        return {}
    low, high = min(scores.values()), max(scores.values())
    if high == low:
        return {key: 1.0 for key in scores}
    return {key: (value - low) / (high - low) for key, value in scores.items()}
