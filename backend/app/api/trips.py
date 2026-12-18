import asyncio
from copy import deepcopy
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import and_, case, or_, select
from sqlalchemy.orm import aliased

from app.agents.framework import design, experience_score
from app.services.candidates import prepare, coverage, unsuitable
from app.agents.guide import generate_guide
from app.agents.planning import generate, locate, route_evidence
from app.api.places import search_preferences
from app.api.online_place import store_hit
from app.api.auth import rate_limit, signed_in
from app.integrations.providers import ProviderError, TaskModel
from app.models import Audit, Confirmation, Job, Knowledge, Place, Snapshot, Trip, now
from app.rag import local, web
from app.repositories.db import SessionLocal, session
from app.schemas import Day, Confirm, Edit, Generate, SnapshotView, TripDetail, TripInput, TripListItem, TripUpdate, TripView, Version
from app.services.constraints import canonical, digest, encode, validate
from app.services.trips import (apply_input, get_input, load_days, opening_evidence, place_data, save_draft,
                                snapshot_data, trip_data, trip_or_404, versioned)

router = APIRouter()
log = logging.getLogger("tripwise.trips")


@router.get("/trips", response_model=list[TripListItem])
def list_trips(user=Depends(signed_in), db=Depends(session)):
    draft = aliased(Snapshot)
    formal = aliased(Snapshot)
    status = case(
        (and_(formal.revision.is_not(None), or_(formal.input_revision != Trip.input_revision,
                                               draft.revision > formal.revision)), "changed"),
        (formal.revision.is_not(None), "confirmed"),
        (draft.revision.is_not(None), "draft"),
        else_="pending",
    )
    rows = db.execute(select(Trip, status)
                      .outerjoin(draft, and_(draft.trip_id == Trip.id, draft.kind == "draft"))
                      .outerjoin(formal, and_(formal.trip_id == Trip.id, formal.kind == "formal"))
                      .where(Trip.owner_id == user.id)
                      .order_by(Trip.first.desc(), Trip.id))
    return [{**trip_data(db, trip), "plan_status": plan_status} for trip, plan_status in rows]


@router.post("/trips", status_code=201, response_model=TripView)
def create_trip(data: TripInput, user=Depends(signed_in), db=Depends(session)):
    trip = Trip(owner_id=user.id)
    db.add(trip)
    apply_input(db, trip, data)
    db.commit()
    return trip_data(db, trip)


@router.get("/trips/{trip_id}", response_model=TripDetail)
def get_trip(trip_id: str, user=Depends(signed_in), db=Depends(session)):
    trip = trip_or_404(db, user.id, trip_id)
    return {**trip_data(db, trip), **{key: snapshot_data(db.get(Snapshot, (trip_id, key))) for key in ("draft", "formal")}}


@router.put("/trips/{trip_id}", response_model=TripView)
def update_trip(trip_id: str, data: TripUpdate, user=Depends(signed_in), db=Depends(session)):
    trip = trip_or_404(db, user.id, trip_id, lock=True)
    if trip.input_revision != data.input_revision:
        raise HTTPException(409, "旅行输入修订已变化")
    current = get_input(db, trip)
    if current.model_dump() != data.model_dump(exclude={"input_revision"}):
        apply_input(db, trip, data)
        trip.input_revision += 1
    db.commit()
    return trip_data(db, trip)


@router.delete("/trips/{trip_id}", status_code=204)
def delete_trip(trip_id: str, user=Depends(signed_in), db=Depends(session)):
    trip = trip_or_404(db, user.id, trip_id, lock=True)
    db.add(Audit(actor_id=user.id, action="delete_trip", resource=trip.id))
    db.delete(trip)
    db.commit()


def city_places(db, city, keys=None, limit=None):
    statement = select(Place).where(Place.city == city).order_by(Place.id)
    if keys is not None:
        statement = statement.where(Place.id.in_(keys))
    if limit is not None:
        statement = statement.limit(limit)
    return {place.id: place_data(place) for place in db.scalars(statement)}


