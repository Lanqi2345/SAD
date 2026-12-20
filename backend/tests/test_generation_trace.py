import asyncio
import json
from types import SimpleNamespace

import httpx

from app.integrations.providers import Bailian
from app.services import generation_trace as trace


def records(root):
    return [json.loads(line) for path in root.glob('*/events.jsonl') for line in path.read_text(encoding='utf-8').splitlines()]


def test_off_by_default_creates_no_trace(tmp_path, monkeypatch):
    monkeypatch.setattr(trace, 'ROOT', tmp_path / 'generation')
    monkeypatch.delenv('TRIPWISE_DEBUG_TRACE', raising=False)
    @trace.generation_task
    async def task(*args):
        trace.emit('test', value='中文')
        return 42
    assert asyncio.run(task(None, None, None, 'one', {}, False)) == 42
    assert not (tmp_path / 'generation').exists()


def test_actual_messages_response_and_privacy(tmp_path, monkeypatch):
    monkeypatch.setattr(trace, 'ROOT', tmp_path)
    monkeypatch.setenv('TRIPWISE_DEBUG_TRACE', 'true')
    monkeypatch.setenv('DASHSCOPE_API_KEY', 'test-secret-credential')
    monkeypatch.setenv('DASHSCOPE_BASE_URL', 'https://dashscope.aliyuncs.com/compatible-mode/v1')
    sent = []
    def handle(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': '{"theme":"文化探索"}'}}]})
    @trace.generation_task
    async def task(*args):
        trace.emit('requirements', parsed={'style': 'packed', 'first': '2027-01-01', 'name': '私人行程标题', 'accommodation': '私人住址'})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            result = await Bailian(client).invoke('framework', '真实发送的系统指令', {'city': '成都', 'style': 'packed'})
        trace.emit('privacy', password='hidden-password', Authorization='hidden-header', cookie='hidden-cookie', text='a@example.com 13812345678 test-secret-credential 私人住址 私人行程标题')
        await asyncio.to_thread(trace.emit, 'thread_event', result=result)
        return result
    assert asyncio.run(task(None, None, None, 'one', {}, False)) == {'theme': '文化探索'}
    events = records(tmp_path)
    body = next(e['data']['body'] for e in events if e['event'] == 'ai.request')
    assert body == sent[0]  # Same complete messages/options actually passed to HTTP client.
    assert any(e['event'] == 'ai.response_raw' for e in events)
    assert any(e['event'] == 'thread_event' for e in events)
    raw = json.dumps(events, ensure_ascii=False)
    for secret in ('hidden-password', 'hidden-header', 'hidden-cookie', 'a@example.com', '13812345678', 'test-secret-credential', '私人住址', '私人行程标题'):
        assert secret not in raw


def test_concurrent_tasks_and_write_failure_do_not_change_results(tmp_path, monkeypatch):
    monkeypatch.setattr(trace, 'ROOT', tmp_path)
    monkeypatch.setenv('TRIPWISE_DEBUG_TRACE', '1')
    @trace.generation_task
    async def task(app, owner, trip_id, job_id, data, guide_only):
        await asyncio.sleep(0)
        trace.emit('identity', job=job_id)
        return job_id
    async def run():
        return await asyncio.gather(*(task(None, None, None, job, {}, False) for job in ('one', 'two')))
    assert asyncio.run(run()) == ['one', 'two']
    for path in tmp_path.glob('*/events.jsonl'):
        events = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        assert len({e['data']['job'] for e in events if e['event'] == 'identity'}) == 1
    def fail(*args):
        raise OSError('disk unavailable')
    monkeypatch.setattr(trace.Trace, 'emit', fail)
    assert asyncio.run(task(None, None, None, 'three', {}, False)) == 'three'


def test_trace_records_diff_and_preserves_exception(tmp_path, monkeypatch):
    from app.schemas import Activity, Day
    from datetime import date
    monkeypatch.setattr(trace, 'ROOT', tmp_path)
    monkeypatch.setenv('TRIPWISE_DEBUG_TRACE', '1')
    @trace.traced('schedule.example', 'days')
    def move(days):
        return [days[0].model_copy(update={'activities': []})]
    @trace.traced('failure')
    async def failure():
        raise ValueError('original failure')
    @trace.generation_task
    async def task(*args):
        days = [Day(date=date(2027, 1, 1), activities=[Activity(id='a', start=540, end=600)])]
        assert move(days)[0].activities == []
        try:
            await failure()
        except ValueError as error:
            assert str(error) == 'original failure'
    asyncio.run(task(None, None, None, 'one', {}, False))
    events = records(tmp_path)
    assert any(e['event'] == 'schedule.diff' and e['data']['removed'] for e in events)
    assert any(e['event'] == 'failure.error' for e in events)


def test_short_private_title_does_not_destroy_ids_and_dates(tmp_path, monkeypatch):
    monkeypatch.setattr(trace, 'ROOT', tmp_path)
    instance = trace.Trace('test')
    cleaned = instance.clean({'parsed': {'style': 'packed', 'first': '2026-12-23', 'name': '3'},
                              'id': 'amap-123abc', 'model': 'qwen4-35b-a3b'})
    assert cleaned['parsed']['name'] == '[REDACTED]'
    assert cleaned['parsed']['first'] == '2026-12-23'
    assert cleaned['id'] == 'amap-123abc' and cleaned['model'] == 'qwen4-35b-a3b'


def test_debug_preserves_token_statistics_but_redacts_actual_tokens(tmp_path,monkeypatch):
    monkeypatch.setattr(trace,'ROOT',tmp_path)
    monkeypatch.setenv('TRIPWISE_DEBUG_TRACE','true')
    with trace.trace_operation('stats'):
        trace.emit('stats',token_limit=20000,token_budget=18000,input_tokens=100,output_tokens=50,access_token='must-hide',password='must-hide')
    event=next(e for e in records(tmp_path) if e['event']=='stats')
    assert event['data']['token_limit']==20000 and event['data']['input_tokens']==100
    assert event['data']['access_token']=='[REDACTED]' and event['data']['password']=='[REDACTED]'
