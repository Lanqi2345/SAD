"""Candidate quality and geographic grouping shared by discovery and validation."""
import re
from math import asin, cos, radians, sin, sqrt


def distance(first, second):
    x, y = map(radians, first)
    a, b = map(radians, second)
    value = sin((b-y)/2)**2 + cos(y)*cos(b)*sin((a-x)/2)**2
    return 6371 * 2 * asin(min(1, sqrt(value)))


def normalized(name):
    return re.sub(r"[\s·()（）\-]", "", name).removesuffix("景区")


def unsuitable(hit):
    name = hit.get("name", "")
    kind = hit.get("poi_type", "")
    code = hit.get("typecode", "")
    closed = str(hit.get("business_status", ""))
    return bool(re.search("暂停营业|永久关闭|已关闭|歇业|停业", name + closed)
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


def prepare(places, locations, trip):
    """Separate attraction identity from geographically overlapping street experiences."""
    selected = set(trip.choices) | {item.id for item in trip.fixed}
    kept, excluded = {}, []
    for key in sorted(places):
        if key not in locations or not locations[key].get("coordinates"):
            continue
        place, hit = places[key], locations[key]
        if unsuitable({**hit, "name": place["name"]}):
            excluded.append({"place_id": key, "reason": "关闭或不适合旅游的设施"})
            continue
        kept[key] = {**place}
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
        if not street_experience(kept[key], hit):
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
        area = next((other for other in areas if distance(locations[key]["coordinates"],
                                                         locations[other]["coordinates"]) <= 3), key)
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
        experiences = result[representative].setdefault("included_experiences", [])
        if kept[key]["name"] not in experiences:
            experiences.append(kept[key]["name"])
    return result, excluded


def coverage(trip, places, sources):
    groups = {place.get("experience_id", place.get("group_id", key)) for key, place in places.items()}
    areas = {place.get("area_id", key) for key, place in places.items()}
    documented = {source["place_id"] for source in sources}
    interests = {interest for interest in trip.interests
                 if any(interest in str(place) for place in places.values())}
    reasons = []
    if len(groups) < len(trip.dates):
        reasons.append("独立景区不足")
    if len(areas) < min(3, len(trip.dates)) and len(trip.dates) > 2:
        reasons.append("区域覆盖偏少")
    if len(documented.intersection(places)) < max(1, len(places)//2):
        reasons.append("旅游知识不足")
    if len(interests) < len(trip.interests):
        reasons.append("兴趣体验覆盖不足")
    return reasons
