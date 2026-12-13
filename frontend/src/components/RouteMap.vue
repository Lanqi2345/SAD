<script lang="ts">
import { api } from '../api'

interface MapObject { clearMap(): void; add(items: object[]): void; setFitView(): void; setCity(city: string): void; setZoomAndCenter(zoom: number, coordinates: [number, number]): void; destroy(): void }
interface AMapAPI {
  Map: new (el: HTMLElement, options: object) => MapObject
  Marker: new (options: object) => object
  Polyline: new (options: object) => object
}
const view = window as Window & {AMap?: AMapAPI; _AMapSecurityConfig?: {serviceHost:string}}
let loader: Promise<AMapAPI> | undefined
async function loadMap() {
  if (view.AMap) return view.AMap
  loader ??= (async () => {
    const config = await api<{key:string;service_path:string}>('/map/config')
    if (!config.key) throw new Error('高德底图尚未配置')
    view._AMapSecurityConfig = {serviceHost:location.origin + config.service_path}
    return new Promise<AMapAPI>((resolve,reject) => {
      const script = document.createElement('script')
      const timer = window.setTimeout(() => { script.remove(); reject(new Error('高德底图加载超时')) }, 10000)
      script.src = 'https://webapi.amap.com/maps?v=2.0&key=' + encodeURIComponent(config.key)
      script.onload = () => { clearTimeout(timer); view.AMap ? resolve(view.AMap) : reject(new Error('高德底图不可用')) }
      script.onerror = () => { clearTimeout(timer); script.remove(); reject(new Error('高德底图加载失败')) }
      document.head.append(script)
    })
  })().catch(error => { loader = undefined; throw error })
  return loader
}
</script>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { errorMessage } from '../api'
import type { Day, POI, Report } from '../types'

type MapPoint = POI & { marker_id?: string; selected?: boolean; stop?: number }
const props = defineProps<{day?: Day; report?: Report; hits?: MapPoint[]; city?: string; focus?: string; showLabels?: boolean}>()
const container = ref<HTMLElement>()
const error = ref('')
const visits = computed(() => (props.day?.activities ?? []).filter(item=>item.kind==='visit').sort((a,b)=>a.start-b.start))
const legs = computed(() => visits.value.slice(1).map((item, index) => ({
  from: index + 1, to: index + 2,
  route: props.report?.routes[`${props.day?.date}/${visits.value[index].id}/${item.id}`],
})))
const modeNames = {transit:'公交', walking:'步行', taxi:'驾车'}
function estimate(minutes: number, distance: number | null) {
  const length = distance == null ? '' : distance < 1000 ? ` · ${Math.round(distance)} 米` : ` · ${(distance / 1000).toFixed(1)} 公里`
  return `约 ${minutes} 分钟${length}`
}
let map: MapObject | undefined
let sdk: AMapAPI | undefined
let disposed = false
function draw() {
  if (!map || !sdk) return
  map.clearMap()
  const ui = sdk
  const scheduled = visits.value.flatMap((item, index) => {
    const poi = props.report?.locations[item.id]
    return poi ? [{...poi,stop:index+1}] : []
  })
  const points: MapPoint[] = props.hits?.length ? props.hits : scheduled
  const markers = points.map(poi => {
    const label = document.createElement('span')
    label.className = poi.selected ? 'map-place-label map-place-label-selected' : 'map-place-label'
    label.textContent = poi.name
    if (poi.stop) {
      const pin = document.createElement('span')
      pin.className = 'map-stop-number'
      pin.textContent = String(poi.stop)
      return new ui.Marker({position:poi.coordinates, title:`${poi.stop}. ${poi.name}`, content:pin, anchor:'center', zIndex:120})
    }
    return new ui.Marker({
      position:poi.coordinates, title:poi.name,
      ...(props.showLabels ? {label:{content:label.outerHTML,direction:'top'}} : {}),
    })
  })
  const lines = legs.value.flatMap(({route})=>(route?.lines ?? [])
    .map(path=>new ui.Polyline({path,strokeColor:'#146b56',strokeWeight:5,strokeOpacity:.85})))
  const labels = legs.value.flatMap(({route})=>{
    const longest = route?.lines.reduce<(typeof route.lines)[number] | undefined>(
      (best, path)=>!best || path.length > best.length ? path : best, undefined)
    if (!route || !longest?.length) return []
    const label = document.createElement('span')
    label.className = 'map-leg-estimate'
    label.textContent = estimate(route.minutes,route.distance)
    return [new ui.Marker({position:longest[Math.floor(longest.length/2)],content:label,anchor:'bottom-center'})]
  })
  if (markers.length || lines.length) { map.add([...lines,...labels,...markers]); map.setFitView() }
}
onMounted(async () => {
  try {
    sdk = await loadMap()
    if (!disposed && container.value) {
      map = new sdk.Map(container.value, {zoom:11})
      if (props.city && !props.hits?.length && !props.report) map.setCity(props.city)
      draw()
    }
  } catch (cause) { if (!disposed) error.value = errorMessage(cause) }
})
watch(() => [props.day,props.report,props.hits], draw)
watch(() => props.focus, id => {
  const point = props.hits?.find(item=>item.marker_id===id)
  if (point) map?.setZoomAndCenter(15, point.coordinates)
})
onUnmounted(() => { disposed = true; map?.destroy() })
</script>

<template>
  <p v-if="error" class="muted">{{ error }}</p>
  <div v-show="!error" ref="container" class="map" aria-label="高德景点及路线地图"></div>
  <ul v-if="legs.length" class="map-leg-list" aria-label="高德预计路程">
    <li v-for="leg in legs" :key="leg.from">
      <strong>{{ leg.from }} → {{ leg.to }}</strong>
      <span v-if="leg.route">{{ leg.route.mode ? modeNames[leg.route.mode] + ' · ' : '' }}{{ estimate(leg.route.minutes,leg.route.distance) }}</span>
      <span v-else>暂无路线估算</span>
    </li>
  </ul>
</template>
