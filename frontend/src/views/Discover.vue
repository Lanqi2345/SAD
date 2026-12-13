<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { message } from '../stores/notice'
import { api, errorMessage, query } from '../api'
import { account } from '../stores/account'
import { categories, clock, supportedCities, type Document, type Place, type Trip } from '../types'

const route = useRoute()
const city = ref(typeof route.query.city === 'string' ? route.query.city : supportedCities[0])
const search = ref('')
const category = ref('')
const onlyFavorites = ref(false)
const loading = ref(false)
const error = ref('')
const places = ref<Place[]>([])
const favorites = ref<string[]>([])
const savingFavorites = ref<string[]>([])
const selected = ref<Place>()
const trips = ref<Trip[]>([])
const selectedTrip = ref<string>()
const documents = ref<Document[]>([])
const detailsLoading = ref(false)
const detailsError = ref('')
const feedback = ref('')
const visible = computed(() => places.value.filter(place=>!onlyFavorites.value || favorites.value.includes(place.id)))
const matchingTrips = computed(() => trips.value.filter(trip=>trip.city===selected.value?.city))
const weekdays = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
const localDate = () => new Intl.DateTimeFormat('sv-SE').format(new Date())
function documentStatus(doc: Document) {
  if (!doc.verified) return '游览参考 · 时效信息需核实'
  const today = localDate()
  if (!doc.valid_from || !doc.valid_to) return '适用日期需核实'
  if (doc.valid_to < today) return '适用期已过'
  if (doc.valid_from > today) return '尚未到适用期'
  return '已核实'
}
function sourceLink(source: string) {
  try {
    const url = new URL(source)
    return url.protocol === 'https:' && !url.username && !url.password ? url : undefined
  } catch { return undefined }
}
function openingHours(doc: Document) {
  const hours = doc.facts.hours as Record<string, {start: number; end: number; last_entry?: number|null}[]> | undefined
  return weekdays.flatMap((label, index) => {
    const windows = hours?.[index]
    if (!windows) return []
    return [label + ' ' + (windows.map(window => clock(window.start) + '–' + clock(window.end)
      + (window.last_entry == null ? '' : '（最晚入场 ' + clock(window.last_entry) + '）')).join('、') || '闭馆')]
  })
}
let requestNumber = 0
let detailsRequest = 0
async function load() {
  const id = ++requestNumber
  loading.value = true
  error.value = ''
  try {
    const records = await api<Place[]>('/places' + query({city:city.value,q:search.value,category:category.value,include_intro:'true'}))
    if (id === requestNumber) places.value = records
  } catch (cause) { if (id === requestNumber) error.value = errorMessage(cause) }
  finally { if (id === requestNumber) loading.value = false }
}
watch([city,category], load, {immediate:true})
watch(account, async user => {
  favorites.value = []; trips.value = []
  if (user) try {
    const [fetchedFavorites,fetchedTrips] = await Promise.all([api<string[]>('/favorites'),api<Trip[]>('/trips')])
    if (account.value?.id === user.id) { favorites.value = fetchedFavorites; trips.value = fetchedTrips }
  } catch (cause) { message.error(errorMessage(cause)) }
}, {immediate:true})
async function favorite(place: Place) {
  if (savingFavorites.value.includes(place.id)) return
  const owner = account.value?.id
  savingFavorites.value.push(place.id)
  try {
    const exists = favorites.value.includes(place.id)
    await api('/favorites/' + place.id, exists ? 'DELETE' : 'PUT')
    if (account.value?.id === owner) {
      favorites.value = exists ? favorites.value.filter(id=>id!==place.id) : [...favorites.value,place.id]
      message.success(exists ? '已取消收藏' : '已收藏「' + place.name + '」')
    }
  } catch (cause) { message.error(errorMessage(cause)) }
  finally { savingFavorites.value = savingFavorites.value.filter(id=>id!==place.id) }
}
async function open(place: Place) {
  const id = ++detailsRequest
  selected.value = place; documents.value = []; feedback.value = ''; selectedTrip.value=undefined
  detailsLoading.value = true; detailsError.value = ''
  try {
    const result = await api<Document[]>('/places/' + place.id + '/knowledge')
    if (id === detailsRequest) documents.value = result
  } catch (cause) { if (id === detailsRequest) detailsError.value = errorMessage(cause) }
  finally { if (id === detailsRequest) detailsLoading.value = false }
}
async function addToTrip() {
  const place = selected.value
  const matching = trips.value.find(trip=>trip.id===selectedTrip.value)
  if (!place || !matching) return
  try {
    const fresh=await api<Trip>('/trips/'+matching.id)
    const {id,draft,formal,...input}=fresh
    if (!input.choices[place.id]) input.choices[place.id]='preferred'
    await api('/trips/'+id,'PUT',input)
    message.success('景点已加入旅行')
  } catch (cause) { message.error(errorMessage(cause)) }
}
async function sendFeedback() {
  if (!selected.value || !feedback.value.trim()) return
  try { await api('/places/' + selected.value.id + '/feedback','POST',{content:feedback.value}); feedback.value=''; message.success('反馈已提交') }
  catch (cause) { message.error(errorMessage(cause)) }
}
</script>

