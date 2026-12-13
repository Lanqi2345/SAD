from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import DATABASE_URL
from app.models import Trip

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def session():
    with SessionLocal() as db:
        yield db


def owned_trip(db, owner_id, trip_id, *, lock=False):
    query = select(Trip).where(Trip.id == trip_id, Trip.owner_id == owner_id)
    return db.scalar(query.with_for_update() if lock else query)

