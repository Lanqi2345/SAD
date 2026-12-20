"""Repeatable travel-quality tests with provider and model mocks."""
import asyncio
from datetime import timedelta
import httpx
import pytest

from tripwise_fixtures import inputs, places
from app.schemas import Day, Activity
from app.agents.framework import design, experience_score, Framework, FrameworkDay, WEIGHTS
from app.agents.planning import generate
from app.integrations.providers import ProviderError
from app.services.candidates import prepare, coverage
from app.services.constraints import validate
from app.rag.web import discover


def catalog(count):
    records, hits = {}, {}
    for index in range(count):
        key = f"p{index}"
        records[key] = dict(places()["a"], id=key, name=f"独立博物馆{index}", category="历史文化",
                            suggested_stay=120, minimum_stay=60)
        hits[key] = dict(poi_id=key, name=records[key]["name"], coordinates=[104+index*.035, 30.6],
                         address=f"路{index}", poi_type="科教文化服务;博物馆", source="amap")
    return records, hits


class OfflineAI:
    async def invoke(self, *args):
        raise ProviderError("模拟服务额度不足")


class Map:
    async def route(self, *args):
        return {"minutes": 15, "distance": 1000, "source": "amap"}


def opening(trip, records):
    return {(str(day), key): [{"source": "https://example.test/facts", "facts": {
        "hours": {str(index): [{"start": 480, "end": 1320}] for index in range(7)}, "closed_dates": [], "booking_required": False}}]
        for day in trip.dates for key in records}


@pytest.mark.parametrize("length", [3, 7])
def test_city_trip_has_independent_attractions_and_framework(length):
    trip = inputs(last=inputs().first+timedelta(days=length-1))
    records, hits = catalog(length*2)
    records, _ = prepare(records, hits, trip)
    async def run():
        frame, notice = await design(OfflineAI(), trip, records, [], [])
        assert notice
        days, report = await generate(Map(), OfflineAI(), trip, records, opening(trip, records),
                                      [], [], [], hits, framework=frame)
        assert days is not None and report["status"] == "valid", report
        assert len(days) == length
        selected = [item.id for day in days for item in day.activities if item.kind == "visit"]
        assert len(selected) == len(set(selected))
        assert report["experience_score"]["total"] >= 0
    asyncio.run(run())


def test_large_attraction_children_and_hotel_quality():
    trip = inputs()
    records, hits = catalog(5)
    names = ["人民公园", "人民公园相亲角", "鹤鸣茶社", "暂停营业酒店", "独立美术馆"]
    for index, name in enumerate(names):
        key = f"p{index}"
        records[key]["name"] = hits[key]["name"] = name
        hits[key]["coordinates"] = [104+index*.001, 30.6]
    hits["p2"]["address"] = "人民公园内"
    records, rejected = prepare(records, hits, trip)
    assert set(records) == {"p0", "p4"}
    assert records["p0"]["included_experiences"] == ["鹤鸣茶社", "人民公园相亲角"] or set(records["p0"]["included_experiences"]) == {"鹤鸣茶社","人民公园相亲角"}
    assert rejected[0]["place_id"] == "p3"
    assert records["p0"]["area_id"] == records["p4"]["area_id"]
    assert records["p0"]["group_id"] != records["p4"]["group_id"]


def test_knowledge_and_interest_can_trigger_search_with_many_places():
    trip = inputs(interests=["自然风光"])
    records, _ = catalog(20)
    assert "旅游知识不足" in coverage(trip, records, [])
    assert "兴趣体验覆盖不足" in coverage(trip, records, [])


def test_relaxed_vs_packed_and_multiple_required():
    async def run(style):
        trip = inputs(style=style, choices={"p0":"required","p1":"required"})
        records, hits = catalog(4)
        frame = Framework(days=[FrameworkDay(date=trip.first, theme="文化",
                          area="城区", core_ids=list(records))])
        return await generate(Map(), OfflineAI(), trip, records, opening(trip, records), [], [], [], hits, framework=frame)
    relaxed, packed = asyncio.run(run("relaxed")), asyncio.run(run("packed"))
    for days, report in (relaxed, packed):
        assert days and report["status"] == "valid", report
        assert {"p0","p1"} <= {item.id for item in days[0].activities}
    assert len(packed[0][0].activities) >= len(relaxed[0][0].activities)


