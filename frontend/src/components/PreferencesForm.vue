<script setup lang="ts">
import { categories, clock, minutes, type Preferences } from '../types'
const props = defineProps<{ value: Preferences }>()
const paceHints = {relaxed:'停留更从容，减少奔波，留出更多空档。', balanced:'兼顾重点游览、餐饮与休息。', packed:'提高游览密度，仍保留交通与用餐时间。'}
function updateTime(key: 'start' | 'end', event: Event) {
  const value = minutes((event.target as HTMLInputElement).value)
  if (Number.isFinite(value)) props.value[key] = value
}
</script>

<template>
  <div class="pair">
    <label>每天开始<input type="time" :value="clock(value.start)" @change="updateTime('start',$event)"></label>
    <label>每天结束<input type="time" :value="clock(value.end)" @change="updateTime('end',$event)"></label>
    <label>旅行节奏<a-select v-model:value="value.style" :options="[{value:'relaxed',label:'轻松'},{value:'balanced',label:'均衡'},{value:'packed',label:'紧凑'}]"/></label>
  </div>
  <small class="muted">{{ paceHints[value.style] }} 仅作为规划偏好，安排会结合交通和用餐调整。</small>
  <label>兴趣<a-select mode="tags" v-model:value="value.interests" :options="categories.map(value=>({value}))"/><small class="muted">用于优先推荐匹配的景点和资料。</small></label>
  <label>其他旅行需求（选填）<a-textarea v-model:value="value.request" :maxlength="1000" :rows="3"/><small class="muted">例如「想逛校园」。AI 会自主推荐地点并设计行程。指定地点请在下一步加入并调整意愿顺序。</small></label>
</template>