async def evidence_report(db, amap, inputs, days, base=(), *, edit=False, manual_opening=(), previous_locations=None, previous_routes=None):
    keys = {item.id for day in days for item in day.activities if item.kind == "visit"}
    places = city_places(db, inputs.city, keys)
    opening = opening_evidence(db, inputs, keys)
    db.rollback()
    locations = await locate(amap, places, previous_locations)
    for key, hit in locations.items():
        prior = (previous_locations or {}).get(key, {})
        if prior.get("poi_id") == hit.get("poi_id"):
            for field in ("visit_advice", "group_id", "experience_id", "area_id", "included_experiences", "recommendation_reason"):
                if field in prior:
                    hit[field] = prior[field]
    prepare(places, locations, inputs)
    routes = await route_evidence(amap, inputs, days, locations, previous_routes)
    report = validate(inputs, days, places, opening, routes, locations, base, draft=edit)
    report["experience_score"] = experience_score(inputs, days, places, routes)
    by_slot = {(str(day.date), item.id, item.start, item.end) for day in days for item in day.activities
               if item.kind == "visit"}
    reviewed = {(item["date"], item["place_id"]): item for item in manual_opening
                if (item["date"], item["place_id"], item["start"], item["end"]) in by_slot}
    report["manual_opening"] = list(reviewed.values())
    report["issues"] = [issue for issue in report["issues"]
                        if issue["code"] != "opening_unknown" or (issue["date"], issue["place_id"]) not in reviewed]
    levels = {issue["severity"] for issue in report["issues"]}
    report["status"] = "invalid" if "error" in levels else "unverified" if "unverified" in levels else "valid"
    report["digest"] = digest({key: value for key, value in report.items() if key != "digest"})
    return report


@router.put("/trips/{trip_id}/draft", response_model=SnapshotView)
async def save(trip_id: str, data: Edit, request: Request, user=Depends(signed_in), db=Depends(session)):
    owner = user.id
    rate_limit(request, "edit", 20, 60)
    trip = trip_or_404(db, owner, trip_id)
    draft = versioned(db, trip, data.input_revision, data.revision)
    inputs, base = get_input(db, trip), load_days(draft)
    days = canonical(data.days)
    if [day.date for day in days] != inputs.dates or sum(len(day.activities) for day in days) > 32:
        raise HTTPException(422, "编辑范围或活动数无效")
    previous_manual = draft.report.get("manual_opening", []) if draft and draft.input_revision == trip.input_revision else []
    manual = previous_manual if data.manual_opening is None else [item.model_dump(mode="json") for item in data.manual_opening]
    previous_locations = draft.report.get("locations", {}) if draft and draft.input_revision == trip.input_revision else {}
    report = await evidence_report(db, request.app.state.amap, inputs, days, base, edit=True, manual_opening=manual,
                                   previous_locations=previous_locations,
                                   previous_routes=draft.report.get("routes", {}) if draft else {})
    if any(issue["code"] in ("fixed", "locked", "candidate") for issue in report["issues"]):
        raise HTTPException(422, report["issues"])
    trip = trip_or_404(db, owner, trip_id, lock=True)
    draft = versioned(db, trip, data.input_revision, data.revision)
    payload = encode(days)
    if (draft and draft.days == payload and draft.input_revision == trip.input_revision
            and report["manual_opening"] == previous_manual):
        for field in ("framework", "excluded_candidates", "accommodation_routes"):
            if field in draft.report:
                report[field] = draft.report[field]
        report["digest"] = digest({key: value for key, value in report.items() if key != "digest"})
        draft.report = report
        if report["status"] != "valid":
            draft.guide = None
        result = draft
    else:
        result = save_draft(db, trip, draft, payload, report)
    db.commit()
    return snapshot_data(result)


