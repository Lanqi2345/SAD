from app.services.generation_trace import emit, generation_task, input_receipt
import asyncio
from hashlib import sha256
from copy import deepcopy
import logging
import os
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import and_, case, or_, select
from sqlalchemy.orm import aliased

from app.agents.framework import experience_score, synchronize_framework, Framework, FrameworkDay, QUALITY_THRESHOLD
from app.services.candidates import prepare, unsuitable, public_candidate, popular_catalog
from app.services.meals import meal_breaks
from app.services.travel_quality import tourism_status, intent_issues, regional_issues, daily_metrics
from app.agents.guide import generate_guide
from app.agents.planning import locate, route_evidence
from app.agents.autonomous import generate_autonomous
from datetime import datetime, timedelta
from sqlalchemy.exc import OperationalError
from app.api.online_place import store_hit
from app.api.auth import rate_limit, signed_in
from app.integrations.providers import ProviderError, TaskModel, TaskAmap, failure_kind,poi_name,location_names,identity_eligible,identity_place_type
from app.models import Audit, Confirmation, Job, Knowledge, Place, Snapshot, Trip, now
from app.rag import web
from app.repositories.db import SessionLocal, session
from app.schemas import Day, Confirm, Edit, Generate, GuideRequest, SnapshotView, TripDetail, TripInput, TripListItem, TripUpdate, TripView, Version, ProposedActivity
from app.services.constraints import canonical, digest, encode, validate
from app.services.trips import (apply_input, get_input, load_days, opening_evidence, place_data, save_draft,
                                snapshot_data, trip_data, trip_or_404, versioned, manual_removals)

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
    input_receipt(trip.id, data.model_dump(mode="json", include=data.model_fields_set), data)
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
    input_receipt(trip.id, data.model_dump(mode="json", include=data.model_fields_set), get_input(db, trip))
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
    records = [place_data(place) for place in db.scalars(statement)]
    if keys is None:
        records = [place for place in records if public_candidate(place)]
        seeds = popular_catalog()
        records.sort(key=lambda place: (place["id"] not in seeds, place["id"]))
    if limit is not None:
        records = records[:limit]
    return {place["id"]: place for place in records}


