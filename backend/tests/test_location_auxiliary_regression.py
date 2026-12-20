"""Recorded POI and edited-day regressions. No database or external API access."""
import asyncio
import json
from copy import deepcopy
from pathlib import Path

from app.agents.autonomous import generate_autonomous, schedule_day
from app.integrations.providers import Amap, ProviderError
from app.schemas import Activity, Day, ProposedActivity, ProposedDay, TripInput
from app.services.meals import ensure_meals, effective_minutes, meal_breaks
from test_autonomous_flow import AI, Map


def fixture():
    return json.loads((Path(__file__).parent/'fixtures/location_auxiliary_regression.json').read_text(encoding='utf-8'))


def test_recorded_specific_square_beats_same_name_business_area_and_save_lookup_agrees():
    raw=fixture()['same_name_area_pois'];city=raw[0]['cityname'].removesuffix('市')
    class Replay(Amap):
        async def search(self,city,keyword):
            return self.city_hits({'pois':deepcopy(raw)},'cache',city)
    async def run():
        amap=Replay(None)
        direct=await amap.verify_proposal(city,raw[0]['name'],raw[0]['adname'],allow_contextual=True,activity_intent='城市广场参观')
        saved=await amap.locate(dict(id='saved',name=raw[0]['name'],city=city,aliases=[],map_poi=None,details={'district':raw[0]['adname']}))
        assert direct['poi_id']==saved['poi_id']==raw[0]['id']
        assert direct['coordinates']!=amap.city_hits({'pois':[raw[1]]},'cache',city)[0]['coordinates']
    asyncio.run(run())


def test_recorded_locked_visit_and_unlocked_lunch_are_coordinated_without_ai_repair():
    async def run():
        original=Day.model_validate(fixture()['edited_day']);before=original.model_copy(deep=True)
        locked=original.activities[0];campus=original.activities[2]
        t=TripInput(name='回归',city='成都',first='2026-12-20',last=original.date,end=1200,style='packed')
        other=Day(date=t.first,activities=[Activity(id='rest-other',kind='rest',start=540,end=600)])
        base=[other,original]
        places={};locations={}
        for a,name,point in [(locked,'熊猫基地',[104.14,30.73]),(campus,'校园参观',[104.09,30.67])]:
            places[a.id]=dict(id=a.id,name=name,city=t.city,category='历史文化',aliases=[],map_poi=a.id,minimum_stay=30,suggested_stay=90)
            locations[a.id]=dict(poi_id=a.id,name=name,source='amap',coordinates=point,poi_type='风景名胜',business_status='open')
        meal=original.activities[1]
        proposal={'days':[dict(date=str(original.date),theme='熊猫与校园',activities=[
            dict(id=meal.id,name='午餐',activity_type='meal',suggested_start=meal.start,suggested_end=meal.end,
                 preferred_duration_minutes=meal.end-meal.start,minimum_duration_minutes=45,time_constraint_type='hard'),
            dict(id=campus.id,name='校园参观',activity_type='sightseeing',suggested_start=campus.start,suggested_end=campus.end,
                 preferred_duration_minutes=90,minimum_duration_minutes=60)])]}
        ai=AI(proposal)
        async def resolve(item):return places[item.id],locations[item.id]
        def opening(keys):
            return {(str(original.date),key):[dict(source='https://official.test',version=1,
                facts=dict(hours={str(original.date.weekday()):[dict(start=480,end=1320)]},closed_dates=[],booking_required=False))] for key in keys}
        days,report=await generate_autonomous(Map(minutes=fixture()['transfer_minutes']),ai,t,places,base,[original.date],resolve,opening,
            previous_report={'locations':locations})
        assert days and not any(i['severity']=='error' for i in report['issues'])
        changed=next(d for d in days if d.date==original.date)
        assert next(a for a in changed.activities if a.id==locked.id)==locked
        assert not any(a.id==meal.id for a in changed.activities)
        assert any(b['embedded'] and b['label']=='午餐' for b in meal_breaks(changed,t))
        assert effective_minutes(changed,locked,t)==locked.end-locked.start-45
        next_visit=next(a for a in changed.activities if a.id==campus.id)
        assert next_visit.start>=locked.end+fixture()['transfer_minutes']
        assert next(d for d in days if d.date==other.date)==other and original==before
        assert len(ai.calls)==1
    asyncio.run(run())


