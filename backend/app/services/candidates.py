from app.services.generation_trace import emit, traced
"""Candidate quality and geographic grouping shared by discovery and validation."""
import re
import json
import logging
from pathlib import Path
from functools import lru_cache
from datetime import date
from math import asin, cos, radians, sin, sqrt
from app.services.travel_quality import LOW_VALUE, tourism_status, interest_match, PACE, requested_campus, rest_requested
from app.services.visit_profile import visit_profile


def distance(first, second):
    x, y = map(radians, first)
    a, b = map(radians, second)
    value = sin((b-y)/2)**2 + cos(y)*cos(b)*sin((a-x)/2)**2
    return 6371 * 2 * asin(min(1, sqrt(value)))


def normalized(name):
    return re.sub(r"[\s·()（）\-]", "", name).removesuffix("景区")


def unsuitable(hit):
    name = hit.get("name") or ""
    kind = hit.get("poi_type") or ""
    code = str(hit.get("typecode") or "")
    closed = str(hit.get("business_status", ""))
    return bool(re.search("暂停营业|永久关闭|已关闭|歇业|停业", name + closed)
                or LOW_VALUE.search(name + kind + hit.get("category", ""))
                or re.search("停车场|售票处|检票口|游客中心|公共厕所|出入口|地铁站|公交站", name)
                or code.startswith(("10", "15", "16", "17"))
                or re.search("住宿服务|交通设施|公司企业|住宅区", kind)
                or re.search("酒店|宾馆|旅馆|民宿|网咖|网吧|电竞|棋牌|KTV|歌厅", name, re.I))


def street_experience(place, hit):
    main_name = re.split(r"[（(]", place["name"])[0]
    return bool(re.search("步行街|商业街|美食街|小吃街|夜市|商圈|历史街区|古街|老街",
                          main_name + hit.get("poi_type", "")))


def attraction_names(place):
    # A street's daytime, evening and commercial labels share a location stem.
    names = []
    for name in (place["name"], *place.get("aliases", [])):
        for part in re.split(r"[-·/、与和]", name):
            stem = re.sub(r"(?:步行街|夜市街|夜市|美食街|小吃街|商业街|商圈|景区)$", "", normalized(part))
            if len(stem) >= 3:
                names.append(stem)
    return set(names)


