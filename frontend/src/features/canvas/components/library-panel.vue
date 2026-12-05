<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { canvasApi, type Drama, type Keyframe, type PromptEntry, type Shot, type Voice } from '../api'

defineProps<{ existingSections: Set<string>; existingShots: Set<string> }>()
const emit = defineEmits<{
  images: [entries: PromptEntry[]]
  shots: [shots: Shot[], keyframes: Keyframe[], requirements: string, voices: Voice[]]
  voice: [voice: Voice]
}>()

const dramas = ref<Drama[]>([]), drama = ref(''), error = ref(''), loading = ref(false)
const entries = ref<PromptEntry[]>([]), keyframes = ref<Keyframe[]>([]), shots = ref<Shot[]>([]), voices = ref<Voice[]>([])
const requirements = ref('')
const tab = ref<'prompts' | 'shots' | 'voices'>('prompts')
const picked = ref<Set<string>>(new Set())
const current = computed(() => dramas.value.find(d => d.name === drama.value))
const groups = computed(() => {
  const map = new Map<string, PromptEntry[]>()
  for (const e of entries.value) map.set(e.group, [...(map.get(e.group) ?? []), e])
  return [...map]
})
const segments = computed(() => {
  const map = new Map<string, Shot[]>()
  for (const s of shots.value) map.set(s.segment, [...(map.get(s.segment) ?? []), s])
  return [...map]
})

onMounted(async () => {
  try {
    dramas.value = await canvasApi.library()
    drama.value = sessionStorage.getItem('canvas.drama') || dramas.value[0]?.name || ''
  } catch (e) { error.value = e instanceof Error ? e.message : String(e) }
})
watch(drama, async name => {
  if (!name) return
  sessionStorage.setItem('canvas.drama', name)
  loading.value = true; error.value = ''; picked.value = new Set()
  try {
    const files = current.value?.files ?? []
    const promptFile = files.find(f => f.kind === 'PROMPTS'), scriptFile = files.find(f => f.kind === 'SCRIPT')
    const [p, s, v] = await Promise.all([
      promptFile ? canvasApi.prompts(promptFile.path) : Promise.resolve({ entries: [], keyframes: [] }),
      scriptFile ? canvasApi.shots(scriptFile.path) : Promise.resolve({ shots: [], requirements: '' }),
      canvasApi.voices(name),
    ])
    entries.value = p.entries; keyframes.value = p.keyframes; shots.value = s.shots; voices.value = v
    requirements.value = s.requirements ?? ''
  } catch (e) { error.value = e instanceof Error ? e.message : String(e) } finally { loading.value = false }
})

function toggle(key: string) {
  const next = new Set(picked.value)
  if (!next.delete(key)) next.add(key)
  picked.value = next
}
function addPicked() {
  if (tab.value === 'prompts') emit('images', entries.value.filter(e => picked.value.has('p' + e.section)))
  else emit('shots', shots.value.filter(s => picked.value.has('s' + s.shot)), keyframes.value, requirements.value, voices.value)
  picked.value = new Set()
}
</script>

<template>
  <section class="library" aria-label="剧本素材">
    <label>剧目<select v-model="drama"><option v-for="d in dramas" :key="d.name">{{ d.name }}</option></select></label>
    <div class="tabs" role="tablist">
      <button role="tab" :aria-selected="tab === 'prompts'" @click="tab = 'prompts'; picked = new Set()">图片提示词 {{ entries.length }}</button>
      <button role="tab" :aria-selected="tab === 'shots'" @click="tab = 'shots'; picked = new Set()">分镜 {{ shots.length }}</button>
      <button role="tab" :aria-selected="tab === 'voices'" @click="tab = 'voices'">音色 {{ voices.length }}</button>
    </div>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="loading" role="status">正在读取…</p>

    <div v-if="tab === 'prompts'" class="list">
      <details v-for="[group, items] in groups" :key="group" open>
        <summary>{{ group }}</summary>
        <label v-for="e in items" :key="e.section" class="item" :class="{ warn: e.status !== 'READY', exists: existingSections.has(e.section) }" :title="e.note ?? e.prompt ?? ''">
          <input type="checkbox" :checked="picked.has('p' + e.section)" @change="toggle('p' + e.section)">
          <span><strong>{{ e.section }}</strong> {{ e.title }}<small v-if="existingSections.has(e.section)">已在画布</small><small v-if="e.status !== 'READY'">需要补全提示词</small></span>
        </label>
      </details>
    </div>

    <div v-else-if="tab === 'shots'" class="list">
      <details v-for="[segment, items] in segments" :key="segment" open>
        <summary>{{ segment }}</summary>
        <label v-for="s in items" :key="s.shot" class="item" :class="{ exists: existingShots.has(s.shot) }" :title="s.picture">
          <input type="checkbox" :checked="picked.has('s' + s.shot)" @change="toggle('s' + s.shot)">
          <span><strong>{{ s.shot }}</strong> {{ s.seconds }}" {{ s.camera }}<small>{{ s.picture }}</small></span>
        </label>
      </details>
    </div>

    <div v-else class="list">
      <div v-for="v in voices" :key="v.character" class="item voice">
        <span><strong>{{ v.character }}</strong><small>{{ v.style.split('\n').filter(Boolean).slice(0, 3).join(' ') }}</small></span>
        <button class="quiet" @click="emit('voice', v)">加配音节点</button>
      </div>
      <p v-if="!voices.length" class="muted">cast 目录里还没有写「音色」段的角色。</p>
    </div>

    <button v-if="tab !== 'voices'" :disabled="!picked.size" @click="addPicked">加入画布（{{ picked.size }}）</button>
  </section>
</template>

<style scoped>
.library { display: grid; grid-template-rows: auto auto auto 1fr auto; gap: var(--space-2); padding: var(--space-3); min-height: 0; font-size: var(--font-size-100); }
label { display: grid; gap: var(--space-1); color: var(--color-text-muted); }
.tabs { display: flex; gap: var(--space-1); }
.tabs button { flex: 1; padding: var(--space-1); background: var(--color-surface-raised); color: var(--color-text-muted); border: 1px solid var(--color-border); }
.tabs button[aria-selected="true"] { background: var(--color-accent-soft); color: var(--color-accent); border-color: var(--color-accent); }
.list { overflow-y: auto; min-height: 0; }
summary { cursor: pointer; padding: var(--space-1) 0; font-weight: var(--font-weight-semibold); color: var(--color-text); }
.item { display: flex; gap: var(--space-2); align-items: flex-start; padding: var(--space-1) var(--space-2); border-radius: var(--radius-sm); color: var(--color-text); cursor: pointer; }
.item:hover { background: var(--color-surface-raised); }
.item small { display: block; color: var(--color-text-subtle); overflow: hidden; text-overflow: ellipsis; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
.item.warn small { color: var(--color-warning); }
.item.exists { opacity: .6; }
.voice { justify-content: space-between; cursor: default; }
.error { color: var(--color-danger); }
.muted { color: var(--color-text-muted); }
</style>
