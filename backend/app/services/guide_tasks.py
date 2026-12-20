"""Per-day confirmed-itinerary guides with resumable, bounded generation."""
import asyncio
from copy import deepcopy
from app.services.constraints import digest
from app.agents.guide import generate_guide
from app.integrations.providers import ProviderError,TaskBudgetError
from app.services.generation_trace import emit
from pydantic import ValidationError


def day_digests(days):return {str(d.date):digest(d.model_dump(mode='json')) for d in days}


def retained_guide(previous,days):
    previous=previous or {};fingerprints=day_digests(days);saved=previous.get('day_digests',{})
    actual={str(d.date):d for d in days};kept=[]
    for entry in previous.get('days',[]):
        when=entry['date']
        if when in actual and when not in previous.get('stale_dates',[]) and (saved.get(when)==fingerprints[when] or not saved and previous.get('itinerary_digest')==digest([d.model_dump(mode='json') for d in days])):kept.append(entry)
    return dict(days=kept,sources=previous.get('sources',[]),day_digests={d['date']:fingerprints[d['date']] for d in kept},
                stale_dates=[k for k in fingerprints if k not in {d['date'] for d in kept}],itinerary_digest=digest([d.model_dump(mode='json') for d in days]))


def merge_guide(previous,part,days):
    result=retained_guide(previous,days);by_date={d['date']:d for d in result['days']}
    by_date.update({d['date']:d for d in part['days']})
    result['days']=[by_date[k] for k in sorted(by_date)]
    result['day_digests']= {k:v for k,v in day_digests(days).items() if k in by_date}
    result['stale_dates']=[str(d.date) for d in days if str(d.date) not in by_date]
    sources={s['id']:s for s in [*result['sources'],*part.get('sources',[])]}
    cited={ref for d in result['days'] for a in d['visits'] for ref in a.get('citations',[])}
    result['sources']=[s for key,s in sources.items() if key in cited]
    return result


async def generate_days(ai,days,report,places,load_sources,checkpoint,progress,previous=None,preferences=None,scope=()):
    result=retained_guide(previous,days);done={d['date'] for d in result['days']};failed={}
    todo=[d for d in days if str(d.date) not in done and (not scope or d.date in scope)]
    semaphore=asyncio.Semaphore(2)
    obsolete=asyncio.Event()
    async def one(day):
        when=str(day.date)
        async with semaphore:
            if obsolete.is_set():failed[when]='已确认版本已变化';return
            try:sources=await load_sources(day)
            except Exception as error:
                emit('guide.source_failure',date=when,reason=str(error));sources=[]
            local_report=dict(routes={k:v for k,v in report.get('routes',{}).items() if k.startswith(when+'/')},
                issues=[{f:i.get(f) for f in ('code','date','place_id','message')} for i in report.get('issues',[]) if i.get('date')==when][:12])
            for attempt in range(2):
                try:
                    part=await generate_guide(ai,[day],local_report,sources,places={a.id:places.get(a.id,{}).get('name',a.id) for a in day.activities if a.kind=='visit'},preferences=preferences)
                    if any(i['code'] in {'opening_unknown','booking','place_verification','campus_access'} for i in local_report['issues']) and not any(s.get('verified') for s in sources):
                        for entry in part['days']:
                            notice='开放、票价、预约及访客限制仍需以官方最新公告核实。'
                            entry['notes']=list(dict.fromkeys([notice,*entry['notes']]))[:8]
                    if not await checkpoint(part):
                        obsolete.set();failed[when]='已确认版本已变化';emit('guide.stale_result_rejected',date=when);return
                    # No awaits during merge: independent day completions cannot overwrite each other.
                    merged=merge_guide(result,part,days);result.clear();result.update(merged);done.add(when);failed.pop(when,None)
                    emit('guide.day_completed',date=when,attempt=attempt+1)
                    await progress(len(done),len(days),dict(failed))
                    return
                except (ProviderError,ValidationError,TimeoutError) as error:
                    failed[when]=str(error)
                    emit('guide.day_failed',date=when,attempt=attempt+1,reason=str(error))
                    if isinstance(error,TaskBudgetError):break
            await progress(len(done),len(days),dict(failed))
    await progress(len(done),len(days),{})
    await asyncio.gather(*(one(d) for d in todo))
    # A day that succeeded on retry must not remain in the failed list.
    failed={k:v for k,v in failed.items() if k not in done}
    return result,failed
