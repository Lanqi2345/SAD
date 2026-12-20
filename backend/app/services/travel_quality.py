from app.services.transport import planning_minutes, traffic_summary
from app.services.meals import effective_minutes, meal_breaks
"""Shared tourism semantics and pace policy; no city-specific attraction rules."""
import re

LONG_TRANSFER_MINUTES = 120

PACE = {
    "relaxed": dict(target=.425, minimum=.35, transfer=.40, stops=1),
    "balanced": dict(target=.575, minimum=.50, transfer=.35, stops=1),
    "packed": dict(target=.725, minimum=.65, transfer=.30, stops=1),
    "deep": dict(target=.55, minimum=.40, transfer=.35, stops=1),
}
EXPERIENCES = {
    "城市漫步": ("历史街区", "城市公园", "历史建筑", "文化空间"),
    "历史文化": ("博物馆", "历史建筑", "文化遗产", "古镇"),
    "自然风光": ("自然风景区", "森林公园", "湿地公园", "植物园"),
    "茶与美食": ("特色美食街", "老字号茶馆", "传统小吃", "非遗美食"),
}
LOW_VALUE = re.compile("服装鞋帽|美容美发|美甲|洗衣|快递|房产中介|游戏厅|电玩城|按摩|足疗|汽车服务|手机专卖")
TOURISM = re.compile("风景名胜|景区|旅游景点|博物馆|美术馆|科技馆|纪念馆|文化遗产|历史建筑|公园|植物园|动物园|古镇|古街|历史街区|特色商业街|步行街|自然风光|历史文化|城市漫步|茶与美食|茶社|茶馆|老字号|非遗")


def tourism_status(place, hit=None):
    hit = hit or place.get("details") or {}
    name = re.split(r"[（(]", place.get("name", ""))[0]
    text = " ".join(str(value or "") for value in (name, place.get("category"), hit.get("poi_type")))
    if re.fullmatch(r"(?:徒步|旅游|景区|景点|公园|博物馆)+", place.get("name", "")):
        return "unreviewed"
    if LOW_VALUE.search(text):
        return "excluded"
    if place.get("_task_tourism"):
        return "eligible"
    if re.search("餐饮服务", str(hit.get("poi_type", "")) + str(place.get("category", ""))) and not re.search("茶社|茶馆|茶艺馆|老字号|非遗|美食街|小吃街", name + str(hit.get("poi_type", ""))):
        return "supporting"
    if TOURISM.search(text):
        return "eligible"
    if re.search("餐饮|餐厅|饭店|火锅|咖啡|小吃", text):
        return "supporting"
    return "unreviewed"


def experience_queries(interests, round_index=0):
    terms = list(dict.fromkeys(term for interest in interests for term in EXPERIENCES.get(interest, ())))
    terms = terms or ["历史街区", "博物馆", "城市公园", "文化遗产"]
    offset = (round_index * 2) % len(terms)
    return (terms + terms)[offset:offset+2]


def interest_match(place, interests):
    text = " ".join(str(value or "") for value in (place.get("name"), place.get("category"), (place.get("details") or {}).get("poi_type")))
    return any(interest in text or any(term in text for term in EXPERIENCES.get(interest, ()))
               or interest == "城市漫步" and bool(re.search("特色商业街|公园|博物馆|美术馆|古街", text))
               for interest in interests)


def requested_campus(trip, place):
    return bool(re.search("大学|校园|高校", getattr(trip, "request", ""))
                and re.search("大学|学院|高等院校", place.get("name", "") + place.get("poi_type", ""))
                and not re.search("附属|宿舍|家属|食堂|入口|出口|校门|医院", place.get("name", "")))


def rest_requested(trip, day):
    request = trip.request
    if re.search("(?:不要|避免|不想|不设).{0,3}(?:休息日|全天休息|自由活动)", request):
        return False
    specific = re.findall(r"(?:第([一二三四五六七1-7])天|(\d{4}-\d{2}-\d{2}))[^。；;\n]*?(?:自由活动|全天休息|不安排景点)", request)
    if specific:
        ordinal = (day-trip.first).days+1
        chinese = dict(zip("一二三四五六七", range(1,8)))
        return any((int(number) if number.isdigit() else chinese.get(number)) == ordinal if number else date == str(day)
                   for number, date in specific)
    return bool(re.search("休息日|全天休息|自由活动日|不安排景点", request))


