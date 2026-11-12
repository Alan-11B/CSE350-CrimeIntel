
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.database import Base, get_db
from app.main import app
import app.geocode_crimes as geocoder
from app.config import ARCGIS_ITEM_ID
from app.import_crimes import create_alerts



@pytest.fixture
def db_session(monkeypatch):
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    def local_get_db():
        with session_factory() as session:
            yield session
    app.dependency_overrides[get_db] = local_get_db
    monkeypatch.setattr(geocoder, 'SessionLocal', session_factory)
    monkeypatch.setattr(geocoder, 'initialize_database', lambda: Base.metadata.create_all(engine))
    yield session_factory
    app.dependency_overrides.clear()
    engine.dispose()

def test_map_heatmap_filtering_and_counts(db_session):
    with db_session() as db:
        db.add_all([
            models.Crime(external_id='test:1', date_reported=datetime(2026, 10, 5), offense='THEFT',
                         block_address='100 BLOCK MAIN ST', lmpd_division='1ST', latitude=38.250,
                         longitude=-85.750, coordinate_source='census_block_estimate'),
            models.Crime(external_id='test:2', date_reported=datetime(2026, 10, 6), offense='THEFT',
                         block_address='100 BLOCK MAIN ST', lmpd_division='1ST', latitude=38.251,
                         longitude=-85.751, coordinate_source='census_block_estimate'),
            models.Crime(external_id='test:3', date_reported=datetime(2026, 9, 6), offense='ROBBERY',
                         block_address='500 BLOCK OAK ST', lmpd_division='2ND', latitude=38.30,
                         longitude=-85.80),
            models.Crime(external_id='test:4', date_reported=datetime(2026, 10, 7), offense='THEFT',
                         block_address='200 BLOCK MAIN ST', lmpd_division='1ST'),
        ])
        db.commit()
    client = TestClient(app)
    params = dict(min_lat=38.2, max_lat=38.32, min_lon=-85.9, max_lon=-85.7,
                  offense='theft', location='MAIN', start_date='2026-10-01')
    markers = client.get('/crimes/map', params=params)
    assert markers.status_code == 200, markers.text
    assert len(markers.json()) == 2
    assert all(row['coordinate_source'] == 'census_block_estimate' for row in markers.json())
    heat = client.get('/crimes/heatmap', params=params)
    assert heat.status_code == 200, heat.text
    assert heat.json()['mapped_total'] == 2
    assert sum(cell['count'] for cell in heat.json()['cells']) == 2
    assert client.get('/stats/summary', params={
        'offense': 'theft', 'location': 'MAIN', 'start_date': '2026-10-01'
    }).json()['total_crimes'] == 3  # includes unmapped crimes
    assert client.get('/crimes/heatmap', params={**params, 'min_lat': 39}).status_code == 422
    assert client.get('/crimes/heatmap', params={**params, 'cell_size': 0.001}).status_code == 422

def test_block_normalization_only_for_explicit_blocks():
    assert geocoder.block_to_street('100 BLOCK OUTER LOOP') == '150 OUTER LOOP'
    assert geocoder.block_to_street('7400 block 3rd Street Rd') == '7450 3RD STREET RD'
    assert geocoder.block_to_street('Intersection of 1st and 2nd') is None
    assert geocoder.block_to_street('Somewhere near a park') is None
    assert geocoder.block_to_street(None) is None


