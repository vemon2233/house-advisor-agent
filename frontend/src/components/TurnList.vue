<script setup>
// 轮次分组渲染（T-F3 三段式）：用户气泡（user.echo）→ 思考过程折叠面板 → 结果内容。
// 面板内：thought / tool_call / observation（过程行）；面板外持久：提问卡（历史静态卡
// 由 StepItem 渲染，挂起中的活卡在页面下方 OptionAsk）、结论气泡、四环进度卡、报告卡、
// 安全/护栏横幅、补充回执、切换标记。
// 折叠态规则（质询定案④⑤）：思考中（最后一轮 + live）自动展开实时流入，头部 spinner
// 「思考中…」；轮末（live=false）自动收起成一行「思考过程 · N 步」；手动展开过的面板
// 保持用户选择不被自动收起。恢复会话（无 live）默认全收起。
import { computed, ref } from 'vue'
import RingBar from './RingBar.vue'
import StepItem from './StepItem.vue'
import SvgIcon from './SvgIcon.vue'

const props = defineProps({
  steps: { type: Array, required: true },
  live: { type: Boolean, default: false },            // 流式中（最后一轮自动展开）
  activeAskId: { type: String, default: null },       // 挂起中的提问 id（其 option.request
                                                      // 步骤跳过——活卡在下方渲染，防双显）
  sid: { type: String, default: null }                // 本会话 id（报告卡直达，T-G3）
})

const INNER = new Set(['agent.thought', 'agent.tool_call', 'agent.observation'])
const TOOL_ZH = {
  search_communities: '小区检索', query_data: '查表', compute_checkup: '体检评分',
  make_report: '生成报告', ask_human: '提问', search_candidates: '候选检索',
  finish: '收尾', switch_deal: '切换模式', list_tables: '浏览数据目录',
  get_table_schema: '看表结构'
}

const turns = computed(() => {
  const out = []
  let cur = null
  for (const s of props.steps) {
    if (s.type === 'user.echo') {
      cur = { echo: s, inner: [], outer: [] }
      out.push(cur)
    } else {
      if (!cur) { cur = { echo: null, inner: [], outer: [] }; out.push(cur) }  // 旧会话无 echo 的兼容头组
      ;(INNER.has(s.type) ? cur.inner : cur.outer).push(s)
    }
  }
  return out
})

// 挂起中的 option.request 不在历史里重复渲染（活卡接管）
const shownOuter = (t) => t.outer.filter((s) => !(s.type === 'option.request' && s.ask_id === props.activeAskId))

function groupRings (steps) {
  const out = []
  for (const s of steps) {
    const last = out[out.length - 1]
    if (s.type === 'ring.progress') {
      if (last && last.kind === 'rings') last.steps.push(s)
      else out.push({ kind: 'rings', steps: [s] })
    } else {
      out.push({ kind: 'one', step: s })
    }
  }
  return out
}

const opened = ref(new Set())                          // 手动展开的面板集合（用户选择保持）
// T-G2 历史即完：判据=步骤**挂载瞬间**本槽是否在流（live）。恢复会话是整表替换
// c.steps（_restoreOne 赋新数组），挂载时刻快照会误判成“全新”——而恢复发生时
// busyHere=false，用 live 判定天然正确；后台槽（keep-alive 缓存页）流入的步骤同样
// 不播动画（live 是本槽视角）。动画只在挂载时启动一次，live 后续翻转不重播。
function toggle (i) {
  const s = new Set(opened.value)
  s.has(i) ? s.delete(i) : s.add(i)
  opened.value = s
}
const isLast = (i) => i === turns.value.length - 1
function openState (i) {
  if (opened.value.has(i)) return true
  return isLast(i) && props.live                       // 思考中自动展开；轮末自动收起
}
</script>

<template>
  <div v-for="(t, i) in turns" :key="t.echo ? t.echo.seq : `h${i}`" class="turn">
    <div v-if="t.echo" class="msg-user">{{ t.echo.text }}</div>
    <!-- live 轮面板即时出现（用户反馈修复）：不等首个思考步骤——发送后 spinner 立即
         可见，步骤到达后流入；轮末（live=false）若无过程步骤则整块消失不留空壳 -->
    <div v-if="t.inner.length || (isLast(i) && live)" class="think" :class="{ open: openState(i) }">
      <button class="think-head" @click="toggle(i)">
        <svg-icon v-if="isLast(i) && live" name="loader" class="spin" />
        <svg-icon v-else name="chev" class="chev" />
        <span v-if="isLast(i) && live">{{ t.inner.length ? `思考中…（已 ${t.inner.length} 步）` : '思考中…' }}</span>
        <span v-else>思考过程 · {{ t.inner.length }} 步</span>
      </button>
      <div v-if="openState(i) && t.inner.length" class="think-body">
        <div v-for="s in t.inner" :key="s.seq" class="think-row">
          <template v-if="s.type === 'agent.thought'">{{ s.text }}</template>
          <template v-else-if="s.type === 'agent.tool_call'">调用 {{ TOOL_ZH[s.name] || s.name }}</template>
          <template v-else>└ {{ s.summary }}{{ s.ok === false ? '（未执行/失败）' : '' }}</template>
        </div>
      </div>
    </div>
    <template v-for="g in groupRings(shownOuter(t))" :key="g.kind === 'rings' ? `r${g.steps[0].seq}` : g.step.seq">
      <div v-if="g.kind === 'rings'" class="card"><ring-bar :rings="g.steps" /></div>
      <step-item v-else :step="g.step" :animate="live" :sid="sid" />
    </template>
  </div>
</template>