def test_short_day_has_no_forced_meals_and_ai_hard_rest_cannot_override_a_lock():
    t=TripInput(name='短行程',city='任意城市',first='2027-04-03',last='2027-04-03',start=840,end=960)
    p=ProposedDay(date=t.first,theme='短途',activities=[dict(id='visit',name='城市体验',suggested_start=840,suggested_end=900,
        preferred_duration_minutes=60,minimum_duration_minutes=30)])
    assert not any(a.activity_type=='meal' for a in ensure_meals(p,t).activities)
    lock=Activity(id='visit',start=840,end=900,locked=True)
    rest=dict(id='rest-user',name='休息',activity_type='rest',suggested_start=870,suggested_end=900,
              preferred_duration_minutes=30,minimum_duration_minutes=30,time_constraint_type='hard')
    ready=ensure_meals(p.model_copy(update={'activities':[p.activities[0],ProposedActivity(**rest)]}),t,{'visit'})
    adjusted=next(a for a in ready.activities if a.id=='rest-user')
    assert adjusted.suggested_start==900 and adjusted.time_constraint_type=='flexible'


def test_real_locked_conflict_is_still_an_error():
    original=Day.model_validate(fixture()['edited_day']);lock=original.activities[0]
    meal=original.activities[1].model_copy(update={'locked':True})
    t=TripInput(name='真实冲突',city='成都',first=original.date,last=original.date,end=1200)
    p=ProposedDay(date=t.first,theme='冲突',activities=[
        dict(id=lock.id,name='锁定游览',suggested_start=lock.start,suggested_end=lock.end,preferred_duration_minutes=225,minimum_duration_minutes=60),
        dict(id=meal.id,name='午餐',activity_type='meal',suggested_start=meal.start,suggested_end=meal.end,preferred_duration_minutes=50,minimum_duration_minutes=45)])
    record=(dict(id=lock.id,minimum_stay=30),{})
    day,issues=schedule_day(t,p,{0:record},{},{},[Day(date=t.first,activities=[lock,meal])])
    assert any(i['severity']=='error' for i in issues)
    assert day.activities==[lock,meal]


def test_unrelated_nearby_poi_is_not_used_when_identity_is_unknown():
    class Replay(Amap):
        async def search(self,city,keyword):
            return [dict(poi_id='shop',name='附近文创商店',city=city,district='中心区',address='中心区文化路1号',
                         coordinates=[120,30],poi_type='购物服务',business={})]
    assert asyncio.run(Replay(None).verify_proposal('任意城市','历史名人故居','中心区',allow_contextual=True)) is None


def test_unlocked_meal_moves_around_short_lock_without_losing_its_full_duration():
    t=TripInput(name='用餐协调',city='任意城市',first='2027-04-03',last='2027-04-03',end=1200)
    p=ProposedDay(date=t.first,theme='参观',activities=[
        dict(id='lock',name='预约参观',suggested_start=750,suggested_end=780,preferred_duration_minutes=30,minimum_duration_minutes=30,time_constraint_type='hard'),
        dict(id='rest-lunch',name='午餐',activity_type='meal',suggested_start=720,suggested_end=780,
             preferred_duration_minutes=60,minimum_duration_minutes=45,time_constraint_type='hard')])
    adjusted=ensure_meals(p,t,{'lock'})
    lunch=next(a for a in adjusted.activities if a.id=='rest-lunch')
    anchor=next(a for a in adjusted.activities if a.id=='lock')
    assert lunch.suggested_end-lunch.suggested_start==60
    assert lunch.suggested_end<=anchor.suggested_start or lunch.suggested_start>=anchor.suggested_end
    assert anchor==p.activities[0] and lunch.time_constraint_type!='hard'
