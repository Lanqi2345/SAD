from app.services.identity import duplicate_issues
from app.services.generation_trace import emit, traced
import re
from collections import Counter
from hashlib import sha256
import json

from app.schemas import Activity, Day
from app.services.candidates import unsuitable, prepare, needs_visit, normalized
from app.agents.framework import experience_score
from app.services.visit_profile import dining_conflict, late_day_visit, visit_profile
from app.services.travel_quality import pace_issues, LOW_VALUE, LONG_TRANSFER_MINUTES


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def leg_key(day, first, second):
    return f"{day}/{first}/{second}"


def canonical(days):
    return [day.model_copy(update={"activities": sorted(day.activities, key=lambda item: item.start)})
            for day in days]


def encode(days):
    return [day.model_dump(mode="json") for day in days]


def anchors(trip, base):
    result = [(item.date, Activity(**item.model_dump(exclude={"date"})), "fixed") for item in trip.fixed]
    return result + [(day.date, item, "locked") for day in base for item in day.activities if item.locked]


def classify_report(report):
    """Facts may be unknown; preferences and heuristics are not hard constraints."""
    advisory = {"empty_day", "day_visit", "dining_spacing", "group_duplicate", "experience_duplicate", "time_intent", "meal_missing", "meal_conflict"}
    for issue in report["issues"]:
        if issue["code"] in advisory:
            issue["severity"] = "warning"
    distinct = {}
    priority = {"warning":0,"unverified":1,"error":2}
    for issue in report["issues"]:
        key = issue["code"],issue.get("date"),issue.get("place_id")
        if key not in distinct or priority.get(issue["severity"],0) > priority.get(distinct[key]["severity"],0):
            distinct[key] = issue
    report["issues"] = list(distinct.values())
    levels = {i["severity"] for i in report["issues"]}
    report["status"] = "invalid" if "error" in levels else "unverified" if "unverified" in levels else "valid"
    report["issue_counts"] = {level:sum(i["severity"]==level for i in report["issues"]) for level in ("error","unverified","warning")}
    return report


