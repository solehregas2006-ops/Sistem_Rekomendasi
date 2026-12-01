"""
app/models/user.py — Model User dengan Flask-Login
"""
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app import db, login_manager


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id            = db.Column(db.Integer,     primary_key=True, autoincrement=True)
    username      = db.Column(db.String(50),  nullable=False, unique=True)
    email         = db.Column(db.String(120), nullable=False, unique=True)
    password_hash = db.Column(db.String(256), nullable=False)
    nama_lengkap  = db.Column(db.String(100))
    role          = db.Column(db.Enum("admin", "user"), nullable=False, default="user")
    is_active     = db.Column(db.Boolean,  nullable=False, default=True)
    avatar_url    = db.Column(db.String(300))
    created_at    = db.Column(db.DateTime, server_default=db.func.now())
    last_login    = db.Column(db.DateTime)

    # Relationships
    ratings      = db.relationship("Rating",          back_populates="user",
                                   lazy="dynamic", cascade="all, delete-orphan")
    rating_history = db.relationship("RatingHistory", back_populates="user",
                                     lazy="dynamic", cascade="all, delete-orphan")
    favorites    = db.relationship("Favorite",        back_populates="user",
                                   lazy="dynamic", cascade="all, delete-orphan")
    interactions = db.relationship("UserInteraction", back_populates="user",
                                   lazy="dynamic", cascade="all, delete-orphan")

    # ── Password ─────────────────────────────────────────────────────────────
    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    # ── Flask-Login ───────────────────────────────────────────────────────────
    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def __repr__(self):
        return f"<User {self.username} ({self.role})>"


@login_manager.user_loader
def load_user(user_id: str):
    return db.session.get(User, int(user_id))
