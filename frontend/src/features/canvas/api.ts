import { apiFetch, responseError } from '@/shared/api/client'

export type TaskState = 'CREATED' | 'VALIDATING' | 'QUEUED' | 'PROVISIONING' | 'RUNNING' | 'UPLOADING' | 'RETRY_WAIT' | 'CANCEL_REQUESTED' | 'SUCCEEDED' | 'FAILED' | 'CANCELLED'
export type TaskType = 'IMAGE_GENERATE' | 'VIDEO' | 'FRAME_EXTRACT' | 'AUDIO_TTS' | 'CANVAS_RENDER'

export interface Asset {
  id: string; taskId: string | null; index: number; kind: 'IMAGE' | 'VIDEO' | 'AUDIO' | 'RENDER'
  sha256: string; mediaType: string; width: number | null; height: number | null; frames: number | null
  durationMs: number | null; metadata: Record<string, unknown>; url: string; createdAt: string
}
export interface Task {
  id: string; projectId: string; type: TaskType; state: TaskState; attempt: number
  parameters: Record<string, unknown>; result: Record<string, unknown> | null; error: string | null; assets: Asset[]
}
export interface ProviderModel {
  provider: string; providerLabel: string; model: string; modelLabel: string
  maxCount: number; maxReferences: number; ratios: string[]; prices: Record<string, number>
}
export interface PromptEntry {
  section: string; title: string; group: string; usedFor: string; status: 'READY' | 'NEEDS_PROMPT'
  prompt: string | null; note: string | null; base: string | null; replacement?: string | null; ratio: string
  source: { file: string; section: string; sha256: string } | null
}
export interface Keyframe { shot: string; references: string[]; referenceText: string; composition: string }
export interface Shot { shot: string; segment: string; seconds: number | null; camera: string; picture: string; sound: string; firstFrame: string }
export interface Voice { character: string; style: string; file: string; sha256: string }
export interface Drama { name: string; files: { path: string; name: string; kind: 'PROMPTS' | 'SCRIPT' | 'OTHER' }[] }

export const FINISHED: TaskState[] = ['SUCCEEDED', 'FAILED', 'CANCELLED']

export class CreditConfirmation extends Error {
  constructor(public estimatedCredits: number, message: string) { super(message) }
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(path, init)
  if (!response.ok) throw await responseError(response)
  return response.json() as Promise<T>
}

export const canvasApi = {
  load: (project: string) => json<{ revision: number; document: { nodes: unknown[]; edges: unknown[] } }>(`/api/v1/projects/${project}/canvas`),
  async save(project: string, revision: number, document: unknown): Promise<number> {
    const r = await json<{ revision: number }>(`/api/v1/projects/${project}/canvas`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ revision, document }) })
    return r.revision
  },
  project: (project: string) => json<{ id: string; name: string }>(`/api/v1/projects/${project}`),
  providers: () => json<{ creditConfirmThreshold: number; models: ProviderModel[] }>('/api/v1/image-providers'),
  workers: () => json<{ workerId: string; status: string; capabilities: { types: string[]; providers: string[] }; lastSeenAt: string }[]>('/api/v1/workers'),
  async createTask(project: string, type: TaskType, parameters: Record<string, unknown>): Promise<Task> {
    const response = await apiFetch(`/api/v1/projects/${project}/tasks`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() },
      body: JSON.stringify({ type, parameters }) })
    if (response.status === 409) {
      const body = await response.clone().json().catch(() => ({}))
      if (body.code === 'CREDIT_CONFIRMATION_REQUIRED') throw new CreditConfirmation(Number(body.estimatedCredits), body.message)
    }
    if (!response.ok) throw await responseError(response)
    return response.json()
  },
  tasks: (project: string, ids: string[]) => json<Task[]>(`/api/v1/projects/${project}/tasks?ids=${ids.join(',')}`),
  cancel: (id: string) => json<Task>(`/api/v1/tasks/${id}/cancel`, { method: 'POST' }),
  assets: (project: string) => json<Asset[]>(`/api/v1/projects/${project}/assets`),
  importImage(project: string, file: File): Promise<Asset> {
    const body = new FormData()
    body.append('file', file)
    return json<Asset>(`/api/v1/projects/${project}/assets`, { method: 'POST', body })
  },
  library: () => json<Drama[]>('/api/v1/library'),
  prompts: (path: string) => json<{ entries: PromptEntry[]; keyframes: Keyframe[] }>(`/api/v1/library/prompts?path=${encodeURIComponent(path)}`),
  shots: (path: string) => json<{ shots: Shot[]; requirements: string }>(`/api/v1/library/shots?path=${encodeURIComponent(path)}`),
  voices: (drama: string) => json<Voice[]>(`/api/v1/library/voices?drama=${encodeURIComponent(drama)}`),
}
