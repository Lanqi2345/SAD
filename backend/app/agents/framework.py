from app.services.transport import planning_minutes
from app.services.meals import effective_minutes
from app.services.generation_trace import emit, traced
"""Display schema and experience evaluation. design() is legacy, not an HTTP planning entry."""
from datetime import date
import re
from pydantic import Field, ValidationError
from app.schemas import Input, Id, Activity
from app.integrations.providers import ProviderError
from app.services.candidates import needs_visit, pool_capacity, planning_places, planning_locations, planning_opening, distance
from app.services.travel_quality import tourism_status, interest_match, PACE, experience_theme

QUALITY_THRESHOLD = 65

WEIGHTS = {"interest": .25, "route": .20, "comfort": .15, "diversity": .15, "regions": .15, "theme": .10}


class FrameworkDay(Input):
    date: date
    theme: str = Field(max_length=80)
    area: str = Field(max_length=100)
    activities: list[Activity] = Field(default_factory=list, max_length=24)
    core_ids: list[Id] = Field(default_factory=list, max_length=24)
    intensity: str = Field(default="适中", max_length=30)
    experiences: list[str] = Field(default_factory=list, max_length=6)
    reason: str = Field(default="", max_length=300)
    flexible: str = Field(default="", max_length=200)


class Framework(Input):
    days: list[FrameworkDay] = Field(max_length=7)
    search_needs: list[str] = Field(default_factory=list, max_length=2)


@traced('framework.design', 'trip', 'places', 'base', 'scope', 'locations', 'sources', 'opening')
async def design(ai, trip, places, base, scope, *, locations=None, sources=(), opening=None):
    target_dates = [day for day in trip.dates if not scope or day in scope]
    fixed = {item.id: item.date for item in trip.fixed}
    fixed.update({item.id: day.date for day in base for item in day.activities if item.locked})
    try:
        result = Framework.model_validate(await ai.invoke("framework",
            '先设计整趟旅行框架，返回 {"days":[{"date":"YYYY-MM-DD","theme":"主题","area":"区域",'
            '"core_ids":["候选ID"],"intensity":"轻松/适中/较累","experiences":["主要体验"],"reason":"搭配理由",'
            '"flexible":"可选活动或自由时间建议"}],"search_needs":["缺少的区域或体验搜索需求"]}。'
            'activities 必须给出明确顺序的活动，字段 id、start、end（午夜起分钟）、kind（visit/rest）、note；时长参考建议游玩时长，note说明推荐时间段及用餐休息。core_ids必须与visit活动一致。'
            '只返回指定日期，只能使用给定ID。主景区与子体验同日，不跨天重复景区。'
            '固定活动和明确必去优先，结合整个旅行的丰富度及用户意愿。大型景区可独占一天。'
            '先保证全部完整旅行日有核心游览，再补充同日活动，避免前几天耗尽候选。仅明确休息需求或短时间窗可留空。候选不足时在search_needs说明缺少的体验，不虚构地点。区域重复需有用户要求、夜间体验或住宿等理由。',
            {"trip": trip.model_dump(mode="json"), "dates": list(map(str, target_dates)),
             "candidate_capacity": pool_capacity(trip, places),
             "daily_windows": {str(day): trip.window(day) for day in target_dates},
             "fixed_dates": {key: str(day) for key, day in fixed.items()},
             "locked_activities": [dict(date=str(day.date), **item.model_dump()) for day in base for item in day.activities if item.locked],
             "places": planning_places(places, locations or {}), "locations": planning_locations(locations or {}),
             "knowledge": [{**s, "text": s["text"][:600]} for s in sources[:16]], "opening": planning_opening(opening), "scope": list(map(str, scope))}))
        if [day.date for day in result.days] != target_dates:
            raise ValueError("框架日期不匹配")
        assigned = set()
        group_dates = {}
        for day in result.days:
            if (needs_visit(trip, day.date) and not day.activities) or [a.id for a in day.activities if a.kind == "visit"] != day.core_ids:
                raise ValueError("缺少有序活动规划")
            for key in day.core_ids:
                group = places.get(key, {}).get("experience_id", places.get(key, {}).get("group_id", key))
                if group in group_dates and group_dates[group] != day.date and not re.search("重游|再次|再去", trip.request):
                    raise ValueError("框架重复景区")
                group_dates[group] = day.date
                if key not in places or (key in assigned and not re.search("重游|再次|再去", trip.request)) or (key in fixed and fixed[key] != day.date):
                    raise ValueError("框架地点无效")
                assigned.add(key)
        for key, kind in trip.choices.items():
            outside = {item.id for day in base if scope and day.date not in scope for item in day.activities}
            if kind == "required" and key in places and key not in assigned and key not in outside:
                raise ValueError("框架遗漏必去")
        return result, None
    except (ProviderError, ValidationError, ValueError, TypeError) as error:
        emit("fallback.framework", reason=str(error), exception=type(error).__name__)
        # Deterministic fallback allocates independent groups across dates, with the same quality gate.
        days = [FrameworkDay(date=day, theme="随兴趣慢游", area="", intensity={"relaxed":"轻松","balanced":"适中","packed":"较紧凑","deep":"深度游览"}[trip.style],
                             flexible="余下时间自由活动") for day in target_dates]
        groups = {}
        for key, place in places.items():
            groups.setdefault(place.get("experience_id", place.get("group_id", key)), []).append(key)
        area_dates = {}
        load = {day.date: 0 for day in days}
        for index, keys in enumerate(groups.values()):
            forced = next((fixed[key] for key in keys if key in fixed and fixed[key] in target_dates), None)
            area = places[keys[0]].get("area_id", keys[0])
            preferred = area_dates.get(area)
            # Fill an uncovered usable day before adding optional visits to an existing day.
            uncovered = [day.date for day in days if not load[day.date] and needs_visit(trip, day.date)]
            target = forced or (min(uncovered) if uncovered else preferred or min(load, key=load.get))
            day = next(day for day in days if day.date == target)
            if load[day.date] > (240 if trip.style == "relaxed" else 420) and not forced:
                day = min(days, key=lambda item: load[item.date])
            area_dates.setdefault(area, day.date)
            load[day.date] += sum(places[key]["suggested_stay"] for key in keys)
            day.core_ids.extend(keys[:max(0, 8-len(day.core_ids))])
            first = places[day.core_ids[0]] if day.core_ids else {}
            day.area = places.get(first.get("area_id"), first).get("name", "") + "周边"
            day.theme = first.get("category", "城市漫步")
        return Framework(days=days), f"整体规划未采用（{str(error)[:120]}），已使用区域分组方案"


