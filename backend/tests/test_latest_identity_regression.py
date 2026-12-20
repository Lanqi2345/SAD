"""Latest 33a8d675 activity and 2b69dde8 POI/database trace replay (offline)."""
import asyncio,json
from copy import deepcopy
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from app.services.identity import duplicate_issues
from app.integrations.providers import Amap,ProviderError
from app.schemas import TripInput,Day,ProposedActivity,Activity


def sample():return json.loads((Path(__file__).parent/'fixtures/identity_scope_33a8d675.json').read_text(encoding='utf-8'))


def test_logged_people_park_prefers_matching_area_without_merging_jianyang():
    class Replay(Amap):
        async def search(self,city,name):return sample()['people_hits']
    async def run():
        hit=await Replay(None).verify_proposal('成都','人民公园','青羊区',district_strict=False)
        assert hit['poi_id']=='B001C7X8QA' and hit['district']=='青羊区'
        try:await Replay(None).verify_proposal('成都','人民公园',district_strict=False)
        except ProviderError as e:assert '歧义' in str(e)
        else:raise AssertionError('无区县信息时不能随意选择同名景点')
    asyncio.run(run())


def test_logged_database_reuses_verified_identity_before_legacy_cache(monkeypatch):
    from app.api import trips
    from app.models import now
    from test_autonomous_flow import trip
    rows=sample()['database_matches']
    for row in rows:
        if row['id']=='cd-people-park':row['details']['checked_at']=now().isoformat()
    class DB:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def scalars(self,query):return rows
    monkeypatch.setattr(trips,'SessionLocal',DB);monkeypatch.setattr(trips,'place_data',lambda p:p)
    async def run():
        for district in ('青羊区',''):
            item=ProposedActivity(name='人民公园',district=district,suggested_start=540,suggested_end=660,preferred_duration_minutes=120,minimum_duration_minutes=60)
            p,h=await trips.resolve_proposed_place(None,trip().model_copy(update={'city':'成都'}),item,{})
            assert p['id']=='cd-people-park' and h['poi_id']=='B001C7X8QA'
    asyncio.run(run())


def test_logged_cruise_duplicate_is_attributed_to_replanned_day_not_outside_day():
    f=sample();t=TripInput.model_validate(f['trip']);days=[Day.model_validate(d) for d in f['days']];base=[Day.model_validate(d) for d in f['base']]
    issues=duplicate_issues(t,days,f['places'],f['locations'],base,[date(2026,12,24)])
    issue=next(i for i in issues if i['evidence']['first_id']=='amap-a629c2eb1876d2575edbcc07469fca89')
    assert issue['date']=='2026-12-24' and issue['severity']=='error'
    assert issue['evidence']['repair_dates']==['2026-12-24']
    assert '2026-12-25' in issue['message'] and '2026-12-24' in issue['message']


def test_matching_alias_and_poi_are_checked_even_when_activity_ids_differ():
    f=sample();t=TripInput.model_validate(f['trip']);days=[Day.model_validate(d) for d in f['days']]
    key='amap-a629c2eb1876d2575edbcc07469fca89'
    index=next(i for i,a in enumerate(days[5].activities) if a.id==key)
    days[5].activities[index].id='different-local-id'
    f['places']['different-local-id']={**f['places'][key],'id':'different-local-id','name':'游船别名'}
    f['locations']['different-local-id']=deepcopy(f['locations'][key])
    issues=duplicate_issues(t,days,f['places'],f['locations'])
    assert any(i['evidence']['identity_basis']=='poi_id' for i in issues)


def test_explicit_repeat_and_locked_records_are_preserved():
    f=sample();t=TripInput.model_validate(f['trip']);days=[Day.model_validate(d) for d in f['days']]
    key='amap-a629c2eb1876d2575edbcc07469fca89'
    for d in days:
        for a in d.activities:
            if a.id==key:a.locked=True
    issues=duplicate_issues(t,days,f['places'],f['locations'],days)
    assert next(i for i in issues if i['place_id']==key)['severity']=='warning'
    assert all(a.locked for d in days for a in d.activities if a.id==key)


