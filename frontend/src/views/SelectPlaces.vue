<script setup lang="ts">
import { computed, ref, watch, onUnmounted } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { Modal } from 'ant-design-vue'
import { api, errorMessage, query } from '../api'
import { account, accountReady } from '../stores/account'
import { message } from '../stores/notice'
import RouteMap from '../components/RouteMap.vue'
import type { Choice, Job, Place, POI, Trip } from '../types'

let disposed=false
onUnmounted(()=>{disposed=true})
const router = useRouter()
const path = '/trips/' + String(useRoute().params.id)
const trip = ref<Trip>()
const places = ref<Place[]>([])
const favorites = ref<string[]>([])
const locations = ref<Record<string, POI>>({})
const mapHits = ref<POI[]>([])
const suggestions = ref<(POI & {keyword: string})[]>([])
const loadingSuggestions = ref(false)
const hasPreferences = computed(() => !!(trip.value?.request.trim() || trip.value?.interests.length))
const showSuggestions = computed(() => hasPreferences.value && !filterFavorites.value && !keyword.value.trim())
const imported = ref<Record<string, string>>({})
const keyword = ref('')
const searchedKeyword = ref('')
const filterFavorites = ref(false)
const focus = ref('')
const busy = ref(false)
const searching = ref(false)
const importing = ref(false)
const error = ref('')
const savedChoices = ref('')
const choiceState = (value: Trip) => JSON.stringify([value.choices, value.choice_order])
const changed = computed(() => !!trip.value && choiceState(trip.value) !== savedChoices.value)
const selectedPlaces = computed(() => (trip.value?.choice_order ?? []).flatMap(id => {
  const place = places.value.find(item => item.id === id)
  return place ? [place] : []
}))
function move(index: number, delta: number) {
  const order = trip.value?.choice_order
  if (!order || index + delta < 0 || index + delta >= order.length) return
  order.splice(index + delta, 0, ...order.splice(index, 1))
}
const recommendedPlaces = computed(() => places.value.filter(place =>
  (filterFavorites.value ? favorites.value.includes(place.id) : (keyword.value.trim() ? !place.id.startsWith('amap-') : place.details?.origin==='seed'))
  && !trip.value?.choices[place.id]
  && (place.name + place.category).includes(keyword.value.trim())))
const pins = computed(() => {
  const results = showSuggestions.value ? suggestions.value : searchedKeyword.value && !filterFavorites.value ? mapHits.value : []
  const catalog = (results.length ? selectedPlaces.value : [...selectedPlaces.value, ...recommendedPlaces.value]).flatMap(place => {
    const hit = locations.value[place.id]
    return hit ? [{...hit, marker_id: place.id, name:place.name, selected: !!trip.value?.choices[place.id]}] : []
  })
  const selectedIds = new Set(catalog.map(hit => hit.poi_id))
  return [...catalog, ...results.filter(hit => !selectedIds.has(hit.poi_id)).map(hit => ({...hit, marker_id: hit.poi_id}))]
})
watch(keyword, () => { searchedKeyword.value=''; mapHits.value=[]; focus.value='' })
watch(filterFavorites, () => { focus.value='' })
watch(account, async user => {
  if (!user) { trip.value=undefined; return }
  try {
    const result=await api<Trip>(path)
    const catalogParams = new URLSearchParams({city: result.city})
    for (const id of Object.keys(result.choices)) catalogParams.append('include_ids', id)
    const [catalog, savedFavorites]=await Promise.all([
      api<Place[]>('/places?'+catalogParams), api<string[]>('/favorites'),
    ])
    const originalChoices=choiceState(result)
    for (const id of result.choice_order) result.choices[id]="preferred"
    trip.value=result
    places.value=catalog
    favorites.value=savedFavorites
    savedChoices.value=originalChoices
    const params = new URLSearchParams({city:result.city})
    for (const id of result.choice_order) params.append('ids', id)
    if (hasPreferences.value) void loadSuggestions()
    try { locations.value={...await api<Record<string,POI>>('/map/catalog?'+params), ...locations.value} }
    catch (cause) { message.warning(errorMessage(cause)) }
  } catch (cause) { error.value=errorMessage(cause) }
}, {immediate:true})

async function loadSuggestions() {
  if(loadingSuggestions.value)return
  loadingSuggestions.value=true
  try {
    for(const phase of ['database','map','web']) {
      if(disposed)return
      try {
        const batch=await api<(POI & {keyword:string})[]>(path+'/place-recommendations?phase='+phase)
        if(disposed)return
        suggestions.value=[...new Map([...suggestions.value,...batch].map(h=>[h.poi_id,h])).values()]
      } catch { /* Keep existing recommendations, search and generation available. */ }
    }
  } finally {loadingSuggestions.value=false}
}

