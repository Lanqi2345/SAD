"""Whole-trip framework and centrally configured experience evaluation."""
from datetime import date
import re
from pydantic import Field, ValidationError
from app.schemas import Input, Id
from app.integrations.providers import ProviderError

WEIGHTS = {"interest": .25, "route": .20, "comfort": .15, "diversity": .15, "regions": .15, "theme": .10}


class FrameworkDay(Input):
    date: date
    theme: str = Field(max_length=80)
    area: str = Field(max_length=100)
    core_ids: list[Id] = Field(default_factory=list, max_length=8)
    intensity: str = Field(default="适中", max_length=30)
    experiences: list[str] = Field(default_factory=list, max_length=6)
    reason: str = Field(default="", max_length=300)
    flexible: str = Field(default="", max_length=200)


class Framework(Input):
    days: list[FrameworkDay] = Field(max_length=7)
    search_needs: list[str] = Field(default_factory=list, max_length=2)


async def design(ai, trip, places, base, scope):
    target_dates = [day for day in trip.dates if not scope or day in scope]
    fixed = {item.id: item.date for item in trip.fixed}
    fixed.update({item.id: day.date for day in base for item in day.activities if item.locked})
    try:
        result = Framework.model_validate(await ai.invoke("framework",
            '先设计整趟旅行框架，返回 {"days":[{"date":"YYYY-MM-DD","theme":"主题","area":"区域",'
            '"core_ids":["候选ID"],"intensity":"轻松/适中/较累","experiences":["主要体验"],"reason":"搭配理由",'
            '"flexible":"可选活动或自由时间建议"}],"search_needs":["缺少的区域或体验搜索需求"]}。'
            '只返回指定日期，只能使用给定ID。主景区与子体验同日，不跨天重复景区。'
            '固定活动和明确必去优先，结合整个旅行的丰富度及用户意愿。大型景区可独占一天。'
            '允许自由活动日，不用低质量地点填满日期。区域重复需有用户要求、夜间体验或住宿等理由。',
            {"trip": trip.model_dump(mode="json"), "dates": list(map(str, target_dates)),
             "fixed_dates": {key: str(day) for key, day in fixed.items()},
             "places": list(places.values()), "scope": list(map(str, scope))}))
        if [day.date for day in result.days] != target_dates:
            raise ValueError("框架日期不匹配")
        assigned = set()
        group_dates = {}
        for day in result.days:
            for key in day.core_ids:
                group = places.get(key, {}).get("experience_id", places.get(key, {}).get("group_id", key))
                if group in group_dates and group_dates[group] != day.date and not re.search("重游|再次|再去", trip.request):
                    raise ValueError("框架重复景区")
                group_dates[group] = day.date
                if key not in places or (key in assigned and not re.search("重游|再次|再去", trip.request)) or (key in fixed and fixed[key] != day.date):
                    raise ValueError("框架地点无效")
                assigned.add(key)
        for key, kind in trip.choices.items():
            if kind == "required" and key in places and key not in assigned:
                raise ValueError("框架遗漏必去")
        return result, None
    except (ProviderError, ValidationError, ValueError, TypeError):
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
            target = forced or preferred or min(load, key=load.get)
            day = next(day for day in days if day.date == target)
            if load[day.date] > (240 if trip.style == "relaxed" else 420) and not forced:
                day = min(days, key=lambda item: load[item.date])
            area_dates.setdefault(area, day.date)
            load[day.date] += sum(places[key]["suggested_stay"] for key in keys)
            day.core_ids.extend(keys[:max(0, 8-len(day.core_ids))])
            first = places[day.core_ids[0]] if day.core_ids else {}
            day.area = places.get(first.get("area_id"), first).get("name", "") + "周边"
            day.theme = first.get("category", "城市漫步")
        return Framework(days=days), "整体规划服务不可用，已使用区域分组方案"


def experience_score(trip, days, places, routes, framework=None):
    visits = [(day, item, places.get(item.id, {})) for day in days for item in day.activities if item.kind == "visit"]
    count = max(1, len(visits))
    matching = sum(any(interest in str(place) for interest in trip.interests) for _, _, place in visits)
    route_minutes = sum(route.get("minutes", 0) for route in routes.values())
    categories = {place.get("category", "") for _, _, place in visits}
    group_days = {}
    area_days = {}
    for day, _, place in visits:
        group_days.setdefault(place.get("experience_id", place.get("group_id")), set()).add(str(day.date))
        area_days.setdefault(place.get("area_id"), set()).add(str(day.date))
    repeated = sum(max(0, len(dates)-1) for key, dates in group_days.items() if key)
    area_repeats = sum(max(0, len(dates)-2) for key, dates in area_days.items() if key)
    if trip.accommodation or any(word in trip.request for word in ("重游", "再次", "夜游")):
        area_repeats *= .25
    budgets = {"relaxed": 270, "balanced": 360, "packed": 480, "deep": 330}
    overload = sum(max(0, sum(item.end-item.start for item in day.activities)-budgets[trip.style]) for day in days)
    assigned = {str(day.date): set(day.core_ids) for day in framework.days} if framework else {}
    theme_matches = sum(item.id in assigned.get(str(day.date), set()) for day, item, _ in visits)
    values = {"interest": matching/count if trip.interests else 1,
              "route": max(0, 1-route_minutes/(count*90)),
              "comfort": max(0, 1-overload/(len(days)*240)),
              "diversity": min(1, len(categories)/max(1, min(4, len(days)))),
              "regions": max(0, 1-(repeated+area_repeats*.5)/count),
              "theme": theme_matches/count if framework else 1}
    return {"total": round(100*sum(WEIGHTS[key]*values[key] for key in WEIGHTS), 1),
            "dimensions": {key: round(value*100, 1) for key, value in values.items()},
            "weights": WEIGHTS}
