import type {Activity,Day,Snapshot} from '../types'
export const cloneDays = <T,>(value:T):T => JSON.parse(JSON.stringify(value))
export function saveDayPayload(saved:Day[],local:Day[],dates:string[]) {
  return saved.map(day=>dates.includes(day.date)?cloneDays(local.find(d=>d.date===day.date)??day):cloneDays(day))
}
export function preserveDirtyDays(saved:Day[],local:Day[],dirty:Record<string,boolean>) {
  return saved.map(day=>cloneDays(dirty[day.date]?local.find(d=>d.date===day.date)??day:day))
}
export function canGenerateGuide(formal:Snapshot|null|undefined,inputRevision:number,tab:string) {
  return tab==='formal'&&!!formal?.confirmed_at&&formal.input_revision===inputRevision
}

export function activityTimeCheck(item:Activity,day:Day,start:number,end:number,fixedIds:string[]=[],routes:Record<string,{minutes:number|null;verified?:boolean;source?:string}>={}){
  const clock=(n:number)=>`${String(Math.floor(n/60)).padStart(2,'0')}:${String(n%60).padStart(2,'0')}`
  const errors={start:[] as string[],end:[] as string[],advice:[] as string[],conflicts:[] as string[]}
  if(!Number.isFinite(item.start)||item.start<start)errors.start.push(`开始时间不能早于${clock(start)}。`)
  if(!Number.isFinite(item.end)||item.end>end)errors.end.push(`结束时间超出当天游玩范围，请调整至${clock(end)}之前。`)
  if(item.end<=item.start)errors.end.push('结束时间必须晚于开始时间。')
  for(const other of day.activities){
    if(other===item||item.end<=other.start||item.start>=other.end)continue
    if((item.locked||fixedIds.includes(item.id))&&(other.locked||fixedIds.includes(other.id)))errors.end.push(`与固定或锁定活动（${clock(other.start)}—${clock(other.end)}）重叠，请调整时间。`)
    else {errors.advice.push('存在可调整的活动重叠，可重新规划当天协调；保存前需要解决。');errors.conflicts.push('活动时间重叠。')}
  }
  const visits=day.activities.filter(a=>(a.kind??'visit')==='visit').slice().sort((a,b)=>a.start-b.start)
  const index=visits.indexOf(item)
  if(index>0){
    const previous=visits[index-1],route=routes[`${day.date}/${previous.id}/${item.id}`]
    if(route?.minutes!=null&&item.start-previous.end<route.minutes){errors.advice.push('交通间隔可能不足，可通过重新规划当天协调。');if(route.verified!==false&&route.source!=='ai_estimate')errors.conflicts.push('交通间隔不足。')}
  }
  return {...errors,blocking:[...errors.start,...errors.end],saveBlocking:[...errors.start,...errors.end,...errors.conflicts]}
}
export function replanDayPayload(saved:Day[],local:Day[],date:string){
  return saveDayPayload(saved,local,[date])
}
export function applyDayReplan(local:Day[],replacement:Day[],date:string){
  return local.map(d=>cloneDays(d.date===date?replacement.find(x=>x.date===date)??d:d))
}
