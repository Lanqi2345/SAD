<script setup lang="ts">
import { ref, watch } from 'vue'
import { message } from '../stores/notice'
import { api, errorMessage } from '../api'
import { account, accountReady } from '../stores/account'
import type { TripListItem } from '../types'

const trips = ref<TripListItem[]>([])
const loading = ref(false)
const error = ref('')
const removing = ref<string>()
const statusLabels = {
  pending: '待规划',
  draft: '行程草稿',
  confirmed: '已确认',
  changed: '有待确认的修改',
}

watch(account, async user => {
  trips.value = []
  error.value = ''
  loading.value = !!user
  if (!user) return
  try {
    const results = await api<TripListItem[]>('/trips')
    if (account.value?.id === user.id) trips.value = results
  } catch (cause) {
    if (account.value?.id === user.id) error.value = errorMessage(cause)
  } finally {
    if (account.value?.id === user.id) loading.value = false
  }
}, {immediate:true})

async function remove(id: string) {
  if (removing.value) return
  removing.value = id
  try {
    await api('/trips/' + id,'DELETE')
    trips.value = trips.value.filter(trip=>trip.id!==id)
  } catch (cause) { message.error(errorMessage(cause)) }
  finally { removing.value = undefined }
}
</script>

<template>
  <main class="shell page trips-page">
    <div class="section-line">
      <h1>我的旅行</h1>
      <RouterLink v-if="account" to="/trips/new" class="trip-new-link">＋ 新建旅行</RouterLink>
    </div>
    <a-spin v-if="!accountReady || loading"/>
    <a-alert v-else-if="!account || error" :message="error || '暂时无法载入旅行，请刷新页面重试'" type="info" show-icon/>
    <a-empty v-else-if="!trips.length" description="还没有旅行"/>
    <div v-else class="trip-grid">
      <article v-for="trip in trips" :key="trip.id" class="panel trip-card">
        <div class="trip-card-meta">
          <span class="trip-city">{{ trip.city }}</span>
          <span class="trip-status" :data-status="trip.plan_status">{{ statusLabels[trip.plan_status] }}</span>
        </div>
        <h2>{{ trip.name }}</h2>
        <p class="trip-dates">
          <time :datetime="trip.first">{{ trip.first }}</time>
          <template v-if="trip.first !== trip.last"> 至 <time :datetime="trip.last">{{ trip.last }}</time></template>
        </p>
        <div class="trip-card-actions">
          <RouterLink v-if="trip.plan_status==='pending'" :to="'/trips/'+trip.id" class="trip-open-link">继续规划 <span aria-hidden="true">→</span></RouterLink>
          <RouterLink v-else :to="'/trips/'+trip.id+'/itinerary'" class="trip-open-link">
            {{ trip.plan_status==='draft' ? '查看草稿' : '查看正式方案' }} <span aria-hidden="true">→</span>
          </RouterLink>
          <a-popconfirm title="删除这段旅行及其方案？" ok-text="删除" cancel-text="取消" @confirm="remove(trip.id)">
            <a-button type="text" class="trip-delete" :aria-label="'删除'+trip.name" :loading="removing===trip.id">删除</a-button>
          </a-popconfirm>
        </div>
      </article>
    </div>
  </main>
</template>
