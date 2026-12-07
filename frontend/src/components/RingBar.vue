<script setup>
// 四环进度（带符号分值呈现；数据不足环如实显示「数据不足」，无灯色）。
const props = defineProps({
  rings: { type: Array, required: true }   // [{ring, name, rate, insufficient}]
})
</script>

<template>
  <div class="ringbar">
    <div v-for="r in rings" :key="r.ring" class="cell">
      <div class="n">{{ r.name }}</div>
      <div class="r">{{ r.insufficient || r.rate === null ? '数据不足' : r.rate + '%' }}</div>
      <!-- T-G3 花盆反馈⑧：标签自带覆盖度（ring.progress 流式步骤无 coverage 字段则不显） -->
      <div v-if="r.coverage != null" class="c">覆盖 {{ (r.coverage * 100).toFixed(0) }}%</div>
    </div>
  </div>
</template>
