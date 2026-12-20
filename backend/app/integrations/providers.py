import asyncio
from decimal import Decimal, InvalidOperation
from collections import OrderedDict
import json
import logging
import math
import os
import re
import time
import unicodedata
from difflib import SequenceMatcher
from uuid import uuid4
from urllib.parse import urlsplit

import httpx
from app.services.generation_trace import emit, traced

log = logging.getLogger("tripwise.providers")


class ProviderError(RuntimeError):
    pass


class TaskBudgetError(ProviderError):
    """Local admission failure, never an upstream account/quota response."""
    def __init__(self, message, **details):
        super().__init__(message)
        self.details = details


STATUS_TEXT = r"暂停开放|暂不开放|临时闭馆|临时关闭|暂停营业|暂时关闭|维修闭馆"


def identity_name(value):
    value = unicodedata.normalize("NFKC", value).strip()
    value = re.sub(r"\((?:" + STATUS_TEXT + r")[^)]*\)", "", value)
    return re.sub(r"\s*[-·]?\s*(?:" + STATUS_TEXT + r")$", "", value).strip()


def equivalent_pois(first, second, city):
    """Conservative representation deduplication, not geographic clustering."""
    from app.services.candidates import distance
    if (not first.get("city") or first.get("city") != second.get("city")
            or first["city"].removesuffix("市") != city.removesuffix("市")):
        return False
    if identity_name(first["name"]) != identity_name(second["name"]):
        return False
    if first.get("district") != second.get("district") or distance(first["coordinates"],second["coordinates"]) > .08:
        return False
    a,b = first.get("address", "").strip(),second.get("address", "").strip()
    # Identical numbered addresses corroborate a common venue. Bridges may have two
    # map representations with a district-only address and different points on the span.
    numbered = bool(a and a == b and re.search(r"[0-9]+号",a))
    bridges = all("桥" in h.get("poi_type", "") for h in (first,second))
    generic = first.get("district", "")
    nature_a=set(re.split(r"[;|]",first.get("poi_type", ""))) - {""}
    nature_b=set(re.split(r"[;|]",second.get("poi_type", ""))) - {""}
    return bool(numbered and nature_a & nature_b) or bool(bridges and generic and a and b and (a == generic or b == generic or a == b))


def representative_poi(hits, city):
    if len(hits)<2 or not all(equivalent_pois(a,b,city) for i,a in enumerate(hits) for b in hits[i+1:]):
        return None
    def completeness(h):
        return (int(bool(re.search(r"[0-9]+号",h.get("address", "")))),
                sum(bool(v) for v in h.get("business",{}).values()),len(h.get("address", "")),h["poi_id"])
    chosen=max(hits,key=completeness)
    emit("amap.equivalent_pois", poi_ids=[h["poi_id"] for h in hits], representative=chosen["poi_id"])
    return {**chosen,"status_notes":list(dict.fromkeys(m.group() for h in hits for m in re.finditer(STATUS_TEXT,h["name"])))}


def poi_name(value, city=""):
    value = identity_name(value).casefold()
    value = re.sub(r"park$", "公园", value, flags=re.I)
    value = re.sub(r"(?:夜景(?:欣赏)?|夜景漫步|夜游体验|川剧晚会|川剧演出|川剧观演|演出体验|观演体验)$", "", value)
    # Keep identifying qualifiers such as branches/campuses; remove experience-only annotations.
    value = re.sub(r"\((?:夜景|漫步|观演|可选|需自行订票|盖碗茶)[^)]*\)$", "", value)
    value = re.sub(r"[()\s·—-]", "", value)
    if city and value.startswith(city.removesuffix("市")):
        value = value[len(city.removesuffix("市")):].removeprefix("市")
    value = re.sub(r"(?:徒步游览|徒步|漫步|游览)$", "", value)
    value = re.sub(r"(?:风景名胜区|风景区|旅游景区|景区|步行街)$", "", value)
    return re.sub(r"(.{2,})山\1(?=前山|后山)", r"\1山", value)


def location_names(name,city=""):
    clean=re.sub(r"park$","公园",unicodedata.normalize("NFKC",name),flags=re.I)
    clean=re.sub(r"(?:夜景(?:欣赏)?|夜景漫步|夜游体验|川剧晚会|川剧演出|川剧观演|演出体验|观演体验)$","",clean).strip()
    city=city.removesuffix("市")
    variants=[name,clean]
    if city:variants.append(clean[len(city):].removeprefix("市") if clean.startswith(city) else city+clean)
    return list(dict.fromkeys(variants))


