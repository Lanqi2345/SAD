export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(formatDetail(detail))
  }
}
function formatDetail(detail: unknown): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map(item => item.message ?? item.msg ?? '').filter(Boolean).join('；')
  if (detail && typeof detail === 'object') {
    const data = detail as { message?: string; issues?: {message: string}[] }
    return data.message ?? data.issues?.map(item => item.message).join('；') ?? '操作失败'
  }
  return '服务暂不可用，请重试'
}
export async function api<T = void>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch('/api' + path, {
    method, credentials: 'same-origin', headers: body === undefined ? undefined : {'Content-Type':'application/json'},
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(response.status, data?.detail)
  return data as T
}
export const errorMessage = (error: unknown) => error instanceof Error ? error.message : '操作失败'
export const query = (values: Record<string,string>) => '?' + new URLSearchParams(values).toString()
