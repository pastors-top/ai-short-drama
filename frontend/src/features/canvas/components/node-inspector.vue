<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { useCanvas, CanvasNode } from '../use-canvas'
import { FINISHED } from '../api'
import { activeRun, planSegments, segmentUsableFrames, SIZE_PRESETS, STATE_LABEL, type AudioData, type ImageData, type RenderData, type Segment, type VideoData } from '../model'

const props = defineProps<{ node: CanvasNode; canvas: ReturnType<typeof useCanvas> }>()
const emit = defineEmits<{ remove: [] }>()
const busy = ref(false), message = ref('')

async function run(action: () => Promise<unknown> | unknown) {
  if (busy.value) return
  busy.value = true; message.value = ''
  try { await action() } catch (e) { message.value = e instanceof Error ? e.message : String(e) } finally { busy.value = false }
}

// image
const image = computed(() => props.node.data.kind === 'image' ? props.node.data as ImageData : null)
const model = computed(() => image.value && props.canvas.models.value.find(m => m.provider === image.value!.provider && m.model === image.value!.model))
const estimate = computed(() => image.value && model.value ? (model.value.prices[image.value.resolution] ?? 0) * image.value.count : null)
const ratioMissing = computed(() => !!image.value && !!model.value && !model.value.ratios.includes(image.value.ratio))
const originalPrompt = ref('')
watch(() => props.node.id, () => { originalPrompt.value = image.value?.promptSource ? image.value.prompt : '' }, { immediate: true })
function onImport(event: Event) {
  const input = event.target as HTMLInputElement
  const files = [...(input.files ?? [])]
  input.value = ''
  if (files.length) void run(() => props.canvas.importImages(props.node.id, files))
}
function promptEdited() {
  if (image.value?.promptSource && image.value.prompt !== originalPrompt.value) image.value.promptSource = null
}

// video
const video = computed(() => props.node.data.kind === 'video' ? props.node.data as VideoData : null)
const preset = computed({
  get: () => SIZE_PRESETS.find(p => video.value && p.width === video.value.width && p.height === video.value.height)?.id ?? '',
  set: id => { const p = SIZE_PRESETS.find(x => x.id === id); if (p && video.value) { video.value.width = p.width; video.value.height = p.height } },
})
const plannedFrames = computed(() => video.value ? planSegments(video.value.seconds, video.value.width, video.value.height) : [])
const locked = computed(() => !!video.value?.segments.some(s => s.asset || (s.run && !FINISHED.includes(s.run.state))))
const inputs = computed(() => ({
  first: props.canvas.incoming(props.node.id, 'first').length, refs: props.canvas.incoming(props.node.id, 'refs').length,
  last: props.canvas.incoming(props.node.id, 'last').length,
}))
const cutFrame = ref<Record<number, number>>({})
const players = ref<Record<number, HTMLVideoElement | null>>({})
function seek(segment: Segment, frame: number) {
  cutFrame.value[segment.index] = frame
  const player = players.value[segment.index]
  if (player) { player.pause(); player.currentTime = (frame + 0.5) / 24 }
}
function segmentState(segment: Segment) {
  const r = activeRun([segment.extract, segment.run].filter(Boolean) as never)
  if (r) return STATE_LABEL[r.state] ?? r.state
  if (segment.asset) return segment.outFrame !== undefined ? `完成 · 截至第 ${segment.outFrame} 帧` : '完成'
  if (segment.run?.state === 'FAILED') return '失败：' + (segment.run.error ?? '')
  if (segment.extract?.state === 'FAILED') return '取首帧失败：' + (segment.extract.error ?? '')
  return '待生成'
}

// audio / render
const audio = computed(() => props.node.data.kind === 'audio' ? props.node.data as AudioData : null)
const render = computed(() => props.node.data.kind === 'render' ? props.node.data as RenderData : null)
const renderPlan = computed(() => render.value ? props.canvas.renderPlan(props.node.id) : null)
const lastRun = computed(() => props.node.data.kind === 'video' ? undefined : props.node.data.runs[props.node.data.runs.length - 1])
const running = computed(() => props.node.data.kind === 'video' ? undefined : activeRun(props.node.data.runs))
</script>

