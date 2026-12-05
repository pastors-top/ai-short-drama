import { ref } from 'vue'
export interface Account { id: string; username: string; displayName: string; role: 'ADMIN' | 'MEMBER'; enabled: boolean; createdAt: string; lastLoginAt: string | null }
export const currentUser = ref<Account | null>(null)
let csrfToken = ''
let sessionRequest: Promise<boolean> | null = null
sessionStorage.removeItem('platform.userToken')
export function acceptSession(session: { user: Account; csrfToken: string }) { currentUser.value = session.user; csrfToken = session.csrfToken }
export function clearSession() { currentUser.value = null; csrfToken = ''; sessionStorage.removeItem('workspace.project') }
export function getCsrfToken() { return csrfToken }
export async function ensureSession(force = false): Promise<boolean> {
  if (currentUser.value && !force) return true
  if (sessionRequest) return sessionRequest
  sessionRequest = fetch('/api/v1/auth/session', { credentials: 'same-origin', cache: 'no-store' }).then(async r => {
    if (r.status === 401) { clearSession(); return false }
    if (!r.ok) throw new Error(authMessage(r.status))
    acceptSession(await r.json()); return true
  }).finally(() => { sessionRequest = null })
  return sessionRequest
}
export function authMessage(status: number): string {
  if (status === 401) return '凭据无效或已失效，请重新登录。'
  if (status === 403) return '当前账号没有权限，或会话校验失败。请刷新页面后重试。'
  if (status === 429) return '请求过于频繁，请稍后重试。'
  return `请求失败 (HTTP ${status})`
}
export async function responseError(response: Response): Promise<Error> {
  const body = await response.json().catch(() => ({}))
  return new Error(body.message || authMessage(response.status))
}
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  if (!['GET', 'HEAD', 'OPTIONS'].includes((init.method || 'GET').toUpperCase()) && csrfToken) headers.set('X-CSRF-Token', csrfToken)
  return fetch(path, { ...init, headers, credentials: 'same-origin' }).then(response => {
    if (response.status === 401 && path !== '/api/v1/auth/login') {
      clearSession()
      const current = location.hash.slice(1) || '/projects'
      if (!current.startsWith('/login')) location.hash = `/login?expired=1&redirect=${encodeURIComponent(current)}`
    }
    return response
  })
}
export async function signOut() {
  const response = await apiFetch('/api/v1/auth/logout', { method: 'POST' })
  if (!response.ok && response.status !== 401) throw await responseError(response)
  clearSession()
}
