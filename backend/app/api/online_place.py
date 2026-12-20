from hashlib import sha256

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.api.auth import rate_limit, signed_in
from app.models import Place, now
from app.repositories.db import session
from app.schemas import Id, Input
from app.services.trips import place_data
from app.services.visit_profile import visit_profile
from app.services.candidates import popular_catalog, unsuitable
from app.services.travel_quality import tourism_status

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
    details = {key: item.get(key) for key in ("address", "coordinates", "city", "district", "poi_type", "typecode", "parent_poi", "child_pois", "business", "business_status", "status_notes")}
    quality = "excluded" if unsuitable(item) else tourism_status(item, item)
    details.update(origin="online_cache", source="amap", checked_at=now().isoformat(),
                   quality_status=quality, quality_version=1, public_candidate=quality == "eligible")
    if existing:
        if existing.id in popular_catalog():
            details["origin"] = "seed"
        existing.details = {**(existing.details or {}), **details}
        if existing.category == "高德地点" and item.get("poi_type"):
            existing.category = item["poi_type"][:60]
        db.commit()
        from app.services.generation_trace import emit
        emit("database.place_cache_updated", place_id=existing.id, poi_id=poi_id, quality=quality)
        data = place_data(existing)
        return {**data, **visit_profile(data, item)}
    key = "amap-" + sha256(f"{city}/{poi_id}".encode()).hexdigest()[:32]
    profile = visit_profile(dict(name=item["name"], category="高德地点", minimum_stay=30, suggested_stay=60), item)
    db.execute(insert(Place).values(id=key, city=city, name=item["name"][:120], category=(item.get("poi_type") or "旅游地点")[:60], details=details,
                                   map_poi=poi_id, aliases=[], minimum_stay=profile["minimum_stay"],
                                   suggested_stay=profile["suggested_stay"]).on_conflict_do_nothing())
    db.commit()
    from app.services.generation_trace import emit
    emit("database.place_cache_insert_resolved", place_id=key, poi_id=poi_id, quality=quality,
         note="deterministic POI identity; concurrent on-conflict insert may reuse existing row")
    place = place_data(db.get(Place, key))
    return {**place, **visit_profile(place, item)}