function choice(id: string, value: Choice | '') {
  if (!trip.value) return
  if (value) {
    if (!trip.value.choices[id]) trip.value.choice_order.push(id)
    trip.value.choices[id]=value
  } else {
    delete trip.value.choices[id]
    trip.value.choice_order=trip.value.choice_order.filter(key=>key!==id)
    if (focus.value===id) focus.value=''
  }
}
function placeForHit(hit: POI) {
  return imported.value[hit.poi_id] ?? places.value.find(place =>
    place.map_poi===hit.poi_id || locations.value[place.id]?.poi_id===hit.poi_id)?.id
}
function hitSelected(hit: POI) {
  const id=placeForHit(hit)
  return !!id && !!trip.value?.choices[id]
}
async function usePoi(hit: POI, searchTerm = searchedKeyword.value) {
  if (!trip.value || importing.value) return
  importing.value=true
  try {
    let id=placeForHit(hit)
    if (!id) {
      const place=await api<Place>('/map/places','POST',{city:trip.value.city,keyword:searchTerm,poi_id:hit.poi_id})
      if (!places.value.some(item=>item.id===place.id)) places.value.push(place)
      id=place.id
      imported.value[hit.poi_id]=id
    }
    locations.value[id]=hit
    if (!trip.value.choices[id]) choice(id,'preferred')
  } catch (cause) { message.error(errorMessage(cause)) }
  finally { importing.value=false }
}
async function onlineSearch() {
  const term=keyword.value.trim()
  if (!term || !trip.value || searching.value) return
  searching.value=true
  filterFavorites.value=false
  try {
    const hits=await api<POI[]>('/map/search'+query({city:trip.value.city,q:term}))
    if (keyword.value.trim() !== term) return
    mapHits.value=hits
    searchedKeyword.value=term
    focus.value=''
  } catch (cause) { message.error(errorMessage(cause)) }
  finally { searching.value=false }
}
async function saveChoices() {
  if (!trip.value || !changed.value) return
  const {id, draft, formal, ...input}=trip.value
  const saved=await api<Trip>(path,'PUT',input)
  trip.value={...saved,draft,formal}
  savedChoices.value=choiceState(saved)
}
async function execute(action: () => Promise<void>) {
  if (busy.value || importing.value) return
  busy.value=true
  error.value=''
  try { await action() }
  catch (cause) { error.value=errorMessage(cause) }
  finally { busy.value=false }
}
onBeforeRouteLeave(() => {
  if (importing.value) return false
  if (!changed.value) return true
  if (busy.value) return false
  return new Promise<boolean>(resolve => {
    Modal.confirm({
      title:'稍后继续选择景点？',
      content:'先保存已选景点和意愿顺序，下次可以接着安排。',
      okText:'保存并稍后继续',
      cancelText:'留在此页',
      async onOk() {
        try { await saveChoices(); resolve(true) }
        catch (cause) { message.error(errorMessage(cause)); throw cause }
      },
      onCancel() { resolve(false) },
    })
  })
})
async function generate() {
  await execute(async()=>{
    await saveChoices()
    const current=trip.value!
    const job=await api<Job>(path+'/generate','POST',{input_revision:current.input_revision,revision:current.draft?.revision??0})
    await router.push({path:path+'/itinerary',query:{job:job.id}})
  })
}
</script>

