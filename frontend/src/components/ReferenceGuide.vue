<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api } from '../api'
import { type Day, type Document, type Report } from '../types'

const props = defineProps<{day?: Day; report?: Report; name:(id:string)=>string; activityId:string}>()
const documents=ref<Record<string, Document[]>>({})
const stops=computed(()=>props.day?.activities.filter(item=>item.kind!=='rest')??[])
const currentStops=computed(()=>stops.value.filter(item=>item.id===props.activityId))
watch(() => props.activityId, async id=>{
  const ids=[id]
  const entries=await Promise.all(ids.map(async id=>{
    try { return [id,await api<Document[]>('/places/'+encodeURIComponent(id)+'/knowledge')] as const }
    catch { return [id,[]] as const }
  }))
  if (props.activityId===id) {
    documents.value=Object.fromEntries(entries.map(([id, docs])=>[id,[...docs]]))
  }
}, {immediate:true})
function routeAfter(index:number) {
  const first=stops.value[index], next=stops.value[index+1]
  return first && next ? props.report?.routes[`${props.day?.date}/${first.id}/${next.id}`] : undefined
}
</script>

<template>
  <div v-for="stop in currentStops" :key="stop.id" class="activity-reference">
      <p v-if="report?.locations[stop.id]?.address" class="activity-address"><span>地址</span> {{ report.locations[stop.id].address }}</p>
      <details v-for="doc in documents[stop.id]?.slice(0,2)" :key="doc.id">
        <summary>{{ doc.title.replace(/ · 原型参考条目$/, '') }}参考资料</summary>
        <small v-if="!(doc.verified && day && doc.valid_from && doc.valid_to && doc.valid_from<=day.date && day.date<=doc.valid_to)" class="muted">出发前请核对</small>
        <p>{{ doc.content }}</p>
        <a v-if="/^https:\/\//.test(doc.source)" :href="doc.source" rel="noopener noreferrer" target="_blank">查看资料来源</a>
      </details>
      <p class="activity-next" v-if="routeAfter(stops.findIndex(item=>item.id===stop.id))">下一站 {{ name(stops[stops.findIndex(item=>item.id===stop.id)+1].id) }} · 高德{{ routeAfter(stops.findIndex(item=>item.id===stop.id))?.mode==='walking' ? '步行' : '' }}预计 {{ routeAfter(stops.findIndex(item=>item.id===stop.id))?.minutes }} 分钟</p>
  </div>
</template>
