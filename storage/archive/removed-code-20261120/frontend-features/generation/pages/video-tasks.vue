<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { apiFetch, authMessage } from '@/shared/api/client'

type Asset = { id: string; projectId: string; objectKey: string; sha256: string; sizeBytes: number; mediaType: string; verificationSource: string; taskId: string }
type Task = { id: string; projectId: string; type: string; state: string; attempt: number; parameters: unknown; result: unknown; error: unknown }
type FrameAsset = { id: string; mediaType: string; verificationSource: string; prompt?: string }
type Grant = { url: string; token: string; expiresIn: number }

const route = useRoute(), projectId = computed(() => typeof route.query.projectId === 'string' ? route.query.projectId : '')
const labels: Record<string, string> = { CREATED: '已创建', VALIDATING: '验证中', QUEUED: '排队中', RUNNING: '生成中', UPLOADING: '上传中', RETRY_WAIT: '等待重试', CANCEL_REQUESTED: '取消中', SUCCEEDED: '已完成', FAILED: '失败', CANCELLED: '已取消' }
const prompt = ref('')
const ratios = [
  { value: '9:16', width: 288, height: 512 }, { value: '16:9', width: 512, height: 288 },
  { value: '21:9', width: 672, height: 288 }, { value: '3:4', width: 288, height: 384 },
  { value: '4:3', width: 384, height: 288 }, { value: '1:1', width: 384, height: 384 },
] as const
const ratio = ref<(typeof ratios)[number]['value']>('9:16')
const size = computed(() => ratios.find(item => item.value === ratio.value)!)
const width = computed(() => size.value.width), height = computed(() => size.value.height)
const supportsReferenceFrames = ref(false)
const frames = ref(22), fps = 24, steps = ref(8), seed = ref<number | ''>('')
const frameAssets = ref<FrameAsset[]>([]), firstFrameAssetId = ref(''), lastFrameAssetId = ref('')
const assetsLoading = ref(false), assetsError = ref('')
const taskId = ref(''), task = ref<Task | null>(null)
const error = ref(''), notice = ref(''), loading = ref(false), busy = ref(false), polling = ref(false), downloading = ref(false)
let key = '', controller = new AbortController(), timer: ReturnType<typeof setTimeout> | undefined, generation = 0, pollGeneration = 0
const active = (value?: Task | null) => !!value && !['SUCCEEDED', 'FAILED', 'CANCELLED'].includes(value.state)
const storageKey = (project: string) => `video-task:${project}`
const sizeOk = computed(() => width.value % 32 === 0 && height.value % 32 === 0)
const framesOk = computed(() => Number.isInteger(frames.value) && frames.value >= 5 && frames.value <= 22 && frames.value % 17 === 5)
const videoOk = computed(() => Number.isInteger(steps.value) && steps.value === 8)
const seedOk = computed(() => seed.value === '' || (Number.isInteger(seed.value) && seed.value >= 0 && seed.value <= 4294967295))
const promptOk = computed(() => prompt.value.trim().length >= 1 && prompt.value.length <= 2000)
const ready = computed(() => promptOk.value && sizeOk.value && framesOk.value && videoOk.value && seedOk.value)
function message(e: unknown) { return e instanceof Error ? e.message : String(e) }
function display(value: unknown) { return typeof value === 'string' ? value : JSON.stringify(value, null, 2) }
function pausePolling() { clearTimeout(timer); timer = undefined; polling.value = false; pollGeneration++ }
function stop() { pausePolling(); controller.abort(); generation++ }
async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await apiFetch(path, { ...init, signal: controller.signal })
  if (!response.ok) throw new Error(authMessage(response.status))
  return response.json() as Promise<T>
}
function reset() {
  taskId.value = ''; task.value = null; notice.value = ''
}
async function submit() {
  if (busy.value || !ready.value || active(task.value)) return
  busy.value = true; error.value = ''; notice.value = ''; const run = generation
  key ||= crypto.randomUUID()
  const parameters: Record<string, string | number> = { prompt: prompt.value.trim(), width: width.value, height: height.value, frames: frames.value, fps, steps: steps.value }
  if (seed.value !== '') parameters.seed = seed.value
  if (supportsReferenceFrames.value && firstFrameAssetId.value) parameters.firstFrameAssetId = firstFrameAssetId.value
  if (supportsReferenceFrames.value && lastFrameAssetId.value) parameters.lastFrameAssetId = lastFrameAssetId.value
  try {
    const created = await request<Task>('/api/v1/slice/tasks', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
      body: JSON.stringify({ projectId: projectId.value, type: 'VIDEO', parameters }),
    })
    if (run !== generation) return
    key = ''; task.value = created; taskId.value = created.id
    sessionStorage.setItem(storageKey(projectId.value), created.id)
    void poll(created.id, run)
  } catch (e) { if (run === generation) error.value = `提交失败：${message(e)}。相同参数重试将沿用请求标识。` }
  finally { if (run === generation) busy.value = false }
}
async function poll(id: string, run: number) {
  const pollRun = pollGeneration
  clearTimeout(timer); polling.value = true
  try {
    const value = await request<Task>(`/api/v1/slice/tasks/${encodeURIComponent(id)}`)
    if (run !== generation || pollRun !== pollGeneration) return
    task.value = value
    if (active(value)) timer = setTimeout(() => void poll(id, run), 2000)
    else { polling.value = false; if (value.state === 'SUCCEEDED') notice.value = '视频任务已完成，可下载 mp4。' }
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
    const anchor = document.createElement('a'); anchor.href = url; anchor.download = 'video.mp4'; anchor.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    notice.value = `已开始下载，${blob.size} 字节。`
  } catch (e) { if (run === generation) error.value = `下载失败：${message(e)}` }
  finally { if (run === generation) downloading.value = false }
}
function recheck() { if (taskId.value) { error.value = ''; void poll(taskId.value, generation) } }
async function loadFrameAssets() {
  if (!projectId.value || assetsLoading.value) return
  const run = generation, id = projectId.value
  assetsLoading.value = true; assetsError.value = ''
  try {
    const assets = await request<FrameAsset[]>(`/api/v1/projects/${encodeURIComponent(id)}/slice-assets`)
    if (run !== generation) return
    frameAssets.value = assets.filter(item => item.mediaType === 'image/png' && item.verificationSource === 'WORKER_REPORTED')
    if (firstFrameAssetId.value && !frameAssets.value.some(item => item.id === firstFrameAssetId.value)) { firstFrameAssetId.value = ''; key = '' }
    if (lastFrameAssetId.value && !frameAssets.value.some(item => item.id === lastFrameAssetId.value)) { lastFrameAssetId.value = ''; key = '' }
  } catch (e) { if (run === generation) assetsError.value = `图片素材读取失败：${message(e)}` }
  finally { if (run === generation) assetsLoading.value = false }
}
function assetLabel(item: FrameAsset) { return `${item.prompt?.trim().slice(0, 45) || '项目图片'} · ${item.id.slice(0, 8)}` }

