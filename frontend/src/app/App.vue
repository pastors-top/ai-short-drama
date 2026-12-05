<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { apiFetch, currentUser, signOut } from '@/shared/api/client'
const route = useRoute(), router = useRouter()
const selected = ref(sessionStorage.getItem('workspace.project') || ''), projectName = ref(''), menuOpen = ref(false)
const projectId = computed(() => typeof route.query.projectId === 'string' ? route.query.projectId : selected.value)
const groups = [
 {label:'制作',items:[['canvas','画布工作台'],['cost-audit','成本与审计']]},
]
const title = computed(() => groups.flatMap(g=>g.items).find(([name])=>name===route.name)?.[1] || ({'project-list':'我的项目','workers':'工作节点与出图平台','settings':'设置与密码','accounts':'账号管理','tokens':'令牌管理'} as Record<string,string>)[String(route.name)] || '创作工作台')
const projectPage = computed(() => groups.some(g=>g.items.some(([name])=>name===route.name)))
watch(() => route.query.projectId, value => { if (typeof value === 'string' && value) { selected.value=value; sessionStorage.setItem('workspace.project',value) } }, {immediate:true})
watch(projectId, async id => {
  projectName.value=''; if (!id) return
  try { const r=await apiFetch('/api/v1/projects'); if(r.ok) { const projects: {id:string;name:string}[]=await r.json(); if(id===projectId.value) projectName.value=projects.find(p=>p.id===id)?.name || '' } } catch { /* The active page displays request errors. */ }
},{immediate:true})
watch(() => route.fullPath, () => { menuOpen.value=false; if (route.name === 'login' && !sessionStorage.getItem('workspace.project')) selected.value='' })
function closeMenu() { menuOpen.value = false; void nextTick(() => document.querySelector<HTMLButtonElement>('.mobile-menu')?.focus()) }
function closeOnEscape(event: KeyboardEvent) {
  if (!menuOpen.value || !window.matchMedia('(max-width: 45rem)').matches) return
  if (event.key === 'Escape') { closeMenu(); return }
  if (event.key === 'Tab') {
    const links = Array.from(document.querySelectorAll<HTMLElement>('.studio-sidebar a[href], .studio-sidebar button:not(:disabled), .studio-sidebar summary')).filter(item => item.getClientRects().length > 0)
    if (!links.length) return
    const first = links[0]!, last = links[links.length - 1]!
    if (!document.querySelector('.studio-sidebar')?.contains(document.activeElement)) { event.preventDefault(); first.focus(); return }
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
  }
}
watch(menuOpen, open => { if (open) void nextTick(() => { if (menuOpen.value && window.matchMedia('(max-width: 45rem)').matches) document.querySelector<HTMLElement>('.studio-sidebar a[href]')?.focus() }) })
function closeDesktopMenu() { if (!window.matchMedia('(max-width: 45rem)').matches) menuOpen.value = false }
onMounted(() => { window.addEventListener('keydown', closeOnEscape); window.addEventListener('resize', closeDesktopMenu) })
onBeforeUnmount(() => { window.removeEventListener('keydown', closeOnEscape); window.removeEventListener('resize', closeDesktopMenu) })
const logoutBusy = ref(false), logoutError = ref('')
async function logout() {
  if (logoutBusy.value) return
  logoutBusy.value = true; logoutError.value = ''
  try { await signOut(); selected.value = ''; await router.push('/login') }
  catch (e) { logoutError.value = e instanceof Error ? e.message : '退出失败，请重试。' }
  finally { logoutBusy.value = false }
}
</script>
<template>
  <router-view v-if="route.name === 'login'" />
  <div v-else class="studio-shell" :class="{'menu-open':menuOpen}">
    <button v-if="menuOpen" class="sidebar-backdrop" aria-label="关闭导航" tabindex="-1" @click="closeMenu"></button>
    <aside id="studio-navigation" class="studio-sidebar">
      <router-link to="/projects" class="studio-brand"><span class="brand-mark" aria-hidden="true">剧</span><span>短剧工坊<small>LOCAL STUDIO</small></span></router-link>
      <nav aria-label="工作台导航" class="studio-nav"><router-link to="/projects">我的项目</router-link><router-link to="/workers">工作节点与出图平台</router-link></nav>
      <template v-if="projectPage && projectId"><div class="sidebar-project"><span class="eyebrow">当前项目</span><strong>{{ projectName || '项目工作台' }}</strong></div>
      <nav aria-label="项目导航" class="studio-nav"><section v-for="group in groups" :key="group.label"><p class="nav-group-label">{{ group.label }}</p><router-link v-for="([name,label]) in group.items" :key="name" :to="{name,query:{projectId}}">{{ label }}</router-link></section></nav></template>
      <div class="sidebar-bottom"><details class="sidebar-account"><summary>{{ currentUser?.displayName }} · 账号设置</summary><router-link v-if="currentUser?.role === 'ADMIN'" to="/accounts">账号管理</router-link><router-link to="/tokens">令牌管理</router-link><router-link to="/settings">设置与密码</router-link><button class="quiet" :disabled="logoutBusy" @click="logout">{{ logoutBusy ? '正在退出…' : '退出登录' }}</button><p v-if="logoutError" role="alert">{{ logoutError }}</p></details></div>
    </aside>
    <div class="studio-body">
      <header class="studio-topbar"><button class="mobile-menu quiet" aria-controls="studio-navigation" :aria-expanded="menuOpen" @click="menuOpen=!menuOpen">☰ 导航</button><div class="breadcrumb"><router-link to="/projects">项目</router-link><span>/</span><span v-if="projectPage && projectName">{{ projectName }} / </span><strong>{{ title }}</strong></div><span class="mode-badge">LOCAL ONLY</span></header>
      <div class="studio-content"><div class="studio-main"><router-view /></div></div>
    </div>
  </div>
</template>

<style scoped>
.sidebar-account{width:100%;font-size:13px}.sidebar-account summary{cursor:pointer;padding:8px 0;color:#46576c}.sidebar-account a,.sidebar-account button{display:block;margin:10px 0}.sidebar-account summary:focus-visible{outline:2px solid #3c83e8;outline-offset:4px}
</style>
