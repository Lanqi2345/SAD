"""Shared meal windows; embedded breaks are not additional overlapping activities."""
from app.schemas import ProposedActivity
from app.services.generation_trace import emit

MEALS = ((720,780,"午餐"),(1020,1080,"晚餐"))
MEAL_MINUTES = 45


def internal_meal(window, start, end):
    """Leave one meal-duration margin on both sides; boundary meals are outside the plan."""
    return window[0] + MEAL_MINUTES <= start and end + MEAL_MINUTES <= window[1]


def user_meal(activity):
    return activity.kind == 'rest' and any(label in activity.note for _,_,label in MEALS)


def meal_breaks(day,trip=None):
    result=[]
    for start,end,label in MEALS:
        explicit=[a for a in day.activities if (a.kind=='rest' and (label in a.note or a.id.startswith('rest-'+('lunch' if label=='午餐' else 'dinner'))) or a.note.startswith(label+' ·'))
                  and a.start<end+15 and a.end>start-15]
        if explicit:
            a=explicit[0]
            result.append(dict(date=str(day.date),activity_id=a.id,label=label,start=a.start,end=a.end,embedded=False))
            continue
        if trip and not internal_meal(trip.window(day.date),start,end):continue
        candidates=[a for a in day.activities if a.kind=='visit' and a.end-a.start>=90 and min(a.end,end)-max(a.start,start)>=MEAL_MINUTES]
        if candidates:
            a=candidates[0]; at=max(start,a.start)
            result.append(dict(date=str(day.date),activity_id=a.id,label=label,start=at,end=at+MEAL_MINUTES,embedded=True))
    return result


def effective_minutes(day,activity,trip=None):
    return max(0,activity.end-activity.start-sum(b['end']-b['start'] for b in meal_breaks(day,trip) if b['embedded'] and b['activity_id']==activity.id))


