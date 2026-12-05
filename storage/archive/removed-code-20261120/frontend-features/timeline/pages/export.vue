<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { apiFetch, authMessage } from '@/shared/api/client'

type ScriptRow = { id: string; project_id: string; novel_id: string; title: string; version: number; created_at: string }
type Asset = { id: string; projectId: string; objectKey: string; sha256: string; sizeBytes: number; mediaType: string; verificationSource: string; taskId: string }
type Clip = { asset_id: string; kind: string; source_in_ms: number; source_out_ms: number; timeline_start_ms: number }
type Version = { id: string; projectId: string; scriptId: string; version: number; parentId: string | null; snapshot: unknown }
type Task = { id: string; projectId: string; type: string; state: string; attempt: number; parameters: unknown; result: unknown; error: unknown }
type Grant = { url: string; token: string; expiresIn: number }

const route = useRoute(), projectId = computed(() => typeof route.query.projectId === 'string' ? route.query.projectId : '')
const maxClips = 100
const kinds = ['VIDEO', 'AUDIO'] as const
const scripts = ref<ScriptRow[]>([]), assets = ref<Asset[]>([])
const scriptId = ref(''), timelineVersionId = ref(''), taskId = ref(''), task = ref<Task | null>(null)
const width = ref(1920), height = ref(1080), fps = ref(30), sampleRate = ref(48000)
const clips = ref<Clip[]>([{ asset_id: '', kind: 'VIDEO', source_in_ms: 0, source_out_ms: 0, timeline_start_ms: 0 }])
const editedClipTimes = ref<number[]>([])
const error = ref(''), notice = ref(''), loading = ref(false), busy = ref(false), polling = ref(false), downloading = ref(false)
const labels: Record<string, string> = { CREATED: '已创建', VALIDATING: '验证中', QUEUED: '排队中', RUNNING: '生成中', UPLOADING: '上传中', RETRY_WAIT: '等待重试', CANCEL_REQUESTED: '取消中', SUCCEEDED: '已完成', FAILED: '失败', CANCELLED: '已取消' }
let key = '', controller = new AbortController(), timer: ReturnType<typeof setTimeout> | undefined, generation = 0, pollGeneration = 0
const active = (value?: Task | null) => !!value && !['SUCCEEDED', 'FAILED', 'CANCELLED'].includes(value.state)
const storageKey = (project: string) => `export-task:${project}`
const even = (value: number) => Number.isInteger(value) && value % 2 === 0
const dimsOk = computed(() => even(width.value) && width.value >= 16 && width.value <= 1920 && even(height.value) && height.value >= 16 && height.value <= 1080)
const audioOk = computed(() => Number.isInteger(fps.value) && fps.value >= 1 && fps.value <= 60 && Number.isInteger(sampleRate.value) && sampleRate.value >= 8000 && sampleRate.value <= 48000)
const clipsOk = computed(() => clips.value.length >= 1 && clips.value.length <= maxClips && clips.value.every(clip => clip.asset_id && Number.isInteger(clip.source_in_ms) && Number.isInteger(clip.source_out_ms) && Number.isInteger(clip.timeline_start_ms) && clip.source_in_ms >= 0 && clip.source_out_ms > clip.source_in_ms && clip.timeline_start_ms >= 0))
const ready = computed(() => !!scriptId.value && dimsOk.value && audioOk.value && clipsOk.value)
function message(e: unknown) { return e instanceof Error ? e.message : String(e) }
function display(value: unknown) { return typeof value === 'string' ? value : JSON.stringify(value, null, 2) }
function num(value: string) { const parsed = Number(value); return Number.isFinite(parsed) ? parsed : 0 }
function pausePolling() { clearTimeout(timer); timer = undefined; polling.value = false; pollGeneration++ }
function stop() { pausePolling(); controller.abort(); generation++ }
async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await apiFetch(path, { ...init, signal: controller.signal })
  if (!response.ok) throw new Error(authMessage(response.status))
  return response.json() as Promise<T>
}
function reset(script = '') {
  scriptId.value = script; scripts.value = []; assets.value = []
  timelineVersionId.value = ''; taskId.value = ''; task.value = null
  notice.value = ''; editedClipTimes.value = []; clips.value = [{ asset_id: '', kind: 'VIDEO', source_in_ms: 0, source_out_ms: 0, timeline_start_ms: 0 }]
}
async function refresh() {
  const run = generation
  const base = `/api/v1/projects/${encodeURIComponent(projectId.value)}`
  const [rows, list] = await Promise.all([request<ScriptRow[]>(`${base}/script-authoring/scripts`), request<Asset[]>(`${base}/media-assets`)])
  if (run !== generation) return
  scripts.value = rows; assets.value = list
}
function addClip() {
  if (clips.value.length >= maxClips) return
  const last = clips.value[clips.value.length - 1]
  clips.value = [...clips.value, { asset_id: '', kind: last?.kind || 'VIDEO', source_in_ms: 0, source_out_ms: 0, timeline_start_ms: last ? last.timeline_start_ms + Math.max(0, last.source_out_ms - last.source_in_ms) : 0 }]
  key = ''
}
function removeClip(index: number) {
  if (clips.value.length <= 1) return
  clips.value = clips.value.filter((_, position) => position !== index)
  editedClipTimes.value = editedClipTimes.value.filter(position => position !== index).map(position => position > index ? position - 1 : position); key = ''
}
function pollClip(index: number, field: keyof Clip, value: string) {
  if (field !== 'kind' && field !== 'asset_id' && !editedClipTimes.value.includes(index)) editedClipTimes.value.push(index)
  clips.value = clips.value.map((clip, position) => position === index ? { ...clip, [field]: field === 'kind' || field === 'asset_id' ? value : num(value) } as Clip : clip)
  if (field === 'kind') clips.value[index]!.asset_id = ''
  key = ''
}
async function createSnapshot() {
  if (busy.value || !ready.value || active(task.value)) return
  busy.value = true; error.value = ''; notice.value = ''; const run = generation
  try {
    const versions = await request<Version[]>(`/api/v1/timeline-versions?projectId=${encodeURIComponent(projectId.value)}&scriptId=${encodeURIComponent(scriptId.value)}`)
    if (run !== generation) return
    const row = await request<Version>('/api/v1/timeline-versions', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ projectId: projectId.value, scriptId: scriptId.value, parentVersionId: versions[0]?.id || null, snapshot: { width: width.value, height: height.value, fps: fps.value, sample_rate: sampleRate.value, clips: clips.value } }),
    })
    if (run !== generation) return
    timelineVersionId.value = row.id
    notice.value = `已创建版本快照 v${row.version}。`
    await submit(row.id, run)
  } catch (e) { if (run === generation) error.value = `创建版本快照失败：${message(e)}` }
  finally { if (run === generation) busy.value = false }
}
async function submit(version: string, run: number) {
  key ||= crypto.randomUUID()
  const created = await request<Task>('/api/v1/slice/tasks', {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
    body: JSON.stringify({ projectId: projectId.value, type: 'RENDER_EXPORT', parameters: { timelineVersionId: version } }),
  })
  if (run !== generation) return
  key = ''; task.value = created; taskId.value = created.id
  sessionStorage.setItem(storageKey(projectId.value), created.id)
  void poll(created.id, run)
}
async function poll(id: string, run: number) {
  const pollRun = pollGeneration
  clearTimeout(timer); polling.value = true
  try {
    const value = await request<Task>(`/api/v1/slice/tasks/${encodeURIComponent(id)}`)
    if (run !== generation || pollRun !== pollGeneration) return
    task.value = value
    if (active(value)) timer = setTimeout(() => void poll(id, run), 2000)
    else { polling.value = false; if (value.state === 'SUCCEEDED') notice.value = '导出任务已完成，可下载成片。' }
  } catch (e) {
    if (run === generation && pollRun === pollGeneration) { polling.value = false; error.value = `查询任务失败：${message(e)}。可重新查询。` }
  }
}
async function download() {
  if (downloading.value || task.value?.state !== 'SUCCEEDED') return
  downloading.value = true; error.value = ''; notice.value = ''; const run = generation
  try {
    const base = `/api/v1/projects/${encodeURIComponent(projectId.value)}`
    const list = await request<Asset[]>(`${base}/media-assets`)
    if (run !== generation) return
    const asset = list.find(item => item.taskId === task.value?.id && item.mediaType === 'video/mp4')
    if (!asset) throw new Error('未找到该任务产出的 mp4 资产，请稍后刷新重试')
    const grant = await request<Grant>(`${base}/render-assets/${encodeURIComponent(asset.id)}/access`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ purpose: 'download' }) })
    const response = await fetch(grant.url, { headers: { Authorization: `Bearer ${grant.token}` }, cache: 'no-store', redirect: 'error', credentials: 'omit' })
    if (!response.ok) throw new Error('下载服务拒绝访问')
    const blob = await response.blob(); if (run !== generation) return
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a'); anchor.href = url; anchor.download = 'export.mp4'; anchor.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    notice.value = `已开始下载，${blob.size} 字节。`
  } catch (e) { if (run === generation) error.value = `下载失败：${message(e)}` }
  finally { if (run === generation) downloading.value = false }
}
function recheck() { if (taskId.value) { error.value = ''; void poll(taskId.value, generation) } }
watch(projectId, async id => {
  stop(); controller = new AbortController(); const run = generation
  reset(); error.value = ''; busy.value = false; loading.value = false; downloading.value = false; key = ''
  if (!id) return
  loading.value = true
  try {
    await refresh(); if (run !== generation) return
    const saved = sessionStorage.getItem(storageKey(id))
    if (saved) { taskId.value = saved; task.value = { id: saved, projectId: id, type: 'RENDER_EXPORT', state: '查询中', attempt: 0, parameters: null, result: null, error: null }; void poll(saved, run) }
  } catch (e) { if (run === generation) error.value = `读取项目内容失败：${message(e)}` }
  finally { if (run === generation) loading.value = false }
}, { immediate: true })
onBeforeUnmount(stop)
</script>
<template>
  <main class="bento-grid">
    <section class="bento-card bento-card--lg panel">
      <div><p class="eyebrow">成片导出</p><h1 class="bento-card__title">组合素材，生成成片</h1><p class="bento-card__meta">选择剧本并安排片段，提交时会保存一个新的时间轴版本。</p></div>
      <p v-if="!projectId" role="alert">请先<router-link to="/projects">选择项目</router-link>。</p>
      <template v-else>
        <p v-if="loading" role="status">正在读取项目内容…</p><p v-if="error" role="alert">{{ error }}</p><p v-if="notice" role="status">{{ notice }}</p>
        <label for="script">1 · 选择剧本</label><select id="script" v-model="scriptId" :disabled="busy || active(task)" @change="key = ''"><option value="">请选择剧本</option><option v-for="item in scripts" :key="item.id" :value="item.id">{{ item.title }} · 版本 {{ item.version }}</option></select>
        <p v-if="!scripts.length && !loading" class="bento-card__meta">本项目暂无剧本。<router-link :to="{name:'novel-workbench',query:{projectId,tab:'script'}}">前往剧本与分集 →</router-link></p>
        <details class="advanced" :open="!dimsOk || !audioOk || undefined"><summary>输出设置 <span class="bento-card__meta">{{ width }} × {{ height }} · {{ fps }} fps</span></summary>
          <div class="fields"><label>画面宽（16~1920 偶数）<input v-model.number="width" type="number" min="16" max="1920" step="2" :disabled="busy || active(task)"></label><label>画面高（16~1080 偶数）<input v-model.number="height" type="number" min="16" max="1080" step="2" :disabled="busy || active(task)"></label><label>帧率（1~60）<input v-model.number="fps" type="number" min="1" max="60" :disabled="busy || active(task)"></label><label>音频采样率（8000~48000）<input v-model.number="sampleRate" type="number" min="8000" max="48000" :disabled="busy || active(task)"></label></div>
          <p v-if="!dimsOk" role="alert">画面宽高须为 16~1920 / 16~1080 范围内的偶数。</p><p v-if="!audioOk" role="alert">帧率须为 1~60 整数，采样率须为 8000~48000 整数。</p>
        </details>
      </template>
    </section>
    <section v-if="projectId" class="bento-card bento-card--lg panel">
      <div><p class="eyebrow">2 · 安排素材</p><h2 class="bento-card__title">片段</h2><p class="bento-card__meta">按毫秒填写素材入点、出点和成片中的起点。</p></div>
      <p v-if="!assets.length && !loading" class="bento-card__meta">本项目暂无媒体素材。<router-link :to="{name:'video-tasks',query:{projectId}}">前往生成视频 →</router-link></p>
      <ol class="clip-list"><li v-for="(clip, index) in clips" :key="index">
        <div class="clip-heading"><strong>片段 {{ index + 1 }}</strong><button class="quiet" :disabled="busy || active(task) || clips.length <= 1" @click="removeClip(index)">删除片段</button></div>
        <div class="fields"><label :for="`kind-${index}`">类型<select aria-label="类型" :id="`kind-${index}`" :value="clip.kind" :disabled="busy || active(task)" @change="pollClip(index, 'kind', ($event.target as HTMLSelectElement).value)"><option v-for="kind in kinds" :key="kind" :value="kind">{{ kind === 'VIDEO' ? '视频' : '音频' }}</option></select></label>
        <label :for="`asset-${index}`">素材<select aria-label="素材" :id="`asset-${index}`" :value="clip.asset_id" :disabled="busy || active(task)" @change="pollClip(index, 'asset_id', ($event.target as HTMLSelectElement).value)"><option value="">请选择素材</option><option v-for="(asset, assetIndex) in assets.filter(a => clip.kind === 'VIDEO' ? a.mediaType.startsWith('video/') : a.mediaType.startsWith('audio/'))" :key="asset.id" :value="asset.id">{{ clip.kind === 'VIDEO' ? '视频' : '音频' }}素材 {{ assetIndex + 1 }} · {{ asset.objectKey.split('/').pop() }}</option></select></label></div>
        <div class="fields"><label :for="`in-${index}`">素材入点（毫秒）<input :id="`in-${index}`" :value="clip.source_in_ms" type="number" min="0" :disabled="busy || active(task)" @input="pollClip(index, 'source_in_ms', ($event.target as HTMLInputElement).value)"></label><label :for="`out-${index}`">素材出点（毫秒）<input :id="`out-${index}`" :value="clip.source_out_ms" type="number" min="0" :disabled="busy || active(task)" @input="pollClip(index, 'source_out_ms', ($event.target as HTMLInputElement).value)"></label><label :for="`start-${index}`">成片起点（毫秒）<input :id="`start-${index}`" :value="clip.timeline_start_ms" type="number" min="0" :disabled="busy || active(task)" @input="pollClip(index, 'timeline_start_ms', ($event.target as HTMLInputElement).value)"></label></div>
        <p v-if="(clip.asset_id || editedClipTimes.includes(index)) && clip.source_out_ms <= clip.source_in_ms" class="bento-card__meta" role="alert">出点须大于入点。</p>
      </li></ol><div class="actions"><button class="quiet" :disabled="busy || active(task) || clips.length >= maxClips" @click="addClip">＋ 添加片段</button><span class="bento-card__meta">{{ clips.length }} / {{ maxClips }} 个片段</span></div>
    </section>
    <section v-if="projectId" class="bento-card bento-card--lg panel">
      <div><p class="eyebrow">3 · 生成成片</p><h2 class="bento-card__title">{{ task ? (labels[task.state] || task.state) : '准备导出' }}</h2></div>
      <p v-if="!ready" class="bento-card__meta">选择剧本、素材并填写有效的片段时间后即可提交。</p><p v-else class="bento-card__meta">将使用当前设置创建版本并提交导出任务。</p>
      <div class="actions"><button :disabled="busy || !ready || active(task)" @click="createSnapshot">{{ busy ? '提交中…' : '创建版本并导出' }}</button><button v-if="task?.state === 'SUCCEEDED'" :disabled="downloading" @click="download">{{ downloading ? '下载中…' : '下载成片 mp4' }}</button></div>
      <p v-if="task?.error" role="alert">{{ display(task.error) }}</p><div v-if="task" class="actions"><button v-if="polling" class="quiet" @click="pausePolling">停止查询</button><button v-else class="quiet" @click="recheck">重新查询</button><details><summary>任务详情</summary><p class="bento-card__meta">任务 {{ task.id }} · 第 {{ task.attempt }} 次尝试</p><p v-if="timelineVersionId" class="bento-card__meta">版本快照 {{ timelineVersionId }}</p></details></div>
    </section>
  </main>
</template>
<style scoped>
@import '@/shared/styles/tokens.css';
@import '@/shared/styles/bento.css';
.panel { gap:var(--space-4); }
select,input { display:block; width:100%; box-sizing:border-box; font:inherit; }
.fields { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,12rem),1fr)); gap:var(--space-4); }
.fields label { display:grid; gap:var(--space-2); }
.advanced { border:1px solid var(--color-border); border-radius:var(--radius-md); padding:var(--space-4); }
.advanced summary { cursor:pointer; }.advanced .fields { margin-top:var(--space-4); }
.actions,.clip-heading { display:flex; align-items:center; gap:var(--space-3); flex-wrap:wrap; }.clip-heading { justify-content:space-between; }
.clip-list { display:grid; gap:var(--space-4); margin:0; padding:0; list-style:none; }.clip-list li { display:grid; gap:var(--space-4); border:1px solid var(--color-border); border-radius:var(--radius-md); padding:var(--space-4); }
details { overflow-wrap:anywhere; }
</style>
