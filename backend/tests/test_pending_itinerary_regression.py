"""Replay real task data using fake providers, never a live Amap/AI call."""
import asyncio
import json
from pathlib import Path

from app.agents.autonomous import generate_autonomous
from app.integrations.providers import Amap, ProviderError, poi_name
from app.schemas import TripInput
from test_autonomous_flow import AI, Map, activity, proposal, record


def sample():
    return json.loads((Path(__file__).parent/'fixtures/latest_poi_route_failure.json').read_text(encoding='utf-8'))


def test_recorded_famous_pois_match_parent_and_front_mountain():
    async def run():
        data=sample()
        class Replay(Amap):
            async def search(self, city, name):
                return data['poi_responses']['kuanzhai' if '宽窄' in name else 'qingcheng']
        m=Replay(None)
        assert (await m.verify_proposal('成都','宽窄巷子','青羊区'))['poi_id']=='B001C7YCM4'
        assert (await m.verify_proposal('成都','青城山前山','都江堰市'))['poi_id']=='B001C8SBIF'
        assert await m.verify_proposal('成都','宽窄巷子','简阳市') is None
        assert poi_name('青城山前山') != poi_name('青城后山')
    asyncio.run(run())


def test_recorded_seven_days_are_preserved_when_all_poi_evidence_unavailable(monkeypatch):
    monkeypatch.setenv('TRIPWISE_AI_REPAIR_ROUNDS','2')
    async def run():
        plan=sample()['plan']
        ai=AI(plan)
        m=Map()
        async def unavailable(item):
            raise ProviderError('高德请求超时')
        t=TripInput(name='回放',city='成都',first='2026-12-19',last='2026-12-25',start=540,end=1200,style='packed',interests=['自然风光'])
        days,r=await generate_autonomous(m,ai,t,{},[],[],unavailable,lambda _: {})
        assert days and len(days)==7 and r['status']=='unverified'
        assert [sum(a.kind=='visit' for a in d.activities) for d in days]==[2]*7
        assert len(ai.calls)==1 and not m.calls
        assert r['initial_proposal']==plan
        assert all(not x['verified'] and x['source']=='ai_estimate' for x in r['routes'].values())
        assert all(not x['details']['public_candidate'] for x in r['activity_places'].values())
        names=[r['activity_places'][a.id]['name'] for d in days for a in d.activities if a.kind=='visit']
        assert names==[a['name'] for d in plan['days'] for a in d['activities'] if a['activity_type']=='sightseeing']
    asyncio.run(run())


def test_split_same_attraction_skips_external_route_and_uses_unique_activity_ids():
    async def run():
        p=proposal()
        p['activities'].append({**activity(),'suggested_start':840,'suggested_end':960,'preferred_duration_minutes':120})
        ai=AI({'days':[p]}); m=Map()
        from test_autonomous_flow import trip, resolver, opening
        days,r=await generate_autonomous(m,ai,trip(),{},[],[],resolver,opening)
        assert days and not m.calls
        ids=[a.id for a in days[0].activities if a.kind=='visit']
        assert len(ids)==len(set(ids))==2
        assert list(r['routes'].values())[0]['source']=='same_poi'
        assert list(r['routes'].values())[0]['minutes']==0
        assert len(ai.calls)==1
    asyncio.run(run())


def test_close_transit_pair_tries_verified_walking_before_dropping_any_activity():
    async def run():
        from test_autonomous_flow import trip, opening
        p=proposal(); p['activities'].append({**activity('另一博物馆'),'suggested_start':840,'suggested_end':960,'preferred_duration_minutes':120})
        async def resolve(item):
            place,hit=record(item.name)
            hit['coordinates']=[120+(0 if item.name=='历史博物馆' else .003),30]
            return place,hit
        class NoTransit(Map):
            async def route(self,*args):
                self.calls.append(args)
                return dict(minutes=8,distance=300,source='amap',lines=[]) if args[1]=='walking' else None
        m=NoTransit()
        days,r=await generate_autonomous(m,AI({'days':[p]}),trip(),{},[],[],resolve,opening)
        assert days
        assert all(v['source']=='amap' and v['verified'] and v['mode']=='walking' for v in r['routes'].values())
        assert m.calls[0][1]=='walking'
    asyncio.run(run())


def test_unknown_large_transfer_keeps_feasible_original_times_without_claiming_verified_route():
    async def run():
        from test_autonomous_flow import trip, opening, resolver
        p=proposal(); p['activities'][0].update(suggested_end=660,preferred_duration_minutes=120,minimum_duration_minutes=60)
        p['activities'].insert(1,{**activity('另一博物馆'),'suggested_start':690,'suggested_end':750,
            'preferred_duration_minutes':60,'minimum_duration_minutes':45,'estimated_transfer_from_previous_minutes':700})
        class Offline(Map):
            async def route(self,*args):
                self.calls.append(args)
                raise ProviderError('高德HTTP服务错误：503')
        ai=AI({'days':[p]})
        days,r=await generate_autonomous(Offline(),ai,trip(),{},[],[],resolver,opening)
        assert days and r['status']=='unverified' and len(ai.calls)==1
        assert len([a for a in days[0].activities if a.kind=='visit'])==2
        assert all(a.end<=trip().end for a in days[0].activities)
        assert any(v['source']=='ai_estimate' and v['minutes']==700 and not v['verified'] for v in r['routes'].values())
    asyncio.run(run())


def test_seed_missing_district_preserves_configured_poi_identity(monkeypatch):
    from app.api import trips
    from app.schemas import ProposedActivity
    from test_autonomous_flow import trip
    seed=dict(id='seed',name='宽窄巷子',city='成都',category='特色街区',aliases=[],map_poi='seed-poi',
        minimum_stay=30,suggested_stay=120,details={})
    class DB:
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def scalars(self,query): return [seed]
    monkeypatch.setattr(trips,'SessionLocal',DB)
    monkeypatch.setattr(trips,'place_data',lambda p:p)
    monkeypatch.setattr(trips,'store_hit',lambda db,city,hit:seed)
    class Mapper:
        async def verify_proposal(self,city,name,district,aliases,poi_id,**kwargs):
            assert name=='宽窄巷子' and poi_id=='seed-poi' and district=='青羊区'
            return dict(name='宽窄巷子景区',poi_id=poi_id,coordinates=[104,30],poi_type='风景名胜;特色商业街',source='amap')
    async def run():
        item=ProposedActivity.model_validate(
            dict(name='宽窄巷子',district='青羊区',suggested_start=540,suggested_end=660,preferred_duration_minutes=120,minimum_duration_minutes=60))
        place,_=await trips.resolve_proposed_place(Mapper(),trip().model_copy(update={'city':'成都'}),item,{})
        assert place['id']=='seed'
    asyncio.run(run())