def identity_place_type(hit):
    """Contextual map identity, not a public-recommendation quality decision."""
    return bool(re.search("道路名|热点地名|高等院校|大学|特色商业街|购物中心|滨河步道|影剧院|剧院|剧场|演出场所|文化宫",
                          str(hit.get("poi_type", ""))))


def poi_alias_forms(value):
    value = identity_name(value)
    forms = [value]
    inside = re.findall(r"\(([^()]+)\)", value)
    # Branches, floors and facilities are identity qualifiers, not interchangeable aliases.
    qualifiers = r"校区|分馆|[东西南北]馆|[0-9一二三四五六七八九十]+[层楼]|观光厅|观景台|入口|出口|门|地铁|公交|停车|售票"
    if inside and not any(re.search(qualifiers, v) for v in inside):
        forms.extend(v for v in inside if len(v) >= 3)
        forms.append(re.sub(r"\([^()]+\)", "", value).strip())
    return forms


def name_identity_strength(name, aliases, hit, city, district=""):
    literal = lambda v: re.sub(r"[\s·—-]", "", unicodedata.normalize("NFKC", v).casefold())
    actual = [hit["name"], *re.split(r"[|;；、,，]", str(hit.get("business", {}).get("alias") or ""))]
    wanted = [name, *aliases]
    ancillary = r"停车|售票|入口|出口|地铁站|公交站|游客中心|寄存|问询台"
    if re.search(ancillary, hit["name"]) and not re.search(ancillary, name):
        return 0
    actual = [v for original in actual if original for v in poi_alias_forms(original)]
    wanted = [v for original in wanted if original for v in poi_alias_forms(original)]
    if literal(name) == literal(hit["name"]):
        return 4
    if {literal(v) for v in actual if v} & {literal(v) for v in wanted if v}:
        return 3
    if {poi_name(v, city) for v in actual if v} & {poi_name(v, city) for v in wanted if v}:
        return 2
    target_base=poi_name(name,city)
    actual_base=poi_name(hit["name"],city)
    # A formal museum suffix does not identify a separate venue; require spatial context.
    if (district and district == hit.get("district") and hit.get("address")
            and re.sub(r"纪念馆$", "", actual_base)==target_base and len(target_base)>=4):
        return 1
    # Never infer a main attraction from a similarly named gate, stop, or annex.
    if re.search("入口|出口|东门|西门|南门|北门|侧门|售票|停车|公交|地铁|分店", hit["name"]):
        return 0
    # Fuzzy strings only count with independent district/address and a compatible place class.
    if not district or district not in str(hit.get("district", "")) or district not in str(hit.get("address", "")):
        return 0
    short = re.fullmatch(r"(.{3,})(?:天主教堂|基督教堂|大教堂)", poi_name(name, city))
    if (short and short[1] in poi_name(hit["name"], city) and short[1] in str(hit.get("address", ""))
            and re.search("教堂|主教座堂", hit["name"])):
        return 1
    qualifiers = lambda v: set(re.findall("前山|后山|东馆|西馆|南馆|北馆|东校区|西校区|新校区|老校区", v))
    target, candidate = poi_name(name, city), poi_name(hit["name"], city)
    if (min(len(target), len(candidate)) >= 5 and target[:3] == candidate[:3]
            and qualifiers(target) == qualifiers(candidate)
            and SequenceMatcher(None, target, candidate).ratio() >= .90):
        return 1
    return 0


def intent_specificity(hit, activity_text):
    """Rank an intended venue above a same-named broad area; never reject by type."""
    kind = hit.get("poi_type", "") + " " + str(hit.get("business", {}).get("keytag", ""))
    labels = (("广场", "广场"), ("观光厅|观景台|登高", "观光厅|观景台"),
              ("博物|美术|展览", "博物|美术|展览"), ("校园|校区|大学", "高等院校|大学|校区"),
              ("川剧|观演|剧场|演出", "剧院|剧场|演出"), ("公园|绿道", "公园|绿道"))
    fit = max((2 for wanted, actual in labels if re.search(wanted, activity_text) and re.search(actual, hit["name"]+" "+kind)), default=0)
    broad = bool(re.search("热点地名|商圈|行政地名", kind))
    # The name alone is shared by all candidates; a matching concrete category is
    # useful corroboration, while a business-area centroid remains a weaker target.
    concrete = any(re.search(wanted,activity_text) and re.search(actual,kind) for wanted,actual in labels)
    return int(concrete)*2 + fit - int(broad)