async def evidence_report(db, amap, inputs, days, base=(), *, edit=False, manual_opening=(), previous_locations=None, previous_routes=None, previous_boundaries=None, previous_intents=None, previous_framework=None, activity_places=None, refresh=False):
    keys = {item.id for day in days for item in day.activities if item.kind == "visit"}
    places = city_places(db, inputs.city, keys)
    places.update({k:p for k,p in (activity_places or {}).items() if k in keys})
    canonical_keys = {p.get("canonical_place_id",k) for k,p in places.items()}
    opening = opening_evidence(db, inputs, keys | canonical_keys)
    for k,p in places.items():
        for when in inputs.dates:
            if p.get("canonical_place_id") and (str(when),p["canonical_place_id"]) in opening:
                opening[(str(when),k)] = opening[(str(when),p["canonical_place_id"])]
    db.rollback()
    locations = await locate(amap, {k:p for k,p in places.items() if p.get("details",{}).get("source") != "ai_proposal"}, previous_locations, reuse=not refresh)
    if refresh or any(p.get("details",{}).get("source")=="ai_proposal" and k not in locations for k,p in places.items()):
        task_amap=TaskAmap(amap)
        pending=[(k,p) for k,p in places.items() if p.get("details",{}).get("source")=="ai_proposal" and (refresh or k not in locations)][:8]
        for key,place in pending:
            try:
                prior_intent=next((i for i in (previous_intents or []) if i.get("id")==key),{})
                item=ProposedActivity(name=place["name"],location_name=prior_intent.get("location_name", ""),experience_intent=prior_intent.get("experience_intent", ""),district=place.get("details",{}).get("district") or prior_intent.get("district") or "",suggested_start=540,suggested_end=600,
                    preferred_duration_minutes=60,minimum_duration_minutes=1)
                record,hit=await resolve_proposed_place(task_amap,inputs,item,{})
                places[key]={**record,"id":key,"canonical_place_id":record["id"]}
                locations[key]=hit
                emit("place.preview_verified",activity_id=key,canonical_id=record["id"],hit=hit)
            except ProviderError as error:
                emit("place.preview_still_unverified",activity_id=key,reason=str(error))
    for key, hit in locations.items():
        prior = (previous_locations or {}).get(key, {})
        if prior.get("poi_id") == hit.get("poi_id"):
            for field in ("visit_advice", "group_id", "experience_id", "area_id", "included_experiences", "recommendation_reason"):
                if field in prior:
                    hit[field] = prior[field]
    curated, _ = prepare(places, locations, inputs)
    places.update(curated)
    routes = await route_evidence(amap, inputs, days, locations, previous_routes, reuse=not refresh)
    bounds = {}
    active_legs={f"{day.date}/{a.id}/{b.id}" for day in days for stops in [[a for a in day.activities if a.kind=="visit"]] for a,b in zip(stops,stops[1:])}
    for k,v in (previous_routes or {}).items():
        if k in active_legs and k not in routes and v.get("source") in {"ai_estimate","unknown","same_poi"}:
            routes[k] = v
    for intent in previous_intents or ():
        if intent.get("id") in places:places[intent["id"]]["_activity_type"]=intent.get("activity_type","sightseeing")
    report = validate(inputs, days, places, opening, routes, locations, base, draft=edit, provisional=True, activity_intents=previous_intents or ())
    report["activity_places"] = {k:p for k,p in places.items() if k in (activity_places or {}) or p.get("_task_tourism")}
    report["meal_arrangements"] = [b for d in days for b in meal_breaks(d,inputs)]
    report["daily_metrics"] = daily_metrics(inputs, days, places, routes, bounds)
    if previous_framework:
        try:
            frame = Framework.model_validate(deepcopy(previous_framework))
            synchronize_framework(inputs, frame, days, places, routes, bounds)
            report["framework"] = frame.model_dump(mode="json")
            report["experience_score"] = experience_score(inputs, days, places, routes, frame, bounds)
        except ValidationError:
            pass
    by_slot = {(str(day.date), item.id, item.start, item.end) for day in days for item in day.activities
               if item.kind == "visit"}
    reviewed = {(item["date"], item["place_id"]): item for item in manual_opening
                if (item["date"], item["place_id"], item["start"], item["end"]) in by_slot}
    report["manual_opening"] = list(reviewed.values())
    report["issues"] = [issue for issue in report["issues"]
                        if issue["code"] != "opening_unknown" or (issue["date"], issue["place_id"]) not in reviewed]
    levels = {issue["severity"] for issue in report["issues"]}
    report["status"] = "invalid" if "error" in levels else "unverified" if "unverified" in levels else "valid"
    if report.get("experience_issues") and report["status"] != "invalid":
        report["issues"].append(dict(key="quality_requires_repair", code="quality_requires_repair", severity="warning",
            date=None, place_id=None, message="体验质量低于参考目标，保留为优化建议", evidence=None))
    report["digest"] = digest({key: value for key, value in report.items() if key != "digest"})
    return report


