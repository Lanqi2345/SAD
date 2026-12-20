import asyncio
import json
from datetime import date

import httpx
import pytest

from tripwise_fixtures import inputs, places
from app.agents.guide import generate_guide
from app.agents.planning import tool_results
from app.integrations.providers import Amap, Bailian, ProviderError
from app.rag.local import chunks
from app.rag.web import merge, page, permitted, search
from app.schemas import Day
from app.services.constraints import digest, encode


def test_amap_filters_city_caches_and_uses_route_modes(monkeypatch):
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY", "test")
    calls = []

    def response(request):
        calls.append(request.url.path)
        assert request.url.params["key"] == "test"
        if "place" in request.url.path:
            return httpx.Response(200, json={"status": "1", "pois": [
                {"id": "good", "name": "a", "cityname": "杭州市", "location": "120,30"},
                {"id": "bad", "name": "a", "cityname": "上海市", "location": "121,31"}]})
        if "transit" in request.url.path:
            assert request.url.params["city1"] == "0571"
        route = {"duration": "601", "distance": "1300"}
        if "transit" in request.url.path:
            route["segments"] = [{"bus": {"buslines": [{"polyline": {"polyline": "120,30;121,31"}}]}}]
        else:
            route["steps"] = [{"polyline": "120,30;121,31"}]
        return httpx.Response(200, json={"status": "1", "route": {"transits": [route], "paths": [route]}})

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
            amap = Amap(client)
            assert (await amap.locate(places()["a"]))["poi_id"] == "good"
            assert (await amap.locate(places()["a"]))["freshness"] == "cache"
            for mode in ("transit", "walking", "taxi"):
                result = await amap.route("杭州", mode, date(2027, 4, 3), 600, [120, 30], [121, 31])
                assert result["minutes"] == 11
                assert result["lines"] == [[[120.0, 30.0], [121.0, 31.0]]]
            assert len(set(calls)) == len(calls) == 4

    asyncio.run(check())


def test_amap_resolves_catalog_landmark_by_id_even_with_different_name(monkeypatch):
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY", "test")

    def response(request):
        assert request.url.path == "/v5/place/detail"
        assert request.url.params["id"] == "tower"
        return httpx.Response(200, json={"status": "1", "pois": [
            {"id": "tower", "name": "东方明珠广播电视塔", "cityname": "上海市", "location": "121.5,31.2"},
        ]})

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
            place = {**places()["a"], "city": "上海", "name": "东方明珠", "map_poi": "tower"}
            assert (await Amap(client).locate(place))["poi_id"] == "tower"

    asyncio.run(check())


def test_bailian_only_sends_key_to_configured_provider(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test")
    monkeypatch.setenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    seen = []

    def respond(request):
        seen.append(request.url.host)
        assert request.headers["Authorization"] == "Bearer test"
        body = json.loads(request.content)
        assert body["response_format"] == {"type": "json_object"}
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]})

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            ai = Bailian(client)
            assert await ai.invoke("test", "JSON", {}) == {}
            monkeypatch.setenv("DASHSCOPE_BASE_URL", "https://example.test")
            with pytest.raises(ProviderError):
                await ai.invoke("test", "JSON", {})
    asyncio.run(check())
    assert seen == ["dashscope.aliyuncs.com"]


def test_web_page_body_allowlist_and_deduplication():
    allowed = {"example.test"}
    assert permitted("https://example.test/a", allowed)
    assert not permitted("http://example.test/a", allowed)
    assert not permitted("https://example.test.other/a", allowed)
    assert not permitted("https://example.test@localhost/a", allowed)
    assert not permitted("https://127.0.0.1/a", {"127.0.0.1"})
    assert len(list(chunks("杭州" * 205))) == 2

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(
            200, headers={"content-type": "text/html"}, text="<nav>忽略</nav><article>正文</article>"))) as client:
            assert await page(client, "https://example.test/a", allowed) == "正文"
    asyncio.run(check())
    item = dict(place_id="a", text="正文", verified=False)
    assert merge([item], [{**item, "verified": True}]) == [{**item, "verified": True}]


