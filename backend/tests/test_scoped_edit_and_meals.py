"""Local-edit and meal regressions; fake AI/Amap only, no paid API calls."""
import asyncio
from copy import deepcopy
from datetime import date

from app.agents.autonomous import generate_autonomous
from app.schemas import Activity,Day,ProposedDay,TripInput
from app.services.meals import ensure_meals,meal_breaks,effective_minutes,meal_issues
from test_autonomous_flow import AI,Map,activity,record


def facts(places):
    return {(str(d),key):[dict(source='https://official.test',version=1,
        facts=dict(hours={str(d.weekday()):[dict(start=480,end=1320)]},closed_dates=[],booking_required=False))]
        for d in (date(2027,4,3),date(2027,4,4)) for key in places}


def t():
    return TripInput(name='测试',city='杭州',first='2027-04-03',last='2027-04-04',style='balanced',end=1080)


def proposed(activities):
    return dict(date='2027-04-03',theme='公园与城市文化',main_area='城区',activities=activities)


def test_locked_180_minutes_survives_ai_wrong_identity_and_other_day_errors():
    async def run():
        park,hit=record('东湖公园');park['suggested_stay']=90
        lock=Activity(id=park['id'],start=540,end=720,locked=True,note='用户设置180分钟')
        other=Day(date='2027-04-04',activities=[Activity(id='rest-old',kind='rest',start=540,end=650),Activity(id='rest-old',kind='rest',start=600,end=700)])
        base=[Day(date='2027-04-03',activities=[lock]),other]
        ai=AI({'days':[proposed([activity('东湖公园',id=None),
            {**activity('文化博物馆'),'suggested_start':840,'suggested_end':960,'preferred_duration_minutes':120}])]})
        checked=[]
        async def resolve(item):
            assert item.name!='东湖公园'  # Lock must never be rematched.
            checked.append(item.name);return record(item.name)
        days,r=await generate_autonomous(Map(5),ai,t(),{park['id']:park},base,[t().first],resolve,facts,
            previous_report={'locations':{park['id']:hit}})
        assert days and days[1]==other and lock in days[0].activities
        assert len(ai.calls)==1 and checked==['文化博物馆']
        assert all(i['severity']!='error' for i in r['issues'])
        assert any(i.get('outside_scope') and i.get('original_severity')=='error' for i in r['issues'])
        assert ai.calls[0][1]['original'][0]['activities'][0]['end']==720
    asyncio.run(run())


def test_unlocked_current_draft_can_choose_new_places_without_changing_other_dates():
    async def run():
        old,hit=record('原公园')
        base=[Day(date='2027-04-03',activities=[Activity(id=old['id'],start=540,end=720,note='手动180分钟')]),
              Day(date='2027-04-04',activities=[Activity(id='rest-outside',kind='rest',start=540,end=600)])]
        ai=AI({'days':[proposed([activity('新博物馆')])]})
        async def resolve(item):return record(item.name)
        days,r=await generate_autonomous(Map(),ai,t(),{old['id']:old},base,[t().first],resolve,facts,
            previous_report={'locations':{old['id']:hit}})
        assert days and days[1]==base[1] and days[0]!=base[0]
        assert all(a.id!=old['id'] for a in days[0].activities)
        assert ai.calls[0][1]['original'][0]['activities'][0]['end']==720
        assert '当前修改' in ai.calls[0][1]['editing_guidance']
    asyncio.run(run())


def test_user_deleted_attraction_is_excluded_from_targeted_repair():
    async def run():
        trip=t().model_copy(update={'excluded':['已删除博物馆']})
        bad=proposed([activity('已删除博物馆')]);good=proposed([activity('新博物馆')])
        ai=AI({'days':[bad]},{'days':[good]})
        async def resolve(item):return record(item.name)
        base=[Day(date=trip.first,activities=[]),Day(date=trip.last,activities=[Activity(id='rest-other',kind='rest',start=540,end=600)])]
        days,r=await generate_autonomous(Map(),ai,trip,{},base,[trip.first],resolve,facts)
        assert days
        assert all(a.id!=record('已删除博物馆')[0]['id'] for a in days[0].activities)
        assert ai.calls[0][1]['trip']['excluded']==['已删除博物馆']
        assert ai.calls[1][1]['dates']==['2027-04-03']
        assert days[1]==base[1]
    asyncio.run(run())