@router.put("/trips/{trip_id}/draft", response_model=SnapshotView)
async def save(trip_id: str, data: Edit, request: Request, user=Depends(signed_in), db=Depends(session)):
    owner = user.id
    rate_limit(request, "edit", 20, 60)
    trip = trip_or_404(db, owner, trip_id)
    draft = versioned(db, trip, data.input_revision, data.revision)
    inputs, base = get_input(db, trip), load_days(draft)
    metadata = draft.report if draft else {}
    if data.preview_job_id:
        preview_job = db.get(Job, data.preview_job_id)
        if (not preview_job or preview_job.trip_id != trip_id or preview_job.status != "preview"
                or preview_job.input_revision != data.input_revision or preview_job.revision != data.revision):
            raise HTTPException(409, "预览任务与当前旅行修订不一致")
        metadata = preview_job.result.get("preview", {}).get("report", {})
    days = canonical(data.days)
    if [day.date for day in days] != inputs.dates or sum(len(day.activities) for day in days) > 168:
        raise HTTPException(422, "编辑范围或活动数无效")
    previous_manual = draft.report.get("manual_opening", []) if draft and draft.input_revision == trip.input_revision else []
    manual = previous_manual if data.manual_opening is None else [item.model_dump(mode="json") for item in data.manual_opening]
    previous_locations = metadata.get("locations", {})
    report = await evidence_report(db, request.app.state.amap, inputs, days, base, edit=True, manual_opening=manual,
                                   previous_locations=previous_locations,
                                   previous_routes=metadata.get("routes", {}),
                                   previous_boundaries=metadata.get("accommodation_routes", {}),
                                   previous_intents=metadata.get("activity_intents"), previous_framework=metadata.get("framework"), activity_places=metadata.get("activity_places"), refresh=data.refresh_routes)
    report["manual_removed_places"] = manual_removals(base,days,metadata.get("manual_removed_places"))
    for field in ("generation_mode", "autonomous", "budget_check", "ai_budget", "ai_failures"):
        if field in metadata:
            report[field] = deepcopy(metadata[field])
    if any(issue["severity"] == "error" for issue in report["issues"]):
        raise HTTPException(422, report["issues"])
    trip = trip_or_404(db, owner, trip_id, lock=True)
    draft = versioned(db, trip, data.input_revision, data.revision)
    if metadata.get("framework"):
        try:
            frame = Framework.model_validate(deepcopy(metadata["framework"]))
        except ValidationError:
            frame = Framework(days=[FrameworkDay(date=day.date, theme="", area="") for day in days])
        display_places = {**report.get("activity_places", {}), **city_places(db, inputs.city, {a.id for day in days for a in day.activities if a.kind == "visit"})}
        synchronize_framework(inputs, frame, days, display_places, report["routes"], report.get("accommodation_routes"))
        report["framework"] = frame.model_dump(mode="json")
    payload = encode(days)
    if (draft and draft.days == payload and draft.input_revision == trip.input_revision
            and report["manual_opening"] == previous_manual):
        for field in ("excluded_candidates",):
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
                                  previous_routes=reviewed_report.get("routes", {}),
                                  previous_boundaries=reviewed_report.get("accommodation_routes", {}),
                                  previous_intents=reviewed_report.get("activity_intents"), previous_framework=reviewed_report.get("framework"), activity_places=reviewed_report.get("activity_places"))
    for field in ("excluded_candidates", "activity_intents", "generation_mode", "autonomous", "ai_budget", "ai_failures"):
        if field in reviewed_report:
            fresh[field] = reviewed_report[field]
    fresh["digest"] = digest({key: value for key, value in fresh.items() if key != "digest"})
    if any(i["severity"]=="error" for i in fresh["issues"]):
        raise HTTPException(422, fresh)
    warnings = {issue["key"] for issue in fresh["issues"] if issue["severity"] != "error"}
    reported = {issue["key"]: issue.get("evidence") for issue in reviewed_report["issues"] if issue["severity"] != "error"}
    rechecked = {issue["key"]: issue.get("evidence") for issue in fresh["issues"] if issue["severity"] != "error"}
    if not data.acknowledge_all and (reported != rechecked or not warnings.issubset(data.acknowledged)
            or fresh["opening"] != reviewed_report.get("opening")):
        raise HTTPException(409, {"message": "请保存复验后的草稿并统一确认风险提示", "report": fresh})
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
        from app.services.guide_tasks import retained_guide,merge_guide
        carried=retained_guide(formal.guide,load_days(draft)) if formal.guide else None
        if carried and carried['days']:
            draft.guide=merge_guide(carried,draft.guide or {'days':[],'sources':[]},load_days(draft))
        formal.revision = draft.revision
        formal.input_revision = draft.input_revision
        formal.days, formal.report, formal.guide = deepcopy(draft.days), fresh, deepcopy(draft.guide)
        formal.confirmed_at = now()
    if formal:
        formal.report = {**fresh, "confirmation_note": data.note}
        formal.report = {**formal.report, "digest": digest({k:v for k,v in formal.report.items() if k != "digest"})}
    db.add(Audit(actor_id=owner, action="confirm_trip", resource=trip_id))
    db.add(Confirmation(trip_id=trip_id, key=data.key, digest=signature, revision=draft.revision))
    db.commit()
    return snapshot_data(formal)


def job_data(job):
    return dict(id=job.id, status=job.status, result=job.result, input_revision=job.input_revision,
                revision=job.revision)


def set_job(job_id, status, result):
    with SessionLocal.begin() as db:
        job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
        if job and job.status not in ("cancelled", "interrupted"):
            if status == "failed" and job.status == "guide":
                status = "guide_failed"
            job.status, job.result = status, {**job.result, **result}
            emit("task.status", status=status, result=job.result)


