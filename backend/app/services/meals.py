"""Shared meal windows; embedded breaks are not additional overlapping activities."""
from app.schemas import ProposedActivity

MEALS = ((720,780,"午餐"),(1020,1080,"晚餐"))
MEAL_MINUTES = 45


def meal_breaks(day):
    result=[]
    for start,end,label in MEALS:
        explicit=[a for a in day.activities if (a.kind=='rest' and (label in a.note or a.id.startswith('rest-'+('lunch' if label=='午餐' else 'dinner'))) or a.note.startswith(label+' ·'))
                  and a.start<end+15 and a.end>start-15]
        if explicit:
            a=explicit[0]
            result.append(dict(date=str(day.date),activity_id=a.id,label=label,start=a.start,end=a.end,embedded=False))
            continue
        candidates=[a for a in day.activities if a.kind=='visit' and a.end-a.start>=90 and min(a.end,end)-max(a.start,start)>=MEAL_MINUTES]
        if candidates:
            a=candidates[0]; at=max(start,a.start)
            result.append(dict(date=str(day.date),activity_id=a.id,label=label,start=at,end=at+MEAL_MINUTES,embedded=True))
    return result


def effective_minutes(day,activity):
    return max(0,activity.end-activity.start-sum(b['end']-b['start'] for b in meal_breaks(day) if b['embedded'] and b['activity_id']==activity.id))


def ensure_meals(proposal,trip,protected=()):
    """Before scheduling, reserve meals or embed them in a long sightseeing block."""
    items=list(proposal.activities)
    for start,end,label in MEALS:
        if trip.window(proposal.date)[0]>start or trip.window(proposal.date)[1]<start+MEAL_MINUTES:
            continue
        meals=[a for a in items if a.activity_type=='meal' and (label in a.name or start<=a.suggested_start<end)]
        covering=[a for a in items if a.activity_type=='sightseeing' and a.suggested_end-a.suggested_start>=90
                  and min(a.suggested_end,end)-max(a.suggested_start,start)>=MEAL_MINUTES]
        if covering:
            # The break belongs inside sightseeing; remove only generic, unprotected meal placeholders.
            items=[a for a in items if a not in meals or a.location_name or a.id in protected]
            continue
        if meals:
            for a in meals:
                if a.id not in protected and not start-15<=a.suggested_start<=end-30:
                    items[items.index(a)]=a.model_copy(update=dict(suggested_start=start,suggested_end=start+45,
                        preferred_duration_minutes=45,minimum_duration_minutes=45,preferred_time_window=dict(start=start,end=end+15),time_constraint_type='recommended'))
            continue
        options=[start,*[a.suggested_end for a in items if start<=a.suggested_end<=end+15-45]]
        available=[t for t in options if t+45<=trip.window(proposal.date)[1] and all(t+45<=a.suggested_start or t>=a.suggested_end for a in items)]
        if not available and any(a.id in protected and a.suggested_start<end and a.suggested_end>start for a in items):
            continue  # Report the meal conflict, never insert over a pinned activity.
        at=available[0] if available else start
        items.append(ProposedActivity(name=label,activity_type='meal',suggested_start=at,suggested_end=at+45,
            preferred_duration_minutes=45,minimum_duration_minutes=45,preferred_time_window=dict(start=start,end=end+15),
            time_constraint_type='recommended',reason=label+'，建议在当前景点内或附近用餐'))
    return proposal.model_copy(update={'activities':sorted(items,key=lambda a:a.suggested_start)})


def meal_issues(trip,day):
    found={b['label'] for b in meal_breaks(day)}
    return [dict(code='meal_conflict' if any(a.locked and a.start<end and a.end>start for a in day.activities) else 'meal_missing',
        severity='warning',date=str(day.date),place_id=None,auto_repair=not all(a.locked or any(f.date==day.date and f.id==a.id for f in trip.fixed) for a in day.activities),message=label+'时间尚未留足，请结合固定安排在景点内或附近解决')
        for start,end,label in MEALS if trip.window(day.date)[0]<=start and trip.window(day.date)[1]>=start+45 and label not in found]
