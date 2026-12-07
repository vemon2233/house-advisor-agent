<script setup>
// 挂起提问的选项卡（点选即确认）。三种形态（2026-12-06 交互三件套）：
// ① 多选定调卡（multi）：关注主题勾选 + 确认（自带 direct=直接荐盘熔断入口）；
// ② 单选卡（消歧等硬确认）：点选即回传，无跳过入口；
// ③ 普通提问卡：点选/输入之外，常驻 [跳过此题] [停止询问，立即查询] 胶囊——
//    控制权交给用户，后端计数降频。
import { ref } from 'vue'
import SvgIcon from './SvgIcon.vue'

const props = defineProps({
  ask: { type: Object, required: true },
  disabled: { type: Boolean, default: false }
})
const emit = defineEmits(['pick', 'confirm-multi', 'skip', 'force'])
const picked = ref([])

function toggle (id) {
  const i = picked.value.indexOf(id)
  i >= 0 ? picked.value.splice(i, 1) : picked.value.push(id)
}
</script>

<template>
  <div class="card stack">
    <div class="row" style="gap:7px;align-items:flex-start">
      <svg-icon name="user" />
      <b style="font-size:14px;white-space:pre-line;font-weight:600">{{ ask.prompt }}</b>
    </div>

    <!-- 多选定调卡：勾选 + 确认 -->
    <template v-if="ask.multi">
      <button v-for="o in ask.options" :key="o.id" class="opt"
              :disabled="disabled" @click="toggle(o.id)">
        <span class="box" :class="{ on: picked.includes(o.id) }">
          <svg-icon v-if="picked.includes(o.id)" name="send" style="width:10px;height:10px" />
        </span>
        <span style="flex:1">
          <div>{{ o.label }}</div>
          <div v-if="o.sublabel" class="faint">{{ o.sublabel }}</div>
        </span>
      </button>
      <button class="btn" style="width:100%" :disabled="disabled || !picked.length"
              @click="emit('confirm-multi', picked.slice())">
        确认关注方向（已选 {{ picked.length }}）
      </button>
    </template>

    <!-- 单选卡 -->
    <template v-else>
      <div class="opts">
        <button v-for="o in ask.options" :key="o.id" class="opt"
                :disabled="disabled" @click="emit('pick', o.id)">
          <span class="dot" />
          <span style="flex:1">
            <div>{{ o.label }}</div>
            <div v-if="o.sublabel" class="faint">{{ o.sublabel }}</div>
          </span>
        </button>
      </div>
      <!-- 控制权胶囊：硬确认（消歧）不提供跳过 -->
      <div v-if="ask.kind !== 'disambiguation'" class="row" style="gap:8px">
        <button class="chip gap" style="border:none;cursor:pointer;padding:6px 10px"
                :disabled="disabled" @click="emit('skip')">跳过此题</button>
        <button class="chip b" style="border:none;cursor:pointer;padding:6px 10px"
                :disabled="disabled" @click="emit('force')">停止询问，立即查询</button>
      </div>
      <div v-if="ask.input_hint" class="faint">可直接输入：{{ ask.input_hint }}</div>
    </template>
  </div>
</template>