@generation_task
async def run_job(app, owner, trip_id, job_id, data, guide_only):
    async with app.state.workers:
        try:
            await asyncio.wait_for(execute_job(app, owner, trip_id, job_id, data, guide_only), timeout=max(60,min(600,int(os.getenv("TRIPWISE_GUIDE_TIMEOUT_SECONDS","300")))) if guide_only else max(120, min(600, int(os.getenv("TRIPWISE_GENERATION_TIMEOUT_SECONDS", "360")))))
        except (TimeoutError, ProviderError, ValidationError, HTTPException) as error:
            emit("task.error", exception=type(error).__name__, kind=failure_kind(error),
                 message=str(error), failures=getattr(error,"failures",[]))
            message = ("生成超时" if isinstance(error, TimeoutError) else "任务数据、上游响应或修订无效")
            if isinstance(error, ProviderError):
                message = str(error)
            set_job(job_id, "guide_failed" if guide_only else "failed", {"message": message, "error_kind": failure_kind(error),
                                     "failures": getattr(error,"failures",[])})
        except Exception as error:
            emit("task.error", exception=type(error).__name__, message=str(error))
            log.error("生成任务异常 job=%s", job_id)
            set_job(job_id, "guide_failed" if guide_only else "failed", {"message": "生成任务失败，请重试"})


async def execute_job(app, owner, trip_id, job_id, data, guide_only):
    # Only explicit user choices/anchors and the existing scoped plan are read before AI.
    with SessionLocal.begin() as db:
        trip = trip_or_404(db, owner, trip_id, lock=True)
        job = db.get(Job, job_id)
        if not job or job.status != "queued":
            return
        draft = confirmed_snapshot(db,trip,data) if guide_only else versioned(db,trip,data.input_revision,data.revision)
        job.status = "guide" if guide_only else "planning"
        inputs, base = get_input(db, trip), load_days(draft)
        saved_base = base
        if not guide_only and data.scope and data.draft_days is not None:
            base = canonical(data.draft_days)
        old_report = deepcopy(draft.report) if draft else {}
        if not guide_only and data.preview_job_id:
            preview_job = db.get(Job,data.preview_job_id)
            old_report = deepcopy(preview_job.result.get("preview",{}).get("report",old_report))
        if not guide_only and data.scope:
            old_report["manual_removed_places"] = manual_removals(saved_base,base,old_report.get("manual_removed_places"))
            for when in data.scope:
                key=str(when)
                old_report["manual_removed_places"][key]=list(set(old_report["manual_removed_places"].get(key,[])) | set(data.excluded_place_ids))
        excluded_ids = set(data.excluded_place_ids) if not guide_only else set()
        if not guide_only:
            excluded_ids.update(k for when in data.scope for k in old_report.get("manual_removed_places",{}).get(str(when),[]))
        if excluded_ids:
            removed = city_places(db,inputs.city,excluded_ids)
            names = [n for p in removed.values() for n in [p["name"],*p.get("aliases",[])]]
            names.extend((old_report.get("activity_places",{}).get(k) or {}).get("name",k) for k in excluded_ids if k not in removed)
            inputs = inputs.model_copy(update={"excluded":list(dict.fromkeys([*inputs.excluded,*names])),
                "choices":{k:v for k,v in inputs.choices.items() if k not in excluded_ids or v=="required"}})
        keys = {*inputs.choices, *(a.id for a in inputs.fixed),
                *(a.id for d in base for a in d.activities if a.kind == "visit")}
        specified = city_places(db, inputs.city, keys)
        emit("requirements", raw_preferences=trip.preferences, parsed=inputs, base=base, generate_request=data)
    model = TaskModel(app.state.ai)
    if guide_only:
        return await execute_guide(app, owner, trip_id, job_id, data, inputs, base, old_report, specified, model)

    task_amap = TaskAmap(app.state.amap)

    def progress(stage):
        set_job(job_id, "planning", {"stage": stage})

    async def resolve(item):
        return await resolve_proposed_place(task_amap, inputs, item, specified)

    def load_opening(places):
        with SessionLocal() as db:
            return opening_evidence(db, inputs, places)

    async def supplement(places, conflicts):
        # Explicit fact gaps only; no discovery, interest searches, or embeddings.
        ids = {i.get("place_id") for i in conflicts if i["code"] in {"opening", "opening_unknown", "time_intent"}}
        targets = [p for k,p in places.items() if k in ids][:4]
        if not targets:
            return []
        emit("evidence_search.decision", reason="specific_execution_fact_gap", targets=targets)
        try:
            sources, notice = await asyncio.wait_for(web.search(app.state.client, inputs.city, targets), timeout=12)
        except TimeoutError:
            return []
        # Search snippets are contextual evidence, never promoted to verified opening facts.
        return [{"source": s["source"], "place_id": s["place_id"], "text": s["text"][:500], "verified": False} for s in sources[:8]]

    days, report = await generate_autonomous(task_amap, model, inputs, specified, base, data.scope,
        resolve, load_opening, mutable_ids=data.activity_ids, previous_report=old_report, progress=progress, supplement=supplement)
    if days is None:
        set_job(job_id, "failed", {"message": "AI行程在有限修复后仍有不可执行问题，原有行程已保留", "report": report})
        return
    emit("planning.daily_metrics", days=report["daily_metrics"])
    # Retry persistence alone, never re-run AI after a transient database error.
    for attempt in range(2):
        try:
            with SessionLocal.begin() as db:
                trip = trip_or_404(db, owner, trip_id, lock=True)
                job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
                if not job or job.status != "planning":
                    return
                draft = versioned(db, trip, data.input_revision, data.revision)
                if report["status"] == "unverified" or data.scope:
                    job.status = "preview"
                    job.result = {"preview": {"days": encode(days), "report": report, "scope": list(map(str,data.scope))}, "stage": "completed", "notices": []}
                else:
                    draft = save_draft(db, trip, draft, encode(days), report)
                    job.status = "completed"
                    job.result = {"draft_revision": draft.revision, "stage": "completed", "notices": []}
            emit("database.preview_committed" if report["status"] == "unverified" or data.scope else "database.draft_committed", days=days, report=report)
            emit("task.status", status=job.status, result=job.result)
            return
        except OperationalError:
            if attempt:
                raise
            emit("database.write_retry", attempt=2)
            await asyncio.sleep(.2)