@traced('candidates.prepare', 'places', 'locations', 'trip')
def prepare(places, locations, trip):
    """Separate attraction identity from geographically overlapping street experiences."""
    selected = set(trip.choices) | {item.id for item in trip.fixed}
    kept, excluded = {}, []
    for key in sorted(places):
        if key not in locations or not locations[key].get("coordinates"):
            excluded.append({"place_id": key, "reason": "地点未验证或缺少坐标"})
            continue
        place, hit = places[key], locations[key]
        if unsuitable({**hit, "name": place["name"]}):
            excluded.append({"place_id": key, "reason": "关闭或不适合旅游的设施"})
            continue
        place = {**place, "_task_tourism": True} if requested_campus(trip, {**place, **hit}) else place
        status = tourism_status(place, hit)
        if status != "eligible" and key not in selected:
            excluded.append({"place_id": key, "reason": "非独立旅游体验：" + status})
            continue
        kept[key] = {**place}
        kept[key]["quality_status"] = status
    parent = {key: key for key in kept}

    def root(key):
        while parent[key] != key:
            key = parent[key]
        return key

    keys = list(kept)
    for index, key in enumerate(keys):
        place, hit = kept[key], locations[key]
        for other in keys[:index]:
            candidate, other_hit = kept[other], locations[other]
            same_poi = hit.get("poi_id") and hit.get("poi_id") == other_hit.get("poi_id")
            close = distance(hit["coordinates"], other_hit["coordinates"]) <= 2
            explicit = (hit.get("parent_poi") == other_hit.get("poi_id") and bool(hit.get("parent_poi"))
                        or other_hit.get("parent_poi") == hit.get("poi_id") and bool(other_hit.get("parent_poi"))
                        or hit.get("poi_id") in other_hit.get("child_pois", [])
                        or other_hit.get("poi_id") in hit.get("child_pois", []))
            knowledge = ((place.get("details") or {}).get("parent_name") == candidate["name"]
                         or (candidate.get("details") or {}).get("parent_name") == place["name"])
            aliases = bool(attraction_names(place).intersection(attraction_names(candidate)))
            semantic = any(len(normalized(short)) >= 3 and normalized(short) in normalized(long)
                           for short, long in ((place["name"], candidate["name"]), (candidate["name"], place["name"])))
            inside = any(short in address and bool(re.search("内|景区|公园", address))
                         for short, address in ((place["name"], other_hit.get("address", "")),
                                                (candidate["name"], hit.get("address", ""))))
            if same_poi or close and (explicit or knowledge or aliases or semantic or inside):
                left, right = root(key), root(other)
                parent[max(left, right)] = min(left, right)

    # Deterministic representatives make repeated processing stable after children were removed.
    groups = {}
    for key in keys:
        groups.setdefault(root(key), []).append(key)
    for members in groups.values():
        representative = min(members, key=lambda key: (
            bool(re.search("夜市|小吃|美食", kept[key]["name"])),
            -len(locations[key].get("child_pois", [])), len(kept[key]["name"]), key))
        prior = kept[representative].get("group_id") or locations[representative].get("group_id")
        group = prior or representative
        for key in members:
            kept[key]["group_id"] = group

    # Nearby food streets can be distinct POIs while offering one overlapping walking experience.
    street_clusters = []
    for key in sorted(keys, key=lambda key: (key not in selected,
                       not bool(re.search("步行街|商圈", kept[key]["name"])), key)):
        hit = locations[key]
        if not street_experience(kept[key], hit) or any(
                kept[other]["group_id"] == kept[key]["group_id"] and not street_experience(kept[other], locations[other])
                for other in keys):
            kept[key]["experience_id"] = kept[key]["group_id"]
            continue
        cluster = next((members for members in street_clusters
                        if all(distance(hit["coordinates"], locations[other]["coordinates"]) <= 1.0
                               for other in members)), None)
        if cluster is None:
            cluster = []
            street_clusters.append(cluster)
        cluster.append(key)
    for members in street_clusters:
        identity = kept[members[0]].get("experience_id") or "walk-" + members[0]
        for key in members:
            kept[key]["experience_id"] = identity

    areas = []
    for key in keys:
        area = next((other for other in areas if all(
            distance(locations[key]["coordinates"], locations[member]["coordinates"]) <= 3
            for member in keys if kept[member].get("area_id") == other)), key)
        kept[key]["area_id"] = area
        if area == key:
            areas.append(key)
        locations[key].update({field: kept[key][field] for field in ("group_id", "area_id", "experience_id")})
        if locations[key].get("source") == "amap" or "business_status" in locations[key]:
            locations[key]["business_status"] = locations[key].get("business_status") or "unknown"
    representatives = {}
    for key in keys:
        identity = kept[key]["experience_id"]
        current = representatives.get(identity)
        rank = lambda candidate: (candidate not in selected,
                                  bool(re.search("夜市|小吃|美食", kept[candidate]["name"])),
                                  not bool(re.search("步行街|商圈", kept[candidate]["name"])),
                                  len(kept[candidate]["name"]), candidate)
        if current is None or rank(key) < rank(current):
            representatives[identity] = key
    result = {key: place for key, place in kept.items()
              if key == representatives[place["experience_id"]] or key in selected}
    for key in sorted(set(kept) - set(result)):
        representative = representatives[kept[key]["experience_id"]]
        excluded.append({"place_id": key, "reason": "重复旅游体验", "representative": representative})
        experiences = result[representative].setdefault("included_experiences", [])
        if kept[key]["name"] not in experiences:
            experiences.append(kept[key]["name"])
    logging.getLogger("tripwise.candidates").info("candidates raw=%d independent=%d excluded=%s",
        len(places), len({p['experience_id'] for p in result.values()}), excluded)
    return result, excluded


@lru_cache(maxsize=1)
def popular_catalog():
    """The versioned seed catalogs define classics, not every database record."""
    return {entry["place"]["id"]: entry["place"]
            for path in sorted((Path(__file__).resolve().parents[3] / "data").glob("*-catalog.json"))
            for entry in json.loads(path.read_text(encoding="utf-8-sig"))}


