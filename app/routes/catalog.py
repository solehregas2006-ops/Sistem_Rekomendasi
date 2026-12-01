"""
app/routes/catalog.py — Katalog wisata, detail, pencarian, filter
"""
from flask import Blueprint, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import func, or_
from app.models.destination import Destination, Category
from app.models.interaction import Favorite, UserInteraction, Rating
from app.services.cbf_service import get_cbf
from app import db

catalog_bp = Blueprint("catalog", __name__)
PER_PAGE   = 12


@catalog_bp.route("/")
def index():
    q         = request.args.get("q", "").strip()
    kategori  = request.args.get("kategori", "")
    kabupaten = request.args.get("kabupaten", "")
    rating_min = request.args.get("rating_min", type=float)
    harga_maks = request.args.get("harga_maks", type=int)
    sort      = request.args.get("sort", "popular")  # popular | rating | nama
    page      = request.args.get("page", 1, type=int)

    query = Destination.query

    if q:
        pattern = f"%{q}%"
        query = query.outerjoin(Destination.category).filter(or_(
            Destination.nama_wisata.ilike(pattern),
            Destination.kabupaten_kota.ilike(pattern),
            Destination.kategori_slug.ilike(pattern),
            Category.nama.ilike(pattern),
        ))
    if kategori:
        query = query.filter(Destination.kategori_slug == kategori)
    if kabupaten:
        query = query.filter(Destination.kabupaten_kota == kabupaten)
    if rating_min is not None and 0 <= rating_min <= 5:
        query = query.filter(Destination.rating.isnot(None),
                             Destination.rating >= rating_min)

    has_price_data = Destination.query.filter(Destination.harga_min.isnot(None)).first() is not None
    if has_price_data and harga_maks is not None and harga_maks >= 0:
        query = query.filter(Destination.harga_min.isnot(None),
                             Destination.harga_min <= harga_maks)

    if sort == "rating":
        query = query.order_by(
            Destination.is_rating_verified.desc(),
            func.coalesce(Destination.rating, -1).desc()
        )
    elif sort == "nama":
        query = query.order_by(Destination.nama_wisata.asc())
    elif sort == "terbaru":
        query = query.order_by(Destination.created_at.desc(), Destination.id.desc())
    elif sort == "popular":
        query = query.order_by(
            func.coalesce(Destination.jumlah_ulasan, -1).desc()
        )
    else:
        query = query.order_by(Destination.nama_wisata.asc())

    pagination  = query.paginate(page=page, per_page=PER_PAGE, error_out=False)
    destinations = pagination.items

    # Only submitted catalog searches are recorded; live-search keystrokes are not.
    if q and current_user.is_authenticated:
        try:
            db.session.add(UserInteraction(
                user_id=current_user.id, destination_id=None,
                action="search", search_query=q[:255],
            ))
            db.session.commit()
        except Exception:
            db.session.rollback()

    # Daftar kabupaten/kota unik untuk filter
    all_kab = [row[0] for row in
               db.session.query(Destination.kabupaten_kota).distinct()
               .order_by(Destination.kabupaten_kota).all()]

    categories = Category.query.order_by(Category.nama).all()

    # Tandai favorit jika login
    fav_ids = set()
    if current_user.is_authenticated:
        fav_ids = {f.destination_id for f in
                   Favorite.query.filter_by(user_id=current_user.id).all()}

    return render_template(
        "catalog/index.html",
        destinations=destinations,
        pagination=pagination,
        categories=categories,
        all_kab=all_kab,
        has_price_data=has_price_data,
        fav_ids=fav_ids,
        q=q, kategori=kategori, kabupaten=kabupaten, sort=sort,
        rating_min=rating_min, harga_maks=harga_maks,
    )


@catalog_bp.route("/<int:dest_id>")
def detail(dest_id: int):
    dest = Destination.query.get_or_404(dest_id)

    # Rekomendasi serupa (CBF)
    cbf     = get_cbf()
    similar = []
    if cbf.is_ready:
        sim_recs = cbf.get_similar(dest_id, top_n=6)
        if sim_recs:
            ids_map  = {r["id"]: r for r in sim_recs}
            sim_dests = Destination.query.filter(
                Destination.id.in_(ids_map.keys())
            ).all()
            similar = [{"dest": d, "reason": ids_map[d.id]["reason"]}
                       for d in sim_dests]

    # Favorit status
    is_fav = False
    user_rating = None
    if current_user.is_authenticated:
        is_fav = bool(Favorite.query.filter_by(
            user_id=current_user.id, destination_id=dest_id).first())
        ur = Rating.query.filter_by(
            user_id=current_user.id, destination_id=dest_id).first()
        user_rating = ur

        # Catat view interaction
        try:
            interaction = UserInteraction(
                user_id=current_user.id,
                destination_id=dest_id,
                action="view"
            )
            db.session.add(interaction)
            db.session.commit()
        except Exception:
            db.session.rollback()

    # Ulasan publik (10 terbaru)
    reviews = (Rating.query
               .filter_by(destination_id=dest_id)
               .filter(Rating.komentar != None, Rating.komentar != "")
               .order_by(Rating.created_at.desc())
               .limit(10).all())

    return render_template(
        "catalog/detail.html",
        dest=dest,
        similar=similar,
        is_fav=is_fav,
        user_rating=user_rating,
        reviews=reviews,
    )
