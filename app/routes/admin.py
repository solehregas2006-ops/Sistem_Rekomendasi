"""
app/routes/admin.py — Dashboard admin
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, jsonify
from flask_login import login_required, current_user
from functools import wraps
from datetime import date, datetime, time, timedelta
from app import db
from app.models.destination import Destination, Category
from app.models.user import User
from app.models.interaction import Rating, Favorite, UserInteraction

admin_bp = Blueprint("admin", __name__)


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            abort(403)
        return f(*args, **kwargs)
    return login_required(decorated)


# ── Dashboard ─────────────────────────────────────────────────────────────────

@admin_bp.route("/")
@admin_required
def dashboard():
    from sqlalchemy import func
    stats = {
        "total_dest":    Destination.query.count(),
        "total_users":   User.query.count(),
        "total_ratings": Rating.query.count(),
        "total_favs":    Favorite.query.count(),
        "total_interactions": UserInteraction.query.count(),
        "rated_destinations": (db.session.query(func.count(func.distinct(Rating.destination_id))).scalar() or 0),
    }
    # Distribusi kategori
    cat_dist = {label or "Tidak dikategorikan": count for label, count in
                db.session.query(Destination.kategori_slug,
                                 func.count(Destination.id))
                .group_by(Destination.kategori_slug).all()}
    # Data kualitas
    quality_dist = {label or "Tidak tersedia": count for label, count in
                    db.session.query(Destination.data_quality,
                                     func.count(Destination.id))
                    .group_by(Destination.data_quality).all()}

    rating_dist = {str(value): 0 for value in range(1, 6)}
    for value, count in db.session.query(Rating.rating, func.count(Rating.id)).group_by(Rating.rating).all():
        label = format(float(value), "g")
        rating_dist[label] = count

    today = date.today()
    first_day = today - timedelta(days=29)
    since = datetime.combine(first_day, time.min)
    activity_rows = (db.session.query(
        func.date(UserInteraction.created_at),
        func.count(UserInteraction.id),
        func.count(func.distinct(UserInteraction.user_id)),
    ).filter(UserInteraction.created_at >= since)
     .group_by(func.date(UserInteraction.created_at)).all())
    activity_by_day = {
        day.isoformat() if hasattr(day, "isoformat") else str(day): (events, users)
        for day, events, users in activity_rows
    }
    activity_labels = [(first_day + timedelta(days=offset)).isoformat() for offset in range(30)]
    activity_interactions = [activity_by_day.get(day, (0, 0))[0] for day in activity_labels]
    activity_users = [activity_by_day.get(day, (0, 0))[1] for day in activity_labels]

    from app.services.cbf_service import get_cbf
    from app.services.cf_service  import get_cf
    cbf = get_cbf()
    cf  = get_cf()
    # Re-read actual persisted ratings so dashboard status reflects current data.
    cf.fit(Rating.query.all())

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        cat_dist=cat_dist,
        quality_dist=quality_dist,
        rating_dist=rating_dist,
        activity_labels=activity_labels,
        activity_interactions=activity_interactions,
        activity_users=activity_users,
        cbf_ready=cbf.is_ready,
        cf_ready=cf.is_ready,
        cf_status=cf.status_message(),
    )


@admin_bp.route("/evaluasi-rekomendasi")
@admin_required
def recommendation_evaluation():
    from app.services.evaluation_service import evaluate_recommenders
    report = evaluate_recommenders(
        Rating.query.order_by(Rating.created_at, Rating.id).all(),
        Destination.query.order_by(Destination.id).all(),
        k=10,
    )
    return render_template("admin/recommendation_evaluation.html", report=report)


# ── Destinasi CRUD ────────────────────────────────────────────────────────────

@admin_bp.route("/destinasi")
@admin_required
def dest_list():
    page  = request.args.get("page", 1, type=int)
    q     = request.args.get("q", "")
    query = Destination.query
    if q:
        query = query.filter(Destination.nama_wisata.ilike(f"%{q}%"))
    pagination = query.order_by(Destination.id).paginate(page=page, per_page=20, error_out=False)
    return render_template("admin/dest_list.html", pagination=pagination, q=q)


@admin_bp.route("/destinasi/tambah", methods=["GET", "POST"])
@admin_required
def dest_add():
    categories = Category.query.order_by(Category.nama).all()
    if request.method == "POST":
        d = _form_to_dest(request.form, Destination())
        db.session.add(d)
        try:
            db.session.commit()
            flash(f"Destinasi '{d.nama_wisata}' berhasil ditambahkan.", "success")
            # Rebuild CBF
            _rebuild_cbf()
            return redirect(url_for("admin.dest_list"))
        except Exception as e:
            db.session.rollback()
            flash(f"Gagal menyimpan: {e}", "danger")
    return render_template("admin/dest_form.html", dest=None, categories=categories)


@admin_bp.route("/destinasi/edit/<int:dest_id>", methods=["GET", "POST"])
@admin_required
def dest_edit(dest_id: int):
    dest = Destination.query.get_or_404(dest_id)
    categories = Category.query.order_by(Category.nama).all()
    if request.method == "POST":
        _form_to_dest(request.form, dest)
        try:
            db.session.commit()
            flash(f"Destinasi '{dest.nama_wisata}' berhasil diperbarui.", "success")
            _rebuild_cbf()
            return redirect(url_for("admin.dest_list"))
        except Exception as e:
            db.session.rollback()
            flash(f"Gagal menyimpan: {e}", "danger")
    return render_template("admin/dest_form.html", dest=dest, categories=categories)


@admin_bp.route("/destinasi/hapus/<int:dest_id>", methods=["POST"])
@admin_required
def dest_delete(dest_id: int):
    dest = Destination.query.get_or_404(dest_id)
    nama = dest.nama_wisata
    db.session.delete(dest)
    db.session.commit()
    _rebuild_cbf()
    flash(f"Destinasi '{nama}' berhasil dihapus.", "warning")
    return redirect(url_for("admin.dest_list"))


# ── Users ─────────────────────────────────────────────────────────────────────

@admin_bp.route("/pengguna")
@admin_required
def user_list():
    page  = request.args.get("page", 1, type=int)
    users = User.query.order_by(User.created_at.desc()).paginate(
        page=page, per_page=20, error_out=False)
    return render_template("admin/user_list.html", pagination=users)


@admin_bp.route("/pengguna/toggle-active/<int:user_id>", methods=["POST"])
@admin_required
def toggle_user_active(user_id: int):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash("Tidak dapat menonaktifkan akun Anda sendiri.", "danger")
        return redirect(url_for("admin.user_list"))
    user.is_active = not user.is_active
    db.session.commit()
    status = "diaktifkan" if user.is_active else "dinonaktifkan"
    flash(f"Akun {user.username} berhasil {status}.", "success")
    return redirect(url_for("admin.user_list"))


# ── Rebuild ML ────────────────────────────────────────────────────────────────

@admin_bp.route("/rebuild-cbf", methods=["POST"])
@admin_required
def rebuild_cbf_route():
    n = _rebuild_cbf()
    flash(f"CBF berhasil di-rebuild dengan {n} destinasi.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/rebuild-cf", methods=["POST"])
@admin_required
def rebuild_cf_route():
    from app.services.cf_service import get_cf, reset_cf
    ratings = Rating.query.all()
    reset_cf()
    status = get_cf().fit(ratings)
    if status["ready"]:
        flash(f"CF berhasil di-rebuild. {status['reason']}", "success")
    else:
        flash(f"CF belum bisa aktif: {status['reason']}", "warning")
    return redirect(url_for("admin.dashboard"))


# ── Helpers ───────────────────────────────────────────────────────────────────

def _form_to_dest(form, dest: Destination) -> Destination:
    dest.nama_wisata      = form.get("nama_wisata", "").strip()
    dest.kabupaten_kota   = form.get("kabupaten_kota", "").strip()
    dest.alamat           = form.get("alamat", "").strip() or None
    dest.kategori_slug    = form.get("kategori_slug", "").strip()
    dest.deskripsi        = form.get("deskripsi", "").strip() or None
    dest.harga_tiket      = form.get("harga_tiket", "").strip() or None
    dest.fasilitas        = form.get("fasilitas", "").strip() or None
    dest.jam_operasional  = form.get("jam_operasional", "").strip() or None
    dest.website_resmi    = form.get("website_resmi", "").strip() or None
    try:
        dest.rating       = float(form.get("rating")) if form.get("rating") else None
    except ValueError:
        pass
    try:
        dest.access_score = int(form.get("access_score")) if form.get("access_score") else None
        dest.access_label = ["", "Sangat Sulit", "Sulit", "Cukup", "Mudah", "Sangat Mudah"][
            dest.access_score or 0]
    except (ValueError, IndexError):
        pass
    try:
        dest.latitude  = float(form.get("latitude"))  if form.get("latitude")  else None
        dest.longitude = float(form.get("longitude")) if form.get("longitude") else None
    except ValueError:
        pass

    # Link category
    cat = Category.query.filter_by(slug=dest.kategori_slug).first()
    dest.category_id = cat.id if cat else None
    return dest


def _rebuild_cbf() -> int:
    from app.services.cbf_service import get_cbf, reset_cbf
    dests = Destination.query.all()
    reset_cbf()
    get_cbf().fit(dests)
    return len(dests)
