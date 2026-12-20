"""Replay a recorded real response using fake facts/routes; no live API/database calls."""
import asyncio
from copy import deepcopy
from datetime import date
import json
from pathlib import Path

import httpx
import pytest

from app.agents import autonomous
from app.agents.autonomous import generate_autonomous, proposal_issues, structural_issues
from app.integrations.providers import Bailian, TaskBudgetError, TaskModel
from app.schemas import ProposedPlan, TripInput
from test_autonomous_flow import AI, Map, proposal, trip, record, opening, resolver


def sample():
    return json.loads((Path(__file__).parent/'fixtures/initial_7281cb0b.json').read_text(encoding='utf-8'))


def test_recorded_response_enters_day_processing_without_format_regeneration(monkeypatch):
    data=sample()
    t=TripInput.model_validate(data['requirements'])
    plan=ProposedPlan.model_validate(data['response'])
    specified={p['id']:dict(p,category='自然风光',minimum_stay=30,suggested_stay=90,map_poi=p['id']) for p in data['specified_places']}
    assert structural_issues(plan,t,t.dates,specified,[]) == []
    issues=[i for d in plan.days for i in proposal_issues(d,t,specified)]
    assert len(issues) == 14 and all('activity_index' in i and 'field' in i for i in issues)
    monkeypatch.setenv('TRIPWISE_AI_REPAIR_ROUNDS','0')
    events=[]
    monkeypatch.setattr(autonomous,'emit',lambda event,**data: events.append((event,data)))
    async def resolve(item):
        place,hit=record(item.name)
        if item.id in specified:
            place.update(specified[item.id])
        return place,hit
    async def run():
        ai=AI(data['response'])
        _,report=await generate_autonomous(Map(5),ai,t,specified,[],[],resolve,lambda _: {})
        assert [purpose for purpose,_ in ai.calls] == ['initial_plan']
        processed={e['date'] for event,e in events if event=='planning.day_result'}
        assert processed == set(map(str,t.dates))
        assert report['status'] != 'valid'  # Relaxed admission is not relaxed final validation.
        assert any(i['severity']=='error' for i in report['issues'])
        assert not report['ai_failures']
    asyncio.run(run())


def test_program_sorts_and_compresses_safely_without_second_ai_call():
    p=proposal()
    p['activities'][1].update(suggested_start=720,suggested_end=765,preferred_duration_minutes=45,
        preferred_time_window={'start':720,'end':810})
    second=deepcopy(p['activities'][0]);second.update(name='另一博物馆',suggested_start=840,suggested_end=1020,preferred_duration_minutes=180)
    p['activities']=[second,p['activities'][0],p['activities'][1]]
    async def run():
        ai=AI({'days':[p]})
        days,r=await generate_autonomous(Map(5),ai,trip(),{},[],[],resolver,opening)
        assert days and r['status']=='valid' and len(ai.calls)==1
        first,last,dinner=days[0].activities
        assert first.end-first.start == 240  # Lunch is embedded, not an overlapping second activity.
        assert any(b['embedded'] and b['label']=='午餐' for b in r['meal_arrangements'])
        assert dinner.start==1020 and dinner.end==1065
        assert last.start>=first.end+15
    asyncio.run(run())


