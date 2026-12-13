import { ref } from 'vue'

type Kind = 'success' | 'warning' | 'error'
export const notice = ref<{ kind: Kind; text: string } | null>(null)
let timer: number | undefined

export function dismissNotice() {
  window.clearTimeout(timer)
  notice.value = null
}

function notify(kind: Kind, text: string) {
  dismissNotice()
  notice.value = {kind, text}
  timer = window.setTimeout(dismissNotice, kind === 'success' ? 2200 : 4200)
}

export const message = {
  success: (text: string) => notify('success', text),
  warning: (text: string) => notify('warning', text),
  error: (text: string) => notify('error', text),
}
