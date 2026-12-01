"""
app/models/interaction.py — Rating, Favorite, UserInteraction
"""
from app import db


class Rating(db.Model):
    __tablename__ = "ratings"

    id              = db.Column(db.Integer,  primary_key=True, autoincrement=True)
    user_id         = db.Column(db.Integer,  db.ForeignKey("users.id",        ondelete="CASCADE"), nullable=False)
    destination_id  = db.Column(db.SmallInteger, db.ForeignKey("destinations.id", ondelete="CASCADE"), nullable=False)
    rating          = db.Column(db.Numeric(2, 1), nullable=False)
    komentar        = db.Column(db.Text)
    created_at      = db.Column(db.DateTime, server_default=db.func.now())
    updated_at      = db.Column(db.DateTime, server_default=db.func.now(), onupdate=db.func.now())

    __table_args__ = (
        db.UniqueConstraint("user_id", "destination_id", name="uq_user_dest"),
    )

    user        = db.relationship("User",        back_populates="ratings")
    destination = db.relationship("Destination", back_populates="ratings")

    def __repr__(self):
        return f"<Rating user={self.user_id} dest={self.destination_id} val={self.rating}>"


class RatingHistory(db.Model):
    """Append-only snapshots for actual rating changes after migration."""
    __tablename__ = "rating_history"

    id              = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    user_id         = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    destination_id  = db.Column(db.SmallInteger, db.ForeignKey("destinations.id", ondelete="CASCADE"), nullable=False)
    rating          = db.Column(db.Numeric(2, 1), nullable=False)
    komentar        = db.Column(db.Text)
    created_at      = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)

    user        = db.relationship("User", back_populates="rating_history")
    destination = db.relationship("Destination", back_populates="rating_history")

    __table_args__ = (
        db.Index("idx_rating_history_user_dest_time", "user_id", "destination_id", "created_at"),
    )


class Favorite(db.Model):
    __tablename__ = "favorites"

    id              = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id         = db.Column(db.Integer, db.ForeignKey("users.id",        ondelete="CASCADE"), nullable=False)
    destination_id  = db.Column(db.SmallInteger, db.ForeignKey("destinations.id", ondelete="CASCADE"), nullable=False)
    created_at      = db.Column(db.DateTime, server_default=db.func.now())

    __table_args__ = (
        db.UniqueConstraint("user_id", "destination_id", name="uq_fav"),
    )

    user        = db.relationship("User",        back_populates="favorites")
    destination = db.relationship("Destination", back_populates="favorites")

    def __repr__(self):
        return f"<Favorite user={self.user_id} dest={self.destination_id}>"


class UserInteraction(db.Model):
    __tablename__ = "user_interactions"

    id              = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    user_id         = db.Column(db.Integer,  db.ForeignKey("users.id",        ondelete="CASCADE"), nullable=False)
    destination_id  = db.Column(db.SmallInteger, db.ForeignKey("destinations.id", ondelete="CASCADE"), nullable=True)
    # Keep the SQL column named `query` without shadowing Flask-SQLAlchemy's
    # Model.query class descriptor used for ORM queries.
    search_query    = db.Column("query", db.String(255))
    action          = db.Column(
        db.Enum("view", "search", "favorite", "rate", "share"),
        nullable=False, default="view"
    )
    created_at      = db.Column(db.DateTime, server_default=db.func.now())

    user        = db.relationship("User",        back_populates="interactions")
    destination = db.relationship("Destination", back_populates="interactions")

    def __repr__(self):
        return f"<Interaction user={self.user_id} dest={self.destination_id} {self.action}>"
