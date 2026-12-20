"""Optional, staged preference recommendations. Never used as a planning prerequisite."""
import asyncio,os,re,time
from urllib.parse import urlsplit
from types import SimpleNamespace
from app.rag import web
from app.services.candidates import prepare,unsuitable,popular_catalog,normalized
from app.services.travel_quality import tourism_status
from app.services.generation_trace import emit
from app.services.service_cache import PublicCache
from app.integrations.providers import ProviderError,poi_name

CACHE=PublicCache()
PATTERNS=[(r'日落|夕阳|观景',('观景台','滨江公园'),r'观景|公园|山|风景名胜'),(r'历史|文化|人文|古迹|博物|古建筑',('博物馆','历史建筑'),r'博物馆|美术馆|纪念馆|古迹|历史|寺|祠|古镇|文化遗产'),
 (r'茶|美食|小吃',('茶馆','特色美食街'),r'茶馆|茶社|茶艺|美食街|小吃街|老字号|非遗'),
 (r'自然|生态|山水|观鸟',('城市公园','湿地公园'),r'公园|湿地|植物园|森林|山|风景名胜'),
 (r'漫步|散步|街区',('历史街区','城市公园'),r'公园|历史街区|古街|步行街|特色商业街'),
 (r'大学|校园|高校',('大学','大学 校区','高校博物馆'),r'高等院校|大学|学院|高校博物馆'),
 (r'艺术|摄影|美术',('美术馆','艺术展馆'),r'美术馆|艺术|展馆|历史建筑|风景名胜')]


def excluded_terms(request):
    return re.findall(r'(?:不想去|不要去|不去|不喜欢|避免)([^，。；,;！!]{1,30})', request)


def preference_topics(interests,request):
    topics=[]
    for text in [*interests,*re.split(r'[，。；,;！!]|同时|另外',request)]:
        text=str(text).strip()
        if not text or re.search(r'不想去|不要去|不去|不喜欢|避免|少走路|不想走路|轮椅|行动不便|预算|晚起|早起',text):continue
        if text not in topics:topics.append(text)
    return topics


def keywords(topic):
    return list(dict.fromkeys(word for pattern,words,_ in PATTERNS if re.search(pattern,topic) for word in words))[:3]


def relevant(hit,topic,evidence=False):
    text=hit.get('name','')+' '+hit.get('poi_type','')+' '+hit.get('category','')
    return any(re.search(pattern,topic) and re.search(kind,text) for pattern,_,kind in PATTERNS) or evidence


def acceptable(hit,topics):
    campus=any(re.search('大学|校园|高校',t) for t in topics) and (re.search('高等院校|高等学校',hit.get('poi_type','')) or re.search(r'(?:大学|学院)(?:[（(].*?[）)])?$|(?:大学|学院).*博物馆',hit['name'])) and not re.search('附属|医院|宿舍|食堂|校门|入口',hit['name'])
    return not re.search('暂停开放|临时关闭',hit['name']+str(hit.get('business_status',''))) and not unsuitable(hit) and (tourism_status(hit,hit)=='eligible' or bool(campus)),bool(campus)


