"""Replay a saved campus AI baseline against its existing Amap responses; no network."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from experiments.common import Environment, catalog, write_json
from experiments.recommendation import generate
from app.integrations.providers import Amap


async def replay(source,output):
    saved = json.loads(Path(source).read_text(encoding='utf-8'))
    raw = saved['output']['raw']
    bodies = [e['body'] for e in saved['events'] if isinstance(e.get('body'),dict) and 'pois' in e['body']]
    # This replay deliberately only supports the recorded one-search-per-name
    # campus experiment. Refuse to guess missing or compound-query mappings.
    if len(bodies)!=len(raw['places']):
        raise ValueError('Recorded response/name counts differ; cannot safely replay')
    names = [p['name'] for p in raw['places']]
    if not all('大学' in n or '学院' in n for n in names):
        raise ValueError('Replay supports campus-only samples')
    lookups = dict(zip(names,bodies))
    class AI:
        async def invoke(self,*args,**kwargs): return raw
    class Map:
        async def search(self,city,name,*,poi_types=None):
            return Amap.city_hits(lookups[name],'recorded_replay',city)
    env = SimpleNamespace(records=catalog(),ai=AI(),amap=Map())
    result = await generate(env,'成都',[],'想逛大学','B',10)
    write_json(output,dict(mode='RECORDED_REPLAY_NOT_NEW_LIVE_RUN',source=str(source),
        original_count=len(saved['output']['places']),replayed_count=len(result['places']),output=result,
        caveat='Reuses original search responses, not a replay of typed-query latency or new model output'))
    print('original:',len(saved['output']['places']),'replayed:',len(result['places']),flush=True)


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--output',default='output/poc/preexperiment-review/campus-replay.json')
    args=parser.parse_args()
    asyncio.run(replay(args.source,args.output))
