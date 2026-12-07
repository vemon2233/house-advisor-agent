<script setup>
// S1 首页（T-F1 改版）：买/租切换上移全站顶部栏（唯一开关入口），首页大 segmented 移除、
// 标题卡去重复大标题（应用名在顶栏）；本页保留双模式入口（体检实心蓝 / 找房实心青绿）
// 与数据口径卡。deal 为全局状态：切到租房后体检/找房/报告 tab 全站自跟随，四会话槽保活。
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import SvgIcon from '../components/SvgIcon.vue'
import { useSession } from '../stores/session'

const router = useRouter()
const store = useSession()
const isRent = computed(() => store.deal === 'rent')
const checkupPath = computed(() => (isRent.value ? '/rent/checkup' : '/checkup'))
const huntPath = computed(() => (isRent.value ? '/rent/hunt' : '/hunt'))
</script>

<template>
  <main class="page">
    <div v-if="store.conn === 'down'" class="banner err">
      后端未连接——请确认已启动（uvicorn api.app:app）。功能将在连接后恢复。
    </div>
    <div v-else-if="store.conn === 'unconfigured'" class="banner warn">
      尚未配置 LLM Key——请在 04_program/.env 写入 LLM_API_KEY 后重启服务（本系统仅 Agent 模式）。
    </div>

    <div class="card stack" style="margin-top:8px">
      <!-- 花盆反馈②：小字换价值主张（原「查表→思考→判断→继续执行」功能介绍） -->
      <div class="muted" style="font-size:14px">让政务开放数据为你检出好房</div>
      <div class="divider" />
      <button class="btn" style="width:100%;padding:14px" @click="router.push(checkupPath)">
        <svg-icon name="pulse" /> {{ isRent ? '租房体检' : '房源体检' }}
      </button>
      <!-- 花盆反馈③：两模式卡小字口语化（批注原案；租房变体同构） -->
      <div class="faint" v-if="!isRent">输入小区名，我将从行情/品质/配套环境/信用四方面检测，并出具体检报告</div>
      <div class="faint" v-else>输入小区名与房源情况，我从租金性价比/品质/配套环境/租方信用四方面检测，并出具体检报告</div>
      <button class="btn teal" style="width:100%;padding:14px" @click="router.push(huntPath)">
        <svg-icon name="search" /> {{ isRent ? '租房找房' : '帮我找房' }}
      </button>
      <div class="faint" v-if="!isRent">需要什么样的房子、预算多少，我帮你检索并批量检测评分，列出推荐</div>
      <div class="faint" v-else>想租什么样的房、月租多少，我帮你检索并批量检测评分，列出推荐</div>
    </div>

    <div class="card stack" style="margin-top:12px">
      <div class="h2">数据口径</div>
      <div class="muted">五常街道 79 个真实小区（官方开放数据）+ 示意盘剧本；租赁机构名录与公租房小区为官方真实表；A类·真实 / B类·模拟 / 用户补充 / 数据缺口 全程标注。</div>
      <router-link to="/settings" class="row" style="color:var(--blue);text-decoration:none;font-size:13px">
        查看数据来源清单与免责声明
        <svg-icon name="chev" style="transform:rotate(-90deg)" />
      </router-link>
    </div>
  </main>
</template>

