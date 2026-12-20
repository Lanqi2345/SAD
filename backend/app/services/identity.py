"""One identity-based duplicate policy shared by generation, edits and confirmation."""
import re
from app.services.candidates import normalized,distance
from app.services.visit_profile import visit_profile
from app.services.meals import meal_breaks


def same_identity(first,second,places,locations):
    a,b=places.get(first.id,{}),places.get(second.id,{})
    x,y=locations.get(first.id,{})or{},locations.get(second.id,{})or{}
    if first.id==second.id:return 'activity_id'
    if a.get('canonical_place_id',first.id)==b.get('canonical_place_id',second.id):return 'canonical_id'
    poi_a=x.get('poi_id') or a.get('map_poi');poi_b=y.get('poi_id') or b.get('map_poi')
    if poi_a and poi_b and poi_a==poi_b:return 'poi_id'
    names_a={normalized(n) for n in [a.get('name',''),*a.get('aliases',[])] if n}
    names_b={normalized(n) for n in [b.get('name',''),*b.get('aliases',[])] if n}
    if not names_a&names_b:return None
    point_a=x.get('coordinates') or a.get('details',{}).get('coordinates')
    point_b=y.get('coordinates') or b.get('details',{}).get('coordinates')
    if point_a and point_b:return 'name_alias_coordinates' if distance(point_a,point_b)<=.15 else None
    if poi_a and poi_b:return None  # Different POIs need spatial corroboration, not names alone.
    district_a=x.get('district') or a.get('details',{}).get('district')
    district_b=y.get('district') or b.get('details',{}).get('district')
    return None if district_a and district_b and district_a!=district_b else 'name_alias'


def duplicate_issues(trip,days,places,locations,base=(),scope=()):
    protected={(a.date,a.id) for a in trip.fixed}|{(d.date,a.id) for d in base for a in d.activities if a.locked}
    previous=[];issues=[]
    requested=bool(re.search('重游|再次|再去|重复游览|白天.*夜|上午.*夜',trip.request))
    for day in days:
        for a in day.activities:
            p=places.get(a.id)
            if a.kind!='visit' or not p:continue
            location=locations.get(a.id,{})or{}
            if visit_profile(p,location)['stop_type'] in {'meal','snack'} or re.search('住宿服务',str(location.get('poi_type',''))):continue
            for earlier,b in previous:
                basis=same_identity(b,a,places,locations)
                if not basis:continue
                between=[r for d in days if d.date==day.date for r in d.activities if r.kind=='rest' and b.end<=r.start<r.end<=a.start]
                meal_inside=any(b.start<=m['start']<m['end']<=a.start for d in days if d.date==day.date for m in meal_breaks(d))
                continuation=earlier==day.date and a.id!=b.id and a.start>=b.end and (between or meal_inside) and (p.get('canonical_place_id') or places[b.id].get('canonical_place_id'))
                if continuation:continue
                explicit=requested or (earlier,b.id) in protected and (day.date,a.id) in protected
                candidates=[(when,item) for when,item in [(earlier,b),(day.date,a)] if (not scope or when in scope) and (when,item.id) not in protected]
                target=candidates[-1] if candidates else (day.date,a)
                # Attribute the conflict to the editable scope, even when the second visit is outside it.
                if not candidates and scope:
                    target=next(((when,item) for when,item in [(earlier,b),(day.date,a)] if when in scope),target)
                name=p['name'];other=places[b.id]['name']
                evidence=dict(first_date=str(earlier),first_id=b.id,second_date=str(day.date),second_id=a.id,
                    first_start=b.start,first_end=b.end,second_start=a.start,second_end=a.end,identity_basis=basis,repair_dates=list(dict.fromkeys(str(d) for d,_ in candidates)),explicit_repeat=explicit)
                issues.append(dict(key=f'duplicate:{earlier}:{b.id}:{day.date}:{a.id}',code='requested_repeat' if explicit else 'duplicate',
                    severity='warning' if explicit else 'error',date=str(target[0]),place_id=target[1].id,
                    message=f'{day.date} {a.start//60:02}:{a.start%60:02}—{a.end//60:02}:{a.end%60:02}的{name}与{earlier} {b.start//60:02}:{b.start%60:02}—{b.end//60:02}:{b.end%60:02}的{other}重复安排'+('，保留用户明确安排' if explicit else '，需调整相关日期'),evidence=evidence))
                break
            previous.append((day.date,a))
    return issues
