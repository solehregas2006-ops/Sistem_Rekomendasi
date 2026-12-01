"""
app/routes/main.py — Beranda dan halaman statis
"""
from flask import Blueprint, render_template
from flask_login import current_user
from app.models.destination import Destination, Category
from app.services.hybrid_service import HybridService
from app.services.cbf_service import get_cbf
from app import db

main_bp = Blueprint("main", __name__)
hybrid  = HybridService()


@main_bp.route("/")
def index():
    # Statistik
    total_dest   = Destination.query.count()
    total_cat    = Category.query.count()

    # Kategori untuk filter
    categories = Category.query.order_by(Category.nama).all()

    # Destinasi populer (top 8 by jumlah_ulasan, hanya terverifikasi)
    popular = (
        Destination.query
        .filter(Destination.is_rating_verified == True)
        .order_by(Destination.jumlah_ulasan.desc())
        .limit(8)
        .all()
    )

    # Rekomendasi personal atau populer
    recs = []
    cf_note = ""
    if current_user.is_authenticated:
        from app.models.interaction import Rating, Favorite, UserInteraction
        ratings = Rating.query.filter_by(user_id=current_user.id).all()
        rating_ids = [r.destination_id for r in ratings]
        fav_ids   = [f.destination_id for f in
                     Favorite.query.filter_by(user_id=current_user.id).all()]
        interactions = UserInteraction.query.filter_by(user_id=current_user.id).all()
        viewed_ids = [event.destination_id for event in interactions
                      if event.action in ("view", "favorite")]
        all_liked = list(set(rating_ids + fav_ids + viewed_ids))
        profile_ids = list(set(fav_ids + viewed_ids) - set(rating_ids))

        from app.services.cf_service  import get_cf
        cbf = get_cbf()
        cf  = get_cf()
        if cbf.is_ready:
            result = hybrid.get_recommendations(
                user_id=current_user.id,
                liked_ids=profile_ids or None,
                top_n=8,
                exclude_ids=all_liked,
                ratings=ratings,
                interactions=interactions,
            )
            rec_ids = [r["id"] for r in result["results"]]
            cf_note = result["cf_status"] if result["method_used"] != "hybrid" else ""
            if rec_ids:
                recs_map = {d.id: d for d in
                            Destination.query.filter(Destination.id.in_(rec_ids)).all()}
                recs = [{"dest": recs_map[r["id"]], "reason": r["reason"], "method": r["method"]}
                        for r in result["results"] if r["id"] in recs_map]

    if not recs:
        cbf = get_cbf()
        cold_start = cbf.get_cold_start_recommendations(top_n=8) if cbf.is_ready else []
        cold_ids = [item["id"] for item in cold_start]
        cold_map = {d.id: d for d in
                    Destination.query.filter(Destination.id.in_(cold_ids)).all()}
        recs = [{"dest": cold_map[item["id"]], "reason": item["reason"], "method": "cbf"}
                for item in cold_start if item["id"] in cold_map]
        if not recs:
            all_dests = Destination.query.all()
            pop_recs  = hybrid.popular_destinations(all_dests, top_n=8)
            recs = [{"dest": d, "reason": "Destinasi populer di Jawa Timur", "method": "popular"}
                    for d in pop_recs]

    return render_template(
        "index.html",
        categories=categories,
        popular=popular,
        recs=recs,
        cf_note=cf_note,
        total_dest=total_dest,
        total_cat=total_cat,
        total_kab=38,
    )


@main_bp.route("/tentang")
def tentang():
    return render_template("tentang.html")
