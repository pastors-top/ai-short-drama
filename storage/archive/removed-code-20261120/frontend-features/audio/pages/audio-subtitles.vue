<script setup lang="ts">
import { ref, watch, onBeforeUnmount } from 'vue'
import { useRoute } from 'vue-router'
import { apiFetch, authMessage } from '@/shared/api/client'
type Kind = 'AUDIO_TTS' | 'AUDIO_ASR'
type Task = { id:string; state:string; attempt:number; error:unknown; assetId?:string; result?:unknown }
type VoiceVersion = { id:string; projectId:string; characterId:string; version:number; parentId:string|null; voiceId:string; settings:unknown }
const route=useRoute(), projectId=ref(typeof route.query.projectId==='string'?route.query.projectId:'')
const voice=ref(''), text=ref(''), assetId=ref(''), error=ref(''), busy=ref(false), loadingVoices=ref(false)
const voices=ref<VoiceVersion[]>([])
const audioUrl=ref('')
const tasks=ref<Partial<Record<Kind,Task>>>({}), polling=ref<Partial<Record<Kind,boolean>>>({})
const labels:Record<string,string>={CREATED:'已创建',VALIDATING:'验证中',QUEUED:'排队中',RUNNING:'处理中',UPLOADING:'上传中',RETRY_WAIT:'等待重试',SUCCEEDED:'已完成',FAILED:'失败',CANCELLED:'已取消'}
const keys:Partial<Record<Kind,string>>={}
let controller=new AbortController(), timers:Partial<Record<Kind,ReturnType<typeof setTimeout>>>={}, generation=0
const pollGeneration:Record<Kind,number>={AUDIO_TTS:0,AUDIO_ASR:0}
const active=(task?:Task)=>!!task&&!['SUCCEEDED','FAILED','CANCELLED'].includes(task.state)
function stop(){controller.abort();Object.values(timers).forEach(clearTimeout);timers={};polling.value={};generation++;if(audioUrl.value){URL.revokeObjectURL(audioUrl.value);audioUrl.value=''}}
function pause(type:Kind){clearTimeout(timers[type]);polling.value[type]=false;pollGeneration[type]++}
function display(value:unknown){return typeof value==='string'?value:JSON.stringify(value,null,2)}
async function request<T>(path:string,init:RequestInit={}):Promise<T>{const response=await apiFetch(path,{...init,signal:controller.signal});if(!response.ok)throw new Error(authMessage(response.status));return response.json() as Promise<T>}
async function loadVoices(){
  if(!projectId.value.trim())return
  const run=generation; loadingVoices.value=true
  try{const rows=await request<VoiceVersion[]>(`/api/v1/audio/versions/voices?projectId=${encodeURIComponent(projectId.value.trim())}`);if(run===generation)voices.value=rows}
  catch(e){if(run===generation)error.value=`读取音色列表失败：${e instanceof Error?e.message:String(e)}`}
  finally{if(run===generation)loadingVoices.value=false}
}
async function play(assetId:string){
  const run=generation; error.value=''
  try{
    const grant=await request<{url:string;token:string}>(`/api/v1/projects/${encodeURIComponent(projectId.value.trim())}/audio-assets/${encodeURIComponent(assetId)}/access`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({purpose:'preview'})})
    const response=await fetch(grant.url,{headers:{Authorization:`Bearer ${grant.token}`},signal:controller.signal,cache:'no-store',redirect:'error',credentials:'omit'})
    if(!response.ok || response.headers.get('Content-Type')?.split(';')[0] !== 'audio/wav') throw new Error('播放服务拒绝访问或返回了错误的文件类型')
    const blob=await response.blob(); if(run!==generation)return
    if(audioUrl.value) URL.revokeObjectURL(audioUrl.value)
    audioUrl.value=URL.createObjectURL(blob)
  }catch(e){ if(run===generation) error.value=`音频访问失败：${e instanceof Error?e.message:String(e)}` }
}
async function poll(type:Kind,id:string,run:number){
 const pollRun=pollGeneration[type];clearTimeout(timers[type]);polling.value[type]=true
 try{const task=await request<Task>(`/api/v1/slice/tasks/${encodeURIComponent(id)}`);if(run!==generation||pollRun!==pollGeneration[type]||!polling.value[type])return;tasks.value[type]=task
 if(type==='AUDIO_TTS'&&task.state==='SUCCEEDED'&&task.assetId && assetId.value!==task.assetId){assetId.value=task.assetId;delete keys.AUDIO_ASR}
 if(active(task))timers[type]=setTimeout(()=>void poll(type,id,run),2000);else polling.value[type]=false
 }catch(e){if(run===generation&&pollRun===pollGeneration[type]&&polling.value[type]){polling.value[type]=false;error.value=`查询失败：${e instanceof Error?e.message:String(e)}。可重新查询。`}}
}
async function submit(type:Kind){
 if(busy.value||active(tasks.value[type]))return
 const project=projectId.value.trim(), parameters=type==='AUDIO_TTS'?{voiceVersionId:voice.value.trim(),text:text.value}:{assetId:assetId.value.trim()}
 if(!project||(type==='AUDIO_TTS'?(!voice.value.trim()||!text.value.trim()):!assetId.value.trim()))return
 busy.value=true;error.value='';const run=generation;keys[type]||=crypto.randomUUID()
 try{const task=await request<Task>('/api/v1/slice/tasks',{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':keys[type]!},body:JSON.stringify({projectId:project,type,parameters})});if(run!==generation)return;delete keys[type];tasks.value[type]=task;void poll(type,task.id,run)}catch(e){if(run===generation)error.value=`提交失败：${e instanceof Error?e.message:String(e)}。相同内容重试将沿用请求标识。`}finally{if(run===generation)busy.value=false}
}
function edit(type:Kind){delete keys[type]}
function recheck(type:Kind){const task=tasks.value[type];if(task){error.value='';void poll(type,task.id,generation)}}
watch(projectId,()=>{stop();controller=new AbortController();tasks.value={};assetId.value='';voice.value='';voices.value=[];error.value='';busy.value=false;loadingVoices.value=false;delete keys.AUDIO_TTS;delete keys.AUDIO_ASR;if(projectId.value.trim())void loadVoices()},{immediate:true})
watch(()=>route.query.projectId,value=>{projectId.value=typeof value==='string'?value:''})
onBeforeUnmount(stop)
</script>
<template>
<main class="bento-grid">
<section class="bento-card bento-card--lg panel"><div><p class="eyebrow">音频与字幕</p><h1 class="bento-card__title">配音与语音识别</h1><p class="bento-card__meta">使用已配置的音色生成语音，或识别现有音频。</p></div><p v-if="!projectId" role="alert">请先<router-link to="/projects">选择项目</router-link>。</p><p v-if="error" role="alert">{{ error }}</p></section>
<section v-if="projectId" class="bento-card bento-card--lg panel"><div><p class="eyebrow">1 · 配音</p><h2 class="bento-card__title">生成语音</h2></div><p v-if="loadingVoices" role="status">正在读取音色…</p><p v-else-if="!voices.length" class="bento-card__meta">当前项目没有可用音色版本。音色版本需通过平台接口预先配置；此页面尚不支持创建。<router-link to="/settings">查看接口规范 →</router-link></p>
<label for="voice">音色<select aria-label="音色" id="voice" v-model="voice" :disabled="busy || active(tasks.AUDIO_TTS) || !voices.length" @change="edit('AUDIO_TTS')"><option value="">请选择音色</option><option v-for="item in voices" :key="item.id" :value="item.id">{{ item.voiceId }} · 版本 {{ item.version }}</option></select></label><label for="text">配音文本<textarea id="text" v-model="text" rows="6" :disabled="busy || active(tasks.AUDIO_TTS)" @input="edit('AUDIO_TTS')" /></label><div><button :disabled="busy || !voice.trim() || !text.trim() || active(tasks.AUDIO_TTS)" @click="submit('AUDIO_TTS')">{{ busy ? '提交中…' : '生成语音' }}</button></div>
<div v-if="tasks.AUDIO_TTS" class="result" role="status"><strong>合成：{{ labels[tasks.AUDIO_TTS.state] || tasks.AUDIO_TTS.state }}</strong><p v-if="tasks.AUDIO_TTS.error">{{ display(tasks.AUDIO_TTS.error) }}</p><div class="actions"><button v-if="tasks.AUDIO_TTS.assetId" @click="play(tasks.AUDIO_TTS.assetId)">加载播放</button><button v-if="polling.AUDIO_TTS" class="quiet" @click="pause('AUDIO_TTS')">停止查询</button><button v-else class="quiet" @click="recheck('AUDIO_TTS')">重新查询</button></div><p v-if="tasks.AUDIO_TTS.state === 'SUCCEEDED' && !tasks.AUDIO_TTS.assetId">任务完成，但服务端未返回资产 ID。</p><audio v-if="audioUrl" :src="audioUrl" controls /><details><summary>任务详情</summary><p>任务 {{ tasks.AUDIO_TTS.id }} · 第 {{ tasks.AUDIO_TTS.attempt }} 次尝试</p><p v-if="tasks.AUDIO_TTS.assetId">音频资产 {{ tasks.AUDIO_TTS.assetId }}</p></details></div></section>
<section v-if="projectId" class="bento-card bento-card--lg panel"><div><p class="eyebrow">2 · 识别</p><h2 class="bento-card__title">语音识别</h2><p class="bento-card__meta">生成的语音会自动填入，也可输入当前项目已有音频资产 ID。</p></div><label for="asset">音频资产 ID<input id="asset" v-model="assetId" :disabled="busy || active(tasks.AUDIO_ASR)" @input="edit('AUDIO_ASR')"></label><div><button :disabled="busy || !assetId.trim() || active(tasks.AUDIO_ASR)" @click="submit('AUDIO_ASR')">{{ busy ? '提交中…' : '识别语音' }}</button></div><div v-if="tasks.AUDIO_ASR" class="result" role="status"><strong>识别：{{ labels[tasks.AUDIO_ASR.state] || tasks.AUDIO_ASR.state }}</strong><p v-if="tasks.AUDIO_ASR.error">{{ display(tasks.AUDIO_ASR.error) }}</p><details v-if="tasks.AUDIO_ASR.state === 'SUCCEEDED' && tasks.AUDIO_ASR.result" open><summary>识别结果</summary><pre>{{ display(tasks.AUDIO_ASR.result) }}</pre></details><div class="actions"><button v-if="polling.AUDIO_ASR" class="quiet" @click="pause('AUDIO_ASR')">停止查询</button><button v-else class="quiet" @click="recheck('AUDIO_ASR')">重新查询</button></div><details><summary>任务详情</summary><p>任务 {{ tasks.AUDIO_ASR.id }} · 第 {{ tasks.AUDIO_ASR.attempt }} 次尝试</p></details></div><p class="bento-card__meta">识别结果不会自动保存为字幕版本；字幕版本接口可在设置页的接口规范中查看。</p></section>
</main>
</template>
<style scoped>
@import '@/shared/styles/tokens.css'; @import '@/shared/styles/bento.css';
.panel { gap:var(--space-4); } label { display:grid; gap:var(--space-2); } input,select,textarea { display:block; width:100%; box-sizing:border-box; font:inherit; } textarea { resize:vertical; } .result { display:grid; gap:var(--space-3); border-top:1px solid var(--color-border); padding-top:var(--space-4); overflow-wrap:anywhere; }.actions { display:flex; gap:var(--space-3); flex-wrap:wrap; } pre { white-space:pre-wrap; overflow-wrap:anywhere; } summary { cursor:pointer; }
</style>
