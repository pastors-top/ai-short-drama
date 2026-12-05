<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import { useRoute } from 'vue-router'
import { VueFlow, useVueFlow, type Connection, type Edge, type Node as FlowNode } from '@vue-flow/core'
import { Background } from '@vue-flow/background'
import { Controls } from '@vue-flow/controls'
import { MiniMap } from '@vue-flow/minimap'
import '@vue-flow/core/dist/style.css'
import '@vue-flow/core/dist/theme-default.css'
import '@vue-flow/controls/dist/style.css'
import '@vue-flow/minimap/dist/style.css'
import CanvasNode from '../components/canvas-node.vue'
import NodeInspector from '../components/node-inspector.vue'
import LibraryPanel from '../components/library-panel.vue'
import { canvasApi, type Keyframe, type PromptEntry, type Shot, type Voice } from '../api'
import { dialogueLines, matchFirstFrame, planSegments, shotPrompt, SIZE_PRESETS, type AudioData, type ImageData, type NodeData, type RenderData, type VideoData } from '../model'
import { useCanvas, type CanvasNode as Node } from '../use-canvas'

const route = useRoute()
const projectId = computed(() => String(route.query.projectId ?? ''))
const canvas = useCanvas(() => projectId.value)
const { nodes, edges } = canvas
const flowNodes = nodes as unknown as Ref<FlowNode[]>
const flowEdges = edges as unknown as Ref<Edge[]>
const { project: toCanvas, fitView } = useVueFlow()
const selectedId = ref<string | null>(null)
const selected = computed(() => nodes.value.find(n => n.id === selectedId.value))
const projectName = ref('')
const libraryOpen = ref(true)
const loadError = ref('')
const workers = ref<{ types: Set<string>; online: number }>({ types: new Set(), online: 0 })

async function load() {
  loadError.value = ''
  try {
    await canvas.load()
    projectName.value = (await canvasApi.project(projectId.value)).name
    void nextTick(() => fitView({ padding: 0.2 }))
  } catch (e) { loadError.value = e instanceof Error ? e.message : String(e) }
}
async function refreshWorkers() {
  try {
    const list = (await canvasApi.workers()).filter(w => w.status === 'ONLINE')
    workers.value = { types: new Set(list.flatMap(w => w.capabilities.types ?? [])), online: list.length }
  } catch { /* the canvas still works without the worker list */ }
}
let workerTimer: ReturnType<typeof setInterval> | undefined
onMounted(() => { void load(); void refreshWorkers(); workerTimer = setInterval(refreshWorkers, 30000) })
onBeforeUnmount(() => clearInterval(workerTimer))
watch(projectId, () => { selectedId.value = null; void load() })

// ---- creating nodes ----
const defaultModel = computed(() => canvas.models.value[0])
function imageData(partial: Partial<ImageData> = {}): ImageData {
  const m = defaultModel.value
  const resolutions = Object.keys(m?.prices ?? {})
  return { kind: 'image', title: '新图片', prompt: '', provider: m?.provider ?? 'xyq', model: m?.model ?? '', ratio: '9:16',
           resolution: resolutions.includes('3K') ? '3K' : resolutions[0] ?? '3K', count: 1, runs: [], assets: [], ...partial }
}
function videoData(partial: Partial<VideoData> = {}): VideoData {
  const size = SIZE_PRESETS[0]
  const d: VideoData = { kind: 'video', title: '新镜头', prompt: '', seconds: 5, width: size.width, height: size.height, segments: [], auto: false, ...partial }
  d.segments = planSegments(d.seconds, d.width, d.height).map((frames, index) => ({ index, frames, history: [] }))
  return d
}
function audioData(partial: Partial<AudioData> = {}): AudioData {
  return { kind: 'audio', title: '新配音', text: '', style: '', offsetMs: 0, runs: [], ...partial }
}
function renderData(): RenderData { return { kind: 'render', title: '成片', width: 1080, height: 1920, runs: [] } }

