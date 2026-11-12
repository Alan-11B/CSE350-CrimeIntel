
# Define the database tables
from datetime import datetime
from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base


# Database table for registered users and password hashes.
class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


# Database table for public crime reports and optional map coordinates.
class Crime(Base):
    __tablename__ = "crimes"
    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(150), unique=True, index=True)
    date_reported: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    date_occurred: Mapped[datetime | None] = mapped_column(DateTime)
    incident_number: Mapped[str | None] = mapped_column(String(100))
    offense: Mapped[str] = mapped_column(String(300), default="Unknown")
    offense_detail: Mapped[str | None] = mapped_column(String(400))
    block_address: Mapped[str | None] = mapped_column(String(400))
    nibrs_code: Mapped[str | None] = mapped_column(String(50))
    nibrs_group_name: Mapped[str | None] = mapped_column(String(150))
    location_category: Mapped[str | None] = mapped_column(String(150))
    was_offense_completed: Mapped[str | None] = mapped_column(String(40))
    lmpd_division: Mapped[str | None] = mapped_column(String(100))
    lmpd_beat: Mapped[str | None] = mapped_column(String(100))
    city: Mapped[str | None] = mapped_column(String(100))
    zip_code: Mapped[str | None] = mapped_column(String(20))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    # Sources are explicit; Census coordinates are BLOCK estimates, not LMPD incident positions.
    coordinate_source: Mapped[str | None] = mapped_column(String(60))
    geocoded_at: Mapped[datetime | None] = mapped_column(DateTime)
    geocode_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    __table_args__ = (Index("idx_crime_offense_date", "offense", "date_reported"),)


# Database table for locations that users choose to save.
class SavedLocation(Base):
    __tablename__ = "saved_locations"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    label: Mapped[str] = mapped_column(String(100))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    radius_km: Mapped[float] = mapped_column(Float, default=1.0)
    alerts: Mapped[list["Alert"]] = relationship(back_populates="location", cascade="all, delete-orphan")


# Database table for notifications about new reports near saved locations.
class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    saved_location_id: Mapped[int] = mapped_column(ForeignKey("saved_locations.id"), index=True)
    crime_id: Mapped[int] = mapped_column(ForeignKey("crimes.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)
    location: Mapped[SavedLocation] = relationship(back_populates="alerts")
    __table_args__ = (UniqueConstraint("saved_location_id", "crime_id", name="uq_alert_location_crime"),)


# Database table that remembers the last crime-data import.
class SourceSync(Base):
    """Persist sync status so both CLI and running API display the same facts."""
    __tablename__ = "source_sync"
    id: Mapped[int] = mapped_column(primary_key=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime)
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(String(500))
    last_processed: Mapped[int] = mapped_column(Integer, default=0)
    last_inserted: Mapped[int] = mapped_column(Integer, default=0)
    last_updated: Mapped[int] = mapped_column(Integer, default=0)
