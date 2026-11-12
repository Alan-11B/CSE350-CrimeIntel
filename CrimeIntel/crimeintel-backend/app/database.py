
# Connect to SQL and manage database setup.
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from .config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


# Shared class used to create our SQLAlchemy tables.
class Base(DeclarativeBase):
    pass


# Opens a database session for each request and closes it afterward.
def get_db():
    with SessionLocal() as db:
        yield db

# Adds missing fields without deleting users, crimes, or saved locations.
EXTRA_CRIME_COLUMNS = {
    "incident_number": "VARCHAR(100)",
    "nibrs_code": "VARCHAR(50)",
    "nibrs_group_name": "VARCHAR(150)",
    "location_category": "VARCHAR(150)",
    "was_offense_completed": "VARCHAR(40)",
    "lmpd_beat": "VARCHAR(100)",
    "city": "VARCHAR(100)",
    "zip_code": "VARCHAR(20)",
    "coordinate_source": "VARCHAR(60)",
    "geocoded_at": "DATETIME",
    "geocode_checked_at": "DATETIME",
}

def initialize_database():
    from sqlalchemy import inspect
    Base.metadata.create_all(bind=engine)
    existing = {c["name"] for c in inspect(engine).get_columns("crimes")}
    with engine.begin() as connection:
        for column, column_type in EXTRA_CRIME_COLUMNS.items():
            if column not in existing:
                connection.exec_driver_sql(f"ALTER TABLE crimes ADD COLUMN {column} {column_type}")