const TYPE = { image: 'image', video: 'video', audio: 'audio', render: 'render' } as const
function addNode(data: NodeData, position?: { x: number; y: number }): Node {
  const center = toCanvas({ x: 480, y: 240 })
  const node: Node = { id: crypto.randomUUID(), type: TYPE[data.kind], position: position ?? { x: center.x + Math.random() * 40, y: center.y + Math.random() * 40 }, data }
  nodes.value.push(node)
  selectedId.value = node.id
  return node
}
function connect(source: string, target: string, targetHandle: string) {
  if (edges.value.some(e => e.source === source && e.target === target && e.targetHandle === targetHandle)) return
  edges.value.push({ id: crypto.randomUUID(), source, target, targetHandle })
}

const existingSections = computed(() => new Set(nodes.value.map(n => n.data.kind === 'image' ? n.data.section : undefined).filter((s): s is string => !!s)))
const existingShots = computed(() => new Set(nodes.value.map(n => n.data.kind === 'video' ? n.data.shot : undefined).filter((s): s is string => !!s)))
function column(kind: NodeData['kind'], x: number) {
  const ys = nodes.value.filter(n => n.data.kind === kind).map(n => n.position.y)
  return { x, y: ys.length ? Math.max(...ys) + 240 : 0 }
}

function importImages(entries: PromptEntry[]) {
  let { x, y } = column('image', 0)
  for (const e of entries) {
    if (existingSections.value.has(e.section)) continue
    const note = e.status === 'READY' ? null : [e.note, e.base ? `基于 ${e.base}` : '', e.replacement ? `替换构图句：${e.replacement}` : ''].filter(Boolean).join('；')
    addNode(imageData({ title: `${e.section} ${e.title}`, section: e.section, prompt: e.prompt ?? '', promptSource: e.source, note, ratio: e.ratio }), { x, y })
    y += 240
  }
}
function importShots(shots: Shot[], keyframes: Keyframe[], requirements: string, voices: Voice[]) {
  let { x, y } = column('video', 520)
  const images = nodes.value.filter(n => n.data.kind === 'image').map(n => ({ id: n.id, title: (n.data as ImageData).title }))
  for (const s of shots) {
    if (existingShots.value.has(s.shot)) continue
    const node = addNode(videoData({ title: `${s.shot} ${s.camera}`, shot: s.shot, seconds: s.seconds ?? 5, prompt: shotPrompt(s.camera, s.picture, requirements) }), { x, y })
    // Only a scene still can open a shot; character and prop sheets sit on a studio backdrop, so they condition as references.
    const keyImage = s.firstFrame ? matchFirstFrame(s.firstFrame, images) : undefined
    if (keyImage) connect(keyImage.id, node.id, s.firstFrame.startsWith('场景·') ? 'first' : 'refs')
    for (const section of keyframes.find(k => k.shot === s.shot)?.references ?? []) {
      const image = nodes.value.find(n => n.data.kind === 'image' && n.data.section === section)
      if (image && image.id !== keyImage?.id) connect(image.id, node.id, 'refs')
    }
    dialogueLines(s.sound).forEach((line, i) => {
      const voice = voices.find(v => v.character === line.speaker)
      const audio = addNode(audioData({ title: `${s.shot} ${line.speaker}`, text: line.text, style: voice?.style ?? '',
        ...(voice ? { styleSource: { file: voice.file, sha256: voice.sha256 } } : {}) }), { x: 260, y: y + i * 90 })
      connect(audio.id, node.id, 'voice')
    })
    y += 260
  }
}
function importVoice(v: Voice) {
  addNode(audioData({ title: `${v.character} 配音`, style: v.style, styleSource: { file: v.file, sha256: v.sha256 } }), column('audio', 260))
}

