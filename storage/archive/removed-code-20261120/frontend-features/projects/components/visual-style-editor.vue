<script setup lang="ts">
import { computed } from 'vue'
import { builtinStyles, exampleCustomStyle, type VisualStyleDraft, type VisualStyleOption } from './visual-style'
const props = defineProps<{ modelValue: VisualStyleDraft; options?: VisualStyleOption[]; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: VisualStyleDraft] }>()
const options = computed(() => props.options?.length ? props.options : [...builtinStyles, { styleId: 'custom', label: '自定义风格' }])
const selected = computed(() => options.value.find(option => option.styleId === (props.modelValue.styleId === 'custom' ? props.modelValue.customStyle?.baseStyleId : props.modelValue.styleId)))
function select(event: Event) { const styleId = (event.target as HTMLSelectElement).value; emit('update:modelValue', styleId === 'custom' ? { styleId, customStyle: props.modelValue.customStyle || exampleCustomStyle() } : { styleId }) }
function field(key: string, event: Event) { emit('update:modelValue', { ...props.modelValue, customStyle: { ...(props.modelValue.customStyle || exampleCustomStyle()), [key]: (event.target as HTMLInputElement).value } }) }
function example() { emit('update:modelValue', { styleId: 'custom', customStyle: exampleCustomStyle() }) }
</script>
<template>
  <div class="visual-editor">
    <label>视觉风格<select :value="modelValue.styleId" :disabled="disabled" @change="select"><option v-for="item in options" :key="item.styleId" :value="item.styleId">{{ item.label }}{{ item.ready === false ? ' · 未就绪' : '' }}</option></select></label>
    <p class="description">统一人物、场景和视频的画面风格，与小说和剧本文风分别设置。</p>
    <p v-if="selected?.ready === false" class="description">视觉生成尚未就绪：{{ selected.reason || '缺少兼容的图像模型。' }}</p>
    <p v-if="selected?.qualityStatus === 'UNVERIFIED'" class="description">实际画风需要查看首帧后确认。</p>
    <button type="button" class="secondary example" :disabled="disabled" @click="example">使用国风半写实 3D 示例</button>
    <template v-if="modelValue.styleId === 'custom' && modelValue.customStyle">
      <label>风格名称<input :value="modelValue.customStyle.name" maxlength="80" required :disabled="disabled" placeholder="例如：国风半写实 3D" @input="field('name', $event)"></label>
      <label>基础画风<select :value="modelValue.customStyle.baseStyleId" :disabled="disabled" @change="field('baseStyleId', $event)"><option v-for="item in builtinStyles" :key="item.styleId" :value="item.styleId">{{ item.label }}</option></select></label>
      <label>统一画面描述<textarea :value="modelValue.customStyle.prompt" maxlength="2000" required rows="3" :disabled="disabled" placeholder="描述人物、场景和光影等共同的视觉特点" @input="field('prompt', $event)"></textarea></label>
      <p class="description">描述尽量简短；当前生图模型对英文关键词支持更好，超出模型长度会提示缩短。</p>
      <label>排除项（可选）<textarea :value="modelValue.customStyle.negativePrompt" maxlength="1000" rows="2" :disabled="disabled" placeholder="例如：人物变形、画面文字、水印" @input="field('negativePrompt', $event)"></textarea></label>
      <p class="description">排除项主要用于生图；视频通过参考图和统一画面描述继承风格。</p>
    </template>
  </div>
</template>
<style scoped>
.visual-editor{display:grid;gap:10px}.visual-editor label{display:grid;gap:6px;font-size:13px;font-weight:500;margin:0}.visual-editor input,.visual-editor select,.visual-editor textarea{width:100%;min-width:0;margin:0;font:inherit}.visual-editor textarea{resize:vertical;line-height:1.6}.description{font-size:12px;line-height:1.7;color:var(--color-text-muted);margin:0}.example{justify-self:start;font-size:12px}
</style>
