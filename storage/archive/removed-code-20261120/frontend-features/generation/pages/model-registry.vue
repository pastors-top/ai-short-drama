<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { apiFetch, authMessage } from '@/shared/api/client'
type Worker = { workerId: string; version: string; capabilities: string[]; status: string; lastSeenAt: string }
const workers = ref<Worker[]>([]), busy = ref(false), error = ref('')
async function load() {
  busy.value = true; error.value = ''
  try { const r = await apiFetch('/api/v1/workers'); if (!r.ok) throw new Error(authMessage(r.status)); workers.value = await r.json() }
  catch (e) { error.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false }
}
onMounted(load)
</script>
<template>
<main class="bento-grid"><section class="bento-card bento-card--lg">
<h1 class="bento-card__title">模型与 Worker</h1>
<p>模型目录由 Worker 的本地配置管理。此处显示已注册能力；在线状态不代表模型已通过质量验收。</p>
<button :disabled="busy" @click="load">刷新 Worker</button><p v-if="busy" role="status">正在加载…</p><p v-if="error" role="alert">{{ error }}</p>
<p v-if="!busy && !error && !workers.length">暂无已注册 Worker。</p>
<article v-for="w in workers" :key="w.workerId" class="worker-item"><div class="worker-heading"><h2>{{ w.workerId }}</h2><span class="state-pill" :data-state="w.status">{{ w.status === 'ONLINE' ? '在线' : w.status === 'OFFLINE' ? '离线' : w.status }}</span></div><p class="muted">版本 {{ w.version }} · 最近心跳 {{ w.lastSeenAt ? new Date(w.lastSeenAt).toLocaleString('zh-CN') : '未知' }}</p><p>能力：{{ w.capabilities?.length ? w.capabilities.join('、') : '未声明' }}</p></article>
</section></main>
</template>
