<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { apiFetch, authMessage } from '@/shared/api/client'

type Storyboard = { id: string; shot_id: string; image_ref: string | null; prompt: string; version: number; created_at: string }
type Shot = { id: string; scene_id: string; shot_number: number; shot_type: string; camera: string; action: string; duration_ms: number; created_at: string; storyboards: Storyboard[] }
type Dialogue = { id: string; scene_id: string; character_id: string; line: string; order_index: number; created_at: string }
type Scene = { id: string; episode_id: string; scene_number: number; title: string; content: string; version: number; created_at: string; dialogues: Dialogue[]; shots: Shot[] }
type Episode = { id: string; script_id: string; episode_number: number; title: string; version: number; created_at: string; scenes: Scene[] }
type Script = { id: string; project_id: string; novel_id: string; title: string; version: number; created_at: string; episodes: Episode[] }
type ScriptRow = { id: string; project_id: string; novel_id: string; title: string; version: number; created_at: string }

const route = useRoute(), projectId = computed(() => typeof route.query.projectId === 'string' ? route.query.projectId : '')
const scripts = ref<ScriptRow[]>([]), scriptId = ref(''), detail = ref<Script | null>(null)
const error = ref(''), loading = ref(false)
let controller = new AbortController(), generation = 0
function message(e: unknown) { return e instanceof Error ? e.message : String(e) }
function stop() { controller.abort(); generation++ }
async function request<T>(path: string): Promise<T> {
  const response = await apiFetch(path, { signal: controller.signal })
  if (!response.ok) throw new Error(authMessage(response.status))
  return response.json() as Promise<T>
}
function total(list: Episode[]) { return list.reduce((sum, episode) => sum + episode.scenes.length, 0) }
async function pickScript(id: string) {
  stop(); controller = new AbortController(); const run = generation
  scriptId.value = id; detail.value = null; error.value = ''
  if (!id) return
  loading.value = true
  try {
    const row = await request<Script>(`/api/v1/projects/${encodeURIComponent(projectId.value)}/script-authoring/scripts/${encodeURIComponent(id)}/export`)
    if (run === generation) detail.value = row
  } catch (e) { if (run === generation) error.value = `读取剧本分镜失败：${message(e)}` }
  finally { if (run === generation) loading.value = false }
}
watch(projectId, async id => {
  stop(); controller = new AbortController(); const run = generation
  scripts.value = []; scriptId.value = ''; detail.value = null
  error.value = ''; loading.value = false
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
      <div><p class="eyebrow">分镜制作</p><h1 class="bento-card__title">分镜与镜头卡</h1><p class="bento-card__meta">选择剧本，按分集、场景查看镜头与已有分镜。</p></div>
      <p v-if="!projectId" role="alert">请先<router-link to="/projects">选择项目</router-link>。</p>
      <template v-else>
        <p v-if="loading">正在读取剧本分镜…</p>
        <p v-if="error" role="alert">{{ error }}</p>
        <label for="script">剧本</label>
        <select id="script" :value="scriptId" @change="pickScript(($event.target as HTMLSelectElement).value)">
          <option value="">请选择剧本</option>
          <option v-for="item in scripts" :key="item.id" :value="item.id">{{ item.title }} · 版本 {{ item.version }}</option>
        </select>
        <p v-if="!scripts.length && !loading" class="bento-card__meta">本项目暂无剧本。<router-link :to="{name:'novel-workbench',query:{projectId,tab:'script'}}">前往剧本与分集 →</router-link></p>
      </template>
    </section>
    <section v-if="projectId && detail" class="bento-card bento-card--lg">
      <h2 class="bento-card__title">{{ detail.title }}</h2>
      <p class="bento-card__meta">版本 {{ detail.version }} · {{ detail.episodes.length }} 集 · {{ total(detail.episodes) }} 场</p>
      <p v-if="!detail.episodes.length" class="bento-card__meta">该剧本暂无分集。</p>
      <details v-for="episode in detail.episodes" :key="episode.id" class="episode">
        <summary>第 {{ episode.episode_number }} 集 · {{ episode.title }}（{{ episode.scenes.length }} 场）</summary>
        <details v-for="scene in episode.scenes" :key="scene.id" class="scene">
          <summary>第 {{ scene.scene_number }} 场 · {{ scene.title }}（{{ scene.shots.length }} 个镜头）</summary>
          <p class="bento-card__body">{{ scene.content }}</p>
          <p v-if="!scene.shots.length" class="bento-card__meta">该场暂无镜头卡。</p>
          <article v-for="shot in scene.shots" :key="shot.id" class="shot">
            <h3 class="bento-card__title">镜头 {{ shot.shot_number }} · {{ shot.shot_type }}</h3>
            <p class="bento-card__meta">机位 {{ shot.camera }} · 时长 {{ shot.duration_ms }} 毫秒 · {{ shot.action }}</p>
            <p v-if="!shot.storyboards.length" class="bento-card__meta">该镜头暂无分镜。</p>
            <div v-for="board in shot.storyboards" :key="board.id" class="storyboard">
              <p class="bento-card__meta">分镜版本 {{ board.version }}</p>
              <p class="bento-card__body">{{ board.prompt }}</p>
              <details v-if="board.image_ref"><summary>图片引用</summary><span class="mono">{{ board.image_ref }}</span></details>
              <p v-else class="bento-card__meta">暂无图片引用</p>
            </div>
          </article>
        </details>
      </details>
    </section>
  </main>
</template>
<style scoped>
@import '@/shared/styles/tokens.css';
@import '@/shared/styles/bento.css';
.bento-card--lg { gap:var(--space-4); }
select { display: block; width: 100%; box-sizing: border-box; font: inherit; }
.episode, .scene { border-top: 1px solid var(--color-border); padding-block: var(--space-2); overflow-wrap: anywhere; }
.scene { margin-inline-start: var(--space-2); }
.shot { border-top: 1px solid var(--color-border); padding-block: var(--space-2); margin-inline-start: var(--space-2); }
.storyboard { margin-inline-start: var(--space-2); }
.mono { font-family: var(--font-mono); overflow-wrap: anywhere; }
summary { cursor: pointer; }
</style>
