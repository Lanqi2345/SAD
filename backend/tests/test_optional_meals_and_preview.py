"""Focused optional-meal and unsaved-preview regressions, no live services."""
import asyncio
from types import SimpleNamespace
import pytest
from app.schemas import Activity,Day,Generate,ProposedDay,TripInput
from app.services.meals import ensure_meals,meal_breaks,meal_issues
from app.agents.autonomous import generate_autonomous,schedule_day
from test_autonomous_flow import AI,Map,activity,record,opening


def test_meal_windows_are_relative_to_daily_bounds():
    cases=[(540,900,{'午餐'}),(570,900,{'午餐'}),(510,990,{'午餐'}),
           (540,1080,{'午餐'}),(540,1260,{'午餐','晚餐'}),(840,960,set()),
           (840,1260,{'晚餐'}),(750,990,set()),(480,690,set())]
    for start,end,expected in cases:
        t=TripInput(name='测试',city='杭州',first='2027-04-03',last='2027-04-03',start=start,end=end)
        p=ProposedDay(date=t.first,theme='游览',activities=[{**activity('大型公园'),
            'suggested_start':start,'suggested_end':end,'preferred_duration_minutes':end-start}])
        ready=ensure_meals(p,t)
        day=Day(date=t.first,activities=[Activity(id='park',start=start,end=end)])
        assert {b['label'] for b in meal_breaks(day,t)}==expected
        assert not meal_issues(t,day)
        assert not any(a.name=='晚餐' for a in ready.activities) if '晚餐' not in expected else True


def test_locked_bund_at_daily_end_has_no_dinner_warning_or_ai_repair():
    async def run():
        t=TripInput(name='测试',city='杭州',first='2027-04-03',last='2027-04-03',end=1080)
        bund,hit=record('外滩')
        locked=Activity(id=bund['id'],start=1050,end=1074,locked=True)
        base=[Day(date=t.first,activities=[locked])]
        ai=AI({'days':[dict(date=str(t.first),theme='城市漫步',activities=[
            {**activity('历史公园'),'suggested_end':660,'preferred_duration_minutes':120},
            {**activity('外滩'),'suggested_start':1050,'suggested_end':1074,'preferred_duration_minutes':24,'minimum_duration_minutes':1}])]})
        async def resolve(item):
            assert item.name!='外滩'
            return record(item.name)
        ds,r=await generate_autonomous(Map(),ai,t,{bund['id']:bund},base,[t.first],resolve,opening,
            previous_report={'locations':{bund['id']:hit}})
        assert ds and locked in ds[0].activities and len(ai.calls)==1
        assert not any('晚餐' in i['message'] and i['code'] in {'meal_missing','meal_conflict'} for i in r['issues'])
        assert not any(b['label']=='晚餐' for b in r['meal_arrangements'])
    asyncio.run(run())


def test_user_meal_keeps_full_duration_and_time_bounds_remain_hard():
    t=TripInput(name='测试',city='杭州',first='2027-04-03',last='2027-04-03',end=1080)
    dinner=Activity(id='rest-personal-dinner',kind='rest',start=1020,end=1070,note='晚餐')
    p=ProposedDay(date=t.first,theme='休闲',activities=[dict(id=dinner.id,name='晚餐',activity_type='meal',
        suggested_start=1020,suggested_end=1070,preferred_duration_minutes=50,minimum_duration_minutes=45)])
    ready=ensure_meals(p,t,{dinner.id})
    ds,issues=schedule_day(t,ready,{}, {},{},[Day(date=t.first,activities=[dinner])])
    assert ds.activities==[dinner] and not any(i['severity']=='error' for i in issues)
    _,issues=schedule_day(t.model_copy(update={'end':1050}),ready,{}, {},{},[Day(date=t.first,activities=[dinner])])
    assert any(i['severity']=='error' for i in issues)


def test_unsaved_preview_can_queue_single_day_replan_without_persisting(monkeypatch):
    from app.api import trips
    from fastapi import HTTPException
    trip=SimpleNamespace(id='trip',input_revision=1)
    inputs=TripInput(name='测试',city='杭州',first='2027-04-03',last='2027-04-04')
    original=[Day(date=d,activities=[Activity(id='park-'+str(i),start=540,end=600)]) for i,d in enumerate(inputs.dates)]
    preview=SimpleNamespace(trip_id='trip',status='preview',revision=0,input_revision=1,
        result={'preview':{'days':[d.model_dump(mode='json') for d in original]}})
    edited=[d.model_copy(deep=True) for d in original];edited[0].activities[0].end=700;edited[0].activities[0].locked=True
    class DB:
        def get(self,*args):return preview
        def scalars(self,*args):return []
        def add(self,job):job.id='new-task'
        def commit(self):pass
    monkeypatch.setattr(trips,'trip_or_404',lambda *a,**kw:trip)
    monkeypatch.setattr(trips,'versioned',lambda *a:None)
    monkeypatch.setattr(trips,'get_input',lambda *a:inputs)
    monkeypatch.setattr(trips,'rate_limit',lambda *a:None)
    seen=[]
    async def run_job(*args):seen.append(args[-2])
    monkeypatch.setattr(trips,'run_job',run_job)
    async def run():
        request=SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(tasks=set())))
        data=Generate(input_revision=1,revision=0,scope=[inputs.first],draft_days=edited,preview_job_id='old-preview')
        result=await trips.queue_job(request,DB(),'owner','trip',data,False)
        await asyncio.gather(*request.app.state.tasks)
        assert result['id']=='new-task' and seen[0].draft_days==edited
        assert seen[0].draft_days[0].activities[0].locked
        assert original[0].activities[0].end==600 and edited[1]==original[1]
        edited[1].activities[0].end=800
        with pytest.raises(HTTPException) as failure:
            await trips.queue_job(request,DB(),'owner','trip',data.model_copy(update={'draft_days':edited}),False)
        assert failure.value.status_code==422
    asyncio.run(run())
