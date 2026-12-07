<script setup>
// S5/S6 寻房（T-F3 三段式改版）：候选 Top N（低分沉底不隐藏 + 居中筛选 dialog）与会话
// 流同在滚动区，挂起选项活卡 + 输入框常驻底部紧贴五 tab 栏（flex 布局，候选多时
// 输入区不再被滚走）。
// 双槽隔离（2026-12-06）：本视图绑定 hunt 槽，与体检 tab 互不串台。
import { computed, nextTick, onActivated, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import OptionAsk from '../components/OptionAsk.vue'
import SvgIcon from '../components/SvgIcon.vue'
import TurnList from '../components/TurnList.vue'
import WelcomeBubble from '../components/WelcomeBubble.vue'
import { useSession } from '../stores/session'

const store = useSession()
const route = useRoute()
const cur = computed(() => store.cur)
const isRent = computed(() => store.deal === 'rent')
const draft = ref('')
const showFilter = ref(false)
const minScore = ref(0)
const bandFilter = ref('')
const streamEl = ref(null)

onMounted(() => {
  store.setMode('hunt')
})
// T-G2 keep-alive 回归重同步（同 ChatView：mode 必须随视图回归复位）
onActivated(() => {
  store.setMode('hunt')
})
// deal 跟随路由（含兄弟路由间的组件复用导航——T-F1 顶部栏切换；immediate 覆盖首次挂载）
watch(() => route.path, () => {
  store.setDeal(route.path.startsWith('/rent') ? 'rent' : 'buy')
}, { immediate: true })

const BANDS = ['高风险', '风险较多', '需重点核实', '良好']
const shown = computed(() => cur.value.candidates.filter((c) =>
  (c.score ?? 0) >= minScore.value && (!bandFilter.value || c.band === bandFilter.value)))

async function submit () {
  const text = draft.value.trim()
  if (!text || store.streaming) return
  draft.value = ''
  await store.send(text)
  store.loadCandidates()
}

async function pick (id) {
  await store.send(null, id)
  store.loadCandidates()
}

watch(() => cur.value.steps.length, async () => {
  await nextTick()
  streamEl.value && streamEl.value.scrollTo({ top: streamEl.value.scrollHeight, behavior: 'smooth' })
})
</script>

<template>
  <div class="page chat-page">
    <div class="spread" style="margin-bottom:10px">
      <div>
        <div class="h2">{{ isRent ? '租房找房' : '帮我找房' }}</div>
        <div class="faint">说出预算与偏好，Agent 检索并逐盘四环评分</div>
      </div>
      <button v-if="cur.sid" class="btn ghost" style="padding:7px 12px;font-size:13px" @click="store.reset()">
        新会话
      </button>
    </div>

    <div v-if="showFilter" class="card stack" style="margin-bottom:10px">
      <div class="muted">最低体检分：{{ minScore }}</div>
      <input type="range" min="0" max="100" step="5" v-model.number="minScore" style="width:100%" />
      <div class="row" style="flex-wrap:wrap;gap:6px">
        <button v-for="b in BANDS" :key="b" class="chip" :class="bandFilter === b ? 'a' : 'gap'"
                style="border:none;cursor:pointer" @click="bandFilter = bandFilter === b ? '' : b">
          {{ b }}
        </button>
      </div>
    </div>

    <div v-if="cur.finished" class="banner ok">
      本轮找房已完成——可继续提问（本会话接着聊），或点右上「新会话」重新开始。
    </div>

    <div ref="streamEl" class="stream" style="flex:1;overflow-y:auto;padding-bottom:10px">
      <div v-if="cur.candidates.length" class="card stack">
        <div class="spread">
          <b>候选 {{ shown.length }} / {{ cur.candidates.length }}</b>
          <span class="faint">按体检分降序 · 低分沉底不隐藏</span>
        </div>
        <div v-for="c in shown" :key="c.key" class="ev">
          <div class="ev-head">
            <div style="flex:1">
              <div class="row" style="gap:6px">
                <b>{{ c.name }}</b>
                <span v-if="c.major_count" class="chip b">重大 {{ c.major_count }}</span>
              </div>
              <div class="faint" v-if="!isRent">{{ c.addr_path }} · 约 {{ c.est_total_wan }} 万</div>
              <div class="faint" v-else>
                {{ c.addr_path }} · {{ c.layout }} {{ c.rent_offer }} 元/月 · {{ c.reno }}
                <template v-if="c.appliances"> · 家电{{ c.appliances.split(',').length }}件</template>
                · {{ c.deposit }}<template v-if="c.agency_name"> · {{ c.renter_type }}（{{ c.agency_name }}）</template><template v-else> · {{ c.renter_type }}</template>
              </div>
              <div v-if="c.pub_rent" class="chip a" style="margin-top:3px;display:inline-block">公租房小区 · 需资格申请轮候</div>
              <div v-if="c.risk_flag" class="chip b" style="margin-top:3px;display:inline-block">
                {{ c.risk_flag === 'rent_anomaly' ? '低价异常·先核实真实性' : (c.risk_flag === 'partition' ? '疑似违规隔断' : '机构不在册') }}
              </div>
            </div>
            <div style="text-align:right">
              <div style="font-size:20px;font-weight:800" :class="c.score >= 70 ? 'pos' : (c.score < 55 ? 'neg' : '')">
                {{ c.score ?? '—' }}
              </div>
              <div class="faint">{{ c.band }}</div>
            </div>
          </div>
        </div>
      </div>

      <turn-list :steps="cur.steps" :live="store.busyHere" :active-ask-id="cur.ask?.ask_id || null" :sid="cur.sid" />
      <welcome-bubble v-if="!cur.sid && !store.streaming"
                      :hint="isRent
                        ? '例如：月租 3500–4500，2 房，通勤未来科技城——说清预算与偏好后逐盘体检对比。'
                        : '例如：预算 250–300 万，3 房，首套刚需——我会先问关键偏好再检索候选。'" />
    </div>

    <option-ask v-if="cur.ask && !store.streaming" :ask="cur.ask"
                @pick="pick" @confirm-multi="store.sendMulti" @skip="store.sendSkip" @force="store.sendForce" />

    <div class="composer">
      <!-- T-F4 定案⑥⑦：思考中可输入（草稿保留、回车不发）；本槽在流时发送钮变停止钮 -->
      <input v-model="draft" :placeholder="isRent ? '如：月租 3500–4500，2 房，通勤未来科技城' : '如：预算 250–300 万，3 房，首套刚需'"
             @keyup.enter="submit()" />
      <button v-if="store.busyHere" class="btn stop" title="停止当前思考"
              @click="store.stop()">
        <svg-icon name="stop" />
      </button>
      <button v-else class="btn teal" style="padding:9px 14px" :disabled="store.streaming || !draft.trim()" @click="submit()">
        <svg-icon name="send" />
      </button>
    </div>
  </div>
</template>