def test_all_locked_preserves_records_and_reuses_verified_route():
    async def run():
        first,h1=record('东湖公园');second,h2=record('文化公园')
        a=Activity(id=first['id'],start=540,end=720,locked=True,note='180分钟')
        b=Activity(id=second['id'],start=840,end=1020,locked=True)
        base=[Day(date=t().first,activities=[a,b]),Day(date=t().last,activities=[Activity(id='rest-other',kind='rest',start=540,end=600)])]
        key=f'{t().first}/{a.id}/{b.id}'
        cache={'minutes':10,'distance':1000,'lines':[],'source':'amap','verified':True,
            'request':dict(departure=720,mode='transit',origin=h1['coordinates'],destination=h2['coordinates'])}
        async def forbidden(item):raise AssertionError('锁定地点不能重新匹配')
        amap=Map();ai=AI({'days':[proposed([])]})
        days,r=await generate_autonomous(amap,ai,t(),{a.id:first,b.id:second},base,[t().first],forbidden,facts,
            previous_report={'locations':{a.id:h1,b.id:h2},'routes':{key:cache}})
        assert days and a in days[0].activities and b in days[0].activities
        assert not amap.calls
        assert any(x.kind=='rest' and 720<=x.start<x.end<=795 for x in days[0].activities)
        # At the 18:00 day boundary dinner can be taken outside the itinerary.
        assert not any(b['label']=='晚餐' for b in meal_breaks(days[0],t()))
    asyncio.run(run())


def test_embedded_lunch_has_no_overlap_and_deducts_effective_minutes():
    p=ProposedDay.model_validate(proposed([{**activity('大型公园'),'suggested_end':900,'preferred_duration_minutes':360},
        dict(name='午餐',activity_type='meal',suggested_start=720,suggested_end=765,preferred_duration_minutes=45,minimum_duration_minutes=45)]))
    ready=ensure_meals(p,t())
    assert not any(a.activity_type=='meal' and a.name=='午餐' for a in ready.activities)
    day=Day(date=t().first,activities=[Activity(id='park',start=540,end=900,locked=True)])
    assert effective_minutes(day,day.activities[0])==315
    assert meal_breaks(day)[0]['embedded']
    assert day.activities[0].start==540 and day.activities[0].end==900


def test_late_lunch_corrected_before_scheduling_and_limited_day_has_no_dinner():
    p=ProposedDay.model_validate(proposed([dict(name='午餐',activity_type='meal',suggested_start=930,suggested_end=975,
        preferred_duration_minutes=45,minimum_duration_minutes=30)]))
    limited=t().model_copy(update={'end':960})
    ready=ensure_meals(p,limited)
    lunch=next(a for a in ready.activities if a.name=='午餐')
    assert lunch.suggested_start==720 and lunch.suggested_end==765
    assert not any(a.name=='晚餐' for a in ready.activities)


def test_locked_fragmented_meal_window_warns_without_moving_locks():
    items=[dict(name='公园甲',id='a',suggested_start=700,suggested_end=750,preferred_duration_minutes=50,minimum_duration_minutes=30),
        dict(name='公园乙',id='b',suggested_start=750,suggested_end=800,preferred_duration_minutes=50,minimum_duration_minutes=30)]
    p=ProposedDay.model_validate(proposed(items))
    ready=ensure_meals(p,t(),{'a','b'})
    assert not any(a.name=='午餐' for a in ready.activities)
    day=Day(date=t().first,activities=[Activity(id=a.id,start=a.suggested_start,end=a.suggested_end,locked=True) for a in p.activities])
    assert any(i['code']=='meal_conflict' for i in meal_issues(t(),day))
    assert [(a.start,a.end) for a in day.activities]==[(700,750),(750,800)]