@router.post("/trips/{trip_id}/confirm", response_model=SnapshotView)
async def confirm(trip_id: str, data: Confirm, request: Request, user=Depends(signed_in), db=Depends(session)):
    owner = user.id
    rate_limit(request, "confirm", 20, 60)
    signature = digest(data.model_dump(mode="json"))

    def check_replay():
        replay = db.get(Confirmation, (trip_id, data.key), populate_existing=True)
        formal = db.get(Snapshot, (trip_id, "formal"), populate_existing=True)
        if replay and (replay.digest != signature or not formal or formal.revision != replay.revision):
            raise HTTPException(409, "该确认请求已用于另一份方案")
        return formal if replay else None

    trip = trip_or_404(db, owner, trip_id)
    if replay := check_replay():
        return snapshot_data(replay)
    draft = versioned(db, trip, data.input_revision, data.revision)
    if not draft or draft.input_revision != trip.input_revision or draft.report["digest"] != data.report_digest:
        raise HTTPException(409, "请先查看最新草稿和校验报告")
    reviewed_report = deepcopy(draft.report)
    inputs, days = get_input(db, trip), load_days(draft)
    fresh = await evidence_report(db, request.app.state.amap, inputs, days,
                                  manual_opening=reviewed_report.get("manual_opening", []),
                                  previous_locations=reviewed_report.get("locations", {}),
                                  previous_routes=reviewed_report.get("routes", {}))
    for field in ("framework", "excluded_candidates", "accommodation_routes"):
        if field in reviewed_report:
            fresh[field] = reviewed_report[field]
    fresh["digest"] = digest({key: value for key, value in fresh.items() if key != "digest"})
    if fresh["status"] != "valid":
        raise HTTPException(422, fresh)
    warnings = {issue["key"] for issue in fresh["issues"] if issue["severity"] == "warning"}
    reported = {issue["key"]: issue.get("evidence") for issue in reviewed_report["issues"] if issue["severity"] == "warning"}
    rechecked = {issue["key"]: issue.get("evidence") for issue in fresh["issues"] if issue["severity"] == "warning"}
    if (reported != rechecked or not warnings.issubset(data.acknowledged)
            or fresh["opening"] != reviewed_report.get("opening")):
        raise HTTPException(409, {"message": "请保存复验后的草稿并逐项确认警告", "report": fresh})
    trip = trip_or_404(db, owner, trip_id, lock=True)
    if replay := check_replay():
        return snapshot_data(replay)
    draft = versioned(db, trip, data.input_revision, data.revision)
    formal = db.get(Snapshot, (trip_id, "formal"), populate_existing=True)
    if formal and formal.revision != draft.revision and not data.replace:
        raise HTTPException(409, "请明确确认替换正式方案")
    if not formal or formal.revision != draft.revision or (data.replace and formal.guide != draft.guide):
        if not formal:
            formal = Snapshot(trip_id=trip.id, kind="formal")
            db.add(formal)
        else:
            db.add(Audit(actor_id=owner, action="replace_formal", resource=trip_id))
        formal.revision = draft.revision
        formal.input_revision = draft.input_revision
        formal.days, formal.report, formal.guide = deepcopy(draft.days), fresh, deepcopy(draft.guide)
        formal.confirmed_at = now()
    db.add(Confirmation(trip_id=trip_id, key=data.key, digest=signature, revision=draft.revision))
    db.commit()
    return snapshot_data(formal)


def job_data(job):
    return dict(id=job.id, status=job.status, result=job.result, input_revision=job.input_revision,
                revision=job.revision)


def retrieve_for_trip(inputs, keys, limit):
    with SessionLocal() as db:
        return local.retrieve(db, inputs.city, " ".join([inputs.city, *inputs.interests, inputs.request]),
                              place_ids=keys, limit=limit)


async def collect_local(inputs, keys=(), limit=12):
    try:
        return await asyncio.to_thread(retrieve_for_trip, inputs, keys, limit)
    except (ImportError, OSError):
        return []


def set_job(job_id, status, result):
    with SessionLocal.begin() as db:
        job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
        if job and job.status not in ("cancelled", "interrupted"):
            if status == "failed" and job.status == "guide":
                status = "guide_failed"
            job.status, job.result = status, {**job.result, **result}


