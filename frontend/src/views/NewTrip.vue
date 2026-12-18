<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api, errorMessage } from '../api'
import { account, accountReady } from '../stores/account'
import {minutes, clock,  defaults, supportedCities, type Trip, type TripInput } from '../types'
import PreferencesForm from '../components/PreferencesForm.vue'

const router = useRouter()
const busy = ref(false)
const error = ref('')
const today = new Intl.DateTimeFormat('sv-SE').format(new Date())
const form = reactive<TripInput>({
  ...defaults, interests: [], name: '', city: supportedCities[0],
  first: today, last: today, choices: {}, choice_order: [], fixed: [],
})
watch(account, user => {
  if (user) Object.assign(form, user.preferences, { interests: [...(user.preferences.interests ?? [])] })
}, {immediate:true})
watch(() => form.first, first => {
  if (first && (!form.last || form.last < first)) form.last = first
})
async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const trip = await api<Trip>('/trips','POST',form)
    await router.replace('/trips/' + trip.id)
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally { busy.value = false }
}
</script>

<template>
  <main class="shell page trips-page">
    <a-spin v-if="!accountReady"/>
    <a-alert v-else-if="!account" message="暂时无法载入旅行偏好，请刷新页面重试" type="info" show-icon/>
    <form v-else class="panel fields trip-form" @submit.prevent="submit">
      <h1>新建旅行</h1>
      <a-alert v-if="error" :message="error" type="error" show-icon/>
      <div class="pair">
        <label>旅行名称<a-input v-model:value="form.name" :maxlength="60" required/></label>
        <label>目的地<a-select v-model:value="form.city" :options="supportedCities.map(value=>({value}))"/></label>
      </div>
      <div class="pair">
        <label>出发日期<input type="date" v-model="form.first" required></label>
        <label>结束日期<input type="date" v-model="form.last" :min="form.first || undefined" required></label>
      </div>
      <PreferencesForm :value="form"/>
        <div class="pair">
          <label>首日可开始游览（选填）<input type="time" :value="form.arrival == null ? '' : clock(form.arrival)" @change="form.arrival=($event.target as HTMLInputElement).value ? minutes(($event.target as HTMLInputElement).value) : null"></label>
          <label>末日需结束游览（选填）<input type="time" :value="form.departure == null ? '' : clock(form.departure)" @change="form.departure=($event.target as HTMLInputElement).value ? minutes(($event.target as HTMLInputElement).value) : null"></label>
        </div>
        <label>住宿地点名称（选填）<a-input v-model:value="form.accommodation" :maxlength="120" placeholder="输入完整酒店或住宿地点名称"/></label>
      <div class="form-actions">
        <a-button :disabled="busy" @click="router.push('/trips')">取消</a-button>
        <a-button type="primary" html-type="submit" :loading="busy">创建并选择景点</a-button>
      </div>
    </form>
  </main>
</template>
