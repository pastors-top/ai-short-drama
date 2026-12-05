<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { apiFetch, authMessage } from '@/shared/api/client'
type Cost = { id: string; kind: string; amountCents: number; currency: string; taskRef: string; createdAt: string }
type Budget = { id: string; limitCents: number; currency: string; createdAt: string }
type Audit = { id: string; entityId: string; action: string; detail: string; createdAt: string }
const route = useRoute(), project = computed(() => typeof route.query.projectId === 'string' ? route.query.projectId : '')
const costs = ref<Cost[]>([]), budgets = ref<Budget[]>([]), logs = ref<Audit[]>([]), totals = ref<Record<string,number>>({}), busy = ref(false), error = ref('')
let generation = 0
async function load() {
  const run = ++generation; costs.value = []; budgets.value = []; logs.value = []; totals.value = {}; error.value = ''; busy.value = false
  if (!project.value) return
  busy.value = true; const id = project.value
  try {
    async function get<T>(path: string): Promise<T> { const r = await apiFetch(path); if (!r.ok) throw new Error(authMessage(r.status)); return r.json() }
    const q = `?projectId=${encodeURIComponent(id)}`
    const [c,b,t,a] = await Promise.all([get<Cost[]>('/api/v1/ops/cost-records'+q),get<Budget[]>('/api/v1/ops/budgets'+q),get<Record<string,number>>('/api/v1/ops/cost-records/reconcile'+q),get<Audit[]>('/api/v1/ops/audit-logs?entityType=project')])
    if (run !== generation) return
    costs.value = c; budgets.value = b; totals.value = t; logs.value = a.filter(item => item.entityId === id)
  } catch (e) { if (run === generation) error.value = e instanceof Error ? e.message : String(e) }
  finally { if (run === generation) busy.value = false }
}
watch(project, load, {immediate:true})
</script>
<template>
<main class="bento-grid"><section class="bento-card bento-card--lg"><h1 class="bento-card__title">成本与审计</h1>
<p v-if="!project">请先选择项目。</p><template v-else><button :disabled="busy" @click="load">刷新记录</button><p v-if="busy" role="status">正在加载…</p><p v-if="error" role="alert">{{ error }}</p>
<p>以下为已记账数据；没有记录不代表实际资源成本为零，预算尚不自动拦截任务。</p>
<h2>成本汇总（分）</h2><p v-for="(amount,kind) in totals" :key="kind">{{ kind }}：{{ amount }}</p>
<h2>成本记录</h2><p v-if="!costs.length && !busy">暂无成本记录。</p><article v-for="item in costs" :key="item.id"><p>{{ item.kind }} · {{ item.amountCents }} 分 {{ item.currency }} · {{ item.createdAt }} · {{ item.taskRef }}</p></article>
<h2>预算记录</h2><p v-if="!budgets.length && !busy">暂无预算记录。</p><p v-for="item in budgets" :key="item.id">{{ item.limitCents }} 分 {{ item.currency }} · {{ item.createdAt }}</p>
<h2>项目审计</h2><p v-if="!logs.length && !busy">暂无项目审计记录。</p><article v-for="item in logs" :key="item.id"><p>{{ item.action }} · {{ item.createdAt }}</p><pre>{{ item.detail }}</pre></article></template>
</section></main>
</template>
<style scoped>pre { white-space: pre-wrap; overflow-wrap: anywhere; } article { overflow-wrap: anywhere; }</style>