def experience_score(trip, days, places, routes, framework=None, boundary_routes=None):
    visits = [(day, item, places.get(item.id, {})) for day in days for item in day.activities
              if item.kind == "visit" and tourism_status(places.get(item.id, {})) == "eligible"]
    count = max(1, len(visits))
    matching = sum(interest_match(place, trip.interests) for _, _, place in visits)
    route_minutes = sum(planning_minutes(route) for route in routes.values())
    route_minutes += sum((pair.get(direction) or {}).get("minutes", 0) for pair in (boundary_routes or {}).values() for direction in ("outward", "homeward"))
    categories = {experience_theme([place]) for _, _, place in visits}
    group_days = {}
    area_days = {}
    for day, _, place in visits:
        group_days.setdefault(place.get("experience_id", place.get("group_id")), set()).add(str(day.date))
        area_days.setdefault(place.get("area_id"), set()).add(str(day.date))
    repeated = sum(max(0, len(dates)-1) for key, dates in group_days.items() if key)
    area_repeats = sum(max(0, len(dates)-1) for key, dates in area_days.items() if key)
    if trip.accommodation or any(word in trip.request for word in ("重游", "再次", "夜游")):
        area_repeats *= .25
    budgets = {"relaxed": 270, "balanced": 360, "packed": 480, "deep": 330}
    overload = sum(max(0, sum(effective_minutes(day,item,trip) for item in day.activities if item.kind == "visit" and tourism_status(places.get(item.id,{})) == "eligible")-budgets[trip.style]) for day in days)
    active = [day for day in days if needs_visit(trip, day.date)]
    visit_minutes = {day.date: sum(effective_minutes(day,item,trip) for d, item, _ in visits if d.date == day.date) for day in days}
    coverage = sum(min(1, visit_minutes[day.date] / max(1, (trip.window(day.date)[1]-trip.window(day.date)[0])*PACE[trip.style]["minimum"]))
                   for day in active) / max(1, len(active)) if active else 1
    pace_fit = []
    spread_penalty = 0
    for day in active:
        large = any(d.date == day.date and p.get("suggested_stay", 0) >= 240 and a.end-a.start >= 240 for d, a, p in visits)
        target = (trip.window(day.date)[1]-trip.window(day.date)[0]) * PACE[trip.style]["target"]
        pace_fit.append(1 if large else min(1, visit_minutes[day.date]/max(1, target)))
        points = [p.get("coordinates") or (p.get("details") or {}).get("coordinates") for d, _, p in visits if d.date == day.date]
        points = [point for point in points if point]
        span = max((distance(a, b) for i, a in enumerate(points) for b in points[:i]), default=0)
        spread_penalty += min(1, max(0, span-5)/25)
    themes = {day.date: day.theme for day in framework.days} if framework else {}
    theme_matches = sum(bool(set(re.findall("文化|历史|自然|城市|风味|展馆", experience_theme([place]))) &
                             set(re.findall("文化|历史|自然|城市|风味|展馆", experience_theme([{"name": "", "category": themes.get(day.date, "")}]))))
                        for day, item, place in visits)
    values = {"interest": matching/count if trip.interests else 1,
              "route": max(0, 1-max(0, route_minutes/max(1, sum(visit_minutes.values()))-.20)/.80),
              "comfort": max(0, 1-overload/(max(1,len(days))*240)) * (sum(pace_fit)/len(pace_fit) if pace_fit else 1),
              "diversity": min(1, len(categories)/max(1, min(4, len(days)))),
              "regions": max(0, 1-(repeated+area_repeats*.5)/count-spread_penalty/max(1,len(active))*.5),
              "theme": theme_matches/count if framework else 1}
    return {"total": round(100*sum(WEIGHTS[key]*values[key] for key in WEIGHTS) * coverage, 1),
            "day_coverage": round(coverage, 3),
            "dimensions": {key: round(value*100, 1) for key, value in values.items()},
            "weights": WEIGHTS}