async def resolve_proposed_place(amap, inputs, item, specified):
    standard=item.location_name or item.name
    # A floor/venue inside a building is the actual destination, not the whole building.
    if (not item.id and item.location_name
            and re.search(r"观光厅|观景台|[0-9一二三四五六七八九十]+层|校区|分馆", item.name[len(standard):])):
        standard=location_names(item.name)[-1]
    reference_name=item.location_name if standard!=item.location_name and item.location_name and re.search("大厦|大楼|建筑|场馆",item.location_name) else ""
    names=location_names(standard,inputs.city)
    known = specified.get(item.id)
    if known and known.get("details",{}).get("source")=="ai_proposal":known=None
    if not known:
        requested_name=poi_name(standard,inputs.city)
        selected=[p for p in specified.values() if requested_name in {poi_name(n,inputs.city) for n in [p["name"],*p.get("aliases",[])]}]
        if len(selected)==1:
            known=selected[0]
            emit("place.selected_identity",name=item.name,place_id=known["id"],basis="unique_current_trip_name_alias")
    if known:
        expected = {poi_name(n,inputs.city) for n in [known["name"], *known.get("aliases", [])]}
        requested = item.location_name or item.name
        stem = re.split(r"[（(]", requested)[0]
        if poi_name(requested,inputs.city) not in expected:
            parts=[poi_name(n,inputs.city) for n in re.split(r"[·•]",requested)]
            explicit_main=not item.location_name and len(parts)==2 and bool(set(parts)&expected)
            if explicit_main:standard=known["name"]
            if not explicit_main and poi_name(stem,inputs.city) not in expected:
                raise ProviderError("指定地点ID与名称身份冲突：" + requested)
            emit("place.identity_annotation", place_id=item.id, supplied_name=requested,
                 canonical_name=known["name"], basis="parenthetical_experience_not_separate_verified_poi")
    if not known:
        with SessionLocal() as db:
            # Exact requested identity only, never a whole-city candidate read.
            rows = db.scalars(select(Place).where(Place.city == inputs.city,
                or_(Place.name.in_(names),*(Place.aliases.contains([n]) for n in names))).limit(8))
            matches = [place_data(p) for p in rows]
            emit("place.database_identity", name=item.name, district=item.district, matches=matches)
            area=[p for p in matches if item.district and item.district in str(p.get("details",{}).get("district", ""))]
            trusted=[p for p in matches if p.get("map_poi") and p.get("details",{}).get("source")=="amap" and p.get("details",{}).get("checked_at") and p.get("details",{}).get("coordinates")]
            known=area[0] if len(area)==1 else trusted[0] if len(trusted)==1 else matches[0] if len(matches)==1 else None
            emit("place.database_choice",name=item.name,selected=known["id"] if known else None,basis="district_then_verified_identity_before_legacy")
    details = (known or {}).get("details") or {}
    checked = details.get("checked_at")
    fresh = False
    if checked:
        try:
            age = now() - datetime.fromisoformat(checked)
            fresh = timedelta(0) <= age <= timedelta(hours=12)
        except (ValueError, TypeError):
            pass
    meal_cache = item.activity_type == "meal" and details.get("quality_status") == "supporting"
    point = details.get("coordinates")
    valid_point = isinstance(point, (list,tuple)) and len(point) == 2 and all(type(x) in (int,float) for x in point) and -180 <= point[0] <= 180 and -90 <= point[1] <= 90
    if known and known.get("map_poi") and fresh and details.get("source") == "amap" and valid_point and identity_eligible({**details,"name":known["name"]},True):
        emit("place.cache_hit", name=item.name, place_id=known["id"], checked_at=checked)
        discrepancy = item.district and item.district not in str(details.get("district", ""))+str(details.get("address", ""))
        return {**known,**({"_task_tourism":True} if tourism_status(known,details)=="unreviewed" or identity_place_type(details) else {})}, {**details,"poi_id":known["map_poi"],"name":known["name"],"source":"amap","freshness":"database_cache",
            **({"district_discrepancy":dict(suggested=item.district,actual=details.get("district"))} if discrepancy else {})}
    emit("place.cache_miss", name=item.name, reason="missing_expired_ambiguous_or_identity_mismatch")
    hit = None
    for attempt in range(2):
        try:
            hit = await amap.verify_proposal(inputs.city, known["name"] if known else standard, item.district,
                list(dict.fromkeys([*(known or {}).get("aliases", []), *([item.name] if standard!=item.name else [])])),
                (known or {}).get("map_poi"), district_strict=False, allow_contextual=True,
                activity_intent=item.name+" "+item.experience_intent,
                **({"reference_name":reference_name} if reference_name else {}))
            break
        except ProviderError as error:
            emit("place.verify_retry", name=item.name, attempt=attempt+1, reason=str(error))
            if attempt or "歧义" in str(error):
                raise
    if not hit:
        raise ProviderError("景点未匹配：" + item.name)
    if hit.get("position_reference"):
        parent=hit.pop("_reference_parent")
        with SessionLocal() as db:
            store_hit(db,inputs.city,parent)  # Cache only the real, verified parent POI.
        key="pending-ref-"+sha256(f"{inputs.city}/{standard}/{parent['poi_id']}".encode()).hexdigest()[:24]
        place=dict(id=key,name=standard,city=inputs.city,category="待核实",aliases=[],map_poi=None,
                   minimum_stay=item.minimum_duration_minutes,suggested_stay=item.preferred_duration_minutes,
                   _task_tourism=True,details=dict(source="ai_proposal",reference_poi_id=parent["poi_id"]))
        emit("place.reference_location",place_id=key,parent_poi=parent["poi_id"],venue_verified=False)
        return place,hit
    status = tourism_status(hit, hit)
    if not identity_eligible(hit,True):
        raise ProviderError("地点缺少有效名称或坐标：" + hit["name"])
    with SessionLocal() as db:
        record = store_hit(db, inputs.city, hit)
    emit("database.place_cache_saved", place_id=record["id"], poi_id=hit["poi_id"], quality=status, operation="upsert")
    return {**record,**({"_task_tourism":True} if status=="unreviewed" or identity_place_type(hit) else {})}, hit