async def run_job(app, owner, trip_id, job_id, data, guide_only):
    async with app.state.workers:
        try:
            await asyncio.wait_for(execute_job(app, owner, trip_id, job_id, data, guide_only), timeout=150 if guide_only else 240)
        except (TimeoutError, ProviderError, ValidationError, HTTPException) as error:
            message = ("生成超时" if isinstance(error, TimeoutError) else "任务数据、上游响应或修订无效")
            if isinstance(error, ProviderError):
                message = str(error)
            set_job(job_id, "failed", {"message": message})
        except Exception:
            log.error("生成任务异常 job=%s", job_id)
            set_job(job_id, "failed", {"message": "生成任务失败，请重试"})


async def execute_job(app, owner, trip_id, job_id, data, guide_only):
    with SessionLocal.begin() as db:
        trip = trip_or_404(db, owner, trip_id, lock=True)
        job = db.get(Job, job_id)
        if not job or job.status != "queued":
            return
        draft = versioned(db, trip, data.input_revision, data.revision)
        job.status = "guide" if guide_only else "planning"
        inputs, base = get_input(db, trip), load_days(draft)
        old_report = draft.report if draft else {}
        keys = {*inputs.choices, *(item.id for item in inputs.fixed),
                *(item.id for day in base for item in day.activities if item.kind == "visit" and (guide_only or data.scope))}
        index = city_places(db, inputs.city, limit=30)
        index.update(city_places(db, inputs.city, keys))
    model = TaskModel(app.state.ai)
    linked = await collect_local(inputs, tuple(keys) if guide_only else ())
    if not guide_only:
        with SessionLocal() as db:
            index.update(city_places(db, inputs.city, {item["place_id"] for item in linked}))
            opening = opening_evidence(db, inputs, index)
        locations = await locate(app.state.amap, index, old_report.get("locations", {}))
        index, excluded = prepare(index, locations, inputs)
        discovery_notes = []
        discovery_sources = []
        framework = None
        if not data.activity_ids:
            for search_round in range(2):
                needs = coverage(inputs, index, [*linked, *discovery_sources])
                if framework:
                    needs.extend(framework.search_needs)
                if not needs:
                    break
                discovered, warning = await web.discover(app.state.client, model, inputs, needs)
                if warning:
                    discovery_notes.append(warning)
                for item in discovered:
                    try:
                        # Exact city-qualified name matching through the existing resolver.
                        probe = dict(id="discovered", city=inputs.city, name=item["name"],
                                     aliases=[], map_poi=None)
                        hit = await app.state.amap.locate(probe)
                    except ProviderError:
                        hit = None
                    if not hit or unsuitable(hit):
                        continue
                    with SessionLocal() as db:
                        record = store_hit(db, inputs.city, hit)
                        stored = db.get(Place, record["id"])
                        stored.details = {**(stored.details or {}),
                            **{field: item.get(field) for field in ("reason", "interests", "parent_name", "nearby")},
                            "knowledge_source": item["source"]}
                        db.commit()
                        record = place_data(stored)
                    index[record["id"]] = record
                    locations[record["id"]] = hit
                    discovery_sources.append(dict(id="discovery-" + record["id"] + "-" + str(len(discovery_sources)), place_id=record["id"],
                        source=item["source"], text=item["text"], verified=False, score=None,
                        valid_from=None, valid_to=None, visit_advice=item["visit_advice"]))
                index, rejected = prepare(index, locations, inputs)
                excluded.extend(rejected)
                # Amap remains a bounded fallback when travel discovery returns insufficient candidates.
                if len({p.get("group_id", key) for key, p in index.items()}) < len(inputs.dates):
                    queries = framework.search_needs[:2] if framework and framework.search_needs else [
                        " ".join(inputs.interests) + " 旅游景点", "博物馆 公园 历史街区"]
                    for term in queries:
                        try:
                            hits = await app.state.amap.search(inputs.city, term)
                        except ProviderError:
                            continue
                        for hit in hits[:8]:
                            if unsuitable(hit):
                                continue
                            with SessionLocal() as db:
                                record = store_hit(db, inputs.city, hit)
                            index[record["id"]] = record
                            locations[record["id"]] = hit
                    index, rejected = prepare(index, locations, inputs)
                    excluded.extend(rejected)
                framework, warning = await design(model, inputs, index, base, data.scope)
                if warning:
                    discovery_notes.append(warning)
                if not framework.search_needs:
                    break
            if framework is None:
                framework, warning = await design(model, inputs, index, base, data.scope)
                if warning:
                    discovery_notes.append(warning)
        ranked = sorted(index.values(), key=lambda item: (
            item["id"] not in keys, inputs.choice_order.index(item["id"])
            if item["id"] in inputs.choice_order else len(inputs.choice_order)))
        index = {item["id"]: item for item in ranked[:40]}
        # Protected records are retained, including candidates outside a local replan's dates.
        with SessionLocal() as db:
            restored = city_places(db, inputs.city, keys)
            for key, place in restored.items():
                index.setdefault(key, place)
            opening = opening_evidence(db, inputs, index)
        missing = {key: index[key] for key in keys if key in index and key not in locations}
        locations.update(await locate(app.state.amap, missing, old_report.get("locations", {})))
        locations = {key: value for key, value in locations.items() if key in index}
        boundary_routes = {}
        if inputs.accommodation and not data.activity_ids:
            try:
                hotel = await app.state.amap.locate(dict(id="accommodation", city=inputs.city,
                    name=inputs.accommodation, aliases=[], map_poi=None))
                if hotel:
                    for day in (framework.days if framework else []):
                        ids = [key for key in day.core_ids if key in locations]
                        if not ids:
                            continue
                        start, end = inputs.window(day.date)
                        outward = await app.state.amap.route(inputs.city, inputs.mode, day.date, start,
                                                           hotel["coordinates"], locations[ids[0]]["coordinates"])
                        homeward = await app.state.amap.route(inputs.city, inputs.mode, day.date, max(start, end-90),
                                                            locations[ids[-1]]["coordinates"], hotel["coordinates"])
                        boundary_routes[str(day.date)] = {"outward": outward, "homeward": homeward}
                else:
                    discovery_notes.append("住宿地点未匹配，未计入住宿往返时间")
            except ProviderError:
                discovery_notes.append("住宿往返路线查询失败，需自行预留时间")
    else:
        ranked = [index[key] for key in keys if key in index]
    if ranked:
        try:
            network, notice = await asyncio.wait_for(web.search(app.state.client, inputs.city, ranked[:12]), timeout=10)
        except TimeoutError:
            network, notice = [], "网络资料补查超时"
    else:
        network, notice = [], "缺少可供检索的地点"
    if not guide_only:
        network = [*discovery_sources, *network]
    sources = web.merge(linked, network)
    notes = [note for note in (notice, None if linked else "本地向量资料未命中或未配置") if note]
    if not guide_only:
        notes.extend(discovery_notes)
    revision = data.revision
    if not guide_only:
        for key, location in locations.items():
            details = index[key].get("details") or {}
            if details.get("reason"):
                location["recommendation_reason"] = details["reason"]
            if index[key].get("included_experiences"):
                location["included_experiences"] = index[key]["included_experiences"]
            location.pop("visit_advice", None)
        for source in network:
            location = locations.get(source["place_id"])
            advice = source.get("visit_advice") or {}
            if location is None or not advice:
                continue
            saved = location.setdefault("visit_advice", {})
            for field, quote, keys in (("duration", "duration_quote", ("minimum_stay", "suggested_stay")),
                                       ("time", "time_quote", ("start_window",))):
                if quote in advice and quote not in saved:
                    saved.update({key: advice[key] for key in (*keys, quote)})
                    saved[field + "_source"] = source["source"]
        days, report = await generate(app.state.amap, model, inputs, index, opening,
                                      base, data.scope, sources, locations, data.activity_ids, framework=framework, boundary_routes=boundary_routes)
        scored_days = days if days is not None else [Day.model_validate(day) for day in report.get("preview_days", [])]
        if scored_days:
            report["experience_score"] = experience_score(inputs, scored_days, index, report["routes"], framework)
        report["framework"] = framework.model_dump(mode="json") if framework else old_report.get("framework")
        if data.scope and report.get("framework") and old_report.get("framework"):
            changed = {item["date"]: item for item in report["framework"]["days"]}
            unchanged = {item["date"]: item for item in old_report["framework"]["days"]}
            report["framework"]["days"] = [changed.get(str(day), unchanged.get(str(day))) for day in inputs.dates
                                           if str(day) in changed or str(day) in unchanged]
        report["accommodation_routes"] = boundary_routes
        report["excluded_candidates"] = excluded
        preview_days = report.pop("preview_days", None)
        candidate_days = encode(days) if days is not None else preview_days
        if data.scope and candidate_days is not None and candidate_days == encode(canonical(base)):
            set_job(job_id, "unchanged", {"message": "未找到更合适的时段，当前安排已保留。重排可以同时调整多个未锁定活动。", "notices": notes})
            return
        if days is None:
            if preview_days:
                with SessionLocal.begin() as db:
                    trip = trip_or_404(db, owner, trip_id, lock=True)
                    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
                    if not job or job.status != "planning":
                        return
                    versioned(db, trip, data.input_revision, revision)
                    job.status = "preview"
                    job.result = {"preview": {"days": preview_days, "report": report, "scope": list(map(str, data.scope))}, "notices": notes}
            else:
                set_job(job_id, "failed", {"report": report, "notices": notes})
            return
        report["sources"] = [{key: value for key, value in item.items() if key != "text"} for item in sources]
        report["digest"] = digest({key: value for key, value in report.items() if key != "digest"})
        with SessionLocal.begin() as db:
            trip = trip_or_404(db, owner, trip_id, lock=True)
            job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
            if not job or job.status != "planning":
                return
            draft = versioned(db, trip, data.input_revision, revision)
            current_opening = opening_evidence(db, inputs, index)
            if opening != current_opening:
                raise HTTPException(409, "校验期间开放资料发生更新，请重新生成")
            draft = save_draft(db, trip, draft, encode(days), report)
            revision = draft.revision
            job.status = "guide"
            job.result = {"draft_revision": revision, "notices": notes}
    else:
        days, report = base, old_report
        if not days or report.get("status") != "valid":
            raise HTTPException(422, "请先保存已经通过校验的行程")
    try:
        visit_ids = {item.id for day in days for item in day.activities if item.kind == "visit"}
        with SessionLocal() as db:
            documents = db.scalars(select(Knowledge).where(Knowledge.place_id.in_(visit_ids))
                                   .order_by(Knowledge.version.desc()).limit(64))
            local_notes = {}
            for doc in documents:
                local_notes.setdefault((doc.place_id, doc.source), {
                    "id": doc.id, "place_id": doc.place_id, "text": doc.content,
                    "source": doc.source, "verified": doc.verified,
                    "valid_from": str(doc.valid_from) if doc.valid_from else None,
                    "valid_to": str(doc.valid_to) if doc.valid_to else None,
                })
        guide_sources = web.merge([item for item in sources if item["place_id"] in visit_ids], list(local_notes.values()))
        names = {key: index[key]["name"] for key in visit_ids if key in index}
        preferences = inputs.model_dump(include={"interests", "style", "request"})
        try:
            guide = await generate_guide(model, days, report, guide_sources, places=names, preferences=preferences)
        except ProviderError as error:
            if not guide_only or str(error) not in {"百炼调用失败或响应格式无效", "百炼调用超时"}:
                raise
            guide = await generate_guide(model, days, report, guide_sources, places=names, preferences=preferences)
    except (ProviderError, ValidationError) as error:
        set_job(job_id, "guide_failed", {"draft_revision": revision, "notices": notes,
                                         "message": str(error) if isinstance(error, ProviderError) else "攻略格式无效"})
        return
    with SessionLocal.begin() as db:
        trip = trip_or_404(db, owner, trip_id, lock=True)
        job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
        if not job or job.status != "guide":
            return
        draft = versioned(db, trip, data.input_revision, revision)
        draft.guide = guide
        formal = db.get(Snapshot, (trip_id, "formal"))
        if formal and formal.revision == draft.revision and formal.days == draft.days and formal.input_revision == draft.input_revision:
            formal.guide = deepcopy(guide)
        job.status = "completed"
        job.result = {"draft_revision": revision, "notices": notes}


