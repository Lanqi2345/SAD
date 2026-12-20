<script setup lang="ts">
import { activityName, activityOptions, trafficTotal, activityNotices, dayTitle } from '../utils/itinerary'
import { saveDayPayload, preserveDirtyDays, canGenerateGuide } from '../utils/dayEditing'
import { Modal } from 'ant-design-vue'
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { message } from '../stores/notice'
import { ApiError, api, errorMessage, query } from '../api'
import ReferenceGuide from '../components/ReferenceGuide.vue'
import RouteMap from '../components/RouteMap.vue'
import { account, accountReady } from '../stores/account'
import { clock, minutes, type Activity, type Day, type Issue, type Job, type ManualOpening, type Place, type POI, type Report, type Snapshot, type Trip } from '../types'

const route = useRoute()
const router = useRouter()
const id = String(route.params.id)
const path = '/trips/' + id
const trip = ref<Trip>()
const places = ref<Place[]>([])
const days = ref<Day[]>([])
const selected = ref('')
const tab = ref('draft')
const busy = ref(false)
const job = ref<Job>()
const guideProblem = ref(false)
const guideBusy=ref(false)
const guideJob=ref<Job>()
const jobRunning = computed(() => !!job.value && ['queued','planning','guide'].includes(job.value.status))
const error = ref('')
const requestIssues = ref<Issue[]>([])
const editingDates=ref<Record<string,boolean>>({})
const dirtyDates=ref<Record<string,boolean>>({})
const editOriginals=ref<Record<string,Day>>({})
const linkedEdits=ref<Record<string,string[]>>({})
const dirty=computed({get:()=>!!dirtyDates.value[selected.value],set:(value:boolean)=>{dirtyDates.value[selected.value]=value}})
const hasUnsavedChanges=computed(()=>Object.values(dirtyDates.value).some(Boolean))
const isDayEditing=computed(()=>tab.value==='draft'&&!!editingDates.value[selected.value])
const removedPlaces = ref<Record<string,string[]>>({})
const editReports=ref<Record<string,Report>>({})
const editingReport=computed({get:()=>editReports.value[selected.value],set:(value:Report|undefined)=>{if(value)editReports.value[selected.value]=value;else delete editReports.value[selected.value]}})
const paceLabel = (value?:string) => ({relaxed:'轻松',balanced:'适中',packed:'紧凑',deep:'深度'}[value??''] ?? '适中')
const targetDate = ref('')
const moving = ref<Activity>()
const editing = ref<Activity>()

const newId = ref('')
const addMode = ref<'visit'|'rest'>()
const addStart = ref(540)
const addEnd = ref(570)
const searchTerm = ref('')
const searchResults = ref<POI[]>([])
const searchedTerm = ref('')
const searching = ref(false)
const confirmationNote = ref('')
const confirmOpen = ref(false)
let disposed = false
onUnmounted(() => { disposed = true })
const snapshot = computed<Snapshot|undefined>(() => {
  if (tab.value==='formal') return trip.value?.formal??undefined
  if (trip.value?.draft) {
    const base=editingReport.value??trip.value.draft.report
    const all=[trip.value.draft.report,...Object.values(editReports.value)]
    const report={...base,activity_places:Object.assign({},...all.map(r=>r.activity_places??{})),locations:Object.assign({},...all.map(r=>r.locations))}
    return {...trip.value.draft,report}
  }
  if (editingReport.value && trip.value) return {revision:0,input_revision:trip.value.input_revision,days:days.value,
    report:editingReport.value,guide:null,confirmed_at:null}
  return undefined
})
const showExistingPlan = ref(false)
const previewJobIds=ref<Record<string,string>>({})
const editingPreviewJobId=computed({get:()=>previewJobIds.value[selected.value],set:(value:string|undefined)=>{if(value)previewJobIds.value[selected.value]=value;else delete previewJobIds.value[selected.value]}})
const clonePlan = <T,>(value:T):T => JSON.parse(JSON.stringify(value))
const editingPreview=computed({get:()=>!!previewJobIds.value[selected.value],set:(value:boolean)=>{if(!value)delete previewJobIds.value[selected.value]}})
const previewDate = ref('')
const preview = computed(() => {
  const state = job.value
  if (showExistingPlan.value || state?.status !== 'preview' || state.input_revision !== trip.value?.input_revision
    || state.revision !== (trip.value?.draft?.revision ?? 0)) return undefined
  return state.result.preview
})
watch(preview, candidate => { previewDate.value = candidate?.scope?.[0] ?? candidate?.days.find(day=>day.activities.length)?.date ?? '' })
const previewDay = computed(() => preview.value?.days.find(day=>day.date===previewDate.value))
const day = computed(() => (tab.value === 'formal' ? snapshot.value?.days : days.value)?.find(item=>item.date===selected.value))
const orderedActivities = computed(() => [...(day.value?.activities ?? [])].sort((a,b)=>a.start-b.start))
const stopNumbers = (items: Activity[]) => new Map(items.filter(item=>item.kind==='visit').map((item,index)=>[item.id,index+1]))
const visitNumbers = computed(() => stopNumbers(orderedActivities.value))
const dailyFramework = computed(() => {
  const current=preview.value?previewDay.value:day.value
  const report=preview.value?.report??snapshot.value?.report
  if(!current)return undefined
  const districts=[...new Set(current.activities.filter(a=>a.kind==='visit').map(a=>report?.locations[a.id]?.district).filter(Boolean))]
  return {theme:dayTitle(current,places.value,report),area:districts.join('、')||trip.value?.city||''}
})
const dailyOverview = computed(() => {
  const current=preview.value?previewDay.value:day.value
  const report=preview.value?.report??snapshot.value?.report
  const stops=(current?.activities??[]).filter(a=>a.kind==='visit'&&!report?.activity_intents?.some(i=>i.id===a.id&&i.activity_type==='meal'))
  const meals=report?.meal_arrangements??[]
  const visit=stops.reduce((sum,a)=>sum+a.end-a.start-meals.filter(b=>b.embedded&&b.activity_id===a.id).reduce((n,b)=>n+Math.max(0,Math.min(a.end,b.end)-Math.max(a.start,b.start)),0),0)
  return {count:stops.length,visit,traffic:trafficTotal(current,report,!!trip.value?.accommodation)}
})
const previewNumbers = computed(() => stopNumbers(previewDay.value?.activities ?? []))
const missingRouteLines = computed(() => {
  const stops = [...visitNumbers.value.keys()]
  return stops.slice(1).some((id,index)=>!snapshot.value?.report.routes[`${selected.value}/${stops[index]}/${id}`]?.lines?.length)
})
const editableActivities = computed(() => orderedActivities.value.filter(item=>!item.locked && !isFixed(item)))
const currentGuide = computed(() => {
  if (tab.value==='draft' && dirty.value) {
    const saved = snapshot.value?.days.find(item=>item.date===selected.value)
    if (JSON.stringify(saved?.activities) !== JSON.stringify(day.value?.activities)) return undefined
  }
  return snapshot.value?.guide?.days.find(item=>item.date===selected.value)
})
const guideReferences = computed(() => {
  const cited = new Set(currentGuide.value?.visits.flatMap(visit=>visit.citations))
  const references = new Map<string, {label:string; href?:string; ids:string[]; places:Set<string>}>()
  for (const source of snapshot.value?.guide?.sources ?? []) {
    if (!cited.has(source.id)) continue
    let link: URL | undefined
    try {
      const parsed = new URL(source.source)
      if (parsed.protocol==='https:' && !parsed.username && !parsed.password) link=parsed
    } catch { /* Local source names need no URL. */ }
    const key=link?.href ?? source.source
    const reference=references.get(key) ?? {label:link?.hostname ?? (source.source.startsWith('prototype/')?'本地景点目录':source.source),
      href:link?.href,ids:[],places:new Set<string>()}
    reference.ids.push(source.id)
    reference.places.add(name(source.place_id))
    references.set(key,reference)
  }
  return [...references.values()]
})
function visitReferences(citations: string[], quotes: Record<string,string> = {}) {
  return guideReferences.value.flatMap((source,index)=>{
    const ids=source.ids.filter(id=>citations.includes(id))
    return ids.length ? [{number:index+1,quote:ids.map(id=>quotes[id]).filter(Boolean).join('、')}] : []
  })
}
const todayIssues = computed(() => tab.value==='draft' && dirty.value && !editingReport.value ? [] :
  visitorIssues([...(snapshot.value?.report.issues??[]),...requestIssues.value].filter(issue=>!issue.date||issue.date===selected.value)))
