import asyncio
import os
import re
import time

import httpx

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, or_, select

from app.services.candidates import unsuitable, prepare, popular_catalog, attraction_names, public_candidate
from app.rag import web
from app.agents.planning import locate
from app.api.auth import admin, rate_limit, signed_in
from app.integrations.providers import ProviderError
from app.models import Audit, Favorite, Feedback, Job, Knowledge, Place, Trip, User
from app.repositories.db import session
from app.schemas import FeedbackInput, KnowledgeInput, PlaceInput, UserStatus
from app.services.trips import place_data, trip_or_404, get_input, latest_documents

router = APIRouter()


@router.get("/map/config")
def map_config():
    key = os.getenv("AMAP_JS_KEY", "").strip()
    security_code = os.getenv("AMAP_JS_SECURITY_CODE", "").strip()
    return {"key": key if security_code else "", "service_path": "/_AMapService"}


@router.get("/map/sdk/{endpoint:path}")
async def map_sdk(endpoint: str, request: Request):
    key = os.getenv("AMAP_JS_KEY", "").strip()
    security_code = os.getenv("AMAP_JS_SECURITY_CODE", "").strip()
    if (not key or not security_code or request.headers.get("sec-fetch-site") == "cross-site"
            or len(request.url.query) > 8192 or ".." in endpoint.split("/")
            or not re.fullmatch(r"(?:v[345]|map)/[a-zA-Z0-9_./-]{1,150}", endpoint)):
        raise HTTPException(404, "地图代理路径不可用")
    rate_limit(request, "map_sdk", 160, 60)
    params = [(name, value) for name, value in request.query_params.multi_items() if name not in ("key", "jscode")]
    try:
        upstream = await request.app.state.client.get(
            "https://restapi.amap.com/" + endpoint, params=[*params, ("key", key), ("jscode", security_code)],
            timeout=6, follow_redirects=False)
    except httpx.HTTPError:
        raise HTTPException(503, "高德底图代理暂不可用") from None
    return Response(content=upstream.content, status_code=upstream.status_code,
                    media_type=upstream.headers.get("content-type", "application/octet-stream"))


