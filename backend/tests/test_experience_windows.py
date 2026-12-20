"""Focused time-intent/meal/coordination regressions, with fake providers only."""
import asyncio
import pytest

from app.agents.autonomous import generate_autonomous, schedule_day
from app.schemas import Activity, Day, ProposedDay
from app.services.constraints import classify_report
from app.services.meals import effective_minutes, meal_breaks
from app.services.travel_quality import intent_issues, time_intent_problem
from test_autonomous_flow import AI, Map, activity, opening, record, resolver, trip


def panda():
    return {**activity('熊猫基地'), 'time_constraint_type':'recommended',
        'preferred_time_window':{'start':510,'end':600}, 'experience_intent':'上午观察活跃的熊猫'}


def test_panda_morning_experience_can_extend_beyond_window_and_embed_lunch():
    intent=panda();p=ProposedDay.model_validate(dict(date=str(trip().first),theme='熊猫',activities=[intent]))
    day,issues=schedule_day(trip(),p,{0:record(intent['name'])},{},{},[])
    assert (day.activities[0].start,day.activities[0].end)==(540,780)
    assert not any(i['code'] in {'time_intent','time_constraint'} for i in issues)
    persisted=[dict(**intent,date=str(day.date),id=day.activities[0].id)]
    assert not intent_issues(trip(),[day],persisted)
    assert [(b['start'],b['end']) for b in meal_breaks(day)]==[(720,765)]
    assert effective_minutes(day,day.activities[0])==195
    compressed,problems=schedule_day(trip(),p,{0:record(intent['name'])},{},{},[],compressed=True)
    assert compressed==day and not problems


@pytest.mark.parametrize('homeward,locked_dinner',[(0,False),(15,False),(15,True)])
def test_one_minute_dinner_overrun_is_fixed_locally_with_full_reservations(homeward,locked_dinner):
    t=trip().model_copy(update={'end':1080})
    first=record('宽窄巷子');park=record('人民公园')
    dinner_start=1080-homeward-45
    p=ProposedDay.model_validate(dict(date=str(t.first),theme='老城漫步',activities=[
        {**activity('宽窄巷子'),'suggested_start':570,'suggested_end':705,'preferred_duration_minutes':135,'minimum_duration_minutes':90},
        dict(name='午餐',activity_type='meal',suggested_start=710,suggested_end=760,
             preferred_duration_minutes=50,minimum_duration_minutes=45,time_constraint_type='recommended',
             preferred_time_window=dict(start=705,end=780)),
        {**activity('人民公园'),'suggested_start':770,'suggested_end':1020,'preferred_duration_minutes':250,
         'preferred_time_window':dict(start=765,end=1020)},
        dict(id='rest-dinner',name='晚餐',activity_type='meal',suggested_start=1020,suggested_end=1065,
             preferred_duration_minutes=45,minimum_duration_minutes=45,time_constraint_type='recommended',
             preferred_time_window=dict(start=1020,end=1095))]))
    dinner=Activity(id='rest-dinner',kind='rest',start=dinner_start,end=dinner_start+45,locked=True,note='晚餐')
    base=[Day(date=t.first,activities=[dinner])] if locked_dinner else []
    routes={f'{t.first}/{first[0]["id"]}/{park[0]["id"]}':dict(minutes=16,buffer_minutes=10,source='amap')}
    boundary={'homeward':dict(minutes=homeward)}
    original,problems=schedule_day(t,p,{0:first,2:park},routes,{},base,boundary=boundary)
    assert any(i['severity']=='error' for i in problems)
    fixed,problems=schedule_day(t,p,{0:first,2:park},routes,{},base,compressed=True,boundary=boundary)
    assert not any(i['severity']=='error' for i in problems)
    assert fixed.activities[1].end-fixed.activities[1].start==50
    assert fixed.activities[-1].end-fixed.activities[-1].start==45
    assert fixed.activities[-1].end+homeward<=1080
    assert fixed.activities[2].start-fixed.activities[1].end==26
    assert 120<=fixed.activities[2].end-fixed.activities[2].start<250
    if locked_dinner:
        assert fixed.activities[-1]==dinner
    else:
        assert (original.activities[2].start,original.activities[2].end)==(786,1036)
        assert original.activities[-1].end==1081


def test_ordinary_window_is_not_binding_but_explicit_hard_time_is():
    ordinary={**activity('普通公园'),'preferred_time_window':dict(start=540,end=600),'time_constraint_type':'recommended'}
    assert time_intent_problem(ordinary,780,900) is None
    hard={**ordinary,'time_constraint_type':'hard'}
    problem=time_intent_problem(hard,780,900)
    assert problem['code']=='time_constraint' and problem['severity']=='error'
    assert '13:00' in problem['message'] and '09:00' in problem['message']


def test_sensitive_experience_deviation_is_specific_advisory_and_lock_is_kept():
    t=trip();a=Activity(id='night',start=540,end=660,locked=True)
    intent=dict(id=a.id,date=str(t.first),name='滨江夜景',activity_type='sightseeing',
        time_constraint_type='recommended',preferred_time_window=dict(start=1080,end=1260))
    issue=intent_issues(t,[Day(date=t.first,activities=[a])],[intent])[0]
    assert issue['severity']=='warning' and not issue['auto_repair']
    assert '滨江夜景' in issue['message'] and '18:00' in issue['message']
    report=classify_report({'issues':[dict(code='time_intent',severity='error'),dict(code='meal_conflict',severity='error')]})
    assert report['status']=='valid' and report['issue_counts']['error']==0


def test_reasonable_panda_day_does_not_spend_ai_on_minor_window_warning():
    async def run():
        ai=AI({'days':[dict(date=str(trip().first),theme='熊猫',activities=[panda()])]})
        days,report=await generate_autonomous(Map(),ai,trip(),{},[],[],resolver,opening)
        assert days and len(ai.calls)==1
        assert not any(i['code']=='time_intent' for i in report['issues'])
    asyncio.run(run())


def test_generated_duplicate_is_repaired_only_on_affected_date():
    async def run():
        from test_autonomous_flow import proposal
        t=trip().model_copy(update={'last':trip().last.replace(day=4)})
        first=proposal();second=proposal('2027-04-04')
        fixed=proposal('2027-04-04','独立文化公园')
        ai=AI({'days':[first,second]},{'days':[fixed]})
        days,report=await generate_autonomous(Map(),ai,t,{},[],[],resolver,opening)
        assert days and len(ai.calls)==2
        assert ai.calls[1][1]['dates']==['2027-04-04']
        assert not any(i['code']=='duplicate' and i['severity']=='error' for i in report['issues'])
    asyncio.run(run())


def test_unchanged_repair_does_not_repeat_identical_ai_request():
    async def run():
        from test_autonomous_flow import proposal
        t=trip();p=proposal(name='滨江夜景')
        p['activities'][0].update(time_constraint_type='recommended',preferred_time_window=dict(start=1080,end=1260))
        ai=AI({'days':[p]},{'days':[p]})
        # The day cannot accommodate the night window; an unchanged AI repair stops here.
        t=t.model_copy(update={'end':1020})
        await generate_autonomous(Map(),ai,t,{},[],[],resolver,opening)
        assert len(ai.calls)==2
    asyncio.run(run())