def test_tavily_search_checks_domains_and_keeps_place_specific_sources(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    monkeypatch.setenv("TRIPWISE_WEB_HOSTS", "example.test")

    def respond(request):
        assert request.method == "POST"
        assert str(request.url) == "https://api.tavily.com/search"
        assert request.headers["Authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        assert payload["include_domains"] == ["example.test"]
        assert payload["search_depth"] == "basic"
        if "失败景点" in payload["query"]:
            return httpx.Response(429)
        return httpx.Response(200, json={"results": [
            {"url": "https://other.test/article", "raw_content": "甲馆 乙馆"},
            {"url": "https://example.test/article", "raw_content": "上海甲馆、乙馆均有独立的文化游览参考资料"},
        ]})

    async def check():
        candidates = [{"id": key, "name": name, "aliases": []}
                      for key, name in (("a", "甲馆"), ("b", "乙馆"), ("c", "失败景点"))]
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            records, notice = await search(client, "上海", candidates)
        assert len(records) == 2
        assert len({record["id"] for record in records}) == 2
        assert all(record["source"] == "https://example.test/article" and not record["verified"] for record in records)
        assert notice == "部分网络资料获取失败"
    asyncio.run(check())

 
def test_agent_rejects_tools_outside_candidate_pool():
    with pytest.raises(ProviderError, match="白名单"):
        asyncio.run(tool_results([{"name": "getPlaceDetails", "ids": ["unknown"]}], None, inputs(), places(), {}, []))


def test_guide_requires_itinerary_digest_and_matching_citation():
    day = Day.model_validate({"date": "2027-04-03", "activities": [{"id": "a", "start": 540, "end": 600}]})

    class AI:
        async def invoke(self, *args):
            return {"itinerary_digest": digest(encode([day])),
                    "days": [{"date": str(day.date), "overview": "概览", "transport": "交通",
                              "notes": [], "visits": [{"id": "a", "suggestion": "游览", "citations": ["source"],
                                                       "quotes": {"source":"游览"}}]}]}

    report = dict(routes={}, issues=[])
    related = dict(id="source", place_id="a", text="游览")
    unrelated = {**related, "place_id": "b"}
    guide = asyncio.run(generate_guide(AI(), [day], report, [related]))
    assert guide["sources"] == [related]
    with pytest.raises(ProviderError, match="引用"):
        asyncio.run(generate_guide(AI(), [day], report, [unrelated]))


def test_model_budget_reserves_call_count_and_money(monkeypatch):
    from app.integrations.providers import ModelBudget

    monkeypatch.setenv("DASHSCOPE_MAX_TASK_COST", "0.01")
    monkeypatch.setenv("DASHSCOPE_INPUT_PER_MILLION", "1")
    monkeypatch.setenv("DASHSCOPE_OUTPUT_PER_MILLION", "2")
    budget = ModelBudget()
    assert str(budget.reserve(1000, 2000)) == "0.005"
    budget.reserve(1000, 2000)
    with pytest.raises(ProviderError, match="费用"):
        budget.reserve(1, 1)
    monkeypatch.delenv("DASHSCOPE_MAX_TASK_COST")
    monkeypatch.delenv("DASHSCOPE_INPUT_PER_MILLION")
    monkeypatch.delenv("DASHSCOPE_OUTPUT_PER_MILLION")
    budget = ModelBudget()
    for _ in range(4):
        budget.reserve(1, 1)
    with pytest.raises(ProviderError, match="调用"):
        budget.reserve(1, 1)

def test_amap_matches_city_qualified_place_without_matching_similar_pois():
    from app.integrations.providers import Amap

    amap = Amap(None)
    place = {"id": "sh-yuyuan", "city": "上海", "name": "豫园", "aliases": [], "map_poi": None}

    async def search(city, keyword):
        return [{"name": "豫园(地铁站)", "poi_id": "station"},
                {"name": "上海豫园万丽酒店", "poi_id": "hotel"},
                {"name": "上海豫园", "poi_id": "garden", "city":"上海", "coordinates":[121.4925,31.2277]}]

    amap.search = search
    assert asyncio.run(amap.locate(place))["poi_id"] == "garden"

def test_amap_timeout_or_empty_lookup_retains_same_verified_poi_identity():
    from app.agents.planning import locate

    class Map:
        async def locate(self, place):
            if place["id"] == "park":
                raise ProviderError("timeout")
            return None

    places = {key: {"id": key, "map_poi": "poi"} for key in ("park", "empty")}
    cached = {"poi_id": "poi", "source": "amap", "freshness": "online", "coordinates": [121, 31]}
    result = asyncio.run(locate(Map(), places, {key: cached for key in places}))
    assert result == {key:{**cached,"freshness":"cache"} for key in places}
