import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest

from app.agents.framework import Framework, FrameworkDay, experience_score, synchronize_framework
from app.agents.planning import generate
from app.integrations.providers import ModelBudget, ProviderError, TaskModel, estimate_tokens
from app.rag.web import clean_web_text, city_relevant, discover
from app.schemas import Activity, Day
from app.services.candidates import prepare, public_candidate, task_candidates, planning_opening, needs_visit
from app.services.travel_quality import pace_issues, tourism_status
from test_travel_pipeline import catalog, opening
from tripwise_fixtures import inputs


def test_estimate_and_actual_usage_are_not_utf8_bytes():
    assert estimate_tokens('中' * 1000) < 1600
    budget = ModelBudget()
    budget.reserve(2000, 2000)
    budget.record_usage(2000, 2000, {'prompt_tokens': 900, 'completion_tokens': 100})
    assert budget.tokens == 1000


def test_planning_format_and_repairs_share_budget_but_guide_is_independent(monkeypatch):
    monkeypatch.setenv('TRIPWISE_AI_TOKEN_BUDGET','65000')
    monkeypatch.setenv('TRIPWISE_AI_MAX_CALLS','4')
    class Provider:
        async def invoke(self, purpose, instructions, payload, *, budget):
            budget.reserve(2466, 7700)
            budget.record_usage(2466,7700,{'prompt_tokens':1116,'completion_tokens':6812})
            return {'phase': budget.phase}
    async def run():
        model = TaskModel(Provider())
        for purpose in ['initial_plan','format_repair','targeted_repair','targeted_repair']:
            assert (await model.invoke(purpose,'',{}))['phase'] == 'generation_shared'
        assert model.budget.tokens == 4*7928
        with pytest.raises(ProviderError, match='调用'):
            await model.invoke('targeted_repair','',{})
        assert (await model.invoke('guide','',{}))['phase'] == 'guide_independent'
        assert model.budget.tokens == 4*7928
    asyncio.run(run())


def test_legacy_businesses_are_not_public_or_task_core_candidates():
    trip = inputs(interests=['城市漫步'])
    records, hits = catalog(5)
    for i, (name, kind) in enumerate([('小店', '购物服务;服装鞋帽皮具店'), ('美容中心', '生活服务;美容美发店'),
                                     ('开心电玩城', '体育休闲服务;游戏厅'), ('普通饭店', '餐饮服务'), ('独立博物馆', '科教文化服务;博物馆')]):
        key = f'p{i}'
        records[key].update(name=name, category=kind, details={'poi_type': kind})
        hits[key].update(name=name, poi_type=kind)
    assert [key for key, place in records.items() if public_candidate(place)] == ['p4']
    assert set(task_candidates(trip, records)) == {'p4'}
    assert set(prepare(records, hits, trip)[0]) == {'p4'}
    # Historical/user-selected records are retained in data lookup, never deleted.
    assert 'p0' in task_candidates(trip, records, protected={'p0'})
    assert len(records) == 5
    assert tourism_status(dict(name='咖啡(城市森林公园店)', category='餐饮服务'), dict(poi_type='餐饮服务')) == 'supporting'


def test_city_cleaning_quote_normalization_and_duplicate_page_budget(monkeypatch):
    monkeypatch.setenv('TAVILY_API_KEY', 'mock')
    monkeypatch.setenv('TRIPWISE_WEB_HOSTS', 'example.test')
    text = '![照片](https://example.test/image.png)\n[首页](https://example.test/home)\n成都城市漫步可以参观示例文化馆。\n\n示例文化馆展示当地历史，建议游览时长：90分钟。'
    cleaned = clean_web_text(text, '成都')
    assert 'image.png' not in cleaned and 'https://' not in cleaned
    assert not city_relevant('成都', '上海城市公园', '上海公园介绍，友情链接成都')
    class AI:
        def __init__(self):
            self.discovery_pages, self.discovery_queries, self.extracts = set(), set(), 0
        async def invoke(self, purpose, prompt, payload):
            if purpose == 'discovery_queries':
                return {'queries': ['文化空间']}
            self.extracts += 1
            assert len(payload['pages']) == 1
            return {'places': [{'name': '示例文化馆', 'source': 'https://example.test/article',
                                'quote': '成都城市漫步可以参观示例文化馆。 示例文化馆展示当地历史，建议游览时长：90分钟。'}]}
    async def run():
        ai = AI()
        hit = {'url': 'https://example.test/article', 'title': '成都文化漫步', 'raw_content': text}
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={'results': [hit, hit]}))) as client:
            first, _ = await discover(client, ai, inputs(city='成都'), ['文化体验不足'])
            second, _ = await discover(client, ai, inputs(city='成都'), ['文化体验不足'])
        assert len(first) == 1 and first[0]['visit_advice']['suggested_stay'] == 90
        assert second == [] and ai.extracts == 1
    asyncio.run(run())


