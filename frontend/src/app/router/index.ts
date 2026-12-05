import { createRouter, createWebHashHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'
import { currentUser, ensureSession } from '@/shared/api/client'
import Accounts from '@/features/identity/pages/accounts.vue'
import Tokens from '@/features/identity/pages/tokens.vue'
import Login from '@/features/identity/pages/login.vue'
import Settings from '@/features/identity/pages/settings.vue'
import ProjectList from '@/features/projects/pages/project-list.vue'
import CanvasWorkbench from '@/features/canvas/pages/canvas-workbench.vue'
import Workers from '@/features/canvas/pages/workers.vue'
import CostAudit from '@/features/ops/pages/cost-audit.vue'

const routes: RouteRecordRaw[] = [
  { path: '/', redirect: '/login' },
  { path: '/login', name: 'login', component: Login },
  { path: '/projects', name: 'project-list', component: ProjectList },
  { path: '/canvas', name: 'canvas', component: CanvasWorkbench },
  { path: '/workers', name: 'workers', component: Workers },
  { path: '/cost-audit', name: 'cost-audit', component: CostAudit },
  { path: '/settings', name: 'settings', component: Settings },
  { path: '/accounts', name: 'accounts', component: Accounts },
  { path: '/tokens', name: 'tokens', component: Tokens },
  { path: '/:legacy(.*)*', redirect: '/projects' },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
})

const projectRoutes = new Set(['canvas', 'cost-audit'])
router.beforeEach(async to => {
  if (to.name !== 'login') {
    try { if (!await ensureSession()) return { name: 'login', query: { redirect: to.fullPath } } }
    catch { return { name: 'login', query: { unavailable: '1', redirect: to.fullPath } } }
    if (to.name === 'accounts' && currentUser.value?.role !== 'ADMIN') return { name: 'project-list' }
  }
  if (projectRoutes.has(String(to.name)) && !to.query.projectId) {
    const selected = sessionStorage.getItem('workspace.project')
    return selected ? { path: to.path, query: { ...to.query, projectId: selected } } : { name: 'project-list' }
  }
})

export default router
