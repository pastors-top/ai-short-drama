import type { Asset, TaskState } from './api'

export interface Run { taskId: string; state: TaskState; error?: string | null }

export interface ImageData {
  kind: 'image'; title: string; section?: string; prompt: string; promptSource?: { file: string; section: string; sha256: string } | null
  note?: string | null; provider: string; model: string; ratio: string; resolution: string; count: number
  runs: Run[]; assets: Asset[]; selectedAssetId?: string
}

export interface Segment {
  index: number; frames: number; seed?: number
  run?: Run; asset?: Asset; outFrame?: number
  /** FRAME_EXTRACT that produced this segment's first frame (segments after the first). */
  extract?: Run; firstFrame?: Asset; extractFrame?: number
  history: { run: Run; asset?: Asset }[]
}

export interface VideoData {
  kind: 'video'; title: string; shot?: string; prompt: string; seconds: number
  width: number; height: number; segments: Segment[]; auto: boolean
}

export interface AudioData {
  kind: 'audio'; title: string; text: string; style: string; offsetMs: number
  runs: Run[]; asset?: Asset; styleSource?: { file: string; sha256: string }
}

export interface RenderData { kind: 'render'; title: string; width: number; height: number; runs: Run[]; asset?: Asset }

export type NodeData = ImageData | VideoData | AudioData | RenderData

/** H3 envelope: 17k+5 frames up to 124 at 24 fps, sides multiple of 32, w*h <= 768*1344, w*h*frames <= 19,329,024. */
export const FPS = 24
export const MAX_PIXEL_FRAMES = 19_329_024
export const SIZE_PRESETS = [
  { id: 'smooth', label: '流畅 288×512（每段约 5.2 秒）', width: 288, height: 512 },
  { id: 'clear', label: '清晰 384×672（每段约 3.0 秒）', width: 384, height: 672 },
  { id: 'sharp', label: '高清 480×864（每段约 1.6 秒）', width: 480, height: 864 },
] as const

export function maxFrames(width: number, height: number): number {
  const limit = Math.min(124, Math.floor(MAX_PIXEL_FRAMES / (width * height)))
  return limit < 5 ? 0 : limit - ((limit - 5) % 17)
}

export function framesAtLeast(count: number, cap: number): number {
  const frames = Math.max(5, count + ((17 - ((count - 5) % 17)) % 17))
  return Math.min(frames, cap)
}

/** Splits a shot into H3 segments; every segment but the last uses the full per-segment budget. */
export function planSegments(seconds: number, width: number, height: number): number[] {
  const cap = maxFrames(width, height)
  if (!cap) return []
  const total = Math.max(5, Math.round(seconds * FPS))
  const plan: number[] = []
  let remaining = total
  while (remaining > 0) {
    const frames = remaining >= cap ? cap : framesAtLeast(remaining, cap)
    plan.push(frames)
    remaining -= frames
  }
  return plan
}

const SHOT_SIZES = ['大远景', '远景', '全景', '中景', '近景', '特写']

/** Shot prompt per the script-alignment rule: camera first, then the picture column, then the table's general requirements; nothing else. */
export function shotPrompt(camera: string, picture: string, requirements: string): string {
  const sentence = (s: string) => s.trim() && (/[。！？；.!?]$/.test(s.trim()) ? s.trim() : s.trim() + '。')
  let rest = camera
  const present = new Set<string>()
  for (const size of SHOT_SIZES) if (rest.includes(size)) { present.add(size); rest = rest.split(size).join('') }
  const avoid = present.size ? SHOT_SIZES.filter(s => !present.has(s)) : []
  if (camera.includes('固定')) avoid.push('镜头运动', '推拉摇移', '变焦')
  return [sentence(camera), sentence(picture), requirements.trim(), avoid.length ? 'Avoid: ' + avoid.join(', ') : '']
    .filter(Boolean).join('\n')
}

/** Resolves a script 首帧 key such as 场景·草铺 or 老周婆·正 to an image node title like "1.8 老周婆（正）". */
export function matchFirstFrame<T extends { title: string }>(key: string, candidates: T[]): T | undefined {
  const parts = key.replace(/^(场景|道具|人物|双人)·/, '').split('·').filter(Boolean)
  const orient = ['正', '侧', '背'].includes(parts[parts.length - 1] ?? '') ? parts.pop()! : null
  const chars = [...parts.join('')]
  if (!chars.length) return undefined
  const contains = (title: string) => { let i = 0; for (const c of title) if (c === chars[i]) i++; return i === chars.length }
  const hits = candidates.filter(c => contains(c.title) && (!orient || c.title.includes(`（${orient}）`))
    && (orient || !/（[侧背]）/.test(c.title)))
  return hits.sort((a, b) => Number(b.title.includes('（正）')) - Number(a.title.includes('（正）')) || a.title.length - b.title.length)[0]
}

/** Spoken lines of a script sound cell, merged per speaker in order. A quoted line without a speaker continues
 *  the previous speaker; effects (no speaker before any quote) are skipped. */
export function dialogueLines(sound: string): { speaker: string; text: string }[] {
  const result: { speaker: string; text: string }[] = []
  for (const part of sound.split(/<br\s*\/?>/i)) {
    const m = part.match(/^\s*(?:([^：:「」\s]{1,8})[：:])?\s*(.*)$/)!
    const speaker = m[1] ?? result[result.length - 1]?.speaker
    const text = [...m[2]!.matchAll(/「([^」]*)」/g)].map(q => q[1]!.trim()).join('')
    if (!speaker || !text) continue
    const last = result[result.length - 1]
    if (last?.speaker === speaker) last.text += text
    else result.push({ speaker, text })
  }
  return result
}

export function segmentUsableFrames(segment: Segment): number {
  return segment.outFrame ?? segment.asset?.frames ?? segment.frames
}

export function activeRun(runs: Run[]): Run | undefined {
  return runs.find(r => !['SUCCEEDED', 'FAILED', 'CANCELLED'].includes(r.state))
}

export const STATE_LABEL: Record<string, string> = {
  QUEUED: '排队中', RUNNING: '生成中', UPLOADING: '上传中', CANCEL_REQUESTED: '取消中', SUCCEEDED: '完成',
  FAILED: '失败', CANCELLED: '已取消', CREATED: '已提交', VALIDATING: '校验中', RETRY_WAIT: '等待重试', PROVISIONING: '准备中',
}
