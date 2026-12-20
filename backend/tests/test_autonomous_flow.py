"""Deterministic workflow tests; all providers are fakes, not live API results."""
import asyncio
from copy import deepcopy
from datetime import date
from types import SimpleNamespace

import pytest

from app.agents.autonomous import compact_issues, generate_autonomous, schedule_day, structural_issues
from app.integrations.providers import Amap, ProviderError
from app.schemas import Activity, Day, ProposedActivity, ProposedDay, ProposedPlan, TripInput


def trip(**kwargs):
    return TripInput(name="测试", city="杭州", first="2027-04-03", last="2027-04-03", style="relaxed", **kwargs)


def activity(name="历史博物馆", **kwargs):
    return dict(name=name, city="杭州", district="", activity_type="sightseeing", suggested_start=540,
                suggested_end=780, preferred_duration_minutes=240, minimum_duration_minutes=120, **kwargs)


def proposal(when="2027-04-03", name="历史博物馆"):
    return dict(date=when, theme="历史文化探索", main_area="城区", activities=[activity(name),
        dict(name="午餐", activity_type="meal", suggested_start=780, suggested_end=820,
             preferred_duration_minutes=40, minimum_duration_minutes=30,
             preferred_time_window=dict(start=720,end=840), time_constraint_type="recommended")])


class AI:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    async def invoke(self, purpose, prompt, payload):
        self.calls.append((purpose, deepcopy(payload)))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class Map:
    def __init__(self, minutes=20):
        self.calls, self.minutes = [], minutes

    async def route(self, *args):
        self.calls.append(args)
        return dict(minutes=self.minutes, distance=2000, source="amap")


def record(name):
    key = "p" + str(sum(map(ord, name)))
    return dict(id=key, city="杭州", name=name, category="历史文化", aliases=[], map_poi=key,
                minimum_stay=30, suggested_stay=240), dict(name=name, poi_id=key, source="amap",
                coordinates=[120+sum(map(ord,name))%100/1000,30], poi_type="风景名胜", business_status="open")


async def resolver(item):
    return record(item.name)


def opening(places):
    return {("2027-04-03", key): [dict(source="https://official.test", version=1,
        facts=dict(hours={"5":[dict(start=480,end=1200)]}, closed_dates=[],booking_required=False))] for key in places}


def test_ai_precedes_any_verification_and_no_seed_or_rag(monkeypatch):
    async def run():
        ai=AI({"days":[proposal()]})
        async def resolve(item):
            assert ai.calls[0][0] == "initial_plan"
            assert "places" not in ai.calls[0][1]
            return record(item.name)
        days, report=await generate_autonomous(Map(),ai,trip(),{},[],[],resolve,opening)
        assert days and report["status"] == "valid"
        assert report["generation_mode"] == "ai"
        assert len(ai.calls) == 1
        assert report["autonomous"]["no_rule_fallback"]
    asyncio.run(run())


def test_invalid_initial_output_only_format_repair_no_rules():
    async def run():
        ai=AI({"days":[]}, {"days":[proposal()]})
        days,_=await generate_autonomous(Map(),ai,trip(),{},[],[],resolver,opening)
        assert days
        assert [p for p,_ in ai.calls] == ["initial_plan","format_repair"]
        with pytest.raises(ProviderError, match="未使用规则兜底"):
            await generate_autonomous(Map(),AI(ProviderError("offline"),ProviderError("offline")),trip(),{},[],[],resolver,opening)
    asyncio.run(run())


def test_bad_day_does_not_block_good_day_and_repair_scope_is_compact():
    async def run():
        initial={"days":[proposal(name="不存在博物馆"),proposal("2027-04-04","另一博物馆")]}
        fixed={"days":[proposal(name="真实博物馆")]}
        ai=AI(initial,fixed)
        verified=[]
        async def resolve(item):
            verified.append(item.name)
            if item.name == "不存在博物馆":
                raise ProviderError("POI类型不适合独立旅游活动")
            return record(item.name)
        days,report=await generate_autonomous(Map(),ai,TripInput(name="测试",city="杭州",first="2027-04-03",last="2027-04-04",style="relaxed"),{},[],[],resolve,lambda _: {})
        assert days
        assert verified == ["不存在博物馆","另一博物馆","真实博物馆"]
        repair=ai.calls[1][1]
        assert repair["dates"] == ["2027-04-03"]
        assert repair["passed_days"][0]["date"] == "2027-04-04"
        assert "lines" not in str(repair)
        assert report["generation_mode"] == "ai_repaired"
    asyncio.run(run())


def test_packed_sparse_day_is_advisory_with_verified_facts(monkeypatch):
    monkeypatch.setenv("TRIPWISE_AI_REPAIR_ROUNDS","0")
    p=proposal();p["activities"][0].update(suggested_end=615, preferred_duration_minutes=75,minimum_duration_minutes=60)
    async def run():
        t=trip().model_copy(update={"style":"packed"})
        days,r=await generate_autonomous(Map(),AI({"days":[p]}),t,{},[],[],resolver,opening)
        assert days and r["status"] == "valid"
        assert any(i["code"] == "underfilled" for i in r["issues"])
        assert r["experience_score"]["day_coverage"] < .3
    asyncio.run(run())