<template>
  <main class="shell page">
    <a-alert v-if="error" :message="error" type="error" closable @close="error=''"/>
    <a-alert v-if="accountReady && !account" message="个人设置暂时无法加载，请刷新页面重试" type="info"/>
    <a-spin v-if="!trip && !error && (!accountReady || account)"/>
    <template v-if="trip">
      <div class="section-line">
        <h1>{{ trip.name }}</h1>
        <a-space wrap>
          <a-button :disabled="busy || importing" @click="router.push(path+'/details')">上一步：旅行需求</a-button>
          <a-button v-if="trip.draft||trip.formal" :disabled="busy || importing" @click="router.push(path+'/itinerary')">查看现有行程</a-button>
        </a-space>
      </div>
      <div class="workspace">
        <aside class="panel place-sidebar">
          <div class="place-sidebar-heading">
            <div><h2>选择景点</h2><p>{{ trip.city }} · {{ trip.first }} 至 {{ trip.last }}</p></div>
          </div>
          <a-input-search v-model:value="keyword" placeholder="输入景点名称" enter-button="搜索" allow-clear
            :loading="searching" :disabled="busy" @search="onlineSearch"/>
          <a-checkbox v-model:checked="filterFavorites">仅看收藏</a-checkbox>

          <section v-if="selectedPlaces.length" class="place-group" aria-label="已选景点">
            <h3>已选景点（按意愿排序） <span>{{ selectedPlaces.length }}</span></h3>
            <div class="place-list">
              <div v-for="(place,index) in selectedPlaces" :key="place.id" class="place-row">
                <div><button class="place-map-link" :disabled="!locations[place.id]" @click="focus=place.id">{{ index + 1 }}. {{ place.name }}</button>
                  <span v-if="favorites.includes(place.id)" class="place-favorite-tag">★ 已收藏</span></div>
                <a-space size="small">
                  <a-button size="small" :disabled="busy || importing || index===0" @click="move(index,-1)">上移</a-button>
                  <a-button size="small" :disabled="busy || importing || index===selectedPlaces.length-1" @click="move(index,1)">下移</a-button>
                  <a-button size="small" :disabled="busy || importing" @click="choice(place.id,'')">移除</a-button>
                </a-space>
              </div>
            </div>
          </section>

          <section v-if="searchedKeyword && !filterFavorites" class="place-group">
            <h3>高德搜索结果 <span>{{ mapHits.length }}</span></h3>
            <div v-if="mapHits.length" class="place-list">
              <div v-for="hit in mapHits" :key="hit.poi_id" class="place-row">
                <div><button class="place-map-link" @click="focus=hitSelected(hit) && locations[placeForHit(hit)!] ? placeForHit(hit)! : hit.poi_id">{{ hit.name }}</button><small v-if="hit.address">{{ hit.address }}</small><small v-if="hit.access_notice" class="muted">{{ hit.access_notice }}</small></div>
                <a-button size="small" :disabled="busy || importing || hitSelected(hit)" @click="usePoi(hit)">
                  {{ hitSelected(hit) ? '已选' : '加入' }}
                </a-button>
              </div>
            </div>
            <a-empty v-else description="高德未找到匹配景点"/>
          </section>

          <section v-if="showSuggestions" class="place-group" aria-label="按旅行需求推荐">
            <h3>按旅行需求推荐</h3>
            <a-spin v-if="loadingSuggestions"/>
            <div v-if="suggestions.length" class="place-list">
              <div v-for="hit in suggestions" :key="hit.poi_id" class="place-row">
                <div><button class="place-map-link" @click="focus=hitSelected(hit) && locations[placeForHit(hit)!] ? placeForHit(hit)! : hit.poi_id">{{ hit.name }}</button><small v-if="hit.address">{{ hit.address }}</small><small v-if="hit.access_notice" class="muted">{{ hit.access_notice }}</small></div>
                <a-button size="small" :disabled="busy || importing || hitSelected(hit)" @click="usePoi(hit,hit.keyword)">{{ hitSelected(hit) ? '已选' : '加入' }}</a-button>
              </div>
            </div>
            <small v-else class="muted">暂未找到符合需求的地点，可以搜索具体名称。</small>
          </section>

          <section class="place-group">
            <h3>{{ filterFavorites ? '收藏景点' : keyword.trim() ? '目录匹配' : '热门景点推荐' }}</h3>
            <div v-if="recommendedPlaces.length" class="place-list">
              <div v-for="place in recommendedPlaces" :key="place.id" class="place-row">
                <div><button class="place-map-link" :disabled="!locations[place.id]" @click="focus=place.id">{{ place.name }}</button>
                  <span v-if="favorites.includes(place.id)" class="place-favorite-tag">★ 已收藏</span>
                  <small>{{ place.category }} · 建议游览 {{ place.suggested_stay }} 分钟</small></div>
                <a-button size="small" :disabled="busy || importing" @click="choice(place.id,'preferred')">加入</a-button>
              </div>
            </div>
            <a-empty v-else-if="!mapHits.length" description="没有剩余的匹配景点"/>
          </section>

          <div class="sidebar-actions">
            <a-button type="primary" :disabled="busy || searching || importing" :loading="busy" @click="generate">生成并查看行程</a-button>
          </div>
        </aside>
        <section class="panel stack">
          <h2>景点地图</h2>
          <RouteMap :city="trip.city" :hits="pins" :focus="focus" show-labels/>
        </section>
      </div>
    </template>
  </main>
</template>