async def queue_job(request, db, owner, trip_id, data, guide_only, *, automatic=False):
    trip = trip_or_404(db, owner, trip_id, lock=True)
    draft = versioned(db, trip, data.input_revision, data.revision)
    if guide_only and (not draft or draft.input_revision != trip.input_revision or draft.report["status"] != "valid"):
        raise HTTPException(422, "攻略需要当前有效草稿")
    if not guide_only and data.scope and (not draft or draft.input_revision != trip.input_revision
                                        or not set(data.scope).issubset(get_input(db, trip).dates)):
        raise HTTPException(422, "局部重排需要有效日期及同修订的草稿")
    if not guide_only and data.activity_ids:
        if not draft or not data.scope:
            raise HTTPException(422, "活动级重排需要指定日期及已有草稿")
        fixed = {item.id for item in get_input(db, trip).fixed}
        editable = {item.id for day in load_days(draft) if day.date in data.scope
                    for item in day.activities if not item.locked and item.id not in fixed}
        if not set(data.activity_ids).issubset(editable):
            raise HTTPException(422, "活动级重排只能包含指定日期中的未锁定活动")
    pending = db.scalar(select(Job).where(Job.trip_id == trip_id, Job.status.in_(("queued", "planning", "guide"))))
    if pending:
        if guide_only and pending.input_revision == data.input_revision and pending.result.get("draft_revision") == data.revision:
            return job_data(pending)
        raise HTTPException(409, "已有运行中的生成任务")
    if guide_only and automatic:
        attempted = db.scalar(select(Job).where(
            Job.trip_id == trip_id, Job.input_revision == data.input_revision,
            Job.result["draft_revision"].as_integer() == data.revision,
        ).order_by(Job.created_at.desc()).limit(1))
        if attempted:
            has_guide = draft.guide and not draft.guide.get("stale_dates")
            if attempted.status in ("guide_failed", "cancelled", "interrupted") or (
                    attempted.status == "completed" and has_guide):
                return job_data(attempted)
    rate_limit(request, "generation", 10, 60)
    tasks = request.app.state.tasks
    if len(tasks) >= 12:
        raise HTTPException(503, "生成队列暂满")
    job = Job(trip_id=trip_id, input_revision=data.input_revision, revision=data.revision, status="queued",
              result={"draft_revision": data.revision} if guide_only else {})
    db.add(job)
    db.commit()
    task = asyncio.create_task(run_job(request.app, owner, trip_id, job.id, data, guide_only))
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return job_data(job)


