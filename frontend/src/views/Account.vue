<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { message } from '../stores/notice'
import { api, errorMessage } from '../api'
import PreferencesForm from '../components/PreferencesForm.vue'
import { account, accountReady } from '../stores/account'
import { defaults, type Account } from '../types'

const busy = ref(false)
const router = useRouter()
function leaveSettings() {
  if (window.history.state?.back && window.history.state.back !== '/account') router.back()
  else void router.push('/')
}
const form = reactive({nickname:'',preferences:{...defaults,interests:[] as string[]}})
watch(account, user => {
  if (user) Object.assign(form, {nickname:user.nickname,preferences:{...defaults,...user.preferences}})
}, {immediate:true})
async function submit() {
  busy.value = true
  try {
    account.value = await api<Account>('/me','PUT',form)
    message.success('个人设置已保存')
  } catch (error) { message.error(errorMessage(error)) }
  finally { busy.value = false }
}
</script>

<template>
  <main class="shell page settings-page">
    <section class="panel account-form settings-panel">
      <div class="settings-heading"><h1>个人设置</h1><a-button class="settings-back" @click="leaveSettings">← 返回</a-button></div>
      <a-spin v-if="!accountReady"/>
      <a-alert v-else-if="!account" message="个人设置暂时无法加载，请刷新页面重试" type="error"/>
      <form v-else class="fields" @submit.prevent="submit">
      <label>昵称<a-input v-model:value="form.nickname" :maxlength="60" required/></label>
      <h2>默认旅行偏好</h2>
      <PreferencesForm :value="form.preferences"/>
      <div class="settings-footer"><a-button type="primary" html-type="submit" :loading="busy">保存设置</a-button></div>
      </form>
    </section>
  </main>
</template>
