"""Confirmed daily guides: resumability, factual boundaries, version protection."""
import asyncio
from datetime import date
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from app.schemas import Day,Activity,GuideRequest
from app.services.guide_tasks import generate_days,day_digests,merge_guide,retained_guide
from app.integrations.providers import ProviderError


def days():return [Day(date='2027-04-0'+str(i),activities=[Activity(id=f'p{i}',start=540,end=660)]) for i in range(3,6)]
class AI:
    def __init__(self,fail=()):self.fail=set(fail);self.calls=[]
    async def invoke(self,purpose,prompt,payload):
        assert len(payload['days'])==1
        d=payload['days'][0];self.calls.append(d['date'])
        if d['date'] in self.fail:raise ProviderError('模拟单日模型失败')
        return dict(itinerary_digest='unused',days=[dict(date=d['date'],overview='实际景点文化探索',transport='',notes=[],
            visits=[dict(id=a['id'],suggestion='按自己的节奏游览，细看展陈与建筑。',citations=[],quotes={}) for a in d['activities'] if a['kind']=='visit'])])


def test_partial_success_is_checkpointed_and_retry_only_requests_failed_date():
    async def run():
        saved={'guide':None};progress=[];ds=days()
        async def checkpoint(part):saved['guide']=merge_guide(saved['guide'],part,ds);return True
        async def sources(day):raise RuntimeError('辅助联网失败')
        async def advance(done,total,failures):progress.append((done,total))
        ai=AI(['2027-04-04'])
        result,failed=await generate_days(ai,ds,{'routes':{},'issues':[]},{},sources,checkpoint,advance)
        assert len(saved['guide']['days'])==2 and list(failed)==['2027-04-04']
        retry=AI()
        finished,failed=await generate_days(retry,ds,{'routes':{},'issues':[]},{},sources,checkpoint,advance,saved['guide'])
        assert retry.calls==['2027-04-04'] and not failed and len(finished['days'])==3
        assert (3,3) in progress
    asyncio.run(run())


def test_stale_checkpoint_does_not_retry_ai_or_overwrite_new_version():
    async def run():
        ai=AI()
        async def checkpoint(part):return False
        async def sources(day):return []
        async def advance(*args):pass
        result,failed=await generate_days(ai,days()[:1],{'routes':{},'issues':[]},{},sources,checkpoint,advance)
        assert len(ai.calls)==1 and not result['days'] and failed
    asyncio.run(run())


def test_only_modified_day_is_stale_and_sources_are_retained():
    ds=days();guide=dict(days=[dict(date=str(d.date),visits=[dict(id=d.activities[0].id,citations=[])]) for d in ds],sources=[],day_digests=day_digests(ds),stale_dates=[])
    ds[1].activities[0].end=690
    kept=retained_guide(guide,ds)
    assert kept['stale_dates']==['2027-04-04'] and len(kept['days'])==2


def test_confirmed_snapshot_gate_rejects_drafts_and_wrong_version():
    from app.api.trips import confirmed_snapshot
    trip=SimpleNamespace(id='trip',input_revision=1)
    data=GuideRequest(input_revision=1,revision=3)
    with pytest.raises(HTTPException) as e:confirmed_snapshot(SimpleNamespace(scalar=lambda *a:None),trip,data)
    assert e.value.status_code==422
    formal=SimpleNamespace(confirmed_at=True,revision=2,input_revision=1)
    with pytest.raises(HTTPException) as e:confirmed_snapshot(SimpleNamespace(scalar=lambda *a:formal),trip,data)
    assert e.value.status_code==409
    formal.revision=3
    assert confirmed_snapshot(SimpleNamespace(scalar=lambda *a:formal),trip,data) is formal


def test_day_payload_is_compact_and_does_not_require_citing_every_auxiliary_source():
    from app.agents.guide import generate_guide
    class Capture(AI):
        async def invoke(self,purpose,prompt,payload):
            self.payload=payload;return await super().invoke(purpose,prompt,payload)
    async def run():
        ai=Capture();ds=days()[:1]
        source=dict(id='src',place_id='p3',text='普通介绍原文。'*1000,source='https://example.test',verified=False,irrelevant_raw='x'*10000)
        guide=await generate_guide(ai,ds,{'routes':{},'issues':[]},[source])
        assert guide and len(ai.payload['sources'][0]['text'])<=220 and 'irrelevant_raw' not in ai.payload['sources'][0]
    asyncio.run(run())


def test_daily_guide_calls_use_only_independent_budget_for_seven_dates():
    from app.integrations.providers import TaskModel
    class Provider(AI):
        async def invoke(self,purpose,prompt,payload,**kwargs):
            budget=kwargs['budget'];assert budget.phase=='guide_independent'
            budget.reserve(100,100);budget.record_usage(100,100,dict(prompt_tokens=50,completion_tokens=50))
            return await super().invoke(purpose,prompt,payload)
    async def run():
        ds=[Day(date=date(2027,4,i),activities=[Activity(id=f'p{i}',start=540,end=660)]) for i in range(1,8)]
        model=TaskModel(Provider())
        async def sources(day):return []
        async def checkpoint(part):return True
        async def progress(*args):pass
        result,failed=await generate_days(model,ds,{'routes':{},'issues':[]},{},sources,checkpoint,progress)
        assert len(result['days'])==7 and not failed
        assert model.guide_budget.calls==7 and model.budget.calls==0 and model.budget.tokens==0
    asyncio.run(run())


