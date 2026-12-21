"""PoC-01: raw AI / candidate-first / autonomous pipeline."""
import asyncio
import copy
import json
import os
import re
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from experiments.common import (Environment, base_parser, catalog, check_args, run_directory,
                                trial_order, trips, write_csv, write_json, ROOT)
from app.agents.autonomous import PLAN_PROMPT, generate_autonomous
from app.schemas import Activity, Day, ProposedPlan
from app.schemas import Facts
from app.services.constraints import encode, leg_key, validate
from app.services.meals import meal_issues
from app.services.travel_quality import interest_match
from app.services import recommendations
from app.services.service_cache import PublicCache
from app.rag import web
from app.agents.planning import distance_km


def context(trip):
    return dict(trip=trip.model_dump(mode='json'), dates=[str(d) for d in trip.dates],
                specified_places=[], daily_windows={str(d): dict(start=f'{trip.window(d)[0]//60:02}:{trip.window(d)[0]%60:02}',
                    end=f'{trip.window(d)[1]//60:02}:{trip.window(d)[1]%60:02}') for d in trip.dates})


def evaluation_modes(trip, first, second):
    """Uniform policy for all arms, matching the prototype's short-trip preference."""
    distance = distance_km(first,second)
    modes = list(dict.fromkeys([trip.mode,*trip.alternative_modes]))
    if trip.mode == 'transit' and distance <= 1 and not re.search('不能步行|禁止步行|不步行|无障碍|轮椅|行动不便',trip.request):
        modes = list(dict.fromkeys(['walking',*modes]))
    if distance <= 2 and 'walking' in modes:
        modes = ['walking',*[m for m in modes if m != 'walking']]
    return modes


async def evaluation_route(env, trip, day, departure, first, second):
    if first['poi_id'] == second['poi_id']:
        return dict(minutes=0,distance=0,source='same_poi',verified=True,mode=trip.mode)
    choices = []
    for mode in evaluation_modes(trip,first['coordinates'],second['coordinates']):
        try:
            route = await env.amap.route(trip.city,mode,day,departure,first['coordinates'],second['coordinates'])
        except Exception:
            continue
        if route and route.get('minutes') is not None:
            choices.append({**route,'mode':mode})
        if choices and choices[-1]['minutes'] < 60:
            break
    return min(choices,key=lambda r:r['minutes']) if choices else None


def opening_evidence(env, trip, places):
    result = {}
    for row in getattr(env, 'evidence', []):
        if row.get('city') != trip.city or row.get('verified') is not True:
            continue
        facts = Facts.model_validate(row['facts']).model_dump(mode='json')
        if not row.get('source', '').startswith('https://') or not row.get('checked_at'):
            raise ValueError('Evidence requires HTTPS source and checked_at')
        for key, place in places.items():
            if row['name'] not in [place['name'], *place.get('aliases',[])]:
                continue
            for when in trip.dates:
                if row['valid_from'] <= str(when) <= row['valid_to']:
                    result.setdefault((str(when), key), []).append(dict(source=row['source'],version=row.get('version',1),facts=facts))
    return result


async def candidate_pool(env, trip):
    # Controlled reconstruction of the candidate-first baseline, not an exact old release.
    pool = [copy.deepcopy(p) for p in env.records if p['city'] == trip.city]
    recommendations.CACHE = PublicCache()
    extras = await recommendations.recommend(env.state, trip.city, trip.interests, trip.request, pool, phase='all')
    for hit in extras:
        if not any(p.get('map_poi') == hit['poi_id'] for p in pool):
            pool.append(dict(id='candidate-'+hit['poi_id'], name=hit['name'], city=trip.city,
                             map_poi=hit['poi_id'], category=hit.get('poi_type',''), aliases=[],
                             minimum_stay=30, suggested_stay=90))
    return pool[:30]


class RestrictedModel:
    def __init__(self, model, pool):
        self.model, self.pool = model, pool

    async def invoke(self, purpose, instructions, payload):
        payload = {**payload, 'candidate_pool': self.pool}
        return await self.model.invoke(purpose, instructions + '\n本实验仅可从candidate_pool选择地点，不得推荐池外地点。', payload)

    def statistics(self):
        return self.model.statistics() if hasattr(self.model, 'statistics') else {}


