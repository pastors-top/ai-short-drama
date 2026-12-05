<script setup lang="ts">
import { computed } from 'vue'
import { Handle, Position } from '@vue-flow/core'
import { activeRun, STATE_LABEL, type NodeData, type Run } from '../model'

const props = defineProps<{ id: string; data: NodeData; selected?: boolean }>()

const KIND_LABEL = { image: '图片', video: '镜头', audio: '配音', render: '成片' } as const

const runs = computed<Run[]>(() => props.data.kind === 'video'
  ? props.data.segments.flatMap(s => [s.extract, s.run].filter((r): r is Run => !!r))
  : props.data.runs)
const status = computed(() => {
  const d = props.data
  const running = activeRun(runs.value)
  if (running) return { tone: 'busy', text: STATE_LABEL[running.state] ?? running.state }
  if (d.kind === 'video') {
    if (!d.segments.length) return { tone: 'idle', text: '未分段' }
    const done = d.segments.filter(s => s.asset).length
    if (d.segments.some(s => s.run?.state === 'FAILED' || s.extract?.state === 'FAILED') && done < d.segments.length) return { tone: 'error', text: '有片段失败' }
    return { tone: done === d.segments.length ? 'done' : 'idle', text: `片段 ${done}/${d.segments.length}` }
  }
  const last = runs.value[runs.value.length - 1]
  if (last?.state === 'FAILED') return { tone: 'error', text: '失败' }
  if (d.kind === 'image' && d.note && !d.prompt) return { tone: 'warn', text: '缺提示词' }
  if (last?.state === 'SUCCEEDED') return { tone: 'done', text: '完成' }
  return { tone: 'idle', text: '未生成' }
})
const thumbnail = computed(() => {
  const d = props.data
  if (d.kind === 'image') return (d.assets.find(a => a.id === d.selectedAssetId) ?? d.assets[d.assets.length - 1])?.url
  if (d.kind === 'video') return d.segments[0]?.firstFrame?.url
  return undefined
})
const subtitle = computed(() => {
  const d = props.data
  if (d.kind === 'image') return [d.section, d.ratio, d.resolution, `${d.count} 张`].filter(Boolean).join(' · ')
  if (d.kind === 'video') return `${d.seconds} 秒 · ${d.width}×${d.height}`
  if (d.kind === 'audio') return d.text.slice(0, 24) || '未填台词'
  return `${d.width}×${d.height}`
})
</script>

<template>
  <div class="canvas-node" :class="[`kind-${data.kind}`, { selected }]">
    <template v-if="data.kind === 'image'">
      <Handle id="refs" type="target" :position="Position.Left" title="参考图" />
      <Handle type="source" :position="Position.Right" />
    </template>
    <template v-else-if="data.kind === 'video'">
      <Handle id="first" type="target" :position="Position.Left" style="top: 25%" title="首帧" />
      <Handle id="refs" type="target" :position="Position.Left" style="top: 50%" title="参考图" />
      <Handle id="last" type="target" :position="Position.Left" style="top: 75%" title="尾帧" />
      <Handle id="voice" type="target" :position="Position.Bottom" title="配音" />
      <Handle type="source" :position="Position.Right" />
    </template>
    <Handle v-else-if="data.kind === 'audio'" type="source" :position="Position.Top" />
    <Handle v-else id="clips" type="target" :position="Position.Left" title="镜头" />

    <header>
      <span class="kind">{{ KIND_LABEL[data.kind] }}</span>
      <span class="status" :class="status.tone">{{ status.text }}</span>
    </header>
    <strong class="title">{{ data.title || '未命名' }}</strong>
    <img v-if="thumbnail" :src="thumbnail" alt="" class="thumb" loading="lazy" draggable="false">
    <video v-else-if="data.kind === 'render' && data.asset" :src="data.asset.url" class="thumb" muted preload="metadata" />
    <p class="subtitle">{{ subtitle }}</p>
    <div v-if="data.kind === 'video' && data.segments.length" class="segments" aria-hidden="true">
      <span v-for="s in data.segments" :key="s.index" :class="{ done: !!s.asset, busy: !!activeRun([s.run, s.extract].filter((r): r is Run => !!r)), cut: s.outFrame !== undefined }" />
    </div>
    <div v-if="data.kind === 'video'" class="handle-labels" aria-hidden="true"><span style="top: 25%">首帧</span><span style="top: 50%">参考</span><span style="top: 75%">尾帧</span></div>
  </div>
</template>

<style scoped>
.canvas-node { width: 13rem; padding: var(--space-3); border-radius: var(--radius-md); background: var(--color-surface); border: 1px solid var(--color-border); box-shadow: var(--shadow-card); font-size: var(--font-size-100); position: relative; }
.canvas-node.selected { border-color: var(--color-accent); box-shadow: 0 0 0 2px var(--color-accent-soft); }
.kind-image { border-top: 3px solid oklch(0.68 0.12 200); }
.kind-video { border-top: 3px solid var(--color-accent); }
.kind-audio { border-top: 3px solid oklch(0.66 0.13 300); width: 11rem; }
.kind-render { border-top: 3px solid var(--color-success); }
header { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); margin-bottom: var(--space-1); }
.kind { color: var(--color-text-subtle); font-family: var(--font-mono); letter-spacing: .06em; }
.status { padding: 0 var(--space-2); border-radius: 999px; background: var(--color-surface-raised); color: var(--color-text-muted); white-space: nowrap; }
.status.busy { background: var(--color-accent-soft); color: var(--color-accent); }
.status.done { background: var(--color-success-soft); color: var(--color-success); }
.status.error { background: var(--color-danger-soft); color: var(--color-danger); }
.status.warn { background: var(--color-warning-soft); color: var(--color-text); }
.title { display: block; font-size: var(--font-size-200); line-height: var(--line-height-tight); overflow-wrap: anywhere; }
.thumb { display: block; width: 100%; max-height: 9rem; object-fit: contain; margin-top: var(--space-2); border-radius: var(--radius-sm); background: var(--color-surface-raised); }
.subtitle { margin: var(--space-2) 0 0; color: var(--color-text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.segments { display: flex; gap: 3px; margin-top: var(--space-2); }
.segments span { flex: 1; height: 4px; border-radius: 2px; background: var(--color-border-strong); }
.segments span.done { background: var(--color-success); }
.segments span.busy { background: var(--color-accent); }
.segments span.cut { outline: 1px dashed var(--color-warning); }
.handle-labels span { position: absolute; left: -2.6rem; transform: translateY(-50%); color: var(--color-text-subtle); font-size: 10px; pointer-events: none; }
</style>