def experience_theme(places):
    text = " ".join(str(p.get("category", "")) + " " + p.get("name", "") for p in places)
    labels = []
    for pattern, label in (("博物馆|美术馆|科技馆", "展馆与文化探索"), ("历史|古街|古镇|寺|祠|草堂", "历史文化与老城漫步"),
                           ("自然|熊猫|森林|湿地|植物|动物", "自然生态体验"), ("公园|城市漫步|步行街|特色商业街", "城市休闲漫步"),
                           ("茶|美食|小吃", "地方风味体验")):
        if re.search(pattern, text):
            labels.append(label)
    return "、".join(labels[:2]) or ("城市特色探索" if places else "休息与自由活动")


def pace_issues(trip, days, places, routes, scope=(), boundary_routes=None):
    """Soft experience conflicts used for AI repair, never evidence bypasses."""
    policy = PACE[trip.style]
    issues = []
    for day in days:
        if scope and day.date not in scope:
            continue
        window = trip.window(day.date)
        available = window[1] - window[0]
        if available < 240 or rest_requested(trip, day.date):
            continue
        visits = [a for a in day.activities if a.kind == "visit" and tourism_status(places.get(a.id, {})) == "eligible"]
        minutes = sum(effective_minutes(day,a) for a in visits)
        large_day = len(visits) == 1 and any(places.get(a.id, {}).get("suggested_stay", 0) >= 240 and a.end-a.start >= 240 for a in visits)
        traffic = sum(planning_minutes(r) for key, r in routes.items() if str(day.date) in key)
        traffic += sum(((boundary_routes or {}).get(str(day.date), {}).get(k) or {}).get("minutes", 0) for k in ("outward", "homeward"))
        def add(code, message, evidence, place_id=None):
            issues.append(dict(code=code, severity="warning", date=str(day.date), place_id=place_id, message=message, evidence=evidence))
        if not large_day and (minutes < available * policy["minimum"] or len(visits) < policy["stops"]):
            add("underfilled", "有效游览量或活动密度不足，优先重新分配或补充同区域体验", dict(visit_minutes=minutes, target_minutes=round(available*policy["target"]), stops=len(visits)))
        if traffic > available * policy["transfer"] and traffic > minutes * .5 and not large_day:
            add("transfer_burden", "交通占用过高，需调整区域、日期或非必去地点", dict(transfer_minutes=traffic, visit_minutes=minutes))
        for first, second in zip(visits, visits[1:]):
            route = routes.get(f"{day.date}/{first.id}/{second.id}")
            if route and planning_minutes(route) >= LONG_TRANSFER_MINUTES and not large_day:
                add("long_transfer_quality", "长转场的游览收益不足，优先调整日期或替换可选地点", dict(from_id=first.id, to_id=second.id, minutes=route["minutes"]), second.id)
    return issues


def meaningful_window(intent):
    """Only explicit hard times or time-sensitive experiences need a window."""
    if intent.get("time_constraint_type") == "hard":
        return intent.get("preferred_time_window")
    text = intent.get("name", "") + intent.get("experience_intent", "")
    if intent.get("activity_type") == "meal" or re.search("午餐|晚餐|夜景|夜游|日出|日落|清晨|晨间|上午|活跃|预约|入场", text):
        return intent.get("preferred_time_window")
    return None


