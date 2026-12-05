export type CustomVisualStyle = { name: string; baseStyleId: string; prompt: string; negativePrompt: string }
export type VisualStyleDraft = { styleId: string; customStyle?: CustomVisualStyle }
export type VisualStyleOption = { styleId: string; label: string; ready?: boolean; reason?: string | null; imageModel?: string | null; qualityStatus?: string | null }
export const builtinStyles: VisualStyleOption[] = [
  { styleId: 'chinese_ancient_donghua', label: '国漫古风' },
  { styleId: 'cinematic_realism', label: '电影写实' },
  { styleId: 'chinese_3d', label: '中国风 3D' },
  { styleId: 'chinese_2d', label: '中国风 2D' },
]
export const exampleCustomStyle = (): CustomVisualStyle => ({ name: '国风半写实 3D', baseStyleId: 'chinese_3d', prompt: 'traditional Chinese costumes, expressive faces', negativePrompt: 'deformed anatomy, text, watermark' })
export const draftFromStyle = (style: { styleId: string; customStyle?: CustomVisualStyle | null }): VisualStyleDraft => ({ styleId: style.styleId, ...(style.styleId === 'custom' ? { customStyle: { ...(style.customStyle || exampleCustomStyle()) } } : {}) })
export const validVisualStyle = (draft: VisualStyleDraft) => draft.styleId !== 'custom' || !!(draft.customStyle?.name.trim() && draft.customStyle?.prompt.trim() && draft.customStyle?.baseStyleId)
export const cleanVisualStyle = (draft: VisualStyleDraft): VisualStyleDraft => draft.styleId === 'custom' && draft.customStyle ? { styleId: 'custom', customStyle: { ...draft.customStyle, name: draft.customStyle.name.trim(), prompt: draft.customStyle.prompt.trim(), negativePrompt: draft.customStyle.negativePrompt.trim() } } : { styleId: draft.styleId }