async def generate(env, trip, method):
    if method == 'A':
        raw = await env.ai.invoke('initial_plan', PLAN_PROMPT, context(trip))
        # Raw response is preserved even if it later fails schema validation.
        return dict(proposal=raw)
    pool = await candidate_pool(env, trip) if method == 'B' else []
    allowed = {n for p in pool for n in [p['name'], *p.get('aliases', [])]}
    resolved_places = {}
    async def resolve(item):
        if method == 'B' and (item.location_name or item.name) not in allowed:
            from app.integrations.providers import ProviderError
            raise ProviderError('候选白名单外地点')
        record, hit = await env.resolve(trip.city, item)
        resolved_places[record['id']] = record
        return record, hit
    model = RestrictedModel(env.ai, pool) if method == 'B' else env.ai
    async def supplement(places, conflicts):
        ids = {i.get('place_id') for i in conflicts if i['code'] in {'opening','opening_unknown','time_intent'}}
        targets = [p for key,p in places.items() if key in ids][:4]
        if not targets:
            return []
        try:
            sources, _ = await asyncio.wait_for(web.search(env.client, trip.city, targets), 12)
            return [{**s, 'verified':False, 'text':s['text'][:500]} for s in sources[:8]]
        except Exception:
            return []
    # B and C inherit the same repair limit and model budgets (default: two rounds).
    days, report = await generate_autonomous(env.amap, model, trip, {}, [], [], resolve,
                                           lambda places: opening_evidence(env,trip,places),
                                           supplement=supplement if method == 'C' else None)
    report['activity_places'] = {**resolved_places, **report.get('activity_places', {})}
    return dict(days=encode(days) if days is not None else None, report=report,
                candidate_pool=pool if method == 'B' else None)


async def evaluate(env, trip, output):
    """Same independent checks for every method, without scheduling or repair."""
    places, locations, days = {}, {}, []
    matched = total = 0
    if 'proposal' in output:
        plan = ProposedPlan.model_validate(output['proposal'])
        for day in plan.days:
            activities = []
            for i, item in enumerate(day.activities):
                if item.activity_type == 'transport':
                    continue
                key = f'rest-{day.date}-{i}'
                visit = item.activity_type == 'sightseeing' or bool(item.location_name)
                if visit:
                    key = f'pending-{day.date}-{i}'
                    total += 1
                    try:
                        p, hit = await env.resolve(trip.city, item)
                        key = p['id']; places[key], locations[key] = p, hit
                        matched += 1
                    except Exception:
                        places[key] = dict(id=key, name=item.location_name or item.name, aliases=[],
                            city=trip.city, category='待核实', minimum_stay=30, suggested_stay=90)
                activities.append(Activity(id=key, kind='visit' if visit else 'rest',
                                           start=item.suggested_start, end=item.suggested_end, note=item.name if not visit else ''))
            days.append(Day(date=day.date, activities=activities))
    else:
        if output.get('days') is None:
            return dict(status='generation_failed', matched_rate=None, hard_conflicts=None,
                        executable=False, basic_constraints_pass=False, issues=[]), []
        days = [Day.model_validate(d) for d in output['days']]
        source = output.get('report', {}).get('activity_places', {})
        for day in days:
            for item in day.activities:
                if item.kind != 'visit':
                    continue
                total += 1
                original = source.get(item.id)
                if not original:
                    raise ValueError('Generated visit has no name metadata')
                places[item.id] = copy.deepcopy(original)
                try:
                    _, hit = await env.resolve(trip.city, SimpleNamespace(name=original['name'], location_name='', district=''))
                    locations[item.id] = hit
                    matched += 1
                except Exception:
                    pass
    routes = {}
    for day in days:
        visits = sorted((a for a in day.activities if a.kind == 'visit'), key=lambda a:a.start)
        for a, b in zip(visits, visits[1:]):
            if a.id not in locations or b.id not in locations:
                continue
            try:
                route = await evaluation_route(env,trip,day.date,a.end,locations[a.id],locations[b.id])
                if route:
                    routes[leg_key(day.date, a.id, b.id)] = route
            except Exception:
                pass
    # Neither model claims nor POI coordinates are opening-hours evidence.
    report = validate(trip, days, places, opening_evidence(env,trip,places), routes, locations)
    counts = Counter(i['code'] for i in report['issues'])
    hard = sum(i['severity'] == 'error' for i in report['issues'])
    metrics = dict(status=report['status'], matched_rate=matched/total if total else None,
        matched_visits=matched, total_visits=total, duplicate_count=counts['duplicate'],
        overlap_count=counts['overlap'], traffic_conflicts=counts['travel'], hard_conflicts=hard,
        basic_constraints_pass=bool(total) and not hard and matched == total,
        executable=bool(total) and report['status'] == 'valid',
        interest_coverage_proxy=sum(any(interest_match(p, [topic]) for p in places.values()) for topic in trip.interests)/len(trip.interests) if trip.interests else None,
        meal_warnings=sum(len(meal_issues(trip,d)) for d in days), issues=report['issues'],
        _place_names={key:p['name'] for key,p in places.items()})
    return metrics, encode(days)


