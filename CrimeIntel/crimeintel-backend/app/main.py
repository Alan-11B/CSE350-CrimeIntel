# Defines the FastAPI server
from collections import Counter, defaultdict
import math
import asyncio
from contextlib import asynccontextmanager
from datetime import date, datetime, time

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from . import models, schemas
from .config import ALLOWED_ORIGINS, SECRET_KEY, CRIME_AUTO_SYNC, CRIME_SYNC_INTERVAL_MINUTES
from .database import get_db, initialize_database
from .import_crimes import PUBLISHER_LAYER_URL, auto_sync_loop
from .security import create_token, current_user, hash_password, verify_password
from .utils import haversine_km


# Starts database setup during API startup.
@asynccontextmanager
async def lifespan(app: FastAPI):
    if SECRET_KEY == "DEVELOPMENT_ONLY_CHANGE_ME_DO_NOT_DEPLOY":
        print("WARNING: Set SECRET_KEY in .env before sharing or deploying this API")
    initialize_database()  # Add official fields without resetting data
    task = None
    if CRIME_AUTO_SYNC:
        task = asyncio.create_task(auto_sync_loop())
    try:
        yield
    finally:
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="CrimeIntel API",
    description="Louisville crime records, filtering, trends, accounts and saved-location alerts.",
    version="0.2.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


# checks to see that the server is running.
@app.get("/health")
def health():
    return {"status": "ok"}


# Reports the official dataset source, import time, and cached record counts.
@app.get("/source/status")
def source_status(db: Session = Depends(get_db)):
    state = db.get(models.SourceSync, 1)

    official_filter = models.Crime.external_id.like("bec9d27cc2b34f70a4a7f19585305eee:%")
    count_query = select(func.count()).select_from(models.Crime).where(official_filter)
    count = db.scalar(count_query) or 0

    latest_query = select(func.max(models.Crime.date_reported)).where(official_filter)
    latest = db.scalar(latest_query)

    mapped_query = select(func.count()).select_from(models.Crime).where(
        official_filter,
        models.Crime.latitude.is_not(None),
        models.Crime.longitude.is_not(None),
    )
    mapped = db.scalar(mapped_query) or 0

    approximate_query = select(func.count()).select_from(models.Crime).where(
        official_filter,
        models.Crime.coordinate_source == "census_block_estimate",
    )
    approximate = db.scalar(approximate_query) or 0
    return {
        "source_name": "Louisville Metro KY – Crime Data 2026",
        "source_url": PUBLISHER_LAYER_URL,
        "publication_cadence": "Publisher describes updates as weekly; reports can be delayed or revised",
        "is_live_dispatch": False,
        "has_public_point_coordinates": False,
        "auto_sync_enabled": CRIME_AUTO_SYNC,
        "poll_interval_minutes": CRIME_SYNC_INTERVAL_MINUTES,
        "cached_official_records": count,
        "mapped_official_records": mapped,
        "approximate_block_records": approximate,
        "latest_reported_at": latest,
        "last_attempt_at": state.last_attempt_at if state else None,
        "last_success_at": state.last_success_at if state else None,
        "source_updated_at": state.source_updated_at if state else None,
        "last_error": state.last_error if state else None,
        "last_processed": state.last_processed if state else 0,
        "last_inserted": state.last_inserted if state else 0,
        "last_updated": state.last_updated if state else 0,
    }


# Creates a user account
@app.post("/auth/register", response_model=schemas.UserOutput, status_code=201)
def register(body: schemas.RegisterInput, db: Session = Depends(get_db)):
    email = str(body.email).lower()
    if db.scalar(select(models.User).where(models.User.email == email)):
        raise HTTPException(409, "Email already registered")
    user = models.User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


