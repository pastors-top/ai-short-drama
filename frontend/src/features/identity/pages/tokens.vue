<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { apiFetch, responseError } from '@/shared/api/client'
interface ApiToken { id: string; name: string; prefix: string; scope: 'READ' | 'WRITE'; createdAt: string; expiresAt: string; lastUsedAt: string | null; revokedAt: string | null }
const tokens = ref<ApiToken[]>([]), name = ref(''), scope = ref('READ'), days = ref(30), secret = ref(''), copied = ref(false)
const loading = ref(true), busy = ref(false), error = ref(''), notice = ref(''), creating = ref(false)
async function load() { const r = await apiFetch('/api/v1/auth/tokens'); if (!r.ok) throw await responseError(r); tokens.value = await r.json() }
async function refresh() { loading.value = true; error.value = ''; try { await load() } catch (e) { error.value = e instanceof Error ? e.message : String(e) } finally { loading.value = false } }
onMounted(refresh)
async function create() {
  if (busy.value || secret.value) return
  busy.value = true; error.value = ''; notice.value = ''
  try {
    const r = await apiFetch('/api/v1/auth/tokens', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: name.value, scope: scope.value, expiresInDays: days.value }) })
    if (!r.ok) throw await responseError(r)
    secret.value = (await r.json()).secret; copied.value = false; creating.value = false; name.value = ''; await load()
  } catch (e) { error.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false }
}
async function revoke(token: ApiToken) {
  if (busy.value || !window.confirm(`撤销令牌“${token.name}”？使用它的程序将无法继续访问接口。`)) return
  busy.value = true; error.value = ''; notice.value = ''
  try { const r = await apiFetch(`/api/v1/auth/tokens/${token.id}`, { method: 'DELETE' }); if (!r.ok) throw await responseError(r); if (secret.value.startsWith(token.prefix)) secret.value = ''; notice.value = '令牌已撤销。'; await load() }
  catch (e) { error.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false }
}
async function copy() { try { await navigator.clipboard.writeText(secret.value); copied.value = true } catch { error.value = '无法自动复制，请选中令牌手动复制。' } }
function state(token: ApiToken) { return token.revokedAt ? '已撤销' : new Date(token.expiresAt).getTime() <= Date.now() ? '已过期' : '有效' }
function date(value: string | null) { return value ? new Date(value).toLocaleString() : '尚未使用' }
</script>
<template>
  <main class="account-page"><section class="bento-card bento-card--lg">
    <div class="account-heading"><div><p class="eyebrow">接口访问</p><h1>令牌管理</h1><p class="muted">为脚本或本地工具创建个人 API 令牌。令牌可以访问共享项目，不能管理账号、密码或其他令牌。</p></div><button :disabled="busy || !!secret" @click="creating = true; error = ''; notice = ''">创建令牌</button></div>
    <p v-if="error" role="alert" class="account-error">{{ error }}</p><p v-if="notice" role="status" class="account-notice">{{ notice }}</p>
    <section v-if="secret" class="account-form" aria-label="新令牌"><h2>请保存这个令牌</h2><p>完整令牌只显示这一次，关闭后无法再次查看。请勿分享或提交到代码仓库。</p><label for="new-token">完整令牌</label><input id="new-token" :value="secret" readonly spellcheck="false" autocomplete="off" class="token-secret"><div class="account-actions"><button @click="copy">{{ copied ? '已复制' : '复制令牌' }}</button><button class="quiet" @click="secret = ''">我已保存，关闭</button></div></section>
    <form v-if="creating" class="account-form" @submit.prevent="create"><h2>创建 API 令牌</h2><fieldset :disabled="busy"><label for="token-name">用途名称</label><input id="token-name" v-model="name" maxlength="80" required placeholder="例如 本地导出脚本"><label for="token-scope">权限</label><select id="token-scope" v-model="scope"><option value="READ">只读 · 查询项目与任务</option><option value="WRITE">读写 · 创建、修改与运行任务</option></select><label for="token-days">有效天数</label><input id="token-days" v-model.number="days" type="number" min="1" max="365" step="1" required><small>1–365 天。密码修改、账号停用或手动撤销后立即失效。</small><div class="account-actions"><button>{{ busy ? '正在创建…' : '创建并显示令牌' }}</button><button type="button" class="quiet" @click="creating = false">取消</button></div></fieldset></form>
    <p v-if="loading" role="status">正在加载令牌…</p><p v-else-if="!tokens.length" class="muted">尚未创建令牌。使用网页创作无需创建 API 令牌。</p>
    <div v-else class="account-table-wrap"><table class="account-table"><thead><tr><th>令牌</th><th>权限 / 状态</th><th>有效期至</th><th>最近使用</th><th>操作</th></tr></thead><tbody><tr v-for="token in tokens" :key="token.id"><td><strong>{{ token.name }}</strong><small>{{ token.prefix }}…</small></td><td>{{ token.scope === 'READ' ? '只读' : '读写' }}<small>{{ state(token) }}</small></td><td>{{ date(token.expiresAt) }}</td><td>{{ date(token.lastUsedAt) }}</td><td><button v-if="state(token) === '有效'" class="quiet" :disabled="busy" :aria-label="`撤销 ${token.name}`" @click="revoke(token)">撤销</button><span v-else>—</span></td></tr></tbody></table></div>
    <p class="muted">接口调用方式：<code>Authorization: Bearer &lt;你的令牌&gt;</code>。工作节点仍使用独立凭据。</p>
  </section></main>
</template>
<style src="@/shared/styles/account-management.css"></style>