def identity_eligible(hit,contextual=False):
    from app.services.candidates import unsuitable
    from app.services.travel_quality import tourism_status
    if contextual:
        point = hit.get("coordinates")
        return bool(hit.get("name") and isinstance(point,(list,tuple)) and len(point)==2
                    and all(type(v) in (int,float) and math.isfinite(v) for v in point)
                    and -180<=point[0]<=180 and -90<=point[1]<=90)
    if unsuitable(hit):return False
    return tourism_status(hit,hit) in {"eligible","supporting"} or bool(contextual and identity_place_type(hit))


def failure_kind(error):
    if getattr(error,"failures",None):
        return "planning_failure"
    if isinstance(error,TaskBudgetError):
        return "local_budget"
    if isinstance(error,TimeoutError):
        return "task_timeout"
    if isinstance(error,httpx.TimeoutException) or "调用超时" in str(error):
        return "external_timeout"
    return "configuration" if "配置" in str(error) else "external_api" if isinstance(error,ProviderError) else "structure"


def estimate_tokens(text):
    """Conservative mixed Chinese/Latin estimate, not UTF-8 bytes or a tokenizer claim."""
    cjk = len(re.findall(r"[\u3400-\u9fff]", text))
    return math.ceil(cjk * 1.25 + (len(text) - cjk) / 2.0) + 128


def coordinate(raw):
    try:
        lng, lat = map(float, raw.split(","))
        if -180 <= lng <= 180 and -90 <= lat <= 90:
            return [lng, lat]
    except (ValueError, AttributeError):
        pass
    return None


def route_data(data, mode):
    routes = data.get("route", {}).get("transits" if mode == "transit" else "paths") or []
    if not routes:
        return None
    route = routes[0]
    try:
        minutes = math.ceil(float(route.get("cost", {}).get("duration") or route["duration"]) / 60)
        if minutes <= 0:
            return None
        distance = float(route["distance"]) if route.get("distance") else None
    except (KeyError, ValueError, OverflowError, TypeError):
        return None
    lines = [step.get("polyline") for step in route.get("steps", [])]
    for segment in route.get("segments", []):
        walk = segment.get("walking") or {}
        bus = segment.get("bus") or {}
        lines.extend(step.get("polyline") for step in walk.get("steps", []))
        lines.extend(item.get("polyline") for item in (bus.get("buslines") or [])[:1])
        lines.extend((segment.get(kind) or {}).get("polyline") for kind in ("railway", "taxi"))
    polylines = [line.get("polyline") if isinstance(line, dict) else line for line in lines]
    points = [[point for value in line.split(";") if (point := coordinate(value))]
              for line in polylines if isinstance(line, str)]
    return dict(minutes=minutes, distance=distance, lines=[line for line in points if len(line) > 1],
                source="amap")


