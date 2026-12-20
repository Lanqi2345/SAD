import asyncio
from datetime import timedelta
from types import SimpleNamespace

from tripwise_fixtures import inputs
from test_travel_pipeline import catalog, opening, Map, OfflineAI
from app.agents.framework import design, experience_score
from app.agents.planning import generate
from app.schemas import Activity, Day
from app.services.candidates import coverage, pool_capacity
from app.services.constraints import validate


def test_seven_day_pool_is_not_sufficient_just_because_it_has_eight_places():
    trip = inputs(last=inputs().first + timedelta(days=6))
    records, _ = catalog(8)
    sources = [dict(place_id=key) for key in records]
    assert any('容量不足' in reason for reason in coverage(trip, records, sources))
    assert pool_capacity(trip.model_copy(update={'style': 'packed'}), records)['target_minutes'] > pool_capacity(trip.model_copy(update={'style': 'relaxed'}), records)['target_minutes']


def test_rest_does_not_hide_empty_day_and_score_reflects_coverage():
    trip = inputs(last=inputs().first + timedelta(days=1))
    records, hits = catalog(2)
    days = [Day(date=trip.first, activities=[Activity(id='p0', start=600, end=720)]),
            Day(date=trip.last, activities=[Activity(id='rest-free', kind='rest', start=600, end=660)])]
    report = validate(trip, days, records, opening(trip, records), {}, hits, generation=True)
    assert any(i['code'] == 'empty_day' and i['severity'] == 'error' for i in report['issues'])
    assert experience_score(trip, days, records, {})['day_coverage'] == .222
    report = validate(trip, days, records, opening(trip, records), {}, hits, generation=True, allow_free_days=True)
    assert any(i['code'] == 'empty_day' and i['severity'] == 'warning' for i in report['issues'])


def test_short_last_day_does_not_require_a_visit():
    trip = inputs(last=inputs().first + timedelta(days=1), departure=600)
    records, hits = catalog(1)
    days = [Day(date=trip.first, activities=[Activity(id='p0', start=600, end=720)]), Day(date=trip.last, activities=[])]
    report = validate(trip, days, records, opening(trip, records), {}, hits, generation=True)
    assert not any(i['code'] == 'empty_day' for i in report['issues'])


def test_fallback_distributes_across_all_days_before_adding_stops():
    trip = inputs(last=inputs().first + timedelta(days=6))
    records, hits = catalog(8)
    for record in records.values():
        record['area_id'] = 'center'
    async def run():
        frame, _ = await design(OfflineAI(), trip, records, [], [])
        assert all(day.core_ids for day in frame.days)
        days, report = await generate(Map(), OfflineAI(), trip, records, opening(trip, records), [], [], [], hits, framework=frame)
        assert days and all(any(a.kind == 'visit' for a in day.activities) for day in days), report
    asyncio.run(run())


def test_personalized_recommendation_excludes_classic_alias_not_all_known_places(monkeypatch):
    from app.api import places as api
    classic = dict(id='seed', city='杭州', name='古城镇景区', aliases=['古城镇'], map_poi='original')
    from app.services import recommendations
    monkeypatch.setattr(recommendations,'popular_catalog',lambda:{'seed':classic})
    class AI:
        async def invoke(self, *args, **kwargs):
            raise AssertionError('普通兴趣推荐不得调用AI')
    class Amap:
        async def verify_proposal(self, city, name, district):
            return dict(poi_id='alias' if name == '古城镇步行街' else 'museum', name=name,
                        coordinates=[120.01,30], poi_type='风景名胜')
        async def search(self, *args):
            return [dict(poi_id='alias', name='古城镇步行街', coordinates=[120, 30]),
                    dict(poi_id='museum', name='独立美术馆', coordinates=[120.01, 30])]
        async def locate(self, place):
            return dict(poi_id='original', name=place['name'], coordinates=[120, 30])
    result = asyncio.run(api.search_preferences(SimpleNamespace(ai=AI(), amap=Amap()), '杭州', '文化', [], limit=6))
    assert [hit['poi_id'] for hit in result] == ['museum']


def test_ai_repairs_front_loaded_plan_instead_of_accepting_rest_day():
    from app.agents.framework import Framework, FrameworkDay
    trip = inputs(last=inputs().first + timedelta(days=1))
    records, hits = catalog(2)
    for record in records.values():
        record['suggested_stay'] = 300
    frame = Framework(days=[
        FrameworkDay(date=trip.first, theme='文化', area='城区', core_ids=['p0', 'p1'], activities=[
            Activity(id='p0', start=540, end=660), Activity(id='p1', start=840, end=960)]),
        FrameworkDay(date=trip.last, theme='休闲', area='城区', activities=[
            Activity(id='rest-free', kind='rest', start=600, end=660)])])
    calls = []
    class RepairAI:
        async def invoke(self, purpose, prompt, context):
            calls.append(purpose)
            assert any(issue['code'] == 'empty_day' for issue in context['conflicts'])
            return {'days': [{'date': str(day), 'activities': [{'id': f'p{i}', 'start': 540, 'end': 840}]}
                             for i, day in enumerate(trip.dates)]}
    async def run():
        days, report = await generate(Map(), RepairAI(), trip, records, opening(trip, records), [], [], [], hits, framework=frame)
        assert days and all(any(a.kind == 'visit' for a in day.activities) for day in days), report
        assert calls == ['repair']
    asyncio.run(run())
