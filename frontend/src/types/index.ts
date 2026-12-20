export type Choice = 'required' | 'preferred'
export type Mode = 'walking' | 'transit' | 'taxi'
export type Style = 'relaxed' | 'balanced' | 'packed'
export interface Preferences {
  start: number; end: number; mode: Mode; style: Style; interests: string[]; request: string; excluded?: string[]; alternative_modes?: (Mode | 'cycling')[]
}
export interface Activity { id: string; kind?: 'visit' | 'rest'; start: number; end: number; locked: boolean; note?: string }
export interface Day { date: string; activities: Activity[] }
export interface TripInput extends Preferences {
  name: string; city: string; first: string; last: string; choices: Record<string, Choice>
  choice_order: string[]
  fixed: (Activity & {date: string})[]
}
export interface BusinessHours { opentime_week?:string; opentime_today?:string }
export interface Place { id: string; name: string; city: string; category: string; suggested_stay: number; minimum_stay: number; aliases: string[]; map_poi: string | null; intro?: string | null; details?: {business?:BusinessHours;address?:string;district?:string;coordinates?:[number,number];origin?: string; source?: string; quality_status?: string; public_candidate?: boolean; checked_at?: string|null} }
export interface POI { status_notes?:string[]; position_reference?:boolean; reference_name?:string; reference_poi_id?:string; reference_business?:BusinessHours; venue_verified?:boolean; business?:BusinessHours; checked_at?:string|null; access_notice?:string;matched_interests?:string[]; source?:string;verified?:boolean;district?:string;city?:string; recommendation_reason?: string; included_experiences?: string[]; visit_advice?: { suggested_stay?: number; duration_quote?: string; duration_source?: string; time_quote?: string; time_source?: string }; poi_id: string; name: string; address: string; coordinates: [number, number]; freshness: 'cache' | 'online' | 'database_cache' }
export interface Route { source?: string; verified?: boolean; mode?: Mode | 'cycling'; minutes: number | null; distance: number | null; lines: [number, number][][]; freshness: 'cache' | 'online' | 'database_cache' }
export interface Issue { key: string; code: string; severity: string; message: string; date: string | null; place_id: string | null; evidence?: unknown }
export interface ManualOpening { date: string; place_id: string; start: number; end: number; source: string }
export interface FrameworkDay { date: string; theme: string; area: string; intensity: string; reason: string; experiences: string[]; flexible: string; core_ids: string[] }
export interface Report { opening?:Record<string,{facts?:{hours?:Record<string,{start:number;end:number}[]>;closed_dates?:string[]}}[]>; accommodation_routes?: Record<string,{hotel_required?:boolean;outward?:Route|null;homeward?:Route|null}>; meal_arrangements?: {date:string;activity_id:string;label:string;start:number;end:number;embedded:boolean}[]; activity_places?: Record<string,Place>; activity_intents?: {date:string; id:string; name:string; location_name?:string; activity_type:string}[]; daily_metrics?: {date:string; requested_style:string; visit_minutes:number; rest_minutes:number; transfer_minutes:number|null;known_transfer_minutes?:number;unknown_transfer_legs?:number;estimated_transfer_legs?:number}[]; framework?: {days: FrameworkDay[]}; experience_score?: {total: number; day_coverage?: number; dimensions: Record<string,number>}; quality_status?: 'acceptable'|'needs_repair'|'degraded'; experience_issues?: Omit<Issue,'key'>[]; fallback_reasons?: string[]; manual_opening?: ManualOpening[]; digest: string; status: string; issues: Issue[]; routes: Record<string, Route>; locations: Record<string, POI>; omitted: {place_id: string; reason: string}[]; sources?: GuideSource[] }
export interface GuideSource { id: string; source: string; verified: boolean; text?: string; place_id: string }
export interface Guide { stale_dates?: string[]; days: {date: string; overview: string; transport: string; notes: string[]; visits: {id: string; suggestion: string; citations: string[]; quotes: Record<string,string>}[]}[]; sources: GuideSource[] }
export interface Snapshot { revision: number; input_revision: number; days: Day[]; report: Report; guide: Guide | null; confirmed_at: string | null }
export interface Trip extends TripInput { id: string; input_revision: number; draft?: Snapshot | null; formal?: Snapshot | null }
export interface TripListItem extends Trip { plan_status: 'pending' | 'draft' | 'confirmed' | 'changed' }
export interface Account { id: string; email: string; nickname: string; preferences: Partial<Preferences>; admin: boolean }
export interface Job { id: string; status: string; input_revision: number; revision: number
  result: {task_type?:string;formal_revision?:number;completed_days?:number;total_days?:number;failed_dates?:string[];stage?: string; message?: string; notices?: string[]; report?: {issues: (Partial<Issue> & {message: string})[]}
    preview?: {days: Day[]; report: Report; scope?: string[]}} }
export interface Document { id: string; title: string; content: string; source: string; verified: boolean; version: number; updated_at?: string; valid_from: string | null; valid_to: string | null; facts: Record<string, unknown> }

export const defaults: Preferences = { start: 540, end: 1080, mode: 'transit', style: 'balanced', interests: [], request: '' }
export const clock = (minute: number) => [Math.floor(minute / 60), minute % 60].map(value => String(value).padStart(2,'0')).join(':')
export const minutes = (value: string) => { const [hours, mins] = value.split(':').map(Number); return hours * 60 + mins }
export const categories = ['自然风光', '历史文化', '茶与美食', '城市漫步']
export const supportedCities = ['成都', '上海']

// Request whitelist: legacy arrival/hotel/traveler fields never leak from cached profiles.
export function publicPreferences(value:Partial<Preferences>):Preferences {
  return {...defaults,start:value.start??defaults.start,end:value.end??defaults.end,
    style:['relaxed','balanced','packed'].includes(value.style??'')?value.style!:defaults.style,
    interests:[...(value.interests??[])],request:value.request??''}
}
export function tripPayload(value:TripInput):TripInput {
  return {...publicPreferences(value),name:value.name,city:value.city,first:value.first,last:value.last,
    choices:value.choices,choice_order:value.choice_order,fixed:value.fixed,mode:value.mode??defaults.mode,
    excluded:value.excluded??[],alternative_modes:value.alternative_modes??[]}
}