class Amap:
    def __init__(self, client):
        self.client = client
        self.key = os.getenv("AMAP_WEB_SERVICE_KEY", "").strip()
        self.cache = OrderedDict()
        self.limit = asyncio.Semaphore(3)
        self.rate = asyncio.Lock()
        self.last_request = 0

    @traced("amap.get", "path", "params")
    async def get(self, path, params):
        if not self.key:
            raise ProviderError("高德 Web 服务未配置")
        key = (path, tuple(sorted(params.items())))
        cached = self.cache.get(key)
        if cached and cached[0] > time.monotonic():
            self.cache.move_to_end(key)
            return cached[1], "cache"
        async with self.limit:
            async with self.rate:
                await asyncio.sleep(max(0, self.last_request + .4 - time.monotonic()))
                self.last_request = time.monotonic()
            try:
                response = await self.client.get("https://restapi.amap.com" + path,
                                                 params={**params, "key": self.key}, timeout=3.5)
                emit("amap.response_raw", path=path, http_status=response.status_code, body=response.text)
                response.raise_for_status()
                body = response.json()
                if not isinstance(body, dict) or not (str(body.get("status")) == "1" or path == "/v4/direction/bicycling" and body.get("errcode") == 0):
                    code = str(body.get("infocode", body.get("errcode", "unknown"))) if isinstance(body, dict) else "invalid_json"
                    category = "限流或额度不足" if code in {"10003", "10004", "10019", "10020", "10021", "10044"} else "服务返回无效状态"
                    emit("amap.failure", kind=category, code=code, path=path)
                    raise ProviderError("高德" + category + "，代码：" + code)
            except httpx.TimeoutException:
                raise ProviderError("高德请求超时，请稍后重试") from None
            except httpx.HTTPStatusError as error:
                raise ProviderError(f"高德HTTP服务错误：{error.response.status_code}") from None
            except httpx.RequestError:
                raise ProviderError("高德网络连接失败") from None
            except ValueError:
                log.warning("高德请求失败 path=%s", path)
                raise ProviderError("高德响应格式不合法") from None
        is_route = "/direction/" in path
        if is_route and not route_data(body, "transit" if "/transit/" in path else "walking"):
            return body, "online"
        self.cache[key] = (time.monotonic() + (900 if is_route else 43200), body)
        if len(self.cache) > 500:
            self.cache.popitem(last=False)
        return body, "online"

    @traced("amap.search", "city", "keyword")
    async def search(self, city, keyword, *, poi_types=None):
        body, freshness = await self.get("/v5/place/text", dict(keywords=keyword, region=city,
                                                               city_limit="true", page_size="15", show_fields="business,children", **({"types":poi_types} if poi_types else {})))
        return self.city_hits(body, freshness, city)

    @traced("amap.nearby", "city", "coordinates", "keyword")
    async def nearby(self, city, coordinates, keyword):
        body, freshness = await self.get("/v5/place/around", dict(
            location=",".join(map(str, coordinates)), keywords=keyword, radius="3000",
            page_size="10", show_fields="business,children"))
        return self.city_hits(body, freshness, city)

    @staticmethod
    def city_hits(body, freshness, city):
        region = city.removesuffix("市")
        result = []
        for item in body.get("pois") or []:
            point = coordinate(item.get("location"))
            city_name = str(item.get("cityname", "")).removesuffix("市")
            if point and city_name == region and item.get("id") and item.get("name"):
                result.append(dict(poi_id=item["id"], name=item["name"], coordinates=point,
                                   city=city_name, district=str(item.get("adname") or ""),
                                   address=item.get("address") or "", source="amap", freshness=freshness,
                                   poi_type=item.get("type") or "", typecode=item.get("typecode") or "",
                                   parent_poi=item.get("parent") or "",
                                   child_pois=[child.get("id") for child in (item.get("children") or []) if isinstance(child, dict)],
                                   child_names=[child["name"] for child in (item.get("children") or []) if isinstance(child,dict) and child.get("name")],
                                   business=dict(item.get("business") or {}),
                                   business_status=(item.get("business") or {}).get("business_status") or "unknown"))
        return result

    @traced("amap.locate", "place")
    async def locate(self, place):
        poi_id = place["map_poi"]
        lookup_error = None
        if poi_id:
            try:
                body, freshness = await self.get("/v5/place/detail", {"id": poi_id, "show_fields": "business,children"})
                matches = self.city_hits(body, freshness, place["city"])
                if hit := next((hit for hit in matches if hit["poi_id"] == poi_id), None):
                    emit("amap.match", place_id=place["id"], hit=hit, basis="configured_poi_detail_id")
                    return hit
            except ProviderError as error:
                lookup_error = error
        try:
            hit = await self.verify_proposal(place["city"],place["name"],(place.get("details") or {}).get("district", ""),
                place.get("aliases",[]),poi_id, district_strict=False,allow_contextual=True)
        except ProviderError:
            raise
        if hit:
            emit("amap.match",place_id=place["id"],hit=hit,basis="shared_identity_policy")
            return hit
        if lookup_error:
            raise lookup_error
        emit("amap.match_failed", place=place, basis="shared_identity_no_match")
        return None

    async def verify_proposal(self, city, name, district="", aliases=(), poi_id=None, *, district_strict=True, allow_contextual=False, reference_name="", activity_intent=""):
        """Identity first; AI districts are hints, explicit caller restrictions remain strict."""
        from app.services.candidates import unsuitable
        from app.services.travel_quality import tourism_status
        normalize=lambda value:poi_name(value,city)
        parts=[x.strip() for x in re.split(r"[·•]",name) if x.strip()]
        compound=len(parts)==2
        expected={normalize(v) for v in (name,*aliases)}
        if compound:
            expected={normalize(parts[-1])}
        queries=list(dict.fromkeys([*location_names(name),*([parts[-1],parts[0]] if compound else ([reference_name] if reference_name else aliases))]))[:3 if compound else 2]
        all_hits={};last_error=None
        for query in queries:
            try:
                for hit in await self.search(city,query):
                    if hit.get("city") and hit["city"].removesuffix("市")!=city.removesuffix("市"):
                        continue
                    all_hits[hit["poi_id"]]=hit
            except ProviderError as error:
                last_error=error
        if not compound and not poi_id and len(queries)<2 and name.endswith("公园") and len(name)>4 and not any(
                normalize(h["name"]) in expected or any(normalize(a) in expected for a in re.split(r"[|;；、]",str(h.get("business",{}).get("alias") or ""))) for h in all_hits.values()):
            queries.append(name[:-2])
            try:
                for hit in await self.search(city,queries[-1]):
                    if not hit.get("city") or hit["city"].removesuffix("市")==city.removesuffix("市"):all_hits[hit["poi_id"]]=hit
            except ProviderError as error:last_error=error
        if not compound and not poi_id and len(queries)<2:
            suffixes=[h for h in all_hits.values() if h.get("parent_poi") and name.endswith(h["name"]) and len(name)-len(h["name"])>=2]
            if len(suffixes)==1:
                child=suffixes[0]
                parts=[name[:-len(child["name"])],child["name"]]
                compound=True;expected={normalize(parts[1])}
                try:
                    for hit in await self.search(city,parts[0]):
                        if not hit.get("city") or hit["city"].removesuffix("市")==city.removesuffix("市"):all_hits[hit["poi_id"]]=hit
                except ProviderError as error:last_error=error
        parents={k for k,h in all_hits.items() if compound and normalize(h["name"])==normalize(parts[0]) and identity_eligible(h,allow_contextual)}
        matches={};ranks={}
        for key,hit in all_hits.items():
            names=[hit["name"],*re.split(r"[|;；、]",str(hit.get("business",{}).get("alias") or ""))]
            strength = name_identity_strength(parts[-1] if compound else name, aliases, hit, city, district)
            same=key==poi_id if poi_id else bool(strength)
            area=not district or district in str(hit.get("district", ""))+str(hit.get("address", ""))
            parent_ok=not compound or hit.get("parent_poi") in parents
            # Do not turn an entrance/annex into the main attraction by stripping parentheses.
            facility=bool(re.search(r"[（(].*(?:入口|出口|门|园|售票|停车)",hit["name"])) and not re.search(r"[（(]",name)
            eligible=not facility and identity_eligible(hit,allow_contextual)
            if same and parent_ok and (area or not district_strict or poi_id) and eligible:
                matches[key]={**hit,**({"district_discrepancy":dict(suggested=district,actual=hit.get("district"))} if not area else {}),
                    **({"combined_experience":name,"parent_context_verified":True} if compound else {})}
                ranks[key]=(int(bool(district) and area),strength,intent_specificity(hit," ".join([name,*aliases,activity_intent])),int("道路名" in hit.get("poi_type", "")),2 if not re.search(r"[（(]",hit["name"]) else 1)
            else:
                emit("amap.identity_rejected",name=name,hit=hit,reason="identity" if not same else "parent_context" if not parent_ok else "district" if not area and district_strict else "poi_type")
        if not matches and compound and allow_contextual:
            # Independent adjacent places are not parent/child POIs; use a real main POI.
            from app.services.candidates import distance
            primary=[h for h in all_hits.values() if normalize(h["name"])==normalize(parts[0]) and identity_eligible(h,True)]
            secondary=[h for h in all_hits.values() if normalize(h["name"])==normalize(parts[1]) and identity_eligible(h,True)]
            if len(primary)==len(secondary)==1 and distance(primary[0]["coordinates"],secondary[0]["coordinates"])<=2:
                h=primary[0];key=h["poi_id"]
                matches[key]={**h,"combined_experience":name,"main_place_verified":True}
                ranks[key]=(1,2,0,0,2)
        child_ids={k for k,h in matches.items() if h.get("parent_poi") in matches}
        for key in child_ids: matches.pop(key,None)
        if len(matches)>1:
            representative=representative_poi(list(matches.values()),city)
            if representative:
                matches={representative["poi_id"]:representative}
        if not district and len({h.get("district") for h in matches.values() if h.get("district")})>1:
            # Activity intent cannot resolve same-name venues in different districts.
            ranks={k:(rank[0],rank[1],0,*rank[3:]) for k,rank in ranks.items()}
        if matches:
            best=max(ranks[k] for k in matches)
            matches={k:h for k,h in matches.items() if ranks[k]==best}
        emit("amap.identity_candidates",city=city,name=name,district=district,district_strict=district_strict,
            expected_poi_id=poi_id,matches=list(matches.values()),basis="exact_then_alias_normalized_or_context_backed_fuzzy", strengths={k:ranks[k][1] for k in matches})
        if not matches and allow_contextual and reference_name and not re.search("校区|分馆|前山|后山", name):
            parents=[h for h in all_hits.values() if name_identity_strength(reference_name,[],h,city,district)>=2
                     and identity_eligible(h,True) and (not district or h.get("district")==district)]
            if len(parents)==1:
                parent=parents[0]
                children=parent.get("child_names",[])+[h["name"] for h in all_hits.values() if h.get("parent_poi")==parent["poi_id"]]
                def related(child):
                    if re.findall(r"[0-9]+层",name) and re.findall(r"[0-9]+层",child) and re.findall(r"[0-9]+层",name)!=re.findall(r"[0-9]+层",child):
                        return False
                    block=SequenceMatcher(None,poi_name(name,city),poi_name(child,city)).find_longest_match()
                    common=poi_name(name,city)[block.a:block.a+block.size]
                    return block.size>=4 and bool(re.search("观光厅|观景台|展厅|剧场",common))
                if any(related(child) for child in children):
                    emit("amap.parent_reference", name=name, parent=parent["name"], basis="amap_child_relation")
                    return {**parent,"poi_id":"","name":name,"business":{},"position_reference":True,
                            "reference_poi_id":parent["poi_id"],"reference_name":parent["name"],
                            "reference_business":parent.get("business",{}),"venue_verified":False,"_reference_parent":parent}
        if len(matches)>1:
            raise ProviderError("同名景点存在歧义，需要明确行政区或地址")
        if not matches and last_error: raise last_error
        return {**next(iter(matches.values())),"identity_context_verified":allow_contextual} if matches else None

    @traced("amap.route", "city", "mode", "day", "departure", "first", "second")
    async def route(self, city, mode, day, departure, first, second):
        path = {"transit": "/v5/direction/transit/integrated", "walking": "/v5/direction/walking",
                "taxi": "/v5/direction/driving", "cycling": "/v4/direction/bicycling"}[mode]
        params = dict(origin=",".join(map(str, first)), destination=",".join(map(str, second)),
                      show_fields="cost,polyline")
        if mode == "transit":
            code = {"成都": "028", "杭州": "0571", "上海": "021"}.get(city.removesuffix("市"), city)
            params.update(city1=code, city2=code, date=str(day), time=f"{departure // 60:02}-{departure % 60:02}", alternative_route="1")
        body, freshness = await self.get(path, params)
        if mode == "cycling":
            body = {"route": (body.get("data") or {})}
        route = route_data(body, mode)
        emit("amap.route_result", mode=mode, origin=first, destination=second,
             status="verified" if route else "no_route_for_mode", service_status=body.get("status"), count=body.get("count"))
        return {**route, "freshness": freshness, "verified":True} if route else None


