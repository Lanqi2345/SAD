"""Only the simplified form, request intent and recorded long-transfer scenario; offline."""
import asyncio
from copy import deepcopy
from app.agents.autonomous import generate_autonomous
from app.schemas import TripInput
from app.services.recommendations import preference_topics, keywords
from test_autonomous_flow import AI, activity, record


def test_removed_fields_do_not_affect_submission_or_daily_windows():
    t=TripInput(name='成都旅行',city='成都',first='2026-12-20',last='2026-12-21',start=540,end=1200,
        arrival=1190,departure=545,accommodation='旧酒店',travelers=8,budget=50,style='deep')
    assert all(t.window(d)==(540,1200) for d in t.dates)
    assert t.style=='balanced' and t.accommodation==''
    from app.services.constraints import classify_report
    check=classify_report({'issues':[dict(code='overlap',date='2026-12-20',place_id='p',severity='error'),
        dict(code='overlap',date='2026-12-20',place_id='p',severity='warning')]})
    assert check['status']=='invalid' and len(check['issues'])==1
    assert not {'arrival','departure','accommodation','travelers','budget'} & t.model_dump().keys()


def test_place_requests_are_separate_from_negative_and_pace_preferences():
    topics=preference_topics(['自然风光'],'逛大学，想看古建筑，想看日落，想少走路，不想去商业街')
    assert '大学' in keywords('逛大学') and '历史建筑' in keywords('想看古建筑')
    assert '观景台' in keywords('想看日落')
    assert not any('少走路' in t or '不想去' in t for t in topics)


def test_222_minute_transfer_uses_actual_schedule_then_minimal_optional_omission(monkeypatch):
    monkeypatch.setenv('TRIPWISE_AI_REPAIR_ROUNDS','1')
    names=['熊猫基地','宽窄巷子','人民公园','街子古镇']
    points=[[104.138,30.740],[104.053,30.663],[104.057,30.656],[103.550,30.813]]
    places={};hits={}
    for name,point in zip(names,points):
        p,h=record(name);p['city']='成都';h['coordinates']=point
        places[name]=p;hits[name]=h
    p=dict(date='2026-12-20',theme='城市与古镇',activities=[
        {**activity(names[0]),'city':'成都','suggested_start':540,'suggested_end':690,'preferred_duration_minutes':150,'minimum_duration_minutes':120},
        {**activity(names[1]),'city':'成都','suggested_start':810,'suggested_end':900,'preferred_duration_minutes':90,'minimum_duration_minutes':60},
        {**activity(names[2]),'city':'成都','suggested_start':920,'suggested_end':980,'preferred_duration_minutes':60,'minimum_duration_minutes':45},
        {**activity(names[3]),'city':'成都','suggested_start':1020,'suggested_end':1200,'preferred_duration_minutes':180,'minimum_duration_minutes':120,'estimated_transfer_from_previous_minutes':90}])
    ai=AI({'days':[p]},{'days':[deepcopy(p)]})
    class Map:
        async def route(self,city,mode,when,departure,origin,destination):
            minutes=222 if destination==points[-1] or origin==points[-1] else 96 if origin==points[0] else 16
            return dict(minutes=minutes,distance=70000 if minutes==222 else 1000,source='amap')
    async def resolve(item):return places[item.name],hits[item.name]
    async def run():
        t=TripInput(name='测试',city='成都',first=p['date'],last=p['date'],start=540,end=1200,style='packed',
            choices={v['id']:'preferred' for v in places.values()})
        ds,r=await generate_autonomous(Map(),ai,t,{},[],[],resolve,lambda _: {})
        assert ds and all(i['severity']!='error' for i in r['issues'])
        assert len(ai.calls)==2 and ai.calls[1][0]=='targeted_repair'
        ctx=ai.calls[1][1]
        assert ctx['actual_schedule'] and ctx['capacity'][0]['overrun_minutes']>0
        assert any(v['minutes']==222 for v in ctx['verified_routes'].values())
        assert len(r['adjustments'])==1 and r['adjustments'][0]['place_id']==places[names[-1]]['id']
        assert {a.id for a in ds[0].activities if a.kind=='visit'}=={places[n]['id'] for n in names[:-1]}
        assert all(540<=a.start<a.end<=1200 for a in ds[0].activities)
        assert r['accommodation_routes']=={} and not any(i['code']=='accommodation' for i in r['issues'])
    asyncio.run(run())
