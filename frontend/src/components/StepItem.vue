<script setup>
// 轨迹步骤分发渲染（T-F3 收口）：思考/工具观察行移入 TurnList 折叠面板，本组件只渲染
// **持久结果面**——历史提问静态卡（option.request；挂起中的活卡由页面下方 OptionAsk
// 接管，TurnList 负责去重）、结论气泡（final/finish 打字机）、报告卡、安全/护栏横幅、
// 补充回执、切换标记。agent 的正式表达只有轮末总结与结果事件。
import TypewriterText from './TypewriterText.vue'
import SvgIcon from './SvgIcon.vue'

defineProps({
  step: { type: Object, required: true },
  animate: { type: Boolean, default: true },   // T-G2：false=历史步骤，打字机即完
  sid: { type: String, default: null }         // T-G3：本会话 id——报告卡「查看本会话报告」直达
})
</script>

<template>
  <div v-if="step.type === 'agent.final' || step.type === 'finish'" class="msg-agent">
    <typewriter-text :text="step.text" :animate="animate" />
  </div>

  <!-- 历史提问卡（静态，非交互）：问题+选项留档；紧随其后的 user.echo 气泡即用户答复 -->
  <div v-else-if="step.type === 'option.request'" class="card stack" style="padding:11px 13px">
    <div class="row" style="gap:7px;align-items:flex-start">
      <svg-icon name="user" style="flex:none" />
      <b style="font-size:13.5px;white-space:pre-line;font-weight:600">{{ step.prompt }}</b>
    </div>
    <div v-if="step.options?.length" class="faint" style="line-height:1.9">
      <div v-for="o in step.options" :key="o.id">· {{ o.label }}<template v-if="o.sublabel">（{{ o.sublabel }}）</template></div>
    </div>
    <div v-if="step.input_hint" class="faint">可直接输入：{{ step.input_hint }}</div>
  </div>

  <!-- 工具触发的结构化事件 -->
  <div v-else-if="step.type === 'report.ready'" class="card spread">
    <div>
      <div class="h2">体检报告已就绪</div>
      <div class="muted">总分 {{ step.score }} 分（{{ step.band }}）<template v-if="step.major_count"> · 重大项 {{ step.major_count }} 个</template></div>
    </div>
    <!-- Q2-b：带 sid 直达这份报告（历史会话的报告不再被最新报告挤掉入口） -->
    <router-link :to="sid ? `/report?sid=${sid}` : '/report'" class="btn">查看本会话报告</router-link>
  </div>
  <!-- 补充回执步骤不再单独渲染（2026-12-07 用户裁定）：补充值由 user.echo 用户气泡
       以中文口径承载（「补充楼层：6/18」）；报告页的数据口径标注不变 -->
  <div v-else-if="step.type === 'deal.switched'" class="row" style="padding:2px 4px">
    <span class="chip a">已切换到{{ step.deal === 'rent' ? '租房' : '买房' }}模式</span>
  </div>
  <div v-else-if="step.type === 'turn.cancelled'" class="row" style="padding:2px 4px">
    <span class="chip gap">已手动停止</span>
  </div>

  <!-- 辅助型：漏斗拒绝 / 护栏 / 安全防线（如实展示，不静默） -->
  <div v-else-if="step.type === 'funnel.reject'" class="banner warn">
    漏斗把关：{{ step.reason }}
  </div>
  <div v-else-if="step.type === 'guard'" class="banner warn">
    护栏收轮：{{ step.reason }}
  </div>
  <div v-else-if="step.type === 'security.gate'" class="banner warn">
    安全边界：{{ step.verdict === 'harmful'
      ? '该请求超出安全范围，已被拒绝' : '该问题超出购房/租房话题范围，已引导回正题' }}
  </div>
  <div v-else-if="step.type === 'security.trip'" class="banner warn">
    输出审查：{{ step.kind === 'canary_leak'
      ? '拦截到内部信息外发企图，内容已替换' : '未溯源分值已隐去，以工具计算结果为准' }}
  </div>
</template>