watch(projectId, async id => {
  stop(); controller = new AbortController(); const run = generation
  reset(); error.value = ''; busy.value = false; loading.value = false; downloading.value = false; key = ''; frameAssets.value = []; firstFrameAssetId.value = ''; lastFrameAssetId.value = ''; assetsLoading.value = false; assetsError.value = ''
  if (!id) return
  void request<{supportsReferenceFrames:boolean}>('/api/v1/production/capabilities').then(c => { if (run === generation) supportsReferenceFrames.value = c.supportsReferenceFrames === true }).catch(() => { supportsReferenceFrames.value = false })
  void loadFrameAssets()
  loading.value = true
  try {
    const saved = sessionStorage.getItem(storageKey(id))
    if (saved) { taskId.value = saved; task.value = { id: saved, projectId: id, type: 'VIDEO', state: '查询中', attempt: 0, parameters: null, result: null, error: null }; void poll(saved, run) }
  } catch (e) { if (run === generation) error.value = `读取本机任务记录失败：${message(e)}` }
  finally { if (run === generation) loading.value = false }
}, { immediate: true })
onBeforeUnmount(stop)
</script>
<template>
  <main class="bento-grid">
    <section class="bento-card bento-card--lg creator">
      <div><p class="eyebrow">视频生成</p><h1 class="bento-card__title">描述你想要的画面</h1><p class="bento-card__meta">输入场景、动作和风格，提交后可在下方查看结果。</p></div>
      <p v-if="!projectId" role="alert">请先<router-link to="/projects">选择项目</router-link>。</p>
      <template v-else>
        <p v-if="loading" role="status">正在读取本机任务记录…</p><p v-if="error" role="alert">{{ error }}</p><p v-if="notice" role="status">{{ notice }}</p>
        <label for="prompt">画面描述 <span class="bento-card__meta">{{ prompt.length }} / 2000</span></label>
        <textarea id="prompt" v-model="prompt" rows="6" maxlength="2000" placeholder="例如：清晨的街道上，一只橘猫缓缓走过，电影感光线" :disabled="busy || active(task)" @input="key = ''" />
        <div class="fields">
          <label>生成画幅<select v-model="ratio" :disabled="busy || active(task)" @change="key = ''"><option v-for="item in ratios" :key="item.value" :value="item.value">{{ item.value }} · {{ item.width }} × {{ item.height }}</option></select></label>
          <label v-if="supportsReferenceFrames">首帧参考图<select v-model="firstFrameAssetId" :disabled="busy || active(task) || assetsLoading" @change="key = ''"><option value="">不指定</option><option v-for="item in frameAssets" :key="item.id" :value="item.id">{{ assetLabel(item) }}</option></select></label>
          <label v-if="supportsReferenceFrames">尾帧参考图<select v-model="lastFrameAssetId" :disabled="busy || active(task) || assetsLoading" @change="key = ''"><option value="">不指定</option><option v-for="item in frameAssets" :key="item.id" :value="item.id">{{ assetLabel(item) }}</option></select></label>
        </div>
        <p class="bento-card__meta">图片仅供美术参考，当前独立 H3 按文字生成，不使用参考帧。</p>
        <p v-if="assetsLoading" role="status">正在读取项目图片…</p><p v-else-if="assetsError" role="alert">{{ assetsError }} <button class="quiet" @click="loadFrameAssets">重试</button></p><p v-else-if="!frameAssets.length" class="bento-card__meta">项目还没有图片素材，可先使用文字生成。</p>
        <p class="bento-card__meta">当前生成 {{ width }} × {{ height }}、24 fps；高清档位在成片导出中选择。</p>
        <p class="bento-card__meta">本地生成耗时较长，建议先用短片段确认效果。</p>
        <details class="advanced" :open="!sizeOk || !framesOk || !videoOk || !seedOk || undefined">
          <summary>高级参数 <span class="bento-card__meta">{{ width }} × {{ height }} · {{ frames }} 帧 · {{ fps }} fps</span></summary>
          <p class="bento-card__meta">H3 使用 32 对齐尺寸，目前可选 5 或 22 帧、固定 8 步。480P、720P、1080P、4K 为导出规格，放大不增加原生细节。</p>
          <div class="fields">
            <label>帧数（5 或 22）<input v-model.number="frames" type="number" min="5" max="22" step="17" :disabled="busy || active(task)" @input="key = ''"></label>
            <label>采样步数（固定 8）<input v-model.number="steps" type="number" min="8" max="8" disabled @input="key = ''"></label>
            <label>随机种子（留空使用 42）<input v-model.number="seed" type="number" min="0" max="4294967295" :disabled="busy || active(task)" @input="key = ''"></label>
          </div>
          <p v-if="!framesOk" role="alert">帧数须在 5～124 之间，且满足 17k+5。</p><p v-if="!videoOk" role="alert">采样步数须为 1～100 的整数。</p><p v-if="!seedOk" role="alert">随机种子须为 0～4294967295 的整数，或留空。</p>
        </details>
        <div class="actions"><button :disabled="busy || !ready || active(task)" @click="submit">{{ busy ? '提交中…' : '生成视频' }}</button><span v-if="!promptOk" class="bento-card__meta">填写画面描述后即可生成。</span></div>
      </template>
    </section>
    <section v-if="projectId" class="bento-card bento-card--lg result">
      <div><p class="eyebrow">生成结果</p><h2 class="bento-card__title">{{ task ? (labels[task.state] || task.state) : '等待生成' }}</h2></div>
      <template v-if="task"><p v-if="task.state === 'SUCCEEDED'">视频已生成，可以下载并用于成片导出。</p><p v-else-if="active(task)">任务正在处理，可以离开页面后回来查看。</p><p v-if="task.error" role="alert">{{ display(task.error) }}</p>
        <div class="actions"><button v-if="task.state === 'SUCCEEDED'" :disabled="downloading" @click="download">{{ downloading ? '下载中…' : '下载视频 mp4' }}</button><button v-if="polling" class="quiet" @click="pausePolling">停止查询</button><button v-else class="quiet" @click="recheck">重新查询</button><router-link v-if="task.state === 'SUCCEEDED'" :to="{name:'export',query:{projectId}}">前往成片导出 →</router-link></div>
        <details><summary>任务详情</summary><p class="bento-card__meta">任务 {{ task.id }} · 第 {{ task.attempt }} 次尝试</p></details>
      </template><p v-else class="bento-card__meta">提交后，这里会显示任务状态和下载入口。</p>
    </section>
  </main>
</template>
<style scoped>
@import '@/shared/styles/tokens.css';
@import '@/shared/styles/bento.css';
.creator,.result { gap: var(--space-4); }
input, textarea, select { display:block; width:100%; box-sizing:border-box; font:inherit; }
textarea { resize:vertical; }
.fields { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,12rem),1fr)); gap:var(--space-4); margin-top:var(--space-4); }
.fields label { display:grid; gap:var(--space-2); }
.advanced { border:1px solid var(--color-border); border-radius:var(--radius-md); padding:var(--space-4); }
.advanced summary { cursor:pointer; font-weight:var(--font-weight-medium); }
.advanced summary span { margin-left:var(--space-2); font-weight:normal; }
.actions { display:flex; align-items:center; gap:var(--space-3); flex-wrap:wrap; }
.result details { overflow-wrap:anywhere; }
</style>

