import re


def visit_profile(place, location=None):
    """Estimate imported visit durations and distinguish dining stops from sightseeing."""
    name = place["name"]
    location = location or {}
    kind = str(location.get("poi_type") or "")
    code = str(location.get("typecode") or "")
    stop = "visit"
    minimum, suggested = place["minimum_stay"], place["suggested_stay"]
    imported = place.get("category") == "高德地点"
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
        elif not facility and re.search(r"峡谷|(?:青城山|峨眉山|泰山|华山|黄山)(?:前山|后山)?(?:景区|风景区)?$|山(?:风景名胜区|风景区|景区)$", name):
            minimum, suggested = max(minimum, 120), max(suggested, 210)
        elif not facility and re.search("主题乐园|欢乐谷|迪士尼乐园|环球影城|游乐园|野生动物园", name):
            minimum, suggested = max(minimum, 150), max(suggested, 270)
        elif not facility and re.search("博物馆|美术馆|科技馆|海洋馆|动物园|植物园|风景名胜区|景区$", name):
            minimum, suggested = max(minimum, 60), max(suggested, 120)
    return {"minimum_stay": minimum, "suggested_stay": suggested, "stop_type": stop}


def dining_conflict(previous, current, adjacent):
    same_meal = any(start <= previous.start <= current.start < end
                    for start, end in ((660, 840), (1020, 1260)))
    return same_meal or (adjacent and current.start - previous.end < 90)