@router.post("/trips/{trip_id}/generate", status_code=202)
async def start_generation(trip_id: str, data: Generate, request: Request, user=Depends(signed_in), db=Depends(session)):
    return await queue_job(request, db, user.id, trip_id, data, False)


@router.post("/trips/{trip_id}/guide", status_code=202)
async def regenerate_guide(trip_id: str, data: Version, request: Request, automatic: bool = False,
                           user=Depends(signed_in), db=Depends(session)):
    return await queue_job(request, db, user.id, trip_id, data, True, automatic=automatic)


@router.get("/trips/{trip_id}/jobs/{job_id}")
def job_status(trip_id: str, job_id: str, user=Depends(signed_in), db=Depends(session)):
    trip_or_404(db, user.id, trip_id)
    job = db.get(Job, job_id)
    if not job or job.trip_id != trip_id:
        raise HTTPException(404, "任务不存在")
    return job_data(job)


@router.delete("/trips/{trip_id}/jobs/{job_id}")
def cancel(trip_id: str, job_id: str, user=Depends(signed_in), db=Depends(session)):
    trip_or_404(db, user.id, trip_id, lock=True)
    job = db.scalar(select(Job).where(Job.id == job_id, Job.trip_id == trip_id).with_for_update())
    if not job:
        raise HTTPException(404, "任务不存在")
    if job.status in ("queued", "planning", "guide"):
        job.status = "cancelled"
        db.commit()
    return job_data(job)


