
# Reads apps settings
import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./crimeintel.db")
SECRET_KEY = os.getenv("SECRET_KEY", "DEVELOPMENT_ONLY_CHANGE_ME_DO_NOT_DEPLOY")
TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "120"))
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",")
    if origin.strip()
]
ARCGIS_ITEM_ID = os.getenv("ARCGIS_ITEM_ID", "bec9d27cc2b34f70a4a7f19585305eee")

# Public 2026 table, syncs only while API is running.
CRIME_AUTO_SYNC = os.getenv("CRIME_AUTO_SYNC", "true").lower() in {"1", "true", "yes"}
CRIME_SYNC_INTERVAL_MINUTES = max(5, int(os.getenv("CRIME_SYNC_INTERVAL_MINUTES", "30")))
CRIME_SYNC_LIMIT = max(1, min(int(os.getenv("CRIME_SYNC_LIMIT", "5000")), 20000))
