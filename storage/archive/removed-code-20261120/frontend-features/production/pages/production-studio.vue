<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute } from 'vue-router'
import { apiFetch, authMessage } from '@/shared/api/client'
import { builtinStyles, type CustomVisualStyle } from '@/features/projects/components/visual-style'

type Shot = { title: string; narration: string; prompt: string }
type Plan = { title: string; summary: string; shots: Shot[] }
type Step = { slot: string; current: boolean; taskId: string; type: string; state: string; attempt: number; error?: string; assetId?: string; result?: { durationMs?: number; sizeBytes?: number; sha256?: string } }
type StyleSnapshot = { styleId: string; customStyle?: CustomVisualStyle | null; version?: number }
type Run = { id: string; stage: string; state: string; revision: number; error?: string; createdAt: string; referenceId: string; mediaWorkerId?: string | null; plan?: Plan; settings: { visualStyle?: StyleSnapshot | null; sourceName: string; start: number; end: number; shots: number; style: string; aspect: string; quality?: string; narration: boolean; model: string }; steps: Step[] }
type Reference = { id: string; fileName: string; codePoints: number }
type Capabilities = { scriptModel: string; videoModel: string; voice: string; workers: { workerId: string; status: string; capabilities: string[] }[] }
const route = useRoute()
const projectId = computed(() => String(route.query.projectId || ''))
const base = computed(() => `/api/v1/projects/${encodeURIComponent(projectId.value)}`)
const projectStyle = ref<StyleSnapshot | null>(null)
const styleName = (value: StyleSnapshot | null | undefined) => value ? value.customStyle?.name || builtinStyles.find(item => item.styleId === value.styleId)?.label || value.styleId : '未记录'
const baseName = (value: StyleSnapshot | null | undefined) => value?.customStyle ? builtinStyles.find(item => item.styleId === value.customStyle?.baseStyleId)?.label || value.customStyle.baseStyleId : ''
const reference = ref<Reference | null>(null), caps = ref<Capabilities | null>(null), runs = ref<Run[]>([]), selected = ref('')
const run = computed(() => runs.value.find(r => r.id === selected.value) || null)
const draft = ref<Plan | null>(null), dirty = ref(false), error = ref(''), notice = ref(''), loading = ref(true), busy = ref(false), offline = ref(false)
const uploadMode = ref('file'), sourceText = ref(''), file = ref<File | null>(null), encoding = ref('UTF-8'), sourceName = ref('参考小说')
const start = ref(0), end = ref(0), shots = ref(4), style = ref('CINEMATIC'), aspect = ref('PORTRAIT'), quality = ref('DRAFT'), narration = ref(true), brief = ref('')
const showSetup = ref(false), showHistory = ref(false), stopConfirm = ref(false)
const media = ref<Record<string, string>>({}), mediaBusy = ref(''), previewError = ref('')
let timer: ReturnType<typeof setTimeout> | undefined, controller = new AbortController(), epoch = 0, readVersion = 0, requestKey = '', currentMode: string | null = null
let mediaController = new AbortController(), mediaVersion = 0
const labels: Record<string,string> = { QUEUED:'排队中', RUNNING:'制作中', SUCCEEDED:'已完成', FAILED:'失败', CANCELLED:'已停止', CANCEL_REQUESTED:'正在停止', RETRY_WAIT:'等待重试', REVIEW:'待你确认', CREATED:'准备中', VALIDATING:'校验中', UPLOADING:'保存中' }
const stages = [{ id:'SOURCE', number:'01', title:'参考与方向', detail:'你提供故事与创作要求' }, { id:'SCRIPT', number:'02', title:'剧本与分镜', detail:'语言模型理解、改编、规划' }, { id:'MEDIA', number:'03', title:'画面与声音', detail:'视频模型与语音引擎制作' }, { id:'RENDER', number:'04', title:'剪辑与成片', detail:'自动编排、字幕与导出' }]
const activeStage = computed(() => !run.value || showSetup.value ? 0 : stages.findIndex(s=>s.id===run.value!.stage))
const currentSteps = computed(() => run.value?.steps.filter(s=>s.current) || [])
const stageSteps = computed(() => currentSteps.value.filter(s=>run.value?.stage==='SCRIPT'?s.slot==='script':run.value?.stage==='MEDIA'?s.slot.startsWith('media:'):s.slot==='render'))
const completed = computed(() => stageSteps.value.filter(s=>s.state==='SUCCEEDED').length)
const activeRun = computed(() => runs.value.find(r=>['RUNNING','REVIEW','FAILED'].includes(r.state)))
const setup = computed(() => !run.value || showSetup.value)
const sourceValid = computed(() => !!reference.value && Number.isInteger(start.value) && Number.isInteger(end.value) && start.value >= 0 && end.value > start.value && end.value <= reference.value.codePoints && end.value-start.value <= 200000)
const available = (type:string) => !!caps.value?.workers.some(w=>w.status==='ONLINE' && w.capabilities.includes(type))
const requirements = computed(() => run.value && !showSetup.value ? ['SUCCEEDED','CANCELLED'].includes(run.value.state) ? [] : run.value.stage==='SCRIPT' ? ['PRODUCTION_SCRIPT'] : run.value.stage==='MEDIA' ? ['VIDEO', ...(run.value.settings.narration?['PRODUCTION_AUDIO']:[])] : ['PRODUCTION_RENDER'] : ['PRODUCTION_SCRIPT','VIDEO',...(narration.value?['PRODUCTION_AUDIO']:[]),'PRODUCTION_RENDER'])
const missing = computed(() => requirements.value.filter(t=>!available(t)))
const placementNotice = computed(() => {
  if(!run.value || !['MEDIA','RENDER'].includes(run.value.stage) || !['RUNNING','FAILED'].includes(run.value.state))return ''
  if(!run.value.mediaWorkerId)return '正在等待能完成画面、配音与合成的本地工作节点。连接后会自动继续。'
  const worker=caps.value?.workers.find(w=>w.workerId===run.value!.mediaWorkerId)
  return worker?.status==='ONLINE'?'':`素材所在节点 ${run.value.mediaWorkerId} 暂时离线，恢复后会继续，已完成素材保留。`
})
const roleNames: Record<string,string> = { PRODUCTION_SCRIPT:'小说理解与编剧',VIDEO:'视频生成',PRODUCTION_AUDIO:'配音',PRODUCTION_RENDER:'成片合成' }
const canApprove = computed(() => draft.value && draft.value.title.trim() && draft.value.title.length<=100 && draft.value.summary.trim() && draft.value.summary.length<=2000 && draft.value.shots.length===run.value?.settings.shots && draft.value.shots.length>0 && draft.value.shots.every(s=>s.title.trim() && s.title.length<=100 && s.narration.trim() && s.narration.length<=300 && s.prompt.trim() && s.prompt.length<=2000))
const step = (slot:string) => currentSteps.value.find(s=>s.slot===slot)
const output = computed(() => step('render'))
function releaseMedia() { mediaVersion++;mediaController.abort();mediaController=new AbortController();mediaBusy.value='';Object.values(media.value).forEach(URL.revokeObjectURL); media.value={}; previewError.value='' }
function changed() { dirty.value=true }
async function request<T>(path:string, init:RequestInit={}):Promise<T> {
  const turn=epoch, signal=controller.signal
  const response = await apiFetch(path,{...init, signal})
  const body=await response.json().catch(()=>null)
  if(turn!==epoch || signal.aborted)throw new DOMException('Project changed','AbortError')
  if(!response.ok)throw Object.assign(new Error(response.status===401?authMessage(401):body?.detail || body?.message || authMessage(response.status)),{status:response.status})
  return body as T
}
function setRun(value:Run) {
  runs.value = [value,...runs.value.filter(r=>r.id!==value.id)]
  selected.value=value.id
  if(!dirty.value) draft.value=value.plan?JSON.parse(JSON.stringify(value.plan)):null
}
async function refresh(initial=false) {
  if(busy.value)return
  const turn=epoch, read=++readVersion
  try {
    const [workspace, list, capabilities, latestStyle] = await Promise.all([
      request<{reference:Reference|null;mode:string|null}>(`${base.value}/novel-workbench`),
      request<Run[]>(`${base.value}/productions`),request<Capabilities>('/api/v1/production/capabilities'), request<StyleSnapshot>(`${base.value}/visual-style`)])
    if(turn!==epoch || read!==readVersion)return
    if(workspace.reference?.id!==reference.value?.id) { start.value=0;end.value=Math.min(workspace.reference?.codePoints||0,200000) }
    if(projectStyle.value && JSON.stringify(projectStyle.value)!==JSON.stringify(latestStyle))requestKey=''
    projectStyle.value=latestStyle
    reference.value=workspace.reference;currentMode=workspace.mode;caps.value=capabilities;runs.value=list
    if(!selected.value && list.length)selected.value=list.find(r=>r.id===route.query.runId)?.id || list[0]!.id
    if(dirty.value && (run.value?.stage!=='SCRIPT' || run.value.state!=='REVIEW')) {dirty.value=false;notice.value='制作已在其他会话推进，已读取最新结果。'}
    if(!dirty.value)draft.value=run.value?.plan?JSON.parse(JSON.stringify(run.value.plan)):null
    offline.value=false
  } catch(e) { if(turn===epoch && read===readVersion) { offline.value=true;if(initial)error.value=e instanceof Error?e.message:String(e) } }
  finally { if(turn===epoch && read===readVersion)loading.value=false }
}
async function poll() { const turn=epoch;await refresh();if(turn===epoch)timer=setTimeout(()=>void poll(),4000) }
watch(projectId, async () => {
  epoch++;readVersion++;clearTimeout(timer);controller.abort();controller=new AbortController();releaseMedia()
  reference.value=null;projectStyle.value=null;runs.value=[];selected.value='';draft.value=null;dirty.value=false;error.value='';notice.value='';loading.value=true;showSetup.value=false;requestKey=''
  sourceText.value='';file.value=null;brief.value='';stopConfirm.value=false;busy.value=false
  const turn=epoch;await refresh(true);if(turn===epoch)timer=setTimeout(()=>void poll(),4000)
},{immediate:true})
onBeforeUnmount(()=>{epoch++;clearTimeout(timer);controller.abort();releaseMedia()})
function leave() { return !dirty.value || window.confirm('剧本修改尚未提交。离开会放弃这些修改，是否继续？') }
onBeforeRouteLeave(leave);onBeforeRouteUpdate(leave)
function beforeUnload(e:BeforeUnloadEvent) { if(dirty.value) {e.preventDefault();e.returnValue=''} }
window.addEventListener('beforeunload',beforeUnload)
onBeforeUnmount(()=>window.removeEventListener('beforeunload',beforeUnload))
async function perform(work:(valid:()=>boolean)=>Promise<void>) {
  if(busy.value)return
  const turn=epoch;readVersion++;busy.value=true;error.value='';notice.value=''
  try { await work(()=>turn===epoch) } catch(e) { if(turn===epoch)error.value=e instanceof Error?e.message:String(e) }
  finally { if(turn===epoch) {busy.value=false;await refresh()} }
}
async function upload() { await perform(async(valid)=>{
  const path=base.value
  const chosen=uploadMode.value==='paste'?new File([sourceText.value],`${sourceName.value.trim()||'参考小说'}.txt`,{type:'text/plain'}):file.value
  if(!chosen || !chosen.size)throw new Error('请选择 TXT 文件，或粘贴小说正文。')
  if(chosen.size>32*1024*1024)throw new Error('TXT 文件最大为 32 MiB。')
  if(!currentMode)await request(`${path}/novel-workbench/mode`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode:'ORIGINAL'})})
  if(!valid())return
  const form=new FormData();form.append('file',chosen);form.append('encoding',uploadMode.value==='paste'?'UTF-8':encoding.value)
  await request(`${path}/novel-workbench/references`,{method:'POST',body:form});if(!valid())return;sourceText.value='';file.value=null;notice.value='参考小说已保存。选择本次改编范围和方向后，交给 AI 编剧。'
}) }
async function create() { if(!sourceValid.value)return;await perform(async(valid)=>{
  requestKey ||= crypto.randomUUID()
  const value=await request<Run>(`${base.value}/productions`,{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':requestKey},body:JSON.stringify({referenceId:reference.value!.id,start:start.value,end:end.value,shots:shots.value,style:style.value,aspect:aspect.value,quality:quality.value,narration:narration.value,brief:brief.value})})
  if(!valid())return
  dirty.value=false;setRun(value);showSetup.value=false;requestKey='';notice.value='已安排 AI 编剧。可离开页面，任务会在服务端继续。'
}) }
watch([()=>reference.value?.id,start,end,shots,style,aspect,quality,narration,brief],()=>{requestKey=''})
async function action(action:string, slot?:string, retryQuality?:string) {
  if(!run.value)return
  if(action==='regenerate' && dirty.value && !window.confirm('重新生成会放弃当前未提交的剧本修改，是否继续？'))return
  await perform(async(valid)=>{
    const value=await request<Run>(`${base.value}/productions/${run.value!.id}/actions`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,revision:run.value!.revision,slot,quality:retryQuality,...(['approve','save'].includes(action)&&run.value!.stage==='SCRIPT'?{plan:draft.value}:{})})})
    if(!valid())return
    dirty.value=false;stopConfirm.value=false;releaseMedia();setRun(value)
    notice.value=action==='save'?'剧本修改已保存，可以稍后回来继续确认。':action==='approve'?'已确认，开始下一阶段。':action==='cancel'?'已停止后续制作，已完成的素材和历史仍保留。':'已安排重新制作，其他已完成成果保留。'
  })
}
function selectRun(id:string) { if(busy.value || !leave())return;dirty.value=false;selected.value=id;draft.value=run.value?.plan?JSON.parse(JSON.stringify(run.value.plan)):null;showSetup.value=false;stopConfirm.value=false;releaseMedia() }
function newRun() { if(busy.value || !leave())return;dirty.value=false;showSetup.value=true;stopConfirm.value=false;releaseMedia() }
watch(()=>[selected.value,...currentSteps.value.map(s=>s.taskId).sort()].join(','),()=>releaseMedia(),{flush:'sync'})
async function preview(s:Step,download=false) {
  if(!s.assetId || mediaBusy.value)return
  const turn=epoch, version=mediaVersion, signal=mediaController.signal, title=run.value?.plan?.title||'作品';mediaBusy.value=s.taskId;previewError.value=''
  const valid=()=>turn===epoch && version===mediaVersion && !signal.aborted
  try {
    let url=media.value[s.taskId]
    if(!url) {
      const audio=s.type==='PRODUCTION_AUDIO'
      const grant=await request<{url:string;token:string}>(`${base.value}/${audio?'audio-assets':'render-assets'}/${s.assetId}/access`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({purpose:download?'download':'preview'})})
      if(!valid())return
      const response=await fetch(grant.url,{headers:{Authorization:`Bearer ${grant.token}`},signal,redirect:'error',credentials:'omit'})
      if(!response.ok)throw new Error('素材暂时无法读取，请检查本地预览服务后重试。')
      const blob=await response.blob()
      const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await blob.arrayBuffer()))).map(v=>v.toString(16).padStart(2,'0')).join('')
      if(blob.size!==s.result?.sizeBytes || hash!==s.result?.sha256)throw new Error('素材内容校验失败，请重新制作。')
      if(!valid())return
      url=URL.createObjectURL(blob);media.value={...media.value,[s.taskId]:url}
    }
    if(download && valid()) {const a=document.createElement('a');a.href=url;a.download=`${title}-${s.slot.replaceAll(':','-')}.${s.type==='PRODUCTION_AUDIO'?'wav':'mp4'}`;a.click()}
  } catch(e) {if(valid())previewError.value=e instanceof Error?e.message:String(e)}
  finally {if(valid())mediaBusy.value=''}
}
</script>