def confirmed_snapshot(db,trip,data,*,lock=False):
    statement=select(Snapshot).where(Snapshot.trip_id==trip.id,Snapshot.kind=="formal")
    formal=db.scalar(statement.with_for_update() if lock else statement)
    if not formal or not formal.confirmed_at:
        raise HTTPException(422,"请先确认整趟行程，再生成详细攻略")
    if formal.input_revision!=data.input_revision or formal.revision!=data.revision or trip.input_revision!=data.input_revision:
        raise HTTPException(409,"已确认行程版本发生变化，请刷新后重试")
    return formal


async def execute_guide(app, owner, trip_id, job_id, data, inputs, days, report, places, model):
    from app.services.guide_tasks import generate_days,merge_guide
    from app.services.service_cache import PublicCache
    if not days:raise HTTPException(422,"已确认行程没有活动")
    places={**places,**report.get("activity_places",{})}
    version_digest=digest(encode(days))
    with SessionLocal() as db:
        formal=confirmed_snapshot(db,trip_or_404(db,owner,trip_id),data)
        previous=deepcopy(formal.guide)
        canonical={p.get("canonical_place_id",key) for key,p in places.items()}
        records=list(db.scalars(select(Knowledge).where(Knowledge.place_id.in_(canonical)).order_by(Knowledge.version.desc()).limit(96)))
        records=list({(d.place_id,d.source):d for d in reversed(records)}.values())
        stored=[dict(id=d.id,place_id=d.place_id,text=d.content,source=d.source,verified=d.verified,
            valid_from=str(d.valid_from) if d.valid_from else None,valid_to=str(d.valid_to) if d.valid_to else None) for d in records]
    if not hasattr(app.state,"guide_sources_cache"):app.state.guide_sources_cache=PublicCache()
    async def sources_for(day):
        ids={a.id for a in day.activities if a.kind=="visit"};when=str(day.date);sources=[];gaps=[]
        for key in ids:
            place=places.get(key,{"id":key,"name":key,"aliases":[]})
            identity=place.get("canonical_place_id",key)
            local=[{**d,"place_id":key,"id":d["id"]+":"+key} for d in stored if d["place_id"]==identity and
                (not d.get("valid_from") or d["valid_from"]<=when) and (not d.get("valid_to") or d["valid_to"]>=when)]
            sources.extend(local)
            critical=any(i.get("date")==when and i.get("place_id")==key and i["code"] in {"opening_unknown","booking","place_verification"} for i in report.get("issues",[]))
            campus=bool(re.search("大学|校园|学院",place.get("name","")))
            if (critical or campus) and not any(d['verified'] for d in local):gaps.append((key,place))
        for key,place in gaps[:2]:
            async def fetch(place=place,key=key):
                emit("guide.evidence_gap",date=when,place_id=key,reason="execution_fact_or_campus_access")
                network,notice=await asyncio.wait_for(web.search(app.state.client,inputs.city,[{**place,"id":key,"aliases":place.get("aliases",[]),"fact_query":"官方开放时间 门票 预约 校园访客入校限制"}]),timeout=10)
                return network
            try:
                network,cached=await app.state.guide_sources_cache.get((inputs.city,place.get("map_poi") or key,str(inputs.first),str(inputs.last)),fetch,21600)
                emit("guide.evidence_cache",date=when,place_id=key,hit=cached)
                sources.extend({**d,"place_id":key,"id":str(d["id"])+":"+key} for d in network)
            except Exception as error:emit("guide.evidence_failed",date=when,place_id=key,reason=str(error))
        return sorted(sources,key=lambda d:not d.get("verified",False))[:12]
    async def checkpoint(part):
        for attempt in range(2):
            try:
                with SessionLocal.begin() as db:
                    trip=trip_or_404(db,owner,trip_id,lock=True)
                    try:formal=confirmed_snapshot(db,trip,data,lock=True)
                    except HTTPException:return False
                    job=db.scalar(select(Job).where(Job.id==job_id).with_for_update())
                    if not job or job.status!="guide" or digest(formal.days)!=version_digest:return False
                    formal.guide=merge_guide(formal.guide,part,days)
                    draft=db.get(Snapshot,(trip_id,"draft"))
                    if draft and draft.revision==formal.revision and draft.input_revision==formal.input_revision and draft.days==formal.days:
                        draft.guide=deepcopy(formal.guide)
                emit("database.guide_day_committed",dates=[d["date"] for d in part["days"]],formal_revision=data.revision)
                return True
            except OperationalError:
                if attempt:raise
                await asyncio.sleep(.2)
    async def progress(done,total,failures):
        set_job(job_id,"guide",dict(task_type="guide",formal_revision=data.revision,draft_revision=data.revision,completed_days=done,total_days=total,failed_dates=list(failures),stage="guide_days"))
    result,failures=await generate_days(model,days,report,places,sources_for,checkpoint,progress,previous,
        inputs.model_dump(include={"style","interests","request"}),scope=data.scope)
    set_job(job_id,"guide_failed" if failures else "completed",dict(task_type="guide",formal_revision=data.revision,
        completed_days=len(result["days"]),total_days=len(days),failed_dates=list(failures),
        message="部分日期攻略未完成，可重试" if failures else "攻略已完成",ai_budget=model.statistics() if hasattr(model,"statistics") else {}))


