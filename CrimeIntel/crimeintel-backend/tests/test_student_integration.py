import pytest

from crime_api import crime_api_test, geocoding, main as student_main

def test_newest_arcgis_api_query(monkeypatch):
    recorded = {}
    def fake_get_json(url, params):
        recorded.update(url=url, params=params)
        return {"features": [{"attributes": {
            "incident_number": "C-1", "block_address": "100 BLOCK MAIN ST",
            "city": "Louisville", "zip_code": "40202",
        }}]}
    monkeypatch.setattr(crime_api_test, "get_json", fake_get_json)
    rows = crime_api_test.get_crime_records(5)
    assert len(rows) == 1
    assert rows[0]["incident_number"] == "C-1"
    assert recorded["url"].endswith("/query")
    assert recorded["params"]["orderByFields"].startswith("date_reported DESC")
    assert recorded["params"]["returnGeometry"] == "false"
    with pytest.raises(ValueError):
        crime_api_test.get_crime_records(1001)

def test_single_block_geocoder_does_not_remove_block_or_fabricate(monkeypatch):
    requested = []
    def fake_census_batch(rows):
        requested.extend(rows)
        return {"0": (38.252, -85.758)}
    monkeypatch.setattr(geocoding, "census_batch", fake_census_batch)
    match = geocoding.geocode_address("100 BLOCK MAIN ST", "Louisville", "40202")
    assert requested == [("0", "150 MAIN ST", "Louisville", "KY", "40202")]
    assert match["coordinate_source"] == "census_block_estimate"
    assert match["latitude"] == 38.252
    assert "100 BLOCK" in match["matched_location"]
    assert geocoding.geocode_address("UNKNOWN LOCATION", "Louisville", "40202") is None

def test_batch_geocoding_deduplicates_and_skips_missing(monkeypatch):
    requested = []
    def fake_census_batch(rows):
        requested.extend(rows)
        return {"0": (38.252, -85.758)}
    monkeypatch.setattr(geocoding, "census_batch", fake_census_batch)
    records = [
        {"incident_number": "1", "block_address": "100 BLOCK MAIN ST", "city": "Louisville", "zip_code": "40202"},
        {"incident_number": "2", "block_address": "100 BLOCK MAIN ST", "city": "Louisville", "zip_code": "40202"},
        {"incident_number": "3", "block_address": "UNKNOWN", "city": None, "zip_code": None},
    ]
    results = geocoding.geocode_records(records)
    assert len(requested) == 1
    assert len(results) == 2
    assert [x["incident_number"] for x in results] == ["1", "2"]

def test_saving_invokes_existing_importer_and_geocoder(monkeypatch):
    from app import import_crimes as importer, geocode_crimes as geocoder
    actions = []
    def fake_import(limit):
        actions.append(("import", limit))
        return {"status": "ok", "inserted": 2}
    def fake_geocode(limit, retry_unmatched):
        actions.append(("geocode", limit, retry_unmatched))
        return {"status": "ok", "geocoded_records": 1}
    monkeypatch.setattr(importer, "import_crimes", fake_import)
    monkeypatch.setattr(geocoder, "geocode_crimes", fake_geocode)
    results = student_main.sync_map_data(5000, retry_unmatched=True)
    assert actions == [("import", 5000), ("geocode", 5000, True)]
    assert results["geocoding"]["geocoded_records"] == 1

def test_failed_import_must_not_geocode(monkeypatch):
    from app import import_crimes as importer, geocode_crimes as geocoder
    monkeypatch.setattr(importer, "import_crimes", lambda limit: {"status": "skipped"})
    monkeypatch.setattr(geocoder, "geocode_crimes", lambda **kwargs: pytest.fail("Geocoding should not run"))
    with pytest.raises(RuntimeError):
        student_main.sync_map_data(5)