<template>
<main class="production-studio">
  <header class="production-heading"><div><p class="eyebrow">AI PRODUCTION STUDIO</p><h1>把故事，交给你的 AI 剧组。</h1><p class="muted">你把握方向与关键选择，模型接力完成创作和制作。</p></div><button v-if="run && !setup" class="secondary" :disabled="busy || !!activeRun" @click="newRun">新建制作</button></header>
  <ol class="production-steps" aria-label="制作流程"><li v-for="(s,i) in stages" :key="s.id" :class="{current:i===activeStage,done:i<activeStage}" :aria-current="i===activeStage?'step':undefined"><span>{{i<activeStage?'✓':s.number}}</span><div><strong>{{s.title}}</strong><small>{{s.detail}}</small></div></li></ol>
  <p v-if="error" class="production-alert error" role="alert">{{error}} <button class="quiet" @click="error='';refresh(true)">重新读取</button></p>
  <p v-if="notice" class="production-alert" role="status">{{notice}}</p>
  <p v-if="offline" class="production-alert error" role="status">连接暂时中断，正在重连。当前显示的是上次读取的状态。</p>
  <p v-if="loading" class="loading" role="status">正在读取项目与制作进度…</p>
  <div v-else class="production-layout">
    <div class="production-workspace">
      <fieldset v-if="setup" :disabled="busy" class="setup-fields">
        <section class="production-card source-card"><div class="section-head"><div><p class="eyebrow">01 / REFERENCE</p><h2>从你的参考小说开始</h2></div><router-link :to="{name:'novel-workbench',query:{projectId,tab:'source'}}">原文工作台 ↗</router-link></div>
          <div v-if="reference" class="source-saved"><span class="source-icon">文</span><div><strong>{{reference.fileName}}</strong><p>{{reference.codePoints.toLocaleString()}} 字 · 原文已保存</p></div><span class="status-chip">已导入</span></div>
          <details :open="!reference"><summary>{{reference?'更换参考小说':'导入小说'}}</summary><div class="segmented"><button :class="{selected:uploadMode==='file'}" @click="uploadMode='file'">上传 TXT</button><button :class="{selected:uploadMode==='paste'}" @click="uploadMode='paste'">粘贴正文</button></div>
            <div v-if="uploadMode==='file'" class="source-drop"><strong>选择你的小说文件</strong><p class="muted">TXT · UTF-8 / GB18030 · 最大 32 MiB</p><input aria-label="参考小说 TXT 文件" type="file" accept=".txt,text/plain" @change="file=($event.target as HTMLInputElement).files?.[0]||null"><label>文件编码<select v-model="encoding"><option>UTF-8</option><option>GB18030</option></select></label></div>
            <div v-else class="paste-source"><label>小说名称<input v-model="sourceName" maxlength="100" placeholder="给这段故事起个名字"></label><label>参考正文<textarea v-model="sourceText" rows="8" maxlength="200000" placeholder="粘贴小说章节或故事片段。AI 将根据这些内容进行改编。"></textarea></label><small class="muted">{{sourceText.length.toLocaleString()}} 字</small></div>
            <button :disabled="busy || (uploadMode==='file'?!file:!sourceText.trim())" @click="upload">{{busy?'正在保存…':'保存参考小说'}}</button>
          </details>
          <div v-if="reference" class="source-range"><div><h3>本次改编：{{start===0 && end===reference.codePoints?'整本参考小说':'选定小说片段'}}</h3><p class="muted">AI 将阅读第 {{start+1}}–{{end}} 字，共 {{Math.max(0,end-start).toLocaleString()}} 字。</p><p v-if="reference.codePoints>200000" class="production-alert">本书超过单次 20 万字的处理范围。默认选择开头部分，可以调整范围分次制作。</p></div><details><summary>调整原文范围</summary><div class="form-pair"><label>从第几字开始<input :value="start+1" @input="start=Number(($event.target as HTMLInputElement).value)-1" type="number" min="1" :max="reference.codePoints"></label><label>读到第几字<input v-model.number="end" type="number" min="1" :max="reference.codePoints"></label></div></details><small v-if="!sourceValid" class="error-text">请选择有效的小说片段，单次最多 20 万字。</small></div>
        </section>
        <section class="production-card"><div class="section-head"><div><p class="eyebrow">02 / CREATIVE DIRECTION</p><h2>给 AI 剧组一个方向</h2></div><span class="muted">之后可编辑剧本与分镜</span></div><div class="style-summary"><strong>项目视觉风格：{{styleName(projectStyle)}}</strong><span v-if="baseName(projectStyle)"> · 基础画风：{{baseName(projectStyle)}}</span><p v-if="projectStyle?.customStyle?.prompt" class="muted">{{projectStyle.customStyle.prompt}}</p><router-link :to="{name:'novel-workbench',query:{projectId,tab:'settings'}}">修改项目全局风格 ↗</router-link></div><div class="form-pair"><label>画面比例<select v-model="aspect"><option value="PORTRAIT">9:16 · 竖屏短片</option><option value="LANDSCAPE">16:9 · 横屏短片</option></select></label><label>镜头数量<select v-model.number="shots"><option :value="2">2 个 · 先看创作方向</option><option :value="4">4 个 · 精简叙事</option><option :value="6">6 个 · 完整片段</option><option :value="8">8 个 · 更多情节</option><option :value="12">12 个 · 长片段</option></select></label><label>制作质量<select v-model="quality"><option value="DRAFT">低清草稿 · 只检查故事与构图</option><option value="STANDARD">标准制作 · 更清晰，需要更多时间</option></select></label><label>声音<select v-model="narration"><option :value="true">中文旁白 + 字幕</option><option :value="false">画面 + 字幕（无旁白）</option></select></label></div><label>创作要求 <span class="muted">选填</span><textarea v-model="brief" maxlength="2000" rows="3" placeholder="例如：保留主角的成长线，突出雨夜重逢，氛围克制，结尾留一点悬念。"></textarea></label><div class="creative-footer"><p class="muted">先确认剧本再制作画面。低清草稿仅用于流程预览，导出放大不会增加原生细节。</p><button :disabled="busy || !sourceValid || !!activeRun" @click="create">{{busy?'正在安排…':'交给 AI 编剧 →'}}</button></div><p v-if="activeRun" class="production-alert">当前已有制作进行中。<button class="quiet" @click="selectRun(activeRun.id)">回到当前制作</button></p></section>
      </fieldset>
      <template v-else-if="run">
        <section class="production-card production-status"><div><p class="eyebrow">{{run.settings.sourceName}} · {{(run.settings.end-run.settings.start).toLocaleString()}} 字参考 · {{run.settings.quality==='STANDARD'?'标准制作':'快速预览'}}</p><h2>{{run.plan?.title || 'AI 正在构思你的故事'}}</h2><p class="muted">{{run.stage==='SCRIPT'?'小说分析 → 剧情改编 → 镜头规划':run.stage==='MEDIA'?'逐镜头生成画面，逐段合成旁白':'按镜头顺序自动剪辑，对齐旁白并添加字幕'}}</p></div><span class="status-chip" :class="{review:run.state==='REVIEW',failed:run.state==='FAILED'}">{{labels[run.state]||run.state}}</span>
          <div class="style-summary"><strong>本次制作风格：{{styleName(run.settings.visualStyle)}}</strong><span v-if="baseName(run.settings.visualStyle)"> · 基础画风：{{baseName(run.settings.visualStyle)}}</span><p v-if="run.settings.visualStyle?.customStyle?.prompt" class="muted">{{run.settings.visualStyle.customStyle.prompt}}</p><p class="muted">此处显示制作开始时的风格快照，项目后续修改仅影响新制作。</p></div><div v-if="run.state==='RUNNING'" class="job-progress"><progress :value="completed" :max="Math.max(1,stageSteps.length)"></progress><small>{{completed}} / {{stageSteps.length}} 项任务完成 · 进度由本地工作节点回报，可离开页面</small></div>
          <div v-if="run.state==='FAILED'" class="production-alert error"><strong>此阶段有任务失败，已完成的成果仍保留。</strong><p>{{run.error}}</p><button :disabled="busy" @click="action('retry')">重试失败项</button><button v-if="run.stage==='MEDIA'" class="secondary" :disabled="busy" @click="action('retry',undefined,'DRAFT')">降低画面规格后重试</button></div>
          <p v-if="placementNotice" class="production-alert" role="status">{{placementNotice}}</p><p v-if="run.state==='CANCELLED'" class="production-alert">这次制作已停止。已有成果可以继续查看，也可以回到参考小说开始新制作。</p>
        </section>
        <section v-if="run.stage==='SCRIPT' && draft" class="production-card"><div class="section-head"><div><p class="eyebrow">YOUR DIRECTOR'S REVIEW</p><h2>先看看，故事是否如你所想</h2></div><span v-if="dirty" class="status-chip review">有未提交修改</span></div><p class="muted">可以直接修改片名、剧情和每个镜头。确认后，视频模型与语音引擎会按这份分镜开始制作。</p><label>片名<input v-model="draft.title" maxlength="100" :disabled="busy || run.state!=='REVIEW'" @input="changed"></label><label>剧情梗概<textarea v-model="draft.summary" rows="3" maxlength="2000" :disabled="busy || run.state!=='REVIEW'" @input="changed"></textarea></label>
          <article v-for="(shot,i) in draft.shots" :key="i" class="shot-script"><div class="shot-number">{{String(i+1).padStart(2,'0')}}</div><div><label>镜头标题<input v-model="shot.title" maxlength="100" :disabled="busy || run.state!=='REVIEW'" @input="changed"></label><label>旁白 / 字幕<textarea v-model="shot.narration" rows="2" maxlength="300" :disabled="busy || run.state!=='REVIEW'" @input="changed"></textarea></label><label>画面与运镜描述 <small class="muted">英文提示用于本地视频模型，可编辑</small><textarea v-model="shot.prompt" rows="3" maxlength="2000" :disabled="busy || run.state!=='REVIEW'" @input="changed"></textarea></label></div></article>
          <div v-if="run.state==='REVIEW'" class="review-actions"><button class="secondary" :disabled="busy" @click="action('regenerate','script')">让 AI 重新编写</button><button class="secondary" :disabled="busy || !dirty || !canApprove || offline" @click="action('save')">保存剧本修改</button><button :disabled="busy || !canApprove || offline" @click="action('approve')">确认剧本，开始制作画面与声音 →</button></div>
        </section>
        <section v-else-if="run.stage==='SCRIPT' && run.state==='RUNNING'" class="production-card model-working"><span class="working-mark">文</span><h2>AI 编剧正在阅读参考小说</h2><p class="muted">先理解人物与事件，再编写剧情和镜头。长篇会逐段分析、汇总，最后形成可编辑的分镜。</p><p>完成后会停在这里，等待你确认。</p></section>
        <section v-if="run.stage==='MEDIA' && run.plan" class="production-card"><div class="section-head"><div><p class="eyebrow">SHOT BY SHOT</p><h2>检查每个镜头的画面与声音</h2></div><span>{{run.plan.shots.length}} 个镜头</span></div><p class="muted">可逐个播放、试听，也可只重做不满意的画面或声音。短镜头在合成时会循环延展至旁白时长。</p><div class="media-shots"><article v-for="(shot,i) in run.plan.shots" :key="i" class="media-shot"><div class="shot-frame" :class="{portrait:run.settings.aspect==='PORTRAIT'}"><video v-if="step(`media:${i}:video`) && media[step(`media:${i}:video`)!.taskId]" :src="media[step(`media:${i}:video`)!.taskId]" controls preload="metadata"></video><template v-else><span class="frame-number">{{String(i+1).padStart(2,'0')}}</span><p>{{labels[step(`media:${i}:video`)?.state||'QUEUED']}}</p><button v-if="step(`media:${i}:video`)?.assetId" class="secondary" :disabled="!!mediaBusy" @click="preview(step(`media:${i}:video`)!)">{{mediaBusy===step(`media:${i}:video`)!.taskId?'正在读取…':'播放画面'}}</button></template></div><div class="media-shot-body"><h3>{{shot.title}}</h3><p>{{shot.narration}}</p><template v-if="step(`media:${i}:audio`)"><audio v-if="media[step(`media:${i}:audio`)!.taskId]" :src="media[step(`media:${i}:audio`)!.taskId]" controls></audio><button v-else-if="step(`media:${i}:audio`)?.assetId" class="quiet" :disabled="!!mediaBusy" @click="preview(step(`media:${i}:audio`)!)">试听旁白</button><small v-else class="muted">配音：{{labels[step(`media:${i}:audio`)?.state||'QUEUED']}}</small></template><div v-if="run.state==='REVIEW'" class="shot-actions"><button class="quiet" :disabled="busy" @click="action('regenerate',`media:${i}:video`)">重做画面</button><button v-if="run.settings.narration" class="quiet" :disabled="busy" @click="action('regenerate',`media:${i}:audio`)">重做配音</button></div></div></article></div><div v-if="run.state==='REVIEW'" class="review-actions"><span class="muted">确认后自动拼接、对齐音轨并生成成片。</span><button :disabled="busy || offline" @click="action('approve')">确认素材，合成成片 →</button></div></section>
        <section v-if="run.stage==='RENDER'" class="production-card final-output"><template v-if="run.state==='SUCCEEDED' && output?.assetId"><p class="eyebrow">READY TO WATCH</p><h2>你的故事，已成为一部短片。</h2><video v-if="media[output.taskId]" :src="media[output.taskId]" controls preload="metadata"></video><div v-else class="final-placeholder"><span>映</span><button :disabled="!!mediaBusy" @click="preview(output)">{{mediaBusy?'正在读取成片…':'播放成片'}}</button></div><p class="muted">{{run.settings.quality==='STANDARD'?'标准制作':'快速预览成片'}} · MP4 · {{Math.round((output.result?.durationMs||0)/1000)}} 秒 · 内嵌可选中文字幕轨道</p><p class="muted">若浏览器未显示字幕，可下载后使用支持 MP4 字幕轨道的播放器开启。</p><button :disabled="!!mediaBusy" @click="preview(output,true)">下载成片</button></template><template v-else><span class="working-mark">映</span><h2>{{run.state==='FAILED'?'成片合成失败':run.state==='CANCELLED'?'成片合成已停止':'正在合成你的故事'}}</h2><p class="muted">{{run.state==='RUNNING'?'自动编排镜头顺序，按旁白时长对齐声音，添加字幕并检查成片。':'已完成的镜头与声音仍保留，请查看制作记录。'}}</p></template></section>
        <p v-if="previewError" class="production-alert error" role="alert">{{previewError}}</p>
        <details class="production-card task-details"><summary>制作记录 · {{run.steps.length}} 次任务</summary><article v-for="s in run.steps" :key="s.taskId"><div><strong>{{s.slot==='script'?'剧本与分镜':s.slot==='render'?'成片合成':`镜头 ${Number(s.slot.split(':')[1])+1} · ${s.slot.endsWith('video')?'画面':'配音'}`}}</strong><small>{{labels[s.state]||s.state}}{{!s.current?' · 历史版本':''}}</small></div><p v-if="s.error" class="error-text">{{s.error}}</p><small class="muted">第 {{s.attempt}} 次执行 · {{s.taskId}}</small></article></details>
      </template>
    </div>
    <aside class="production-aside"><section class="production-card"><p class="eyebrow">YOUR AI CREW</p><h2>各司其职，接力创作</h2><div v-for="(role,i) in [{name:'编剧 / 分镜导演',detail:caps?.scriptModel,task:'PRODUCTION_SCRIPT',mark:'文'},{name:'画面制作',detail:caps?.videoModel,task:'VIDEO',mark:'景'},{name:'声音制作',detail:'本地中文语音引擎',task:'PRODUCTION_AUDIO',mark:'声'},{name:'剪辑与交付',detail:'FFmpeg · 自动编排',task:'PRODUCTION_RENDER',mark:'映'}]" :key="i" class="crew-member"><span>{{role.mark}}</span><div><strong>{{role.name}}</strong><small>{{role.detail||'读取配置中'}}</small><small :class="available(role.task)?'online':'muted'">{{available(role.task)?'工作节点在线':'等待工作节点'}}</small></div></div><p v-if="missing.length" class="production-alert">{{missing.map(t=>roleNames[t]).join('、')}} 暂无在线节点。任务可排队，节点上线后执行。</p><router-link to="/model-registry">管理本地模型与工作节点 ↗</router-link></section>
      <section class="production-card decisions"><p class="eyebrow">YOU ARE THE DIRECTOR</p><h3>把时间花在真正的创作上</h3><p><b>AI 负责</b>理解原文、写剧本、规划镜头、生成画面与配音、合成成片。</p><p><b>你负责</b>确定方向、修改关键情节、确认画面与声音。</p><small class="muted">当前主流程制作旁白叙事短片。人物一致性与表演效果需要逐镜头检查。</small></section>
      <section v-if="runs.length" class="production-card"><button class="history-toggle quiet" :aria-expanded="showHistory" @click="showHistory=!showHistory">制作历史 <span>{{runs.length}} ▾</span></button><div v-if="showHistory" class="run-history"><button v-for="r in runs" :key="r.id" class="quiet" :class="{selected:selected===r.id&&!setup}" @click="selectRun(r.id)"><strong>{{r.plan?.title||'未命名制作'}}</strong><small>{{new Date(r.createdAt).toLocaleString('zh-CN')}} · {{labels[r.state]}}</small></button></div></section>
      <section v-if="run && !setup && !['CANCELLED','SUCCEEDED'].includes(run.state)" class="production-card"><template v-if="stopConfirm"><p>停止后不再安排后续制作，正在执行的模型会在可取消节点退出。</p><div class="shot-actions"><button class="secondary" :disabled="busy" @click="stopConfirm=false">继续制作</button><button :disabled="busy" @click="action('cancel')">确认停止</button></div></template><button v-else class="quiet" @click="stopConfirm=true">停止这次制作</button></section>
    </aside>
  </div>