# Checks account credentials and returns a login token.
@app.post("/auth/login", response_model=schemas.TokenOutput)
def login(body: schemas.LoginInput, db: Session = Depends(get_db)):
    user = db.scalar(select(models.User).where(models.User.email == str(body.email).lower()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    return schemas.TokenOutput(access_token=create_token(user.id))


# Returns the account to the current login token.
@app.get("/auth/me", response_model=schemas.UserOutput)
def me(user: models.User = Depends(current_user)):
    return user


# Adds filters
def apply_crime_filters(stmt, start_date: date | None, end_date: date | None,
                        offense: str | None, location: str | None):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(422, "start_date must be before or equal to end_date")
    if start_date:
        stmt = stmt.where(models.Crime.date_reported >= datetime.combine(start_date, time.min))
    if end_date:
        stmt = stmt.where(models.Crime.date_reported <= datetime.combine(end_date, time.max))
    if offense:
        stmt = stmt.where(models.Crime.offense.ilike(f"%{offense}%"))
    if location:
        # Search the block address OR the police division.
        address_match = models.Crime.block_address.ilike(f"%{location}%")
        division_match = models.Crime.lmpd_division.ilike(f"%{location}%")
        stmt = stmt.where(address_match | division_match)
    return stmt


# Returns selected filters
@app.get("/crimes", response_model=list[schemas.CrimeOutput])
def list_crimes(
    start_date: date | None = None,
    end_date: date | None = None,
    offense: str | None = Query(default=None, max_length=100),
    location: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = apply_crime_filters(select(models.Crime), start_date, end_date, offense, location)

    # Order the records
    stmt = stmt.order_by(models.Crime.date_reported.desc().nullslast())
    stmt = stmt.order_by(models.Crime.id.desc())
    stmt = stmt.offset(offset).limit(limit)
    return db.scalars(stmt).all()


# Returns the newest public crime reports.
@app.get("/crimes/recent", response_model=list[schemas.CrimeOutput])
def recent_crimes(limit: int = Query(default=20, ge=1, le=100), db: Session = Depends(get_db)):
    stmt = select(models.Crime)
    stmt = stmt.order_by(models.Crime.date_reported.desc().nullslast(), models.Crime.id.desc())
    stmt = stmt.limit(limit)
    return db.scalars(stmt).all()


# Returns reports inside the visible map area.
@app.get("/crimes/map", response_model=list[schemas.CrimeOutput])
def crimes_in_bounds(
    min_lat: float = Query(ge=-90, le=90), max_lat: float = Query(ge=-90, le=90),
    min_lon: float = Query(ge=-180, le=180), max_lon: float = Query(ge=-180, le=180),
    start_date: date | None = None,
    end_date: date | None = None,
    offense: str | None = Query(default=None, max_length=100),
    location: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=1000, ge=1, le=3000),
    db: Session = Depends(get_db),
):
    if min_lat > max_lat or min_lon > max_lon:
        raise HTTPException(422, "Invalid map bounds")
    stmt = apply_crime_filters(select(models.Crime), start_date, end_date, offense, location)
    stmt = stmt.where(models.Crime.latitude.between(min_lat, max_lat))
    stmt = stmt.where(models.Crime.longitude.between(min_lon, max_lon))
    stmt = stmt.order_by(models.Crime.date_reported.desc().nullslast(), models.Crime.id.desc())
    stmt = stmt.limit(limit)
    return db.scalars(stmt).all()


# Groups mapped reports into cells for the heatmap.
@app.get("/crimes/heatmap")
def crimes_heatmap(
    min_lat: float = Query(ge=-90, le=90), max_lat: float = Query(ge=-90, le=90),
    min_lon: float = Query(ge=-180, le=180), max_lon: float = Query(ge=-180, le=180),
    start_date: date | None = None,
    end_date: date | None = None,
    offense: str | None = Query(default=None, max_length=100),
    location: str | None = Query(default=None, max_length=100),
    cell_size: float = Query(default=0.006, ge=0.002, le=0.04),
    db: Session = Depends(get_db),
):

    if min_lat > max_lat or min_lon > max_lon:
        raise HTTPException(422, "Invalid map bounds")
    stmt = apply_crime_filters(
        select(models.Crime.latitude, models.Crime.longitude),
        start_date, end_date, offense, location,
    ).where(
        models.Crime.latitude.between(min_lat, max_lat),
        models.Crime.longitude.between(min_lon, max_lon),
    )
    cells = defaultdict(int)
    total = 0
    for lat, lon in db.execute(stmt):
        if lat is None or lon is None:
            continue
        key = (math.floor(lat / cell_size), math.floor(lon / cell_size))
        cells[key] += 1
        total += 1

    cell_list = []
    for (x, y), count in cells.items():
        cell_list.append({
            "latitude": round((x + 0.5) * cell_size, 6),
            "longitude": round((y + 0.5) * cell_size, 6),
            "count": count,
        })

    return {
        "mapped_total": total,
        "cell_size_degrees": cell_size,
        "cells": cell_list,
        "note": "Approximate reported block density among geocoded records only; not crime risk.",
    }


# Looks up one crime report by its database ID.
@app.get("/crimes/{crime_id}", response_model=schemas.CrimeOutput)
def crime_details(crime_id: int, db: Session = Depends(get_db)):
    crime = db.get(models.Crime, crime_id)
    if crime is None:
        raise HTTPException(404, "Crime not found")
    return crime


# Counts crimes by offense and month for the statistics page.
@app.get("/stats/summary")
def crime_summary(
    start_date: date | None = None,
    end_date: date | None = None,
    offense: str | None = Query(default=None, max_length=100),
    location: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
):
    stmt = apply_crime_filters(select(models.Crime.offense, models.Crime.date_reported),
                               start_date, end_date, offense, location)

    counts = Counter()
    months = Counter()
    total = 0
    for crime_type, reported in db.execute(stmt):
        total += 1
        counts[crime_type] += 1
        if reported:
            months[reported.strftime("%Y-%m")] += 1

    most_common = None
    if counts:
        most_common = counts.most_common(1)[0][0]

    offense_list = []
    for name, count in counts.most_common(10):
        offense_list.append({"offense": name, "count": count})

    month_list = []
    for month in sorted(months):
        month_list.append({"month": month, "count": months[month]})

    return {
        "total_crimes": total,
        "most_common_crime": most_common,
        "by_type": offense_list,
        "by_month": month_list,
    }


# Saves a user-selected place and its alert radius.
@app.post("/saved-locations", response_model=schemas.LocationOutput, status_code=201)
def save_location(
    body: schemas.LocationInput,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    # Create a database row using the submitted location details.
    details = body.model_dump()
    saved = models.SavedLocation(user_id=user.id, **details)
    db.add(saved)
    db.commit()
    db.refresh(saved)
    return saved


# Returns the current user's saved locations.
@app.get("/saved-locations", response_model=list[schemas.LocationOutput])
def get_saved_locations(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(models.SavedLocation).where(
        models.SavedLocation.user_id == user.id).order_by(models.SavedLocation.id)
    ).all()


# Removes a saved location that belongs to the current user.
@app.delete("/saved-locations/{location_id}", status_code=204)
def delete_location(
    location_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    saved = db.get(models.SavedLocation, location_id)
    if saved is None or saved.user_id != user.id:
        raise HTTPException(404, "Saved location not found")
    db.delete(saved)
    db.commit()


# Returns alerts only for the signed-in user.
@app.get("/alerts", response_model=list[schemas.AlertOutput])
def list_alerts(
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(models.Alert, models.Crime, models.SavedLocation)
        .join(models.Crime, models.Alert.crime_id == models.Crime.id)
        .join(models.SavedLocation, models.Alert.saved_location_id == models.SavedLocation.id)
        .where(models.Alert.user_id == user.id)
    )
    if unread_only:
        stmt = stmt.where(models.Alert.read_at.is_(None))
    stmt = stmt.order_by(models.Alert.created_at.desc(), models.Alert.id.desc()).limit(limit)
    # Build an alert response
    results = []
    for alert, crime, saved in db.execute(stmt):
        item = schemas.AlertOutput(
            id=alert.id,
            saved_location_id=saved.id,
            location_label=saved.label,
            crime_id=crime.id,
            offense=crime.offense,
            block_address=crime.block_address,
            date_reported=crime.date_reported,
            created_at=alert.created_at,
            read_at=alert.read_at,
        )
        results.append(item)
    return results


# Marks one alert as read for the current user.
@app.patch("/alerts/{alert_id}/read", response_model=dict)
def mark_alert_read(
    alert_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    alert = db.get(models.Alert, alert_id)
    if alert is None or alert.user_id != user.id:
        raise HTTPException(404, "Alert not found")
    if alert.read_at is None:
        alert.read_at = datetime.utcnow()
        db.commit()
    return {"id": alert.id, "read": True}
