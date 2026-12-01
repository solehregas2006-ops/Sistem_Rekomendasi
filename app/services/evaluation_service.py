"""Leakage-aware offline evaluation using only persisted user ratings."""
from __future__ import annotations

from collections import defaultdict
from math import ceil, log2

from app.services.cbf_service import CBFService
from app.services.cf_service import CFService
from app.services.hybrid_service import HybridService

MIN_EVAL_USERS = 5
MIN_RELEVANT_TEST = 5
RELEVANT_RATING = 4.0


def evaluate_recommenders(ratings, destinations, k=10) -> dict:
    """Per-user temporal holdout; held-out ratings never enter any fit/profile."""
    k = max(1, int(k))
    by_user = defaultdict(list)
    for rating in ratings:
        by_user[int(rating.user_id)].append(rating)
    for user_ratings in by_user.values():
        user_ratings.sort(key=lambda r: (r.created_at is not None,
                                        r.created_at, int(r.id or 0)))

    training, testing = [], defaultdict(list)
    eligible_users = []
    for user_id, user_ratings in by_user.items():
        if len(user_ratings) < 3:
            continue
        holdout_size = min(len(user_ratings) - 2,
                           max(1, ceil(len(user_ratings) * 0.2)))
        eligible_users.append(user_id)
        training.extend(user_ratings[:-holdout_size])
        testing[user_id].extend(user_ratings[-holdout_size:])

    relevant_count = sum(float(r.rating) >= RELEVANT_RATING
                         for rows in testing.values() for r in rows)
    train_cbf = CBFService()
    train_cbf.fit(destinations)
    train_cf = CFService()
    cf_status = train_cf.fit(training)
    hybrid = HybridService()

    model_lists = {"cbf": defaultdict(list), "cf": defaultdict(list),
                   "hybrid": defaultdict(list)}
    test_relevant = {}
    for user_id in eligible_users:
        user_train = [r for r in training if int(r.user_id) == user_id]
        excluded = [int(r.destination_id) for r in user_train]
        relevant = {int(r.destination_id) for r in testing[user_id]
                    if float(r.rating) >= RELEVANT_RATING}
        test_relevant[user_id] = relevant

        cbf_recs = train_cbf.get_recommendations_for_user_ratings(
            user_train, top_n=k, exclude_ids=excluded)
        cf_recs = train_cf.get_recommendations(user_id, top_n=k,
                                               exclude_ids=excluded)
        hybrid_result = hybrid.get_recommendations(
            user_id=user_id, ratings=user_train, top_n=k, exclude_ids=excluded,
            cbf_service=train_cbf, cf_service=train_cf)
        model_lists["cbf"][user_id] = [int(row["id"]) for row in cbf_recs]
        model_lists["cf"][user_id] = [int(row["id"]) for row in cf_recs]
        model_lists["hybrid"][user_id] = [int(row["id"])
                                          for row in hybrid_result["results"]]

    enough_data = (len(eligible_users) >= MIN_EVAL_USERS and
                   relevant_count >= MIN_RELEVANT_TEST)
    model_results = {}
    catalog_size = len(destinations)
    for name, recommendations in model_lists.items():
        all_recommended = {item for rows in recommendations.values() for item in rows}
        coverage = (len(all_recommended) / catalog_size
                    if catalog_size and eligible_users else None)
        if name == "cf" and not cf_status["ready"]:
            coverage = None
        model_results[name] = {
            "precision_at_k": None,
            "recall_at_k": None,
            "f1_at_k": None,
            "ndcg_at_k": None,
            "coverage": round(coverage, 4) if coverage is not None else None,
            "recommended_items": len(all_recommended),
            "status": "ready" if enough_data else "insufficient_data",
        }

        if name == "cf" and not cf_status["ready"]:
            model_results[name]["status"] = "cf_unavailable"
        if not enough_data or (name == "cf" and not cf_status["ready"]):
            continue

        precision_values, recall_values, f1_values, ndcg_values = [], [], [], []
        for user_id, relevant in test_relevant.items():
            if not relevant:
                continue
            ranked = recommendations.get(user_id, [])[:k]
            hits = sum(item in relevant for item in ranked)
            precision = hits / k
            recall = hits / len(relevant)
            f1 = (2 * precision * recall / (precision + recall)
                  if precision + recall else 0.0)
            dcg = sum(1.0 / log2(position + 2)
                      for position, item in enumerate(ranked) if item in relevant)
            idcg = sum(1.0 / log2(position + 2)
                       for position in range(min(len(relevant), k)))
            precision_values.append(precision)
            recall_values.append(recall)
            f1_values.append(f1)
            ndcg_values.append(dcg / idcg if idcg else 0.0)

        if precision_values:
            model_results[name].update({
                "precision_at_k": round(sum(precision_values) / len(precision_values), 4),
                "recall_at_k": round(sum(recall_values) / len(recall_values), 4),
                "f1_at_k": round(sum(f1_values) / len(f1_values), 4),
                "ndcg_at_k": round(sum(ndcg_values) / len(ndcg_values), 4),
                "metric_users": len(precision_values),
                "status": "evaluated",
            })
        else:
            model_results[name]["status"] = "no_relevant_test_ratings"

    reason = (f"Evaluasi butuh minimal {MIN_EVAL_USERS} pengguna dengan ≥3 rating "
              f"dan {MIN_RELEVANT_TEST} rating relevan (rating ≥{RELEVANT_RATING:g}) di data uji. "
              f"Saat ini: {len(eligible_users)} pengguna fold, {len(training)} rating training, "
              f"{relevant_count} rating relevan di testing.")
    return {
        "k": k,
        "relevant_rating_threshold": RELEVANT_RATING,
        "n_database_ratings": len(ratings),
        "n_users_with_ratings": len(by_user),
        "n_eval_users": len(eligible_users),
        "n_train_ratings": len(training),
        "n_test_ratings": sum(map(len, testing.values())),
        "n_relevant_test_ratings": relevant_count,
        "cf_training_status": cf_status,
        "metrics_available": enough_data,
        "limitation": None if enough_data else reason,
        "models": model_results,
        "split": "Temporal per-user holdout; newest 20% held out, with at least 2 training ratings per user.",
    }
