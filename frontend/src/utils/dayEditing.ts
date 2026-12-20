import type {Day,Snapshot} from '../types'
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