<template>
  <aside class="inspector" aria-label="节点设置">
    <header><input v-model="node.data.title" class="title-input" aria-label="节点名称"><button class="quiet" title="删除节点" @click="emit('remove')">删除</button></header>

    <template v-if="image">
      <p v-if="image.promptSource" class="hint">提示词取自 {{ image.promptSource.file }} § {{ image.promptSource.section }}，原文未改动。</p>
      <p v-else-if="image.note" class="hint warn">{{ image.note }}</p>
      <label>提示词<textarea v-model="image.prompt" rows="9" @input="promptEdited" /></label>
      <div class="row">
        <label>模型<select :value="`${image.provider}/${image.model}`" @change="[image.provider, image.model] = ($event.target as HTMLSelectElement).value.split('/') as [string, string]">
          <option v-for="m in canvas.models.value" :key="m.provider + m.model" :value="`${m.provider}/${m.model}`">{{ m.providerLabel }} · {{ m.modelLabel }}</option></select></label>
        <label>比例<select v-model="image.ratio"><option v-for="r in [...new Set([...(model?.ratios ?? []), image.ratio])]" :key="r">{{ r }}</option></select></label>
      </div>
      <div class="row">
        <label>分辨率<select v-model="image.resolution"><option v-for="(_, r) in model?.prices ?? {}" :key="r">{{ r }}</option></select></label>
        <label>张数<input v-model.number="image.count" type="number" min="1" :max="model?.maxCount ?? 1"></label>
      </div>
      <p v-if="ratioMissing" class="hint warn">当前模型还没有配置 {{ image.ratio }} 对应的比例代码，提交会被拒绝。请在 config/image-providers.json 补上后再出图。</p>
      <p class="hint">参考图：{{ canvas.incoming(node.id, 'refs').length }} 张（从其他图片节点连到左侧）。预计消耗 <strong>{{ estimate ?? '?' }}</strong> 积分<template v-if="(estimate ?? 0) > canvas.threshold.value">，超过 {{ canvas.threshold.value }} 积分，提交前会再确认</template>。</p>
      <div class="actions">
        <button :disabled="busy || !!running || !image.prompt.trim() || ratioMissing" @click="run(() => canvas.generateImage(node.id))">{{ running ? STATE_LABEL[running.state] : '生成图片' }}</button>
        <button v-if="running" class="secondary" @click="run(() => canvas.cancel(running))">取消</button>
        <label class="file-button secondary">导入本地图片<input type="file" accept="image/png,image/jpeg" multiple :disabled="busy" @change="onImport"></label>
      </div>
      <p class="hint">已有定稿图可直接导入（PNG / JPEG，不消耗积分）；导入后设为主图，可连到镜头当首帧或参考图。</p>
      <p v-if="lastRun?.state === 'FAILED'" class="hint error">上次失败：{{ lastRun.error }}</p>
      <div v-if="image.assets.length" class="gallery">
        <button v-for="a in image.assets" :key="a.id" class="pick" :class="{ chosen: a.id === (image.selectedAssetId ?? image.assets[image.assets.length - 1]?.id) }" :title="'设为主图'" @click="image.selectedAssetId = a.id">
          <img :src="a.url" :alt="`${a.width}×${a.height}`" loading="lazy">
        </button>
      </div>
    </template>

    <template v-else-if="video">
      <label>视频提示词<textarea v-model="video.prompt" rows="6" /></label>
      <div class="row">
        <label>时长（秒）<input v-model.number="video.seconds" type="number" min="0.5" step="0.5" :disabled="locked"></label>
        <label>画质<select v-model="preset" :disabled="locked"><option v-for="p in SIZE_PRESETS" :key="p.id" :value="p.id">{{ p.label }}</option></select></label>
      </div>
      <p class="hint">将切成 {{ plannedFrames.length }} 段（{{ plannedFrames.join(' + ') }} 帧，24fps）。后一段的首帧取自上一段的末帧。</p>
      <p class="hint">输入：首帧 {{ inputs.first }} · 参考图 {{ inputs.refs }} · 尾帧 {{ inputs.last }}。<template v-if="inputs.first && inputs.refs">有首帧时不使用参考图（H3 不支持混用）。</template></p>
      <div class="actions">
        <button v-if="!locked" class="secondary" :disabled="busy" @click="canvas.planVideo(node.id)">按时长重新分段</button>
        <button :disabled="busy || video.auto || !video.prompt.trim()" @click="run(() => canvas.generateVideo(node.id))">{{ video.auto ? '正在逐段生成…' : video.segments.some(s => s.asset) ? '继续生成剩余片段' : '生成全部片段' }}</button>
        <button v-if="video.auto" class="secondary" @click="video.auto = false">暂停</button>
      </div>
      <ol class="segments">
        <li v-for="s in video.segments" :key="s.index">
          <div class="segment-head"><strong>第 {{ s.index + 1 }} 段</strong><span>{{ s.frames }} 帧</span><span class="muted">{{ segmentState(s) }}</span></div>
          <template v-if="s.asset">
            <video :ref="el => { players[s.index] = el as HTMLVideoElement | null }" :src="s.asset.url" controls preload="metadata" />
            <label class="scrub">截取帧 {{ cutFrame[s.index] ?? segmentUsableFrames(s) - 1 }} / {{ (s.asset.frames ?? s.frames) - 1 }}
              <input type="range" min="0" :max="(s.asset.frames ?? s.frames) - 1" :value="cutFrame[s.index] ?? segmentUsableFrames(s) - 1" @input="seek(s, Number(($event.target as HTMLInputElement).value))"></label>
            <div class="actions">
              <button class="secondary" :disabled="busy || video.auto" @click="canvas.cutAndRedo(node.id, s.index, cutFrame[s.index] ?? segmentUsableFrames(s) - 1)">从这一帧截断，重做后面的片段</button>
              <button class="quiet" :disabled="busy || video.auto" @click="canvas.redoSegment(node.id, s.index)">重做本段及之后</button>
            </div>
          </template>
          <details v-if="s.history.some(h => h.asset)"><summary>历史版本 {{ s.history.filter(h => h.asset).length }}</summary>
            <div v-for="(h, i) in s.history" :key="h.run.taskId" class="history"><template v-if="h.asset"><video :src="h.asset.url" preload="metadata" muted /><button class="quiet" :disabled="video.auto" @click="canvas.restore(node.id, s.index, i)">恢复这一版</button></template></div>
          </details>
        </li>
      </ol>
    </template>

    <template v-else-if="audio">
      <label>台词<textarea v-model="audio.text" rows="4" maxlength="2000" /></label>
      <label>音色描述（Ming 声音设计）<textarea v-model="audio.style" rows="6" /></label>
      <p v-if="audio.styleSource" class="hint">音色取自 {{ audio.styleSource.file }}。</p>
      <p v-else-if="!audio.style.trim()" class="hint warn">该角色在 cast 里还没有配音音色提示词。不填音色会用 Worker 的默认音色（江砚的男童声），所以先填好音色再生成。</p>
      <label>在镜头内的起点（毫秒）<input v-model.number="audio.offsetMs" type="number" min="0" step="100"></label>
      <div class="actions">
        <button :disabled="busy || !!running || !audio.text.trim() || !audio.style.trim()" @click="run(() => canvas.generateAudio(node.id))">{{ running ? STATE_LABEL[running.state] : '生成配音' }}</button>
      </div>
      <p v-if="lastRun?.state === 'FAILED'" class="hint error">上次失败：{{ lastRun.error }}</p>
      <audio v-if="audio.asset" :src="audio.asset.url" controls />
    </template>

    <template v-else-if="render">
      <div class="row">
        <label>宽<input v-model.number="render.width" type="number" min="64" step="2"></label>
        <label>高<input v-model.number="render.height" type="number" min="64" step="2"></label>
      </div>
      <p class="hint">已连 {{ renderPlan?.shots }} 个镜头，{{ renderPlan?.clips.length }} 个片段，{{ renderPlan?.audio.length }} 条配音。镜头按画布上从上到下排序。</p>
      <div class="actions">
        <button :disabled="busy || !!running || !renderPlan?.clips.length" @click="run(() => canvas.render(node.id))">{{ running ? STATE_LABEL[running.state] : '合成成片' }}</button>
      </div>
      <p v-if="lastRun?.state === 'FAILED'" class="hint error">上次失败：{{ lastRun.error }}</p>
      <template v-if="render.asset"><video :src="render.asset.url" controls preload="metadata" /><a :href="render.asset.url" download>下载成片</a></template>
    </template>

    <p v-if="message" class="hint error" role="alert">{{ message }}</p>
  </aside>
