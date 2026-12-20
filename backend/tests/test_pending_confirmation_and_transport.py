"""Actual POI response replay and confirmation handler tests; isolated services only."""
import asyncio
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import json
import pytest
from fastapi import HTTPException
from app.integrations.providers import Amap,ProviderError
from app.schemas import Activity,Day,Confirm
from app.services.transport import traffic_summary


def sample():return json.loads((Path(__file__).parent/'fixtures/poi_hints_and_compound.json').read_text(encoding='utf-8'))


def test_logged_museum_with_wrong_ai_district_matches_identity_but_strict_user_district_does_not():
    class Replay(Amap):
        async def search(self,city,name):return sample()['museum_hits']
    async def run():
        m=Replay(None)
        hit=await m.verify_proposal('成都','武侯祠博物馆','青羊区',district_strict=False)
        assert hit['poi_id']=='B001C07VJ2' and hit['district']=='武侯区'
        assert hit['district_discrepancy']['suggested']=='青羊区'
        assert await m.verify_proposal('成都','武侯祠博物馆','青羊区') is None
    asyncio.run(run())


def test_logged_compound_tea_experience_requires_real_parent_child_relationship():
    class Replay(Amap):
        async def search(self,city,name):
            return sample()['parent_hits'] if name=='人民公园' else sample()['compound_hits']
    async def run():
        hit=await Replay(None).verify_proposal('成都','人民公园·鹤鸣茶社','青羊区',district_strict=False)
        assert hit['name']=='鹤鸣茶社' and hit['parent_context_verified']
        assert hit['parent_poi']=='B001C7X8QA'
        class WrongParent(Replay):
            async def search(self,city,name):
                return [] if name=='人民公园' else sample()['compound_hits']
        assert await WrongParent(None).verify_proposal('成都','人民公园·鹤鸣茶社') is None
    asyncio.run(run())


def test_unknown_traffic_is_null_and_only_current_adjacent_pairs_are_summed():
    day=Day(date='2027-04-03',activities=[Activity(id='a',start=540,end=600),Activity(id='b',start=630,end=690),Activity(id='c',start=750,end=810)])
    routes={'2027-04-03/a/b':dict(minutes=20,source='amap'),'2027-04-03/a/c':dict(minutes=999,source='amap')}
    s=traffic_summary(day,routes)
    assert s['transfer_minutes'] is None and s['known_transfer_minutes']==20 and s['unknown_transfer_legs']==1
    routes['2027-04-03/b/c']=dict(minutes=35,source='ai_estimate')
    s=traffic_summary(day,routes)
    assert s['transfer_minutes']==55 and s['estimated_transfer_legs']==1


@pytest.mark.parametrize('code,severity,allowed',[
    ('location','unverified',True),('route_unknown','unverified',True),('opening_unknown','unverified',True),
    ('underfilled','warning',True),('duplicate','error',False),('overlap','error',False),('locked','error',False),('required','error',False)])
def test_real_confirmation_handler_allows_pending_but_blocks_hard_conflicts(monkeypatch,code,severity,allowed):
    from app.api import trips
    issue=dict(key='issue',code=code,severity=severity,date='2027-04-03',place_id='pending-123',message='test',evidence=None)
    report=dict(status='unverified' if allowed else 'invalid',issues=[issue],opening={},locations={},routes={},digest='0'*64)
    draft=SimpleNamespace(input_revision=1,revision=2,report=deepcopy(report),days=[{'date':'2027-04-03','activities':[
        dict(id='pending-123',kind='visit',start=540,end=660,locked=False,note='')]}],guide=None)
    trip=SimpleNamespace(id='trip',input_revision=1)
    class DB:
        committed=False
        added=[]
        def get(self,*args,**kwargs):return None
        def add(self,obj):self.added.append(obj)
        def commit(self):self.committed=True
    db=DB()
    monkeypatch.setattr(trips,'rate_limit',lambda *args:None)
    monkeypatch.setattr(trips,'trip_or_404',lambda *args,**kwargs:trip)
    monkeypatch.setattr(trips,'versioned',lambda *args,**kwargs:draft)
    monkeypatch.setattr(trips,'get_input',lambda *args:object())
    async def evidence(*args,**kwargs):return deepcopy(report)
    monkeypatch.setattr(trips,'evidence_report',evidence)
    request=SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(amap=None)))
    data=Confirm(input_revision=1,revision=2,key='confirm-test',report_digest='0'*64,acknowledge_all=True,note='了解待核实提醒')
    async def run():
        if not allowed:
            with pytest.raises(HTTPException) as e: await trips.confirm('trip',data,request,SimpleNamespace(id='owner'),db)
            assert e.value.status_code==422 and not db.committed
        else:
            result=await trips.confirm('trip',data,request,SimpleNamespace(id='owner'),db)
            assert db.committed and result['confirmed_at']
            assert result['report']['issues'][0]['severity']==severity
            assert result['report']['locations']=={} and result['report']['opening']=={}
            assert not result['report'].get('manual_opening')
            assert result['days']==draft.days
    asyncio.run(run())


def test_refresh_upgrades_pending_poi_and_prefers_amap_route_without_changing_activity_id(monkeypatch):
    from app.api import trips
    from test_autonomous_flow import record,trip,Map
    from app.schemas import ProposedActivity
    a,hit_a=record('公园甲');b,hit_b=record('公园乙')
    pending='pending-old'
    old_place={**a,'id':pending,'details':dict(source='ai_proposal',verified=False)}
    day=Day(date=trip().first,activities=[Activity(id=pending,start=540,end=660,locked=True),Activity(id=b['id'],start=720,end=840)])
    key=f'{day.date}/{pending}/{b["id"]}'
    monkeypatch.setattr(trips,'city_places',lambda *args:{b['id']:b})
    monkeypatch.setattr(trips,'opening_evidence',lambda *args:{})
    async def locate(*args,**kwargs):return {b['id']:hit_b}
    monkeypatch.setattr(trips,'locate',locate)
    async def resolve(amap,inputs,item,specified):
        assert item.name=='公园甲';return a,hit_a
    monkeypatch.setattr(trips,'resolve_proposed_place',resolve)
    db=SimpleNamespace(rollback=lambda:None)
    async def run():
        report=await trips.evidence_report(db,Map(20),trip(),[day],[day],edit=True,refresh=True,
            activity_places={pending:old_place},previous_routes={key:dict(minutes=45,source='ai_estimate',verified=False,lines=[])})
        assert report['routes'][key]['source']=='amap' and report['routes'][key]['minutes']==20
        assert report['activity_places'][pending]['canonical_place_id']==a['id']
        assert report['locations'][pending]['coordinates']==hit_a['coordinates']
        assert day.activities[0].id==pending and day.activities[0].locked
        assert not any(i['code']=='candidate' for i in report['issues'])
        assert report['daily_metrics'][0]['transfer_minutes']==20
    asyncio.run(run())