def test_scoped_execute_uses_unsaved_draft_and_returns_preview_without_saving(monkeypatch):
    """Exercise actual execute_job handoff/persistence branch with an in-memory session fake."""
    from types import SimpleNamespace
    from app.api import trips
    from app.schemas import Generate
    park,hit=record('东湖公园');removed,_=record('已移除公园')
    saved=[Day(date=t().first,activities=[Activity(id=park['id'],start=540,end=630),Activity(id=removed['id'],start=700,end=760)]),
        Day(date=t().last,activities=[Activity(id='rest-old',kind='rest',start=540,end=600)])]
    edited=deepcopy(saved);edited[0].activities=[Activity(id=park['id'],start=540,end=720,locked=True,note='手动修改')]
    draft=SimpleNamespace(days=[d.model_dump(mode='json') for d in saved],report={},revision=2)
    task=SimpleNamespace(status='queued',result={},id='job')
    trip=SimpleNamespace(preferences={},input_revision=1)
    class DB:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def get(self,model,key):return task
        def scalar(self,query):return task
    class Sessions:
        def begin(self):return DB()
    monkeypatch.setattr(trips,'SessionLocal',Sessions())
    monkeypatch.setattr(trips,'trip_or_404',lambda *a,**kw:trip)
    monkeypatch.setattr(trips,'versioned',lambda *a:draft)
    monkeypatch.setattr(trips,'get_input',lambda *a:t())
    monkeypatch.setattr(trips,'city_places',lambda db,city,keys:{k:p for k,p in [(park['id'],park),(removed['id'],removed)] if k in keys})
    monkeypatch.setattr(trips,'TaskModel',lambda ai:ai)
    monkeypatch.setattr(trips,'TaskAmap',lambda amap:amap)
    monkeypatch.setattr(trips,'save_draft',lambda *a:(_ for _ in ()).throw(AssertionError('不能自动保存当天重排')))
    seen={}
    async def generate(amap,model,inputs,specified,base,scope,*args,**kwargs):
        seen.update(inputs=inputs,base=base)
        return base,dict(status='valid',daily_metrics=[])
    monkeypatch.setattr(trips,'generate_autonomous',generate)
    app=SimpleNamespace(state=SimpleNamespace(ai=object(),amap=object()))
    data=Generate(input_revision=1,revision=2,scope=[t().first],draft_days=edited,excluded_place_ids=[removed['id']])
    asyncio.run(trips.execute_job(app,'owner','trip','job',data,False))
    assert seen['base']==edited and seen['base'][0].activities[0].end==720
    assert '已移除公园' in seen['inputs'].excluded
    assert task.status=='preview' and task.result['preview']['scope']==['2027-04-03']
    assert draft.days==[d.model_dump(mode='json') for d in saved]


def test_manual_longer_than_recommendation_is_valid_without_a_maximum():
    from app.services.constraints import validate
    park,hit=record('东湖公园');park['suggested_stay']=90
    trip=t().model_copy(update={'last':t().first})
    lock=Activity(id=park['id'],start=540,end=720,locked=True)
    day=Day(date=trip.first,activities=[lock])
    report=validate(trip,[day],{park['id']:park},facts({park['id']:park}),{}, {park['id']:hit},[day],draft=True,provisional=True)
    assert not any(i['severity']=='error' for i in report['issues'])
    assert lock.end-lock.start==180>park['suggested_stay']


def test_saved_deletion_persists_until_user_adds_the_place_back():
    from app.services.trips import manual_removals
    before=[Day(date=t().first,activities=[Activity(id='park',start=540,end=720)])]
    after=[Day(date=t().first,activities=[])]
    exclusions=manual_removals(before,after)
    assert exclusions=={'2027-04-03':['park']}
    assert manual_removals(after,after,exclusions)==exclusions
    assert manual_removals(after,before,exclusions)=={}


def test_edit_cache_reuses_identity_and_only_queries_changed_route_departure():
    from app.agents.planning import locate,route_evidence
    async def run():
        a,hit_a=record('公园甲');b,hit_b=record('公园乙')
        places={a['id']:a,b['id']:b};locations={a['id']:hit_a,b['id']:hit_b}
        class CachedMap(Map):
            async def locate(self,place):raise AssertionError('已验证身份不应重新定位')
        amap=CachedMap()
        assert len(await locate(amap,places,locations,reuse=True))==2
        day=Day(date=t().first,activities=[Activity(id=a['id'],start=540,end=660),Activity(id=b['id'],start=720,end=840)])
        key=f'{t().first}/{a["id"]}/{b["id"]}'
        cached={key:dict(minutes=10,source='amap',verified=True,
            request=dict(mode='transit',departure=660,origin=hit_a['coordinates'],destination=hit_b['coordinates']))}
        assert (await route_evidence(amap,t(),[day],locations,cached,reuse=True))[key]['minutes']==10
        assert not amap.calls
        day.activities[0].end=670
        await route_evidence(amap,t(),[day],locations,cached,reuse=True)
        assert len(amap.calls)==1 and amap.calls[0][3]==670
    asyncio.run(run())