@router.get("/places")
def places(city: str = Query(default="", max_length=40), q: str = Query(default="", max_length=80),
           category: str = Query(default="", max_length=60), include_intro: bool = False,
           include_ids: list[str] = Query(default=[], max_length=100), db=Depends(session)):
    if any(not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", key) for key in include_ids):
        raise HTTPException(422, "保留地点列表无效")
    statement = select(Place)
    if city:
        statement = statement.where(Place.city == city)
    if category:
        statement = statement.where(Place.category == category)
    if q:
        statement = statement.where(or_(Place.name.contains(q, autoescape=True),
                                        Place.category.contains(q, autoescape=True)))
    statement = statement.order_by(Place.city, Place.name)
    if not include_intro:
        result = [data for place in db.scalars(statement) if public_candidate(data := place_data(place))]
    else:
        intro = (select(func.left(Knowledge.content, 240)).where(Knowledge.place_id == Place.id)
                 .order_by(Knowledge.updated_at.desc(), Knowledge.version.desc(), Knowledge.id).limit(1).scalar_subquery())
        result = [{**data, "intro": excerpt} for place, excerpt in db.execute(statement.add_columns(intro)) if public_candidate(data := place_data(place))]
    seeds = popular_catalog()
    result.sort(key=lambda place: (place["id"] not in seeds, place["city"], place["name"]))
    result = result[:100]
    # Explicit historical references remain displayable/editable, never auto-recommended.
    if include_ids:
        selected = select(Place).where(Place.id.in_(include_ids))
        if city:
            selected = selected.where(Place.city == city)
        result = list({p["id"]: p for p in [*result, *(place_data(p) for p in db.scalars(selected))]}.values())
    return result


@router.get("/map/catalog")
async def map_catalog(request: Request, city: str = Query(min_length=1, max_length=40),
                      ids: list[str] = Query(default=[]), user=Depends(signed_in), db=Depends(session)):
    if len(ids) > 40 or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", key) for key in ids):
        raise HTTPException(422, "地图地点列表无效")
    rate_limit(request, "map_catalog", 12, 60)
    records = db.scalars(select(Place).where(Place.city == city).order_by(Place.name))
    eligible = [data for place in records if public_candidate(data := place_data(place))]
    seeds = popular_catalog()
    eligible.sort(key=lambda place: (place["id"] not in seeds, place["name"]))
    catalog = {place["id"]: place for place in eligible[:20]}
    if ids:
        selected = db.scalars(select(Place).where(Place.city == city, Place.id.in_(ids)))
        catalog.update({place.id: place_data(place) for place in selected})
    db.rollback()
    return await locate(request.app.state.amap, catalog)


@router.get("/trips/{trip_id}/place-recommendations")
async def place_recommendations(trip_id: str, request: Request, phase: str=Query(default="all",pattern="^(database|map|web|all)$"), user=Depends(signed_in), db=Depends(session)):
    trip = trip_or_404(db, user.id, trip_id)
    city = trip.city
    demand = trip.preferences.get("request", "").strip()
    interests = trip.preferences.get("interests", [])
    trip_input = get_input(db, trip)
    started=time.perf_counter()
    local=[place_data(p) for p in db.scalars(select(Place).where(Place.city==city).limit(150))]
    db.rollback()
    if not demand and not interests:
        return []
    rate_limit(request, "place_recommendations", 30, 60)
    return await search_preferences(request.app.state, city, demand, interests, trip_input=trip_input, local=local, phase=phase,db_elapsed_ms=round((time.perf_counter()-started)*1000,2))


async def search_preferences(state, city, demand, interests, limit=12, *, trip_input=None,local=(),phase="all",db_elapsed_ms=0):
    from app.services.recommendations import recommend,CACHE,preference_topics
    from app.services.generation_trace import trace_operation,emit
    key=("recommendations",city,tuple(preference_topics(interests,demand)),phase,tuple((p['id'],p.get('details',{}).get('checked_at')) for p in local))
    with trace_operation("recommendations"):
        emit("recommendations.request",city=city,interests=interests,request=demand,phase=phase)
        emit("recommendations.database",elapsed_ms=db_elapsed_ms,records=local)
        async def fetch():return await recommend(state,city,interests,demand,local,phase)
        try:
            result,hit=await CACHE.get(key,fetch,600)
            emit("recommendations.response",phase=phase,cache_hit=hit,results=result)
            return result[:limit]
        except Exception as error:
            emit("recommendations.failed",phase=phase,reason=str(error))
            return []


@router.get("/map/search")
async def map_search(request: Request, city: str = Query(min_length=1, max_length=40),
                     q: str = Query(min_length=1, max_length=80), user=Depends(signed_in)):
    rate_limit(request, "place_search", 35, 60)
    return await request.app.state.amap.search(city, q)


@router.get("/places/{place_id}/knowledge")
def knowledge(place_id: str, db=Depends(session)):
    latest = latest_documents()
    docs = db.scalars(select(Knowledge).join(latest,
        (latest.c.place_id == Knowledge.place_id) & (latest.c.source == Knowledge.source)
        & (latest.c.version == Knowledge.version)).where(Knowledge.place_id == place_id))
    return [{column.name: getattr(doc, column.name) for column in Knowledge.__table__.columns} for doc in docs]


@router.get("/favorites")
def favorites(user=Depends(signed_in), db=Depends(session)):
    return list(db.scalars(select(Favorite.place_id).where(Favorite.user_id == user.id)))


@router.put("/favorites/{place_id}", status_code=204)
def favorite(place_id: str, user=Depends(signed_in), db=Depends(session)):
    from sqlalchemy.dialects.postgresql import insert

    if not db.get(Place, place_id):
        raise HTTPException(404, "地点不存在")
    db.execute(insert(Favorite).values(user_id=user.id, place_id=place_id).on_conflict_do_nothing())
    db.commit()


@router.delete("/favorites/{place_id}", status_code=204)
def unfavorite(place_id: str, user=Depends(signed_in), db=Depends(session)):
    item = db.get(Favorite, (user.id, place_id))
    if item:
        db.delete(item)
        db.commit()


@router.post("/places/{place_id}/feedback", status_code=201)
def submit_feedback(place_id: str, data: FeedbackInput, request: Request, user=Depends(signed_in), db=Depends(session)):
    rate_limit(request, "feedback", 10, 60)
    if not db.get(Place, place_id):
        raise HTTPException(404, "地点不存在")
    record = Feedback(user_id=user.id, place_id=place_id, content=data.content)
    db.add(record)
    db.commit()
    return {"id": record.id}


@router.put("/admin/places/{place_id}")
def maintain_place(place_id: str, data: PlaceInput, user=Depends(admin), db=Depends(session)):
    if data.id != place_id:
        raise HTTPException(422, "请求中的地点标识不一致")
    place = db.get(Place, place_id)
    if place and place.city != data.city:
        raise HTTPException(409, "已有地点的所属城市不能修改")
    if not place:
        place = Place(id=place_id)
        db.add(place)
    for key, value in data.model_dump(exclude={"id"}).items():
        setattr(place, key, value)
    db.add(Audit(actor_id=user.id, action="maintain_place", resource=place_id))
    db.commit()
    return place_data(place)


@router.post("/admin/places/{place_id}/knowledge", status_code=201)
def create_document(place_id: str, data: KnowledgeInput, user=Depends(admin), db=Depends(session)):
    if not db.get(Place, place_id):
        raise HTTPException(404, "地点不存在")
    document = Knowledge(place_id=place_id, **data.model_dump(exclude={"facts"}),
                         facts=data.facts.model_dump(mode="json"))
    db.add(document)
    db.flush()
    db.add(Audit(actor_id=user.id, action="publish_knowledge", resource=document.id))
    db.commit()
    return {"id": document.id}


@router.post("/admin/knowledge/{document_id}/index", status_code=204)
def rebuild(document_id: str, user=Depends(admin), db=Depends(session)):
    # Legacy administrative indexing is optional and isolated from all planning paths.
    from app.rag.local import index_document
    doc = db.scalar(select(Knowledge).where(Knowledge.id == document_id).with_for_update())
    if not doc:
        raise HTTPException(404, "资料不存在")
    try:
        index_document(db, doc)
    except (ImportError, OSError):
        raise HTTPException(503, "本地向量模型尚未安装或下载") from None
    db.commit()


@router.get("/admin")
def administration(user=Depends(admin), db=Depends(session)):
    return dict(stats={model.__tablename__: db.scalar(select(func.count()).select_from(model))
                       for model in (User, Trip, Place, Job, Knowledge)},
                users=[dict(id=item.id, nickname=item.nickname, active=item.active, admin=item.admin)
                       for item in db.scalars(select(User).order_by(User.id).limit(100))],
                feedback=[dict(id=item.id, place_id=item.place_id, content=item.content, resolved=item.resolved)
                          for item in db.scalars(select(Feedback).where(Feedback.resolved.is_(False)).limit(100))])


@router.put("/admin/users/{user_id}", status_code=204)
def account_status(user_id: str, data: UserStatus, administrator=Depends(admin), db=Depends(session)):
    user = db.get(User, user_id)
    if not user or user.admin:
        raise HTTPException(404, "游客账号不存在")
    user.active = data.active
    if not data.active:
        from sqlalchemy import delete
        from app.models import SessionToken

        db.execute(delete(SessionToken).where(SessionToken.user_id == user.id))
    db.add(Audit(actor_id=administrator.id, action="account_status", resource=user.id))
    db.commit()


@router.put("/admin/feedback/{feedback_id}/resolve", status_code=204)
def resolve(feedback_id: str, user=Depends(admin), db=Depends(session)):
    record = db.get(Feedback, feedback_id)
    if not record:
        raise HTTPException(404, "反馈不存在")
    record.resolved = True
    db.add(Audit(actor_id=user.id, action="resolve_feedback", resource=record.id))
    db.commit()