def test_census_batch_rejects_ties_nonexact_and_nonlocal(monkeypatch):
    class FakeResponse:
        text = (\
            '0,"150 MAIN ST, Louisville, KY, ",Match,Exact,"150 MAIN ST, LOUISVILLE, KY",'\
            '"-85.75782,38.25235",123,L\n'\
            '1,"150 OAK ST, Louisville, KY, ",No_Match,,,,,\n'\
            '2,"150 CHESTNUT ST, Louisville, KY, ",Tie,Exact,"150 CHESTNUT ST",'\
            '"-85.8,38.25",123,R\n'\
            '3,"150 BEECH ST, Louisville, KY, ",Match,Non_Exact,"150 BEECH ST",'\
            '"-85.8,38.25",123,R\n'\
            '4,"150 OTHER ST, Louisville, KY, ",Match,Exact,"150 OTHER ST",'\
            '"-81.0,40.25",123,R\n'\
        )


        def raise_for_status(self): pass
    seen = {}
    def fake_post(url, files, data, timeout):
        seen['url'] = url
        seen['body'] = files['addressFile'][1].decode('utf-8')
        return FakeResponse()
    monkeypatch.setattr(geocoder.requests, 'post', fake_post)
    matches = geocoder.census_batch([(str(i), f'{i} EXAMPLE ST', 'Louisville', 'KY', '') for i in range(5)])
    assert matches == {'0': (38.252, -85.758)}
    assert geocoder.CENSUS_BATCH_URL == seen['url']
    assert 'Louisville' in seen['body']

def test_geocode_reuses_matching_block_and_is_opt_in(db_session, monkeypatch):
    with db_session() as db:
        db.add_all([
            models.Crime(external_id=f'{ARCGIS_ITEM_ID}:101', offense='THEFT',
                         block_address='100 BLOCK MAIN ST', date_reported=datetime(2026, 11, 7)),
            models.Crime(external_id=f'{ARCGIS_ITEM_ID}:102', offense='BURGLARY',
                         block_address='100 BLOCK MAIN ST', date_reported=datetime(2026, 11, 6)),
            models.Crime(external_id=f'{ARCGIS_ITEM_ID}:103', offense='THEFT',
                         block_address='UNIDENTIFIED AREA', date_reported=datetime(2026, 11, 5)),
            models.Crime(external_id='DEMO:1', offense='[DEMO ONLY] THEFT',
                         block_address='100 BLOCK MAIN ST'),
        ])
        db.commit()
    requests = []
    def fake_census_batch(rows):
        requests.append(rows)
        assert len(rows) == 1
        return {'0': (38.252, -85.758)}
    monkeypatch.setattr(geocoder, 'census_batch', fake_census_batch)
    result = geocoder.geocode_crimes(limit=100)
    assert result['examined'] == 3
    assert result['geocoded_records'] == 2
    assert result['unmapped_records'] == 1
    assert result['submitted_unique_blocks'] == 1
    assert len(requests) == 1
    with db_session() as db:
        crime = db.scalar(select(models.Crime).where(models.Crime.external_id == f'{ARCGIS_ITEM_ID}:101'))
        assert crime.latitude == 38.252
        assert crime.longitude == -85.758
        assert crime.coordinate_source == 'census_block_estimate'
        assert crime.geocoded_at is not None
        assert crime.geocode_checked_at is not None
        unmapped = db.scalar(select(models.Crime).where(models.Crime.external_id == f'{ARCGIS_ITEM_ID}:103'))
        assert unmapped.latitude is None
        assert unmapped.geocode_checked_at is not None
        demo = db.scalar(select(models.Crime).where(models.Crime.external_id == 'DEMO:1'))
        assert demo.latitude is None
    assert geocoder.geocode_crimes(limit=100)['examined'] == 0

def test_estimated_block_does_not_trigger_location_alert(db_session):
    with db_session() as db:
        user = models.User(email='blockalert@example.com', password_hash='test')
        db.add(user); db.flush()
        saved = models.SavedLocation(user_id=user.id, label='School', latitude=38.252,
                                     longitude=-85.758, radius_km=1)
        db.add(saved)
        incident = models.Crime(external_id='official:alerttest', offense='THEFT',
                                date_reported=datetime.utcnow() - timedelta(days=1),
                                latitude=38.252, longitude=-85.758,
                                coordinate_source='census_block_estimate')
        db.add(incident); db.flush()
        assert create_alerts(db, [incident]) == 0