def quota_interrupted(data):
    for field in ('generation_events','evaluation_events'):
        for event in data.get(field,[]):
            error = (event.get('body') or {}).get('error')
            if isinstance(error,dict) and 'arrearage' in (str(error.get('code',''))+' '+str(error.get('type',''))).lower():
                return True
    return False


def prepare_resume(args):
    """Restore the original experiment settings; only resource failures are retried."""
    import hashlib
    source = Path(args.resume_from).resolve()
    manifest = json.loads((source/'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('experiment')!='poc01':
        raise ValueError('Resume source is not PoC-01')
    changed = [name for name,expected in manifest['source_hashes'].items()
        if (name.startswith('backend') or name.replace('\\','/') in ('experiments/common.py','experiments/recommendation.py'))
        and (not (ROOT/name).exists() or hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=expected)]
    if changed:
        raise ValueError('Planning dependencies changed; cannot merge runs: '+', '.join(changed))
    dry = args.dry_run
    for key,value in manifest['config'].items():
        if key not in ('resume_from','dry_run'):setattr(args,key,value)
    args.resume_from, args.dry_run = str(source),dry
    for key,expected in manifest.get('runtime_limits',{}).items():
        if os.getenv(key,expected)!=expected:
            raise ValueError('Runtime budget changed: '+key)
    saved, retry = {}, []
    cases = args.cases or list(trips(args.first_date))
    for case,method,repeat in trial_order(cases,args.repeats,args.seed):
        key = f'{case}-{method}-{repeat}'
        file = source/f'{key}.json'
        if not file.exists():retry.append(key);continue
        data = json.loads(file.read_text(encoding='utf-8'))
        if data.get('summary',{}).get('trial')!=key:
            raise ValueError('Trial metadata mismatch: '+key)
        if quota_interrupted(data):retry.append(key)
        else:saved[key]=data
    print('Keep:',len(saved),'Retry:',len(retry),flush=True)
    print('Retry trials:',', '.join(retry) or '(none)',flush=True)
    return source,saved,retry


async def run_trial(records,evidence,args,trip,key,case,method,repeat):
    env = Environment(records, args.live)
    env.evidence = evidence
    output, error = {}, None
    start = time.perf_counter()
    try:
        output = await asyncio.wait_for(generate(env,trip,method),args.timeout)
    except Exception as exc:
        error = type(exc).__name__+': '+str(exc)
    elapsed = time.perf_counter()-start
    row = dict(trial=key,case=case,method=method,repeat=repeat,mode='LIVE' if args.live else 'MOCK_SMOKE',
               generation_seconds=elapsed,generation_error=error,**env.stats.metrics(not args.live))
    await env.close()
    reviewer = Environment(records,args.live)
    reviewer.evidence = evidence
    evaluation,evaluated_days,eval_error = {},[],None
    start = time.perf_counter()
    try:
        if error:
            evaluation = dict(status='generation_failed',executable=False,basic_constraints_pass=False)
        else:
            evaluation,evaluated_days = await asyncio.wait_for(evaluate(reviewer,trip,output),args.timeout)
    except Exception as exc:
        eval_error = type(exc).__name__+': '+str(exc)
        evaluation = dict(status='evaluation_failed',executable=False,basic_constraints_pass=False)
    row.update(evaluation_seconds=time.perf_counter()-start,evaluation_error=eval_error,
        **{k:v for k,v in evaluation.items() if k not in {'issues','_place_names'}},
        **{'evaluation_'+k:v for k,v in reviewer.stats.metrics(not args.live).items()})
    result = dict(summary=row,output=output,evaluation=evaluation,evaluated_days=evaluated_days,
                  generation_events=env.stats.events,evaluation_events=reviewer.stats.events)
    await reviewer.close()
    return result


async def main(args):
    source,saved,retry = None,{},[]
    if getattr(args,'resume_from',None):
        source,saved,retry = prepare_resume(args)
        if args.dry_run or not retry:
            return
    elif getattr(args,'dry_run',False):
        raise ValueError('--dry-run requires --resume-from')
    check_args(args)
    records = json.loads((source/'catalog.json').read_text(encoding='utf-8')) if source else catalog(args.snapshot)
    cases = trips(args.first_date)
    selected = args.cases or list(cases)
    if set(selected) - cases.keys():
        raise ValueError('Unknown case ID')
    target = run_directory('poc01', args)
    if source:
        write_json(target/'resume.json',dict(source=str(source),reason='account_arrearage_or_missing_trial',
            preserved_trials=list(saved),retried_trials=retry,
            note='Original attempt files are unchanged; report the interruption and replacement attempts.'))
    write_json(target/'cases.json', {k:cases[k].model_dump(mode='json') for k in selected})
    write_json(target/'catalog.json', records)
    evidence = json.loads((source/'opening_evidence.json').read_text(encoding='utf-8')) if source else (json.loads(Path(args.evidence).read_text(encoding='utf-8')) if args.evidence else [])
    write_json(target/'opening_evidence.json',evidence)
    rows = []
    order = trial_order(selected, args.repeats, args.seed)
    import random
    blind_ids = list(range(1,len(order)+1)); random.Random(args.seed+2).shuffle(blind_ids)
    blind_rows, rating_rows, blind_mapping = [], [], {}
    for (case, method, repeat), blind in zip(order,blind_ids):
        key = f'{case}-{method}-{repeat}'
        result = saved[key] if key in saved else await run_trial(records,evidence,args,cases[case],key,case,method,repeat)
        row,output,evaluation,evaluated_days = (result[k] for k in ('summary','output','evaluation','evaluated_days'))
        write_json(target/f'{key}.json',result)
        blind_key = f'I{blind:03}'
        blind_mapping[blind_key] = key
        names = evaluation.get('_place_names',{})
        display = [{**d,'activities':[{k:v for k,v in a.items() if k not in {'id','locked','note'}} |
                    {'name':names.get(a['id'],a.get('note') or '休息')} for a in d['activities']]} for d in evaluated_days]
        blind_rows.append(dict(blind_id=blind_key,case=case,requirements=cases[case].model_dump(mode='json'),
                               days=display, available=bool(display)))
        rating_rows.append(dict(blind_id=blind_key,case=case,available=bool(display),
            rater1_interest_1_5='',rater2_interest_1_5='',rater1_pace_1_5='',rater2_pace_1_5='',
            final_interest_1_5='',final_pace_1_5='',notes=''))
        write_json(target/'blind_mapping.private.json',blind_mapping)
        write_json(target/'blind_itineraries.json',sorted(blind_rows,key=lambda r:r['blind_id']))
        write_csv(target/'human_ratings.csv',sorted(rating_rows,key=lambda r:r['blind_id']))
        rows.append(row)
        write_csv(target/'results.csv', rows)
        print(key, row.get('status'), flush=True)
    print(target)


if __name__ == '__main__':
    parser = base_parser(__doc__)
    parser.add_argument('--first-date', default='2027-04-05')
    parser.add_argument('--evidence', help='Optional independently collected verified opening evidence JSON')
    parser.add_argument('--resume-from', help='Preserve existing trials and retry only Arrearage or missing samples into a new directory')
    parser.add_argument('--dry-run', action='store_true', help='List resume selection without any API calls')
    asyncio.run(main(parser.parse_args()))