// ---- connections ----
const RULES: Record<string, string[]> = { 'image>image': ['refs'], 'image>video': ['first', 'refs', 'last'], 'audio>video': ['voice'], 'video>render': ['clips'] }
function isValidConnection(c: Connection) {
  const source = canvas.byId(c.source), target = canvas.byId(c.target)
  if (!source || !target || source.id === target.id) return false
  return (RULES[`${source.data.kind}>${target.data.kind}`] ?? []).includes(c.targetHandle ?? '')
}
function onConnect(c: Connection) {
  if (isValidConnection(c)) connect(c.source, c.target, c.targetHandle!)
}
function removeEdge(edge: { id: string }) { edges.value = edges.value.filter(e => e.id !== edge.id) }
function removeNode(id: string) {
  nodes.value = nodes.value.filter(n => n.id !== id)
  edges.value = edges.value.filter(e => e.source !== id && e.target !== id)
  if (selectedId.value === id) selectedId.value = null
}

const missingWorkers = computed(() => {
  const need = new Set<string>()
  for (const n of nodes.value) {
    if (n.data.kind === 'image') need.add('IMAGE_GENERATE')
    if (n.data.kind === 'video') { need.add('VIDEO'); if (n.data.segments.length > 1) need.add('FRAME_EXTRACT') }
    if (n.data.kind === 'audio') need.add('AUDIO_TTS')
    if (n.data.kind === 'render') need.add('CANVAS_RENDER')
  }
  const labels: Record<string, string> = { IMAGE_GENERATE: '出图', VIDEO: '视频', FRAME_EXTRACT: '截帧', AUDIO_TTS: '配音', CANVAS_RENDER: '合成' }
  return [...need].filter(t => !workers.value.types.has(t)).map(t => labels[t])
})
</script>

<template>
  <main class="canvas-page">
    <header class="toolbar">
      <div class="heading"><p class="eyebrow">画布工作台</p><strong>{{ projectName || '项目' }}</strong></div>
      <div class="add">
        <button class="secondary" @click="addNode(imageData())">＋ 图片</button>
        <button class="secondary" @click="addNode(videoData())">＋ 镜头</button>
        <button class="secondary" @click="addNode(audioData())">＋ 配音</button>
        <button class="secondary" @click="addNode(renderData())">＋ 成片</button>
        <button class="quiet" :aria-pressed="libraryOpen" @click="libraryOpen = !libraryOpen">{{ libraryOpen ? '收起剧本素材' : '剧本素材' }}</button>
      </div>
      <div class="state">
        <span v-if="missingWorkers.length" class="warn" :title="'没有在线的工作节点能处理：' + missingWorkers.join('、')">缺少工作节点：{{ missingWorkers.join('、') }}</span>
        <span v-else-if="workers.online" class="muted">{{ workers.online }} 个工作节点在线</span>
        <span class="muted">{{ canvas.conflict.value ? '画布已在别处修改' : canvas.saving.value ? '正在保存…' : `已保存 r${canvas.revision.value}` }}</span>
        <button v-if="canvas.conflict.value" class="secondary" @click="load">重新载入</button>
      </div>
    </header>
    <p v-if="loadError || canvas.error.value" class="banner" role="alert">{{ loadError || canvas.error.value }}</p>

    <div class="layout" :class="{ 'no-library': !libraryOpen, 'no-inspector': !selected }">
      <LibraryPanel v-if="libraryOpen" class="panel library" :existing-sections="existingSections" :existing-shots="existingShots"
                    @images="importImages" @shots="importShots" @voice="importVoice" />
      <section class="flow" aria-label="画布">
        <VueFlow v-if="canvas.loaded.value" v-model:nodes="flowNodes" v-model:edges="flowEdges" :is-valid-connection="isValidConnection"
                 :default-edge-options="{ type: 'smoothstep' }" :delete-key-code="null" :min-zoom="0.2"
                 @connect="onConnect" @node-click="({ node }) => selectedId = node.id" @pane-click="selectedId = null"
                 @edge-double-click="({ edge }) => removeEdge(edge)">
          <template #node-image="p"><CanvasNode :id="p.id" :data="p.data" :selected="p.id === selectedId" /></template>
          <template #node-video="p"><CanvasNode :id="p.id" :data="p.data" :selected="p.id === selectedId" /></template>
          <template #node-audio="p"><CanvasNode :id="p.id" :data="p.data" :selected="p.id === selectedId" /></template>
          <template #node-render="p"><CanvasNode :id="p.id" :data="p.data" :selected="p.id === selectedId" /></template>
          <Background :gap="24" />
          <Controls />
          <MiniMap pannable zoomable />
        </VueFlow>
        <div v-if="canvas.loaded.value && !nodes.length" class="empty">
          <h2>从剧本素材开始</h2>
          <p>在左侧选剧目，勾选图片提示词或分镜加入画布；也可以用上方按钮手动添加节点。</p>
          <p class="muted">连线：图片 → 图片（参考），图片 → 镜头（首帧 / 参考 / 尾帧），配音 → 镜头，镜头 → 成片。双击连线删除。</p>
        </div>
      </section>
      <NodeInspector v-if="selected" :key="selected.id" class="panel inspector" :node="selected" :canvas="canvas" @remove="removeNode(selected.id)" />
    </div>

    <Teleport to="body">
      <div v-if="canvas.pendingConfirm.value" class="modal-backdrop">
        <section class="create-dialog bento-card" role="alertdialog" aria-modal="true" aria-labelledby="credit-title">
          <h2 id="credit-title">确认消耗积分</h2>
          <p>{{ canvas.pendingConfirm.value.message }}</p>
          <p class="muted">本次预计 <strong>{{ canvas.pendingConfirm.value.credits }}</strong> 积分，超过单次 {{ canvas.threshold.value }} 积分的免确认额度。</p>
          <div class="dialog-actions">
            <button class="secondary" @click="canvas.pendingConfirm.value.resolve(false)">取消</button>
            <button @click="canvas.pendingConfirm.value.resolve(true)">确认提交</button>
          </div>
        </section>
      </div>
    </Teleport>
  </main>
