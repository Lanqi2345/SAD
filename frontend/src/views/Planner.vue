<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { message } from '../stores/notice'
import { api, errorMessage, query } from '../api'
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
const jobRunning = computed(() => !!job.value && ['queued','planning','guide'].includes(job.value.status))
const error = ref('')
const dirty = ref(false)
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
const checked = ref<string[]>([])
const confirmOpen = ref(false)
const manualOpen = ref(false)
const manualRows = ref<ManualOpening[]>([])
const manualNote = ref('')
let disposed = false
onUnmounted(() => { disposed = true })
const snapshot = computed(() => tab.value === 'formal' ? trip.value?.formal : trip.value?.draft)
const showExistingPlan = ref(false)
const editingPreview = ref(false)
const previewDate = ref('')
const preview = computed(() => {
  const state = job.value
  if (showExistingPlan.value || state?.status !== 'preview' || state.input_revision !== trip.value?.input_revision
    || state.revision !== (trip.value?.draft?.revision ?? 0)) return undefined
  return state.result.preview
})
watch(preview, candidate => { previewDate.value = candidate?.scope?.[0] ?? candidate?.days.find(day=>day.activities.length)?.date ?? '' })
const previewDay = computed(() => preview.value?.days.find(day=>day.date===previewDate.value))
const previewUnknown = computed(() => new Set(preview.value?.report.issues
  .filter(issue=>issue.code==='opening_unknown' && issue.date===previewDate.value).map(issue=>issue.place_id)))
