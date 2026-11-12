# Integration of the three uploaded Python files

This `crime_api` folder adapts `crime_api_test.py`, `geocoding.py`, and `main.py` to
CrimeIntel's existing FastAPI + React + SQLAlchemy project. It is optional. The
normal backend server remains `python -m uvicorn app.main:app --reload`.

- `crime_api_test.py` previews the *newest* official 2026 records, using the
  query layer already used by CrimeIntel. The original sorted ObjectId ascending
  (oldest first) and ignored pagination.
- `geocoding.py` still offers `geocode_address(block_address, city, zip_code)`
  and a new `geocode_records()` batch helper. Unlike the uploaded Nominatim
  script, it retains the reported block and uses a synthetic address at its
  middle through the same Census batch matcher as the existing application.
  A match is approximate and may be unavailable.
- `main.py` previews the API + geocoder and optionally saves data using the
  **existing** app importer and geocoding pipeline (no second database).

## Windows commands (from `crimeintel-backend`)

The two commands below are optional sanity checks:

```powershell
.\.venv\Scripts\python.exe -m crime_api.crime_api_test --limit 5
.\.venv\Scripts\python.exe -m crime_api.main --limit 5
```

To import and persist up to 5,000 reports + available estimated locations:

```powershell
.\.venv\Scripts\python.exe -m crime_api.main --save --limit 5000
```

If you already imported the 5,000 records and want only the geocoding step:

```powershell
.\.venv\Scripts\python.exe -m app.geocode_crimes --limit 5000
```

If you previously attempted geocoding and want to retry unmatched locations:

```powershell
.\.venv\Scripts\python.exe -m app.geocode_crimes --limit 5000 --retry-unmatched
```

**Important:** Back up your `.env` and SQLite `.db` file before making changes.
The ArcGIS source is a weekly updated report table, *not live dispatch*. Its
individual records have no coordinates. The Census service will only be asked
to place synthetic, mid-block addresses. Returned coordinates are rounded,
rough estimates, not verified incident sites. Unmatched locations are not put
on the map. The saved-location alert system deliberately ignores approximate
block markers. Please do not rely on this map for immediate personal safety.
