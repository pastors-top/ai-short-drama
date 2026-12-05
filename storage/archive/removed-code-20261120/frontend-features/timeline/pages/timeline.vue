<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { apiFetch, authMessage } from '@/shared/api/client'

type ScriptRow = { id: string; project_id: string; novel_id: string; title: string; version: number; created_at: string }
type Timeline = { id: string; scriptId: string; name: string; version: number; createdAt: string }
type Track = { id: string; timelineId: string; trackType: string; orderIndex: number; createdAt: string }
type Clip = { id: string; trackId: string; assetRef: string; startMs: number; endMs: number; orderIndex: number; createdAt: string }

const route = useRoute(), projectId = computed(() => typeof route.query.projectId === 'string' ? route.query.projectId : '')
const scripts = ref<ScriptRow[]>([]), scriptId = ref('')
const timelines = ref<Timeline[]>([]), timelineId = ref('')
const tracks = ref<Track[]>([]), trackId = ref('')
const clips = ref<Clip[]>([])
const timelineName = ref(''), trackType = ref(''), trackOrder = ref('0')
const clipAssetRef = ref(''), clipStart = ref('0'), clipEnd = ref('0'), clipOrder = ref('0')
const error = ref(''), notice = ref(''), loading = ref(false), busy = ref(false)
let controller = new AbortController(), generation = 0
function message(e: unknown) { return e instanceof Error ? e.message : String(e) }
function stop() { controller.abort(); generation++ }
async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await apiFetch(path, { ...init, signal: controller.signal })
  if (!response.ok) throw new Error(authMessage(response.status))
  return response.json() as Promise<T>
}
function post<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
}
const selectedTimeline = computed(() => timelines.value.find(item => item.id === timelineId.value) || null)
const selectedTrack = computed(() => tracks.value.find(item => item.id === trackId.value) || null)