const warnings = computed(() => visitorIssues(snapshot.value?.report.issues.filter(issue=>issue.severity!=='error') ?? []))
const options = computed(() => activityOptions(places.value,days.value,preview.value?.report??snapshot.value?.report))
const name = (key:string) => activityName(key,places.value,preview.value?.report??snapshot.value?.report)
function visitDuration(item:Activity) { return `计划停留 ${item.end-item.start} 分钟` }
function durationReference(item:Activity) {
  const p=places.value.find(p=>p.id===item.id)??snapshot.value?.report.activity_places?.[item.id]
  return p?`参考停留约${p.suggested_stay}分钟，可按自己的偏好调整`:''
}
function mealNote(item: Activity) {
  const embedded=(preview.value?.report??snapshot.value?.report)?.meal_arrangements?.filter(b=>b.activity_id===item.id&&b.embedded)
  if (embedded?.length) return embedded.map(b=>`${b.label}：${clock(b.start)}—${clock(b.end)}，建议在景点内或附近解决（已预留用餐时间）`).join('；')
  return ''
}
function cardAdvice(item:Activity) {
  const advice=mealNote(item)
  return advice?[advice]:[]
}
function visitorMessage(issue: Partial<Issue>) {
  if(issue.severity==='error'&&issue.message) return issue.message
  if(issue.code==='duplicate' && issue.message && /\d{4}-\d{2}-\d{2}/.test(issue.message)) return issue.message
  const labels: Record<string,string> = {
    opening_unknown:'开放时间尚未确认，请在出发前查看景点公告',business_unknown:'营业情况请以景点最新公告为准',
    location:'地点位置尚待确认，地图暂不显示',place_verification:'地点信息尚待确认，请检查名称及所在区域',
    route_unknown:'这段交通尚待确认，请预留机动时间',route_reference:'交通时间为参考估计，出发前请确认',
    travel:'两站之间的交通时间可能不足，请调整时间或路线',route_alternative:'本段建议步行，请结合体力安排',
    long_transfer:'本段路程较长，建议预留充足时间',long_transfer_quality:'本段路程较长，可以考虑附近的替代安排',
    booking:'请提前查看是否需要预约',underfilled:'当天安排较宽松，可以补充附近体验',transfer_burden:'当天路途较多，可以减少跨区域安排',
    schedule:'当天时间不足，请检查活动时长和固定时段',scope:'调整超出了指定日期，请检查',activity_scope:'部分活动超出调整范围，请检查',candidate:'部分景点资料缺失，请重新选择或更新信息',dates:'旅行日期与日程不一致，请检查',empty:'请先添加旅行活动',fixed:'安排与固定时间有冲突，请检查',locked:'安排与锁定活动有冲突，请检查',overlap:'活动时间有重叠，请调整',
    stay:'请检查活动是否在当天可用时间内，并预留合适的游览时间',opening:'安排可能不符合景点开放时间，请检查',
    meal_missing:'请预留合理的用餐时间',meal_conflict:'锁定安排附近难以留出用餐时间，请检查',time_intent:issue.message??'', time_constraint:issue.message??'',
    required:'请检查必去景点是否已安排',excluded:'安排中包含你已排除的景点',duplicate:'存在重复活动，请检查',
    nearby_split:'相邻景点分散在不同日期，可考虑集中游览',place_quality:'请确认这项活动是否适合本次旅行',
    accommodation_unknown:'住宿往返交通尚待确认，请预留时间',accommodation:'请为住宿往返预留时间'
  }
  return labels[issue.code??''] ?? ''
}
function visitorReason(text:string) {
  if (/AI|修复|锁定|约束|规划策略|定位证据|综合质量目标|质量阈值|rule_seed|pending-/.test(text)) return ''
  return text.replace(!trip.value?.accommodation ? /[，,；;]?住宿往返\s*0\s*分钟/g : /$^/g,'')
    .replace(/\bpreferred\b/g,'意向景点').replace(/\brequired\b/g,'必去景点').replace(/[；;]{2,}/g,'；')
}
function visitorIssues(issues: Issue[]) {
  const seen=new Set<string>()
  return issues.filter(issue=>!!visitorMessage(issue)&&!['quality_score','quality_requires_repair','theme','underfilled','nearby_split','transfer_burden','long_transfer_quality'].includes(issue.code)).filter(issue=>{
    const family=['opening_unknown','business_unknown'].includes(issue.code)?'opening':['route_unknown','route_reference'].includes(issue.code)?'route':['place_verification','location'].includes(issue.code)?'place':['fixed','locked'].includes(issue.code)?'fixed':visitorMessage(issue)
    const key=[issue.date,issue.place_id,family].join('|')
    if (seen.has(key)) return false
    seen.add(key); return true
  })
}
function warningLabel(issue: Partial<Issue> & {message:string}) {
  return [issue.date,issue.place_id ? name(issue.place_id) : '',visitorMessage(issue)].filter(Boolean).join(' · ')
}
const version = () => ({input_revision:trip.value!.input_revision,revision:trip.value!.draft?.revision??0})
async function loadPlaces() {
  if (trip.value?.city) {
    const params = new URLSearchParams({city: trip.value.city})
    const ids = new Set([...Object.keys(trip.value.choices), ...[trip.value.draft, trip.value.formal].flatMap(s => s?.days.flatMap(d => d.activities.filter(a => a.kind !== 'rest').map(a => a.id)) ?? [])])
    for (const id of ids) params.append('include_ids', id)
    places.value = await api<Place[]>('/places?' + params)
  }
}
async function load() {
  const result = await api<Trip>(path)
  if (disposed || !account.value) return
  const local=clonePlan(days.value)
  trip.value = result
  if (result.draft) days.value = preserveDirtyDays(result.draft.days,local,dirtyDates.value)
  else {
    days.value = []
    const start = Date.parse(result.first), end = Date.parse(result.last)
    for (let offset=0; offset<7 && start + offset*86400000 <= end; offset++) {
      days.value.push({date:new Date(start+offset*86400000).toISOString().slice(0,10),activities:[]})
    }
  }
  const visibleDays = tab.value==='formal' ? result.formal?.days : days.value
  if (!visibleDays?.some(item=>item.date===selected.value)) selected.value=visibleDays?.[0]?.date??''
  editing.value=undefined; moving.value=undefined
  await loadPlaces()
}
watch(account, async user => {
  if (!user) { trip.value=undefined; return }
  try {
    await load()
    if (typeof route.query.job === 'string') {
      tab.value='draft'
      await execute(async () => { await followJob(route.query.job as string) })
    } else {
      tab.value=trip.value?.formal ? 'formal' : 'draft'
    }
  }
  catch (cause) { error.value=errorMessage(cause) }
}, {immediate:true})
watch(selected, () => { moving.value=undefined; editing.value=undefined; addMode.value=undefined; newId.value='' })
watch(tab, () => { selected.value=(tab.value==='formal'?snapshot.value?.days:days.value)?.[0]?.date??'' })
function setTime(item: Activity, key: 'start'|'end', event: Event) {
  const time = minutes((event.target as HTMLInputElement).value)
  if (!Number.isFinite(time)) return
  item[key]=time
  if (key==='start') item.end=time
  dirty.value=true
}
function openAdd(mode: 'visit'|'rest') {
  if (addMode.value===mode) { addMode.value=undefined; return }
  if (!trip.value || !day.value) return
  const afterLast = Math.max(trip.value.start, ...day.value.activities.map(item=>item.end))
  addStart.value=afterLast+30<=trip.value.end ? afterLast : trip.value.start
  addEnd.value=Math.min(trip.value.end,addStart.value+30)
  addMode.value=mode
  newId.value=''
  searchTerm.value=''
  searchedTerm.value=''
  searchResults.value=[]
}
function updateAddTime(field: 'start'|'end', event: Event) {
  const value=minutes((event.target as HTMLInputElement).value)
  if (!Number.isFinite(value)) return
  if (field==='start') { addStart.value=value; addEnd.value=value }
  else addEnd.value=value
}
function addActivity() {
  if (!day.value || !trip.value || !addMode.value || (addMode.value==='visit' && !newId.value)) return
  if (addStart.value<trip.value.start || addEnd.value>trip.value.end || addEnd.value<=addStart.value) {
    message.warning('请在每日可用时段内选择起止时间，结束时间须晚于开始时间')
    return
  }
  if (addMode.value==='visit' && days.value.some(day=>day.activities.some(item=>item.id===newId.value))) {
    message.warning('这个景点已经在行程中，可以编辑或移动原活动')
    return
  }
  const id=addMode.value==='rest'?'rest-'+crypto.randomUUID():newId.value
  day.value.activities.push({id,kind:addMode.value,start:addStart.value,end:addEnd.value,locked:false})
  addMode.value=undefined
  dirty.value=true
}
async function searchPlaces() {
  const term=searchTerm.value.trim()
  if (!trip.value || !term || searching.value) return
  searching.value=true
  try {
    const hits=await api<POI[]>('/map/search'+query({city:trip.value.city,q:term}))
    if (searchTerm.value.trim()===term) { searchResults.value=hits; searchedTerm.value=term }
  } catch(cause) { message.error(errorMessage(cause)) }
  finally { searching.value=false }
}
async function selectSearchResult(hit: POI) {
  await execute(async()=>{
    const place=await api<Place>('/map/places','POST',{city:trip.value!.city,keyword:searchedTerm.value,poi_id:hit.poi_id})
    if (!places.value.some(item=>item.id===place.id)) places.value.push(place)
    newId.value=place.id
    searchResults.value=[]
  })
}
function removeActivity(item: Activity) {
  if (!day.value || busy.value || item.locked || isFixed(item)) return
  if (item.kind==='visit') removedPlaces.value[selected.value]=[...new Set([...(removedPlaces.value[selected.value]??[]),item.id])]
  day.value.activities=day.value.activities.filter(activity=>activity!==item)
  if (editing.value === item) editing.value=undefined
  if (moving.value === item) moving.value=undefined
  dirty.value=true
}
function moveActivity() {
  const item = moving.value
  const next = days.value.find(value=>value.date===targetDate.value)
  if (!item || !next || item.locked || isFixed(item) || moving.value === undefined) return
  const source=selected.value
  if(!editingDates.value[next.date]){editingDates.value[next.date]=true;editOriginals.value[next.date]=clonePlan(next)}
  const group=[...new Set([source,next.date,...(linkedEdits.value[source]??[]),...(linkedEdits.value[next.date]??[])])]
  group.forEach(d=>{linkedEdits.value[d]=group;dirtyDates.value[d]=true})
  removeActivity(item)
  next.activities.push(item)
  selected.value=next.date
  moving.value=undefined
}
function isFixed(item: Activity) { return trip.value?.fixed.some(fixed=>fixed.id===item.id && fixed.date===selected.value) }
async function execute(action: () => Promise<void>) {
  if (busy.value) return
  busy.value=true; error.value=''
  requestIssues.value=[]
  try { await action() } catch (cause) {
    if (cause instanceof ApiError && cause.detail && typeof cause.detail==='object') {
      const detail=cause.detail as {issues?:Issue[]}
      requestIssues.value=Array.isArray(cause.detail)?cause.detail:detail.issues??[]
      const blocker=requestIssues.value.find(i=>i.severity==='error')
      error.value=blocker ? warningLabel(blocker) : requestIssues.value.length ? '' : '暂时未能完成操作，请稍后重试。'
      if(requestIssues.value.length&&!blocker)message.warning('安排已保留，请留意当天的补充提醒。')
    } else error.value=errorMessage(cause)
  }
  finally { busy.value=false }
}
async function followJob(id: string, guideOnly = false, preserveDraft = false) {
  if (!guideOnly) {
    showExistingPlan.value = false
    if (!preserveDraft) {
      editingPreview.value = false
      editingPreviewJobId.value=undefined
      editingReport.value=undefined
    }
  }
  const endpoint = path + '/jobs/' + id
  while (!disposed) {
    const state = await api<Job>(endpoint)
    job.value = state
    if (!['queued','planning','guide'].includes(state.status)) {
      if (!disposed) {
        if (!preserveDraft) await load()
        if (state.status==='completed' && !guideOnly) message.success('行程内容已更新')
        if (state.status==='cancelled') message.warning('已取消生成')
      }
      return state
    }
    await new Promise(resolve=>setTimeout(resolve,850))
  }
}
function needsGuide(plan?:Snapshot|null) {
  return !!plan?.confirmed_at && (!plan.guide||!!plan.guide.stale_dates?.length||plan.guide.days.length<plan.days.length)
}
async function generateGuide() {
  const plan=trip.value?.formal
  if(guideBusy.value||!plan||!needsGuide(plan))return
  guideBusy.value=true;guideProblem.value=false
  try {
    let state=await api<Job>(path+'/guide','POST',{input_revision:plan.input_revision,revision:plan.revision})
    guideJob.value=state
    while(!disposed&&['queued','guide'].includes(state.status)) {
      await new Promise(resolve=>setTimeout(resolve,850))
      state=await api<Job>(path+'/jobs/'+state.id)
      guideJob.value=state
    }
    const result=state
    await load()
    guideProblem.value=result?.status!=='completed'
  } catch {guideProblem.value=true}
  finally{guideBusy.value=false}
}
async function continueEditing() {
  tab.value='draft'
}
async function replanDay() {
  await execute(async () => {
    const date=selected.value
    if((linkedEdits.value[date]??[]).length>1)throw new Error('请先保存跨日移动，再重新规划当天')
    if (!date || !trip.value?.draft || !day.value) throw new Error('请先保存初始行程，再重新规划当天')
    const current=clonePlan(days.value)
    const currentReport=editingReport.value
    const edited=trip.value.draft.days.map(saved=>saved.date===date ? clonePlan(day.value!) : clonePlan(saved))
    const removed=new Set([...(removedPlaces.value[date]??[]),...(trip.value.draft.days.find(d=>d.date===date)?.activities??[])
      .filter(a=>a.kind==='visit'&&!day.value!.activities.some(now=>now.id===a.id)).map(a=>a.id)])
    showExistingPlan.value=false
    const state=await api<Job>(path+'/generate','POST',{...version(),scope:[date],activity_ids:[],draft_days:edited,excluded_place_ids:[...removed].filter(id=>!day.value!.activities.some(a=>a.id===id)),preview_job_id:editingPreviewJobId.value})
    const result=await followJob(state.id,false,true)
    if (result?.status==='preview' && preview.value) {
      editPreview()
      selected.value=date
      message.success('当天新草稿已展示，请检查后保存修改')
    } else {
      days.value=current
      editingReport.value=currentReport
      message.warning('未完成当天重排，已保留你的修改')
    }
  })
}
async function cancel() {
  if (!job.value) return
  try { job.value=await api<Job>(path+'/jobs/'+job.value.id,'DELETE') }
  catch (cause) { error.value=errorMessage(cause) }
}
function editPreview() {
  const candidate=preview.value
  if (!candidate) return
  const date=candidate.scope?.[0] ?? previewDate.value
  const copy=(day:Day): Day => ({...day,activities:day.activities.map(item=>({...item}))})
  if (candidate.scope?.length) {
    const replacements=new Map(candidate.days.filter(day=>candidate.scope?.includes(day.date)).map(day=>[day.date,day]))
    days.value=days.value.map(day=>replacements.has(day.date)?copy(replacements.get(day.date)!):day)
  } else {
    days.value=candidate.days.map(copy)
  }
  selected.value=date
  if(!editingDates.value[date])enterDayEdit()
  editingReport.value=candidate.report
  editingPreview.value=true
  editingPreviewJobId.value=job.value?.id
  showExistingPlan.value=true
  tab.value='draft'
  selected.value=date
  dirty.value=true
}
function enterDayEdit() {
  if(!day.value)return
  editingDates.value[selected.value]=true
  editOriginals.value[selected.value]=clonePlan(day.value)
}
async function leaveDayEdit() {
  const when=selected.value
  const group=linkedEdits.value[when]??[when]
  const discard=()=>{
    group.forEach(date=>{
      const saved=trip.value?.draft?.days.find(d=>d.date===date)??editOriginals.value[date]
      if(saved)days.value=days.value.map(d=>d.date===date?clonePlan(saved):d)
      delete editingDates.value[date];delete dirtyDates.value[date];delete editReports.value[date];delete previewJobIds.value[date];delete linkedEdits.value[date]
    })
    editing.value=undefined
  }
  if(group.some(d=>dirtyDates.value[d]))Modal.confirm({title:'放弃未保存的修改？',content:'该日期的修改将恢复为保存版本。跨日移动涉及的日期会一并恢复。',okText:'放弃修改',cancelText:'继续编辑',onOk:discard})
  else discard()
}
async function persistDays(manual?: ManualOpening[], refresh=false, selectedOnly?:string) {
  const scope=selectedOnly?(linkedEdits.value[selectedOnly]??[selectedOnly]):[]
  const payload=scope.length&&trip.value?.draft?saveDayPayload(trip.value.draft.days,days.value,scope):clonePlan(days.value)
  const saved=await api<Snapshot>(path+'/draft','PUT',{...version(),days:payload,manual_opening:manual,refresh_routes:refresh,preview_job_id:editingPreviewJobId.value})
  const changed=scope.length?scope:days.value.map(d=>d.date)
  for(const date of changed){delete dirtyDates.value[date];delete editingDates.value[date];delete editReports.value[date];delete previewJobIds.value[date];delete linkedEdits.value[date]}
  editingPreview.value=false
  await load()
  return saved
}
async function saveDays() {
  await execute(async () => { await persistDays(undefined,false,selected.value);message.success('修改已保存') })
}
async function refreshRoutes() {
  await execute(async () => {
    await persistDays(undefined,true,selected.value)
    if (missingRouteLines.value) message.warning('部分路段暂未取得高德轨迹')
    else message.success('已更新高德路线')
  })
}
async function reviewDraft(draft:Snapshot) {
  const blocker=draft.report.issues.find(i=>i.severity==='error')
  if (blocker) throw new Error(warningLabel(blocker))
  confirmationNote.value=''
  confirmOpen.value=true
}
async function beginConfirmation() {
  if(hasUnsavedChanges.value){message.warning('请先保存或退出各日期的未保存修改');return}
  if (preview.value) editPreview()
  await execute(async () => reviewDraft(await persistDays()))
}
async function confirm() {
  await execute(async () => {
    let draft=trip.value?.draft
    if (!draft || hasUnsavedChanges.value) throw new Error('请先保存所有日期的修改')
    const blocker=draft.report.issues.find(i=>i.severity==='error')
    if(blocker)throw new Error(warningLabel(blocker))
    await api(path+'/confirm','POST',{...version(),key:crypto.randomUUID(),report_digest:draft.report.digest,
      acknowledge_all:true,note:confirmationNote.value.trim(),replace:!!trip.value?.formal})
    confirmOpen.value=false
    await load()
    tab.value='formal'
    if (route.query.job) await router.replace({path:route.path})
    message.success('正式方案已保存')
  })
}
const stageLabels: Record<string,string> = {initial_plan:'正在设计初步行程',verify_places:'正在验证景点信息',calculate_routes:'正在计算交通路线',schedule:'正在调整具体时间',daily_check:'正在检查每日行程质量',repair:'正在修复部分日期',global_check:'正在检查整体行程',completed:'行程处理完成'}
const statusLabels: Record<string,string> = {failed:'行程生成失败',interrupted:'行程生成中断'}
</script>

