from fastapi import HTTPException
from sqlalchemy import delete, select, func

from app.models import Place, Snapshot, TripPlace
from app.models import Knowledge
from app.repositories.db import owned_trip
from app.schemas import Day, Preferences, TripInput
from app.services.visit_profile import visit_profile


def latest_documents():
    # Structured evidence lookup; no embedding model or vector retrieval dependency.
    return select(Knowledge.place_id, Knowledge.source, func.max(Knowledge.version).label("version")).group_by(
        Knowledge.place_id, Knowledge.source).subquery()


def trip_or_404(db, user_id, trip_id, *, lock=False):
    trip = owned_trip(db, user_id, trip_id, lock=lock)
    if not trip:
        raise HTTPException(404, "旅行不存在")
    return trip


def place_data(place):
    data = {column.name: getattr(place, column.name) for column in Place.__table__.columns}
    from app.services.candidates import popular_catalog, unsuitable
    from app.services.travel_quality import tourism_status
    details = dict(data.get("details") or {})
    status = "excluded" if unsuitable({**details, "name": data["name"], "category": data["category"]}) else tourism_status(data, details)
    data["details"] = {**details, "origin": details.get("origin") or ("seed" if data["id"] in popular_catalog() else "legacy_online_cache" if data["id"].startswith("amap-") else "curated"),
                       "quality_status": status, "quality_version": 1, "public_candidate": status == "eligible",
                       "checked_at": details.get("checked_at")}
    profile = visit_profile(data)
    return {**data, **{key: profile[key] for key in ("minimum_stay", "suggested_stay")}}


def get_input(db, trip):
    choices = dict(db.execute(select(TripPlace.place_id, TripPlace.kind).where(TripPlace.trip_id == trip.id)).all())
    return TripInput(**trip.preferences, city=trip.city, name=trip.name, first=trip.first, last=trip.last,
                     choices=choices)


def apply_input(db, trip, data):
    trip.city, trip.name, trip.first, trip.last = data.city, data.name, data.first, data.last
    trip.preferences = data.model_dump(mode="json", include={*Preferences.model_fields, "fixed", "choice_order"})
    required_ids = {*data.choices, *(item.id for item in data.fixed)}
    if required_ids:
        matching = set(db.scalars(select(Place.id).where(Place.city == data.city, Place.id.in_(required_ids))))
        if matching != required_ids:
            raise HTTPException(422, "指定地点不在旅行目的地")
    db.flush()
    db.execute(delete(TripPlace).where(TripPlace.trip_id == trip.id))
    db.add_all([TripPlace(trip_id=trip.id, place_id=place, kind=kind) for place, kind in data.choices.items()])


def trip_data(db, trip):
    return {"id": trip.id, "input_revision": trip.input_revision, **get_input(db, trip).model_dump(mode="json")}


def snapshot_data(snapshot):
    if not snapshot:
        return None
    data = {key: getattr(snapshot, key) for key in (
        "revision", "input_revision", "days", "report", "guide", "confirmed_at")}
    if snapshot.guide and snapshot.guide.get("day_digests"):
        from app.services.guide_tasks import retained_guide
        data["guide"] = retained_guide(snapshot.guide,load_days(snapshot))
    return data



def versioned(db, trip, input_revision, revision):
    draft = db.get(Snapshot, (trip.id, "draft"), populate_existing=True)
    if trip.input_revision != input_revision or (draft.revision if draft else 0) != revision:
        raise HTTPException(409, "旅行输入或草稿修订已变化，请刷新")
    return draft


def load_days(snapshot):
    return [Day.model_validate(day) for day in snapshot.days] if snapshot else []


def save_draft(db, trip, draft, days, report):
    if not draft:
        draft = Snapshot(trip_id=trip.id, kind="draft", revision=0, input_revision=trip.input_revision)
        db.add(draft)

    retained_guide = None
    if draft.guide and draft.input_revision == trip.input_revision:
        from app.services.constraints import digest
        guide=dict(draft.guide)
        guide.setdefault("day_digests",{d["date"]:digest(d) for d in draft.days})
        old_days = {day["date"]: day for day in draft.days}
        stale = {day["date"] for day in days if old_days.get(day["date"]) != day}
        retained = [day for day in draft.guide["days"] if day["date"] not in stale]
        if retained:
            references = {reference for day in retained for visit in day["visits"] for reference in visit["citations"]}
            retained_guide = {**guide, "days": retained,
                "sources": [source for source in draft.guide.get("sources", []) if source["id"] in references],
                "stale_dates": sorted(stale.union(draft.guide.get("stale_dates", [])))}
    if draft.report and "framework" not in report and draft.report.get("framework"):
        report["framework"] = draft.report["framework"]
    from app.services.constraints import digest
    report["digest"] = digest({key: value for key, value in report.items() if key != "digest"})
    draft.revision += 1
    draft.input_revision = trip.input_revision
    draft.days = days
    draft.report = report
    draft.guide = retained_guide
    return draft


def opening_evidence(db, trip, places):
    latest = latest_documents()
    rows = db.scalars(select(Knowledge).join(
        latest, (latest.c.place_id == Knowledge.place_id) & (latest.c.source == Knowledge.source)
        & (latest.c.version == Knowledge.version)).where(
            Knowledge.place_id.in_(places), Knowledge.verified.is_(True),
            Knowledge.valid_from <= trip.last, Knowledge.valid_to >= trip.first).order_by(Knowledge.source, Knowledge.version))
    result = {}
    for row in rows:
        for day in trip.dates:
            if row.valid_from <= day <= row.valid_to:
                result.setdefault((str(day), row.place_id), []).append(
                    {"source": row.source, "version": row.version, "facts": row.facts})
    return result



def manual_removals(base,days,previous=None):
    """Remember explicit deletions per date; adding the activity back clears its exclusion."""
    before={str(d.date):{a.id for a in d.activities if a.kind=="visit"} for d in base}
    result={k:set(v) for k,v in (previous or {}).items()}
    for day in days:
        key=str(day.date)
        current={a.id for a in day.activities if a.kind=="visit"}
        result[key]=(result.get(key,set()) | (before.get(key,set())-current))-current
    return {k:sorted(v) for k,v in result.items() if v}
