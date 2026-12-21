from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import os
import subprocess
import sys
import time
from collections import Counter
from datetime import date, timedelta, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

import httpx
from dotenv import load_dotenv
from app.integrations.providers import Amap, Bailian, ProviderError, TaskModel
from app.schemas import TripInput

load_dotenv(ROOT / '.env')


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding='utf-8')


def redact(value):
    data = json.dumps(value, ensure_ascii=False)
    for key in ('DASHSCOPE_API_KEY','AMAP_WEB_SERVICE_KEY','TAVILY_API_KEY','POSTGRES_PASSWORD'):
        secret = os.getenv(key, '')
        if secret:
            data = data.replace(secret, '[REDACTED]')
    return json.loads(data)


def write_csv(path, rows):
    rows = list(rows)
    if not rows:
        return
    with Path(path).open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in row.items()})


def catalog(snapshot=None):
    if snapshot:
        return json.loads(Path(snapshot).read_text(encoding='utf-8'))
    return [row['place'] for path in sorted((ROOT / 'data').glob('*-catalog.json'))
            for row in json.loads(path.read_text(encoding='utf-8'))]


def trips(first='2027-04-05'):
    start = date.fromisoformat(first)
    specs = [('成都', 3, ['历史文化'], 'relaxed'), ('成都', 5, ['城市漫步'], 'balanced'),
             ('成都', 7, ['茶与美食', '大学', '历史文化'], 'packed'),
             ('上海', 3, ['城市建筑', '自然风光'], 'balanced')]
    return {f'T{i}': TripInput(name=f'PoC-T{i}', city=city, first=start,
            last=start + timedelta(days=n-1), interests=interests, style=style)
            for i, (city, n, interests, style) in enumerate(specs, 1)}


INTERESTS = [(['历史文化'], ''), (['自然风光'], ''), (['历史文化', '茶与美食'], ''),
             ([], '想逛大学'), (['城市漫步', '大学', '自然风光'], ''),
             ([], '小众建筑、适合拍照的老街'),
             (['历史文化', '城市漫步'], '喜欢历史街区和本地生活，不喜欢以购物为主的商业景点'),
             ([], '适合安静阅读和喝茶的地方')]


class Recorder:
    def __init__(self):
        self.events = []
        self.calls = Counter()
        self.input_tokens = self.output_tokens = 0
        self.usage_responses = 0

    async def request(self, request):
        host = request.url.host
        service = 'amap' if 'amap.com' in host else 'tavily' if 'tavily.com' in host else 'ai'
        self.calls[service] += 1
        # Do not save request URLs, query strings, headers, credentials or environment.
        self.events.append({'service': service, 'path': request.url.path, 'kind': 'request', 'at': time.time()})
        if service == 'ai':
            try:
                self.events[-1]['body'] = redact(json.loads(request.content))
            except (ValueError, UnicodeError):
                pass

    async def response(self, response):
        await response.aread()
        try:
            body = response.json()
        except ValueError:
            body = None
        event = {'kind': 'response', 'status': response.status_code, 'at': time.time()}
        if isinstance(body, dict):
            usage = body.get('usage', {})
            if isinstance(usage.get('prompt_tokens'), int) and isinstance(usage.get('completion_tokens'), int):
                self.input_tokens += usage['prompt_tokens']
                self.output_tokens += usage['completion_tokens']
                self.usage_responses += 1
            # Preserve public API evidence and model output, never echoed headers/URLs.
            event['body'] = redact(body)
        self.events.append(event)

    def metrics(self, mock=False):
        return dict(ai_calls=self.calls['ai'], amap_calls=self.calls['amap'], tavily_calls=self.calls['tavily'],
                    input_tokens=self.input_tokens if self.usage_responses else None,
                    output_tokens=self.output_tokens if self.usage_responses else None,
                    token_usage_complete=not mock and self.usage_responses == self.calls['ai'])


class MockMap:
    """Synthetic coordinates/traffic for runner verification only."""
    def __init__(self, records, stats):
        self.records, self.stats = records, stats
        self.search_requests = []

    def hit(self, p):
        n = int(hashlib.sha256(p['name'].encode()).hexdigest()[:6], 16)
        return dict(poi_id=p.get('map_poi') or p['id'], name=p['name'], city=p['city'],
                    coordinates=[104 + n % 100 / 1000, 30 + n % 80 / 1000],
                    district='模拟行政区', poi_type=p.get('category', '风景名胜'),
                    source='amap', business_status='open')

    async def search(self, city, keyword, *, poi_types=None):
        self.stats.calls['amap'] += 1
        self.search_requests.append(dict(city=city,keyword=keyword,poi_types=poi_types))
        hits = [self.hit(p) for p in self.records if p['city'] == city]
        if poi_types == '高等院校':
            hits = [h for h in hits if '高等院校' in h['poi_type']]
        return hits[:12]

    async def verify_proposal(self, city, name, *args, **kwargs):
        self.stats.calls['amap'] += 1
        matches = [p for p in self.records if p['city'] == city and name in [p['name'], *p.get('aliases', [])]]
        return self.hit(matches[0]) if len(matches) == 1 else None

    async def route(self, *args):
        self.stats.calls['amap'] += 1
        return dict(minutes=20, distance=2000, source='amap', verified=True, lines=[])


