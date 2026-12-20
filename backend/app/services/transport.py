"""Only actual adjacent legs contribute; missing data never becomes a public zero."""

def planning_minutes(route):
    value=(route or {}).get('minutes')
    return value if isinstance(value,(int,float)) and not isinstance(value,bool) and value>=0 else 0


def traffic_summary(day,routes,boundary=None,hotel_required=False):
    stops=[a for a in day.activities if a.kind=='visit']
    legs=[routes.get(f'{day.date}/{a.id}/{b.id}') for a,b in zip(stops,stops[1:])]
    if hotel_required:
        legs.extend((boundary or {}).get(k) for k in ('outward','homeward'))
    unknown=sum(not r or r.get('minutes') is None or r.get('source')=='ai_estimate' and r.get('minutes')==0 for r in legs)
    estimated=sum(bool(r) and r.get('source')=='ai_estimate' and r.get('minutes') is not None for r in legs)
    known=sum(planning_minutes(r) for r in legs)
    return dict(transfer_minutes=None if unknown else known,known_transfer_minutes=known,
                unknown_transfer_legs=unknown,estimated_transfer_legs=estimated)


async def select_route(amap,trip,day,departure,origin,destination,cached=None,*,refresh=False):
    """Shared generation/edit/confirmation route policy; no itinerary mutation."""
    from datetime import datetime,timezone,timedelta
    import re
    from app.services.candidates import distance
    from app.integrations.providers import ProviderError
    from app.services.generation_trace import emit
    near=distance(origin,destination)
    restricted=bool(re.search("不能步行|禁止步行|不步行|无障碍|轮椅|行动不便",trip.request))
    policy=dict(preferred=trip.mode,alternatives=sorted(set(trip.alternative_modes)),walking_restricted=restricted)
    modes=list(dict.fromkeys([trip.mode,*trip.alternative_modes]))
    if trip.mode=='transit' and near<=1 and not restricted:modes.insert(0,'walking')
    modes=list(dict.fromkeys(modes))
    if near<=2 and 'walking' in modes:modes=['walking',*[m for m in modes if m!='walking']]
    request=dict(city=trip.city,date=str(day),departure=departure,mode=trip.mode,origin=origin,destination=destination)
    old=(cached or {}).get('request') or (cached or {}).get('route_request') or {}
    actual=(cached or {}).get('mode') or old.get('mode')
    recent=True
    stamp=(cached or {}).get('queried_at') or (cached or {}).get('cache_recorded_at')
    if stamp:
        try:recent=timedelta(0)<=datetime.now(timezone.utc)-datetime.fromisoformat(stamp)<=timedelta(hours=24 if actual=='walking' else 6)
        except (ValueError,TypeError):recent=False
    identity=all(old.get(k)==request[k] for k in ('origin','destination')) and old.get('city',trip.city)==trip.city and old.get('date',str(day))==str(day)
    same_policy=(cached or {}).get('policy',policy)==policy and old.get('mode') in {trip.mode,actual}
    timing=actual=='walking' or old.get('departure')==departure
    if not refresh and cached and cached.get('source')=='amap' and cached.get('verified') is not False and actual in modes and identity and same_policy and timing and recent and (cached.get("policy") is not None or actual==modes[0]):
        emit('route.cache_hit',actual_mode=actual,request=request)
        return {**cached,'freshness':'cache','policy':policy,'cache_recorded_at':cached.get('cache_recorded_at') or datetime.now(timezone.utc).isoformat()}
    choices=[]
    for mode in modes:
        for attempt in range(2):
            try:
                value=await amap.route(trip.city,mode,day,departure,origin,destination)
                if value:choices.append({**value,'mode':mode,'request':{**request,'mode':mode},'policy':policy,
                    'verified':True,'buffer_minutes':10,'queried_at':datetime.now(timezone.utc).isoformat()})
                break
            except ProviderError as error:emit('route.retry',mode=mode,attempt=attempt+1,reason=str(error))
        if choices and choices[-1]['minutes']<60:break
    if not choices:raise ProviderError('未取得允许交通方式的高德路线')
    return min(choices,key=lambda r:r['minutes'])
