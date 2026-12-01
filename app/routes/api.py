"""
app/routes/api.py — JSON API untuk AJAX (pencarian, rekomendasi, favorit)
"""
from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required
from sqlalchemy import func, or_
from app.models.destination import Destination, Category
from app.services.cbf_service import get_cbf
from app.services.hybrid_service import HybridService

api_bp = Blueprint("api", __name__)
hybrid = HybridService()


@api_bp.route("/search")
def search():
    q     = request.args.get("q", "").strip()
    limit = max(1, min(request.args.get("limit", 10, type=int), 50))
    if not q or len(q) < 2:
        return jsonify([])
    pattern = f"%{q}%"
    results = (Destination.query
               .outerjoin(Destination.category)
               .filter(or_(
                   Destination.nama_wisata.ilike(pattern),
                   Destination.kabupaten_kota.ilike(pattern),
                   Destination.kategori_slug.ilike(pattern),
                   Category.nama.ilike(pattern),
               ))
               .order_by(func.coalesce(Destination.jumlah_ulasan, -1).desc())
               .limit(limit).all())
    return jsonify([d.to_dict() for d in results])


@api_bp.route("/destinasi/<int:dest_id>")
def dest_detail(dest_id: int):
    d = Destination.query.get_or_404(dest_id)
    return jsonify(d.to_dict())


@api_bp.route("/rekomendasi/serupa/<int:dest_id>")
def similar(dest_id: int):
    cbf = get_cbf()
    if not cbf.is_ready:
        return jsonify({"error": "CBF belum siap."}), 503
    recs = cbf.get_similar(dest_id, top_n=6)
    ids  = [r["id"] for r in recs]
    if not ids:
        return jsonify([])
    dests_map = {d.id: d.to_dict() for d in
                 Destination.query.filter(Destination.id.in_(ids)).all()}
    return jsonify([{**dests_map[r["id"]], "reason": r["reason"]}
                    for r in recs if r["id"] in dests_map])


@api_bp.route("/kategori")
def kategori_list():
    cats = Category.query.order_by(Category.nama).all()
    return jsonify([{"id": c.id, "nama": c.nama, "slug": c.slug} for c in cats])


@api_bp.route("/stats")
def stats():
    from app import db
    from sqlalchemy import func
    cat_counts = dict(
        db.session.query(Destination.kategori_slug, func.count(Destination.id))
        .group_by(Destination.kategori_slug).all()
    )
    return jsonify({
        "total_destinasi": Destination.query.count(),
        "per_kategori": cat_counts,
    })
