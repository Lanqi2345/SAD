import { ref } from 'vue'
import { api, ApiError } from '../api'
import type { Account } from '../types'

export const account = ref<Account | null>(null)
export const accountReady = ref(false)
export async function loadAccount() {
  try { account.value = await api<Account>('/me') }
  catch (error) {
    if (error instanceof ApiError && error.status === 401) account.value = await api<Account>('/auth/browser', 'POST')
    else throw error
  } finally { accountReady.value = true }
}