async def queue_job(request, db, owner, trip_id, data, guide_only, *, automatic=False):
    trip = trip_or_404(db, owner, trip_id, lock=True)
    draft=confirmed_snapshot(db,trip,data) if guide_only else versioned(db,trip,data.input_revision,data.revision)
    prior = None
    if not guide_only and data.preview_job_id:
        prior = db.get(Job,data.preview_job_id)
        if not prior or prior.trip_id!=trip_id or prior.status!="preview" or prior.revision!=data.revision or prior.input_revision!=data.input_revision:
            raise HTTPException(409,"请使用当前旅行的最新预览")
    if not guide_only and data.scope and (not (draft or prior) or draft and draft.input_revision!=trip.input_revision
                                        or not set(data.scope).issubset(get_input(db, trip).dates)):
        raise HTTPException(422,"局部重排需要有效日期及当前草稿或预览")
    if not guide_only and data.draft_days is not None:
        saved = load_days(draft) if draft else [Day.model_validate(d) for d in prior.result["preview"]["days"]] if prior else []
        if not data.scope or [d.date for d in data.draft_days] != get_input(db,trip).dates:
            raise HTTPException(422,"当天重排需要完整的当前草稿和指定日期")
        original = {d.date:d for d in saved}
        if any(original.get(d.date)!=d for d in data.draft_days if d.date not in data.scope):
            raise HTTPException(422,"不能修改重排范围外的日期")
        if sum(len(d.activities) for d in data.draft_days)>168:
            raise HTTPException(422,"草稿活动数量过多")
    if not guide_only and data.activity_ids:
        if not draft or not data.scope:
            raise HTTPException(422, "活动级重排需要指定日期及已有草稿")
        fixed = {item.id for item in get_input(db, trip).fixed}
        editable = {item.id for day in load_days(draft) if day.date in data.scope
                    for item in day.activities if not item.locked and item.id not in fixed}
        if not set(data.activity_ids).issubset(editable):
            raise HTTPException(422, "活动级重排只能包含指定日期中的未锁定活动")
    running=list(db.scalars(select(Job).where(Job.trip_id==trip_id,Job.status.in_(("queued","planning","guide")))))
    pending=next((j for j in running if (j.status=="guide" or j.result.get("task_type")=="guide")==guide_only),None)
    if pending:
        if guide_only and pending.input_revision==data.input_revision and pending.revision==data.revision:return job_data(pending)
        if not guide_only:raise HTTPException(409,"已有相同类型的生成任务正在运行")
    if guide_only:
        from app.services.guide_tasks import retained_guide
        kept=retained_guide(draft.guide,load_days(draft))
        if len(kept['days'])==len(draft.days):
            completed=db.scalar(select(Job).where(Job.trip_id==trip_id,Job.revision==data.revision,
                Job.input_revision==data.input_revision,Job.status=="completed",Job.result["task_type"].as_string()=="guide").order_by(Job.created_at.desc()).limit(1))
            if completed:return job_data(completed)
    rate_limit(request, "generation", 10, 60)
    tasks = request.app.state.tasks
    if len(tasks) >= 12:
        raise HTTPException(503, "生成队列暂满")
    job = Job(trip_id=trip_id, input_revision=data.input_revision, revision=data.revision, status="queued",
              result={"draft_revision":data.revision,"formal_revision":data.revision,"task_type":"guide"} if guide_only else {})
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
async def regenerate_guide(trip_id: str, data: GuideRequest, request: Request, automatic: bool = False,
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


