"""Targeted route/save/identity tests using fixed records and fake providers only."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from app.schemas import Activity,Day,TripInput,Edit,ProposedActivity
from app.agents.planning import route_evidence
from app.services.transport import select_route
from app.services.constraints import validate
from app.integrations.providers import Amap


def trip():return TripInput(name='测试',city='成都',first='2026-12-21',last='2026-12-21',end=1200)
def hit(key,name,kind='风景名胜',point=None):
    return dict(poi_id=key,name=name,city='成都',district='青羊区',coordinates=point or [104.04,30.66],
        address='可靠地点地址',source='amap',poi_type=kind,business={},freshness='cache')


def test_walking_cache_survives_departure_shift_and_save_policy():
    async def run():
        t=trip();a=[104.028514,30.660153];b=[104.034127,30.660792]
        cached=dict(minutes=13,source='amap',verified=True,mode='walking',buffer_minutes=10,
            request=dict(mode='transit',departure=960,origin=a,destination=b))
        class Map:
            async def route(self,*args):raise AssertionError('步行不因出发时间变化重复查询')
        ds=[Day(date=t.first,activities=[Activity(id='dufu',start=892,end=1012),Activity(id='museum',start=1035,end=1135)])]
        locations={'dufu':hit('a','杜甫草堂',point=a),'museum':hit('b','四川博物院',point=b)}
        key=f'{t.first}/dufu/museum'
        direct=await select_route(Map(),t,t.first,1012,a,b,cached)
        saved=await route_evidence(Map(),t,ds,locations,{key:cached},reuse=True)
        assert direct['minutes']==saved[key]['minutes']==13 and saved[key]['mode']=='walking'
        assert ds[0].activities[1].start-ds[0].activities[0].end==23
        calls=[]
        class LegacyMap:
            async def route(self,city,mode,*args):
                calls.append(mode);return dict(minutes=13 if mode=='walking' else 29,source='amap')
        bad={**cached,'mode':'transit','minutes':29,'request':{**cached['request'],'departure':1012}}
        restored=await select_route(LegacyMap(),t,t.first,1012,a,b,bad)
        assert restored['mode']=='walking' and restored['minutes']==13 and calls==['walking']
    asyncio.run(run())


def test_changed_transit_is_requeried_and_real_conflict_cannot_be_saved(monkeypatch):
    from app.api import trips
    async def run():
        t=trip();a=[104,30];b=[104.05,30]
        class Map:
            async def route(self,*args):return dict(minutes=29,source='amap',distance=4000,lines=[])
        old=dict(minutes=13,source='amap',verified=True,mode='transit',request=dict(mode='transit',departure=960,origin=a,destination=b))
        route=await select_route(Map(),t,t.first,1012,a,b,old)
        assert route['minutes']==29 and route['request']['departure']==1012
        ds=[Day(date=t.first,activities=[Activity(id='dufu',start=892,end=1012),Activity(id='museum',start=1035,end=1135)])]
        places={k:dict(id=k,name=n,city='成都',category='历史文化',aliases=[],minimum_stay=30,suggested_stay=90) for k,n in [('dufu','杜甫草堂'),('museum','四川博物院')]}
        report=validate(t,ds,places,{}, {f'{t.first}/dufu/museum':route},{'dufu':hit('a','杜甫草堂',point=a),'museum':hit('b','四川博物院',point=b)},provisional=True)
        assert any(i['code']=='travel' and i['severity']=='error' for i in report['issues'])
        draft=SimpleNamespace(days=[d.model_dump(mode='json') for d in ds],report={},input_revision=1,revision=1)
        original=deepcopy(draft.days)
        monkeypatch.setattr(trips,'trip_or_404',lambda *a,**kw:SimpleNamespace(id='t',input_revision=1))
        monkeypatch.setattr(trips,'versioned',lambda *a:draft)
        monkeypatch.setattr(trips,'get_input',lambda *a:t)
        monkeypatch.setattr(trips,'rate_limit',lambda *a:None)
        async def evidence(*args,**kwargs):return deepcopy(report)
        monkeypatch.setattr(trips,'evidence_report',evidence)
        db=SimpleNamespace(commit=lambda:pytest.fail('阻断错误不能写库'))
        request=SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(amap=Map())))
        with pytest.raises(HTTPException) as failure:
            await trips.save('t',Edit(input_revision=1,revision=1,days=ds),request,SimpleNamespace(id='owner'),db)
        assert failure.value.status_code==422 and draft.days==original
    asyncio.run(run())


@pytest.mark.parametrize('display,records,expected',[
    ('九眼桥夜景',[hit('bridge','九眼桥')],'bridge'),
    ('琴台路',[hit('road','琴台路','地名地址信息;交通地名;道路名'),hit('area','琴台路','地名地址信息;热点地名;热点地名')],'road'),
    ('蜀风雅韵川剧晚会',[hit('stage','蜀风雅韵','体育休闲服务;影剧院;剧场')],'stage'),
    ('交子park',[hit('park','交子公园')],'park'),
    ('春熙路·太古里',[hit('street','春熙路步行街','购物服务;特色商业街;步行街'),hit('mall','成都太古里','购物服务;商场;购物中心',point=[104.041,30.661])],'street')])
def test_standard_identity_and_contextual_categories(display,records,expected):
    class Map(Amap):
        async def search(self,*args):return records
    result=asyncio.run(Map(None).verify_proposal('成都',display,district_strict=False,allow_contextual=True))
    assert result and result['poi_id']==expected and result['coordinates']
    if display=='琴台路':
        assert asyncio.run(Map(None).verify_proposal('成都',display)) is None  # Recommendation quality stays strict.


def test_experience_name_reuses_standard_database_cache(monkeypatch):
    from app.api import trips
    from app.models import Place,now
    place=Place(id='bridge',name='九眼桥',city='成都',category='风景名胜',aliases=[],minimum_stay=30,suggested_stay=60,
        map_poi='real-bridge',details=dict(source='amap',coordinates=[104.04,30.66],address='已验证地址',poi_type='风景名胜',checked_at=now().isoformat()))
    class DB:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def scalars(self,statement):return [place]
    monkeypatch.setattr(trips,'SessionLocal',DB)
    class Map:
        async def verify_proposal(self,*args,**kwargs):raise AssertionError('可靠缓存不应重复搜索')
    item=ProposedActivity(name='九眼桥夜景',location_name='九眼桥',suggested_start=1080,suggested_end=1140,
        preferred_duration_minutes=60,minimum_duration_minutes=30)
    p,h=asyncio.run(trips.resolve_proposed_place(Map(),trip(),item,{}))
    assert p['id']=='bridge' and h['coordinates']==[104.04,30.66]


def test_locked_pending_gains_coordinates_without_changing_activity():
    from app.agents.autonomous import generate_autonomous
    from test_autonomous_flow import AI,Map
    async def run():
        t=trip();a=Activity(id='pending-bridge',start=540,end=630,locked=True,note='保留用户安排')
        base=[Day(date=t.first,activities=[a])]
        pending=dict(id=a.id,name='九眼桥夜景',city='成都',category='待核实',aliases=[],minimum_stay=30,suggested_stay=90,details={'source':'ai_proposal'})
        ai=AI({'days':[dict(date=str(t.first),theme='漫步',activities=[])]})
        async def resolve(item):return dict(id='bridge',name='九眼桥',city='成都',category='风景名胜',aliases=[],minimum_stay=30,suggested_stay=90),hit('real-bridge','九眼桥')
        ds,r=await generate_autonomous(Map(),ai,t,{},base,[t.first],resolve,lambda _: {},previous_report={'activity_places':{a.id:pending}})
        assert ds and ds[0].activities==[a] and len(ai.calls)==1
        assert r['locations'][a.id]['poi_id']=='real-bridge'
        assert r['activity_places'][a.id]['canonical_place_id']=='bridge'
    asyncio.run(run())


def test_exact_street_beats_suffix_normalization_without_guessing_between_exact_pois():
    from app.integrations.providers import ProviderError
    road=hit('road','春熙路','地名地址信息;交通地名;道路名')
    pedestrian=hit('pedestrian','春熙路步行街','地名地址信息;交通地名;道路名')
    class Map(Amap):
        async def search(self,*args):return [pedestrian,road]
    assert asyncio.run(Map(None).verify_proposal('成都','春熙路','青羊区',allow_contextual=True))['poi_id']=='road'
    class Ambiguous(Amap):
        async def search(self,*args):return [road,{**road,'poi_id':'another','coordinates':[104.2,30.7]}]
    with pytest.raises(ProviderError,match='歧义'):
        asyncio.run(Ambiguous(None).verify_proposal('成都','春熙路',allow_contextual=True))


def test_english_alias_qualifiers_and_bounded_contextual_fuzzy_identity():
    from app.integrations.providers import poi_name,name_identity_strength
    museum=hit('museum','城市历史文化艺术博物馆','科教文化服务;博物馆')
    museum['business']={'alias':'City History Museum'}
    assert name_identity_strength('CITY HISTORY MUSEUM',[],museum,'成都')==3
    assert poi_name('城市博物馆(东馆)')!=poi_name('城市博物馆(西馆)')
    assert poi_name('山地公园登山步道')!=poi_name('山地公园')
    typo='城市历史文化艺木博物馆'
    assert name_identity_strength(typo,[],museum,'成都','青羊区')==0
    museum['address']='青羊区文化路1号'
    assert name_identity_strength(typo,[],museum,'成都','青羊区')==1
    assert name_identity_strength(typo,[],museum,'成都','武侯区')==0
    assert name_identity_strength('城市历史文化艺术博物馆',[],{**museum,'name':'城市历史文化艺术博物馆北门'},'成都','青羊区')==0


def test_mixed_theater_and_dining_poi_reuses_verified_identity_cache(monkeypatch):
    from app.api import trips
    from app.models import Place,now
    kind='体育休闲服务;影剧院;剧场|餐饮服务;茶艺馆;茶艺馆'
    place=Place(id='stage',name='演艺剧场',city='成都',category=kind,aliases=[],minimum_stay=30,suggested_stay=90,
        map_poi='verified-stage',details=dict(source='amap',coordinates=[104.04,30.66],address='文化路1号',
        poi_type=kind,checked_at=now().isoformat(),quality_status='supporting'))
    class DB:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def scalars(self,statement):return [place]
    monkeypatch.setattr(trips,'SessionLocal',DB)
    class Map:
        async def verify_proposal(self,*args,**kwargs):raise AssertionError('已验证剧场不应再次搜索')
    item=ProposedActivity(name='川剧观演',location_name='演艺剧场',suggested_start=1080,suggested_end=1140,
        preferred_duration_minutes=60,minimum_duration_minutes=30)
    result,location=asyncio.run(trips.resolve_proposed_place(Map(),trip(),item,{}))
    assert result['id']=='stage' and location['poi_id']=='verified-stage' and result['_task_tourism']


@pytest.mark.parametrize('name,kind',[
    ('城市欢乐乐园','体育休闲服务;休闲场所;游乐场'),
    ('城市中心大厦','商务住宅;楼宇;商务写字楼'),
    ('市民特色餐厅','餐饮服务;中餐厅'),
])
def test_contextual_identity_does_not_reject_exact_names_by_poi_type(name,kind):
    class Map(Amap):
        async def search(self,*args):return [hit('actual',name,kind)]
    assert asyncio.run(Map(None).verify_proposal('成都',name,allow_contextual=True))['poi_id']=='actual'


def test_parenthetical_alias_matches_without_binding_station_or_wrong_branch():
    from app.integrations.providers import name_identity_strength
    museum=hit('museum','城市美术馆(文化艺术宫)','科教文化服务;博物馆')
    assert name_identity_strength('文化艺术宫',[],museum,'成都')==3
    assert name_identity_strength('文化艺术宫',[],hit('station','文化艺术宫(地铁站)','交通设施服务'),'成都')==0
    assert name_identity_strength('城市博物馆(东馆)',[],hit('west','城市博物馆(西馆)'),'成都')==0


def test_resolver_keeps_internal_observation_venue_and_uses_returned_poi(monkeypatch):
    from app.api import trips
    calls=[]
    class DB:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def scalars(self,statement):return []
    monkeypatch.setattr(trips,'SessionLocal',DB)
    monkeypatch.setattr(trips,'store_hit',lambda db,city,h:dict(id='view',name=h['name'],details={'source':'amap'}))
    class Map(Amap):
        async def search(self,city,query):
            calls.append(query)
            return [hit('building','城市金塔大厦','商务住宅;楼宇;商务写字楼'),
                    hit('observation','城市金塔大厦88层观光厅','风景名胜;旅游景点')]
    item=ProposedActivity(name='城市金塔大厦88层观光厅夜景',location_name='城市金塔大厦',district='青羊区',
        suggested_start=1080,suggested_end=1140,preferred_duration_minutes=60,minimum_duration_minutes=30)
    _,location=asyncio.run(trips.resolve_proposed_place(Map(None),trip(),item,{}))
    assert location['poi_id']=='observation' and len(calls)<=2


def test_duplicate_bridge_representations_choose_complete_poi_but_do_not_merge_different_places():
    bridge=hit('full','古城桥','风景名胜;交通地名;桥',point=[121.49006,31.242896])
    bridge.update(city='上海',district='黄浦区',address='北苏州路111号',business={'rating':'4.8'})
    second={**bridge,'poi_id':'basic','coordinates':[121.4902,31.243458],'address':'黄浦区','business':{}}
    class Map(Amap):
        async def search(self,*args):return [second,bridge]
    assert asyncio.run(Map(None).verify_proposal('上海','古城桥','黄浦区',allow_contextual=True))['poi_id']=='full'
    from app.integrations.providers import representative_poi
    assert representative_poi([bridge,{**second,'name':'古城公园'}],'上海') is None
    assert representative_poi([bridge,{**second,'poi_type':'购物服务;商铺'}],'上海') is None


def test_status_is_not_identity_and_formal_memorial_suffix_has_spatial_support():
    class Map(Amap):
        async def search(self,*args):return [hit('memorial','成都先贤故居纪念馆(暂停开放)','科教文化;纪念馆')]
    result=asyncio.run(Map(None).verify_proposal('成都','先贤故居','青羊区',allow_contextual=True))
    assert result['poi_id']=='memorial' and '暂停开放' in result['name']
    from app.integrations.providers import poi_name
    assert poi_name('城市博物馆(东馆)(临时闭馆)')==poi_name('城市博物馆(东馆)')
    assert poi_name('城市博物馆(东馆)')!=poi_name('城市博物馆(西馆)')


def test_parent_reference_requires_amap_child_evidence_and_never_borrows_another_campus():
    parent=hit('building','城市中心大厦','商务住宅;楼宇;商务写字楼')
    parent['child_names']=['城市之巅观光厅']
    class Map(Amap):
        async def search(self,*args):return [parent]
    ref=asyncio.run(Map(None).verify_proposal('成都','城市中心之巅观光厅','青羊区',allow_contextual=True,reference_name='城市中心大厦'))
    assert ref['position_reference'] and ref['venue_verified'] is False and not ref['poi_id']
    assert ref['reference_poi_id']=='building' and ref['name']=='城市中心之巅观光厅'
    parent['child_names']=[]
    assert asyncio.run(Map(None).verify_proposal('成都','城市中心之巅观光厅','青羊区',allow_contextual=True,reference_name='城市中心大厦')) is None
    parent['child_names']=['城市大学西校区']
    assert asyncio.run(Map(None).verify_proposal('成都','城市大学东校区','青羊区',allow_contextual=True,reference_name='城市中心大厦')) is None


def test_different_venues_with_parent_reference_coordinates_keep_distinct_identity():
    from app.services.identity import same_identity
    a=Activity(id='ref-a',start=540,end=600);b=Activity(id='ref-b',start=650,end=710)
    places={'ref-a':dict(name='城市大厦88层观光厅',aliases=[],map_poi=None),
            'ref-b':dict(name='城市大厦118层展厅',aliases=[],map_poi=None)}
    locations={k:dict(poi_id='',reference_poi_id='building',position_reference=True,coordinates=[121,31]) for k in places}
    assert same_identity(a,b,places,locations) is None


def test_resolver_stores_only_real_parent_and_preserves_requested_venue_identity(monkeypatch):
    from app.api import trips
    stored=[]
    parent=hit('building','城市中心大厦','商务住宅;楼宇;商务写字楼')
    parent['child_names']=['城市之巅观光厅']
    class DB:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def scalars(self,*args):return []
    monkeypatch.setattr(trips,'SessionLocal',DB)
    monkeypatch.setattr(trips,'store_hit',lambda db,city,h:stored.append(h.copy()))
    class Map(Amap):
        async def search(self,*args):return [parent]
    item=ProposedActivity(name='城市中心之巅观光厅夜景',location_name='城市中心大厦',district='青羊区',
        suggested_start=1080,suggested_end=1140,preferred_duration_minutes=60,minimum_duration_minutes=30)
    place,location=asyncio.run(trips.resolve_proposed_place(Map(None),trip(),item,{}))
    assert stored[0]['poi_id']=='building' and len(stored)==1
    assert place['map_poi'] is None and place['id'].startswith('pending-ref-')
    assert '观光厅' in place['name'] and place.get('canonical_place_id') is None
    assert location['position_reference'] and not location['poi_id'] and '_reference_parent' not in location