def test_packed_quality_cannot_be_satisfied_by_a_short_visit_or_businesses():
    trip = inputs(style='packed')
    records, _ = catalog(2)
    day = Day(date=trip.first, activities=[Activity(id='p0', start=540, end=615)])
    assert any(i['code'] == 'underfilled' for i in pace_issues(trip, [day], records, {}))
    low = experience_score(trip, [day], records, {})
    records['p1'].update(name='普通服装店', category='购物服务;服装鞋帽皮具店')
    padded = day.model_copy(update={'activities': [*day.activities, Activity(id='p1', start=700, end=1000)]})
    assert experience_score(trip, [padded], records, {})['total'] <= low['total']
    records['p0']['suggested_stay'] = 300
    full = day.model_copy(update={'activities': [Activity(id='p0', start=540, end=840)]})
    assert not pace_issues(trip, [full], records, {})


@pytest.mark.parametrize('has_opening', [True, False])
def test_ai_repairs_excessive_transfer_before_rules(monkeypatch, has_opening):
    # Isolate transfer repair; packed's stronger activity requirement is tested in autonomous_flow.
    trip = inputs(style='balanced', last=inputs().first+timedelta(days=1))
    records, locations = catalog(4)
    def day(date, first, second, late=780):
        return Day(date=date, activities=[Activity(id=first, start=540, end=700), Activity(id=second, start=late, end=late+160)])
    initial = [day(trip.first, 'p0', 'p1', 900), day(trip.last, 'p2', 'p3')]
    frame = Framework(days=[FrameworkDay(date=d.date, theme='博物馆与文化探索', area='城区', core_ids=[a.id for a in d.activities], activities=d.activities) for d in initial])
    calls, routed = [], []
    class Map:
        async def route(self, city, mode, date, departure, first, second):
            pair = (first, second)
            routed.append(pair)
            bad = first == locations['p0']['coordinates'] and second == locations['p1']['coordinates']
            return {'minutes': 176 if bad else 15, 'distance': 1000, 'source': 'amap'}
    class AI:
        async def invoke(self, purpose, prompt, context):
            calls.append(purpose)
            assert any(i['code'] in {'long_transfer_quality', 'transfer_burden'} for i in context['conflicts'])
            return {'days': [d.model_dump(mode='json') for d in [day(trip.first, 'p0', 'p2'), day(trip.last, 'p1', 'p3')]]}
    def forbidden(*args, **kwargs):
        raise AssertionError('rules should not run for a successful AI repair')
    monkeypatch.setattr('app.agents.planning.rule_seed', forbidden)
    async def run():
        days, report = await generate(Map(), AI(), trip, records, opening(trip, records) if has_opening else {}, [], [], [], locations, framework=frame)
        assert calls == ['repair'] and not report['experience_issues']
        if not has_opening:
            assert days is None and report['status'] == 'unverified'
            days = [Day.model_validate(d) for d in report['preview_days']]
        assert [a.id for a in days[0].activities if a.kind == 'visit'] == ['p0', 'p2']
    asyncio.run(run())


def test_final_descriptions_are_natural_and_do_not_change_schedule():
    trip = inputs()
    records, _ = catalog(1)
    records['p0']['category'] = '科教文化服务;博物馆;博物馆'
    days = [Day(date=trip.first, activities=[Activity(id='p0', start=540, end=840)])]
    before = json.dumps([d.model_dump(mode='json') for d in days])
    frame = Framework(days=[FrameworkDay(date=trip.first, theme=records['p0']['category'], area='旧区域', core_ids=['p0'])])
    synchronize_framework(trip, frame, days, records, {})
    assert ';' not in frame.days[0].theme and '；；' not in frame.days[0].reason
    assert frame.days[0].area == records['p0']['name']+'周边'
    assert json.dumps([d.model_dump(mode='json') for d in days]) == before
    synchronize_framework(trip, frame, days, records, {})
    assert '预计游览' not in frame.days[0].reason and '走访' in frame.days[0].reason


def test_opening_context_deduplicates_dates_without_losing_restrictions():
    trip = inputs(last=inputs().first+timedelta(days=6))
    records, _ = catalog(1)
    facts = opening(trip, records)
    compact = planning_opening(facts)
    assert len(compact['sources']) == 1 and len(compact['constraints']) == 1
    assert compact['constraints'][0]['dates'] == list(map(str, trip.dates))
    assert compact['constraints'][0]['records'][0]['hours'] == [{'start': 480, 'end': 1320}]


def test_store_hit_marks_existing_low_quality_row_without_deleting_history():
    from app.api.online_place import store_hit
    from app.models import Place
    row = Place(id='amap-existing', city='杭州', name='旧服装店', category='购物服务;服装鞋帽皮具店',
                aliases=[], map_poi='old-poi', minimum_stay=30, suggested_stay=60, details={})
    class DB:
        def scalar(self, statement):
            return row
        def commit(self):
            pass
    result = store_hit(DB(), '杭州', dict(poi_id='old-poi', name='旧服装店', poi_type='购物服务;服装鞋帽皮具店', coordinates=[120,30]))
    assert result['id'] == 'amap-existing'
    assert row.details['quality_status'] == 'excluded' and not row.details['public_candidate']
    assert row.details['checked_at'] and row.details['source'] == 'amap'


