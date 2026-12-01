"""
app/routes/user.py — Profil, Favorit, Rating pengguna
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from decimal import Decimal, InvalidOperation
from sqlalchemy.exc import IntegrityError
from app import db
from app.models.destination import Destination
from app.models.interaction import Rating, RatingHistory, Favorite, UserInteraction

user_bp = Blueprint("user", __name__)

AVATAR_CHOICES = [
    ("avatar-default.svg", "Jelajah default"),
    ("avatar-penjelajah-alam.svg", "Penjelajah Alam"),
    ("avatar-pecinta-pantai.svg", "Pecinta Pantai"),
    ("avatar-pendaki-gunung.svg", "Pendaki Gunung"),
    ("avatar-budaya-sejarah.svg", "Penjelajah Budaya"),
    ("avatar-wisata-edukasi.svg", "Pecinta Edukasi"),
    ("avatar-petualang.svg", "Petualang"),
    ("avatar-fotografer.svg", "Fotografer Perjalanan"),
    ("avatar-wisatawan-santai.svg", "Wisatawan Santai"),
]


@user_bp.route("/")
@login_required
def profil():
    ratings   = Rating.query.filter_by(user_id=current_user.id)\
                             .order_by(Rating.updated_at.desc()).all()
    rating_history = RatingHistory.query.filter_by(user_id=current_user.id)\
                            .order_by(RatingHistory.created_at.desc()).limit(20).all()
    favorites = Favorite.query.filter_by(user_id=current_user.id)\
                               .order_by(Favorite.created_at.desc()).all()
    return render_template(
        "user/profil.html", user_ratings=ratings,
        favorites=[favorite.destination for favorite in favorites],
        rating_history=rating_history,
        avatar_choices=AVATAR_CHOICES,
    )


@user_bp.route("/edit", methods=["GET", "POST"])
@login_required
def edit_profil():
    if request.method == "POST":
        selected_avatar = request.form.get("avatar_choice", "avatar-default.svg")
        valid_avatars = {filename for filename, _label in AVATAR_CHOICES}
        if selected_avatar not in valid_avatars:
            flash("Pilihan avatar tidak valid.", "danger")
            return render_template("user/edit_profil.html", avatar_choices=AVATAR_CHOICES)
        current_user.avatar_url = url_for("static", filename=f"img/avatars/{selected_avatar}")
        nama = request.form.get("nama_lengkap", "").strip()
        if nama:
            current_user.nama_lengkap = nama
        # Password change
        new_pw = request.form.get("new_password", "")
        if new_pw:
            if len(new_pw) < 6:
                flash("Password baru minimal 6 karakter.", "danger")
                return render_template("user/edit_profil.html", avatar_choices=AVATAR_CHOICES)
            confirm = request.form.get("confirm_password", "")
            if new_pw != confirm:
                flash("Konfirmasi password tidak cocok.", "danger")
                return render_template("user/edit_profil.html", avatar_choices=AVATAR_CHOICES)
            current_user.set_password(new_pw)
        db.session.commit()
        flash("Profil berhasil diperbarui.", "success")
        return redirect(url_for("user.profil"))
    return render_template("user/edit_profil.html", avatar_choices=AVATAR_CHOICES)


@user_bp.route("/favorit")
@login_required
def favorit():
    favs = (Favorite.query
            .filter_by(user_id=current_user.id)
            .order_by(Favorite.created_at.desc())
            .all())
    dests = [f.destination for f in favs]
    return render_template("user/favorit.html", destinations=dests)


@user_bp.route("/toggle-favorit/<int:dest_id>", methods=["POST"])
@login_required
def toggle_favorit(dest_id: int):
    dest = Destination.query.get_or_404(dest_id)
    fav  = Favorite.query.filter_by(user_id=current_user.id,
                                     destination_id=dest_id).first()
    if fav:
        db.session.delete(fav)
        db.session.commit()
        status = "removed"
        msg    = f"{dest.nama_wisata} dihapus dari favorit."
    else:
        new_fav = Favorite(user_id=current_user.id, destination_id=dest_id)
        db.session.add(new_fav)
        # Catat interaksi
        db.session.add(UserInteraction(user_id=current_user.id,
                                       destination_id=dest_id, action="favorite"))
        db.session.commit()
        status = "added"
        msg    = f"{dest.nama_wisata} ditambahkan ke favorit."

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({"status": status, "message": msg})
    flash(msg, "success" if status == "added" else "info")
    return redirect(request.referrer or url_for("catalog.detail", dest_id=dest_id))


@user_bp.route("/rating/<int:dest_id>", methods=["POST"])
@login_required
def beri_rating(dest_id: int):
    dest       = Destination.query.get_or_404(dest_id)
    raw_nilai  = request.form.get("rating", "").strip()
    komentar   = request.form.get("komentar", "").strip()

    try:
        nilai = Decimal(raw_nilai)
    except InvalidOperation:
        nilai = None
    if nilai is None or not nilai.is_finite() or nilai != nilai.to_integral_value() or not (1 <= nilai <= 5):
        flash("Pilih rating bulat dari 1 sampai 5 bintang.", "danger")
        return redirect(url_for("catalog.detail", dest_id=dest_id))

    existing = Rating.query.filter_by(user_id=current_user.id,
                                       destination_id=dest_id).first()
    nilai_sebelumnya = Decimal(str(existing.rating)) if existing else None
    komentar_baru = komentar or (existing.komentar if existing else None)
    changed = existing is None or nilai_sebelumnya != nilai or existing.komentar != komentar_baru
    if not changed:
        flash("Rating ini sudah tersimpan.", "info")
        return redirect(url_for("catalog.detail", dest_id=dest_id))

    if existing:
        existing.rating   = nilai
        existing.komentar = komentar_baru
    else:
        new_rating = Rating(user_id=current_user.id, destination_id=dest_id,
                            rating=nilai, komentar=komentar_baru)
        db.session.add(new_rating)

    db.session.add(RatingHistory(
        user_id=current_user.id, destination_id=dest_id,
        rating=nilai, komentar=komentar_baru,
    ))
    db.session.add(UserInteraction(
        user_id=current_user.id, destination_id=dest_id, action="rate",
    ))
    try:
        db.session.commit()
    except IntegrityError:
        # A concurrent second submission may race the existing-rating check.
        db.session.rollback()
        existing = Rating.query.filter_by(user_id=current_user.id,
                                           destination_id=dest_id).first()
        if existing and Decimal(str(existing.rating)) == nilai:
            flash("Rating ini sudah tersimpan.", "info")
            return redirect(url_for("catalog.detail", dest_id=dest_id))
        flash("Rating belum tersimpan. Silakan coba kembali.", "danger")
        return redirect(url_for("catalog.detail", dest_id=dest_id))

    flash("Rating Anda diperbarui." if nilai_sebelumnya is not None else
          f"Terima kasih telah memberi rating untuk {dest.nama_wisata}!", "success")

    # Rebuild CF jika diperlukan (lazy, tidak memblokir request)
    _try_rebuild_cf()

    return redirect(url_for("catalog.detail", dest_id=dest_id))


def _try_rebuild_cf():
    """Rebuild CF service di background jika threshold terpenuhi."""
    try:
        from app.services.cf_service import get_cf, reset_cf
        from app.models.interaction  import Rating as R
        ratings = R.query.all()
        reset_cf()
        get_cf().fit(ratings)
    except Exception:
        pass