def rank_results(city,hits,topics,limit=12,exclusions=()):
    classics=[p for p in popular_catalog().values() if p['city']==city]
    classic_names={poi_name(n,city) for p in classics for n in [p['name'],*p.get('aliases',[])]}
    classic_pois={p.get('map_poi') for p in classics}
    records={};locations={}
    for hit in hits:
        if any(t in hit.get('name','')+' '+hit.get('poi_type','') for t in exclusions):continue
        if hit.get('city') and hit['city'].removesuffix('市')!=city.removesuffix('市'):
            emit('recommendations.rejected',name=hit['name'],reason='wrong_city');continue
        good,campus=acceptable(hit,topics)
        if not good or not hit.get('coordinates'):
            emit('recommendations.rejected',name=hit['name'],reason='quality_or_coordinates');continue
        if hit.get('poi_id') in classic_pois or poi_name(hit['name'],city) in classic_names:
            emit('recommendations.rejected',name=hit['name'],reason='classic_duplicate');continue
        matched=hit.get('matched_interests') or [t for t in topics if relevant(hit,t)]
        if not matched:continue
        key=hit['poi_id'];old=locations.get(key,{})
        locations[key]={**hit,'keyword':hit['name'],'matched_interests':list(dict.fromkeys([*old.get('matched_interests',[]),*matched])),
            'recommendation_reason':'适合'+ '、'.join(matched),**({'access_notice':'校园开放范围和访客预约尚待确认，请勿默认可以自由入校。'} if campus else {})}
        records[key]=dict(id=key,name=hit['name'],aliases=[],category=hit.get('poi_type',''),minimum_stay=30,suggested_stay=90,
                          **({'_task_tourism':True} if campus else {}))
    curated,excluded=prepare(records,locations,SimpleNamespace(choices={},fixed=[],request=' '.join(topics)))
    emit('recommendations.filtered',raw=len(hits),independent=len(curated),excluded=excluded)
    candidates=[locations[k] for k in curated];selected=[];coverage={t:0 for t in topics}
    while candidates and len(selected)<limit:
        item=max(candidates,key=lambda h:sum(1/(1+coverage[t]) for t in h['matched_interests']))
        candidates.remove(item);selected.append(item)
        for topic in item['matched_interests']:coverage[topic]+=1
    return selected


async def web_pages(state,city,topic):
    key=os.getenv('TAVILY_API_KEY','').strip()
    if not key:return []
    async def fetch():
        query=f'{city} {topic} 适合游客 特色地点 参观'
        emit('tavily.request',purpose='recommendations',query=query)
        response=await state.client.post('https://api.tavily.com/search',headers={'Authorization':f'Bearer {key}'},json=dict(query=query,max_results=4,search_depth='basic',include_answer=False),timeout=6)
        response.raise_for_status();pages=[]
        for h in response.json().get('results',[])[:4]:
            url=h.get('url','');host=urlsplit(url).hostname
            if not host or not web.permitted(url,{host}):continue
            text=web.clean_web_text((h.get('title')or'')+'\n'+(h.get('content')or''),city,[],1200)
            if web.city_relevant(city,h.get('title',''),text):pages.append(dict(source=url,text=text))
        emit('recommendations.web_results',topic=topic,pages=pages)
        return pages
    pages,cached=await CACHE.get(('web',city,topic),fetch,1800)
    emit('recommendations.web_cache',topic=topic,hit=cached)
    return pages


