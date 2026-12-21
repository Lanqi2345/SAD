"""Boundary tests for experiment validity; no external API requests."""
import asyncio
import csv
import json
from types import SimpleNamespace

from experiments.common import Environment, ExperimentTaskModel, catalog, trips, write_csv
from experiments.planning import context, generate, evaluate, evaluation_modes, evaluation_route, prepare_resume, main as planning_main
from experiments.recommendation import generate as recommend, verify_suggestion
from experiments.summarize import main as summarize


def test_smoke_never_uses_external_transport_and_keeps_unknown_facts():
    async def run():
        records = catalog()
        env = Environment(records)
        trip = trips()['T1']
        proposal = await generate(env,trip,'A')
        evaluation, days = await evaluate(env,trip,proposal)
        assert evaluation['matched_rate'] == 1
        assert evaluation['status'] == 'unverified'
        assert not evaluation['executable']
        assert evaluation['basic_constraints_pass']
        assert days
        assert all(name != '休息' for name in evaluation['_place_names'].values())
        # Even explicit network requests stay on the MockTransport.
        response = await env.client.get('https://external.invalid/never-network')
        assert response.json() == {'results':[]}
        assert env.stats.metrics(mock=True)['input_tokens'] is None
        await env.close()
    asyncio.run(run())


def test_all_planners_are_evaluable_with_same_validator():
    async def run():
        for method in 'ABC':
            env = Environment(catalog())
            output = await generate(env,trips()['T1'],method)
            reviewer = Environment(catalog())
            result, _ = await evaluate(reviewer,trips()['T1'],output)
            assert result['status'] == 'unverified'
            assert result['matched_rate'] == 1
            await env.close(); await reviewer.close()
    asyncio.run(run())


def test_candidate_first_and_autonomous_inherit_same_repair_limit(monkeypatch):
    import os
    import experiments.planning as planning

    observed = []

    async def fake_pipeline(*args, **kwargs):
        observed.append(os.getenv('TRIPWISE_AI_REPAIR_ROUNDS', '2'))
        return [], {}

    async def fake_pool(env, trip):
        return []

    monkeypatch.setattr(planning, 'generate_autonomous', fake_pipeline)
    monkeypatch.setattr(planning, 'candidate_pool', fake_pool)

    async def run():
        env = Environment(catalog())
        try:
            for limit in (None, '1', '2'):
                if limit is None:
                    monkeypatch.delenv('TRIPWISE_AI_REPAIR_ROUNDS', raising=False)
                else:
                    monkeypatch.setenv('TRIPWISE_AI_REPAIR_ROUNDS', limit)
                for method in ('B', 'C'):
                    await generate(env, trips()['T1'], method)
                    assert os.getenv('TRIPWISE_AI_REPAIR_ROUNDS') == limit
        finally:
            await env.close()

    asyncio.run(run())
    assert observed == ['2', '2', '1', '1', '2', '2']


def test_missing_or_duplicate_dates_are_not_counted_as_executable():
    async def run():
        env = Environment(catalog())
        trip = trips()['T1']
        output = await generate(env,trip,'A')
        output['proposal']['days'] = [output['proposal']['days'][0]]
        result, _ = await evaluate(env,trip,output)
        assert result['status'] == 'invalid'
        assert not result['executable']
        assert not result['basic_constraints_pass']
        await env.close()
    asyncio.run(run())


def test_ai_recommendations_do_not_claim_machine_verified_interest_coverage():
    async def run():
        env = Environment(catalog())
        result = await recommend(env,'成都',['历史文化'],'','B',10)
        assert result['places']
        assert all(p['matched_interests']==[] for p in result['places'])
        assert len({p['poi_id'] for p in result['places']}) == len(result['places'])
        await env.close()
    asyncio.run(run())


def test_failures_remain_in_summary_denominator(tmp_path):
    write_csv(tmp_path/'results.csv',[
        dict(method='A',mode='MOCK_SMOKE',status='unverified',executable=False,basic_constraints_pass=True,generation_seconds=1),
        dict(method='A',mode='MOCK_SMOKE',status='generation_failed',executable=False,basic_constraints_pass=False,generation_seconds=2)])
    summarize(tmp_path)
    with (tmp_path/'summary.csv').open(encoding='utf-8-sig') as stream:
        row = next(csv.DictReader(stream))
    assert row['n']=='2' and row['failures']=='1'
    assert float(row['basic_constraints_pass_rate']) == .5


def test_campus_recommendations_support_typed_search_for_keyword_and_hybrid():
    async def run():
        for method in ('A','C'):
            env = Environment(catalog())
            try:
                output = await recommend(env,'成都',[],'想逛大学',method,10)
                assert output['places']
                assert any(r['poi_types']=='高等院校' for r in env.amap.search_requests)
            finally:
                await env.close()
    asyncio.run(run())


def test_exclusion_policy_is_shared_by_all_recommendation_arms():
    async def run():
        for method in 'ABC':
            env = Environment(catalog())
            try:
                output = await recommend(env,'成都',['历史文化','大学'],'不要去模拟历史博物馆',method,10)
                assert output['places']
                assert all(p['name']!='模拟历史博物馆' for p in output['places'])
            finally:
                await env.close()
    asyncio.run(run())