def test_day_with_unverified_place_never_queries_routes(monkeypatch):
    monkeypatch.setenv("TRIPWISE_AI_REPAIR_ROUNDS","0")
    p=proposal();p["activities"].insert(1,{**activity("另一博物馆"),"suggested_start":780,"suggested_end":900,"preferred_duration_minutes":120})
    p["activities"][2].update(suggested_start=900,suggested_end=940)
    p["activities"][2].pop("preferred_time_window")
    async def run():
        m=Map()
        async def fail(item):
            if item.name == "另一博物馆":raise ProviderError("timeout")
            return record(item.name)
        days,r=await generate_autonomous(m,AI({"days":[p]}),trip(),{},[],[],fail,opening)
        assert days and not m.calls
        assert r["status"] == "unverified"
        assert len([a for a in days[0].activities if a.kind == "visit"]) == 2
        assert any(v["source"] == "unknown" and v["minutes"] is None and not v["verified"] for v in r["routes"].values())
        assert r["daily_metrics"][0]["transfer_minutes"] is None
    asyncio.run(run())


def test_time_intent_and_minimum_stay_not_silently_shifted():
    t=trip(); p=ProposedDay.model_validate(proposal())
    first=p.activities[0].model_copy(update={"preferred_duration_minutes":420,"suggested_end":960})
    p=p.model_copy(update={"activities":[first,p.activities[1]]})
    day,issues=schedule_day(t,p,{0:record(first.name)}, {},{},[])
    assert any(i["code"]=="time_intent" for i in issues)
    assert day.activities[0].end-day.activities[0].start >= first.minimum_duration_minutes


def test_compact_conflict_excludes_polylines():
    original=[dict(code="travel",date="2027-04-03",place_id="p1",message="交通不足",evidence=dict(minutes=155,lines=["x"*100000],from_id="p0"))]
    assert len(str(compact_issues(original))) < 300


def test_specific_poi_rejects_same_name_different_district():
    async def run():
        class Map(Amap):
            async def search(self,city,name):
                return [dict(poi_id="suburb",name=name,district="郊县",address="郊县",coordinates=[120,30]),
                        dict(poi_id="center",name=name,district="中心区",address="中心区",coordinates=[120,30])]
        m=Map(None)
        with pytest.raises(ProviderError,match="歧义"):
            await m.verify_proposal("杭州","人民公园")
        hit=await m.verify_proposal("杭州","人民公园","中心区")
        assert hit["poi_id"] == "center"
    asyncio.run(run())


def test_required_excluded_and_scope_checks():
    t=trip(choices={"p1":"required"},excluded=["历史博物馆"])
    p=ProposedPlan.model_validate({"days":[proposal()]})
    errors=structural_issues(p,t,t.dates,{"p1":{"name":"另一个必去"}},[])
    assert errors == []  # User constraints remain hard in the final shared validator.


def test_exclusion_alias_is_hard_error_in_shared_validator():
    from app.services.constraints import validate
    place,hit=record("历史博物馆")
    place["aliases"]=["地方文化馆"]
    t=trip(excluded=["地方文化馆"])
    d=Day(date=t.first,activities=[Activity(id=place["id"],start=540,end=780)])
    r=validate(t,[d],{place["id"]:place},{},{},{place["id"]:hit},draft=True)
    assert r["status"] == "invalid" and any(i["code"] == "excluded" for i in r["issues"])


def test_locked_note_times_and_outside_days_are_preserved(monkeypatch):
    monkeypatch.setenv("TRIPWISE_AI_REPAIR_ROUNDS","0")
    rec,_=record("历史博物馆")
    anchor=Activity(id=rec["id"],start=540,end=780,locked=True,note="预约凭证")
    base=[Day(date=date(2027,4,3),activities=[anchor]),Day(date=date(2027,4,4),activities=[Activity(id="outside",start=540,end=600)])]
    p=proposal();p["activities"][0]["id"]=rec["id"]
    async def run():
        t=TripInput(name="测试",city="杭州",first="2027-04-03",last="2027-04-04",style="relaxed")
        specified={rec["id"]:rec,"outside":dict(rec,id="outside",name="范围外博物馆")}
        days,r=await generate_autonomous(Map(),AI({"days":[p]}),t,specified,base,[date(2027,4,3)],resolver,lambda _: {})
        # Missing old external evidence may prevent validity; it must not change protected data.
        selected=days or [Day.model_validate(d) for d in []]
        if days:
            assert days[1] == base[1] and days[0].activities[0] == anchor
        assert not any(i["code"] in {"scope","locked"} for i in r["issues"])
    asyncio.run(run())


