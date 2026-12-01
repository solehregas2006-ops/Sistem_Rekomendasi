"""
app/routes/rekomendasi.py — Halaman sistem rekomendasi
"""
from flask import Blueprint, render_template, request, jsonify
from flask_login import current_user
from app.models.destination import Destination, Category
from app.models.interaction import Rating, Favorite, UserInteraction
from app.services.cbf_service import get_cbf
from app.services.cf_service  import get_cf
from app.services.hybrid_service import HybridService

rekomendasi_bp = Blueprint("rekomendasi", __name__)
hybrid = HybridService()


@rekomendasi_bp.route("/")
def index():
    categories = Category.query.order_by(Category.nama).all()
    cbf = get_cbf()
    cf  = get_cf()

    # Statistik sistem
    system_info = {
        "cbf_ready":     cbf.is_ready,
        "cbf_dest":      cbf.destination_count(),
        "cf_ready":      cf.is_ready,
        "cf_status":     cf.status_message(),
    }

    # Rekomendasi personal untuk user login
    recs       = []
    recommendation_groups = []
    method_info = {}
    if current_user.is_authenticated:
        user_ratings = Rating.query.filter_by(user_id=current_user.id).all()
        user_interactions = UserInteraction.query.filter_by(user_id=current_user.id).all()
        rated_ids = [r.destination_id for r in user_ratings]
        fav_ids   = [f.destination_id for f in
                     Favorite.query.filter_by(user_id=current_user.id).all()]
        view_ids = [i.destination_id for i in user_interactions
                    if i.action in ("view", "favorite")]
        all_liked = list(set(rated_ids + fav_ids + view_ids))
        profile_ids = list(set(fav_ids + view_ids) - set(rated_ids))

        result = hybrid.get_recommendations(
            user_id=current_user.id,
            liked_ids=profile_ids or None,
            top_n=30,
            exclude_ids=all_liked,
            ratings=user_ratings,
            interactions=user_interactions,
        )
        method_info = result
        collaborative_recs = (
            cf.get_recommendations(current_user.id, top_n=30, exclude_ids=all_liked)
            if result["method_used"] == "hybrid" and result["cf_weight"] > 0 else None
        )

        grouped = cbf.get_personalized_groups(
            user_ratings, user_interactions, top_n=10,
            collaborative_recs=collaborative_recs,
            collaborative_weight=result["cf_weight"],
        )
        for bucket in sorted(grouped, reverse=True):
            group = grouped[bucket]
            ids = [item["id"] for item in group["items"]]
            destinations = {d.id: d for d in Destination.query.filter(Destination.id.in_(ids)).all()}
            recommendation_groups.append({
                "title": group["title"],
                "items": [{"dest": destinations[item["id"]], **item}
                          for item in group["items"] if item["id"] in destinations],
            })

        rec_ids = [r["id"] for r in result["results"]]
        if rec_ids:
            dests_map = {d.id: d for d in
                         Destination.query.filter(Destination.id.in_(rec_ids)).all()}
            recs = [{"dest": dests_map[r["id"]], "score": r["score"],
                     "reason": r["reason"], "method": r["method"]}
                    for r in result["results"] if r["id"] in dests_map]

    # Content-based cold-start: use item content without claiming personal fit.
    if not recs and not recommendation_groups:
        cold_start = cbf.get_cold_start_recommendations(top_n=10)
        cold_ids = [item["id"] for item in cold_start]
        cold_destinations = {d.id: d for d in
                             Destination.query.filter(Destination.id.in_(cold_ids)).all()}
        recs = [{"dest": cold_destinations[item["id"]], "score": item["score"],
                 "reason": item["reason"], "method": "cbf"}
                for item in cold_start if item["id"] in cold_destinations]
        if recs:
            method_info = {"method_used": "cbf_cold_start", "cbf_weight": 1.0,
                           "cf_weight": 0.0}
        else:
            all_dests = Destination.query.all()
            pop = hybrid.popular_destinations(all_dests, top_n=10)
            recs = [{"dest": d, "score": None,
                     "reason": "Destinasi populer berdasarkan data terverifikasi", "method": "popular"}
                    for d in pop]

    return render_template(
        "rekomendasi/index.html",
        recs=recs,
        categories=categories,
        system_info=system_info,
        method_info=method_info,
        recommendation_groups=recommendation_groups,
    )


@rekomendasi_bp.route("/berdasarkan-kategori")
def by_category():
    kategori   = request.args.get("kategori", "")
    top_n      = request.args.get("n", 10, type=int)

    categories = Category.query.order_by(Category.nama).all()
    cbf        = get_cbf()

    all_dests  = Destination.query.all()
    pop        = hybrid.popular_destinations(all_dests, top_n=top_n,
                                              kategori=kategori or None)
    recs = [{"dest": d, "score": None,
             "reason": f"Populer di kategori {d.kategori_slug}", "method": "popular"}
            for d in pop]

    return render_template(
        "rekomendasi/by_category.html",
        recs=recs,
        categories=categories,
        selected_kategori=kategori,
    )