class TaskAmap:
    """Reserve a conservative bound for POI/route calls, including hotel lookups."""
    def __init__(self, provider):
        self.provider = provider
        self.reserved = 0
        self.limit = max(8, min(150, int(os.getenv("TRIPWISE_GENERATION_API_LIMIT", "90"))))

    def reserve(self, count, purpose):
        if self.reserved + count > self.limit:
            raise ProviderError("本任务高德调用预算耗尽")
        self.reserved += count
        emit("amap.task_budget", purpose=purpose, reserved_upper_bound=self.reserved, limit=self.limit)

    async def verify_proposal(self, *args, **kwargs):
        name=args[1] if len(args)>1 else kwargs.get("name","")
        self.reserve(3 if len([v for v in re.split(r"[·•]",name) if v.strip()])==2 else 2, "specific_poi_verification")
        return await self.provider.verify_proposal(*args, **kwargs)

    async def locate(self, *args, **kwargs):
        self.reserve(4, "accommodation_lookup")
        return await self.provider.locate(*args, **kwargs)

    async def route(self, *args, **kwargs):
        self.reserve(1, "adjacent_route")
        return await self.provider.route(*args, **kwargs)


class Bailian:
    def __init__(self, client):
        self.client = client

    @traced("ai.invoke", "purpose", "timeout")
    async def invoke(self, purpose, instructions, payload, timeout=45, *, budget=None):
        budget = budget or ModelBudget()
        output_limit = 2400
        if purpose in {"framework", "planning", "planning_tools", "repair", "initial_plan", "format_repair", "targeted_repair"}:
            output_limit = min(6500, max(3200, len(payload.get("dates", [])) * 850))
        if purpose == "initial_plan":
            output_limit = min(11200, max(3200, len(payload.get("dates", [])) * 1600))
        elif purpose == "format_repair":
            output_limit = min(7700, max(3200, len(payload.get("dates", [])) * 1100))
        elif purpose == "targeted_repair":
            output_limit = min(9100, max(3200, len(payload.get("dates", [])) * 1300))
        if purpose == "guide":
            days = payload.get("days", [])
            visits = sum(item.get("kind") == "visit" for day in days for item in day["activities"])
            output_limit = max(output_limit, 128 + 160 * len(days) + 420 * visits)

        key = os.getenv("DASHSCOPE_API_KEY", "").strip()
        base = os.getenv("DASHSCOPE_BASE_URL", "").strip() or "https://dashscope.aliyuncs.com/compatible-mode/v1"
        model = os.getenv("DASHSCOPE_MODEL", "").strip() or "qwen4-35b-a3b"
        try:
            target = urlsplit(base)
            allowed = target.hostname and re.fullmatch(
                r"(?:dashscope(?:-intl|-us|-eu)?|[a-z0-9-]+\.[a-z0-9-]+\.maas)\.aliyuncs\.com", target.hostname)
            compatible = target.path.rstrip("/") in ("/compatible-mode/v1", "/compatible-mode/v1/chat/completions")
            secure = (target.scheme == "https" and not target.username and not target.password
                      and not target.query and not target.fragment and target.port in (None, 443))
        except ValueError:
            raise ProviderError("百炼地址无效") from None
        if not key or not allowed or not secure or not compatible:
            raise ProviderError("百炼配置缺失或地址不受支持")
        instructions = instructions + "\nRespond with a single JSON object."
        url = base.rstrip("/")
        if not url.endswith("/chat/completions"):
            url += "/chat/completions"
        user_data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if len(user_data) > 50000:
            raise ProviderError("百炼上下文超出任务预算")
        input_estimate = estimate_tokens(instructions + user_data)
        desired_output = output_limit
        available_output = budget.token_limit - budget.tokens - input_estimate
        minimum_output = min(desired_output, max(800, len(payload.get("dates", [])) * 450))
        decision = "allow" if available_output >= minimum_output and budget.calls < budget.max_calls else "reject"
        emit("ai.budget_preflight", purpose=purpose, scope=payload.get("dates", []), phase=budget.phase,
             estimated_input=input_estimate, desired_output=desired_output, available_output=available_output,
             selected_output=min(desired_output, max(0, available_output)), calls=budget.calls,
             max_calls=budget.max_calls, used_tokens=budget.tokens, token_limit=budget.token_limit, decision=decision)
        if available_output < minimum_output:
            raise TaskBudgetError("本地AI任务token预算不足，未发送请求", estimated_input=input_estimate,
                                  minimum_output=minimum_output, remaining=budget.token_limit-budget.tokens)
        output_limit = min(desired_output, available_output)
        estimated = budget.reserve(input_estimate, output_limit)
        request_id = uuid4().hex
        request_body = dict(model=model, stream=False, enable_thinking=False, max_completion_tokens=output_limit,
                            response_format={"type": "json_object"}, messages=[
                                {"role": "system", "content": instructions}, {"role": "user", "content": user_data}])
        emit("ai.request", request_id=request_id, purpose=purpose, model=model, body=request_body,
             budget_calls=budget.calls, attempt=1)
        try:
            effective_timeout = {"initial_plan":90, "format_repair":70, "targeted_repair":70, "guide":90}.get(purpose, 45) if timeout == 45 else timeout
            response = await self.client.post(url, headers={"Authorization": f"Bearer {key}"}, timeout=min(90, effective_timeout),
                json=request_body)
            emit("ai.response_raw", request_id=request_id, purpose=purpose, status=response.status_code, body=response.text)
            response.raise_for_status()
            data = response.json()
            usage = data.get("usage") or {}
            budget.record_usage(input_estimate, output_limit, usage)
            emit("ai.usage", request_id=request_id, purpose=purpose, phase=budget.phase,
                 estimated_input=input_estimate, actual=usage, charged_tokens=budget.tokens)
            answer = data["choices"][0]
            if answer["finish_reason"] == "length":
                raise ProviderError("攻略或行程输出超过长度限制，请重试")
            if answer["finish_reason"] != "stop":
                raise ValueError
            usage = data.get("usage") or {}
            log.info("百炼 purpose=%s input_chars=%d input_tokens=%s output_tokens=%s estimated_cost=%s",
                     purpose, len(user_data), usage.get("prompt_tokens"), usage.get("completion_tokens"),
                     estimated if budget.money_limit is not None else "unpriced")
            parsed = json.loads(answer["message"]["content"])
            emit("ai.parsed", request_id=request_id, purpose=purpose, result=parsed)
            return parsed
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            log.warning("百炼请求失败 purpose=%s status=%s", purpose, status)
            reason = {401: "百炼凭据无效", 403: "百炼调用无权限", 429: "百炼请求受限或额度不足"}
            raise ProviderError(reason.get(status, f"百炼服务返回 HTTP {status}")) from None
        except httpx.TimeoutException:
            raise ProviderError("百炼调用超时") from None
        except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError):
            log.warning("百炼请求失败 purpose=%s", purpose)
            raise ProviderError("百炼调用失败或响应格式无效") from None



