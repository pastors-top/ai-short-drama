import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { canvasApi, CreditConfirmation, FINISHED, type Asset, type ProviderModel, type Task, type TaskType } from './api'
import { activeRun, planSegments, segmentUsableFrames, type AudioData, type ImageData, type NodeData, type RenderData, type Run, type Segment, type VideoData } from './model'

export interface CanvasNode { id: string; type: string; position: { x: number; y: number }; data: NodeData }
export interface CanvasEdge { id: string; source: string; target: string; sourceHandle?: string | null; targetHandle?: string | null }

export function useCanvas(projectId: () => string) {
  const nodes = ref<CanvasNode[]>([])
  const edges = ref<CanvasEdge[]>([])
  const revision = ref(0)
  const loaded = ref(false)
  const saving = ref(false)
  const conflict = ref(false)
  const error = ref('')
  const models = shallowRef<ProviderModel[]>([])
  const threshold = ref(2)
  const pendingConfirm = ref<{ credits: number; message: string; resolve: (ok: boolean) => void } | null>(null)

  const byId = (id: string) => nodes.value.find(n => n.id === id)
  const data = <T extends NodeData>(id: string) => byId(id)?.data as T | undefined

  async function load() {
    loaded.value = false; error.value = ''; conflict.value = false
    const [canvas, providers] = await Promise.all([canvasApi.load(projectId()), canvasApi.providers()])
    nodes.value = canvas.document.nodes as CanvasNode[]
    edges.value = canvas.document.edges as CanvasEdge[]
    revision.value = canvas.revision
    models.value = providers.models
    threshold.value = Number(providers.creditConfirmThreshold)
    loaded.value = true
  }

  // ---- persistence ----
  let saveTimer: ReturnType<typeof setTimeout> | undefined
  let dirty = false
  function snapshot() {
    return {
      nodes: nodes.value.map(n => ({ id: n.id, type: n.type, position: n.position, data: n.data })),
      edges: edges.value.map(e => ({ id: e.id, source: e.source, target: e.target, sourceHandle: e.sourceHandle, targetHandle: e.targetHandle })),
    }
  }
  async function save() {
    if (!loaded.value || conflict.value || saving.value) { dirty = true; return }
    saving.value = true; dirty = false
    try { revision.value = await canvasApi.save(projectId(), revision.value, snapshot()) }
    catch (e) {
      const message = e instanceof Error ? e.message : String(e)
      if (message.includes('别处更新')) conflict.value = true
      error.value = message
    } finally {
      saving.value = false
      if (dirty && !conflict.value) schedule()
    }
  }
  function schedule() { clearTimeout(saveTimer); saveTimer = setTimeout(save, 1200) }
  watch([nodes, edges], () => { if (loaded.value) schedule() }, { deep: true })

  // ---- task submission ----
  async function submit(type: TaskType, parameters: Record<string, unknown>): Promise<Run> {
    try {
      const task = await canvasApi.createTask(projectId(), type, parameters)
      return { taskId: task.id, state: task.state }
    } catch (e) {
      if (!(e instanceof CreditConfirmation)) throw e
      const ok = await new Promise<boolean>(resolve => { pendingConfirm.value = { credits: e.estimatedCredits, message: e.message, resolve } })
      pendingConfirm.value = null
      if (!ok) throw new Error('已取消提交，没有消耗积分。')
      const task = await canvasApi.createTask(projectId(), type, { ...parameters, creditConfirmed: true })
      return { taskId: task.id, state: task.state }
    }
  }

  function incoming(id: string, handle?: string) {
    return edges.value.filter(e => e.target === id && (!handle || e.targetHandle === handle)).map(e => byId(e.source)).filter((n): n is CanvasNode => !!n)
  }
  function selectedImage(node: CanvasNode): Asset | undefined {
    const d = node.data as ImageData
    return d.assets.find(a => a.id === d.selectedAssetId) ?? d.assets[d.assets.length - 1]
  }
  function imageRole(node: CanvasNode): 'character' | 'scene' | 'object' {
    const d = node.data as ImageData
    return /场景/.test(d.title + (d.section ?? '')) ? 'scene' : /道具/.test(d.title) ? 'object' : 'character'
  }

  async function generateImage(id: string) {
    const d = data<ImageData>(id)
    if (!d) return
    const references = incoming(id, 'refs').map(selectedImage).filter((a): a is Asset => !!a).map(a => a.id)
    const run = await submit('IMAGE_GENERATE', {
      provider: d.provider, model: d.model, prompt: d.prompt, ratio: d.ratio, resolution: d.resolution, count: d.count,
      ...(references.length ? { referenceAssetIds: references } : {}),
      ...(d.promptSource && d.promptSource.sha256 ? { promptSource: d.promptSource } : {}),
    })
    d.runs.push(run)
  }

  async function importImages(id: string, files: File[]) {
    const d = data<ImageData>(id)
    if (!d) return
    for (const file of files) {
      const asset = await canvasApi.importImage(projectId(), file)
      if (!d.assets.some(a => a.id === asset.id)) d.assets.push(asset)
      d.selectedAssetId = asset.id
    }
  }

  async function generateAudio(id: string) {
    const d = data<AudioData>(id)
    if (!d) return
    d.runs.push(await submit('AUDIO_TTS', { text: d.text, ...(d.style.trim() ? { style: d.style } : {}) }))
  }

  // ---- video segments ----
  function planVideo(id: string) {
    const d = data<VideoData>(id)
    if (!d) return
    const plan = planSegments(d.seconds, d.width, d.height)
    d.segments = plan.map((frames, index) => ({ index, frames, history: [] }))
  }

  function videoParams(node: CanvasNode, segment: Segment, last: boolean): Record<string, unknown> {
    const d = node.data as VideoData
    const params: Record<string, unknown> = { prompt: d.prompt, width: d.width, height: d.height, frames: segment.frames }
    if (segment.seed !== undefined) params.seed = segment.seed
    const first = segment.index === 0 ? incoming(node.id, 'first').map(selectedImage).find(Boolean) : segment.firstFrame
    const lastFrame = last ? incoming(node.id, 'last').map(selectedImage).find(Boolean) : undefined
    if (first) params.firstFrameAssetId = first.id
    if (lastFrame) params.lastFrameAssetId = lastFrame.id
    if (segment.index === 0 && !first && !lastFrame) {
      const refs = incoming(node.id, 'refs').map(n => ({ n, a: selectedImage(n) })).filter(x => x.a)
      if (refs.length) params.referenceImages = refs.map(({ n, a }) => ({ assetId: a!.id, role: imageRole(n), label: (n.data as ImageData).title.slice(0, 80) }))
    }
    return params
  }

  /** Advances one step of a shot's segment chain; returns true when something was submitted or is still running. */
  async function advance(node: CanvasNode): Promise<boolean> {
    const d = node.data as VideoData
    for (const segment of d.segments) {
      if (segment.asset) continue
      if (segment.run && !FINISHED.includes(segment.run.state)) return true
      if (segment.run && segment.run.state !== 'SUCCEEDED') { d.auto = false; return false }
      if (segment.index > 0 && !segment.firstFrame) {
        const previous = d.segments[segment.index - 1]!
        if (!previous.asset) return false
        if (segment.extract && !FINISHED.includes(segment.extract.state)) return true
        if (segment.extract && segment.extract.state !== 'SUCCEEDED') { d.auto = false; return false }
        segment.extractFrame = segmentUsableFrames(previous) - 1
        segment.extract = await submit('FRAME_EXTRACT', { sourceAssetId: previous.asset.id, frameIndex: segment.extractFrame })
        return true
      }
      segment.run = await submit('VIDEO', videoParams(node, segment, segment.index === d.segments.length - 1))
      return true
    }
    d.auto = false
    return false
  }

  function retire(segment: Segment) {
    if (segment.run) segment.history.push({ run: segment.run, asset: segment.asset })
    segment.run = undefined; segment.asset = undefined; segment.outFrame = undefined
  }

  function generateVideo(id: string) {
    const d = data<VideoData>(id)
    if (!d) return
    if (!d.segments.length) planVideo(id)
    d.auto = true
  }

  /** Keeps segment k up to and including `frame`, then regenerates every later segment from that frame. */
  function cutAndRedo(id: string, index: number, frame: number) {
    const d = data<VideoData>(id)
    const segment = d?.segments[index]
    if (!d || !segment?.asset) return
    segment.outFrame = frame + 1
    for (const later of d.segments.slice(index + 1)) { retire(later); later.extract = undefined; later.firstFrame = undefined; later.seed = undefined }
    d.auto = true
  }

  function redoSegment(id: string, index: number) {
    const d = data<VideoData>(id)
    if (!d?.segments[index]) return
    for (const segment of d.segments.slice(index)) {
      retire(segment)
      segment.seed = undefined
      if (segment.index > index) { segment.extract = undefined; segment.firstFrame = undefined }
    }
    d.auto = true
  }

  function restore(id: string, index: number, historyIndex: number) {
    const segment = data<VideoData>(id)?.segments[index]
    const entry = segment?.history[historyIndex]
    if (!segment || !entry?.asset) return
    segment.history.splice(historyIndex, 1)
    retire(segment)
    segment.run = entry.run; segment.asset = entry.asset
  }

  // ---- render ----
  function renderPlan(id: string) {
    const shots = incoming(id).filter(n => n.data.kind === 'video').sort((a, b) => a.position.y - b.position.y || a.position.x - b.position.x)
    const clips: { assetId: string; inFrame: number; outFrame: number }[] = []
    const audio: { assetId: string; startMs: number }[] = []
    let startMs = 0
    for (const shot of shots) {
      const d = shot.data as VideoData
      for (const segment of d.segments) {
        if (!segment.asset) continue
        // Later segments start on the frame the previous one ended with; drop the duplicate.
        const inFrame = segment.index > 0 && segment.firstFrame ? 1 : 0
        const outFrame = segmentUsableFrames(segment)
        if (outFrame <= inFrame) continue
        clips.push({ assetId: segment.asset.id, inFrame, outFrame })
      }
      for (const voice of incoming(shot.id).filter(n => n.data.kind === 'audio')) {
        const v = voice.data as AudioData
        if (v.asset) audio.push({ assetId: v.asset.id, startMs: startMs + v.offsetMs })
      }
      startMs += d.segments.reduce((sum, s) => s.asset ? sum + (segmentUsableFrames(s) - (s.index > 0 && s.firstFrame ? 1 : 0)) : sum, 0) * 1000 / 24
    }
    return { shots: shots.length, clips, audio: audio.map(a => ({ ...a, startMs: Math.round(a.startMs) })) }
  }

  async function render(id: string) {
    const d = data<RenderData>(id)
    if (!d) return
    const plan = renderPlan(id)
    if (!plan.clips.length) throw new Error('连到成片节点的镜头还没有生成好的片段。')
    d.runs.push(await submit('CANVAS_RENDER', { width: d.width, height: d.height, clips: plan.clips, ...(plan.audio.length ? { audio: plan.audio } : {}) }))
  }

  // ---- polling ----
  function runsOf(node: CanvasNode): Run[] {
    const d = node.data
    if (d.kind === 'video') return d.segments.flatMap(s => [s.run, s.extract].filter((r): r is Run => !!r))
    return d.runs
  }

  function apply(task: Task) {
    for (const node of nodes.value) {
      const d = node.data
      if (d.kind === 'video') {
        for (const segment of d.segments) {
          if (segment.run?.taskId === task.id) {
            Object.assign(segment.run, { state: task.state, error: task.error })
            if (task.parameters.seed !== undefined) segment.seed = Number(task.parameters.seed)
            if (task.state === 'SUCCEEDED') segment.asset = task.assets[0]
          }
          if (segment.extract?.taskId === task.id) {
            Object.assign(segment.extract, { state: task.state, error: task.error })
            if (task.state === 'SUCCEEDED') segment.firstFrame = task.assets[0]
          }
        }
        continue
      }
      const run = d.runs.find(r => r.taskId === task.id)
      if (!run || run.state === task.state) continue
      Object.assign(run, { state: task.state, error: task.error })
      if (task.state !== 'SUCCEEDED') continue
      if (d.kind === 'image') { d.assets.push(...task.assets); d.selectedAssetId = task.assets[0]?.id ?? d.selectedAssetId }
      else d.asset = task.assets[0]
    }
  }

  const busy = computed(() => nodes.value.some(n => runsOf(n).some(r => !FINISHED.includes(r.state)) || (n.data.kind === 'video' && n.data.auto)))
  let pollTimer: ReturnType<typeof setInterval> | undefined
  let polling = false
  async function poll() {
    if (polling || !loaded.value) return
    polling = true
    try {
      const ids = nodes.value.flatMap(runsOf).filter(r => !FINISHED.includes(r.state)).map(r => r.taskId)
      for (let i = 0; i < ids.length; i += 100) (await canvasApi.tasks(projectId(), ids.slice(i, i + 100))).forEach(apply)
      for (const node of nodes.value) if (node.data.kind === 'video' && node.data.auto) await advance(node)
    } catch (e) { error.value = e instanceof Error ? e.message : String(e) }
    finally { polling = false }
  }
  pollTimer = setInterval(poll, 3000)
  onBeforeUnmount(() => { clearInterval(pollTimer); clearTimeout(saveTimer); if (dirty || saveTimer) void save() })

  async function cancel(run: Run | undefined) {
    if (!run || FINISHED.includes(run.state)) return
    apply(await canvasApi.cancel(run.taskId))
  }

  return {
    nodes, edges, revision, loaded, saving, conflict, error, models, threshold, pendingConfirm, busy,
    load, save, byId, incoming, selectedImage, generateImage, importImages, generateAudio, generateVideo, planVideo,
    cutAndRedo, redoSegment, restore, render, renderPlan, cancel, activeRun, poll,
  }
}