def test_optional_recommendation_extraction_forwards_timeout_and_budget(monkeypatch):
    from app.services import recommendations
    calls = []
    class Provider:
        async def invoke(self,purpose,instructions,payload,*,timeout,budget):
            calls.append((purpose,timeout,budget))
            return {'places':[]}
    async def pages(*args):
        return [{'source':'https://example.test/evidence','text':'成都旅游资料暂无标准名称'}]
    monkeypatch.setattr(recommendations,'web_pages',pages)
    async def run():
        env = Environment(catalog())
        env.ai = env.state.ai = ExperimentTaskModel(Provider())
        try:
            await recommend(env,'成都',[],'小众建筑','C',10)
            assert len(calls)==1
            assert calls[0][0:2]==('recommendation_extract',12)
            assert calls[0][2] is env.ai.budget
        finally:
            await env.close()
    asyncio.run(run())


def test_independent_route_evaluation_respects_short_walk_and_mobility_limits():
    trip = trips()['T1']
    first, second = [104.0,30.0], [104.001,30.001]
    assert evaluation_modes(trip,first,second)[0]=='walking'
    assert evaluation_modes(trip.model_copy(update={'request':'轮椅出行，不能步行'}),first,second)==['transit']
    calls = []
    async def route(city,mode,*args):
        calls.append(mode)
        return dict(minutes=10 if mode=='walking' else 90,source='amap',verified=True)
    async def run():
        env = SimpleNamespace(amap=SimpleNamespace(route=route))
        result = await evaluation_route(env,trip,trip.first,720,
            dict(poi_id='a',coordinates=first),dict(poi_id='b',coordinates=second))
        assert result['mode']=='walking' and result['minutes']==10
        assert calls==['walking']
    asyncio.run(run())


def test_experiment_context_tracks_current_preference_schema():
    payload = context(trips()['T1'])
    assert payload['daily_windows']['2027-04-05']=={'start':'09:00','end':'18:00'}
    assert not {'travelers','budget','arrival','departure','accommodation'}.intersection(payload['trip'])


def test_ai_campus_identity_accepts_school_type_without_conflating_campuses():
    async def run():
        async def search(city,name,*,poi_types):
            assert poi_types=='高等院校'
            return [dict(poi_id=key,name=label,city=city,coordinates=[104,30],
                         poi_type='科教文化服务;学校;高等院校') for key,label in (
                ('main','示例大学望江校区'),('other','示例大学江安校区'),
                ('department','示例大学望江校区化学学院'))]
        async def reject(*args,**kwargs):
            raise AssertionError('Generic tourism eligibility must not reject campuses')
        env=SimpleNamespace(amap=SimpleNamespace(search=search,verify_proposal=reject))
        hit=await verify_suggestion(env,'成都','示例大学（望江校区）',['想逛大学'])
        assert hit['poi_id']=='main'
        assert await verify_suggestion(env,'成都','示例大学（未命名校区）',['想逛大学']) is None
    asyncio.run(run())


def test_resume_retries_only_account_errors_and_missing_samples(tmp_path):
    from experiments.common import write_json
    config=dict(live=False,repeats=1,cases=['T1'],seed=1,snapshot=None,output=str(tmp_path/'out'),
                timeout=30,first_date='2027-04-05',evidence=None)
    write_json(tmp_path/'manifest.json',dict(experiment='poc01',config=config,source_hashes={}))
    write_json(tmp_path/'T1-A-1.json',dict(summary=dict(trial='T1-A-1',status='invalid')))
    write_json(tmp_path/'T1-B-1.json',dict(summary=dict(trial='T1-B-1',status='generation_failed'),
        generation_events=[dict(body=dict(error=dict(code='Arrearage')))]))
    before={p.name:p.read_bytes() for p in tmp_path.glob('*.json')}
    args=SimpleNamespace(resume_from=str(tmp_path),dry_run=True,repeats=99)
    _,saved,retry=prepare_resume(args)
    assert set(saved)=={'T1-A-1'}
    assert set(retry)=={'T1-B-1','T1-C-1'}
    assert args.repeats==1
    asyncio.run(planning_main(args))  # Dry run never creates an output or calls a provider.
    assert not (tmp_path/'out').exists()
    assert before=={p.name:p.read_bytes() for p in tmp_path.glob('*.json')}


def test_worker_claim_cannot_start_before_task_inserted_during_poll(monkeypatch):
    from contextlib import contextmanager
    from experiments.task_execution.poc import store
    monkeypatch.setattr(store,'SQLITE',False)
    readings=iter([100.0,101.0])
    monkeypatch.setattr(store.time,'time',lambda:next(readings))
    @contextmanager
    def connection():
        yield object()
    monkeypatch.setattr(store,'connection',connection)
    def query(connection,sql,args=()):
        if 'SELECT id' in sql:
            result={'id':'inserted-during-poll'}
        elif 'RETURNING *' in sql:
            result=dict(id=args[-1],created=100.05,started=args[0],lease=args[2])
        else:
            result=None
        return SimpleNamespace(fetchone=lambda:result)
    monkeypatch.setattr(store,'q',query)
    row=store.claim_pg()
    assert row['started'] >= row['created']
    assert row['lease']==row['started']+store.LEASE