def ensure_meals(proposal,trip,protected=()):
    """Before scheduling, reserve meals or embed them in a long sightseeing block."""
    items=[a.model_copy(update={"time_constraint_type":"recommended" if a.activity_type=="meal" else "flexible"})
           if a.activity_type in {"meal","rest","free"} and a.id not in protected and a.time_constraint_type=="hard" else a for a in proposal.activities]
    anchors=[a for a in items if a.id in protected]
    # Ordinary rests are movable suggestions. Move past overlapping anchors or omit
    # them when there is no room; an auxiliary suggestion never moves a lock.
    for item in list(items):
        if item.activity_type not in {"rest","free"} or item.id in protected:
            continue
        duration=item.preferred_duration_minutes
        at=item.suggested_start
        for anchor in sorted(anchors,key=lambda a:a.suggested_start):
            if at<anchor.suggested_end and at+duration>anchor.suggested_start:
                at=anchor.suggested_end
        if at!=item.suggested_start:
            if at+duration<=trip.window(proposal.date)[1]:
                items[items.index(item)]=item.model_copy(update=dict(suggested_start=at,suggested_end=at+duration))
                reason="move_unlocked_rest_after_anchor"
            else:
                items.remove(item);reason="omit_optional_rest_without_capacity"
            emit("schedule.auxiliary_adjustment",date=str(proposal.date),activity_id=item.id,reason=reason)
    for start,end,label in MEALS:
        meals=[a for a in items if a.activity_type=='meal' and (label in a.name or start<=a.suggested_start<end)]
        active=[a for a in items if a.activity_type not in {'meal','transport'}]
        internal=internal_meal(trip.window(proposal.date),start,end) and (bool(meals) or bool(active) and min(a.suggested_start for a in active)<end and max(a.suggested_end for a in active)>start)
        if not internal:
            items=[a for a in items if a not in meals or a.id or a.location_name or a.time_constraint_type=='hard']
            continue
        covering=[a for a in items if a.activity_type=='sightseeing' and a.suggested_end-a.suggested_start>=90
                  and min(a.suggested_end,end)-max(a.suggested_start,start)>=MEAL_MINUTES]
        if covering:
            # The break belongs inside sightseeing; remove only generic, unprotected meal placeholders.
            items=[a for a in items if a not in meals or a.location_name or a.id in protected]
            for meal in meals:
                if meal not in items:
                    emit("schedule.auxiliary_adjustment",date=str(proposal.date),activity_id=meal.id,reason="meal_embedded_in_sightseeing")
            continue
        if meals:
            for a in meals:
                if a.id not in protected and a.time_constraint_type!='hard' and not start-15<=a.suggested_start<=end-30:
                    items[items.index(a)]=a.model_copy(update=dict(suggested_start=start,suggested_end=start+max(45,a.preferred_duration_minutes),
                        preferred_duration_minutes=max(45,a.preferred_duration_minutes),minimum_duration_minutes=a.minimum_duration_minutes,preferred_time_window=dict(start=start,end=end+15),time_constraint_type='recommended'))
            continue
        options=[start,*[a.suggested_end for a in items if start<=a.suggested_end<=end+15-45]]
        available=[t for t in options if t+45<=trip.window(proposal.date)[1] and all(t+45<=a.suggested_start or t>=a.suggested_end for a in items)]
        if not available:
            continue  # Auxiliary meals never force overlaps or move locked activities.
        at=available[0]
        items.append(ProposedActivity(name=label,activity_type='meal',suggested_start=at,suggested_end=at+45,
            preferred_duration_minutes=45,minimum_duration_minutes=45,preferred_time_window=dict(start=start,end=end+15),
            time_constraint_type='recommended',reason=label+'，建议在当前景点内或附近用餐'))
    # Resolve remaining ordinary meal/anchor overlaps before the single scheduler.
    for meal in list(items):
        if meal.activity_type!="meal" or meal.id in protected:
            continue
        if not any(meal.suggested_start<a.suggested_end and meal.suggested_end>a.suggested_start for a in anchors):
            continue
        window=next(((start,end) for start,end,label in MEALS if label in meal.name),None)
        if not window:
            continue
        duration=max(meal.preferred_duration_minutes,meal.minimum_duration_minutes)
        earliest=max(trip.window(proposal.date)[0],window[0]-30)
        latest=min(trip.window(proposal.date)[1],window[1]+30)-duration
        starts=[earliest,window[0],*[a.suggested_end for a in anchors],*[a.suggested_start-duration for a in anchors]]
        available=[at for at in starts if earliest<=at<=latest and all(at+duration<=a.suggested_start or at>=a.suggested_end for a in anchors)]
        if available:
            at=min(available,key=lambda at:abs(at-meal.suggested_start))
            items[items.index(meal)]=meal.model_copy(update=dict(suggested_start=at,suggested_end=at+duration))
            reason="move_unlocked_meal_around_anchor"
        elif not meal.location_name and not meal.required:
            items.remove(meal);reason="ordinary_meal_outside_plan_due_to_anchors"
        else:
            continue
        emit("schedule.auxiliary_adjustment",date=str(proposal.date),activity_id=meal.id,reason=reason)
    return proposal.model_copy(update={'activities':sorted(items,key=lambda a:a.suggested_start)})


def meal_issues(trip,day):
    found={b['label'] for b in meal_breaks(day,trip)}
    return [dict(code='meal_conflict' if any(a.locked and a.start<end and a.end>start for a in day.activities) else 'meal_missing',
        severity='warning',date=str(day.date),place_id=None,auto_repair=not all(a.locked or any(f.date==day.date and f.id==a.id for f in trip.fixed) for a in day.activities),message=label+'时间尚未留足，请结合固定安排在景点内或附近解决')
        for start,end,label in MEALS if internal_meal(trip.window(day.date),start,end) and label not in found
        and day.activities and min(a.start for a in day.activities)<start and max(a.end for a in day.activities)>end]
