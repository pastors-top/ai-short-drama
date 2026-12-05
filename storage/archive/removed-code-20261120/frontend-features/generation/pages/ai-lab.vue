<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { apiFetch, authMessage } from '@/shared/api/client'
type Task = { id: string; projectId: string; type: string; state: string; attempt: number; result: unknown; error: unknown }
const id = ref(''), task = ref<Task | null>(null), busy = ref(false), error = ref('')
const labels: Record<string,string> = { CREATED:'已创建', VALIDATING:'校验中', PROVISIONING:'准备中', QUEUED:'排队中', RUNNING:'运行中', UPLOADING:'上传结果中', RETRY_WAIT:'等待重试', SUCCEEDED:'已完成', FAILED:'失败', CANCEL_REQUESTED:'取消中', CANCELLED:'已取消' }
watch(id, () => { task.value = null; error.value = '' })
const valid = computed(() => /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id.value.trim()))
async function query(cancel = false) {
  if (busy.value || (!cancel && !valid.value)) return
  const taskId = cancel ? task.value?.id : id.value.trim(); if (!taskId) return
  busy.value = true; error.value = ''; if (!cancel) task.value = null
  try { const r = await apiFetch(`/api/v1/slice/tasks/${encodeURIComponent(taskId)}${cancel ? '/cancel' : ''}`, {method: cancel ? 'POST' : 'GET'}); if (!r.ok) throw new Error(authMessage(r.status)); task.value = await r.json() }
  catch (e) { error.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false }
}
</script>
<template>
<main class="bento-grid"><section class="bento-card bento-card--lg"><h1 class="bento-card__title">任务查询</h1>
<form @submit.prevent="query()"><label for="task-id">任务 ID</label><input id="task-id" v-model="id" :disabled="busy" required placeholder="输入任务 UUID" aria-describedby="task-help"><small id="task-help" class="muted">输入完整任务 ID，例如 8-4-4-4-12 位格式。</small><p v-if="id.trim() && !valid" role="alert">任务 ID 格式不正确。</p><button :disabled="busy || !valid">查询任务</button></form>
<p v-if="busy" role="status">正在请求…</p><p v-if="error" role="alert">{{ error }}</p><p v-if="!task && !busy && !error">输入任务 ID 查看状态、结果或取消任务。</p>
<article v-if="task"><h2>{{ task.type }} <span class="state-pill" :data-state="task.state">{{ labels[task.state] || task.state }}</span></h2><p>任务 {{ task.id }} · 第 {{ task.attempt }} 次尝试</p><router-link :to="{name:'novel-workbench',query:{projectId:task.projectId}}">打开所属项目</router-link>
<p v-if="task.error" role="alert">{{ task.error }}</p><pre v-if="task.result">{{ JSON.stringify(task.result, null, 2) }}</pre>
<button v-if="['QUEUED','RUNNING'].includes(task.state)" :disabled="busy" @click="query(true)">取消任务</button><p v-if="task.state === 'CANCEL_REQUESTED'" role="status">已请求取消，当前推理结束后生效。</p><p v-if="task.state === 'CANCELLED'" role="status">任务已取消。</p></article>
</section></main>
</template>
<style scoped>pre { white-space: pre-wrap; overflow-wrap: anywhere; } input { max-width: 100%; box-sizing: border-box; }</style>