async def recommend(state,city,interests,request,local,phase='all'):
    topics=preference_topics(interests,request);started=time.monotonic()
    def ranked(hits):return rank_results(city,hits,topics,exclusions=excluded_terms(request))
    if not topics:return []
    emit('recommendations.preferences',city=city,interests=interests,request=request,topics=topics,keywords={t:keywords(t) for t in topics},phase=phase)
    db_hits=[]
    for p in local:
        d=p.get('details',{})
        if p.get('map_poi') and d.get('coordinates') and d.get('source')=='amap':
            db_hits.append({**d,'name':p['name'],'poi_id':p['map_poi'],'source':'amap','freshness':'database_cache','matched_interests':[t for t in topics if relevant({**p,**d},t)]})
    if phase=='database':
        result=ranked(db_hits);emit('recommendations.completed',phase=phase,ai_calls=0,results=result);return result
    semaphore=asyncio.Semaphore(3)
    async def search(topic,word):
        async with semaphore:
            try:
                async def fetch():
                    try:
                        params={'poi_types':'高等院校'} if re.search('大学|校园|高校',topic) and word!='高校博物馆' else {}
                        return await asyncio.wait_for(state.amap.search(city,word,**params),timeout=7)
                    except (ProviderError,TimeoutError) as error:
                        emit('recommendations.search_failed',topic=topic,keyword=word,reason=str(error));return []
                hits,cached=await CACHE.get(('amap',city,word),fetch,1800)
                emit('recommendations.amap',topic=topic,keyword=word,cached=cached,hits=hits)
                return [{**h,'matched_interests':[topic]} for h in hits if relevant(h,topic)]
            except (ProviderError,TimeoutError) as e:
                emit('recommendations.search_failed',topic=topic,reason=str(e));return []
    map_hits=[]
    if phase in ('map','web','all'):
        existing=ranked(db_hits)
        jobs=[search(t,w) for t in topics if sum(t in h['matched_interests'] for h in existing)<2 for w in keywords(t)[:2]]
        map_hits=[h for group in await asyncio.gather(*jobs) for h in group]
    combined=ranked([*db_hits,*map_hits])
    if phase=='map':
        emit('recommendations.completed',phase=phase,ai_calls=0,results=combined,elapsed_ms=round((time.monotonic()-started)*1000));return combined
    gaps=[t for t in topics if sum(t in h['matched_interests'] for h in combined)<2]
    emit('recommendations.coverage',coverage={t:sum(t in h['matched_interests'] for h in combined) for t in topics},gaps=gaps)
    async def supplement(topic):
        async with semaphore:
            try:pages=await asyncio.wait_for(web_pages(state,city,topic),timeout=8)
            except Exception as e:emit('recommendations.web_failed',topic=topic,reason=type(e).__name__);return []
        names=[]
        for page in pages:
            for name in re.findall(r'[\u3400-\u9fffA-Za-z]{2,22}(?:博物馆|美术馆|纪念馆|公园|大学|古镇|茶社|茶馆|历史街区)',page['text']):
                name=re.sub(r'^(?:推荐|参观|游览|以及|可以前往|走进|位于)+','',name)
                names.append(name)
        if not names and pages:
            unresolved.extend((topic,p) for p in pages[:2]);return []
        verified=await verify_names(topic,names[:4],pages)
        if not verified and pages:unresolved.extend((topic,p) for p in pages[:2])
        return verified
    async def verify_names(topic,names,pages):
        result=[]
        for name in dict.fromkeys(names):
            async with semaphore:
                try:
                    if re.search('大学|校园|高校',topic) and re.search('大学|学院',name):
                        hits=await asyncio.wait_for(state.amap.search(city,name),timeout=8)
                        matches=[h for h in hits if poi_name(h['name'],city)==poi_name(name,city)]
                        hit=matches[0] if len(matches)==1 else None
                    else:hit=await asyncio.wait_for(state.amap.verify_proposal(city,name,district_strict=False),timeout=8)
                    if hit and (relevant(hit,topic) or any(name in p['text'] for p in pages)):
                        result.append({**hit,'matched_interests':[topic],'recommendation_sources':[p['source'] for p in pages if name in p['text']]})
                except (ProviderError,TimeoutError):continue
        return result
    unresolved=[]
    extras=[h for group in await asyncio.gather(*(supplement(t) for t in gaps[:4])) for h in group]
    ai_calls=0
    if unresolved:
        try:
            ai_calls=1
            raw=await state.ai.invoke('recommendation_extract','从资料中提取具体旅游地点，不生成推荐。返回 {"places":[{"name":"资料中的地点名称","topic":"原兴趣"}]}，名称必须原文可找到。',dict(city=city,sources=[dict(topic=t,**p) for t,p in unresolved[:4]]),timeout=12)
            for item in raw.get('places',[])[:4]:
                pages=[p for t,p in unresolved if t==item.get('topic') and item.get('name','') in p['text']]
                if pages:extras.extend(await verify_names(item['topic'],[item['name']],pages))
        except (ProviderError,TimeoutError):pass
    result=ranked([*combined,*extras])
    emit('recommendations.completed',phase=phase,ai_calls=ai_calls,elapsed_ms=round((time.monotonic()-started)*1000),results=result)
    return result
