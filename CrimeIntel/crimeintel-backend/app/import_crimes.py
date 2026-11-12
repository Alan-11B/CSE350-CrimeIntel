# Download and update Louisville crime records.
import argparse
import asyncio
import logging
import threading
from datetime import datetime, timedelta, timezone

import requests
from sqlalchemy import select

from . import models
from .config import (
    ARCGIS_ITEM_ID, CRIME_SYNC_INTERVAL_MINUTES, CRIME_SYNC_LIMIT,
)
from .database import SessionLocal, initialize_database
from .utils import haversine_km

log = logging.getLogger(__name__)
ITEM_API = "https://www.arcgis.com/sharing/rest/content/items"

PUBLISHER_LAYER_URL = (
    "https://services1.arcgis.com/79kfd2K6fskCAkyg/arcgis/rest/services/"
    "crime_data_2026/FeatureServer/0"
)
SYNC_LOCK = threading.Lock()


# Requests JSON from ArcGIS and checks for HTTP or API errors.
def get_json(url: str, params: dict) -> dict:
    response = requests.get(url, params=params, timeout=(10, 45))
    response.raise_for_status()
    data = response.json()
    if "error" in data:
        raise RuntimeError(f"ArcGIS API error: {data['error']}")
    return data


# Finds the official ArcGIS dataset address.
def discover_layer_url(item_id: str) -> str:
    # Use official direct service for the default 2026 release; saves one request.
    if item_id == "bec9d27cc2b34f70a4a7f19585305eee":
        return PUBLISHER_LAYER_URL
    item = get_json(f"{ITEM_API}/{item_id}", {"f": "json"})
    url = item.get("url")
    if not url:
        raise RuntimeError("ArcGIS item does not link to a queryable FeatureServer")
    url = url.rstrip("/")
    if url.endswith(("FeatureServer", "MapServer")):
        return f"{url}/0"
    return url