const day = computed(() => (tab.value === 'formal' ? snapshot.value?.days : days.value)?.find(item=>item.date===selected.value))
const orderedActivities = computed(() => [...(day.value?.activities ?? [])].sort((a,b)=>a.start-b.start))
const stopNumbers = (items: Activity[]) => new Map(items.filter(item=>item.kind==='visit').map((item,index)=>[item.id,index+1]))
const visitNumbers = computed(() => stopNumbers(orderedActivities.value))
const dailyFramework = computed(() => {
  const report = preview.value?.report ?? snapshot.value?.report
  const date = preview.value ? previewDate.value : selected.value
  return report?.framework?.days.find(day=>day.date===date)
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
const todayIssues = computed(() => tab.value==='draft' && dirty.value ? [] :
  snapshot.value?.report.issues.filter(issue=>!issue.date || issue.date===selected.value) ?? [])
const warnings = computed(() => snapshot.value?.report.issues.filter(issue=>issue.severity==='warning') ?? [])
const options = computed(() => places.value.map(place=>({value:place.id,label:place.name})))
const name = (key: string) => key.startsWith('rest-free-') ? '自由活动' : key.startsWith('rest-lunch-') ? '午餐' : key.startsWith('rest-dinner-') ? '晚餐' : key.startsWith('rest-') ? '休息' : places.value.find(place=>place.id===key)?.name ?? snapshot.value?.report.locations[key]?.name ?? preview.value?.report.locations[key]?.name ?? key
function visitDuration(item: Activity, report?: Report) {
  const advice = report?.locations[item.id]?.visit_advice
  if (advice?.duration_quote) return `计划停留 ${item.end-item.start} 分钟 · 景点资料：${advice.duration_quote}`
  const duration=item.end-item.start
  const place=places.value.find(place=>place.id===item.id)
  if (!place) return `计划停留 ${duration} 分钟`
  if (duration<place.minimum_stay) return `计划停留 ${duration} 分钟 · 建议至少 ${place.minimum_stay} 分钟`
  return `计划停留 ${duration} 分钟 · 估算游览约 ${place.suggested_stay >= 120 ? +(place.suggested_stay / 60).toFixed(1) + " 小时" : place.suggested_stay + " 分钟"}`
}
function mealNote(item: Activity) {
  if (item.kind==='rest') return ''
  return [[720,'午餐'],[1080,'晚餐']].filter(([at])=>item.start<=Number(at)+30 &&
    item.end>=Math.max(item.start,Number(at))+40).map(([,label])=>label+'可在此站安排，预留约 40 分钟').join(' · ')
}
function warningLabel(issue: Partial<Issue> & {message:string}) {
  if (issue.code && ['route_alternative','long_transfer','travel','route_unknown'].includes(issue.code) && issue.evidence && typeof issue.evidence==='object') {
    const {from,to,minutes}=issue.evidence as {from?:string;to?:string;minutes?:number}
    if (from && to) {
      const detail = issue.code==='route_alternative' && typeof minutes==='number'
        ? `高德步行约 ${minutes} 分钟（暂无公交路线）` : issue.message
      return [issue.date,`${name(from)} → ${name(to)}`,detail].filter(Boolean).join(' · ')
    }
  }
  return [issue.date,issue.place_id ? name(issue.place_id) : '',issue.message].filter(Boolean).join(' · ')
}
const version = () => ({input_revision:trip.value!.input_revision,revision:trip.value!.draft?.revision??0})
async function loadPlaces() {
  if (trip.value?.city) places.value = await api<Place[]>('/places' + query({city:trip.value.city}))
}
async function load() {
  const result = await api<Trip>(path)
  if (disposed || !account.value) return
  trip.value = result
  if (result.draft) days.value = structuredClone(result.draft.days)
  else {
    days.value = []
    const start = Date.parse(result.first), end = Date.parse(result.last)
    for (let offset=0; offset<7 && start + offset*86400000 <= end; offset++) {
      days.value.push({date:new Date(start+offset*86400000).toISOString().slice(0,10),activities:[]})
    }
  }
  const visibleDays = tab.value==='formal' ? result.formal?.days : days.value
  if (!visibleDays?.some(item=>item.date===selected.value)) selected.value=visibleDays?.[0]?.date??''
  checked.value = []; editing.value=undefined; moving.value=undefined; dirty.value = false
  await loadPlaces()
}
watch(account, async user => {
  if (!user) { trip.value=undefined; return }
  try {
    await load()
    if (typeof route.query.job === 'string') {
      tab.value='draft'
      await execute(async () => { await followJob(route.query.job as string); await ensureGuide() })
    } else {
      tab.value=trip.value?.formal ? 'formal' : 'draft'
      if (tab.value==='draft') await execute(() => ensureGuide())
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
  day.value.activities=day.value.activities.filter(activity=>activity!==item)
  if (editing.value === item) editing.value=undefined
  if (moving.value === item) moving.value=undefined
  dirty.value=true
}
function moveActivity() {
  const item = moving.value
  const next = days.value.find(value=>value.date===targetDate.value)
  if (!item || !next || item.locked || isFixed(item) || moving.value === undefined) return
  removeActivity(item)
  next.activities.push(item)
  selected.value=next.date
  moving.value=undefined
}
function isFixed(item: Activity) { return trip.value?.fixed.some(fixed=>fixed.id===item.id && fixed.date===selected.value) }
async function execute(action: () => Promise<void>) {
  if (busy.value) return
  busy.value=true; error.value=''
  try { await action() } catch (cause) { error.value=errorMessage(cause) }
  finally { busy.value=false }
}
async function followJob(id: string, guideOnly = false) {
  if (!guideOnly) {
    showExistingPlan.value = false
    editingPreview.value = false
  }
  const endpoint = path + '/jobs/' + id
  while (!disposed) {
    const state = await api<Job>(endpoint)
    job.value = state
    if (!['queued','planning','guide'].includes(state.status)) {
      if (!disposed) {
        await load()
        if (state.status==='completed' && !guideOnly) message.success('行程内容已更新')
        if (state.status==='cancelled') message.warning('已取消生成')
      }
      return state
    }
    await new Promise(resolve=>setTimeout(resolve,850))
  }
}
function needsGuide(draft?: Snapshot | null) {
  return !!draft && draft.input_revision===trip.value?.input_revision && draft.report.status==='valid'
    && draft.days.some(day=>day.activities.some(item=>item.kind!=='rest'))
    && (!draft.guide || !!draft.guide.stale_dates?.length)
}
async function ensureGuide(retry = false) {
  if (disposed || preview.value || dirty.value) return
  if (!needsGuide(trip.value?.draft)) { guideProblem.value=false; return }
  guideProblem.value=false
  try {
    const state=await api<Job>(path+'/guide'+(retry?'':'?automatic=true'),'POST',version())
    const result=['queued','planning','guide'].includes(state.status) ? await followJob(state.id,true) : state
    if (!disposed && state.status==='completed') await load()
    if (!disposed) guideProblem.value=result?.status!=='completed' || needsGuide(trip.value?.draft)
  } catch {
    if (!disposed) guideProblem.value=true
  }
}
async function continueEditing() {
  tab.value='draft'
  await execute(() => ensureGuide())
}
async function replanDay() {
  await execute(async () => {
    const date = selected.value
    const activityIds = editableActivities.value.map(item=>item.id)
    if (!date || (orderedActivities.value.length && !activityIds.length)) throw new Error('当天没有可重排的活动')
    if (dirty.value || !trip.value?.draft || trip.value.draft.input_revision!==trip.value.input_revision) {
      await persistDays()
    }
    const state = await api<Job>(path+'/generate','POST',{...version(),scope:[date],activity_ids:activityIds})
    await followJob(state.id)
    if (preview.value) {
      previewDate.value=date
      editPreview()
      message.success('已自动调整当天时段，请检查后保存草稿')
    } else if (job.value?.status==='unchanged') {
      message.warning('未找到更合适的时段，已保留当天安排')
    } else if (job.value?.status==='guide_failed') {
      await ensureGuide()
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
  editingPreview.value=true
  showExistingPlan.value=true
  tab.value='draft'
  selected.value=date
  dirty.value=true
}
async function persistDays(manual?: ManualOpening[]) {
  const saved=await api<Snapshot>(path+'/draft','PUT',{...version(),days:days.value,manual_opening:manual})
  editingPreview.value=false
  await load()
  return saved
}
async function saveDays() {
  await execute(async () => { await persistDays(); message.success('草稿已保存'); await ensureGuide() })
}
async function refreshRoutes() {
  await execute(async () => {
    await persistDays()
    if (missingRouteLines.value) message.warning('部分路段暂未取得高德轨迹')
    else message.success('已更新高德路线')
    await ensureGuide()
  })
}
async function reviewDraft(draft: Snapshot) {
  const issues=draft.report.issues.filter(issue=>['error','unverified'].includes(issue.severity))
  const blocker=issues.find(issue=>issue.code!=='opening_unknown')
  if (blocker) {
    throw new Error([blocker.date, blocker.place_id ? name(blocker.place_id) : '', (blocker.code==='location' ? '暂未取得高德定位，请稍后再点「确认整趟行程」重试。' : blocker.message)].filter(Boolean).join(' · '))
  }
  if (issues.length) {
    manualRows.value=draft.days.flatMap(day=>day.activities
      .filter(item=>issues.some(issue=>issue.date===day.date && issue.place_id===item.id))
      .map(item=>({date:day.date,place_id:item.id,start:item.start,end:item.end,source:''})))
    manualNote.value=''
    manualOpen.value=true
    return
  }
  await ensureGuide()
  if (disposed) return
  if (!warnings.value.length) {
    await confirm()
    return
  }
  confirmOpen.value=true
}
async function beginConfirmation() {
  if (preview.value) editPreview()
  await execute(async () => reviewDraft(await persistDays()))
}
async function saveManualOpening() {
  if (!manualRows.value.length) return
  await execute(async()=>{
    const reviews=manualRows.value.map(row=>({...row,source:manualNote.value.trim()}))
    const saved=await persistDays([...(trip.value?.draft?.report.manual_opening ?? []), ...reviews])
    manualOpen.value=false
    await reviewDraft(saved)
  })
}
async function confirm() {
  await execute(async () => {
    const draft=trip.value?.draft
    if (!draft || dirty.value) throw new Error('请先保存最新草稿')
    await api(path+'/confirm','POST',{...version(),key:crypto.randomUUID(),report_digest:draft.report.digest,
      acknowledged:checked.value,replace:!!trip.value?.formal})
    confirmOpen.value=false
    await load()
    tab.value='formal'
    if (route.query.job) await router.replace({path:route.path})
    message.success('正式方案已保存')
  })
}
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
          <p v-if="preview" class="planner-preview-note">已安排建议时段。标为「开放待核实」的景点请在确认行程时统一核实。</p>
          <a-alert v-if="job && ['failed','interrupted'].includes(job.status) && !guideProblem" closable @close="job=undefined" :message="statusLabels[job.status]" type="warning">
            <template #description>
              <p v-if="job.result.message">{{ job.result.message }}</p>
              <p v-for="(issue,index) in job.result.report?.issues.filter(item=>item.code!=='opening_unknown' && item.severity!=='warning')" :key="index">
                {{ issue.code==='empty' ? '当前日期和时间窗内没有可安排的景点。可以减少必游地点或调整游玩时间。' : warningLabel(issue) }}
              </p>
            </template>
          </a-alert>
          <section v-if="dailyFramework" class="stack">
            <h3>{{ dailyFramework.theme }}</h3>
            <small>{{ dailyFramework.area }} · {{ dailyFramework.intensity }}</small>
            <p>{{ dailyFramework.reason }}</p>
            <p v-if="dailyFramework.experiences.length">{{ dailyFramework.experiences.join(' · ') }}</p>
            <small v-if="dailyFramework.flexible">{{ dailyFramework.flexible }}</small>
          </section>
          <template v-if="preview">
            <a-radio-group v-model:value="previewDate">
              <a-radio-button v-for="item in preview.days" :key="item.date" :value="item.date">{{ item.date }}</a-radio-button>
            </a-radio-group>
            <a-empty v-if="!previewDay?.activities.length" description="当天没有候选活动"/>
            <article v-for="item in previewDay?.activities" :key="item.id" class="day-activity-card preview-activity">
              <div class="day-activity-summary">
              <span><span v-if="previewNumbers.has(item.id)" class="map-stop-number">{{ previewNumbers.get(item.id) }}</span> {{ clock(item.start) }}–{{ clock(item.end) }} · {{ name(item.id) }}</span>
              <small v-if="item.kind!=='rest'" class="activity-time muted">{{ visitDuration(item, preview.report) }}</small>
              <small v-if="preview.report?.locations[item.id]?.recommendation_reason">{{ preview.report?.locations[item.id]?.recommendation_reason }}</small>
              <small v-if="preview.report?.locations[item.id]?.included_experiences?.length">沿途体验 · {{ preview.report?.locations[item.id]?.included_experiences?.join('、') }}</small>
              <small v-if="item.note">{{ item.note }}</small>
              <small v-if="mealNote(item)">{{ mealNote(item) }}</small>
              <small v-if="preview.report?.locations[item.id]?.visit_advice" class="muted">
                <a v-if="preview.report?.locations[item.id]?.visit_advice?.duration_source" :href="preview.report?.locations[item.id]?.visit_advice?.duration_source" target="_blank" rel="noopener noreferrer">游览时长出处</a>
                <a v-if="preview.report?.locations[item.id]?.visit_advice?.time_source" :href="preview.report?.locations[item.id]?.visit_advice?.time_source" target="_blank" rel="noopener noreferrer">{{ preview.report?.locations[item.id]?.visit_advice?.time_quote }}</a>
              </small>
              <a-tag v-if="previewUnknown.has(item.id)" color="orange">开放待核实</a-tag>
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
            <div v-if="!dirty && needsGuide(trip?.draft) && (tab==='draft' || snapshot?.revision===trip?.draft?.revision)" class="day-toolbar">
              <small class="muted">{{ guideProblem ? 'AI 攻略尚未生成成功，可以重试。' : '正在等待生成当前行程的 AI 攻略。' }}</small>
              <a-button :disabled="busy" @click="execute(() => ensureGuide(true))">生成 AI 攻略</a-button>
            </div>
            <a-radio-group v-model:value="selected" :disabled="busy">
              <a-radio-button v-for="item in (tab==='draft'?days:snapshot?.days)" :key="item.date" :value="item.date">{{ item.date }}</a-radio-button>
            </a-radio-group>
            <a-alert v-if="tab==='draft' && snapshot && snapshot.input_revision!==trip.input_revision" message="旅行需求已变化，请重新生成或按当前输入保存草稿" type="warning"/>
            <div v-if="tab==='draft' && day" class="day-toolbar">
              <div>
                <strong>{{ day.date }} · {{ orderedActivities.length }} 项活动</strong>
                <small class="muted">{{ dirty ? '有未保存的修改' : editableActivities.length ? `可调整 ${editableActivities.length} 项 · 固定和锁定时段会保留` : '固定和锁定的活动会保留' }}</small>
              </div>
              <a-space wrap>
                <a-button :disabled="busy || !dirty" @click="saveDays">保存草稿</a-button>
                <a-button :disabled="busy || (orderedActivities.length > 0 && !editableActivities.length)" @click="replanDay">
                  {{ !orderedActivities.length ? '推荐当天行程' : '自动调整当天时间' }}
                </a-button>
              </a-space>
            </div>
            <a-empty v-if="!orderedActivities.length" description="当天暂无活动"/>
            <article v-for="item in orderedActivities" :key="item.id" class="day-activity-card">
              <div class="day-activity-summary">
                <div><strong class="activity-title"><span v-if="visitNumbers.has(item.id)" class="map-stop-number">{{ visitNumbers.get(item.id) }}</span> {{ name(item.id) }}</strong><small class="activity-time">{{ clock(item.start) }}–{{ clock(item.end) }}</small></div>
                <a-space wrap>
                  <a-tag v-if="isFixed(item)" color="green">固定</a-tag>
                  <a-tag v-else-if="item.locked">已锁定</a-tag>
                  <template v-if="tab==='draft' && !isFixed(item)">
                    <a-button size="small" :disabled="busy" @click="item.locked=!item.locked; dirty=true; if(item.locked) {editing=undefined; moving=undefined}">{{ item.locked ? '解锁' : '锁定' }}</a-button>
                    <a-button v-if="!item.locked" size="small" :disabled="busy" @click="editing=editing===item?undefined:item;moving=undefined">{{ editing===item?'收起':'编辑' }}</a-button>
                  </template>
                </a-space>
              </div>
              <div v-if="tab==='draft' && editing===item && !item.locked && !isFixed(item)" class="activity-editor fields">
                <label v-if="item.kind!=='rest'">景点<a-select v-model:value="item.id" aria-label="替换活动地点" :disabled="busy" :options="options" @change="dirty=true"/></label>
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
              <small v-if="item.kind!=='rest'" class="muted">{{ visitDuration(item, snapshot?.report) }}</small>
              <small v-if="snapshot?.report?.locations[item.id]?.recommendation_reason">{{ snapshot?.report?.locations[item.id]?.recommendation_reason }}</small>
              <small v-if="snapshot?.report?.locations[item.id]?.included_experiences?.length">沿途体验 · {{ snapshot?.report?.locations[item.id]?.included_experiences?.join('、') }}</small>
              <small v-if="item.note">{{ item.note }}</small>
              <small v-if="mealNote(item)">{{ mealNote(item) }}</small>
              <small v-if="snapshot?.report?.locations[item.id]?.visit_advice" class="muted">
                <a v-if="snapshot?.report?.locations[item.id]?.visit_advice?.duration_source" :href="snapshot?.report?.locations[item.id]?.visit_advice?.duration_source" target="_blank" rel="noopener noreferrer">游览时长出处</a>
                <a v-if="snapshot?.report?.locations[item.id]?.visit_advice?.time_source" :href="snapshot?.report?.locations[item.id]?.visit_advice?.time_source" target="_blank" rel="noopener noreferrer">{{ snapshot?.report?.locations[item.id]?.visit_advice?.time_quote }}</a>
              </small>
              <a-tag v-if="todayIssues.some(issue=>issue.place_id===item.id && issue.code==='opening_unknown')" color="orange">开放待核实</a-tag>
              <a-tag v-if="snapshot?.report.manual_opening?.some(check=>check.date===selected && check.place_id===item.id && check.start===item.start && check.end===item.end)" color="green">已人工核实</a-tag>
              <p v-for="issue in todayIssues.filter(issue=>issue.place_id===item.id && issue.code!=='opening_unknown')" :key="issue.key" class="activity-issue">{{ issue.code==='location' ? '高德定位待重试' : issue.message }}</p>
              <section v-for="visit in currentGuide?.visits.filter(visit=>visit.id===item.id)" :key="visit.id" class="activity-tip">
                <strong>AI 游玩攻略</strong>
                <p>{{ visit.suggestion }}
                  <abbr v-for="reference in visitReferences(visit.citations,visit.quotes)" :key="reference.number" :title="reference.quote">[{{ reference.number }}]</abbr>
                </p>
              </section>
              <ReferenceGuide v-if="item.kind!=='rest'" :day="day" :report="snapshot?.report" :name="name" :activity-id="item.id"/>
              </div>
            </article>
            <template v-if="tab==='draft'">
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
              <a-alert v-for="issue in todayIssues.filter(issue=>!issue.place_id)" :key="issue.key" :message="issue.message" :type="issue.severity==='error'?'error':'warning'"/>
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
      <a-modal :open="jobRunning" :title="job?.status==='guide'?'正在整理游玩攻略':'正在安排旅行行程'"
        :footer="null" :closable="false" :mask-closable="false" :keyboard="false" centered>
        <div class="planning-dialog"><a-spin/><p role="status">正在准备结果，请稍等片刻。</p></div>
        <a-button @click="cancel">取消生成</a-button>
      </a-modal>
      <a-modal v-model:open="manualOpen" title="核实景点开放时间" :confirm-loading="busy"
        ok-text="全部已核实，保存并继续" cancel-text="取消" @ok="saveManualOpening">
        <p>请核对以下 {{ manualRows.length }} 个开放时段，全部可以游览后统一确认。</p>
        <div class="manual-opening-list">
          <p v-for="item in manualRows" :key="item.date+'/'+item.place_id">
            {{ item.date }} · {{ name(item.place_id) }} · {{ clock(item.start) }}–{{ clock(item.end) }}
          </p>
        </div>
        <a-textarea v-model:value="manualNote" :maxlength="300" aria-label="统一核实备注（选填）" placeholder="统一核实备注（选填）"/>
      </a-modal>
      <a-modal v-model:open="confirmOpen" :title="trip.formal?'替换正式方案':'保存正式方案'" :confirm-loading="busy"
        ok-text="确认保存" cancel-text="返回检查"
        :ok-button-props="{disabled:!warnings.every(issue=>checked.includes(issue.key))}" @ok="confirm">
        <p>{{ trip.formal?'本次确认将替换现有正式方案。':'请核对日期、日程与攻略后确认。' }}</p>
        <ul>
          <li v-for="item in trip.draft?.days" :key="item.date">{{ item.date }} · {{ item.activities.length }} 项活动</li>
        </ul>
        <a-checkbox-group v-model:value="checked" class="confirmation-warnings" :options="warnings.map(issue=>({value:issue.key,label:warningLabel(issue)}))"/>
      </a-modal>
    </template>
  </main>
</template>

