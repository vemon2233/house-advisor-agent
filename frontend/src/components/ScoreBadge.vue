<script setup>
// 带符号分值（无红黄绿灯口径：正负用绿/红强调色，0/缺口中性灰）。
import { computed } from 'vue'

const props = defineProps({
  score: { type: Number, required: true },
  max: { type: Number, required: true },
  gap: { type: Boolean, default: false }
})
const cls = computed(() => {
  if (props.gap || props.score === null) return ''
  if (props.score >= props.max) return 'pos'
  if (props.score <= 0) return 'neg'
  return ''
})
const text = computed(() => {
  if (props.gap || props.score === null) return '—（缺口）'
  const sign = props.score > 0 ? '+' : ''
  return `${sign}${props.score}/${props.max}`
})
</script>

<template>
  <span class="score" :class="cls">{{ text }}</span>
</template>