async function loadTimelines(run: number) {
  const rows = await request<Timeline[]>(`/api/v1/timelines?scriptId=${encodeURIComponent(scriptId.value)}`)
  if (run === generation) timelines.value = rows
}
async function loadTracks(run: number) {
  const rows = await request<Track[]>(`/api/v1/timelines/${encodeURIComponent(timelineId.value)}/tracks`)
  if (run === generation) tracks.value = rows
}
async function loadClips(run: number) {
  const rows = await request<Clip[]>(`/api/v1/timelines/${encodeURIComponent(timelineId.value)}/tracks/${encodeURIComponent(trackId.value)}/clips`)
  if (run === generation) clips.value = rows
}
async function pickScript(id: string) {
  stop(); controller = new AbortController(); const run = generation
  scriptId.value = id
  timelines.value = []; timelineId.value = ''; tracks.value = []; trackId.value = ''; clips.value = []
  timelineName.value = ''; error.value = ''; busy.value = false
  if (!id) return
  loading.value = true
  try { await loadTimelines(run) }
  catch (e) { if (run === generation) error.value = `读取时间线列表失败：${message(e)}` }
  finally { if (run === generation) loading.value = false }
}
async function pickTimeline(id: string) {
  stop(); controller = new AbortController(); const run = generation
  timelineId.value = id
  tracks.value = []; trackId.value = ''; clips.value = []
  trackType.value = ''; trackOrder.value = '0'; error.value = ''; busy.value = false
  if (!id) return
  loading.value = true
  try { await loadTracks(run) }
  catch (e) { if (run === generation) error.value = `读取轨道列表失败：${message(e)}` }
  finally { if (run === generation) loading.value = false }
}
async function pickTrack(id: string) {
  stop(); controller = new AbortController(); const run = generation
  trackId.value = id
  clips.value = []
  clipAssetRef.value = ''; clipStart.value = '0'; clipEnd.value = '0'; clipOrder.value = '0'
  error.value = ''; busy.value = false
  if (!id) return
  loading.value = true
  try { await loadClips(run) }
  catch (e) { if (run === generation) error.value = `读取片段列表失败：${message(e)}` }
  finally { if (run === generation) loading.value = false }
}
async function createTimeline() {
  if (busy.value || !scriptId.value) return
  if (!timelineName.value.trim()) { error.value = '时间线名称不能为空'; return }
  busy.value = true; error.value = ''; const run = generation
  try {
    await post<Timeline>('/api/v1/timelines', { scriptId: scriptId.value, name: timelineName.value.trim() })
    if (run !== generation) return
    timelineName.value = ''; notice.value = '时间线已创建。'
    await loadTimelines(run)
  } catch (e) { if (run === generation) error.value = `创建时间线失败：${message(e)}` }
  finally { if (run === generation) busy.value = false }
}
async function createTrack() {
  if (busy.value || !timelineId.value) return
  if (!trackType.value.trim()) { error.value = '轨道类型不能为空'; return }
  const order = Number(trackOrder.value)
  if (!Number.isInteger(order)) { error.value = '轨道序号必须是整数'; return }
  busy.value = true; error.value = ''; const run = generation
  try {
    await post<Track>(`/api/v1/timelines/${encodeURIComponent(timelineId.value)}/tracks`, { trackType: trackType.value.trim(), orderIndex: order })
    if (run !== generation) return
    trackType.value = ''; trackOrder.value = '0'; notice.value = '轨道已添加。'
    await loadTracks(run)
  } catch (e) { if (run === generation) error.value = `添加轨道失败：${message(e)}` }
  finally { if (run === generation) busy.value = false }
}
async function createClip() {
  if (busy.value || !timelineId.value || !trackId.value) return
  if (!clipAssetRef.value.trim()) { error.value = '资产引用不能为空'; return }
  const start = Number(clipStart.value), end = Number(clipEnd.value), order = Number(clipOrder.value)
  if (!Number.isInteger(start) || !Number.isInteger(end) || !Number.isInteger(order)) { error.value = '起始、结束与序号必须是整数'; return }
  if (end <= start) { error.value = '结束毫秒必须大于起始毫秒'; return }
  busy.value = true; error.value = ''; const run = generation
  try {
    await post<Clip>(`/api/v1/timelines/${encodeURIComponent(timelineId.value)}/tracks/${encodeURIComponent(trackId.value)}/clips`, {
      assetRef: clipAssetRef.value.trim(), startMs: start, endMs: end, orderIndex: order,
    })
    if (run !== generation) return
    clipAssetRef.value = ''; clipStart.value = '0'; clipEnd.value = '0'; clipOrder.value = '0'; notice.value = '片段已添加。'
    await loadClips(run)
  } catch (e) { if (run === generation) error.value = `添加片段失败：${message(e)}` }
  finally { if (run === generation) busy.value = false }
}
watch(projectId, async id => {
  stop(); controller = new AbortController(); const run = generation
  scripts.value = []; scriptId.value = ''
  timelines.value = []; timelineId.value = ''; tracks.value = []; trackId.value = ''; clips.value = []
  timelineName.value = ''; error.value = ''; loading.value = false; busy.value = false
  if (!id) return
  loading.value = true
  try {
    const rows = await request<ScriptRow[]>(`/api/v1/projects/${encodeURIComponent(id)}/script-authoring/scripts`)
    if (run === generation) scripts.value = rows
  } catch (e) { if (run === generation) error.value = `读取剧本列表失败：${message(e)}` }
  finally { if (run === generation) loading.value = false }
}, { immediate: true })
onBeforeUnmount(stop)
</script>
<template>
  <main class="bento-grid">
    <section class="bento-card bento-card--lg">
      <div><p class="eyebrow">后期制作</p><h1 class="bento-card__title">时间线</h1><p class="bento-card__meta">选择剧本，依次创建时间线、轨道与片段。</p></div>
      <p v-if="!projectId" role="alert">请先<router-link to="/projects">选择项目</router-link>。</p>
      <template v-else>
        <p class="bento-card__meta">项目 <span class="mono">{{ projectId }}</span></p>
        <p v-if="loading">正在读取…</p>
        <p v-if="error" role="alert">{{ error }}</p><p v-if="notice" role="status">{{ notice }}</p>
        <label for="timeline-script">剧本</label>
        <select id="timeline-script" :value="scriptId" :disabled="busy" @change="pickScript(($event.target as HTMLSelectElement).value)">
          <option value="">请选择剧本</option>
          <option v-for="item in scripts" :key="item.id" :value="item.id">{{ item.title }} · 版本 {{ item.version }}</option>
        </select>
        <p v-if="!scripts.length && !loading" class="bento-card__meta">本项目暂无剧本。<router-link :to="{name:'novel-workbench',query:{projectId,tab:'script'}}">前往剧本与分集 →</router-link></p>
      </template>
    </section>
    <section v-if="projectId && scriptId" class="bento-card bento-card--lg">
      <h2 class="bento-card__title">时间线列表</h2>
      <p v-if="!timelines.length" class="bento-card__meta">该剧本暂无时间线，请在下方创建。</p>
      <article v-for="item in timelines" :key="item.id" class="row">
        <h3 class="bento-card__title">{{ item.name }}</h3>
        <p class="bento-card__meta">版本 {{ item.version }}</p>
        <p class="actions"><button class="quiet" :disabled="busy" @click="pickTimeline(item.id)">{{ timelineId === item.id ? '已选择' : '查看轨道' }}</button></p>
      </article>
      <label for="timeline-name">新时间线名称</label>
      <p class="actions">
        <input id="timeline-name" v-model="timelineName" :disabled="busy" placeholder="例如 主线时间线" @keyup.enter="createTimeline">
        <button :disabled="busy || !timelineName.trim()" @click="createTimeline">创建时间线</button>
      </p>
    </section>
    <section v-if="projectId && timelineId" class="bento-card bento-card--lg">
      <h2 class="bento-card__title">轨道</h2>
      <p class="bento-card__meta">当前时间线 · {{ selectedTimeline?.name }}</p>
      <p v-if="!tracks.length" class="bento-card__meta">该时间线暂无轨道，请在下方添加。</p>
      <article v-for="item in tracks" :key="item.id" class="row">
        <h3 class="bento-card__title">{{ item.trackType }}</h3>
        <p class="bento-card__meta">序号 {{ item.orderIndex }}</p>
        <p class="actions"><button class="quiet" :disabled="busy" @click="pickTrack(item.id)">{{ trackId === item.id ? '已选择' : '查看片段' }}</button></p>
      </article>
      <details><summary>添加轨道</summary><label for="track-type">轨道类型</label>
      <input id="track-type" v-model="trackType" :disabled="busy" placeholder="video / audio / subtitle">
      <label for="track-order">轨道序号</label>
      <input id="track-order" v-model="trackOrder" :disabled="busy" inputmode="numeric">
      <p class="actions"><button :disabled="busy || !trackType.trim()" @click="createTrack">{{ busy ? '保存中…' : '添加轨道' }}</button></p></details>
    </section>
    <section v-if="projectId && trackId" class="bento-card bento-card--md">
      <h2 class="bento-card__title">片段</h2>
      <p class="bento-card__meta">当前轨道 · {{ selectedTrack?.trackType }}</p>
      <p v-if="!clips.length" class="bento-card__meta">该轨道暂无片段，请在下方添加。</p>
      <article v-for="item in clips" :key="item.id" class="row">
        <h3 class="bento-card__title mono">{{ item.assetRef }}</h3>
        <p class="bento-card__meta">{{ item.startMs }} ~ {{ item.endMs }} 毫秒 · 序号 {{ item.orderIndex }}</p>
      </article>
      <details><summary>添加片段</summary><label for="clip-asset">资产引用</label>
      <input id="clip-asset" v-model="clipAssetRef" :disabled="busy" placeholder="资产 ID 或引用路径">
      <label for="clip-start">起始毫秒</label>
      <input id="clip-start" v-model="clipStart" :disabled="busy" inputmode="numeric">
      <label for="clip-end">结束毫秒</label>
      <input id="clip-end" v-model="clipEnd" :disabled="busy" inputmode="numeric">
      <label for="clip-order">片段序号</label>
      <input id="clip-order" v-model="clipOrder" :disabled="busy" inputmode="numeric">
      <p class="actions"><button :disabled="busy || !clipAssetRef.trim()" @click="createClip">{{ busy ? '保存中…' : '添加片段' }}</button></p></details>
    </section>
  </main>
</template>
<style scoped>
@import '@/shared/styles/tokens.css';
@import '@/shared/styles/bento.css';
.bento-card--lg, .bento-card--md { gap:var(--space-4); }
summary { cursor:pointer; } details>input { margin-block:var(--space-2); }
input, select { display: block; width: 100%; box-sizing: border-box; font: inherit; }
.actions { display: flex; gap: var(--space-2); flex-wrap: wrap; margin: 0; align-items: center; }
.row { border-top: 1px solid var(--color-border); padding-block: var(--space-2); overflow-wrap: anywhere; }
.mono { font-family: var(--font-mono); overflow-wrap: anywhere; }
</style>
