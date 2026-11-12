from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.database import Base, get_db
from app.main import app
from app.import_crimes import as_date, convert_feature, create_alerts



@pytest.fixture
def database():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, expire_on_commit=False)

    def fake_db():
        with TestSession() as db:
            yield db

    app.dependency_overrides[get_db] = fake_db
    yield TestSession
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()



@pytest.fixture
def client(database):
    return TestClient(app)



def register_login(client, email="tester@example.com"):
    r = client.post("/auth/register", json={"email": email, "password": "safePassword123"})
    assert r.status_code == 201, r.text
    response = client.post("/auth/login", json={"email": email, "password": "safePassword123"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}

def test_auth_and_authorization(client):
    headers = register_login(client)
    assert client.get("/auth/me", headers=headers).json()["email"] == "tester@example.com"
    assert client.get("/auth/me").status_code == 401
    assert client.post("/auth/register", json={"email": "tester@example.com", "password": "safePassword123"}).status_code == 409
    assert client.post("/auth/login", json={"email": "tester@example.com", "password": "wrong"}).status_code == 401
    assert client.get("/saved-locations").status_code == 401

def test_crime_filters_stats_and_map(client, database):
    with database() as db:
        db.add_all([
            models.Crime(external_id="demo:1", date_reported=datetime(2026, 8, 1),
                         offense="Theft", block_address="Main Street",
                         latitude=38.25, longitude=-85.75),
            models.Crime(external_id="demo:2", date_reported=datetime(2026, 9, 1),
                         offense="Robbery", block_address="2nd Street"),
        ])
        db.commit()
    assert client.get("/crimes").status_code == 200
    assert len(client.get("/crimes").json()) == 2
    r = client.get("/crimes", params={"offense": "thef", "start_date": "2026-07-01"})
    assert len(r.json()) == 1
    assert client.get("/crimes", params={"start_date": "2026-09-10", "end_date": "2026-08-01"}).status_code == 422
    area = client.get("/crimes/map", params={"min_lat": 38.2, "max_lat": 38.3,
                                                  "min_lon": -85.8, "max_lon": -85.7}).json()
    assert len(area) == 1
    s = client.get("/stats/summary").json()
    assert s["total_crimes"] == 2
    assert s["by_month"] == [{"month": "2026-08", "count": 1},
                              {"month": "2026-09", "count": 1}]
    assert client.get("/crimes/999999").status_code == 404

def test_saved_locations_are_private_and_alerts(client, database):
    u1 = register_login(client)
    u2 = register_login(client, "other@example.com")
    create = client.post("/saved-locations", headers=u1, json={
        "label": "School", "latitude": 38.25, "longitude": -85.75, "radius_km": 2
    })
    assert create.status_code == 201
    saved_id = create.json()["id"]
    assert len(client.get("/saved-locations", headers=u1).json()) == 1
    assert client.get("/saved-locations", headers=u2).json() == []
    assert client.delete(f"/saved-locations/{saved_id}", headers=u2).status_code == 404
    with database() as db:
        crime = models.Crime(external_id="new:1", offense="Theft",
                             date_reported=datetime.utcnow() - timedelta(days=1),
                             latitude=38.2501, longitude=-85.7501)
        db.add(crime)
        db.flush()
        assert create_alerts(db, [crime]) == 1
        db.commit()
    alerts = client.get("/alerts", headers=u1).json()
    assert len(alerts) == 1
    alert_id = alerts[0]["id"]
    assert client.patch(f"/alerts/{alert_id}/read", headers=u2).status_code == 404
    assert client.patch(f"/alerts/{alert_id}/read", headers=u1).status_code == 200
    assert client.get("/alerts?unread_only=true", headers=u1).json() == []
    assert client.delete(f"/saved-locations/{saved_id}", headers=u1).status_code == 204
    assert client.get("/alerts", headers=u1).json() == []


def test_arcgis_field_normalization():
    feature = {"attributes": {
        "ObjectId": 42, "DATE_REPORTED": 1750000000000,
        "DATE_OCCURED": "08/12/2025", "OFFENSE_CLASSIFICATION": "THEFT",
        "BLOCK_ADDRESS": "Demo Block"
    }}
    result = convert_feature(feature, "abc", "ObjectId")
    assert result["external_id"] == "abc:42"
    assert result["offense"] == "THEFT"
    assert result["latitude"] is None
    assert result["date_occurred"] == datetime(2025, 8, 12)
    assert as_date(None) is None