def test_recorded_full_trip_can_repair_and_pass_final_hard_constraints():
    data=sample()
    data['requirements']['choices']['cd-panda']='required'
    t=TripInput.model_validate(data['requirements'])
    specified={p['id']:dict(p,category='自然风光',minimum_stay=30,suggested_stay=90,map_poi=p['id']) for p in data['specified_places']}
    checked=[]
    class RepairAI(AI):
        async def invoke(self,purpose,prompt,payload):
            if purpose=='initial_plan':
                return await super().invoke(purpose,prompt,payload)
            self.calls.append((purpose,deepcopy(payload)))
            assert purpose=='targeted_repair'  # No full-format regeneration for time errors.
            fixed=[]
            for when in payload['dates']:
                i=t.dates.index(date.fromisoformat(when))
                first=dict(name=f'第{i+1}日自然公园甲',city='成都',activity_type='sightseeing',
                    suggested_start=540,suggested_end=720,preferred_duration_minutes=180,minimum_duration_minutes=60)
                if when=='2026-12-20':
                    first.update(name=specified['cd-panda']['name'],id='cd-panda',minimum_duration_minutes=150)
                second={**first,'id':None,'name':f'第{i+1}日自然公园乙','suggested_start':780,'suggested_end':960,'minimum_duration_minutes':60}
                meal=dict(name='午餐',activity_type='meal',suggested_start=720,suggested_end=765,
                    preferred_duration_minutes=45,minimum_duration_minutes=30,time_constraint_type='recommended',
                    preferred_time_window=dict(start=720,end=810))
                fixed.append(dict(date=when,theme='自然生态探索',main_area='同区域',activities=[first,meal,second]))
            return {'days':fixed}
    async def resolve(item):
        checked.append(item.name)
        p,h=record(item.name)
        p.update(city='成都',category='自然风光')
        if item.id in specified:
            p.update(specified[item.id])
        return p,h
    def facts(places):
        return {(str(d),key):[dict(source='https://official.test',version=1,
            facts=dict(hours={str(d.weekday()):[dict(start=540,end=1080)]},closed_dates=[],booking_required=False))]
            for d in t.dates for key in places}
    async def run():
        ai=RepairAI(data['response'])
        days,r=await generate_autonomous(Map(5),ai,t,specified,[],[],resolve,facts)
        assert days and r['status'] in {'valid','unverified'}
        assert not any(i['severity']=='error' for i in r['issues'])
        assert [d.date for d in days]==t.dates
        assert any(a.id=='cd-panda' for d in days for a in d.activities)
        assert all(540<=a.start<a.end<=1080 for d in days for a in d.activities)
        assert all(m['visit_minutes']>0 for m in r['daily_metrics'])  # pace is advisory, never forces every date to 351 minutes
        assert ai.calls[0][0]=='initial_plan' and all(p=='targeted_repair' for p,_ in ai.calls[1:])
    asyncio.run(run())


def test_schema_repair_preserves_valid_dates():
    a,b=proposal(),proposal('2027-04-04','另一博物馆')
    del b['activities'][0]['minimum_duration_minutes']
    async def run():
        ai=AI({'days':[a,b]},{'days':[proposal('2027-04-04','另一博物馆')]})
        t=TripInput(name='测试',city='杭州',first='2027-04-03',last='2027-04-04',style='relaxed')
        days,r=await generate_autonomous(Map(),ai,t,{},[],[],resolver,lambda _: {})
        assert days and len(ai.calls)==2
        assert ai.calls[1][0]=='format_repair'
        assert ai.calls[1][1]['dates']==['2027-04-04']
        assert ai.calls[1][1]['passed_days'][0]['date']=='2027-04-03'
    asyncio.run(run())


def test_local_budget_error_keeps_original_structure_failure():
    from app.integrations.providers import ProviderError
    async def run():
        ai=AI({'days':[]},TaskBudgetError('本地修复预算不足'))
        with pytest.raises(ProviderError) as failure:
            await generate_autonomous(Map(),ai,trip(),{},[],[],resolver,opening)
        assert '缺失' in str(failure.value) and '本地修复预算不足' in str(failure.value)
        assert failure.value.failures[0]['kind']=='structure'
        assert failure.value.failures[-1]['kind']=='local_budget'
    asyncio.run(run())


