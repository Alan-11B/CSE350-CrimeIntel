
from datetime import datetime

import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import sessionmaker
from app import models
from app.database import Base
import app.database as database_module
import app.import_crimes as importer


@pytest.fixture
def isolated_sync(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'live-test.sqlite'}")
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(importer, "SessionLocal", Session)
    monkeypatch.setattr(importer, "initialize_database", lambda: Base.metadata.create_all(bind=engine))
    Base.metadata.create_all(bind=engine)
    yield Session
    engine.dispose()


def test_latest_first_import_updates_existing_without_duplicate(isolated_sync, monkeypatch):
    published = [
        {"attributes": {
            "ObjectId": 505, "incident_number": "2026-505",
            "date_reported": 1794276000000,
            "offense_classification": "THEFT",
            "offense_code_name": "Motor vehicle theft",
            "nibrs_code": "240", "nibrs_group_name": "Group A",
            "location_category": "Street", "lmpd_division": "2ND",
            "lmpd_beat": "211", "was_offense_completed": "Yes",
            "block_address": "100 Block Main", "city": "LOUISVILLE", "zip_code": "40202",
        }},
        {"attributes": {
            "ObjectId": 504, "incident_number": "2026-504",
            "date_reported": 1794275000000,
            "offense_classification": "BURGLARY",
        }},
    ]
    seen = []

    def fake_get(url, params):
        if url.endswith("/query"):
            seen.append(params.copy())
            return {"features": published}
        return {"type": "Table", "objectIdField": "ObjectId",
                "editingInfo": {"dataLastEditDate": 1794276000000}}

    monkeypatch.setattr(importer, "get_json", fake_get)
    first = importer.import_crimes(limit=5, page_size=5)
    assert first["inserted"] == 2
    assert first["updated"] == 0
    assert first["source_updated_at"]
    assert seen[0]["orderByFields"].startswith("date_reported DESC")
    assert seen[0]["returnGeometry"] == "false"
    assert seen[0]["resultOffset"] == 0
    assert seen[0]["resultRecordCount"] == 5

    with isolated_sync() as db:
        rows = db.scalars(select(models.Crime).order_by(models.Crime.id)).all()
        assert len(rows) == 2
        assert rows[0].incident_number == "2026-505"
        assert rows[0].offense_detail == "Motor vehicle theft"
        assert rows[0].nibrs_code == "240"
        assert rows[0].zip_code == "40202"
        assert rows[0].latitude is None and rows[0].longitude is None
        assert db.get(models.SourceSync, 1).last_success_at is not None

    with isolated_sync() as db:
        c = db.scalar(select(models.Crime).where(models.Crime.incident_number == "2026-505"))
        c.latitude, c.longitude = 38.252, -85.758
        c.coordinate_source = "census_block_estimate"
        db.commit()

    published[0]["attributes"]["offense_code_name"] = "Updated after review"
    second = importer.import_crimes(limit=5, page_size=5)
    assert second["inserted"] == 0
    assert second["updated"] == 2
    with isolated_sync() as db:
        rows = db.scalars(select(models.Crime)).all()
        assert len(rows) == 2
        matched = next(c for c in rows if c.incident_number == "2026-505")
        assert matched.offense_detail == "Updated after review"
        assert (matched.latitude, matched.longitude) == (38.252, -85.758)
        assert matched.coordinate_source == "census_block_estimate"


def test_sync_failure_keeps_existing_data(isolated_sync, monkeypatch):
    with isolated_sync() as db:
        db.add(models.Crime(external_id="official:123", offense="THEFT"))
        db.commit()

    def broken_provider(url, params):
        raise ConnectionError("official service temporarily unavailable")

    monkeypatch.setattr(importer, "get_json", broken_provider)
    with pytest.raises(ConnectionError, match="temporarily unavailable"):
        importer.import_crimes(limit=2)
    with isolated_sync() as db:
        assert db.scalar(select(models.Crime).where(models.Crime.external_id == "official:123"))
        assert "temporarily unavailable" in db.get(models.SourceSync, 1).last_error

def test_upgrading_old_crimeintel_database_adds_details_without_erasing_rows(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'older.sqlite'}")
    with engine.begin() as connection:
        connection.exec_driver_sql('''CREATE TABLE crimes (
            id INTEGER PRIMARY KEY,
            external_id VARCHAR(150),
            date_reported DATETIME,
            date_occurred DATETIME,
            offense VARCHAR(300),
            offense_detail VARCHAR(400),
            block_address VARCHAR(400),
            lmpd_division VARCHAR(100),
            latitude FLOAT,
            longitude FLOAT,
            last_synced_at DATETIME
        )''')
        connection.execute(text("INSERT INTO crimes (id, external_id, offense) VALUES (1, 'old:1', 'THEFT')"))
    monkeypatch.setattr(database_module, "engine", engine)
    database_module.initialize_database()
    cols = {c["name"] for c in inspect(engine).get_columns("crimes")}
    assert {"incident_number", "nibrs_code", "zip_code", "location_category",
            "coordinate_source", "geocoded_at", "geocode_checked_at"} <= cols
    with engine.connect() as connection:
        assert connection.execute(text("SELECT offense FROM crimes WHERE id = 1")).scalar_one() == "THEFT"
    engine.dispose()
