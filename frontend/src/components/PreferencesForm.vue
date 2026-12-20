<script setup lang="ts">
import { categories, clock, minutes, type Preferences } from '../types'
const props = defineProps<{ value: Preferences }>()
const paceHints = {relaxed:'停留更从容，减少奔波，留出更多空档。', balanced:'兼顾重点游览、餐饮与休息。', packed:'提高游览密度，仍保留交通与用餐时间。', deep:'为重点景点和特色体验安排更长时间。'}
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
  <div class="pair">
    <label>旅行人数<a-input-number v-model:value="value.travelers" :min="1" :max="50" placeholder="1"/></label>
    <label>总预算（元，选填）<a-input-number v-model:value="value.budget" :min="0"/></label>
  </div>
  <label>允许的备选交通<a-select mode="multiple" v-model:value="value.alternative_modes" :options="[{value:'walking',label:'步行'},{value:'cycling',label:'骑行'},{value:'transit',label:'公共交通'},{value:'taxi',label:'打车'}]"/></label>
  <label>不安排的地点<a-select mode="tags" v-model:value="value.excluded" placeholder="输入地点全名"/></label>
  <label>兴趣<a-select mode="tags" v-model:value="value.interests" :options="categories.map(value=>({value}))"/><small class="muted">用于优先推荐匹配的景点和资料。</small></label>
  <label>补充旅行需求<a-textarea v-model:value="value.request" :maxlength="1000" :rows="3"/><small class="muted">例如「想逛校园」。AI 会自主推荐地点并设计行程。指定地点请在下一步加入并调整意愿顺序。</small></label>
</template>