<template>
  <main class="shell page stack">
    <h1>发现景点</h1>
    <a-space wrap>
      <a-input v-model:value="city" list="cities" placeholder="城市" @press-enter="load"/>
      <datalist id="cities"><option v-for="option in supportedCities" :key="option" :value="option"/></datalist>
      <a-input-search v-model:value="search" placeholder="搜索景点" enter-button @search="load"/>
      <a-select v-model:value="category" :options="[{value:'',label:'全部分类'},...categories.map(value=>({value}))]"/>
      <a-checkbox v-if="account" v-model:checked="onlyFavorites">仅收藏</a-checkbox>
    </a-space>
    <a-alert v-if="error" :message="error" type="error"/>
    <a-spin v-if="loading"/>
    <a-empty v-else-if="!visible.length && !error" description="没有匹配的景点"/>
    <div class="card-grid discovery-grid">
      <article class="panel discovery-card" :class="{'is-favorite':favorites.includes(place.id)}" v-for="place in visible" :key="place.id">
        <div class="place-card-meta"><span>{{ place.city }} · {{ place.category }}</span>
          <span v-if="favorites.includes(place.id)" class="place-favorite-tag">★ 已收藏</span></div>
        <h3>{{ place.name }}</h3>
        <p v-if="place.intro" class="place-card-intro">{{ place.intro }}</p>
        <p class="place-card-duration">建议游览 <strong>{{ place.suggested_stay }} 分钟</strong></p>
        <a-space wrap class="place-card-actions"><a-button @click="open(place)">查看资料</a-button>
          <a-button v-if="account" class="favorite-button" :class="{'is-active':favorites.includes(place.id)}"
            :aria-pressed="favorites.includes(place.id)" :aria-label="(favorites.includes(place.id)?'取消收藏':'收藏')+place.name"
            :loading="savingFavorites.includes(place.id)" @click="favorite(place)">{{ favorites.includes(place.id)?'★ 已收藏':'☆ 收藏' }}</a-button></a-space>
      </article>
    </div>
    <a-drawer :open="!!selected" :title="selected?.name" width="min(540px, 100vw)" @close="selected=undefined">
      <div v-if="selected" class="place-detail">
        <div class="place-detail-overview">
          <div class="place-card-meta"><span>{{ selected.city }} · {{ selected.category }}</span>
            <span v-if="favorites.includes(selected.id)" class="place-favorite-tag">★ 已收藏</span></div>
          <p class="place-card-duration">建议游览 <strong>{{ selected.suggested_stay }} 分钟</strong></p>
        </div>
        <section class="place-detail-section">
          <h2>游览资料</h2>
          <a-spin v-if="detailsLoading"/>
          <template v-else-if="detailsError">
            <a-alert type="error" :message="detailsError"/>
            <a-button size="small" @click="open(selected)">重新加载</a-button>
          </template>
          <p v-else-if="!documents.length" class="place-detail-empty">{{ selected.map_poi
            ? '该地点来自高德，目前只有基础地点信息，暂无游览介绍。开放时间、票价和预约请以景点公告为准。'
            : '暂无游览介绍。开放时间、票价和预约请以景点公告为准。' }}</p>
          <article class="place-document" v-for="doc in documents" :key="doc.id">
            <h3>{{ doc.title }}</h3>
            <a-tag :color="documentStatus(doc)==='已核实'?'green':'orange'">{{ documentStatus(doc) }}</a-tag>
            <p class="place-document-content">{{ doc.content }}</p>
            <template v-if="documentStatus(doc)==='已核实'">
              <ul v-if="openingHours(doc).length" class="place-opening-hours">
                <li v-for="window in openingHours(doc)" :key="window">{{ window }}</li>
              </ul>
              <p v-if="Array.isArray(doc.facts.closed_dates) && doc.facts.closed_dates.length">临时闭馆 {{ doc.facts.closed_dates.join('、') }}</p>
              <p v-if="typeof doc.facts.booking_required==='boolean'">{{ doc.facts.booking_required ? '资料标注需预约' : '资料标注无需预约' }}</p>
              <p v-if="doc.facts.booking_note">{{ doc.facts.booking_note }}</p>
            </template>
            <dl class="place-document-meta">
              <dt>来源</dt><dd><a v-if="sourceLink(doc.source)" :href="sourceLink(doc.source)?.href" target="_blank" rel="noopener noreferrer">{{ sourceLink(doc.source)?.hostname }} ↗</a>
                <span v-else>{{ doc.source.startsWith('prototype/') ? '本地景点目录' : doc.source }}</span></dd>
              <dt>更新时间</dt><dd>{{ doc.updated_at ? new Date(doc.updated_at).toLocaleDateString('zh-CN') : '未记录' }} · 版本 {{ doc.version }}</dd>
              <template v-if="doc.valid_from || doc.valid_to"><dt>适用日期</dt>
                <dd>{{ doc.valid_from && doc.valid_to ? doc.valid_from + ' 至 ' + doc.valid_to : doc.valid_from ? '自 ' + doc.valid_from : '截至 ' + doc.valid_to }}</dd></template>
            </dl>
          </article>
        </section>
        <template v-if="account">
          <section class="place-detail-section">
            <h2>加入旅行</h2>
            <a-space v-if="matchingTrips.length" wrap>
              <a-select v-model:value="selectedTrip" class="place-trip-select" aria-label="选择同城旅行" placeholder="选择同城旅行"
                :options="matchingTrips.map(trip=>({value:trip.id,label:trip.name}))"/>
              <a-button :disabled="!selectedTrip" @click="addToTrip">加入旅行</a-button>
            </a-space>
            <p v-else class="muted">暂无 {{ selected.city }} 的旅行。<RouterLink to="/trips">去创建旅行</RouterLink></p>
          </section>
          <section class="place-detail-section">
            <h2>资料反馈</h2>
            <a-textarea v-model:value="feedback" aria-label="资料反馈" placeholder="哪里需要更正？" :maxlength="1000"/>
            <div><a-button :disabled="!feedback.trim()" @click="sendFeedback">提交反馈</a-button></div>
          </section>
        </template>
      </div>
    </a-drawer>
  </main>
</template>
