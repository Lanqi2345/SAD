"""PoC-02: keyword retrieval / AI suggestions / hybrid retrieval."""
import asyncio
import re
import time

from experiments.common import (Environment, INTERESTS, base_parser, catalog, check_args,
    run_directory, trial_order, write_csv, write_json)
from app.services import recommendations
from app.services.service_cache import PublicCache


async def verify_suggestion(env,city,name,topics):
    campus_request = any(re.search('大学|校园|高校',t) for t in topics)
    if campus_request and re.search('大学|学院',name):
        # Keep campus qualifiers. Generic poi_name drops parentheses and could
        # conflate distinct campuses, departments or entrances.
        normalize = lambda text: re.sub(r'[()（）\s]','',text)
        hits = await env.amap.search(city,name,poi_types='高等院校')
        matches = {h['poi_id']:h for h in hits if normalize(h['name'])==normalize(name)
                   and h.get('city',city).removesuffix('市')==city.removesuffix('市')
                   and recommendations.acceptable(h,topics)[0]}
        if len(matches)>1:
            raise ValueError('同名校园存在歧义')
        return next(iter(matches.values()),None)
    return await env.amap.verify_proposal(city,name,district_strict=False)


async def generate(env, city, interests, request, method, limit):
    local = [p for p in env.records if p['city'] == city]
    recommendations.CACHE = PublicCache()
    if method in ('A', 'C'):
        result = await recommendations.recommend(env.state, city, interests, request, local,
                                                 phase='map' if method == 'A' else 'all')
        return dict(places=result[:limit])
    raw = await env.ai.invoke('poc_recommendation',
        '根据城市、兴趣和排除要求推荐真实具体旅游地点。返回JSON {"places":[{"name":"标准地点名","reason":"推荐理由"}]}。最多返回limit项。',
        dict(city=city, interests=interests, request=request, limit=limit))
    hits, verification = [], []
    topics = recommendations.preference_topics(interests, request)
    for item in raw.get('places', [])[:limit]:
        try:
            hit = await verify_suggestion(env,city,item['name'],topics)
            verification.append(dict(name=item['name'],status='matched' if hit else 'unmatched',
                                     poi_id=hit['poi_id'] if hit else None))
            if hit:
                # Same quality/dedup/classic policy; do NOT equate keyword matches with AI relevance.
                hit['matched_interests'] = ['待人工评价']
                hits.append(hit)
        except Exception as error:
            verification.append(dict(name=item.get('name'),status='verification_failed',reason=str(error)))
    result = recommendations.rank_results(city, hits, [*topics, '待人工评价'], limit,
                                         exclusions=recommendations.excluded_terms(request))
    for hit in result:
        hit['matched_interests'] = []
        hit['recommendation_reason'] = 'AI推荐，相关性待人工评价'
    return dict(places=result, raw=raw, verification=verification)


async def main(args):
    check_args(args)
    if not 1 <= args.limit <= 12:
        raise ValueError('limit must be 1..12')
    cases = {f'T{i}':v for i,v in enumerate(INTERESTS, 1)}
    selected = args.cases or list(cases)
    if set(selected) - cases.keys():
        raise ValueError('Unknown case ID')
    records = catalog(args.snapshot)
    target = run_directory('poc02', args)
    write_json(target/'cases.json', {k:dict(city=args.city,interests=cases[k][0],request=cases[k][1]) for k in selected})
    write_json(target/'catalog.json', records)
    rows, labels = [], []
    import random
    rng = random.Random(args.seed+1)
    order = trial_order(selected, args.repeats, args.seed)
    blind_ids = list(range(1, len(order)+1)); rng.shuffle(blind_ids)
    mapping = {}
    for (case, method, repeat), blind in zip(order, blind_ids):
        key = f'{case}-{method}-{repeat}'
        blind_key = f'R{blind:03}'
        mapping[blind_key] = key
        env = Environment(records, args.live)
        interests, request = cases[case]
        output, error = {}, None
        start = time.perf_counter()
        try:
            output = await asyncio.wait_for(generate(env,args.city,interests,request,method,args.limit), args.timeout)
        except Exception as exc:
            error = type(exc).__name__ + ': ' + str(exc)
        items = output.get('places', [])
        row = dict(trial=key,case=case,method=method,repeat=repeat,mode='LIVE' if args.live else 'MOCK_SMOKE',
            response_seconds=time.perf_counter()-start, status='failed' if error else 'completed',
            error=error, valid_places=len(items), no_result=not items, **env.stats.metrics(not args.live))
        for index, item in enumerate(items, 1):
            labels.append(dict(blind_id=blind_key, case=case, rank=index, city=args.city,
                interests='、'.join(interests), request=request, poi_id=item['poi_id'], name=item['name'],
                poi_type=item.get('poi_type',''), rater1_relevant='',rater2_relevant='',
                rater1_excluded='',rater2_excluded='', covered_interests='', evidence='', final_relevant=''))
        write_json(target/f'{key}.json',dict(summary=row,output=output,events=env.stats.events))
        await env.close()
        rows.append(row)
        write_csv(target/'results.csv',rows)
        # Sort blind groups so output order does not disclose experimental execution order.
        write_csv(target/'human_ratings.csv',sorted(labels,key=lambda r:(r['blind_id'],r['rank'])))
        write_json(target/'blind_mapping.private.json',mapping)
        print(key,row['status'],len(items),flush=True)
    print(target)


if __name__ == '__main__':
    parser = base_parser(__doc__)
    parser.add_argument('--city', default='成都')
    parser.add_argument('--limit', type=int, default=10)
    asyncio.run(main(parser.parse_args()))