@traced('constraints.validate', 'trip', 'days', 'places', 'opening', 'routes', 'locations', 'base', 'scope', 'draft', 'mutable_ids', 'generation', 'boundary_routes', 'allow_free_days')
def validate(trip, days, places, opening, routes, locations, base=(), scope=(), *, draft=False, mutable_ids=(),
             generation=False, boundary_routes=None, allow_free_days=False, provisional=False, activity_intents=()):
    places = {k:dict(p) for k,p in places.items()}
    for intent in activity_intents:
        if intent.get("id") in places:
            places[intent["id"]]["_activity_type"] = intent.get("activity_type", "sightseeing")
    issues = []
    seen = Counter()
    visits = set()
    group_visits = {}
    experience_visits = {}
    prepare(places, locations, trip)
    id_dates = {}
    used_opening = {}
    protected = {(day, activity.id) for day, activity, _ in anchors(trip, base)}

    def add(code, severity, message, day=None, place=None, evidence=None):
        key = f"{code}:{day or ''}:{place or ''}"
        issues.append(dict(key=key, code=code, severity=severity, message=message, date=str(day) if day else None,
                           place_id=place, evidence=evidence))

    if [day.date for day in days] != trip.dates:
        add("dates", "error", "日程日期与旅行日期不一致")
    existing = {day.date: day.model_dump() for day in base}
    existing_slots = {(day.date, item.id): item for day in base for item in day.activities}
    candidate_slots = {(day.date, item.id): item for day in days for item in day.activities}
    if mutable_ids:
        for slot in sorted(existing_slots.keys() | candidate_slots.keys()):
            if slot[1] not in mutable_ids and existing_slots.get(slot) != candidate_slots.get(slot):
                add("activity_scope", "error", "活动超出本次重排范围", slot[0], slot[1])
    for day in canonical(days):
        if scope and day.date not in scope and existing.get(day.date) != day.model_dump():
            add("scope", "error", "范围外日程发生变更", day.date)
        prev = None
        day_start, day_end = trip.window(day.date)
        previous_dining = None
        previous_activity = None
        rest = 0
        for item in day.activities:
            seen[item.id] += 1
            repeat_requested = item.kind == "visit" and bool(re.search("重游|再次|再去", trip.request))
            same_date = id_dates.get(item.id) == day.date
            id_dates[item.id] = day.date
            if item.kind=="rest" and seen[item.id]>1 and same_date:
                add("duplicate", "error", "重复安排活动或地点", day.date, item.id)
            if previous_activity and item.start < previous_activity.end:
                add("overlap", "error", "活动时间重叠", day.date, item.id)
            previous_activity = item
            if item.kind == "rest":
                duration = item.end - item.start
                if not item.id.startswith("rest-") or duration <= 0 or item.start < day_start or item.end > day_end:
                    add("stay", "error", "休息时段标识无效或超出每日时间窗", day.date, item.id)
                rest += max(0, duration)
                continue
            place = places.get(item.id)
            if not place:
                add("candidate", "error", "地点不属于当前候选范围", day.date, item.id)
                prev = None
                continue
            identities = {normalized(value) for value in [item.id, place["name"], *place.get("aliases", [])]}
            if any(normalized(value) in identities for value in trip.excluded):
                add("excluded", "error", "安排了用户明确排除的地点", day.date, item.id)
            location = locations.get(item.id, {})
            if unsuitable(location):
                legacy_commercial = bool(LOW_VALUE.search(location.get("name", "") + location.get("poi_type", "")))
                closed = re.search("暂停营业|永久关闭|已关闭|歇业|停业", location.get("name", "") + str(location.get("business_status", "")))
                retained = legacy_commercial and not closed and (draft or item.id in mutable_ids or (day.date, item.id) in protected or scope and day.date not in scope)
                add("place_quality", "warning" if retained else "error", "保留范围外或锁定的历史商业活动，不计入有效游览量" if retained else "地点已关闭或属于不适合游览的设施", day.date, item.id)
            group = location.get("group_id")
            if group:
                prior = group_visits.get(group)
                explicit = item.id in trip.choices or any(fixed.id == item.id for fixed in trip.fixed)
                if prior and prior[0] != day.date and not explicit and not re.search("重游|再次|再去|夜游", trip.request):
                    add("group_duplicate", "error", "同一景区的子体验应合并到同一天", day.date, item.id)
                group_visits[group] = (day.date, item.id)
            identity = location.get("experience_id", location.get("group_id"))
            if identity:
                prior = experience_visits.get(identity)
                explicit_ids = set(trip.choices) | {fixed.id for fixed in trip.fixed}
                requested_repeat = bool(re.search("重游|再次|再去", trip.request))
                both_requested = prior and prior[1] in explicit_ids and item.id in explicit_ids
                continuation = prior and prior[0] == day.date and places.get(prior[1],{}).get("canonical_place_id",prior[1]) == place.get("canonical_place_id",item.id) and rest > 0
                if prior and not requested_repeat and not (prior[0] == day.date and both_requested) and not continuation:
                    add("experience_duplicate", "error", "同片街区或景区体验重复，应合并游览", day.date, item.id)
                experience_visits[identity] = (day.date, item.id)
            profile = visit_profile(place, locations.get(item.id))
            if (generation and not mutable_ids and (not scope or day.date in scope)
                    and (day.date, item.id) not in protected and late_day_visit(profile, trip, item.start)):
                add("day_visit", "error", "入场时间超出建议游览时段，请调整时间或另选一天", day.date, item.id)
            minimum = place["minimum_stay"]
            if item.start < day_start or item.end > day_end or item.end <= item.start:
                add("stay", "error", "活动必须在每日游玩时间内，且结束晚于开始", day.date, item.id)
            elif item.end-item.start < minimum:
                add("short_stay", "warning", f"游览时间较短，参考停留时长为 {minimum} 分钟", day.date, item.id)
            if profile["stop_type"] in {"meal", "snack"}:
                if previous_dining and dining_conflict(previous_dining, item, prev == previous_dining):
                    discretionary = [activity for activity in (item, previous_dining)
                                     if (day.date, activity.id) not in protected
                                     and trip.choices.get(activity.id) != "required"]
                    can_replan = generation and not mutable_ids and (not scope or day.date in scope) and discretionary
                    target = discretionary[0] if can_replan else item
                    add("dining_spacing", "error" if can_replan else "warning",
                        "两处餐饮安排过近，可保留一处或分到不同用餐时段",
                        day.date, target.id, {"from": previous_dining.id, "to": item.id})
                previous_dining = item
            visits.add(item.id)
            visits.add(place.get("canonical_place_id", item.id))
            when = day.date.isoformat()
            evidence = opening.get((when, item.id), [])
            if evidence:
                used_opening[f"{when}/{item.id}"] = evidence
            if not evidence:
                add("opening_unknown", "unverified", "缺少该日期的可靠开放资料", day.date, item.id)
            else:
                windows = [record["facts"]["hours"].get(str(day.date.weekday())) for record in evidence]
                closed = [when in record["facts"]["closed_dates"] for record in evidence]
                permits = [not is_closed and (period is None or any(
                    window["start"] <= item.start and item.end <= window["end"]
                    and (window.get("last_entry") is None or item.start <= window["last_entry"])
                    for window in period)) for is_closed, period in zip(closed, windows)]
                refs = [record["source"] for record in evidence]
                if not all(permits):
                    add("opening", "error", "开放时段、闭馆或入场限制与安排冲突", day.date, item.id, refs)
                if not any(is_closed or period is not None for is_closed, period in zip(closed, windows)):
                    add("opening_unknown", "unverified", "资料未覆盖该日开放时段", day.date, item.id, refs)
                bookings = {record["facts"]["booking_required"] for record in evidence}
                if bookings != {False}:
                    add("booking", "unverified", "预约信息需查看来源并确认", day.date, item.id, refs)
            if locations.get(item.id, {}).get("business_status") == "unknown":
                add("business_unknown", "warning", "营业状态尚未确认，出发前请核实", day.date, item.id)
            if item.id not in locations:
                add("location", "unverified", "缺少高德定位证据", day.date, item.id)
            if prev:
                route = routes.get(leg_key(day.date, prev.id, item.id))
                gap = item.start - prev.end - rest
                if route is None or route.get("minutes") is None:
                    add("route_unknown", "unverified", "高德暂未返回该段路线，可重试或调整交通方式。",
                        day.date, item.id, {"from": prev.id, "to": item.id})
                else:
                    reference = route.get("verified") is False or route.get("source") == "ai_estimate"
                    if reference:
                        add("route_reference", "unverified", "仅有AI预计交通参考，尚未取得高德路线证据", day.date, item.id,
                            {"from":prev.id,"to":item.id,"minutes":route["minutes"],"source":"ai_estimate"})
                    if trip.mode == "transit" and route.get("mode") == "walking":
                        add("route_alternative", "warning", "该段公共交通未返回路线，已使用高德步行方案",
                            day.date, item.id, {"mode": "walking", "from": prev.id, "to": item.id, "minutes": route["minutes"]})
                    if gap < route["minutes"]:
                        add("travel", "unverified" if reference else "error", f"交通间隔不足，当前路线预计需要 {route['minutes']} 分钟",
                            day.date, item.id, {**route, "from": prev.id, "to": item.id})
                    elif route["minutes"] >= LONG_TRANSFER_MINUTES:
                        add("long_transfer", "warning", f"交通约 {route['minutes']} 分钟，请确认是否接受同一天安排",
                            day.date, item.id, {"from": prev.id, "to": item.id, "minutes": route["minutes"]})
            prev = item
            rest = 0
    issues.extend(duplicate_issues(trip,days,places,locations,base,scope))
    if mutable_ids:
        for place in sorted(set(mutable_ids).difference(seen)):
            add("activity_scope", "error", "重排遗漏了选定活动", place=place)
    if generation and not mutable_ids:
        for day in days:
            if (not scope or day.date in scope) and needs_visit(trip, day.date) and not any(a.kind == "visit" for a in day.activities):
                add("empty_day", "warning" if allow_free_days else "error",
                    "候选补充及规划修复后仍无可执行游览，保留自由活动；请补充候选或调整约束" if allow_free_days else
                    "完整旅行日没有游览活动，需跨天重分配或补充候选后重新规划", day.date)
    if not seen:
        add("empty", "error", "至少安排一项活动")
    for place, kind in trip.choices.items():
        if kind == "required" and place not in visits:
            add("required", "error", "必游地点未安排", place=place)
    by_date = {day.date: day.activities for day in days}
    for day, anchor, code in anchors(trip, base):
        matches = by_date.get(day, [])
        if draft and code == "locked":
            # Users may explicitly unlock in an edit, but must unlock before moving it.
            matches = [item.model_copy(update={"locked": True}) for item in matches]
        if anchor not in matches:
            add(code, "error", "固定或锁定安排被更改", day, anchor.id)
    omitted = [dict(place_id=place, reason="当前日程未安排该可选地点")
               for place, kind in trip.choices.items() if kind == "preferred" and place not in visits]
    report = dict(issues=issues, routes=routes, locations=locations, opening=used_opening, omitted=omitted, accommodation_routes={},
                  status="invalid" if any(item["severity"] == "error" for item in issues)
                  else "unverified" if any(item["severity"] == "unverified" for item in issues) else "valid")
    report["experience_issues"] = pace_issues(trip, days, places, routes, scope, None) if not mutable_ids else []
    issues.extend({**issue, "key": f"experience:{issue['code']}:{issue['date']}:{issue['place_id'] or ''}"}
                  for issue in report["experience_issues"])
    report["quality_status"] = "needs_repair" if report["experience_issues"] else "acceptable"
    report["experience_score"] = experience_score(trip, days, {key: {**place, "coordinates": locations.get(key, {}).get("coordinates")} for key, place in places.items()}, routes, boundary_routes=None)
    from app.services.travel_quality import intent_issues, regional_issues
    from app.services.meals import meal_issues
    advice = intent_issues(trip, days, activity_intents, scope) + regional_issues(trip, days, places, locations, base, scope)
    advice += [i for day in days if not scope or day.date in scope for i in meal_issues(trip, day)]
    report["activity_intents"] = list(activity_intents)
    issues.extend({**i, "key": f"advice:{i['code']}:{i.get('date')}:{i.get('place_id')}"} for i in advice)
    if scope:
        for issue in issues:
            historical_required = issue["code"] == "required" and not any(a.id == issue.get("place_id") for d in base if d.date in scope for a in d.activities)
            if issue.get("date") and issue["date"] not in {str(d) for d in scope} or historical_required:
                issue.update(original_severity=issue["severity"], severity="warning", outside_scope=True)
    classify_report(report)
    return {**report, "digest": digest(report)}