class MockAI:
    def __init__(self, records, stats):
        self.records, self.stats = records, stats

    async def invoke(self, purpose, instructions, payload, **kwargs):
        self.stats.calls['ai'] += 1
        city = payload.get('trip', {}).get('city') or payload.get('city', '成都')
        candidates = payload.get('candidate_pool') or [p for p in self.records if p['city'] == city]
        if purpose == 'recommendation_extract':
            return {'places': []}
        if purpose == 'poc_recommendation':
            return {'places': [{'name': p['name'], 'reason': '模拟推荐'} for p in candidates[:10]]}
        days = []
        for index, when in enumerate(payload['dates']):
            places = [candidates[(index*2+j) % len(candidates)] for j in range(2)]
            activities = [dict(name=p['name'], activity_type='sightseeing', suggested_start=s,
                               suggested_end=e, preferred_duration_minutes=e-s, minimum_duration_minutes=60)
                          for p, s, e in zip(places, (540, 810), (720, 1020))]
            activities.insert(1, dict(name='午餐', activity_type='meal', suggested_start=720,
                                     suggested_end=765, preferred_duration_minutes=45, minimum_duration_minutes=45))
            days.append(dict(date=when, theme='模拟流程', activities=activities))
        return {'days': days}


class ExperimentTaskModel(TaskModel):
    """Keep shared production budgets while supporting recommendation timeouts."""
    async def invoke(self, purpose, instructions, payload, *, timeout=None):
        if timeout is None:
            return await super().invoke(purpose,instructions,payload)
        budget = self.guide_budget if purpose == 'guide' else self.budget
        return await self.provider.invoke(purpose,instructions,payload,timeout=timeout,budget=budget)


class Environment:
    def __init__(self, records, live=False):
        records = [dict(p) for p in records]
        if not live:
            # Explicitly fictional extra POIs exercise non-classic recommendation paths.
            for city in ('成都', '上海'):
                for index, (name, category) in enumerate((('模拟历史博物馆', '博物馆'), ('模拟湿地公园', '风景名胜;公园'), ('模拟大学', '科教文化服务;高等院校'), ('模拟老字号茶馆', '茶馆'))):
                    records.insert(0, dict(id=f'mock-{city}-{index}', name=name, city=city,
                        category=category, aliases=[], minimum_stay=30, suggested_stay=90))
        self.records, self.live = records, live
        self.stats = Recorder()
        # Hard network prohibition in smoke mode, including optional web fallback.
        transport = None if live else httpx.MockTransport(lambda request: httpx.Response(200, json={'results': []}))
        self.client = httpx.AsyncClient(transport=transport, trust_env=False,
                    event_hooks={'request': [self.stats.request], 'response': [self.stats.response]})
        self.amap = Amap(self.client) if live else MockMap(records, self.stats)
        self.ai = ExperimentTaskModel(Bailian(self.client)) if live else MockAI(records, self.stats)
        self.state = SimpleNamespace(client=self.client, amap=self.amap, ai=self.ai)

    async def close(self):
        await self.client.aclose()

    async def resolve(self, city, item):
        hit = await self.amap.verify_proposal(city, item.location_name or item.name,
                                             item.district, district_strict=False)
        if not hit:
            raise ProviderError('地点身份未核实')
        key = 'poc-' + hashlib.sha256((city + hit['poi_id']).encode()).hexdigest()[:20]
        p = dict(id=key, name=hit['name'], city=city, category=hit.get('poi_type', ''),
                 aliases=[], map_poi=hit['poi_id'], minimum_stay=30, suggested_stay=90)
        return p, hit


def run_directory(name, args):
    target = Path(args.output) / f'{name}-{datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")}-{os.getpid()}'
    target.mkdir(parents=True, exist_ok=False)
    version = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True)
    dirty = subprocess.run(['git', 'status', '--porcelain'], cwd=ROOT, capture_output=True, text=True)
    source_files = [*Path(__file__).parent.glob('*.py'), *(ROOT/'backend'/'app').rglob('*.py')]
    hashes = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}
    write_json(target/'manifest.json', dict(experiment=name, protocol_revision=3, mode='LIVE' if args.live else 'MOCK_SMOKE',
        config=vars(args), git_commit=version.stdout.strip(), git_dirty=bool(dirty.stdout.strip()),
        python=sys.version, source_hashes=hashes, model=os.getenv('DASHSCOPE_MODEL') or 'qwen4-35b-a3b',
        runtime_limits={key:os.getenv(key, default) for key,default in (
            ('TRIPWISE_AI_TOKEN_BUDGET','65000'),('TRIPWISE_AI_MAX_CALLS','4'),('TRIPWISE_AI_REPAIR_ROUNDS','2'))},
        cache_policy='fresh provider and recommendation caches per trial; no cross-trial cache',
        seed=args.seed, dataset='snapshot' if args.snapshot else 'repository seed catalog'))
    return target


def base_parser(description):
    import argparse
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--live', action='store_true', help='Use paid/external APIs; default is offline smoke only')
    parser.add_argument('--repeats', type=int, default=1)
    parser.add_argument('--cases', nargs='+', help='Case IDs, e.g. T1 T3')
    parser.add_argument('--seed', type=int, default=20261220)
    parser.add_argument('--snapshot', help='Read-only exported Place list; default: seed catalogs')
    parser.add_argument('--output', default=str(ROOT/'output'/'poc'))
    parser.add_argument('--timeout', type=float, default=360)
    return parser


def check_args(args):
    if args.repeats < 1 or args.timeout <= 0:
        raise ValueError('repeats and timeout must be positive')
    if args.live:
        required = ['DASHSCOPE_API_KEY', 'AMAP_WEB_SERVICE_KEY', 'TAVILY_API_KEY']
        missing = [key for key in required if not os.getenv(key)]
        if missing:
            raise ValueError('Live experiments require: ' + ', '.join(missing))


def trial_order(cases, repeats, seed):
    import random
    rng = random.Random(seed)
    result = []
    for repeat in range(1, repeats+1):
        for case in cases:
            methods = list('ABC')
            rng.shuffle(methods)
            result.extend((case, method, repeat) for method in methods)
    return result
