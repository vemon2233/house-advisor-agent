<script setup>
// S4 报告页（T-G3 花盆反馈重构）：就绪头卡 → 重大失分项置顶 → 四环得分（净分链带
// 覆盖度，无重复小字）→ 参谋点评 → 分值明细默认折叠（记法图例）→ 尾部信息 + 合规落款。
// ?sid= 直达指定会话的报告（Q2-b：会话轮次卡「查看本会话报告」入口，报告页维持最新）。
// 无报告时空态居中引导体检/找房（用户裁定 2026-12-07）。
import { computed, onActivated, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import RingBar from '../components/RingBar.vue'
import ScoreBadge from '../components/ScoreBadge.vue'
import SvgIcon from '../components/SvgIcon.vue'
import { api } from '../api'
import { useSession } from '../stores/session'

const store = useSession()
const route = useRoute()
const router = useRouter()
const rep = ref(null)
const err = ref('')
const loading = ref(false)

const querySid = computed(() => (typeof route.query.sid === 'string' ? route.query.sid : null))

// 轮次卡直达优先；否则缺省报告槽（本 deal 最近出报告的会话）
const activeSid = computed(() => querySid.value || store.reportSlot.sid)

const PROFILE_ZH = {
  first_need: '首套刚需', improve: '改善置换', invest: '投资保值', default: '均衡',
  transition: '过渡租住', quality: '品质租住', commuter: '通勤优先', family: '家庭租住'
}

async function load () {
  if (!activeSid.value) { err.value = ''; rep.value = null; return }   // 空态（无任何报告）
  err.value = ''
  loading.value = true
  try {
    rep.value = await api(`/api/agent/sessions/${activeSid.value}/report`)
  } catch (e) {
    err.value = e.message
    rep.value = null
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => store.reportSlot.sid, load)
watch(querySid, load)
// T-G2 keep-alive 回归重取：同 sid 续聊再出报告（reportSlot 不变）时，切回报告页
// 必须刷新内容——缓存实例不重跑 onMounted，watch 也不会因 sid 未变而触发
onActivated(load)

// 分值明细折叠（默认全收，精简诉求；重大项/四环/点评不受影响）
const openedRings = ref(new Set())
function toggleRing (k) {
  const s = new Set(openedRings.value)
  s.has(k) ? s.delete(k) : s.add(k)
  openedRings.value = s
}

function srcLabel (e) {
  if (e.source === 'USER') return '用户补充'
  if (e.n_type === 'gap') return '数据缺口'
  return e.source_label || ''
}

const isRent = computed(() => store.deal === 'rent')
const exportHref = computed(() =>
  activeSid.value && `/api/agent/sessions/${activeSid.value}/report/export`)
</script>

<template>
  <main class="page">
    <div v-if="err" class="banner warn">{{ err }}</div>

    <!-- 空态：还没有任何报告（居中引导，用户裁定） -->
    <div v-if="!rep && !err && !loading" class="report-empty">
      <svg-icon name="doc" style="width:44px;height:44px;color:var(--sub)" />
      <b>还没有体检报告</b>
      <div class="muted" style="font-size:13px">
        先体检一个小区，或说说需求让 Agent 帮你找房——报告出来后会在这里。
      </div>
      <div class="row" style="gap:10px">
        <button class="btn" @click="router.push(isRent ? '/rent/checkup' : '/checkup')">
          <svg-icon name="pulse" /> 去体检
        </button>
        <button class="btn teal" @click="router.push(isRent ? '/rent/hunt' : '/hunt')">
          <svg-icon name="search" /> 去找房
        </button>
      </div>
    </div>

    <template v-if="rep">
      <!-- ① 就绪头卡：标签 + 总分 + 小区 + 画像 + 导出 -->
      <div class="card">
        <div class="row" style="justify-content:space-between;align-items:center">
          <span class="chip a">体检报告已就绪</span>
          <a v-if="exportHref" class="btn ghost" :href="exportHref" target="_blank"
             style="padding:6px 10px;font-size:12px;text-decoration:none">
            <svg-icon name="dl" /> 导出（打印存 PDF）
          </a>
        </div>
        <div class="score-hero">
          <div class="n" :class="rep.score >= 70 ? 'pos' : (rep.score < 55 ? 'neg' : '')">{{ rep.score ?? '—' }}</div>
          <div class="sub muted">{{ rep.band }} · {{ rep.deal === 'rent' ? '租房体检' : '购房体检' }} · {{ rep.community.name }}（{{ rep.community.street }}）</div>
          <div class="faint" style="margin-top:4px">
            画像：{{ PROFILE_ZH[rep.profile] || rep.profile }} · 得分率 {{ rep.total_score }}/{{ rep.total_max }}
            <template v-if="rep.major_count"> × 重大系数 0.8×{{ rep.major_count }}</template>
          </div>
        </div>
      </div>

      <!-- ② 重大失分项置顶（既有安全惯例，不随重组下沉） -->
      <div v-if="rep.major_hits?.length" class="card stack" style="margin-top:12px">
        <b style="color:var(--red)">重大失分项（置顶）</b>
        <div v-for="m in rep.major_hits" :key="m.rule_id" class="major">
          <b>{{ m.name }}</b>
          <div class="muted">{{ m.note }}</div>
        </div>
      </div>

      <!-- ③ 四环得分：净分链标签自带覆盖度，环下不再重复小字（花盆反馈⑧） -->
      <div class="card stack" style="margin-top:12px">
        <b>四环得分</b>
        <ring-bar :rings="rep.rings" />
      </div>

      <!-- ④ 文字分析：参谋点评紧随四环得分（花盆反馈⑥顺序） -->
      <div v-if="rep.narrative" class="card stack" style="margin-top:12px">
        <b>参谋点评</b>
        <div class="muted" style="white-space:pre-wrap">{{ rep.narrative }}</div>
      </div>

      <!-- ⑤ 分值明细：默认折叠，点开看逐指标（花盆反馈⑥精简 + ⑨记法图例） -->
      <div class="card stack" style="margin-top:12px">
        <b>分值明细</b>
        <div class="faint" style="font-size:11px">
          记法：+4/6.4 = 该指标贡献 4 分、满分 6.4；「—（缺口）」= 无数据或不适用（退出计分不惩罚）。
        </div>
        <div v-for="ring in rep.rings" :key="ring.ring" class="stack">
          <button class="ring-fold" @click="toggleRing(ring.ring)">
            <svg-icon name="chev" class="chev" :class="{ open: openedRings.has(ring.ring) }" />
            <b style="font-size:13.5px">{{ ring.name }}</b>
            <span class="faint" style="margin-left:auto">
              {{ ring.insufficient ? `数据不足（覆盖 ${(ring.coverage * 100).toFixed(0)}%）` : `得分率 ${ring.rate}%` }}
            </span>
          </button>
          <div v-if="openedRings.has(ring.ring)" class="stack">
            <div v-for="e in ring.entries" :key="e.rule_id" class="kv">
              <span>{{ e.name }}<span class="faint" style="margin-left:6px">{{ srcLabel(e) }}</span></span>
              <score-badge :score="e.score" :max="e.max" :gap="!!e.n_type" />
            </div>
          </div>
        </div>
      </div>

      <!-- ⑥ 尾部：房源面 / 房东清单 / 用户补充 / 免责 + 合规落款 -->
      <div v-if="rep.deal === 'rent' && rep.listing_view" class="card stack" style="margin-top:12px">
        <b>房源面（体检对象）</b>
        <div class="muted" style="font-size:13px;line-height:2">
          {{ rep.listing_view.layout || '—' }} · {{ rep.listing_view.rent_offer ? rep.listing_view.rent_offer + ' 元/月' : '报价未提供' }}
          · {{ rep.listing_view.reno || '装修未提供' }} · 家电 {{ rep.listing_view.appliances || '未提供' }}
          · {{ rep.listing_view.renter_type || '出租方未提供' }}{{ rep.listing_view.agency ? '（' + rep.listing_view.agency + '）' : '' }}
        </div>
      </div>

      <div v-if="rep.deal !== 'rent' && rep.listing_view" class="card stack" style="margin-top:12px">
        <b>房源面（用户补充）</b>
        <div class="muted" style="font-size:13px;line-height:2">
          楼层 {{ rep.listing_view.floor || '未补充' }} · 装修 {{ rep.listing_view.reno || '未补充' }}
          · 朝向 {{ rep.listing_view.orientation || '未补充' }} · 采光 {{ rep.listing_view.daylight || '未补充' }}
          · 通风 {{ rep.listing_view.ventilation || '未补充' }}
        </div>
      </div>

      <div v-if="rep.deal === 'rent' && rep.landlord_checklist?.length" class="card stack" style="margin-top:12px">
        <b>房东核查清单（参谋提示，不打分）</b>
        <div v-for="x in rep.landlord_checklist" :key="x.topic" style="font-size:13px;line-height:1.8">
          <b>{{ x.topic }}</b><span class="muted">：{{ x.note }}</span>
        </div>
      </div>

      <div v-if="rep.user_notes?.length" class="card stack" style="margin-top:12px">
        <b>用户补充情况</b>
        <div v-for="(n, i) in rep.user_notes" :key="i" class="kv">
          <span>{{ n.topic }}<span class="faint" style="margin-left:6px">用户补充</span></span>
          <span class="muted" style="text-align:right;max-width:60%">{{ n.note }}</span>
        </div>
      </div>

      <div class="faint" style="margin-top:12px;text-align:center;line-height:1.9">
        参谋不决策——本报告不构成买卖建议；分值全部由确定性规则引擎计算，可复算审计。<br />
        数据来源：浙江省数据开放平台（下载日期 2026-12-04）
      </div>
    </template>
  </main>
</template>