<template>
  <main class="shell page">
    <a-alert v-if="error" :message="error" type="error" show-icon closable @close="error=''"/>
    <a-alert v-if="accountReady && !account" message="个人设置暂时无法加载，请刷新页面重试" type="info"/>
    <a-spin v-if="!trip && !error && (!accountReady || account)"/>
    <template v-if="trip">
      <div class="section-line">
        <div><h1>{{ trip.name }}</h1><small class="muted">{{ tab==='formal' ? '已确认的正式方案' : '检查并调整行程' }}</small></div>
        <a-space wrap>
          <a-button v-if="tab==='formal'" type="primary" :disabled="busy" @click="continueEditing">继续调整</a-button>
          <template v-else>
            <RouterLink :to="path">返回选景点</RouterLink>
            <a-button v-if="trip.formal" :disabled="busy" @click="showExistingPlan=true; tab='formal'">查看正式方案</a-button>
            <a-button type="primary"
              :disabled="busy || !(preview?.days ?? days).some(day=>day.activities.length)" @click="beginConfirmation">确认整趟行程</a-button>
          </template>
        </a-space>
      </div>
      <div class="itinerary-workspace">
        <section class="panel stack">
          <h2>{{ preview ? '候选行程预览' : '行程与路线' }}</h2>
          <div class="planner-map stack">
            <div class="map-heading"><h3>高德地图</h3>
              <a-button v-if="!preview && tab==='draft' && !dirty && missingRouteLines" size="small" :disabled="busy" @click="refreshRoutes">更新路线</a-button>
            </div>
            <RouteMap :key="trip.city" :city="trip.city" :day="preview ? previewDay : dirty&&tab==='draft'?undefined:day" :report="preview?.report ?? snapshot?.report"/>
          </div>
          <p v-if="tab==='formal' && snapshot?.report.status==='unverified'" class="planner-preview-note">行程已确认，部分地点或交通仍待核实，请在出发前查看活动提醒。</p>
          <p v-if="preview" class="planner-preview-note">已安排建议时段。部分信息仍需确认，请查看对应日期和活动提示。</p>
          <a-alert v-if="job && ['failed','interrupted'].includes(job.status) && !guideProblem" closable @close="job=undefined" :message="statusLabels[job.status]" type="warning">
            <template #description>
              <p>本次未能生成可用方案，已保留你的原行程和修改。可以稍后重试。</p>
            </template>
          </a-alert>
          <section v-if="dailyFramework" class="stack">
            <h3 v-if="visitorReason(dailyFramework.theme)">{{ visitorReason(dailyFramework.theme) }}</h3>
            <small>{{ dailyFramework.area }}</small>

          </section>
          <small class="muted">{{ dailyOverview.count }} 个景点 · 计划游览 {{ dailyOverview.visit }} 分钟 · {{ dirty&&!editingReport ? '交通待更新' : dailyOverview.traffic.unknown ? '交通时间待确认' : `预计交通 ${dailyOverview.traffic.total} 分钟${dailyOverview.traffic.estimated?'（含估算）':''}` }} · 旅行节奏 {{ paceLabel(trip.style) }}</small>
          <template v-if="preview">
            <a-radio-group v-model:value="previewDate">
              <a-radio-button v-for="item in preview.days" :key="item.date" :value="item.date">{{ item.date }}</a-radio-button>
            </a-radio-group>
            <a-empty v-if="!previewDay?.activities.length" description="当天没有候选活动"/>
            <article v-for="item in previewDay?.activities" :key="item.id" class="day-activity-card preview-activity">
              <div class="day-activity-summary">
              <span><span v-if="previewNumbers.has(item.id)" class="map-stop-number">{{ previewNumbers.get(item.id) }}</span> {{ clock(item.start) }}–{{ clock(item.end) }} · {{ name(item.id) }}</span>
              <small v-if="item.kind!=='rest'" class="activity-time muted">{{ visitDuration(item) }}</small>
              <small v-for="note in cardAdvice(item)" :key="note">{{ note }}</small>
              <small v-if="preview.report?.locations[item.id]?.visit_advice" class="muted">
                <a v-if="preview.report?.locations[item.id]?.visit_advice?.time_source" :href="preview.report?.locations[item.id]?.visit_advice?.time_source" target="_blank" rel="noopener noreferrer">{{ preview.report?.locations[item.id]?.visit_advice?.time_quote }}</a>
              </small>
              <p v-for="notice in activityNotices(visitorIssues(preview.report.issues),item.id,visitorMessage)" :key="notice.key" :class="notice.severity==='error'?'activity-error':notice.severity==='warning'?'activity-issue':'muted'">{{ notice.text }}</p>
              </div>
              <ReferenceGuide v-if="item.kind!=='rest'" :day="previewDay" :report="preview.report" :name="name" :activity-id="item.id"/>
            </article>
            <a-space wrap>
              <a-button :disabled="busy" @click="editPreview">{{ preview.scope?.length ? '采用当天重排并编辑' : '手动调整行程' }}</a-button>
              <a-button v-if="trip.draft || trip.formal" @click="showExistingPlan=true">查看已保存方案</a-button>
            </a-space>
          </template>
          <template v-else>
          <a-alert v-if="editingPreview" message="当前显示建议时段，保存草稿时会重新校验。" type="info"/>
          <a-empty v-if="tab==='formal' && !snapshot" description="尚未确认正式方案"/>
          <template v-else>
            <div v-if="canGenerateGuide(trip.formal,trip.input_revision,tab)" class="day-toolbar">
              <small class="muted">{{ guideBusy ? `已完成${guideJob?.result.completed_days??0}/${guideJob?.result.total_days??trip.formal?.days.length??0}天` : guideProblem ? '部分日期攻略尚未完成，可继续生成；已有内容已保留。' : needsGuide(trip.formal) ? '可为已确认行程补充详细攻略。' : '详细攻略已生成。' }}</small>
              <a-button :loading="guideBusy" :disabled="guideBusy||!needsGuide(trip.formal)" @click="generateGuide">生成详细攻略</a-button>
            </div>
            <a-radio-group v-model:value="selected" :disabled="busy">
              <a-radio-button v-for="item in (tab==='draft'?days:snapshot?.days)" :key="item.date" :value="item.date">{{ item.date }}</a-radio-button>
            </a-radio-group>
            <a-alert v-if="tab==='draft' && snapshot && snapshot.input_revision!==trip.input_revision" message="旅行需求已变化，请重新生成或按当前输入保存草稿" type="warning"/>
            <div v-if="tab==='draft' && day" class="day-toolbar">
              <div>
                <strong>{{ day.date }} · {{ orderedActivities.length }} 项活动</strong>

              <small class="muted">{{ dirty ? '当前日期有未保存修改' : isDayEditing ? '正在编辑当前日期' : '' }}</small>
              </div>
              <a-button v-if="!isDayEditing" :disabled="busy" @click="enterDayEdit">手动调整行程</a-button>
              <a-space v-else wrap>
                <a-button :disabled="busy" @click="replanDay()">重新规划当天</a-button>
                <a-button :disabled="busy || !dirty" @click="saveDays">保存修改</a-button>
                <a-button :disabled="busy" @click="leaveDayEdit">退出编辑</a-button>

              </a-space>
            </div>
            <a-empty v-if="!orderedActivities.length" description="当天暂无活动"/>
            <article v-for="item in orderedActivities" :key="item.id" class="day-activity-card">
              <div class="day-activity-summary">
                <div><strong class="activity-title"><span v-if="visitNumbers.has(item.id)" class="map-stop-number">{{ visitNumbers.get(item.id) }}</span> {{ name(item.id) }}</strong><small class="activity-time">{{ clock(item.start) }}–{{ clock(item.end) }}</small></div>
                <a-space wrap>
                  <a-tag v-if="isFixed(item)" color="green">固定</a-tag>
                  <a-tag v-else-if="item.locked">已锁定</a-tag>
                  <template v-if="isDayEditing && !isFixed(item)">
                    <a-button size="small" :disabled="busy" @click="item.locked=!item.locked; dirty=true; if(item.locked) {editing=undefined; moving=undefined}">{{ item.locked ? '解锁' : '锁定' }}</a-button>
                    <a-button v-if="!item.locked" size="small" :disabled="busy" @click="editing=editing===item?undefined:item;moving=undefined">{{ editing===item?'收起':'编辑' }}</a-button>
                  </template>
                </a-space>
              </div>
              <div v-if="isDayEditing && editing===item && !item.locked && !isFixed(item)" class="activity-editor fields">
                <label v-if="item.kind!=='rest'">景点<a-select v-model:value="item.id" aria-label="替换活动地点" :disabled="busy" :options="options" @change="dirty=true"/></label>
                <small v-if="item.kind!=='rest'" class="muted">{{ durationReference(item) }}</small>
                <div class="pair">
                  <label>开始时间<input type="time" :value="clock(item.start)" :disabled="busy" @change="setTime(item,'start',$event)"></label>
                  <label>结束时间<input type="time" :value="clock(item.end)" :disabled="busy" @change="setTime(item,'end',$event)"></label>
                </div>
                <a-space wrap>
                  <a-button v-if="days.length>1" size="small" :disabled="busy" @click="moving=item;targetDate=''">移动到其他日期</a-button>
                  <a-button size="small" danger :disabled="busy" @click="removeActivity(item)">移除活动</a-button>
                </a-space>
                <a-space v-if="moving===item" wrap>
                  <a-select v-model:value="targetDate" :options="days.filter(d=>d.date!==selected).map(d=>({value:d.date}))" placeholder="选择日期" style="width:155px"/>
                  <a-button :disabled="busy||!targetDate" @click="moveActivity">确认移动</a-button>
                  <a-button :disabled="busy" @click="moving=undefined">取消</a-button>
                </a-space>
              </div>
              <div v-if="editing!==item" class="activity-card-details">
              <small v-if="item.kind!=='rest'" class="muted">{{ visitDuration(item) }}</small>
              <small v-for="note in cardAdvice(item)" :key="note">{{ note }}</small>
              <small v-if="snapshot?.report?.locations[item.id]?.visit_advice" class="muted">
                <a v-if="snapshot?.report?.locations[item.id]?.visit_advice?.time_source" :href="snapshot?.report?.locations[item.id]?.visit_advice?.time_source" target="_blank" rel="noopener noreferrer">{{ snapshot?.report?.locations[item.id]?.visit_advice?.time_quote }}</a>
              </small>

              <a-tag v-if="snapshot?.report.manual_opening?.some(check=>check.date===selected && check.place_id===item.id && check.start===item.start && check.end===item.end)" color="green">已人工核实</a-tag>
              <p v-for="notice in activityNotices(todayIssues,item.id,visitorMessage)" :key="notice.key" :class="notice.severity==='error'?'activity-error':notice.severity==='warning'?'activity-issue':'muted'">{{ notice.text }}</p>
              <section v-for="visit in currentGuide?.visits.filter(visit=>visit.id===item.id)" :key="visit.id" class="activity-tip">
                <strong>AI 游玩攻略</strong>
                <p>{{ visit.suggestion }}
                  <abbr v-for="reference in visitReferences(visit.citations,visit.quotes)" :key="reference.number" :title="reference.quote">[{{ reference.number }}]</abbr>
                </p>
              </section>
              <ReferenceGuide v-if="item.kind!=='rest'" :day="day" :report="snapshot?.report" :name="name" :activity-id="item.id"/>
              </div>
            </article>
            <template v-if="isDayEditing">
              <div class="day-footer">
                <template v-for="mode in (['visit','rest'] as const)" :key="mode">
                  <div><a-button :disabled="busy || !day" @click="openAdd(mode)">{{ mode==='visit' ? '＋ 添加景点活动' : '＋ 添加休息' }}</a-button></div>
                  <div v-if="addMode===mode" class="activity-editor fields">
                    <template v-if="mode==='visit'">
                      <a-select v-model:value="newId" show-search option-filter-prop="label" :options="options" placeholder="选择或筛选现有景点"/>
                      <a-input-search v-model:value="searchTerm" enter-button="高德搜索" placeholder="搜索其他景点" :loading="searching" @search="searchPlaces"/>
                      <div v-for="hit in searchResults" :key="hit.poi_id" class="place-row">
                        <span>{{ hit.name }}<small>{{ hit.address }}</small></span>
                        <a-button size="small" :disabled="busy" @click="selectSearchResult(hit)">选用</a-button>
                      </div>
                    </template>
                    <div class="pair">
                      <label>开始时间<input type="time" :value="clock(addStart)" @change="updateAddTime('start',$event)"></label>
                      <label>结束时间<input type="time" :value="clock(addEnd)" @change="updateAddTime('end',$event)"></label>
                    </div>
                    <a-space><a-button type="primary" :disabled="busy || (mode==='visit' && !newId)" @click="addActivity">加入当天</a-button><a-button @click="addMode=undefined">取消</a-button></a-space>
                  </div>
                </template>
              </div>
            </template>
            <template v-if="snapshot">
              <template v-for="issue in todayIssues.filter(issue=>!issue.place_id)" :key="issue.key"><p v-if="issue.severity==='unverified'" class="muted">{{ visitorMessage(issue) }}</p><a-alert v-else :message="visitorMessage(issue)" :type="issue.severity==='error'?'error':'warning'"/></template>
              <details v-if="snapshot.report.omitted.length"><summary>未安排的可选景点</summary>
                <p v-for="item in snapshot.report.omitted" :key="item.place_id">{{ name(item.place_id) }} · {{ item.reason }}</p>
              </details>
              <article v-if="currentGuide" :key="currentGuide.date">
                <p>{{ currentGuide.overview }}</p><p>{{ currentGuide.transport }}</p>
                <ul><li v-for="note in currentGuide.notes" :key="note">{{ note }}</li></ul>
                <details v-if="guideReferences.length" class="guide-references">
                  <summary>当日参考资料</summary>
                  <ol>
                    <li v-for="source in guideReferences" :key="source.ids[0]">
                      <a v-if="source.href" :href="source.href" target="_blank" rel="noopener noreferrer">{{ source.label }} ↗</a>
                      <span v-else>{{ source.label }}</span> · {{ [...source.places].join('、') }}
                    </li>
                  </ol>
                </details>
              </article>
            </template>
          </template>
          </template>
        </section>
      </div>
      <a-modal :open="jobRunning && job?.status!=='guide' && job?.result.task_type!=='guide'" :title="job?.status==='guide'?'正在整理游玩攻略':'正在安排旅行行程'"
        :footer="null" :closable="false" :mask-closable="false" :keyboard="false" centered>
        <div class="planning-dialog"><a-spin/><p role="status">{{ stageLabels[job?.result.stage ?? 'initial_plan'] ?? '正在处理行程' }}</p></div>
        <a-button @click="cancel">取消生成</a-button>
      </a-modal>
      <a-modal v-model:open="confirmOpen" :title="trip.formal?'替换正式方案':'保存正式方案'" :confirm-loading="busy"
        ok-text="确认保存" cancel-text="返回检查"
        @ok="confirm">
        <p>{{ trip.formal?'本次确认将替换现有正式方案。':'请核对日期、日程与攻略后确认。' }}</p>
        <ul>
          <li v-for="item in trip.draft?.days" :key="item.date">{{ item.date }} · {{ item.activities.length }} 项活动</li>
        </ul>
        <details v-if="warnings.length"><summary>{{ warnings.length }} 项风险提示（统一确认）</summary><ul><li v-for="issue in warnings" :key="issue.key">{{ warningLabel(issue) }}</li></ul></details>
        <p>点击确认保存，表示已查看当前安排及待核实提醒；未核实信息将继续保留。</p>
        <a-textarea v-model:value="confirmationNote" :maxlength="300" aria-label="确认备注（选填）" placeholder="备注（选填）"/>
      </a-modal>
    </template>
  </main>
</template>

