# Estimate block locations so maps can show some reports.
import argparse
import csv
import io
import re
from datetime import datetime, timezone

import requests
from sqlalchemy import select

from . import models
from .config import ARCGIS_ITEM_ID
from .database import SessionLocal, initialize_database

CENSUS_BATCH_URL = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
AREA = {"min_lat": 37.94, "max_lat": 38.44, "min_lon": -86.15, "max_lon": -85.33}
BLOCK_RE = re.compile(r"^\s*(\d{1,6})\s+BLOCK\s+(?:OF\s+)?(.+?)\s*$", re.I)


# Creates a representative address for geocoding.
def block_to_street(block_address: str | None) -> str | None:

    match = BLOCK_RE.match(block_address or "")
    if not match:
        return None
    start, street = int(match.group(1)), match.group(2).strip().upper()
    if not street or len(street) > 150 or 'INTERSECTION' in street:
        return None
    return f"{start // 100 * 100 + 50} {street}"


# Looks up block addresses using the Census geocoding.
def census_batch(addresses: list[tuple[str, str, str, str, str]]) -> dict[str, tuple[float, float]]:

    if not addresses:
        return {}
    if len(addresses) > 10000:
        raise ValueError("Census batch accepts at most 10,000 input addresses")
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator='\n')
    writer.writerows(addresses)
    response = requests.post(
        CENSUS_BATCH_URL,
        files={"addressFile": ("crimeintel-blocks.csv", stream.getvalue().encode('utf-8'), "text/csv")},
        data={"benchmark": "Public_AR_Current"},
        timeout=(15, 180),
    )
    response.raise_for_status()
    if '<html' in response.text[:400].lower():
        raise RuntimeError("Census returned an HTML error page instead of CSV")
    result = {}
    for row in csv.reader(io.StringIO(response.text)):
        if len(row) < 8 or row[2].strip().lower() != "match" or row[3].strip().lower() != "exact":
            continue
        try:
            lon, lat = (float(x) for x in row[5].split(','))
        except (ValueError, TypeError):
            continue
        if not (AREA['min_lat'] <= lat <= AREA['max_lat'] and
                AREA['min_lon'] <= lon <= AREA['max_lon']):
            continue

        result[row[0]] = (round(lat, 3), round(lon, 3))
    return result


# Saves approximate coordinates for the reports the geocoder can match.
def geocode_crimes(limit: int = 5000, retry_unmatched: bool = False) -> dict:

    if not 1 <= limit <= 10000:
        raise ValueError("limit must be between 1 and 10000")
    initialize_database()
    with SessionLocal() as db:
        stmt = select(models.Crime).where(
            models.Crime.external_id.like(f"{ARCGIS_ITEM_ID}:%"),
            models.Crime.latitude.is_(None),
            models.Crime.longitude.is_(None),
        )
        if not retry_unmatched:
            stmt = stmt.where(models.Crime.geocode_checked_at.is_(None))
        rows = db.scalars(stmt.order_by(models.Crime.date_reported.desc()).limit(limit)).all()

        # Group crimes from the same block to avoid repeating searches.
        grouped = {}
        for crime in rows:
            street = block_to_street(crime.block_address)
            if not street:
                continue

            key = (street, "Louisville", "KY", (crime.zip_code or "").strip())
            if key not in grouped:
                grouped[key] = []
            grouped[key].append(crime)

        # Create one Census request for each unique block.
        keys = list(grouped.keys())
        to_send = []
        for number, key in enumerate(keys):
            street, city, state, zipcode = key
            to_send.append((str(number), street, city, state, zipcode))

        matches = {}
        if to_send:
            matches = census_batch(to_send)
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        mapped = 0
        for i, key in enumerate(keys):
            loc = matches.get(str(i))
            for crime in grouped[key]:
                if loc is not None:
                    crime.latitude, crime.longitude = loc
                    crime.coordinate_source = "census_block_estimate"
                    crime.geocoded_at = now
                    mapped += 1
        for crime in rows:
            crime.geocode_checked_at = now
        db.commit()
        return {
            "status": "ok",
            "examined": len(rows),
            "submitted_unique_blocks": len(keys),
            "geocoded_records": mapped,
            "unmapped_records": len(rows) - mapped,
            "method": "US Census address-range match (synthetic mid-block, rounded coordinates)",
            "note": "Estimated only. Unmatched records remain in the crime list without map markers.",
        }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="Opt-in Census block geocoding for CrimeIntel map modes")
    parser.add_argument('--limit', type=int, default=5000)
    parser.add_argument('--retry-unmatched', action='store_true')
    args = parser.parse_args()
    print(geocode_crimes(args.limit, args.retry_unmatched))
