import re


def visit_profile(place, location=None):
    """Estimate imported visit durations and distinguish dining stops from sightseeing."""
    name = place["name"]
    location = location or {}
    kind = str(location.get("poi_type") or (place.get("details") or {}).get("poi_type") or "")
    code = str(location.get("typecode") or "")
    stop = "visit"
    minimum, suggested = place["minimum_stay"], place["suggested_stay"]
    details = place.get("details") or {}
    imported = (place.get("category") == "高德地点" or details.get("origin") in {"online_cache", "legacy_online_cache"}
                or details.get("origin") not in {"seed", "curated"} and any(details.get(k) for k in ("poi_type", "coordinates", "typecode")))
    facility = re.search("入口|出口|停车场|售票|服务中心|接待中心|游客中心|地铁站|公交站|火车站|索道站|检票", name)
    street = re.search("美食街|小吃街|风情街|街区|古街|广场|夜市|古镇", name)
    if not street and not facility:
        if re.search("小吃|甜品|咖啡|奶茶|茶馆|茶室|冰淇淋|糕点|面包|饮品", name + kind):
            stop = "snack"
        elif code.startswith("05") or re.search("餐饮服务|火锅|餐厅|饭店|串串|烧烤|食府|食堂|大排档|面馆|酒家", name + kind):
            stop = "meal"
    if imported:
        if stop == "meal":
            minimum, suggested = max(minimum, 45), max(suggested, 75)
        elif stop == "snack":
            suggested = min(suggested, max(minimum, 45)) if suggested == 60 else suggested
    latest_start = None
    if stop == "visit" and not facility:
        if re.search("欢乐谷|迪士尼乐园|环球影城|主题乐园|方特欢乐世界", name):
            minimum, suggested, latest_start = max(minimum, 300), max(suggested, 420), 12 * 60
        elif re.search("登山步道|峡谷|(?:青城山|峨眉山|泰山|华山|黄山)(?:前山|后山)?(?:景区|风景区)?$|山(?:风景名胜区|风景区|景区)$", name):
            minimum, suggested, latest_start = max(minimum, 180), max(suggested, 270), 13 * 60
        elif re.search("熊猫繁育研究基地|野生动物园", name):
            minimum, suggested, latest_start = max(minimum, 150), max(suggested, 240), 13 * 60
        elif re.search("博物馆|科技馆|美术馆|海洋馆|动物园|植物园", name):
            minimum, suggested, latest_start = max(minimum, 75), max(suggested, 150), 15 * 60
        elif imported and re.search("公园|游乐园|风景名胜区|景区$", name):
            minimum, suggested = max(minimum, 45), max(suggested, 90)
    advice = location.get("visit_advice", {})
    minimum = advice.get("minimum_stay", minimum)
    suggested = advice.get("suggested_stay", suggested)
    return {"start_window": advice.get("start_window") or ((1080, 1380) if re.search("夜市|夜景|夜游", name) else None), "minimum_stay": minimum, "suggested_stay": suggested, "stop_type": stop,
            "latest_day_visit_start": latest_start}


def late_day_visit(profile, trip, start):
    if profile.get("start_window"):
        first, last = profile["start_window"]
        return not first <= start < last
    latest = profile.get("latest_day_visit_start")
    return latest is not None and start > latest and not re.search("夜场|夜游|夜间开放", trip.request)


def dining_conflict(previous, current, adjacent):
    same_meal = any(start <= previous.start <= current.start < end
                    for start, end in ((660, 840), (1020, 1260)))
    return same_meal or (adjacent and current.start - previous.end < 90)