# Converts the source date format into a Python datetime.
def as_date(value):

    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, timezone.utc).replace(tzinfo=None)
    value = str(value).strip()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).replace(tzinfo=None)
    except ValueError:
        pass
    for fmt in ("%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


# reads and limits text values from an ArcGIS record.
def text_field(attrs, key, length):
    value = attrs.get(key)
    return str(value).strip()[:length] if value is not None and str(value).strip() else None


# Converts one raw ArcGIS report into CrimeIntel database fields.
def convert_feature(feature: dict, item_id: str, object_id_field: str) -> dict | None:
    attrs = {}
    for name, value in feature.get("attributes", {}).items():
        attrs[str(name).lower()] = value
    oid = attrs.get(object_id_field.lower())
    if oid is None:
        return None
    geometry = feature.get("geometry") or {}
    lat = attrs.get("latitude", geometry.get("y"))
    lon = attrs.get("longitude", geometry.get("x"))
    try:
        lat = float(lat) if lat is not None and -90 <= float(lat) <= 90 else None
        lon = float(lon) if lon is not None and -180 <= float(lon) <= 180 else None
    except (ValueError, TypeError):
        lat, lon = None, None
    return {
        "external_id": f"{item_id}:{oid}",
        "incident_number": text_field(attrs, "incident_number", 100),
        "date_reported": as_date(attrs.get("date_reported")),
        "date_occurred": as_date(attrs.get("date_occurred") or attrs.get("date_occured")),
        "offense": text_field(attrs, "offense_classification", 300) or "Unknown",
        "offense_detail": text_field(attrs, "offense_code_name", 400),
        "nibrs_code": text_field(attrs, "nibrs_code", 50),
        "nibrs_group_name": text_field(attrs, "nibrs_group_name", 150),
        "was_offense_completed": text_field(attrs, "was_offense_completed", 40),
        "lmpd_division": text_field(attrs, "lmpd_division", 100),
        "lmpd_beat": text_field(attrs, "lmpd_beat", 100),
        "location_category": text_field(attrs, "location_category", 150),
        "block_address": text_field(attrs, "block_address", 400),
        "city": text_field(attrs, "city", 100),
        "zip_code": text_field(attrs, "zip_code", 20),
        "latitude": lat,
        "longitude": lon,
        "coordinate_source": "official" if lat is not None and lon is not None else None,
    }

# Checks whether new reports qualify for users' location alerts.
def create_alerts(db, new_crimes: list[models.Crime]) -> int:
    """Only alert on real coordinates; the official 2026 table supplies none."""
    saved = db.scalars(select(models.SavedLocation)).all()
    threshold = datetime.utcnow() - timedelta(days=30)
    count = 0
    for crime in new_crimes:
        if crime.latitude is None or crime.longitude is None or crime.coordinate_source == "census_block_estimate":
            continue
        if crime.date_reported is None or crime.date_reported < threshold:
            continue
        for location in saved:
            if haversine_km(crime.latitude, crime.longitude,
                            location.latitude, location.longitude) <= location.radius_km:
                db.add(models.Alert(user_id=location.user_id,
                                    saved_location_id=location.id, crime_id=crime.id))
                count += 1
    return count


# Loads or creates the records
def _sync_state(db) -> models.SourceSync:
    state = db.get(models.SourceSync, 1)
    if state is None:
        state = models.SourceSync(id=1)
        db.add(state)
        db.flush()
    return state


# Records an error without deleting previously imported reports.
def _mark_failure(error: Exception):
    with SessionLocal() as db:
        state = _sync_state(db)
        state.last_attempt_at = datetime.utcnow()
        state.last_error = str(error)[:500]
        db.commit()


# Downloads recent public reports and inserts or updates the database.
def import_crimes(limit: int = 5000, page_size: int = 500) -> dict:
    if not 1 <= limit <= 20000:
        raise ValueError("limit must be between 1 and 20000")
    if not 1 <= page_size <= 1000:
        raise ValueError("page_size must be between 1 and 1000")
    if not SYNC_LOCK.acquire(blocking=False):
        return {"status": "skipped", "reason": "a sync is already running"}
    try:
        initialize_database()
        layer_url = discover_layer_url(ARCGIS_ITEM_ID)
        layer = get_json(layer_url, {"f": "json"})
        oid_field = layer.get("objectIdField") or layer.get("objectIdFieldName")
        if not oid_field:
            raise RuntimeError("ArcGIS layer does not expose an ObjectId field")
        # Official source does not provide coordinates; request no geometry for tables.
        has_geometry = layer.get("type", "").lower() != "table"
        source_updated = as_date((layer.get("editingInfo") or {}).get("dataLastEditDate"))
        processed = inserted = updated = alerts = 0
        with SessionLocal() as db:
            while processed < limit:
                batch_size = min(page_size, limit - processed)
                page = get_json(f"{layer_url}/query", {
                    "f": "json", "where": "1=1", "outFields": "*",
                    "returnGeometry": "true" if has_geometry else "false",
                    "outSR": "4326", "orderByFields": f"date_reported DESC, {oid_field} DESC",
                    "resultOffset": processed, "resultRecordCount": batch_size,
                })
                features = page.get("features", [])
                if not features:
                    break

                # Convert ArcGIS rows into database values.
                records = []
                for feature in features:
                    record = convert_feature(feature, ARCGIS_ITEM_ID, oid_field)
                    if record is not None:
                        records.append(record)

                # Find records that have already been saved.
                keys = []
                for record in records:
                    keys.append(record["external_id"])

                existing = {}
                if keys:
                    query = select(models.Crime).where(models.Crime.external_id.in_(keys))
                    for crime in db.scalars(query):
                        existing[crime.external_id] = crime
                new_crimes = []
                for fields in records:
                    crime = existing.get(fields["external_id"])
                    if crime is None:
                        crime = models.Crime(**fields)
                        db.add(crime)
                        new_crimes.append(crime)
                        inserted += 1
                    else:
                        for field, value in fields.items():

                            # Preserve valid coordinates for an alternate geocoded source.
                            is_coordinate = field in {"latitude", "longitude", "coordinate_source"}
                            if not is_coordinate or value is not None:
                                setattr(crime, field, value)
                        updated += 1
                    crime.last_synced_at = datetime.utcnow()
                db.flush()
                alerts += create_alerts(db, new_crimes)
                db.commit()
                processed += len(features)
                log.info("Imported %d official incident records", processed)
                if len(features) < batch_size:
                    break
            state = _sync_state(db)
            state.last_attempt_at = state.last_success_at = datetime.utcnow()
            state.source_updated_at = source_updated
            state.last_error = None
            state.last_processed = processed
            state.last_inserted = inserted
            state.last_updated = updated
            db.commit()
        source_date = None
        if source_updated is not None:
            source_date = source_updated.isoformat()

        return {
            "status": "ok",
            "processed": processed,
            "inserted": inserted,
            "updated": updated,
            "alerts_created": alerts,
            "source_url": layer_url,
            "source_updated_at": source_date,
        }
    except Exception as exc:
        log.exception("Crime data sync failed; keeping previous data")
        try:
            _mark_failure(exc)
        except Exception:
            log.exception("Could not record last sync failure")
        raise
    finally:
        SYNC_LOCK.release()


# Periodically checks for new reports while the server runs.
async def auto_sync_loop():
    """Poll publisher periodically; records change only when publisher publishes."""
    while True:
        try:
            result = await asyncio.to_thread(import_crimes, CRIME_SYNC_LIMIT)
            log.info("CrimeIntel data sync result: %s", result)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
        await asyncio.sleep(CRIME_SYNC_INTERVAL_MINUTES * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync recent official Louisville crime reports")
    parser.add_argument("--limit", type=int, default=5000)
    parser.add_argument("--page-size", type=int, default=500)
    args = parser.parse_args()
    print(import_crimes(limit=args.limit, page_size=args.page_size))
