"""Recorded afternoon-guide and riverside-name regressions; no external requests."""
import asyncio
from app.schemas import Activity,Day
from app.agents.guide import generate_guide
from app.services.guide_tasks import retained_guide,day_digests
from app.integrations.providers import Amap


def test_afternoon_guide_uses_confirmed_clock_times_and_removes_conflicting_advice():
    day=Day(date='2026-12-26',activities=[Activity(id='dongjiao',start=825,end=1020)])
    class AI:
        async def invoke(self,purpose,prompt,payload):
            a=payload['actual_schedule'][0]['activities'][0]
            assert (a['start'],a['end'],a['duration_minutes'])==('13:45','17:00',195)
            return {'days':[{'date':str(day.date),'overview':'上午游览东郊记忆。','transport':'','notes':[],
                'visits':[{'id':'dongjiao','suggestion':'上午先游览园区。建议游玩2小时。欣赏工业建筑与艺术装置。','citations':[],'quotes':{}}]}]}
    result=asyncio.run(generate_guide(AI(),[day],{'routes':{},'issues':[]},[],places={'dongjiao':'东郊记忆'}))
    assert '上午' not in result['days'][0]['overview']
    assert result['days'][0]['visits'][0]['suggestion']=='欣赏工业建筑与艺术装置。'
    assert (day.activities[0].start,day.activities[0].end)==(825,1020)


def test_only_temporally_inconsistent_cached_day_becomes_stale():
    days=[Day(date='2026-12-25',activities=[Activity(id='a',start=540,end=660)]),
          Day(date='2026-12-26',activities=[Activity(id='b',start=825,end=1020)])]
    guide={'days':[{'date':str(d.date),'overview':'上午游览','visits':[]} for d in days],
           'sources':[],'day_digests':day_digests(days),'stale_dates':[]}
    result=retained_guide(guide,days)
    assert [d['date'] for d in result['days']]==['2026-12-25']
    assert result['stale_dates']==['2026-12-26']


def test_bounded_park_search_does_not_turn_a_riverside_road_into_a_park():
    calls=[]
    class Map(Amap):
        async def search(self,city,keyword):
            calls.append(keyword)
            return [dict(poi_id='B0FFH6JI38',name='猛追湾滨河路',city='成都',district='成华区',
                address='成华区',coordinates=[104.0947,30.662957],poi_type='地名地址信息;交通地名;道路名',
                business={'alias':'锦江绿道'},source='amap')]
    result=asyncio.run(Map(None).verify_proposal('成都','猛追湾滨河公园','成华区',district_strict=False))
    assert result is None and calls==['猛追湾滨河公园','猛追湾滨河']
