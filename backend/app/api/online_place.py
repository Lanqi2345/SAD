from hashlib import sha256

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.api.auth import rate_limit, signed_in
from app.models import Place
from app.repositories.db import session
from app.schemas import Id, Input
from app.services.trips import place_data
from app.services.visit_profile import visit_profile

router = APIRouter()


class MapPlace(Input):
    city: str = Field(min_length=1, max_length=40)
    keyword: str = Field(min_length=1, max_length=80)
    poi_id: Id


@router.post("/map/places", status_code=201)
async def add_online_place(data: MapPlace, request: Request, user=Depends(signed_in), db=Depends(session)):
    rate_limit(request, "place_import", 12, 60)
    matches = await request.app.state.amap.search(data.city, data.keyword)
    item = next((item for item in matches if item["poi_id"] == data.poi_id), None)
    if not item:
        raise HTTPException(422, "地点无法通过高德复验")
    return store_hit(db, data.city, item)


def store_hit(db, city, item):
    poi_id = item["poi_id"]
    existing = db.scalar(select(Place).where(Place.city == city, Place.map_poi == poi_id)
                         .order_by(Place.id.startswith("amap-"), Place.id).limit(1))
    if existing:
        data = place_data(existing)
        return {**data, **visit_profile(data, item)}
    key = "amap-" + sha256(f"{city}/{poi_id}".encode()).hexdigest()[:32]
    profile = visit_profile(dict(name=item["name"], category="高德地点", minimum_stay=30, suggested_stay=60), item)
    db.execute(insert(Place).values(id=key, city=city, name=item["name"][:120], category="高德地点",
                                   map_poi=poi_id, aliases=[], minimum_stay=profile["minimum_stay"],
                                   suggested_stay=profile["suggested_stay"]).on_conflict_do_nothing())
    db.commit()
    place = place_data(db.get(Place, key))
    return {**place, **visit_profile(place, item)}