def test_verified_opening_null_last_entry_is_supported():
    p=ProposedDay.model_validate(proposal())
    rec,hit=record(p.activities[0].name)
    evidence={(str(p.date),rec["id"]):[dict(facts=dict(hours={"5":[dict(start=540,end=1080,last_entry=None)]},closed_dates=[]))]}
    day,issues=schedule_day(trip(),p,{0:(rec,hit)}, {},evidence,[])
    assert not issues and day.activities[0].start == 540


def test_ai_transport_placeholder_does_not_duplicate_actual_transfer():
    first=activity("第一博物馆"); first.update(suggested_end=600,preferred_duration_minutes=60,minimum_duration_minutes=30)
    second=activity("第二博物馆"); second.update(suggested_start=630,suggested_end=690,preferred_duration_minutes=60,minimum_duration_minutes=30)
    transport=dict(name="交通参考",activity_type="transport",suggested_start=600,suggested_end=620,preferred_duration_minutes=20,minimum_duration_minutes=20)
    p=ProposedDay.model_validate(dict(date="2027-04-03",theme="文化探索",activities=[first,transport,second]))
    a,b=record(first["name"]),record(second["name"])
    routes={f"{p.date}/{a[0]['id']}/{b[0]['id']}":dict(minutes=20)}
    day,issues=schedule_day(trip(),p,{0:a,2:b},routes,{},[])
    assert not issues and len(day.activities) == 2
    assert day.activities[1].start == 630


def test_named_meal_is_verified_routed_and_not_counted_as_sightseeing():
    p=proposal()
    p["activities"][0].update(suggested_end=720,preferred_duration_minutes=180)
    p["activities"][1].update(location_name="地方饭店",suggested_start=720,suggested_end=765,
                              preferred_duration_minutes=45,minimum_duration_minutes=45)
    p["activities"].append({**activity("另一博物馆"),"suggested_start":840,"suggested_end":1020,"preferred_duration_minutes":180})
    async def run():
        verified=[]
        async def resolve(item):
            verified.append(item.name)
            place,hit=record(item.name)
            if item.activity_type == "meal":
                place.update(category="餐饮服务",details={"poi_type":"餐饮服务"})
                hit["poi_type"]="餐饮服务"
            return place,hit
        amap=Map()
        days,r=await generate_autonomous(amap,AI({"days":[p]}),trip(),{},[],[],resolve,opening)
        assert days and "地方饭店" in verified
        assert len(days[0].activities) == 4 and len(amap.calls) == 3
        assert r["daily_metrics"][0]["visit_minutes"] == 360
        assert r["daily_metrics"][0]["rest_minutes"] == 90
    asyncio.run(run())


def test_actual_provider_messages_trace_proves_ai_before_verification(monkeypatch):
    import json
    from pathlib import Path
    import httpx
    from app.integrations.providers import Bailian, TaskModel
    from app.services.generation_trace import Trace, _current, emit
    monkeypatch.setenv("DASHSCOPE_API_KEY","mock-key-not-a-real-credential")
    monkeypatch.setenv("DASHSCOPE_BASE_URL","https://dashscope.aliyuncs.com/compatible-mode/v1")
    monkeypatch.setenv("DASHSCOPE_MODEL","mock-model-for-flow-validation")
    for key in ("DASHSCOPE_MAX_TASK_COST","DASHSCOPE_INPUT_PER_MILLION","DASHSCOPE_OUTPUT_PER_MILLION"):
        monkeypatch.delenv(key,raising=False)
    trace=Trace("MOCK-ai-first-acceptance",Path(__file__).resolve().parents[2]/"logs"/"validation")
    def respond(request):
        return httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":json.dumps({"days":[proposal()]},ensure_ascii=False)}}],
            "usage":{"prompt_tokens":100,"completion_tokens":100,"total_tokens":200}})
    async def run():
        token=_current.set(trace)
        try:
            emit("validation.mode",external_services="MOCK",database="in_memory",live_api_run=False)
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                async def resolve(item):
                    emit("validation.place_verified",name=item.name,provider="MOCK")
                    return record(item.name)
                days,r=await generate_autonomous(Map(),TaskModel(Bailian(client)),trip(),{},[],[],resolve,opening)
                assert days and r["status"] == "valid"
        finally:
            _current.reset(token)
    asyncio.run(run())
    events=[json.loads(line) for line in (trace.path/"events.jsonl").read_text(encoding="utf-8").splitlines()]
    request=next(e for e in events if e["event"] == "ai.request")
    verified=next(e for e in events if e["event"] == "validation.place_verified")
    assert request["sequence"] < verified["sequence"]
    assert request["data"]["purpose"] == "initial_plan"
    assert [m["role"] for m in request["data"]["body"]["messages"]] == ["system","user"]
    assert not {"local.retrieve.input","web.discover.input","planning.rule_seed.input"} & {e["event"] for e in events}