</main>
</template>

<style scoped>
.style-summary{margin:14px 0;padding:14px;border:1px solid var(--color-border);border-radius:8px;font-size:13px;line-height:1.7}.style-summary p{margin:6px 0;overflow-wrap:anywhere}.style-summary a{color:var(--color-accent)}
.setup-fields{display:grid;gap:20px;border:0;padding:0;margin:0;min-width:0}

.production-studio{max-width:1500px;margin:auto;padding:32px}.production-heading{display:flex;justify-content:space-between;align-items:center;gap:20px;margin-bottom:28px}.production-heading h1{font-size:clamp(1.6rem,2.5vw,2.2rem);letter-spacing:-.03em;margin:8px 0 10px}.production-heading p{margin:0}.production-steps{display:grid;grid-template-columns:repeat(4,1fr);list-style:none;padding:0;margin:0 0 28px;border:1px solid var(--color-border);border-radius:12px;background:var(--color-surface);overflow:hidden}.production-steps li{display:flex;align-items:center;gap:12px;padding:20px 16px;border-right:1px solid var(--color-border);color:var(--color-text-muted)}.production-steps li:last-child{border:0}.production-steps li>span{font-family:var(--font-mono);font-size:1.05rem}.production-steps strong{display:block;font-size:.9rem}.production-steps small{display:block;font-size:.7rem;margin-top:5px}.production-steps .current{background:var(--color-surface-raised);color:var(--color-accent);box-shadow:inset 0 -3px var(--color-accent)}.production-steps .done>span{color:var(--color-accent)}.production-layout{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:24px;align-items:start}.production-workspace,.production-aside{display:grid;gap:20px;min-width:0}.production-card{background:var(--color-surface);border:1px solid var(--color-border);border-radius:12px;padding:24px;min-width:0}.production-card h2{font-size:1.15rem;margin:6px 0 12px}.production-card h3{font-size:.95rem;margin:4px 0 8px}.production-card p{line-height:1.7}.section-head{display:flex;justify-content:space-between;gap:12px;align-items:start;margin-bottom:16px}.section-head>span,.section-head a{font-size:.76rem}.production-card .eyebrow{margin:0;font-size:.68rem;letter-spacing:.12em}.source-saved{display:flex;align-items:center;gap:14px;padding:16px;border:1px solid var(--color-border);border-radius:10px;margin-bottom:16px}.source-saved strong{overflow-wrap:anywhere}.source-saved p{margin:4px 0 0;font-size:.8rem;color:var(--color-text-muted)}.source-icon{display:grid;place-items:center;flex:none;width:46px;height:54px;background:var(--color-surface-raised);font-family:var(--font-longform);font-size:1.4rem;border-radius:6px}.status-chip{font-size:.72rem;padding:5px 10px;border-radius:20px;background:var(--color-surface-raised);color:var(--color-accent);white-space:nowrap}.source-saved .status-chip{margin-left:auto}.status-chip.review{background:light-dark(#fff1da,#493822);color:light-dark(#89600c,#edc16b)}.status-chip.failed{color:light-dark(#a02d2d,#ffaaaa)}.source-card details>summary{cursor:pointer;font-size:.86rem;margin:12px 0}.segmented{display:flex;gap:4px;margin:16px 0}.segmented button{border:0;background:var(--color-surface-raised);color:var(--color-text-muted)}.segmented button.selected{background:var(--color-accent);color:var(--color-surface)}.source-drop{border:1px dashed var(--color-border);border-radius:8px;display:grid;justify-items:center;padding:24px;margin:0 0 16px;text-align:center;gap:8px}.source-drop p{margin:0}.source-drop input{max-width:100%}.source-drop label{display:flex;align-items:center;gap:12px;font-size:.78rem}.source-range{margin-top:20px;padding-top:20px;border-top:1px solid var(--color-border)}.source-range p{font-size:.8rem;margin:0 0 12px}.production-studio label{display:block;font-size:.82rem;font-weight:600;margin-bottom:14px}.production-studio input:not([type=file]),.production-studio select,.production-studio textarea{display:block;width:100%;margin-top:7px;box-sizing:border-box}.production-studio textarea{resize:vertical;font-family:var(--font-ui);font-weight:400;line-height:1.7}.form-pair{display:grid;grid-template-columns:1fr 1fr;gap:0 18px}.creative-footer{display:flex;gap:20px;align-items:center;justify-content:space-between;border-top:1px solid var(--color-border);margin-top:10px;padding-top:18px}.creative-footer p{font-size:.8rem;margin:0;max-width:360px}.creative-footer button{flex:none}.production-alert{padding:14px 16px;background:var(--color-surface-raised);border-radius:8px;font-size:.85rem;overflow-wrap:anywhere}.production-alert.error,.error-text{color:light-dark(#992c2c,#ffaaaa)}.production-status{display:flex;flex-wrap:wrap;justify-content:space-between;gap:12px}.production-status p{margin:6px 0}.production-status .status-chip{align-self:start}.production-status .production-alert,.job-progress{width:100%}.job-progress progress{width:100%;height:5px;accent-color:var(--color-accent)}.job-progress small{display:block;margin-top:10px;color:var(--color-text-muted)}.shot-script{display:grid;grid-template-columns:36px minmax(0,1fr);gap:14px;padding-top:22px;margin-top:8px;border-top:1px solid var(--color-border)}.shot-number{font:1rem var(--font-mono);color:var(--color-accent);padding-top:8px}.review-actions{position:sticky;bottom:16px;display:flex;align-items:center;justify-content:space-between;gap:12px;background:var(--color-surface);border:1px solid var(--color-border);border-radius:8px;padding:16px;margin-top:22px;z-index:2}.review-actions>span{font-size:.78rem}.model-working,.final-output{text-align:center;padding:40px 24px}.model-working p{max-width:520px;margin:12px auto}.working-mark{display:inline-grid;place-items:center;width:56px;height:64px;font:1.8rem var(--font-longform);background:var(--color-surface-raised);color:var(--color-accent);border-radius:8px;margin-bottom:18px}.media-shots{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-top:20px}.media-shot{border:1px solid var(--color-border);border-radius:10px;overflow:hidden;min-width:0}.shot-frame{background:var(--color-surface-raised);aspect-ratio:16/9;display:flex;flex-direction:column;align-items:center;justify-content:center;position:relative;min-height:180px}.shot-frame.portrait{aspect-ratio:4/3}.shot-frame video{height:100%;width:100%;position:absolute;object-fit:contain}.shot-frame p{font-size:.8rem;color:var(--color-text-muted);margin:10px 0}.frame-number{font:1.8rem var(--font-mono);color:var(--color-text-subtle)}.media-shot-body{padding:16px}.media-shot-body p{font-size:.85rem;min-height:3em}.media-shot audio{width:100%;height:36px}.shot-actions{display:flex;gap:10px;flex-wrap:wrap;margin-top:10px}.shot-actions button{font-size:.78rem}.final-output video{display:block;margin:20px auto;max-height:540px;max-width:100%;background:#171a1e;border-radius:8px}.final-placeholder{min-height:260px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:24px;background:var(--color-surface-raised);border-radius:8px;margin-top:20px}.final-placeholder>span{font:3rem var(--font-longform);color:var(--color-accent)}.final-output .muted{font-size:.8rem}.task-details summary{cursor:pointer;font-size:.85rem}.task-details article{padding:14px 0;border-top:1px solid var(--color-border);margin-top:12px;overflow-wrap:anywhere}.task-details article>div{display:flex;justify-content:space-between;gap:12px}.task-details strong{font-size:.82rem}.task-details small{font-size:.7rem}.task-details p{margin:6px 0;font-size:.8rem}.crew-member{display:flex;gap:12px;align-items:start;padding:16px 0;border-bottom:1px solid var(--color-border)}.crew-member:last-of-type{border-bottom:0}.crew-member>span{display:grid;place-items:center;flex:none;width:36px;height:40px;border-radius:6px;background:var(--color-surface-raised);font-family:var(--font-longform);color:var(--color-accent)}.crew-member strong{display:block;font-size:.84rem}.crew-member small{display:block;font-size:.72rem;color:var(--color-text-muted);margin-top:4px;overflow-wrap:anywhere}.crew-member .online{color:var(--color-accent)}.production-aside .production-card{padding:20px}.production-aside h2{font-size:1rem}.production-aside a{font-size:.77rem;color:var(--color-accent)}.production-aside .production-alert{font-size:.75rem}.decisions p{font-size:.8rem;color:var(--color-text-muted)}.decisions b{color:var(--color-text);display:block;margin-bottom:3px}.decisions small{font-size:.72rem;line-height:1.6;display:block}.history-toggle{display:flex;justify-content:space-between;width:100%;padding:0!important}.run-history{display:grid;gap:8px;margin-top:12px}.run-history button{text-align:left;padding:10px!important;white-space:normal}.run-history .selected{background:var(--color-surface-raised)}.run-history strong,.run-history small{display:block}.run-history strong{font-size:.82rem}.run-history small{font-size:.68rem;color:var(--color-text-muted);margin-top:5px}.loading{padding:60px;text-align:center}.production-studio button:disabled{opacity:.5;cursor:not-allowed}
@media(max-width:1200px){.production-studio{padding:24px}.production-layout{grid-template-columns:minmax(0,1fr) 250px;gap:16px}.production-steps small{display:none}.production-steps li{padding:16px 12px}.production-card{padding:20px}}
@media(max-width:960px){.production-layout{grid-template-columns:1fr}.production-aside{grid-template-columns:1fr 1fr}.production-aside>.production-card:first-child{grid-row:span 2}.creative-footer{flex-wrap:wrap}.media-shots{gap:12px}}
@media(max-width:600px){.production-studio{padding:16px}.production-heading{align-items:start;flex-wrap:wrap}.production-heading h1{font-size:1.5rem}.production-heading>.muted{font-size:.8rem}.production-steps{grid-template-columns:1fr 1fr;margin-bottom:16px}.production-steps li{border-bottom:1px solid var(--color-border)}.production-steps strong{font-size:.78rem}.production-card{padding:16px}.production-aside,.media-shots,.form-pair{grid-template-columns:1fr}.section-head{flex-wrap:wrap}.review-actions{position:static;flex-direction:column;align-items:stretch}.creative-footer button{width:100%}.shot-script{grid-template-columns:25px minmax(0,1fr);gap:8px}.source-saved{flex-wrap:wrap}.source-saved .status-chip{margin-left:0}.task-details article>div{flex-wrap:wrap}.source-drop{padding:16px}.production-steps li>span{font-size:.9rem}}
</style>