def describe_experience(theme,reason,selected):
    internal=re.compile(r"AI|修复|锁定|约束|规则|兜底|校验|候选|预算|补齐|preferred|required|定位证据|质量目标",re.I)
    names=list(dict.fromkeys(p["name"] for p in selected if tourism_status(p)!="supporting"))
    theme="与".join(names[:2])+("等" if len(names)>2 else "") if names else "休息与自由活动"
    if not reason or internal.search(reason) or re.search(r"预计(?:有效)?游览|住宿往返",reason):
        names="、".join(p["name"] for p in selected[:3])
        reason=("走访"+names+"，感受"+theme+"。") if names else ""
    return theme[:80],reason[:300]


def synchronize_framework(trip, framework, days, places, routes, boundary_routes=None):
    """Update descriptions from the chosen schedule; never reschedule activities here."""
    for frame in framework.days:
        day = next((day for day in days if day.date == frame.date), None)
        if not day:
            continue
        visits = [a for a in day.activities if a.kind == "visit"]
        ids = [a.id for a in visits]
        same = set(ids) == set(frame.core_ids)
        selected = [places[key] for key in ids if key in places]
        if not same or not frame.theme or re.search(";|；|高德地点|服务;", frame.theme):
            frame.theme = experience_theme(selected)[:80]
        regions = {}
        for place in selected:
            regions.setdefault(place.get("area_id", place["id"]), place["name"])
        frame.area = "、".join(name + "周边" for name in regions.values())[:100]
        visit_minutes = sum(effective_minutes(day,a,trip) for a in visits if tourism_status(places.get(a.id, {})) == "eligible")
        traffic = sum(planning_minutes(r) for key, r in routes.items() if str(day.date) in key)
        accommodation = sum(((boundary_routes or {}).get(str(day.date), {}).get(k) or {}).get("minutes", 0) for k in ("outward", "homeward"))
        available = max(1, trip.window(day.date)[1]-trip.window(day.date)[0])
        load = visit_minutes/available
        frame.intensity = "较紧凑" if load >= .65 else "适中" if load >= .50 else "轻松"
        frame.theme,frame.reason=describe_experience(frame.theme,frame.reason,selected)
        frame.core_ids, frame.activities = ids, day.activities
