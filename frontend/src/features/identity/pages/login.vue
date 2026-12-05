<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { acceptSession, apiFetch, responseError } from '@/shared/api/client'
const username = ref(''), password = ref(''), error = ref(''), busy = ref(false), configured = ref(true)
const router = useRouter(), route = useRoute()
onMounted(async () => {
  try { const r = await apiFetch('/api/v1/auth/status'); if (!r.ok) throw await responseError(r); configured.value = (await r.json()).configured }
  catch { error.value = '无法连接服务，请检查网络后重试。' }
})
async function login() {
  if (!username.value.trim() || !password.value || busy.value) return
  busy.value = true; error.value = ''
  try {
    const response = await apiFetch('/api/v1/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Studio-Login': '1' }, body: JSON.stringify({ username: username.value.trim(), password: password.value }) })
    if (!response.ok) throw await responseError(response)
    acceptSession(await response.json()); password.value = ''
    const redirect = typeof route.query.redirect === 'string' && route.query.redirect.startsWith('/') && !route.query.redirect.startsWith('//') ? route.query.redirect : '/projects'
    await router.replace(redirect)
  } catch (e) { error.value = e instanceof Error ? e.message : '无法连接服务，请检查网络后重试。' }
  finally { busy.value = false }
}
</script>
<template>
  <main class="login-page">
    <section class="login-card bento-card bento-card--lg" aria-labelledby="login-title">
      <div class="login-brand"><span class="brand-mark" aria-hidden="true">剧</span><div><strong>短剧工坊</strong><small>LOCAL STUDIO</small></div></div>
      <div class="login-intro"><p class="eyebrow">本地创作工作台</p><h1 id="login-title">登录工作台</h1><p class="muted">使用账号和密码继续创作。</p></div>
      <p v-if="!configured" class="login-notice" role="alert">尚未初始化管理员。请在服务端设置 PLATFORM_ADMIN_USERNAME 和 PLATFORM_ADMIN_PASSWORD 后重启服务。</p>
      <p v-if="route.query.unavailable && !error" class="login-notice" role="alert">暂时无法连接服务，请稍后重试。</p>
      <p v-if="route.query.passwordChanged" class="login-notice" role="status">密码已更新，其他登录和 API 令牌已撤销，请使用新密码登录。</p>
      <p v-if="route.query.expired && !error" class="login-notice" role="alert">会话已失效，请重新登录后继续。</p>
      <form @submit.prevent="login">
        <label for="username">账号</label>
        <input id="username" v-model="username" autocomplete="username" maxlength="64" :disabled="busy || !configured" required placeholder="输入账号">
        <label for="password">密码</label>
        <input id="password" v-model="password" type="password" autocomplete="current-password" maxlength="128" :disabled="busy || !configured" required placeholder="输入密码" :aria-invalid="!!error" :aria-describedby="error ? 'login-error' : 'login-help'">
        <p id="login-help" class="login-help">账号由管理员创建。登录有效期为 12 小时。</p>
        <p v-if="error" id="login-error" class="login-error" role="alert">{{ error }}</p>
        <button :disabled="busy || !configured || !username.trim() || !password">{{ busy ? '正在登录…' : '登录' }}</button>
      </form>
    </section>
  </main>
</template>
<style scoped>
.login-page { min-height: 100dvh; display: grid; place-items: center; padding: var(--space-4); }
.login-card { width: min(100%, 30rem); padding: var(--space-8); gap: var(--space-6); }
.login-brand { display: flex; align-items: center; gap: var(--space-3); }
.login-brand small { display: block; color: var(--color-text-subtle); font: var(--font-size-100) var(--font-mono); letter-spacing: .08em; }
.login-intro h1 { margin: var(--space-2) 0; font-size: var(--font-size-500); line-height: var(--line-height-tight); }
.login-intro p { margin: 0; }
.login-card form { display: grid; gap: var(--space-3); }
.login-card input, .login-card form button { width: 100%; min-height: 2.75rem; }
.login-card form button { margin-top: var(--space-2); }
.login-help { color: var(--color-text-muted); font-size: var(--font-size-100); margin: 0; }
.login-notice, .login-error { margin: 0; padding: var(--space-3); border: 1px solid var(--color-danger-border); border-radius: var(--radius-sm); background: var(--color-danger-soft); }
@media(max-width: 25rem) { .login-card { padding: var(--space-6); } }
</style>