class ModelBudget:
    def __init__(self, max_calls=4, token_limit=100_000, phase="standalone"):
        self.max_calls = max_calls
        self.token_limit = token_limit
        self.phase = phase
        self.calls = 0
        self.tokens = 0
        self.actual_input_tokens = self.actual_output_tokens = 0
        self.estimated_cost = Decimal(0)
        fields = ["DASHSCOPE_MAX_TASK_COST", "DASHSCOPE_INPUT_PER_MILLION", "DASHSCOPE_OUTPUT_PER_MILLION"]
        values = [os.getenv(field, "").strip() for field in fields]
        self.money_limit = None
        self.input_price = self.output_price = Decimal(0)
        if any(values):
            try:
                limit, self.input_price, self.output_price = map(Decimal, values)
                if not all(number.is_finite() and number >= 0 for number in (limit, self.input_price, self.output_price)):
                    raise InvalidOperation
            except InvalidOperation:
                raise ProviderError("百炼任务价格配置无效") from None
            self.money_limit = limit

    def reserve(self, estimated_input, output_limit):
        tokens = estimated_input + output_limit
        cost = (estimated_input * self.input_price + output_limit * self.output_price) / 1_000_000
        if self.calls >= self.max_calls or self.tokens + tokens > self.token_limit:
            raise TaskBudgetError("本地AI任务调用次数或token预算不足，未发送请求",
                calls=self.calls, max_calls=self.max_calls, used_tokens=self.tokens,
                requested_tokens=tokens, token_limit=self.token_limit)
        if self.money_limit is not None and self.estimated_cost + cost > self.money_limit:
            raise TaskBudgetError("本地AI任务估计费用超出预算，未发送请求")
        self.calls += 1
        self.tokens += tokens
        self.estimated_cost += cost
        return cost

    def record_usage(self, estimated_input, output_limit, usage):
        incoming, outgoing = usage.get("prompt_tokens"), usage.get("completion_tokens")
        if not all(type(value) is int and value >= 0 for value in (incoming, outgoing)):
            return
        self.tokens += incoming + outgoing - estimated_input - output_limit
        self.actual_input_tokens += incoming
        self.actual_output_tokens += outgoing
        self.estimated_cost += ((incoming-estimated_input)*self.input_price + (outgoing-output_limit)*self.output_price) / 1_000_000


