<script setup>
// 打字机渲染：agent.thought / agent.final 的逐字浮现（SSE 逐步即时推送；打字机是渲染职责）。
// T-G2 历史即完：animate=false（恢复/回看的历史步骤）直接全文显示，不做逐字动画。
import { onBeforeUnmount, ref, watch } from 'vue'

const props = defineProps({
  text: { type: String, default: '' },
  speed: { type: Number, default: 28 },   // ms/字
  animate: { type: Boolean, default: true }
})
const shown = ref('')
const full = ref(false)
let timer = null

function play (t) {
  clearInterval(timer)
  shown.value = ''
  full.value = false
  if (!t || !props.animate) { shown.value = t; full.value = true; return }
  let i = 0
  timer = setInterval(() => {
    i += 1
    shown.value = t.slice(0, i)
    if (i >= t.length) { clearInterval(timer); full.value = true }
  }, props.speed)
}

watch(() => props.text, play, { immediate: true })
onBeforeUnmount(() => clearInterval(timer))
defineExpose({ skip: () => { clearInterval(timer); shown.value = props.text; full.value = true } })
</script>

<template>
  <span class="typewriter" @click="skip">
    <span>{{ shown }}</span><span v-if="!full" class="cursor" />
  </span>
</template>