</template>

<style scoped>
.canvas-page { display: grid; grid-template-rows: auto auto 1fr; height: calc(100dvh - 4.5rem); min-height: 32rem; }
.toolbar { display: flex; flex-wrap: wrap; gap: var(--space-3); align-items: center; padding: var(--space-2) var(--space-4); border-bottom: 1px solid var(--color-border); background: var(--color-surface); }
.heading p { margin: 0; } .heading strong { font-size: var(--font-size-300); }
.add { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.state { margin-left: auto; display: flex; gap: var(--space-3); align-items: center; font-size: var(--font-size-100); }
.muted { color: var(--color-text-muted); }
.warn { color: var(--color-text); background: var(--color-warning-soft); padding: var(--space-1) var(--space-2); border-radius: var(--radius-sm); }
.banner { margin: 0; padding: var(--space-2) var(--space-4); background: var(--color-danger-soft); color: var(--color-danger); font-size: var(--font-size-100); }
.banner { grid-row: 2; }
.layout { grid-row: 3; display: grid; grid-template-columns: 17rem 1fr 24rem; min-height: 0; }
.layout.no-library { grid-template-columns: 1fr 24rem; }
.layout.no-inspector { grid-template-columns: 17rem 1fr; }
.layout.no-library.no-inspector { grid-template-columns: 1fr; }
.panel { background: var(--color-surface); border-right: 1px solid var(--color-border); min-height: 0; overflow: hidden; }
.layout > .panel:last-child:not(:first-child) { border-right: none; border-left: 1px solid var(--color-border); overflow-y: auto; }
.flow { position: relative; min-height: 0; background: var(--color-bg); }
.empty { position: absolute; inset: 0; display: grid; place-content: center; text-align: center; pointer-events: none; padding: var(--space-8); color: var(--color-text-muted); }
.empty h2 { color: var(--color-text); }
@media (max-width: 64rem) {
  .canvas-page { height: auto; }
  .layout, .layout.no-library, .layout.no-inspector { grid-template-columns: 1fr; grid-template-rows: auto minmax(28rem, 70dvh) auto; }
  .layout > .panel { max-height: 60dvh; overflow-y: auto; }
  .library { grid-row: 1; } .flow { grid-row: 2; } .inspector { grid-row: 3; }
}
</style>