class TaskModel:
    def __init__(self, provider):
        self.provider = provider
        try:
            tokens = int(os.getenv("TRIPWISE_AI_TOKEN_BUDGET", "65000"))
            calls = int(os.getenv("TRIPWISE_AI_MAX_CALLS", "4"))
            guide_tokens = int(os.getenv("TRIPWISE_GUIDE_TOKEN_BUDGET", "20000"))
            if not 4096 <= tokens <= 1000000 or not 1 <= calls <= 8 or not 4096 <= guide_tokens <= 1000000:
                raise ValueError
        except ValueError:
            raise ProviderError("AI任务预算配置无效") from None
        self.budget = ModelBudget(calls, tokens, "generation_shared")
        self.guide_budget = ModelBudget(max(7,min(28,int(os.getenv("TRIPWISE_GUIDE_MAX_CALLS","14")))), guide_tokens, "guide_independent")
        self.discovery_pages = set()
        self.discovery_queries = set()

    async def invoke(self, purpose, instructions, payload):
        budget = self.guide_budget if purpose == "guide" else self.budget
        emit("ai.phase_budget", purpose=purpose, phase=budget.phase, calls=budget.calls, max_calls=budget.max_calls,
             tokens=budget.tokens, limit=budget.token_limit, remaining=budget.token_limit-budget.tokens)
        return await self.provider.invoke(purpose, instructions, payload, budget=budget)

    def statistics(self):
        return {name: dict(calls=b.calls, token_limit=b.token_limit, reserved_or_used_tokens=b.tokens,
                          input_tokens=b.actual_input_tokens, output_tokens=b.actual_output_tokens)
                for name,b in (("generation", self.budget), ("guide", self.guide_budget))}
