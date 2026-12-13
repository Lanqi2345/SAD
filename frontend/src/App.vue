<script setup lang="ts">
import { onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { dismissNotice, message, notice } from './stores/notice'
import { errorMessage } from './api'
import { account, loadAccount } from './stores/account'

const route = useRoute()
watch(() => route.path, dismissNotice)
onMounted(() => void loadAccount().catch(error => message.error(errorMessage(error))))
</script>

<template>
  <a-config-provider :theme="{token:{colorPrimary:'#146b56',borderRadius:10}}">
    <header class="top">
      <div class="shell topline">
        <RouterLink class="brand" to="/"><span class="brand-mark">旅</span> TripWise <small>旅智行</small></RouterLink>
        <nav class="main-nav">
          <RouterLink to="/">首页</RouterLink><RouterLink to="/discover">发现景点</RouterLink>
          <RouterLink to="/trips">我的旅行</RouterLink><RouterLink v-if="account?.admin" to="/admin">资料管理</RouterLink>
        </nav>
        <div class="actions">
          <RouterLink class="settings-link" to="/account">个人设置</RouterLink>
        </div>
      </div>
    </header>
    <RouterView :key="$route.path" />
    <div v-if="notice" class="app-notice" :data-kind="notice.kind" :role="notice.kind === 'error' ? 'alert' : 'status'">
      <span>{{ notice.text }}</span><button type="button" aria-label="关闭提示" @click="dismissNotice">×</button>
    </div>
  </a-config-provider>
</template>
