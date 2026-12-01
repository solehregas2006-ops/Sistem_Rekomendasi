"""
app/models/destination.py — Model ORM untuk destinasi wisata dan kategori
"""
from app import db


class Category(db.Model):
    __tablename__ = "categories"

    id          = db.Column(db.SmallInteger, primary_key=True, autoincrement=True)
    nama        = db.Column(db.String(50),  nullable=False, unique=True)
    slug        = db.Column(db.String(50),  nullable=False, unique=True)
    icon        = db.Column(db.String(50))
    deskripsi   = db.Column(db.Text)
    created_at  = db.Column(db.DateTime, server_default=db.func.now())

    destinations = db.relationship("Destination", back_populates="category",
                                   lazy="dynamic")

    def __repr__(self):
        return f"<Category {self.nama}>"


class Destination(db.Model):
    __tablename__ = "destinations"

    id                  = db.Column(db.SmallInteger, primary_key=True, autoincrement=True)
    nama_wisata         = db.Column(db.String(150), nullable=False)
    provinsi            = db.Column(db.String(50),  nullable=False, default="Jawa Timur")
    kabupaten_kota      = db.Column(db.String(80),  nullable=False)
    alamat              = db.Column(db.Text)
    category_id         = db.Column(db.SmallInteger, db.ForeignKey("categories.id",
                                    onupdate="CASCADE", ondelete="SET NULL"), nullable=True)
    kategori_slug       = db.Column(db.String(50))
    deskripsi           = db.Column(db.Text)
    harga_tiket         = db.Column(db.String(200))
    harga_min           = db.Column(db.Integer)
    rating              = db.Column(db.Numeric(3, 1))
    jumlah_ulasan       = db.Column(db.Integer)
    fasilitas           = db.Column(db.Text)
    access_score        = db.Column(db.SmallInteger)
    access_label        = db.Column(db.String(20))
    latitude            = db.Column(db.Numeric(9, 6))
    longitude           = db.Column(db.Numeric(9, 6))
    jam_operasional     = db.Column(db.String(100))
    waktu_terbaik       = db.Column(db.String(100))
    durasi_kunjungan    = db.Column(db.String(50))
    foto_url            = db.Column(db.String(500))
    website_resmi       = db.Column(db.String(300))
    sumber_data         = db.Column(db.Text)
    is_rating_verified  = db.Column(db.Boolean, nullable=False, default=False)
    is_ulasan_verified  = db.Column(db.Boolean, nullable=False, default=False)
    data_quality        = db.Column(
        db.Enum("terverifikasi", "estimasi_ai", "tidak_valid_dikoreksi",
                "belum_diverifikasi"),
        nullable=False, default="estimasi_ai"
    )
    rating_asli         = db.Column(db.Numeric(4, 2))
    koordinat_status    = db.Column(
        db.Enum("estimasi_ai", "terkoreksi_ketik", "terverifikasi_gps",
                "tidak_tersedia"),
        nullable=False, default="estimasi_ai"
    )
    created_at  = db.Column(db.DateTime, server_default=db.func.now())
    updated_at  = db.Column(db.DateTime, server_default=db.func.now(),
                            onupdate=db.func.now())

    # Relationships
    category     = db.relationship("Category", back_populates="destinations")
    ratings      = db.relationship("Rating", back_populates="destination",
                                   lazy="dynamic", cascade="all, delete-orphan")
    rating_history = db.relationship("RatingHistory", back_populates="destination",
                                     lazy="dynamic", cascade="all, delete-orphan")
    favorites    = db.relationship("Favorite", back_populates="destination",
                                   lazy="dynamic", cascade="all, delete-orphan")
    interactions = db.relationship("UserInteraction", back_populates="destination",
                                   lazy="dynamic", cascade="all, delete-orphan")

    # ── Helper ──────────────────────────────────────────────────────────────
    @property
    def rating_display(self):
        """Kembalikan rating sebagai float atau None."""
        return float(self.rating) if self.rating is not None else None

    @property
    def fasilitas_list(self):
        """Kembalikan fasilitas sebagai list Python."""
        if self.fasilitas:
            return [f.strip() for f in self.fasilitas.split(",") if f.strip()]
        return []

    @property
    def foto_placeholder(self):
        """Path placeholder lokal yang tersedia di aplikasi."""
        return "/static/img/placeholder/default.svg"

    @property
    def foto(self):
        return self.foto_url if self.foto_url else self.foto_placeholder

    @property
    def gmaps_url(self):
        """Tautan Google Maps valid, atau None jika tidak ada data lokasi."""
        from urllib.parse import quote_plus
        if self.latitude is not None and self.longitude is not None:
            lat = float(self.latitude)
            lon = float(self.longitude)
            # Validasi koordinat Jawa Timur agar tidak mengarah ke lokasi salah
            if -9.5 <= lat <= -5.5 and 110.0 <= lon <= 116.0:
                return (f"https://www.google.com/maps/search/"
                        f"?api=1&query={lat},{lon}")
        parts = [p for p in (self.nama_wisata, self.kabupaten_kota,
                             "Jawa Timur") if p]
        if parts:
            return ("https://www.google.com/maps/search/"
                    f"?api=1&query={quote_plus(', '.join(parts))}")
        return None

    @property
    def has_valid_coordinates(self):
        return (self.latitude is not None and self.longitude is not None
                and self.koordinat_status != "estimasi_ai")

    def to_dict(self):
        return {
            "id":               self.id,
            "nama_wisata":      self.nama_wisata,
            "kabupaten_kota":   self.kabupaten_kota,
            "kategori":         self.kategori_slug,
            "deskripsi":        self.deskripsi,
            "harga_tiket":      self.harga_tiket,
            "rating":           self.rating_display,
            "jumlah_ulasan":    self.jumlah_ulasan,
            "access_score":     self.access_score,
            "access_label":     self.access_label,
            "latitude":         float(self.latitude)  if self.latitude  else None,
            "longitude":        float(self.longitude) if self.longitude else None,
            "foto":             self.foto,
            "is_rating_verified": self.is_rating_verified,
            "data_quality":     self.data_quality,
        }

    def __repr__(self):
        return f"<Destination {self.id}: {self.nama_wisata}>"
