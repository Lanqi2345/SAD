export type Choice = 'required' | 'preferred'
export type Mode = 'walking' | 'transit' | 'taxi'
export type Style = 'relaxed' | 'balanced' | 'packed' | 'deep'
export interface Preferences {
  start: number; end: number; mode: Mode; style: Style; interests: string[]; request: string
}
export interface Activity { id: string; kind?: 'visit' | 'rest'; start: number; end: number; locked: boolean; note?: string }
export interface Day { date: string; activities: Activity[] }
export interface TripInput extends Preferences {
  name: string; city: string; first: string; last: string; choices: Record<string, Choice>
  arrival?: number | null; departure?: number | null; accommodation?: string
  choice_order: string[]
  fixed: (Activity & {date: string})[]
}
export interface Place { id: string; name: string; city: string; category: string; suggested_stay: number; minimum_stay: number; aliases: string[]; map_poi: string | null; intro?: string | null }
export interface POI { recommendation_reason?: string; included_experiences?: string[]; visit_advice?: { suggested_stay?: number; duration_quote?: string; duration_source?: string; time_quote?: string; time_source?: string }; poi_id: string; name: string; address: string; coordinates: [number, number]; freshness: 'cache' | 'online' }
export interface Route { mode?: Mode; minutes: number; distance: number | null; lines: [number, number][][]; freshness: 'cache' | 'online' }
export interface Issue { key: string; code: string; severity: string; message: string; date: string | null; place_id: string | null; evidence?: unknown }
export interface ManualOpening { date: string; place_id: string; start: number; end: number; source: string }
export interface FrameworkDay { date: string; theme: string; area: string; intensity: string; reason: string; experiences: string[]; flexible: string; core_ids: string[] }
export interface Report { framework?: {days: FrameworkDay[]}; experience_score?: {total: number; dimensions: Record<string,number>}; manual_opening?: ManualOpening[]; digest: string; status: string; issues: Issue[]; routes: Record<string, Route>; locations: Record<string, POI>; omitted: {place_id: string; reason: string}[]; sources?: GuideSource[] }
export interface GuideSource { id: string; source: string; verified: boolean; text?: string; place_id: string }
export interface Guide { stale_dates?: string[]; days: {date: string; overview: string; transport: string; notes: string[]; visits: {id: string; suggestion: string; citations: string[]; quotes: Record<string,string>}[]}[]; sources: GuideSource[] }
export interface Snapshot { revision: number; input_revision: number; days: Day[]; report: Report; guide: Guide | null; confirmed_at: string | null }
export interface Trip extends TripInput { id: string; input_revision: number; draft?: Snapshot | null; formal?: Snapshot | null }
export interface TripListItem extends Trip { plan_status: 'pending' | 'draft' | 'confirmed' | 'changed' }
export interface Account { id: string; email: string; nickname: string; preferences: Partial<Preferences>; admin: boolean }
export interface Job { id: string; status: string; input_revision: number; revision: number
  result: {message?: string; notices?: string[]; report?: {issues: (Partial<Issue> & {message: string})[]}
    preview?: {days: Day[]; report: Report; scope?: string[]}} }
export interface Document { id: string; title: string; content: string; source: string; verified: boolean; version: number; updated_at?: string; valid_from: string | null; valid_to: string | null; facts: Record<string, unknown> }

export const defaults: Preferences = { start: 540, end: 1080, mode: 'transit', style: 'balanced', interests: [], request: '' }
export const clock = (minute: number) => [Math.floor(minute / 60), minute % 60].map(value => String(value).padStart(2,'0')).join(':')
export const minutes = (value: string) => { const [hours, mins] = value.split(':').map(Number); return hours * 60 + mins }
export const categories = ['自然风光', '历史文化', '茶与美食', '城市漫步']
export const supportedCities = ['成都', '上海']