@traced('schedule.repair_times', 'trip', 'days', 'routes', 'scope', 'mutable_ids')
def repair_times(trip, days, routes, scope, mutable_ids=()):
    output = []
    for day in canonical(days):
        day_start, day_end = trip.window(day.date)
        items = []
        previous = None
        rest = 0
        for item in day.activities:
            if item.kind == "rest":
                rest += max(0, item.end - item.start)
            else:
                if (previous and not item.locked and (not scope or day.date in scope)
                        and (not mutable_ids or item.id in mutable_ids)):
                    route = routes.get(leg_key(day.date, previous.id, item.id))
                    if route:
                        start = max(item.start, items[-1].end, previous.end + rest + route["minutes"])
                        end = start + item.end - item.start
                        if day_start <= start and end <= day_end:
                            item = item.model_copy(update={"start": start, "end": end})
                previous = item
                rest = 0
            items.append(item)
        output.append(Day(date=day.date, activities=items))
    return output


@traced('schedule.reschedule_day', 'trip', 'day', 'routes', 'places', 'opening', 'mutable_ids', 'order')
def reschedule_day(trip, day, routes, places, opening, mutable_ids, *, order=None):
    """Fit existing activities in the given order around their fixed time slots."""
    day_start, day_end = trip.window(day.date)
    items = order if order is not None else sorted(day.activities, key=lambda item: item.start)
    durations = []
    edges = [[] for _ in items]
    previous_visit = None
    rest = 0
    for index, item in enumerate(items):
        editable = item.id in mutable_ids and not item.locked
        minimum = 1 if item.kind == "rest" else places.get(item.id, {}).get("minimum_stay", 30)
        duration = max(minimum, item.end - item.start) if editable else item.end - item.start
        durations.append(duration)
        if index:
            edges[index].append((index - 1, durations[index - 1]))
        if item.kind == "rest":
            rest += duration
        else:
            if previous_visit is not None:
                previous = items[previous_visit]
                leg = routes.get(leg_key(day.date, previous.id, item.id))
                if leg:
                    edges[index].append((previous_visit, durations[previous_visit] + rest + leg["minutes"]))
            previous_visit, rest = index, 0

    successors = [[] for _ in items]
    for index, dependencies in enumerate(edges):
        for previous, gap in dependencies:
            successors[previous].append((index, gap))

    def feasible(index, start):
        item = items[index]
        end = start + durations[index]
        if start < day_start or end > day_end:
            return False
        if item.locked or item.id not in mutable_ids:
            return start == item.start
        for record in opening.get((str(day.date), item.id), []):
            facts = record["facts"]
            windows = facts["hours"].get(str(day.date.weekday()))
            if (str(day.date) in facts["closed_dates"] or
                    (windows is not None and not any(
                        window["start"] <= start and end <= window["end"]
                        and (window.get("last_entry") is None or start <= window["last_entry"])
                        for window in windows))):
                return False
        return True

    latest = [0] * len(items)
    for index in reversed(range(len(items))):
        upper = min([day_end - durations[index],
                     *(latest[target] - gap for target, gap in successors[index])])
        start = next((time for time in range(upper, day_start - 1, -1) if feasible(index, time)), None)
        if start is None:
            return day
        latest[index] = start

    starts = []
    adjusted = []
    for index, item in enumerate(items):
        lower = max([day_start, *(starts[previous] + gap for previous, gap in edges[index])])
        start = min((time for time in range(lower, latest[index] + 1) if feasible(index, time)),
                    key=lambda time: abs(time - item.start), default=None)
        if start is None:
            return day
        starts.append(start)
        adjusted.append(item.model_copy(update={"start": start, "end": start + durations[index]}))
    return day.model_copy(update={"activities": adjusted})