def test_local_replan_preserves_legacy_commercial_but_not_closed_place():
    from app.services.constraints import validate
    trip = inputs(last=inputs().first+timedelta(days=1))
    places, locations = catalog(2)
    places['p0'].update(name='历史服装店', category='购物服务;服装鞋帽皮具店')
    locations['p0'].update(name='历史服装店', poi_type='购物服务;服装鞋帽皮具店')
    days = [Day(date=date, activities=[Activity(id=f'p{i}', start=540, end=840)]) for i, date in enumerate(trip.dates)]
    report = validate(trip, days, places, opening(trip, places), {}, locations, base=days, scope=[trip.last], generation=True)
    assert report['status'] == 'valid'
    assert any(i['code'] == 'place_quality' and i['severity'] == 'warning' for i in report['issues'])
    locations['p0']['business_status'] = '暂停营业'
    report = validate(trip, days, places, opening(trip, places), {}, locations, base=days, scope=[trip.last], generation=True)
    assert report['status'] == 'invalid'


def test_explicit_rest_day_exempts_only_that_date():
    trip = inputs(last=inputs().first+timedelta(days=2), request='第二天全天自由活动')
    assert [needs_visit(trip, day) for day in trip.dates] == [True, False, True]


def test_requested_campus_is_task_specific_not_public_cache_approval():
    trip = inputs(request='希望游览大学校园')
    place = dict(id='campus', name='示例大学', category='科教文化服务;高等院校', aliases=[])
    hits = dict(campus=dict(poi_id='campus', name=place['name'], poi_type=place['category'], coordinates=[120,30]))
    assert not public_candidate(place)
    prepared, _ = prepare({'campus':place}, hits, trip)
    assert tourism_status(prepared['campus']) == 'eligible'
    assert '_task_tourism' not in place


def test_catalog_excludes_pollution_but_can_return_explicit_history_ids():
    from app.api.places import places as list_places
    from app.models import Place
    good = Place(id='museum', city='杭州', name='示例博物馆', category='历史文化', aliases=[], map_poi=None,
                 minimum_stay=30, suggested_stay=90, details={})
    old = Place(id='old-shop', city='杭州', name='旧服装店', category='购物服务;服装鞋帽皮具店', aliases=[], map_poi='old',
                minimum_stay=30, suggested_stay=60, details={})
    class DB:
        def __init__(self):
            self.calls = 0
        def scalars(self, statement):
            self.calls += 1
            return [good, old] if self.calls == 1 else [old]
    args = dict(city='杭州', q='', category='', include_intro=False)
    assert [p['id'] for p in list_places(**args, include_ids=[], db=DB())] == ['museum']
    assert {p['id'] for p in list_places(**args, include_ids=['old-shop'], db=DB())} == {'museum', 'old-shop'}


def test_provenance_metadata_does_not_turn_curated_park_into_imported_estimate():
    from app.services.visit_profile import visit_profile
    place = dict(name='示例公园', category='城市漫步', minimum_stay=35, suggested_stay=75, details={})
    before = visit_profile(place)
    place['details'] = dict(origin='seed', quality_status='eligible', public_candidate=True)
    assert visit_profile(place) == before


def test_accommodation_requeries_changed_last_stop_and_confirm_refreshes():
    from app.agents.planning import accommodation_evidence
    trip = inputs(accommodation='示例住宿')
    records, locations = catalog(3)
    class Map:
        def __init__(self):
            self.routes, self.locates = [], 0
        async def locate(self, place):
            self.locates += 1
            return {'coordinates': [104,30]}
        async def route(self, city, mode, date, departure, first, second):
            self.routes.append((departure, first, second))
            return {'minutes': 15, 'source': 'amap'}
    async def run():
        amap = Map()
        first = [Day(date=trip.first, activities=[Activity(id='p0', start=600, end=720), Activity(id='p1', start=800, end=950)])]
        bounds = await accommodation_evidence(amap, trip, first, locations)
        assert len(amap.routes) == 2
        await accommodation_evidence(amap, trip, first, locations, bounds)
        assert len(amap.routes) == 2
        changed = [first[0].model_copy(update={'activities': [first[0].activities[0], Activity(id='p2', start=800, end=960)]})]
        refreshed = await accommodation_evidence(amap, trip, changed, locations, bounds)
        assert len(amap.routes) == 3 and refreshed[str(trip.first)]['homeward_request']['place_id'] == 'p2'
        await accommodation_evidence(amap, trip, changed, locations, refreshed, refresh=True)
        assert len(amap.routes) == 5 and amap.locates == 2
    asyncio.run(run())


def test_missing_accommodation_evidence_is_not_a_valid_plan():
    from app.services.constraints import validate
    trip = inputs(accommodation='示例住宿')
    records, locations = catalog(1)
    days = [Day(date=trip.first, activities=[Activity(id='p0', start=600, end=900)])]
    report = validate(trip, days, records, opening(trip, records), {}, locations,
                      boundary_routes={str(trip.first): dict(hotel_required=True, outward=None, homeward=None)})
    assert report['status'] == 'unverified'
    assert any(i['code'] == 'accommodation_unknown' for i in report['issues'])
