import asyncio
from decimal import Decimal, InvalidOperation
from collections import OrderedDict
import json
import logging
import math
import os
import re
import time
from urllib.parse import urlsplit

import httpx

log = logging.getLogger("tripwise.providers")


class ProviderError(RuntimeError):
    pass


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
                response.raise_for_status()
                body = response.json()
                if not isinstance(body, dict) or str(body.get("status")) != "1":
                    raise ValueError
            except (httpx.HTTPError, ValueError):
                log.warning("高德请求失败 path=%s", path)
                raise ProviderError("高德查询失败、超时或额度不足") from None
        is_route = "/direction/" in path
        if is_route and not route_data(body, "transit" if "/transit/" in path else "walking"):
            return body, "online"
        self.cache[key] = (time.monotonic() + (900 if is_route else 43200), body)
        if len(self.cache) > 500:
            self.cache.popitem(last=False)
        return body, "online"

    async def search(self, city, keyword):
        body, freshness = await self.get("/v5/place/text", dict(keywords=keyword, region=city,
                                                               city_limit="true", page_size="15", show_fields="business,children"))
        return self.city_hits(body, freshness, city)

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
                                   address=item.get("address") or "", source="amap", freshness=freshness,
                                   poi_type=item.get("type") or "", typecode=item.get("typecode") or "",
                                   parent_poi=item.get("parent") or "",
                                   child_pois=[child.get("id") for child in (item.get("children") or []) if isinstance(child, dict)],
                                   business=dict(item.get("business") or {}),
                                   business_status=(item.get("business") or {}).get("business_status") or "unknown"))
        return result

    async def locate(self, place):
        poi_id = place["map_poi"]
        lookup_error = None
        if poi_id:
            try:
                body, freshness = await self.get("/v5/place/detail", {"id": poi_id, "show_fields": "business,children"})
                matches = self.city_hits(body, freshness, place["city"])
                if hit := next((hit for hit in matches if hit["poi_id"] == poi_id), None):
                    return hit
            except ProviderError as error:
                lookup_error = error
        normalize = lambda name: re.sub(r"[()（）\s]", "", name)
        names = [place["name"], *place["aliases"]]
        expected = {normalize(name) for name in names}
        city = normalize(place["city"]).removesuffix("市")
        qualified = {prefix + name for name in expected if not name.startswith(city)
                     for prefix in (city, city + "市")}
        for name in list(dict.fromkeys(names))[:3]:
            hits = []
            try:
                results = await self.search(place["city"], name)
            except ProviderError as error:
                lookup_error = error
                continue
            for hit in results:
                actual = normalize(hit["name"])
                if place["id"] == "sh-museum" and re.search("东馆|浦东", hit["name"] + str(hit["address"])):
                    continue
                if poi_id:
                    if hit["poi_id"] == poi_id:
                        return hit
                    continue
                if actual in expected:
                    return hit
                if actual in qualified or any(actual.endswith(("-" + alias, "·" + alias)) for alias in expected):
                    hits.append(hit)
            if hits:
                return hits[0]
        if lookup_error:
            raise lookup_error
        return None

    async def route(self, city, mode, day, departure, first, second):
        path = {"transit": "/v5/direction/transit/integrated", "walking": "/v5/direction/walking",
                "taxi": "/v5/direction/driving"}[mode]
        params = dict(origin=",".join(map(str, first)), destination=",".join(map(str, second)),
                      show_fields="cost,polyline")
        if mode == "transit":
            code = {"成都": "028", "杭州": "0571", "上海": "021"}.get(city.removesuffix("市"), city)
            params.update(city1=code, city2=code, date=str(day), time=f"{departure // 60:02}-{departure % 60:02}", AlternativeRoute="1")
        body, freshness = await self.get(path, params)
        route = route_data(body, mode)
        return {**route, "freshness": freshness} if route else None


class Bailian:
    def __init__(self, client):
        self.client = client

    async def invoke(self, purpose, instructions, payload, timeout=45, *, budget=None):
        budget = budget or ModelBudget()
        output_limit = 2400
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
        user_data = json.dumps(payload, ensure_ascii=False)
        if len(user_data) > 50000:
            raise ProviderError("百炼上下文超出任务预算")
        input_estimate = len((instructions + user_data).encode("utf-8")) + 128
        estimated = budget.reserve(input_estimate, output_limit)
        try:
            response = await self.client.post(url, headers={"Authorization": f"Bearer {key}"}, timeout=min(45, timeout),
                json=dict(model=model, stream=False, enable_thinking=False, max_completion_tokens=output_limit, response_format={"type": "json_object"},
                          messages=[{"role": "system", "content": instructions},
                                    {"role": "user", "content": user_data}]))
            response.raise_for_status()
            data = response.json()
            answer = data["choices"][0]
            if answer["finish_reason"] == "length":
                raise ProviderError("攻略或行程输出超过长度限制，请重试")
            if answer["finish_reason"] != "stop":
                raise ValueError
            usage = data.get("usage") or {}
            log.info("百炼 purpose=%s input_chars=%d input_tokens=%s output_tokens=%s estimated_cost=%s",
                     purpose, len(user_data), usage.get("prompt_tokens"), usage.get("completion_tokens"),
                     estimated if budget.money_limit is not None else "unpriced")
            return json.loads(answer["message"]["content"])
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
    def __init__(self, max_calls=4):
        self.max_calls = max_calls
        self.calls = 0
        self.tokens = 0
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
        if self.calls >= self.max_calls or self.tokens + tokens > 100_000:
            raise ProviderError("百炼任务调用或 token 预算已用尽")
        if self.money_limit is not None and self.estimated_cost + cost > self.money_limit:
            raise ProviderError("百炼估计费用超出任务预算")
        self.calls += 1
        self.tokens += tokens
        self.estimated_cost += cost
        return cost


class TaskModel:
    def __init__(self, provider):
        self.provider = provider
        self.budget = ModelBudget(max_calls=10)

    async def invoke(self, purpose, instructions, payload):
        return await self.provider.invoke(purpose, instructions, payload, budget=self.budget)
