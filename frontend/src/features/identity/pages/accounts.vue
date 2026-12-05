<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { apiFetch, clearSession, currentUser, ensureSession, responseError, type Account } from '@/shared/api/client'
const router = useRouter()
const accounts = ref<Account[]>([]), loading = ref(true), busy = ref(false), error = ref(''), notice = ref('')
const mode = ref<'create' | 'edit' | 'password' | null>(null), selected = ref<Account | null>(null)
const username = ref(''), displayName = ref(''), password = ref(''), confirmPassword = ref(''), role = ref<'ADMIN' | 'MEMBER'>('MEMBER'), enabled = ref(true)
async function load() { const r = await apiFetch('/api/v1/accounts'); if (!r.ok) throw await responseError(r); accounts.value = await r.json() }
async function refresh() { loading.value = true; error.value = ''; try { await load() } catch (e) { error.value = String(e instanceof Error ? e.message : e) } finally { loading.value = false } }
onMounted(refresh)
function open(next: typeof mode.value, account: Account | null = null) {
  if (busy.value) return
  mode.value = next; selected.value = account; username.value = account?.username || ''; displayName.value = account?.displayName || ''
  role.value = account?.role || 'MEMBER'; enabled.value = account?.enabled ?? true; password.value = ''; confirmPassword.value = ''; error.value = ''; notice.value = ''
}
async function submit() {
  if (busy.value || !mode.value) return
  error.value = ''; notice.value = ''
  if (mode.value !== 'edit' && password.value !== confirmPassword.value) { error.value = '两次输入的密码不一致。'; return }
  if (mode.value === 'edit' && selected.value?.enabled && !enabled.value && !window.confirm(`停用 ${selected.value.username} 后，该账号的登录和 API 令牌立即失效。继续停用？`)) return
  busy.value = true
  try {
    const target = selected.value, operation = mode.value
    const path = operation === 'create' ? '/api/v1/accounts' : `/api/v1/accounts/${target!.id}${operation === 'password' ? '/password' : ''}`
    const payload = operation === 'create' ? { username: username.value, displayName: displayName.value, password: password.value, role: role.value }
      : operation === 'edit' ? { displayName: displayName.value, role: role.value, enabled: enabled.value } : { password: password.value }
    const r = await apiFetch(path, { method: operation === 'edit' ? 'PATCH' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
    if (!r.ok) throw await responseError(r)
    const affectsSelf = target?.id === currentUser.value?.id
    mode.value = null; password.value = ''; confirmPassword.value = ''
    if (affectsSelf && (operation === 'password' || !enabled.value || role.value !== currentUser.value?.role)) {
      clearSession(); await router.replace({ path: '/login', query: operation === 'password' ? { passwordChanged: '1' } : { expired: '1' } }); return
    }
    if (affectsSelf) await ensureSession(true)
    notice.value = operation === 'create' ? '账号已创建，可使用设置的密码登录。' : operation === 'password' ? '密码已重置，该账号的全部登录和 API 令牌已撤销。' : '账号设置已保存。'
    await load()
  } catch (e) { error.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false }
}
function date(value: string | null) { return value ? new Date(value).toLocaleString() : '尚未登录' }
</script>
<template>
  <main class="account-page">
    <section class="bento-card bento-card--lg">
      <div class="account-heading"><div><p class="eyebrow">工作台管理</p><h1>账号管理</h1><p class="muted">管理员管理账号；成员使用创作功能。所有账号共享当前工作台的项目和素材。</p></div><button :disabled="busy" @click="open('create')">新建账号</button></div>
      <p v-if="error" role="alert" class="account-error">{{ error }}</p><p v-if="notice" role="status" class="account-notice">{{ notice }}</p>
      <form v-if="mode" class="account-form" @submit.prevent="submit">
        <h2>{{ mode === 'create' ? '新建账号' : mode === 'edit' ? `编辑账号 · ${selected?.username}` : `重置密码 · ${selected?.username}` }}</h2>
        <fieldset :disabled="busy">
          <template v-if="mode === 'create'"><label for="account-username">登录账号</label><input id="account-username" v-model="username" autocomplete="off" required minlength="3" maxlength="64" pattern="[a-zA-Z0-9][a-zA-Z0-9_.-]{2,63}" placeholder="例如 editor01"><small>3–64 位字母、数字、点、横线或下划线，登录时不区分大小写。</small></template>
          <template v-if="mode !== 'password'"><label for="account-display">显示名称</label><input id="account-display" v-model="displayName" maxlength="80" required><label for="account-role">角色</label><select id="account-role" v-model="role"><option value="MEMBER">成员 · 创作与个人令牌</option><option value="ADMIN">管理员 · 创作与账号管理</option></select><label v-if="mode === 'edit'" class="account-check"><input v-model="enabled" type="checkbox">启用账号</label></template>
          <template v-if="mode !== 'edit'"><label for="account-password">{{ mode === 'create' ? '初始密码' : '新密码' }}</label><input id="account-password" v-model="password" type="password" autocomplete="new-password" minlength="12" maxlength="128" required><label for="account-confirm">确认密码</label><input id="account-confirm" v-model="confirmPassword" type="password" autocomplete="new-password" minlength="12" maxlength="128" required><small>12–128 个字符。请通过可信渠道交给账号使用者，登录后可在设置中修改。</small></template>
          <p v-if="mode === 'password'" class="muted">保存后该账号的所有登录和 API 令牌立即失效。</p>
          <div class="account-actions"><button>{{ busy ? '正在保存…' : '保存' }}</button><button type="button" class="quiet" @click="open(null)">取消</button></div>
        </fieldset>
      </form>
      <p v-if="loading" role="status">正在加载账号…</p>
      <div v-else class="account-table-wrap"><table class="account-table"><thead><tr><th>账号</th><th>角色与状态</th><th>最近登录</th><th>操作</th></tr></thead><tbody><tr v-for="account in accounts" :key="account.id"><td><strong>{{ account.displayName }}</strong><small>{{ account.username }}{{ account.id === currentUser?.id ? '（当前账号）' : '' }}</small></td><td>{{ account.role === 'ADMIN' ? '管理员' : '成员' }}<small :class="{ 'account-disabled': !account.enabled }">{{ account.enabled ? '已启用' : '已停用' }}</small></td><td>{{ date(account.lastLoginAt) }}</td><td><div class="account-actions"><button class="quiet" :disabled="busy" @click="open('edit', account)" :aria-label="`编辑 ${account.username}`">编辑</button><button class="quiet" :disabled="busy" @click="open('password', account)" :aria-label="`重置 ${account.username} 密码`">重置密码</button></div></td></tr></tbody></table></div>
      <button v-if="!loading && !accounts.length" class="quiet" @click="refresh">重新加载</button>
    </section>
  </main>
</template>
<style src="@/shared/styles/account-management.css"></style>
