<script setup lang="ts">
import { categories, clock, minutes, type Preferences } from '../types'
const props = defineProps<{ value: Preferences }>()
const paceHints = {relaxed:'每天约 2 站，停留更久，留出更多空档。', balanced:'每天约 3 站，兼顾游览和交通。', packed:'每天约 4 站，停留更短，尽量安排更多景点。', deep:'每天约 2 站，给重点景点安排更长的停留。'}
function updateTime(key: 'start' | 'end', event: Event) {
  const value = minutes((event.target as HTMLInputElement).value)
  if (Number.isFinite(value)) props.value[key] = value
}
</script>

<template>
  <div class="pair">
    <label>每天开始<input type="time" :value="clock(value.start)" @change="updateTime('start',$event)"></label>
    <label>每天结束<input type="time" :value="clock(value.end)" @change="updateTime('end',$event)"></label>
    <label>旅行节奏<a-select v-model:value="value.style" :options="[{value:'relaxed',label:'轻松'},{value:'balanced',label:'均衡'},{value:'packed',label:'紧凑'},{value:'deep',label:'深度'}]"/></label>
    <label>交通方式<a-select v-model:value="value.mode" :options="[{value:'transit',label:'公共交通'},{value:'walking',label:'步行'},{value:'taxi',label:'打车'}]"/></label>
  </div>
  <small class="muted">{{ paceHints[value.style] }} 站数会随时间和景点条件调整。</small>
  <label>兴趣<a-select mode="tags" v-model:value="value.interests" :options="categories.map(value=>({value}))"/><small class="muted">用于优先推荐匹配的景点和资料。</small></label>
  <label>补充旅行需求<a-textarea v-model:value="value.request" :maxlength="1000" :rows="3"/><small class="muted">例如「想逛校园」。AI 会参考这段描述安排已有候选景点。指定地点请在下一步加入并设为必游。</small></label>
</template>
