"""Optional recommendation stages use fake geographic/network services, never live APIs."""
import asyncio
from types import SimpleNamespace
import pytest
from app.services import recommendations as rec
from app.services.service_cache import PublicCache


def hit(key,name,kind='风景名胜;旅游景点',**kw):
    return dict(poi_id=key,name=name,city='成都',coordinates=[104+len(key)*.01,30],poi_type=kind,source='amap',**kw)

@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(rec,'CACHE',PublicCache());monkeypatch.setattr(rec,'popular_catalog',lambda:{})
    monkeypatch.delenv('TAVILY_API_KEY',raising=False)


def test_multiple_presets_and_custom_campus_are_matched_separately_without_ai():
    async def run():
        calls=[]
        class Map:
            async def search(self,city,word,**kwargs):
                calls.append(word)
                return {'博物馆':[hit('museum','地方博物馆')],'历史街区':[hit('street','老城历史街区')],
                    '茶馆':[hit('tea','百年茶社','餐饮服务;茶艺馆')],'特色美食街':[hit('food','地方美食街')],
                    '大学':[hit('campus','测试大学','科教文化;高等院校')],'高校博物馆':[hit('campusmuseum','大学博物馆')]}.get(word,[])
        class AI:
            async def invoke(self,*args,**kw):raise AssertionError('不应调用AI')
        result=await rec.recommend(SimpleNamespace(amap=Map(),ai=AI()),'成都',['历史文化','茶与美食'],'想逛大学',[],phase='map')
        assert {'历史文化','茶与美食','想逛大学'} <= {t for h in result for t in h['matched_interests']}
        campus=next(h for h in result if h['poi_id']=='campus')
        assert '勿默认' in campus['access_notice'] and '大学' in calls
        assert all('想逛大学'!=word for word in calls)
    asyncio.run(run())


def test_database_coverage_skips_unnecessary_amap_and_web():
    async def run():
        local=[dict(id=str(i),name=f'独立历史博物馆{i}',map_poi=f'p{i}',details=dict(source='amap',coordinates=[104+i*.1,30],poi_type='博物馆')) for i in range(2)]
        class Map:
            async def search(self,*a):raise AssertionError('本地覆盖充分时不查高德')
        result=await rec.recommend(SimpleNamespace(amap=Map()),'成都',['历史文化'],'',local,phase='all')
        assert len(result)==2
    asyncio.run(run())


def test_high_total_does_not_hide_a_custom_interest_gap(monkeypatch):
    monkeypatch.setenv('TAVILY_API_KEY','mock-only')
    class Client:
        async def post(self,url,**kwargs):
            assert '昆虫' in kwargs['json']['query']
            return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'results':[dict(url='https://example.test/nature',title='成都昆虫体验',content='成都推荐自然博物馆，提供昆虫主题展示及观察体验。')]})
    class Map:
        async def search(self,city,word,**kwargs):return [hit(f'h{i}',f'历史博物馆{i}') for i in range(5)]
        async def verify_proposal(self,city,name,**kwargs):return hit('insects','自然博物馆')
    class AI:
        async def invoke(self,*args,**kwargs):raise AssertionError('可提取名称时不调用AI')
    async def run():
        result=await rec.recommend(SimpleNamespace(amap=Map(),ai=AI(),client=Client()),'成都',['历史文化','昆虫'],'',[],phase='web')
        assert any('昆虫' in h['matched_interests'] for h in result)
    asyncio.run(run())


def test_extraction_ai_is_called_once_only_when_program_has_no_reliable_names(monkeypatch):
    monkeypatch.setenv('TAVILY_API_KEY','mock-only');calls=[]
    class Client:
        async def post(self,*args,**kwargs):return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'results':[dict(url='https://example.test/art',title='成都独立艺术体验',content='成都游客可以参观逐光画廊，欣赏独立艺术作品与策展。')]})
    class Map:
        async def search(self,*args):return []
        async def verify_proposal(self,city,name,**kwargs):return hit('gallery',name,'科教文化;美术馆')
    class AI:
        async def invoke(self,purpose,*args,**kwargs):
            calls.append(purpose);return {'places':[dict(name='逐光画廊',topic='独立艺术')]}
    async def run():
        result=await rec.recommend(SimpleNamespace(amap=Map(),ai=AI(),client=Client()),'成都',['独立艺术'],'',[],phase='web')
        assert result and calls==['recommendation_extract']
    asyncio.run(run())


def test_unrelated_commercial_and_wrong_city_are_filtered():
    data=[hit('shop','大学服装店','购物服务;服装店'),{**hit('other','自然公园'),'city':'上海'}]
    assert rec.rank_results('成都',data,['想逛大学','自然风光'])==[]


def test_same_request_singleflight_and_cache():
    async def run():
        cache=PublicCache();calls=[]
        async def fetch():calls.append(1);await asyncio.sleep(.01);return ['public']
        results=await asyncio.gather(*(cache.get(('same',),fetch) for _ in range(3)))
        assert len(calls)==1 and all(value==['public'] for value,_ in results)
        assert (await cache.get(('same',),fetch))[1]
    asyncio.run(run())
