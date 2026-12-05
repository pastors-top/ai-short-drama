<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { apiFetch, authMessage, clearSession, currentUser, responseError } from '@/shared/api/client'
const router = useRouter(), busy = ref(false), error = ref(''), notice = ref('')
const currentPassword = ref(''), newPassword = ref(''), confirmPassword = ref('')
async function changePassword() {
  if (busy.value) return
  error.value = ''; notice.value = ''
  if (newPassword.value !== confirmPassword.value) { error.value = '两次输入的新密码不一致。'; return }
  busy.value = true
  try {
    const r = await apiFetch('/api/v1/auth/password', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ currentPassword: currentPassword.value, newPassword: newPassword.value }) })
    if (!r.ok) throw await responseError(r)
    currentPassword.value = ''; newPassword.value = ''; confirmPassword.value = ''; clearSession()
    await router.replace('/login?passwordChanged=1')
  } catch (e) { error.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false }
}
async function downloadSpec() {
  busy.value = true; error.value = ''; notice.value = ''
  try {
    const r = await apiFetch('/api/v1/openapi.yaml'); if (!r.ok) throw new Error(authMessage(r.status))
    const blob = await r.blob(), url = URL.createObjectURL(blob), a = document.createElement('a')
    a.href = url; a.download = 'openapi.yaml'; a.click(); setTimeout(() => URL.revokeObjectURL(url),1000); notice.value = '接口规范已开始下载。'
  } catch (e) { error.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false }
}
</script>
<template>
<main class="account-page"><section class="bento-card bento-card--lg"><h1 class="bento-card__title">设置与密码</h1>
<h2>当前账号</h2><p>{{ currentUser?.displayName }}（{{ currentUser?.username }}） · {{ currentUser?.role === 'ADMIN' ? '管理员' : '成员' }}</p>
<p v-if="notice" role="status" class="account-notice">{{ notice }}</p><p v-if="error" role="alert" class="account-error">{{ error }}</p>
<form class="account-form" @submit.prevent="changePassword"><h2>修改密码</h2><p class="muted">修改后所有登录会话和 API 令牌立即失效，需要重新登录并为工具创建新令牌。</p><fieldset :disabled="busy"><label for="current-password">当前密码</label><input id="current-password" v-model="currentPassword" type="password" autocomplete="current-password" maxlength="128" required><label for="new-password">新密码</label><input id="new-password" v-model="newPassword" type="password" autocomplete="new-password" minlength="12" maxlength="128" required><label for="confirm-password">确认新密码</label><input id="confirm-password" v-model="confirmPassword" type="password" autocomplete="new-password" minlength="12" maxlength="128" required><small>密码长度为 12–128 个字符。</small><div class="account-actions"><button>{{ busy ? '正在处理…' : '更新密码并重新登录' }}</button></div></fieldset></form>
<h2>本地平台接口</h2><button :disabled="busy" @click="downloadSpec">下载 OpenAPI 规范</button>
<h2>部署配置</h2><p>模型路径、Worker 凭据及存储位置由运行环境配置，此页面不提供修改。</p>
</section></main>
</template>
<style src="@/shared/styles/account-management.css"></style>