def time_intent_problem(intent, start, end):
    window = meaningful_window(intent)
    hard = intent.get("time_constraint_type") == "hard"
    text = intent.get("name", "") + intent.get("experience_intent", "")
    outside = bool(window and (not window["start"] <= start < end <= window["end"] if hard else
        min(end, window["end"]) - max(start, window["start"]) < min(30, end-start)))
    if not hard:
        outside = outside or bool(re.search("夜景|夜游", text) and end <= 1020 or re.search("日出", text) and start > 540)
    if not outside:
        return None
    clock = lambda value: f"{value//60:02d}:{value%60:02d}"
    target = f"{clock(window['start'])}—{clock(window['end'])}" if window else "夜间" if re.search("夜景|夜游", text) else "清晨"
    return dict(code="time_constraint" if hard else "time_intent", severity="error" if hard else "warning",
        message=f"{intent.get('name') or '活动'}安排在{clock(start)}—{clock(end)}，{'不符合固定时间' if hard else '未覆盖建议的'}{target}")


def intent_issues(trip, days, intents=(), scope=()):
    """Recheck persisted time intent on generation, manual save, and final confirmation."""
    indexed = {(i["date"], i["id"]): i for i in intents}
    output = []
    for day in days:
        if scope and day.date not in scope:
            continue
        meals = []
        for item in day.activities:
            intent = indexed.get((str(day.date), item.id), {})
            problem = time_intent_problem(intent, item.start, item.end)
            if problem:
                protected = item.locked or any(a.date == day.date and a.id == item.id for a in trip.fixed)
                output.append(dict(**problem, date=str(day.date), place_id=item.id, evidence=None, auto_repair=not protected))
            if intent.get("activity_type") == "meal" or item.kind == "rest" and re.search("午餐|午饭|用餐", item.note):
                meals.append(item)
        start, end = trip.window(day.date)
        if start <= 720 and end >= 840 and not any(b["label"]=="午餐" for b in meal_breaks(day)):
            output.append(dict(code="meal_missing", severity="warning", date=str(day.date), place_id=None,
                message="跨午间行程缺少可识别的合理用餐时段", evidence=None,
                auto_repair=not all(a.locked or any(f.date == day.date and f.id == a.id for f in trip.fixed) for a in day.activities)))
    return output


def regional_issues(trip, days, places, locations, base=(), scope=()):
    from app.services.candidates import distance
    output = []
    load = {d.date: sum(a.end-a.start for a in d.activities if a.kind == "visit") for d in days}
    visits = [(d.date, a.id) for d in days for a in d.activities if a.kind == "visit" and locations.get(a.id, {}).get("coordinates")]
    protected = {a.id for a in trip.fixed} | {a.id for d in base for a in d.activities if a.locked}
    for i,(when,key) in enumerate(visits):
        for other,previous in visits[:i]:
            if when == other or key in protected or previous in protected:
                continue
            if max(places.get(key,{}).get("suggested_stay",0),places.get(previous,{}).get("suggested_stay",0)) >= 240:
                continue
            if all(load.get(d, 0) >= (trip.window(d)[1]-trip.window(d)[0])*PACE[trip.style]["minimum"] for d in (when,other)):
                continue  # A dense region can reasonably take several full sightseeing days.
            if distance(locations[key]["coordinates"], locations[previous]["coordinates"]) < 1.5:
                for d,k in [(when,key),(other,previous)]:
                    if not scope or d in scope:
                        output.append(dict(code="nearby_split",severity="warning",date=str(d),place_id=k,
                            message="相邻独立景点跨天游览，需集中安排或核实拆分理由",evidence=None))
    return output


def daily_metrics(trip, days, places, routes, boundaries=None):
    return [dict(date=str(d.date), requested_style=trip.style,
        available_minutes=trip.window(d.date)[1]-trip.window(d.date)[0],
        visit_minutes=sum(effective_minutes(d,a) for a in d.activities if a.kind == "visit" and tourism_status(places.get(a.id, {})) == "eligible"),
        rest_minutes=sum(b["end"]-b["start"] for b in meal_breaks(d) if b["embedded"])+sum(a.end-a.start for a in d.activities if a.kind == "rest" or tourism_status(places.get(a.id, {})) == "supporting"),
        **traffic_summary(d,routes,(boundaries or {}).get(str(d.date)),bool(trip.accommodation)),
        start=min((a.start for a in d.activities),default=None), end=max((a.end for a in d.activities),default=None)) for d in days]
