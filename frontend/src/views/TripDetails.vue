<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, errorMessage } from '../api'
import { account, accountReady } from '../stores/account'
import PreferencesForm from '../components/PreferencesForm.vue'
import { clock, minutes, supportedCities, type Place, type Trip, type TripInput } from '../types'

const router=useRouter()
const path='/trips/'+String(useRoute().params.id)
const form=ref<TripInput>()
const revision=ref(0)
const originalCity=ref('')
const places=ref<Place[]>([])
const fixedId=ref('')
const error=ref('')
const busy=ref(false)
const previousChoices=ref(false)
const cityChanged=computed(()=>!!form.value && form.value.city!==originalCity.value)
const cityOptions=computed(()=>[...new Set([...supportedCities, originalCity.value].filter(Boolean))].map(value=>({value})))

watch(account, async user=>{
  if (!user) return
  try {
    const {id, draft, formal, input_revision, ...input}=await api<Trip>(path)
    revision.value=input_revision
    originalCity.value=input.city
    previousChoices.value=Object.keys(input.choices).length>0 || input.fixed.length>0
    form.value=input
  } catch(cause) { error.value=errorMessage(cause) }
}, {immediate:true})

watch(()=>form.value?.city, async city=>{
  fixedId.value=''
  if (!city) return
  if (form.value && city!==originalCity.value) form.value.fixed=[]
  try {
    const params = new URLSearchParams({city})
    for (const item of form.value?.fixed ?? []) params.append('include_ids', item.id)
    const catalog=await api<Place[]>('/places?'+params)
    if (form.value?.city===city) places.value=catalog
  } catch(cause) { if (form.value?.city===city) error.value=errorMessage(cause) }
})
watch(()=>form.value?.first, first=>{
  if (form.value && first && form.value.last<first) form.value.last=first
})

function addFixed() {
  if (!form.value || !fixedId.value || form.value.fixed.some(item=>item.id===fixedId.value)) return
  form.value.fixed.push({id:fixedId.value,date:form.value.first,start:form.value.start,end:Math.min(form.value.end,form.value.start+60),locked:true})
  fixedId.value=''
}
function setTime(item: TripInput['fixed'][number], field:'start'|'end', event:Event) {
  const value=minutes((event.target as HTMLInputElement).value)
  if (Number.isFinite(value)) item[field]=value
}
async function save() {
  if (!form.value) return
  busy.value=true
  error.value=''
  try {
    await api(path,'PUT',{...form.value,choices:cityChanged.value?{}:form.value.choices,choice_order:cityChanged.value?[]:form.value.choice_order,input_revision:revision.value})
    await router.push(path)
  } catch(cause) { error.value=errorMessage(cause) }
  finally { busy.value=false }
}
</script>

<template>
  <main class="shell page trips-page">
    <div class="section-line"><h1>旅行需求</h1><RouterLink to="/trips">返回旅行列表</RouterLink></div>
    <a-alert v-if="error" :message="error" type="error" closable @close="error=''"/>
    <a-alert v-if="accountReady && !account" message="个人设置暂时无法加载，请刷新页面重试" type="info"/>
    <a-spin v-if="!form && !error && (!accountReady || account)"/>
    <form v-if="form" class="panel trip-form fields" @submit.prevent="save">
      <div class="pair">
        <label>旅行名称<a-input v-model:value="form.name" :maxlength="60" required/></label>
        <label>目的地<a-input v-model:value="form.city" :maxlength="40" placeholder="请输入目的地城市" required/></label>
      </div>
      <a-alert v-if="cityChanged && previousChoices" message="保存新目的地后，将清除原目的地的已选景点和固定活动。" type="warning" show-icon/>
      <div class="pair">
        <label>出发日期<input type="date" v-model="form.first" required></label>
        <label>结束日期<input type="date" v-model="form.last" :min="form.first" required></label>
      </div>
      <PreferencesForm :value="form"/>
        <div class="pair">
          <label>首日可开始游览（选填）<input type="time" :value="form.arrival == null ? '' : clock(form.arrival)" @change="form.arrival=($event.target as HTMLInputElement).value ? minutes(($event.target as HTMLInputElement).value) : null"></label>
          <label>末日需结束游览（选填）<input type="time" :value="form.departure == null ? '' : clock(form.departure)" @change="form.departure=($event.target as HTMLInputElement).value ? minutes(($event.target as HTMLInputElement).value) : null"></label>
        </div>
        <label>住宿地点名称（选填）<a-input v-model:value="form.accommodation" :maxlength="120" placeholder="输入完整酒店或住宿地点名称"/></label>
      <details class="planner-details">
        <summary>固定活动{{ form.fixed.length ? ' · ' + form.fixed.length + ' 项' : '' }}</summary>
        <div class="fields">
          <div v-for="(item,index) in form.fixed" :key="item.id" class="stack">
            <strong>{{ places.find(place=>place.id===item.id)?.name ?? '已选景点' }}</strong>
            <input type="date" v-model="item.date" :min="form.first" :max="form.last" aria-label="固定活动日期" required>
            <div class="pair">
              <input type="time" :value="clock(item.start)" @change="setTime(item,'start',$event)" aria-label="固定活动开始时间">
              <input type="time" :value="clock(item.end)" @change="setTime(item,'end',$event)" aria-label="固定活动结束时间">
            </div>
            <a-button size="small" @click="form.fixed.splice(index,1)">移除</a-button>
          </div>
          <a-space><a-select v-model:value="fixedId" style="width:170px" :options="places.map(place=>({value:place.id,label:place.name}))"/><a-button :disabled="!fixedId" @click="addFixed">添加固定活动</a-button></a-space>
        </div>
      </details>
      <div class="form-actions"><RouterLink :to="path">取消</RouterLink><a-button type="primary" html-type="submit" :loading="busy">保存并选择景点</a-button></div>
    </form>
  </main>
</template>
