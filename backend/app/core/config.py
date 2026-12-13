import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[3]
load_dotenv(ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL") or URL.create(
    "postgresql+psycopg", username="tripwise", password=os.getenv("POSTGRES_PASSWORD") or None,
    host=os.getenv("TRIPWISE_DB_HOST", "localhost"), port=5432, database="tripwise")
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
MODEL_CACHE = os.getenv("MODEL_CACHE") or str(ROOT / ".model-cache")
MODEL_NAME = "BAAI/bge-small-zh-v1.5"