</template>

<style scoped>
.inspector { display: grid; gap: var(--space-3); align-content: start; padding: var(--space-4); overflow-y: auto; font-size: var(--font-size-200); }
header { display: flex; gap: var(--space-2); align-items: center; }
.title-input { flex: 1; font-size: var(--font-size-300); font-weight: var(--font-weight-semibold); }
label { display: grid; gap: var(--space-1); color: var(--color-text-muted); font-size: var(--font-size-100); }
textarea { font-family: var(--font-longform); line-height: var(--line-height-longform); resize: vertical; }
.row { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-2); }
.actions { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.file-button { position: relative; display: inline-flex; align-items: center; border: 1px solid var(--color-border-strong); border-radius: var(--radius-sm); padding: var(--space-2) var(--space-4); background: var(--color-surface); color: var(--color-text); cursor: pointer; font-weight: inherit; }
.file-button:focus-within { outline: var(--focus-ring-width) solid var(--color-accent); outline-offset: var(--focus-ring-offset); }
.file-button input { position: absolute; inset: 0; opacity: 0; cursor: pointer; }
.hint { margin: 0; color: var(--color-text-muted); font-size: var(--font-size-100); }
.hint.warn { color: var(--color-text); background: var(--color-warning-soft); padding: var(--space-2); border-radius: var(--radius-sm); }
.hint.error { color: var(--color-danger); }
.gallery { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--space-2); }
.pick { padding: 0; border: 2px solid transparent; background: none; border-radius: var(--radius-sm); }
.pick.chosen { border-color: var(--color-accent); }
.pick img { width: 100%; display: block; border-radius: var(--radius-sm); }
.segments { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-3); }
.segments li { border: 1px solid var(--color-border); border-radius: var(--radius-sm); padding: var(--space-2); display: grid; gap: var(--space-2); }
.segment-head { display: flex; gap: var(--space-2); align-items: baseline; flex-wrap: wrap; }
.muted { color: var(--color-text-muted); font-size: var(--font-size-100); }
video, audio { width: 100%; border-radius: var(--radius-sm); }
.scrub input { width: 100%; }
.history { display: grid; grid-template-columns: 6rem 1fr; gap: var(--space-2); align-items: center; margin-top: var(--space-2); }
</style>
