<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { apiFetch, authMessage } from '@/shared/api/client'

type VisualAsset = { id: string; assetType: string; name: string; description: string; version: number; createdAt: string }
type ReferenceLink = { id: string; assetId: string; referenceAssetId: string; createdAt: string }

const assets = ref<VisualAsset[]>([]), selected = ref<VisualAsset | null>(null), references = ref<ReferenceLink[]>([])
const filterType = ref(''), formType = ref('character'), formName = ref(''), formDescription = ref('')
const versionDescription = ref(''), referenceAssetId = ref('')
const error = ref(''), notice = ref(''), loading = ref(false), busy = ref(false), creating = ref(false)
let controller = new AbortController(), generation = 0
function message(e: unknown) { return e instanceof Error ? e.message : String(e) }
function stop() { controller.abort(); generation++ }
async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await apiFetch(path, { ...init, signal: controller.signal })
  if (!response.ok) throw new Error(authMessage(response.status))
  return response.json() as Promise<T>
}
const candidates = computed(() => assets.value.filter(item => item.id !== selected.value?.id))
async function loadList(run: number) {
  const query = filterType.value.trim() ? `?asset_type=${encodeURIComponent(filterType.value.trim())}` : ''
  const rows = await request<VisualAsset[]>(`/api/v1/assets${query}`)
  if (run === generation) assets.value = rows
}
async function loadReferences(id: string, run: number) {
  const rows = await request<ReferenceLink[]>(`/api/v1/assets/${encodeURIComponent(id)}/references`)
  if (run === generation) references.value = rows
}
async function reload() {
  stop(); controller = new AbortController(); const run = generation
  loading.value = true; error.value = ''
  try { await loadList(run) }
  catch (e) { if (run === generation) error.value = `读取资产列表失败：${message(e)}` }
  finally { if (run === generation) loading.value = false }
}
async function pickAsset(id: string) {
  stop(); controller = new AbortController(); const run = generation
  selected.value = assets.value.find(item => item.id === id) || null
  references.value = []; versionDescription.value = ''; referenceAssetId.value = ''; error.value = ''; notice.value = ''; busy.value = false
  if (!id) return
  loading.value = true
  try { await loadReferences(id, run) }
  catch (e) { if (run === generation) error.value = `读取参考图关联失败：${message(e)}` }
  finally { if (run === generation) loading.value = false }
}
async function createAsset() {
  if (busy.value) return
  if (!formType.value.trim() || !formName.value.trim()) { error.value = '类型与名称不能为空'; return }
  busy.value = true; error.value = ''; const run = generation
  try {
    const created = await request<VisualAsset>('/api/v1/assets', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ assetType: formType.value.trim(), name: formName.value.trim(), description: formDescription.value }),
    })
    if (run !== generation) return
    formName.value = ''; formDescription.value = ''; creating.value = false; selected.value = created; references.value = []; notice.value = '资产已创建。'
    await loadList(run)
  } catch (e) { if (run === generation) error.value = `创建资产失败：${message(e)}` }
  finally { if (run === generation) busy.value = false }
}
async function createVersion() {
  if (busy.value || !selected.value) return
  busy.value = true; error.value = ''; const run = generation
  try {
    const asset = await request<VisualAsset>(`/api/v1/assets/${encodeURIComponent(selected.value.id)}/versions`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ description: versionDescription.value }),
    })
    if (run !== generation) return
    versionDescription.value = ''; selected.value = asset; notice.value = '新版本已创建。'
    await loadList(run)
  } catch (e) { if (run === generation) error.value = `创建版本失败：${message(e)}` }
  finally { if (run === generation) busy.value = false }
}
async function addReference() {
  if (busy.value || !selected.value || !referenceAssetId.value) return
  busy.value = true; error.value = ''; const run = generation
  try {
    await request<ReferenceLink>(`/api/v1/assets/${encodeURIComponent(selected.value.id)}/references`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ referenceAssetId: referenceAssetId.value }),
    })
    if (run !== generation) return
    referenceAssetId.value = ''; notice.value = '关联已添加。'
    await loadReferences(selected.value.id, run)
  } catch (e) { if (run === generation) error.value = `关联参考图失败：${message(e)}` }
  finally { if (run === generation) busy.value = false }
}
onMounted(() => { reload() })
onBeforeUnmount(stop)
</script>
<template>
<main class="bento-grid">
<section class="bento-card bento-card--lg panel"><div><p class="eyebrow">素材制作</p><h1 class="bento-card__title">视觉资产</h1><p class="bento-card__meta">这里是跨项目共享的全局资产库；修改会影响该资产的所有使用场景。</p></div><p v-if="loading" role="status">正在读取资产…</p><p v-if="error" role="alert">{{ error }}</p><p v-if="notice" role="status">{{ notice }}</p><div class="actions"><button @click="creating = !creating">{{ creating ? '收起创建' : '＋ 创建资产' }}</button><button class="quiet" :disabled="busy" @click="reload">刷新列表</button></div></section>
<section class="bento-card bento-card--lg panel"><h2 class="bento-card__title">资产目录</h2><label for="asset-type-filter">类型筛选</label><div class="actions"><input id="asset-type-filter" v-model="filterType" :disabled="busy" placeholder="character / scene / prop" @keyup.enter="reload"><button class="quiet" :disabled="busy" @click="reload">筛选</button></div><p v-if="!assets.length && !loading" class="bento-card__meta">当前列表没有资产。可创建资产或清除筛选后重试。</p><article v-for="item in assets" :key="item.id" class="row"><div><strong>{{ item.name }}</strong><p class="bento-card__meta">{{ item.assetType }} · 版本 {{ item.version }}</p></div><button class="quiet" :disabled="busy" @click="pickAsset(item.id)">{{ selected?.id === item.id ? '已选择' : '查看详情' }}</button></article></section>
<section v-if="creating" class="bento-card bento-card--lg panel"><h2 class="bento-card__title">创建全局资产</h2><label>类型<input v-model="formType" :disabled="busy" placeholder="character / scene / prop"></label><label>名称<input v-model="formName" :disabled="busy"></label><label>描述<textarea v-model="formDescription" rows="3" :disabled="busy" /></label><div><button :disabled="busy || !formType.trim() || !formName.trim()" @click="createAsset">{{ busy ? '创建中…' : '创建资产' }}</button></div></section>
<section v-if="selected" class="bento-card bento-card--lg panel"><div><p class="eyebrow">已选择 · {{ selected.assetType }}</p><h2 class="bento-card__title">{{ selected.name }}</h2><p>{{ selected.description || '暂无描述' }}</p><p class="bento-card__meta">版本 {{ selected.version }} · {{ selected.createdAt }}</p></div><details><summary>资产标识</summary><p>{{ selected.id }}</p></details><details><summary>创建新版本</summary><label>新版本描述<textarea v-model="versionDescription" rows="3" :disabled="busy" /></label><button :disabled="busy" @click="createVersion">{{ busy ? '保存中…' : '创建新版本' }}</button></details><details><summary>关联参考资产（{{ references.length }}）</summary><p v-if="!references.length" class="bento-card__meta">暂无关联。</p><article v-for="item in references" :key="item.id" class="row"><span>{{ assets.find(a => a.id === item.referenceAssetId)?.name || '未在当前筛选中显示的资产' }}</span><details><summary>关联标识</summary><p>{{ item.referenceAssetId }}</p></details></article><label>选择资产<select aria-label="选择资产" v-model="referenceAssetId" :disabled="busy"><option value="">请选择资产</option><option v-for="item in candidates" :key="item.id" :value="item.id">{{ item.name }} · {{ item.assetType }}</option></select></label><p v-if="!candidates.length" class="bento-card__meta">当前列表没有其他可选资产，清除筛选可查看更多。</p><button :disabled="busy || !referenceAssetId" @click="addReference">添加关联</button></details></section><section v-else class="bento-card bento-card--lg panel"><h2 class="bento-card__title">资产详情</h2><p class="bento-card__meta">从目录选择资产，查看描述、版本并管理关联。</p></section>
</main>
</template>
<style scoped>
@import '@/shared/styles/tokens.css'; @import '@/shared/styles/bento.css';
.panel { gap:var(--space-4); } label { display:grid; gap:var(--space-2); } input,select,textarea { display:block; width:100%; box-sizing:border-box; font:inherit; } .actions,.row { display:flex; gap:var(--space-3); align-items:center; flex-wrap:wrap; }.actions input { flex:1; min-width:10rem; }.row { justify-content:space-between; border-top:1px solid var(--color-border); padding-block:var(--space-3); overflow-wrap:anywhere; }.row p { margin:0; } details { overflow-wrap:anywhere; } summary { cursor:pointer; } details>label,details>button { margin-top:var(--space-3); }
</style>