def test_unfixable_night_is_repaired_without_reprocessing_good_day():
    a,b=proposal(),proposal('2027-04-04','夜景文化园')
    b['activities'][0].update(suggested_start=1140,suggested_end=1260,preferred_duration_minutes=120,
        minimum_duration_minutes=60,time_constraint_type='recommended',preferred_time_window={'start':1110,'end':1320})
    b['activities'][1].update(suggested_start=1260,suggested_end=1300)
    verified=[]
    async def resolve(item):
        verified.append(item.name)
        return record(item.name)
    async def run():
        ai=AI({'days':[a,b]},{'days':[proposal('2027-04-04','白天文化园')]})
        t=TripInput(name='测试',city='杭州',first='2027-04-03',last='2027-04-04',style='relaxed')
        days,r=await generate_autonomous(Map(),ai,t,{},[],[],resolve,lambda _: {})
        assert days and len(ai.calls)==2
        assert ai.calls[1][0]=='targeted_repair' and ai.calls[1][1]['dates']==['2027-04-04']
        assert verified.count('历史博物馆')==1
        assert days[0].activities[0].start==540
    asyncio.run(run())


def test_shared_budget_accepts_former_10166_token_format_request(monkeypatch):
    monkeypatch.setenv('DASHSCOPE_API_KEY','mock')
    monkeypatch.setenv('DASHSCOPE_BASE_URL','https://dashscope.aliyuncs.com/compatible-mode/v1')
    monkeypatch.setenv('TRIPWISE_AI_TOKEN_BUDGET','65000')
    for key in ['DASHSCOPE_MAX_TASK_COST','DASHSCOPE_INPUT_PER_MILLION','DASHSCOPE_OUTPUT_PER_MILLION']:
        monkeypatch.delenv(key,raising=False)
    calls=[]
    def respond(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':'{}'}}],
                                      'usage':{'prompt_tokens':1116,'completion_tokens':6812}})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            model=TaskModel(Bailian(client))
            payload={'dates':['2026-12-'+str(d) for d in range(19,26)],'summary':'a'*4300}
            await model.invoke('initial_plan','data',payload)
            await model.invoke('format_repair','data',payload)
            assert len(calls)==2
            assert calls[1]['max_completion_tokens']==7700
            assert model.budget.tokens==2*7928
            assert model.guide_budget.tokens==0
    asyncio.run(run())


def test_budget_adapts_output_and_rejects_locally_without_remote_call(monkeypatch):
    monkeypatch.setenv('DASHSCOPE_API_KEY','mock')
    monkeypatch.setenv('DASHSCOPE_BASE_URL','https://dashscope.aliyuncs.com/compatible-mode/v1')
    monkeypatch.setenv('TRIPWISE_AI_TOKEN_BUDGET','4096')
    monkeypatch.setenv('TRIPWISE_AI_MAX_CALLS','1')
    calls=[]
    def respond(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':'{}'}}],
                                      'usage':{'prompt_tokens':100,'completion_tokens':100}})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            model=TaskModel(Bailian(client))
            await model.invoke('initial_plan','data',{'dates':['2027-04-03'],'data':'a'*4500})
            assert 800 <= calls[0]['max_completion_tokens'] < 3200
            with pytest.raises(TaskBudgetError,match='本地'):
                await model.invoke('targeted_repair','data',{'dates':['2027-04-03']})
            assert len(calls)==1 and model.budget.tokens==200
    asyncio.run(run())


def test_identity_annotation_is_checked_at_verification_not_plan_rejection():
    from app.api.trips import resolve_proposed_place
    from app.models import now
    from app.schemas import ProposedActivity
    from app.integrations.providers import ProviderError
    known=dict(id='park',name='人民公园',city='杭州',aliases=[],category='公园',map_poi='verified',
        minimum_stay=30,suggested_stay=90,details=dict(source='amap',checked_at=now().isoformat(),
        coordinates=[120,30],poi_type='风景名胜;公园',public_candidate=True))
    item=ProposedActivity.model_validate(dict(name='人民公园（茶社体验）',id='park',suggested_start=540,
        suggested_end=660,preferred_duration_minutes=120,minimum_duration_minutes=60))
    async def run():
        place,_=await resolve_proposed_place(None,trip(),item,{'park':known})
        assert place['id']=='park'
        with pytest.raises(ProviderError,match='身份冲突'):
            await resolve_proposed_place(None,trip(),item.model_copy(update={'name':'另一博物馆'}),{'park':known})
    asyncio.run(run())
