import type { Activity, Day, Place, Report, Route, POI, Issue } from '../types'

export function activityName(id:string,places:Place[],report?:Report) {
  const intent=report?.activity_intents?.find(a=>a.id===id)
  const value=intent?.name||intent?.location_name||report?.activity_places?.[id]?.name||report?.locations?.[id]?.name||places.find(p=>p.id===id)?.name
  return value && !/^(pending-|segment-|amap-)/.test(value) ? value : id.startsWith('rest-')?'休息':'景点信息待确认'
}
export function activityOptions(places:Place[],days:Day[],report?:Report) {
  const entries=new Map(places.map(p=>[p.id,{value:p.id,label:p.name}]))
  for (const day of days) for (const a of day.activities) if (a.kind!=='rest') entries.set(a.id,{value:a.id,label:activityName(a.id,places,report)})
  return [...entries.values()]
}
export function otherVisitDates(id:string,currentDate:string,days:Day[],places:Place[],report?:Report){
  const poi=(key:string)=>report?.locations[key]?.poi_id||report?.activity_places?.[key]?.map_poi||places.find(p=>p.id===key)?.map_poi
  const target=poi(id)
  return days.filter(d=>d.date!==currentDate&&d.activities.some(a=>(a.kind??'visit')==='visit'&&
    (a.id===id||!!target&&poi(a.id)===target))).map(d=>d.date)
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
export function activityNotices(issues:Issue[],id:string,label:(issue:Issue)=>string,showFacts=true) {
  const selected=issues.filter(i=>i.place_id===id&&!trafficIssueCodes.has(i.code))
  const facts:Record<string,string>={location:'位置',place_verification:'位置',opening_unknown:'开放时间',business_unknown:'营业情况'}
  const pending=showFacts?[...new Set(selected.filter(i=>i.severity!=='error'&&facts[i.code]).map(i=>facts[i.code]))]:[]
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

export function placeFacts(id:string,day:Day|undefined,report?:Report){
  const point=report?.locations[id]
  const weekday=day?(new Date(day.date+'T12:00:00Z').getUTCDay()+6)%7:0
  const records=report?.opening?.[`${day?.date}/${id}`]??[]
  const periods=records.flatMap(r=>r.facts?.hours?.[String(weekday)]??[])
  const clock=(n:number)=>`${String(Math.floor(n/60)).padStart(2,'0')}:${String(n%60).padStart(2,'0')}`
  const opening=[...new Set(periods.map(w=>`${clock(w.start)}—${clock(w.end)}`))].join('、')
  const closed=records.some(r=>r.facts?.closed_dates?.includes(day?.date??''))
  const intent=report?.activity_intents?.find(i=>i.id===id&&i.date===day?.date)
  const venueParts=intent?.name.match(/[0-9]+层|观光厅|观景台|校区|分馆/g)??[]
  const sameVenue=!point?.position_reference&&venueParts.every(part=>point?.name?.includes(part))
  const hours=point?.source==='amap'?(sameVenue?point.business:(point.reference_business??point.business)):undefined
  const week=typeof hours?.opentime_week==='string'?hours.opentime_week.trim():''
  const today=typeof hours?.opentime_today==='string'?hours.opentime_today.trim():''
  const checked=point?.checked_at?.slice(0,10)
  const reference=week?`参考开放时间（高德）：${week}`:today?`查询当日营业时间参考（高德${checked?'，记录日期'+checked:''}）：${today}`:''
  const displayReference=(!point||point.source!=='amap'||sameVenue)?reference:`具体场所开放时间待核实${reference?'；关联建筑'+reference+'（不一定适用于具体场所）':''}`
  const stateText=[point?.name,point?.reference_name,...(point?.status_notes??[]),(point as POI&{business_status?:string})?.business_status].filter(Boolean).join(' ')
  const state=stateText.match(/暂停开放|暂不开放|临时闭馆|临时关闭|暂停营业|暂时关闭|维修闭馆/)?.[0]
  return {opening:closed?'当日不开放':opening||displayReference||'暂无开放时间信息',address:point?.address??'',position:hasVerifiedCoordinates(point),
    positionNote:point?.position_reference?`使用${point.reference_name??'关联建筑'}参考坐标，具体场所身份尚待核实`:'',
    risk:state?`高德记录标注“${state}”，实际旅行日期的开放情况请核实`:''}
}
export function cachedLocations(report:Report,places:Place[]):Report{
  const locations={...report.locations}
  for(const p of places){
    const d=p.details
    const existing=locations[p.id]
    if(existing?.source==='amap'&&existing.poi_id===p.map_poi&&d?.source==='amap'&&d.business&&!existing.business){
      locations[p.id]={...existing,business:d.business,checked_at:d.checked_at}
    }
    if(!hasVerifiedCoordinates(locations[p.id])&&p.map_poi&&d?.source==='amap'&&d.checked_at&&d.coordinates){
      const poi={...d,name:p.name,poi_id:p.map_poi,address:d.address??'',coordinates:d.coordinates,source:'amap',freshness:'database_cache' as const}
      if(hasVerifiedCoordinates(poi))locations[p.id]=poi
    }
  }
  return {...report,locations}
}
export function guideNoteVisible(text:string){
  if(/^开放、票价、预约及访客限制.*核实/.test(text))return false
  return !(/待核实|暂无|尚未|请核对|以官方.*核实/.test(text)&&/开放|位置|交通|资料|票价/.test(text)&&!/关闭|闭馆|停业|预约|入校|限流|限制|禁止/.test(text))
}

export function sightseeingActivities(day:Day|undefined,report?:Report){
  return (day?.activities??[]).filter(a=>(a.kind??'visit')==='visit'&&!report?.activity_intents?.some(i=>i.id===a.id&&i.date===day?.date&&i.activity_type!=='sightseeing'))
}

export function dayTitle(day:Day|undefined,places:Place[],report?:Report) {
  const names=[...new Set(sightseeingActivities(day,report).map(a=>activityName(a.id,places,report)))]
  return names.length?names.slice(0,2).join('与')+(names.length>2?'等':''):'休息与自由活动'
}