def needs_visit(trip, day):
    start, end = trip.window(day)
    return end - start >= 240 and not rest_requested(trip, day)


def pool_capacity(trip, places):
    """Compare independent visit minutes with usable time, including a choice reserve."""
    demand = sum(max(0, trip.window(day)[1] - trip.window(day)[0]) * PACE[trip.style]["target"]
                 for day in trip.dates if needs_visit(trip, day))
    independent = {}
    for key, place in places.items():
        if tourism_status(place) != "eligible":
            continue
        identity = place.get("experience_id", place.get("group_id", key))
        independent[identity] = max(independent.get(identity, 0), place.get("suggested_stay", 60))
    return {"independent": len(independent), "available_minutes": sum(independent.values()),
            "target_minutes": round(demand * 1.25),
            "active_days": sum(needs_visit(trip, day) for day in trip.dates)}


@traced('candidates.coverage', 'trip', 'places', 'sources')
def coverage(trip, places, sources):
    groups = {place.get("experience_id", place.get("group_id", key)) for key, place in places.items()}
    areas = {place.get("area_id", key) for key, place in places.items()}
    documented = {source["place_id"] for source in sources}
    interests = {interest for interest in trip.interests
                 if any(interest_match(place, [interest]) for place in places.values())}
    reasons = []
    capacity = pool_capacity(trip, places)
    if len(groups) < capacity["active_days"]:
        reasons.append("独立景区不足")
    if capacity["available_minutes"] < capacity["target_minutes"]:
        reasons.append(f"候选游览容量不足：{capacity['available_minutes']}/{capacity['target_minutes']}分钟（含选择余量）")
    if len(areas) == 0 and places:
        reasons.append("区域覆盖偏少")
    if len(documented.intersection(places)) < max(1, len(places)//2):
        reasons.append("旅游知识不足")
    if len(interests) < len(trip.interests):
        reasons.append("兴趣体验覆盖不足")
    return reasons


def public_candidate(place):
    """Reassess legacy rows rather than trusting a previous task's insertion."""
    hit = {**(place.get("details") or {}), "name": place["name"], "category": place.get("category", "")}
    return not unsuitable(hit) and tourism_status(place, hit) == "eligible"


def task_candidates(trip, places, protected=()):
    seeds = popular_catalog()
    return {key: place for key, place in places.items() if key in protected or key in seeds
            or public_candidate(place) and (not trip.interests or interest_match(place, trip.interests))}


def planning_places(places, locations):
    fields = ("id", "name", "category", "aliases", "minimum_stay", "suggested_stay", "start_window", "stop_type", "group_id", "experience_id", "area_id", "quality_status")
    return [{**{key: p[key] for key in fields if key in p}, **visit_profile(p, locations.get(p["id"])),
             "coordinates": locations.get(p["id"], {}).get("coordinates"),
             "recommendation_reason": (p.get("details") or {}).get("reason", "")[:180]}
            for p in places.values()]


def planning_locations(locations):
    return {key: {field: hit[field] for field in ("poi_id", "coordinates", "area_id", "group_id", "experience_id", "source") if field in hit}
            for key, hit in locations.items()}


def planning_opening(opening):
    sources, constraints = [], {}
    for key, records in (opening or {}).items():
        when, place = key if isinstance(key, tuple) else key.split("/", 1)
        weekday = str(date.fromisoformat(str(when)).weekday())
        facts_for_day = []
        for record in records:
            source = record["source"]
            if source not in sources:
                sources.append(source)
            facts = record["facts"]
            facts_for_day.append(dict(hours=facts.get("hours", {}).get(weekday),
                closed=str(when) in facts.get("closed_dates", []), booking_required=facts.get("booking_required"),
                booking_note=(facts.get("booking_note") or "")[:120], source=sources.index(source)))
        identity = (place, json.dumps(facts_for_day, ensure_ascii=False, sort_keys=True))
        if identity not in constraints:
            constraints[identity] = dict(place_id=place, dates=[], records=facts_for_day)
        constraints[identity]["dates"].append(str(when))
    return dict(sources=sources, constraints=list(constraints.values()))