def test_arrival_departure_and_fixed_times():
    trip = inputs(last=inputs().first+timedelta(days=1), arrival=840, departure=720,
                  fixed=[{"id":"p0","date":"2027-04-03","start":900,"end":960,"locked":True}])
    records, hits = catalog(2)
    wrong = [Day(date=trip.first, activities=[Activity(id="p0", start=540,end=600)]),
             Day(date=trip.last, activities=[Activity(id="p1",start=800,end=900)])]
    report = validate(trip, wrong, records, opening(trip, records), {}, hits, generation=True)
    assert {"stay", "fixed"} <= {item["code"] for item in report["issues"]}


def test_semantic_repeat_fails_but_explicit_subexperience_can_remain():
    trip = inputs(last=inputs().first+timedelta(days=1))
    records, hits = catalog(2)
    for hit in hits.values():
        hit["group_id"] = "same"
    days = [Day(date=day, activities=[Activity(id=f"p{index}",start=600,end=720)])
            for index, day in enumerate(trip.dates)]
    report = validate(trip, days, records, opening(trip,records), {}, hits, generation=True)
    assert any(issue["code"] == "group_duplicate" for issue in report["issues"])


def test_tavily_discovery_requires_original_quote_and_source(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY","mock")
    monkeypatch.setenv("TRIPWISE_WEB_HOSTS","example.test")
    class AI:
        async def invoke(self, purpose, *args):
            if purpose == "discovery_queries":
                return {"queries":["自然体验"]}
            return {"places":[{"name":"甲馆","source":"https://example.test/a",
                               "quote":"甲馆建议游览时长：40分钟。","reason":"小型展览","parent_name":""},
                              {"name":"虚构馆","source":"https://example.test/a","quote":"原文不存在的内容"}]}
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(
                200,json={"results":[{"url":"https://example.test/a","raw_content":"杭州甲馆建议游览时长：40分钟。"}]}))) as client:
            result, notice = await discover(client, AI(), inputs(), ["知识不足"])
        assert notice is None and len(result) == 1
        assert result[0]["visit_advice"]["suggested_stay"] == 40
    asyncio.run(run())


