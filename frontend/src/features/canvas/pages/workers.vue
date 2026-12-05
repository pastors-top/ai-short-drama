<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { canvasApi, type ProviderModel } from '../api'

type Worker = Awaited<ReturnType<typeof canvasApi.workers>>[number]
const workers = ref<Worker[]>([]), models = ref<ProviderModel[]>([]), threshold = ref(2), error = ref(''), loading = ref(false)
const LABEL: Record<string, string> = { IMAGE_GENERATE: '出图', VIDEO: '视频（H3）', FRAME_EXTRACT: '截帧', AUDIO_TTS: '配音（Ming）', CANVAS_RENDER: '合成' }

async function load() {
  loading.value = true; error.value = ''
  try {
    const [w, p] = await Promise.all([canvasApi.workers(), canvasApi.providers()])
    workers.value = w; models.value = p.models; threshold.value = Number(p.creditConfirmThreshold)
  } catch (e) { error.value = e instanceof Error ? e.message : String(e) } finally { loading.value = false }
}
onMounted(load)
</script>

<template>
  <main class="workers-page">
    <header><h1>工作节点与出图平台</h1><button class="quiet" :disabled="loading" @click="load">刷新</button></header>
    <p v-if="error" role="alert">{{ error }}</p>
    <section class="bento-card">
      <h2>工作节点</h2>
      <p class="muted">工作节点主动来取任务；启动方法见 workers/pipeline-worker/README.md。离线超过 90 秒显示为离线。</p>
      <table v-if="workers.length">
        <thead><tr><th>节点</th><th>状态</th><th>能做的任务</th><th>出图平台</th><th>最后心跳</th></tr></thead>
        <tbody><tr v-for="w in workers" :key="w.workerId">
          <td>{{ w.workerId }}</td><td :class="w.status === 'ONLINE' ? 'ok' : 'muted'">{{ w.status === 'ONLINE' ? '在线' : '离线' }}</td>
          <td>{{ (w.capabilities.types ?? []).map(t => LABEL[t] ?? t).join('、') }}</td><td>{{ (w.capabilities.providers ?? []).join('、') || '—' }}</td>
          <td>{{ new Date(w.lastSeenAt).toLocaleString('zh-CN') }}</td></tr></tbody>
      </table>
      <p v-else class="muted">还没有工作节点注册。</p>
    </section>
    <section class="bento-card">
      <h2>出图平台</h2>
      <p class="muted">单次预计超过 {{ threshold }} 积分需要确认。价格与比例来自 config/image-providers.json。</p>
      <table>
        <thead><tr><th>平台</th><th>模型</th><th>比例</th><th>单价（积分/张）</th><th>每次最多</th></tr></thead>
        <tbody><tr v-for="m in models" :key="m.provider + m.model">
          <td>{{ m.providerLabel }}</td><td>{{ m.modelLabel }}</td><td>{{ m.ratios.join(' ') }}</td>
          <td>{{ Object.entries(m.prices).map(([r, p]) => `${r}: ${p}`).join('，') }}</td><td>{{ m.maxCount }} 张</td></tr></tbody>
      </table>
    </section>
  </main>
</template>

<style scoped>
.workers-page { max-width: var(--content-max-width); margin: 0 auto; padding: var(--space-8); display: grid; gap: var(--space-6); }
header { display: flex; justify-content: space-between; align-items: center; } h1 { margin: 0; font-size: var(--font-size-500); }
table { width: 100%; border-collapse: collapse; font-size: var(--font-size-200); font-variant-numeric: tabular-nums; }
th, td { text-align: left; padding: var(--space-2); border-bottom: 1px solid var(--color-border); }
.muted { color: var(--color-text-muted); } .ok { color: var(--color-success); }
</style>
