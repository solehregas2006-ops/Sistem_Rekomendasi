"""
app/routes/auth.py — Registrasi, Login, Logout
"""
from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user
from app import db
from app.models.user import User
from datetime import datetime

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password   = request.form.get("password", "")
        remember   = bool(request.form.get("remember"))

        # Izinkan login dengan username atau email
        user = (User.query.filter_by(username=identifier).first()
                or User.query.filter_by(email=identifier).first())

        if user and user.check_password(password):
            if not user.is_active:
                flash("Akun Anda dinonaktifkan.", "danger")
                return redirect(url_for("auth.login"))
            login_user(user, remember=remember)
            user.last_login = datetime.utcnow()
            db.session.commit()
            flash(f"Selamat datang, {user.nama_lengkap or user.username}!", "success")
            next_page = request.args.get("next")
            return redirect(next_page or url_for("main.index"))

        flash("Username/email atau password salah.", "danger")

    return render_template("auth/login.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))

    if request.method == "POST":
        username     = request.form.get("username", "").strip()
        email        = request.form.get("email", "").strip().lower()
        nama_lengkap = request.form.get("nama_lengkap", "").strip()
        password     = request.form.get("password", "")
        confirm_pw   = request.form.get("confirm_password", "")

        # Validasi
        errors = []
        if len(username) < 3:
            errors.append("Username minimal 3 karakter.")
        if "@" not in email:
            errors.append("Format email tidak valid.")
        if len(password) < 6:
            errors.append("Password minimal 6 karakter.")
        if password != confirm_pw:
            errors.append("Konfirmasi password tidak cocok.")
        if User.query.filter_by(username=username).first():
            errors.append("Username sudah digunakan.")
        if User.query.filter_by(email=email).first():
            errors.append("Email sudah terdaftar.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("auth/register.html",
                                   username=username, email=email,
                                   nama_lengkap=nama_lengkap)

        user = User(username=username, email=email, nama_lengkap=nama_lengkap)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash("Registrasi berhasil! Silakan login.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Anda telah logout.", "info")
    return redirect(url_for("main.index"))
