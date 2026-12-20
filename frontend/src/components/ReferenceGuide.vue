<script setup lang="ts">
import { routeText, trafficIssueCodes, routeTone,placeFacts } from '../utils/itinerary'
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
function legWarning(index:number) {
  const next=stops.value[index+1]
  if(!next)return undefined
  const issues=props.report?.issues.filter(i=>i.date===props.day?.date&&i.place_id===next.id&&trafficIssueCodes.has(i.code))??[]
  const issue=issues.find(i=>i.severity==='error')??issues.find(i=>i.code==='long_transfer')
  return issue?{severity:issue.severity,text:issue.code==='travel'?'交通间隔不足，请调整两站时间':issue.code==='long_transfer'?'路程较长，请预留充足时间':'请检查本段交通安排'}:undefined
}
</script>

<template>
  <div v-for="stop in currentStops" :key="stop.id" class="activity-reference">
      <p v-if="placeFacts(stop.id,day,report).address" class="activity-address"><span>地址</span> {{ placeFacts(stop.id,day,report).address }}</p>
      <p v-if="!placeFacts(stop.id,day,report).position" class="muted">暂无准确位置信息</p>
      <p class="muted">{{ /^(暂无|参考|查询当日|具体场所)/.test(placeFacts(stop.id,day,report).opening)?'':'开放时间：' }}{{ placeFacts(stop.id,day,report).opening }}</p>
      <p v-if="placeFacts(stop.id,day,report).positionNote" class="muted">{{ placeFacts(stop.id,day,report).positionNote }}</p>
      <p v-if="placeFacts(stop.id,day,report).risk" class="activity-issue">{{ placeFacts(stop.id,day,report).risk }}</p>
      <details v-for="doc in documents[stop.id]?.slice(0,2)" :key="doc.id">
        <summary>{{ doc.title.replace(/ · 原型参考条目$/, '') }}参考资料</summary>
        <small v-if="!(doc.verified && day && doc.valid_from && doc.valid_to && doc.valid_from<=day.date && day.date<=doc.valid_to)" class="muted">参考资料，动态信息以适用公告为准</small>
        <p>{{ doc.content }}</p>
        <a v-if="/^https:\/\//.test(doc.source)" :href="doc.source" rel="noopener noreferrer" target="_blank">查看资料来源</a>
      </details>
      <p :class="routeTone(routeAfter(stops.findIndex(item=>item.id===stop.id)),legWarning(stops.findIndex(item=>item.id===stop.id))?.severity)" v-if="stops.findIndex(item=>item.id===stop.id)<stops.length-1">下一站 {{ name(stops[stops.findIndex(item=>item.id===stop.id)+1].id) }} · {{ routeText(routeAfter(stops.findIndex(item=>item.id===stop.id))) }}<span v-if="legWarning(stops.findIndex(item=>item.id===stop.id))"> · {{ legWarning(stops.findIndex(item=>item.id===stop.id))?.text }}</span></p>
  </div>
</template>
