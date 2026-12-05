<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { apiFetch, authMessage } from '@/shared/api/client'
type Project = { id: string; name: string; createdAt: string }
const router = useRouter()
const projects = ref<Project[]>([])
const name = ref(''), search = ref(''), showCreate = ref(false)
const visibleProjects = computed(() => projects.value.filter(p=>p.name.toLowerCase().includes(search.value.trim().toLowerCase())))
const error = ref(''), createError = ref(''), creating = ref(false)
const nameInput = ref<HTMLInputElement | null>(null), dialog = ref<HTMLElement | null>(null)
let opener: HTMLElement | null = null
function openCreate() { opener = document.activeElement instanceof HTMLElement ? document.activeElement : null; showCreate.value = true; createError.value = ''; void nextTick(() => nameInput.value?.focus()) }
function closeCreate() { if (!creating.value) { showCreate.value = false; createError.value = ''; void nextTick(() => opener?.focus()) } }
function onKey(event: KeyboardEvent) {
  if (!showCreate.value) return
  if (event.key === 'Escape') { closeCreate(); return }
  if (event.key === 'Tab') {
    const items = Array.from(dialog.value?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled)') || []).filter(item => item.getClientRects().length > 0)
    const first = items[0], last = items[items.length - 1]
    if (!first || !last) { event.preventDefault(); dialog.value?.focus(); return }
    if (!dialog.value?.contains(document.activeElement)) { event.preventDefault(); first.focus(); return }
    if (first && last && event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
    else if (first && last && !event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
  }
}
const loading = ref(false)
let requestKey = ''
async function load() {
  loading.value = true; error.value = ''
  try {
    const response = await apiFetch('/api/v1/projects')
    if (!response.ok) throw new Error(authMessage(response.status))
    projects.value = await response.json()
  } catch (e) { error.value = String(e) } finally { loading.value = false }
}
async function create() {
  if (!name.value.trim() || creating.value) return
  creating.value = true; createError.value = ''; void nextTick(() => dialog.value?.focus())
  if (!requestKey) requestKey = crypto.randomUUID()
  try {
    const response = await apiFetch('/api/v1/projects', { method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': requestKey }, body: JSON.stringify({ name: name.value.trim() }) })
    if (!response.ok) throw new Error(authMessage(response.status))
    const project: Project = await response.json()
    name.value = ''; requestKey = ''; showCreate.value = false
    await router.push({ name: 'canvas', query: { projectId: project.id } })
  } catch (e) { createError.value = e instanceof Error ? e.message : String(e) } finally { creating.value = false; if (showCreate.value) void nextTick(() => nameInput.value?.focus()) }
}
function resetKey() { requestKey = '' }
onMounted(() => { void load(); window.addEventListener('keydown', onKey) })
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>
<template>
  <main class="project-home">
    <header class="project-heading"><div><p class="eyebrow">YOUR CREATIVE SPACE</p><h1>我的项目</h1><p class="muted">从一个故事开始，到一部作品完成。</p></div><button @click="openCreate">＋ 新建项目</button></header>
    <Teleport to="body"><div v-if="showCreate" class="modal-backdrop" @click.self="closeCreate"><section ref="dialog" class="create-dialog bento-card" tabindex="-1" :aria-busy="creating" role="dialog" aria-modal="true" aria-labelledby="create-title"><div class="dialog-heading"><div><p class="eyebrow">新建项目</p><h2 id="create-title">开始一个故事</h2></div><button type="button" class="quiet dialog-close" aria-label="关闭" :disabled="creating" @click="closeCreate">×</button></div><form @submit.prevent="create"><label for="project-name">项目名称</label><input id="project-name" ref="nameInput" v-model="name" required maxlength="100" :disabled="creating" @input="resetKey" placeholder="例如：山河无主"><p v-if="createError" role="alert">{{ createError }}</p><div class="dialog-actions"><button type="button" class="secondary" :disabled="creating" @click="closeCreate">取消</button><button type="submit" :disabled="creating || !name.trim()">{{ creating ? '正在创建…' : '创建并进入' }}</button></div></form></section></div></Teleport>
    <div class="project-toolbar"><p>{{ projects.length }} 个项目</p><label class="search-label" for="project-search">搜索项目<input id="project-search" v-model="search" type="search" placeholder="按名称查找"></label><button class="quiet" :disabled="loading" @click="load">刷新</button></div>
    <p v-if="error" role="alert">{{ error }}</p><p v-if="loading" role="status">正在读取项目…</p>
    <section v-if="!projects.length && !loading && !error" class="bento-card project-empty"><span class="empty-monogram" aria-hidden="true">序</span><h2>你的第一部作品，从这里开始</h2><p class="muted">建好项目后，在画布里导入剧本的图片提示词与分镜，出图、出视频、配音并合成成片。</p><button @click="openCreate">新建第一个项目</button></section>
    <div v-else-if="!visibleProjects.length && !loading && !error" class="bento-card project-empty"><h2>没有找到匹配的项目</h2><p class="muted">试试其他项目名称。</p><button class="secondary" @click="search=''">清除搜索</button></div>
    <div class="project-cards"><article v-for="(project,index) in visibleProjects" :key="project.id" class="bento-card project-card"><router-link :to="{name:'canvas',query:{projectId:project.id}}" class="project-cover" :aria-label="'打开项目 '+project.name"><span class="cover-index">{{ String(index+1).padStart(2,'0') }}</span><span class="cover-title">{{ project.name.slice(0,8) }}</span><span class="cover-caption">SHORT DRAMA PROJECT</span></router-link><div class="project-card-info"><router-link :to="{name:'canvas',query:{projectId:project.id}}"><h2>{{ project.name }}</h2></router-link><p class="muted">创建于 {{ new Date(project.createdAt).toLocaleDateString('zh-CN') }}</p><div class="card-actions"><router-link :to="{name:'canvas',query:{projectId:project.id}}">进入画布 →</router-link><router-link :to="{name:'cost-audit',query:{projectId:project.id}}">成本</router-link></div></div></article></div>
  </main>
</template>
<style scoped>
.project-home { max-width: var(--content-max-width); margin: 0 auto; padding: var(--space-8); }
.project-heading { display: flex; justify-content: space-between; align-items: center; gap: var(--space-4); margin-bottom: var(--space-8); }
.project-heading h1 { margin: var(--space-2) 0; font-size: var(--font-size-500); }
.project-heading p { margin: 0; }
.project-toolbar { display: flex; align-items: center; gap: var(--space-4); margin-bottom: var(--space-6); }
.project-toolbar>p { margin-right: auto; white-space: nowrap; }
.search-label { display: flex; gap: var(--space-3); align-items: center; font-size: var(--font-size-100); color: var(--color-text-muted); }
.project-cards { display: grid; grid-template-columns: repeat(auto-fill,minmax(min(100%,17rem),1fr)); gap: var(--space-6); }
.project-card { padding: 0; overflow: hidden; border-radius: var(--radius-lg); gap: 0; }
.project-cover { min-height: 12rem; display: flex; flex-direction: column; align-items: flex-start; justify-content: space-between; padding: var(--space-6); background: var(--color-surface-raised); border-bottom: 1px solid var(--color-border); }
.cover-index,.cover-caption { font-family: var(--font-mono); font-size: var(--font-size-100); color: var(--color-text-subtle); letter-spacing: .08em; }
.cover-title { font-family: var(--font-longform); font-size: var(--font-size-500); letter-spacing: .08em; }
.project-card-info { padding: var(--space-6); }
.project-card-info h2 { margin: 0 0 var(--space-2); }
.project-card-info p { font-size: var(--font-size-100); }
.card-actions { display: flex; gap: var(--space-4); font-size: var(--font-size-100); border-top: 1px solid var(--color-border); padding-top: var(--space-4); margin-top: var(--space-4); }
.card-actions a:first-child { margin-right: auto; color: var(--color-accent); }
.new-project { border-radius: var(--radius-lg); margin-bottom: var(--space-6); }
.new-project form { display: flex; gap: var(--space-3); flex-wrap: wrap; align-items: center; }
.project-empty { border-radius: var(--radius-lg); min-height: 18rem; align-items: center; justify-content: center; text-align: center; }
.empty-monogram { font-family: var(--font-longform); font-size: var(--font-size-500); color: var(--color-accent); }
@media(max-width:45rem) { .project-home { padding: var(--space-4); } .project-heading { align-items: flex-start; flex-wrap: wrap; } .project-toolbar { flex-wrap: wrap; gap: var(--space-2); } .search-label { flex-wrap: wrap; } }
</style>

<style>
.modal-backdrop { position: fixed; inset: 0; z-index: 100; display: grid; place-items: center; padding: var(--space-4); background: var(--color-overlay); }
.create-dialog { width: min(100%, 40rem); max-height: calc(100dvh - 2rem); overflow-y: auto; padding: var(--space-6); border-radius: var(--radius-lg); box-shadow: var(--shadow-dialog); }
.dialog-heading { display: flex; justify-content: space-between; align-items: start; gap: var(--space-4); } .dialog-heading h2 { margin: var(--space-1) 0 var(--space-4); } .dialog-heading p { margin: 0; }
.dialog-close { font-size: var(--font-size-400); line-height: 1; } .create-dialog form { display: grid; gap: var(--space-3); } .dialog-actions { display: flex; justify-content: flex-end; gap: var(--space-3); margin-top: var(--space-4); }
</style>
