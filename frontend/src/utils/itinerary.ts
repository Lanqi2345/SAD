import type { Activity, Day, Place, Report, Route, POI, Issue } from '../types'

export function activityName(id:string,places:Place[],report?:Report) {
  const intent=report?.activity_intents?.find(a=>a.id===id)
  const value=intent?.location_name||intent?.name||report?.activity_places?.[id]?.name||report?.locations?.[id]?.name||places.find(p=>p.id===id)?.name
  return value && !/^(pending-|segment-|amap-)/.test(value) ? value : id.startsWith('rest-')?'休息':'景点信息待确认'
}
export function activityOptions(places:Place[],days:Day[],report?:Report) {
  const entries=new Map(places.map(p=>[p.id,{value:p.id,label:p.name}]))
  for (const day of days) for (const a of day.activities) if (a.kind!=='rest') entries.set(a.id,{value:a.id,label:activityName(a.id,places,report)})
  return [...entries.values()]
}
export function routeText(route?:Route) {
  if (!route || route.minutes==null || route.source==='unknown' || route.source==='ai_estimate'&&route.minutes<=0) return '交通时间待确认'
  if (route.source==='same_poi') return '同一地点，无需外部转场'
  return `预计${route.minutes}分钟${route.source==='ai_estimate'||route.verified===false?'（估算）':''}`
}
export function trafficTotal(day:Day|undefined,report?:Report,hotelRequired=false) {
  const stops=(day?.activities??[]).filter(a=>a.kind!=='rest')
  let total=0,unknown=0,estimated=0
  for (let i=1;i<stops.length;i++) {
    const route=report?.routes?.[`${day?.date}/${stops[i-1].id}/${stops[i].id}`]
    if (routeText(route)==='交通时间待确认') unknown++
    else { total+=route!.minutes!; if (route!.source==='ai_estimate'||route!.verified===false) estimated++ }
  }
  if (hotelRequired) for (const direction of ['outward','homeward'] as const) {
    const route=report?.accommodation_routes?.[day?.date??'']?.[direction]
    if (routeText(route??undefined)==='交通时间待确认') unknown++
    else {total+=route!.minutes!;if(route!.source==='ai_estimate'||route!.verified===false)estimated++}
  }
  return {total:unknown?null:total,known:total,unknown,estimated}
}

export function hasVerifiedCoordinates(poi?:POI): poi is POI {
  return !!poi && poi.source==='amap' && poi.verified!==false && poi.coordinates?.length===2 &&
    poi.coordinates.every(Number.isFinite) && Math.abs(poi.coordinates[0])<=180 && Math.abs(poi.coordinates[1])<=90
}


export const trafficIssueCodes=new Set(['route_unknown','route_reference','route_alternative','travel','long_transfer','long_transfer_quality'])
export function activityNotices(issues:Issue[],id:string,label:(issue:Issue)=>string) {
  const selected=issues.filter(i=>i.place_id===id&&!trafficIssueCodes.has(i.code))
  const facts:Record<string,string>={location:'位置',place_verification:'位置',opening_unknown:'开放时间',business_unknown:'营业情况'}
  const pending=[...new Set(selected.filter(i=>i.severity!=='error'&&facts[i.code]).map(i=>facts[i.code]))]
  const output=pending.length?[{key:'pending-'+id,severity:'unverified',text:pending.join('、')+'待确认，出发前请核实。'}]:[]
  const seen=new Set<string>()
  for(const issue of selected.filter(i=>i.severity==='error'||!facts[i.code])) {
    const text=label(issue)
    if(text&&!seen.has(text)){seen.add(text);output.push({key:issue.key,severity:issue.severity,text})}
  }
  return output
}

export function routeTone(route?:Route,severity?:string) {
  if(severity==='error')return 'activity-error'
  if(severity==='warning')return 'activity-issue'
  return !route||route.minutes==null||route.source==='ai_estimate'||route.source==='unknown'||route.verified===false?'muted':'activity-next'
}

export function dayTitle(day:Day|undefined,places:Place[],report?:Report) {
  const names=[...new Set((day?.activities??[]).filter(a=>a.kind!=='rest'&&!report?.activity_intents?.some(i=>i.id===a.id&&i.activity_type==='meal')).map(a=>activityName(a.id,places,report)))]
  return names.length?names.slice(0,2).join('与')+(names.length>2?'等':''):'休息与自由活动'
}