def test_scoped_ai_repair_replaces_duplicate_and_rechecks_final_output():
    from app.agents.autonomous import generate_autonomous
    from test_autonomous_flow import AI,Map,record
    f=sample();t=TripInput.model_validate(f['trip']);base=[Day.model_validate(d) for d in f['base']]
    current=next(d for d in f['days'] if d['date']=='2026-12-24')
    def plan(day):
        return {'date':day['date'],'theme':'公园与文化探索','main_area':'城区','activities':[
            dict(id=a['id'] if a['kind']=='visit' else None,name=f['places'][a['id']]['name'] if a['kind']=='visit' else '休息',
                activity_type='sightseeing' if a['kind']=='visit' else 'rest',suggested_start=a['start'],suggested_end=a['end'],
                preferred_duration_minutes=a['end']-a['start'],minimum_duration_minutes=30) for a in day['activities']]}
    initial=plan(current);fixed=deepcopy(initial)
    boat='amap-a629c2eb1876d2575edbcc07469fca89'
    for a in fixed['activities']:
        if a['id']==boat:a.update(id=None,name='回归测试湿地公园')
    ai=AI({'days':[initial]},{'days':[fixed]})
    async def resolve(item):
        matches=[p for p in f['places'].values() if p['name']==item.name]
        if matches:
            p=matches[0]
            return p,f['locations'].get(p['id']) or dict(name=p['name'],poi_id=p['id'],source='amap',coordinates=[104.08,30.68],poi_type='旅游景点')
        return record(item.name)
    async def run():
        days,r=await generate_autonomous(Map(5),ai,t,f['places'],base,[date(2026,12,24)],resolve,lambda _: {},previous_report={'locations':f['locations']})
        assert days and not any(i['code']=='duplicate' and i['severity']=='error' for i in r['issues'])
        assert [p for p,_ in ai.calls]==['initial_plan','targeted_repair']
        repair=ai.calls[1][1]
        assert repair['dates']==['2026-12-24']
        assert any(i['code']=='duplicate' and i['facts']['second_date']=='2026-12-25' for i in repair['conflicts'])
        assert any('visits' in d for d in repair['passed_days'])
        assert next(d for d in days if d.date==date(2026,12,25))==next(d for d in base if d.date==date(2026,12,25))
        assert sum(a.kind=='visit' for d in days if d.date==date(2026,12,24) for a in d.activities)==4
    asyncio.run(run())


def test_generation_save_and_confirm_share_duplicate_identity_policy():
    from app.services.constraints import validate
    f=sample();t=TripInput.model_validate(f['trip']);days=[Day.model_validate(d) for d in f['days']]
    signatures=[]
    for flags in ({'generation':True},{'draft':True},{}):
        report=validate(t,days,f['places'],{}, {},f['locations'],provisional=True,**flags)
        signatures.append([(i['evidence']['first_date'],i['evidence']['second_date'],i['evidence']['first_id']) for i in report['issues'] if i['code']=='duplicate'])
    assert signatures[0]==signatures[1]==signatures[2] and signatures[0]
    key='amap-a629c2eb1876d2575edbcc07469fca89'
    day=next(d for d in days if str(d.date)=='2026-12-24')
    # A replacement is added rather than silently deleting an activity.
    f['places']['replacement']={**f['places'][key],'id':'replacement','name':'回归测试文化公园','map_poi':'new-real-test-poi'}
    for a in day.activities:
        if a.id==key:a.id='replacement'
    for flags in ({'generation':True},{'draft':True},{}):
        report=validate(t,days,f['places'],{}, {},f['locations'],provisional=True,**flags)
        assert not any(i['code']=='duplicate' for i in report['issues'])


def test_unseparated_parent_child_name_requires_verified_relation():
    fixture=json.loads((Path(__file__).parent/'fixtures/poi_hints_and_compound.json').read_text(encoding='utf-8'))
    class Replay(Amap):
        async def search(self,city,name):return fixture['parent_hits'] if name=='人民公园' else fixture['compound_hits']
    async def run():
        hit=await Replay(None).verify_proposal('成都','人民公园鹤鸣茶社','青羊区',district_strict=False)
        assert hit['name']=='鹤鸣茶社' and hit['parent_context_verified']
    asyncio.run(run())


def test_different_poi_ids_with_same_alias_and_coordinates_still_detect_duplicate():
    from app.services.identity import same_identity
    a=Activity(id='a',start=540,end=660);b=Activity(id='b',start=840,end=960)
    places={'a':dict(id='a',name='老城文化公园',aliases=['文化公园'],map_poi='poi-a'),
            'b':dict(id='b',name='文化公园',aliases=[],map_poi='poi-b')}
    hits={'a':dict(poi_id='poi-a',coordinates=[104,30]),'b':dict(poi_id='poi-b',coordinates=[104.0001,30])}
    assert same_identity(a,b,places,hits)=='name_alias_coordinates'
    places['b']['name']='独立历史博物馆'
    assert same_identity(a,b,places,hits) is None