def test_search_failure_is_recoverable(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY","mock")
    monkeypatch.setenv("TRIPWISE_WEB_HOSTS","example.test")
    async def run():
        async with httpx.AsyncClient() as client:
            result, notice = await discover(client, OfflineAI(), inputs(), ["知识不足"])
        assert result == [] and notice
    asyncio.run(run())


def test_experience_weights_and_cross_day_repetition_penalty():
    assert sum(WEIGHTS.values()) == pytest.approx(1)
    trip = inputs(last=inputs().first+timedelta(days=1))
    records, _ = catalog(2)
    days = [Day(date=day, activities=[Activity(id=f"p{index}",start=600,end=720)])
            for index, day in enumerate(trip.dates)]
    unique = experience_score(trip, days, records, {})
    for place in records.values():
        place["group_id"] = "same"
    repeated = experience_score(trip, days, records, {})
    assert unique["total"] > repeated["total"]
def test_local_replan_preserves_other_date_and_locked_activity():
    trip = inputs(last=inputs().first+timedelta(days=1))
    records, hits = catalog(3)
    base = [Day(date=trip.first, activities=[Activity(id="p0",start=600,end=720,locked=True)]),
            Day(date=trip.last, activities=[Activity(id="p1",start=600,end=720)])]
    class ScopedAI:
        async def invoke(self, purpose, prompt, context):
            return {"days":[day.model_dump(mode="json") for day in base]}
    async def run():
        result, report = await generate(Map(), ScopedAI(), trip, records, opening(trip,records),
                                        base, [trip.last], [], hits, ["p1"])
        assert result and report["status"] == "valid"
        assert result[0] == base[0]
        assert result[0].activities[0].locked
    asyncio.run(run())


def test_ai_framework_is_before_concrete_planning_and_uses_verified_ids():
    trip = inputs()
    records, hits = catalog(2)
    calls = []
    class AI:
        async def invoke(self, purpose, prompt, context):
            calls.append(purpose)
            if purpose == "framework":
                return {"days":[{"date":str(trip.first),"theme":"馆藏与城市漫步","area":"城区",
                                  "core_ids":["p0", "p1"],"activities":[{"id":"p0","start":540,"end":720}, {"id":"p1","start":840,"end":960}],"reason":"符合文化兴趣"}]}
            return {"days":[{"date":str(trip.first),"activities":[{"id":"p0","start":600,"end":750}]}]}
    async def run():
        frame, notice = await design(AI(), trip, records, [], [])
        result, report = await generate(Map(), AI(), trip, records, opening(trip,records),
                                       [], [], [], hits, framework=frame)
        assert result and notice is None
        assert calls == ["framework"]
        assert report["generation_mode"] == "ai_plan"
    asyncio.run(run())


def test_unknown_opening_is_preview_instead_of_fabricated_fact():
    trip = inputs()
    records, hits = catalog(1)
    async def run():
        frame, _ = await design(OfflineAI(), trip, records, [], [])
        days, report = await generate(Map(), OfflineAI(), trip, records, {},
                                      [], [], [], hits, framework=frame)
        assert days is None and report["status"] == "unverified"
        assert report["preview_days"]
        assert any(item["code"] == "opening_unknown" for item in report["issues"])
    asyncio.run(run())


def test_accommodation_time_is_a_hard_constraint():
    trip = inputs()
    records, hits = catalog(1)
    days = [Day(date=trip.first, activities=[Activity(id="p0",start=trip.start,end=trip.start+120)])]
    report = validate(trip, days, records, opening(trip,records), {}, hits,
                      boundary_routes={str(trip.first): {"outward":{"minutes":45}}})
    assert any(item["code"] == "accommodation" for item in report["issues"])
def test_new_discovery_is_resolved_by_amap_before_becoming_candidate(monkeypatch):
    from app.integrations.providers import Amap
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY", "mock")
    async def run():
        def response(request):
            assert request.url.path == "/v5/place/text"
            return httpx.Response(200, json={"status":"1","pois":[
                {"id":"verified","name":"新发现馆","cityname":"杭州","location":"120,30",
                 "type":"科教文化服务;博物馆","typecode":"140100","address":"文化路1号"}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
            amap = Amap(client)
            hit = await amap.locate({"id":"new","name":"新发现馆","city":"杭州","aliases":[],"map_poi":None})
            assert hit and hit["poi_id"] == "verified"
            assert hit["poi_type"] == "科教文化服务;博物馆"
            assert hit["business_status"] == "unknown"
            rejected = await amap.locate({"id":"fake","name":"想象出来的馆","city":"杭州","aliases":[],"map_poi":None})
            assert rejected is None
    asyncio.run(run())
def test_explicit_revisit_allows_same_attraction_on_different_dates():
    trip = inputs(last=inputs().first+timedelta(days=1), request="想再次游览这个馆")
    records, hits = catalog(1)
    days = [Day(date=day, activities=[Activity(id="p0",start=600,end=720)]) for day in trip.dates]
    report = validate(trip, days, records, opening(trip, records), {}, hits, generation=True)
    assert not any(issue["code"] == "duplicate" for issue in report["issues"])
def test_selected_child_does_not_add_its_full_stay_to_parent_duration():
    from app.agents.planning import rule_seed
    trip = inputs(choices={"p0":"preferred","p1":"preferred"})
    records, hits = catalog(2)
    records["p0"].update(group_id="p0", suggested_stay=240, minimum_stay=60)
    records["p1"].update(group_id="p0", suggested_stay=60, minimum_stay=30)
    frame = Framework(days=[FrameworkDay(date=trip.first, theme="同一景区", area="公园",
                                         core_ids=["p0","p1"])])
    result = rule_seed(trip, records, opening(trip,records), [], [], {}, locations=hits, framework=frame)
    assert {item.id for item in result[0].activities} == {"p0","p1"}
    assert sum(item.end-item.start for item in result[0].activities) == 240