def test_actual_truncated_response_is_remote_output_length_not_local_budget(monkeypatch):
    import httpx,json
    from pathlib import Path
    from app.integrations.providers import Bailian,TaskModel,TaskBudgetError
    body=json.loads((Path(__file__).parent/'fixtures/guide_length_56d2699c.json').read_text(encoding='utf-8'))
    assert body['choices'][0]['finish_reason']=='length'
    monkeypatch.setenv('DASHSCOPE_API_KEY','mock-only');monkeypatch.delenv('DASHSCOPE_MAX_TASK_COST',raising=False)
    async def run():
        requests=[]
        def respond(request):requests.append(request);return httpx.Response(200,json=body)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            model=TaskModel(Bailian(client))
            with pytest.raises(ProviderError,match='长度') as error:await model.invoke('guide','回放旧任务截断响应',{'days':[]})
            assert not isinstance(error.value,TaskBudgetError) and len(requests)==1
            assert model.guide_budget.tokens==17143 and model.budget.calls==0
    asyncio.run(run())


def test_save_draft_invalidates_only_the_changed_date():
    from app.services.trips import save_draft
    from app.services.constraints import encode
    ds=days();guide=dict(days=[dict(date=str(d.date),visits=[dict(id=d.activities[0].id,citations=[])]) for d in ds],sources=[],day_digests=day_digests(ds),stale_dates=[])
    draft=SimpleNamespace(input_revision=1,revision=1,days=encode(ds),guide=guide,report={})
    ds[1].activities[0].end=700
    save_draft(None,SimpleNamespace(input_revision=1),draft,encode(ds),{})
    assert draft.guide['stale_dates']==['2027-04-04']
    assert [d['date'] for d in draft.guide['days']]==['2027-04-03','2027-04-05']


def test_actual_guide_task_checkpoints_formal_and_never_changes_itinerary(monkeypatch):
    from copy import deepcopy
    from app.api import trips
    from app.schemas import TripInput
    from app.services.constraints import encode
    ds=days();body=encode(ds)
    formal=SimpleNamespace(confirmed_at=True,input_revision=1,revision=2,days=deepcopy(body),guide=None)
    draft=SimpleNamespace(input_revision=1,revision=2,days=deepcopy(body),guide=None)
    task=SimpleNamespace(id='job',status='guide',result={})
    trip=SimpleNamespace(id='trip',input_revision=1)
    class DB:
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def scalar(self,statement):return task
        def scalars(self,statement):return []
        def get(self,*args):return draft
    class Sessions:
        def __call__(self):return DB()
        def begin(self):return DB()
    monkeypatch.setattr(trips,'SessionLocal',Sessions())
    monkeypatch.setattr(trips,'trip_or_404',lambda *a,**kw:trip)
    def confirmed(db,t,data,**kwargs):
        assert data.revision==formal.revision and data.input_revision==formal.input_revision
        return formal
    monkeypatch.setattr(trips,'confirmed_snapshot',confirmed)
    statuses=[]
    def set_job(key,status,result):task.status=status;task.result=result;statuses.append((status,result))
    monkeypatch.setattr(trips,'set_job',set_job)
    inputs=TripInput(name='测试',city='成都',first=ds[0].date,last=ds[-1].date)
    request=GuideRequest(input_revision=1,revision=2)
    places={a.id:dict(id=a.id,name='历史公园'+a.id,aliases=[]) for d in ds for a in d.activities}
    model=AI(['2027-04-04'])
    asyncio.run(trips.execute_guide(SimpleNamespace(state=SimpleNamespace()),'owner','trip','job',request,inputs,ds,{'routes':{},'issues':[]},places,model))
    assert task.status=='guide_failed' and len(formal.guide['days'])==2
    assert draft.guide==formal.guide and formal.days==body and draft.days==body
    assert any(s=='guide' and r['completed_days']==1 for s,r in statuses)
    task.status='guide';retry=AI()
    asyncio.run(trips.execute_guide(SimpleNamespace(state=SimpleNamespace()),'owner','trip','job',request,inputs,ds,{'routes':{},'issues':[]},places,retry))
    assert task.status=='completed' and retry.calls==['2027-04-04']
    assert formal.guide['stale_dates']==[] and formal.days==body


def test_same_version_guide_request_reuses_running_job(monkeypatch):
    from app.api import trips
    trip=SimpleNamespace(id='trip',input_revision=1)
    formal=SimpleNamespace(confirmed_at=True,input_revision=1,revision=2)
    running=SimpleNamespace(id='existing',input_revision=1,revision=2,status='guide',result={'task_type':'guide','completed_days':1})
    monkeypatch.setattr(trips,'trip_or_404',lambda *a,**kw:trip)
    monkeypatch.setattr(trips,'confirmed_snapshot',lambda *a,**kw:formal)
    db=SimpleNamespace(scalars=lambda *a:[running])
    result=asyncio.run(trips.queue_job(None,db,'owner','trip',GuideRequest(input_revision=1,revision=2),True))
    assert result['id']=='existing' and result['result']['completed_days']==1
