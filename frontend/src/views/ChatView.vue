<script setup>
// S2 体检对话（T-F3 三段式改版）：轮次分组渲染（用户气泡→思考折叠面板→结果内容），
// 挂起选项活卡 + 输入框（ask_human 点选即确认）紧贴底部五 tab 栏。
// 双槽隔离（2026-12-06）：本视图绑定 checkup 槽，与找房 tab 互不串台。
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
const draft = ref('')
const streamEl = ref(null)
const isRent = computed(() => store.deal === 'rent')

onMounted(() => {
  store.setMode('checkup')
})
// T-G2 keep-alive 回归重同步：缓存实例 onMounted 只跑一次，切回本页必须把全局 mode
// 拉回本视图（否则从找房 tab 回来时 mode 残留 hunt，cur 指错槽）
onActivated(() => {
  store.setMode('checkup')
})
// deal 跟随路由（含兄弟路由间的组件复用导航——T-F1 顶部栏切换/T-F2 无感切换都走这条
// 路径；immediate 覆盖首次挂载）。切 deal 后 cur 指向对应槽，四槽保活互不打断。
watch(() => route.path, () => {
  store.setDeal(route.path.startsWith('/rent') ? 'rent' : 'buy')
}, { immediate: true })

async function submit () {
  const text = draft.value.trim()
  if (!text || store.streaming) return
  draft.value = ''
  await store.send(text)
}

async function pick (id) {
  await store.send(null, id)
}

async function sendDraftAsAnswer () {          // 挂起态自由输入（楼层等）直接回传
  const text = draft.value.trim()
  if (!text || store.streaming) return
  draft.value = ''
  cur.value.ask = null
  await store.send(text)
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
        <div class="h2">{{ isRent ? '租房体检' : '房源体检' }}</div>
        <div class="faint">{{ cur.sid ? `会话 ${cur.sid.slice(0, 8)}` : '新会话' }} · {{ cur.finished ? '已完成' : (store.streaming ? 'Agent 推理中…' : '等待输入') }}</div>
      </div>
      <button v-if="cur.sid" class="btn ghost" style="padding:7px 12px;font-size:13px" @click="store.reset()">
        新会话
      </button>
    </div>
    <div v-if="store.conn === 'unconfigured'" class="banner warn">
      未配置 LLM Key——请在 04_program/.env 写入 LLM_API_KEY 后重启服务。
    </div>
    <div v-else-if="store.conn === 'down'" class="banner err">后端未连接。</div>
    <div v-if="store.error" class="banner err">{{ store.error }}</div>
    <!-- 已完成会话的续命引导（真机反馈：恢复出的完成态页面必须可操作）：
         后端支持 finish 后发消息复活续聊，输入框不再禁用 -->
    <div v-if="cur.finished" class="banner ok">
      本次体检已完成——可继续提问（本会话接着聊），或点右上「新会话」重新开始。
    </div>

    <div ref="streamEl" class="stream" style="flex:1;overflow-y:auto;padding-bottom:10px">
      <turn-list :steps="cur.steps" :live="store.busyHere" :active-ask-id="cur.ask?.ask_id || null" :sid="cur.sid" />
      <welcome-bubble v-if="!cur.sid && !store.streaming"
                      :hint="isRent
                        ? '例如：「帮我看看西溪北苑 2 房 4050 带家电这套值不值」——先确认小区，再看租金性价比、品质、配套与租方信用。'
                        : '例如：「帮我体检西溪北苑，6/18 层精装」——先确认小区，楼层/装修/朝向等房源面与四环一起进报告。'" />
    </div>

    <option-ask v-if="cur.ask && !store.streaming" :ask="cur.ask" :disabled="store.streaming"
                @pick="pick" @confirm-multi="store.sendMulti" @skip="store.sendSkip" @force="store.sendForce" />

    <div class="composer">
      <!-- T-F4 定案⑥⑦：思考中可输入（草稿保留、回车不发）；本槽在流时发送钮变停止钮。
           已完成会话输入同样开放——发消息即复活续聊（后端 _resume_if_reopened 语义） -->
      <input
        v-model="draft" :placeholder="cur.ask ? (cur.ask.input_hint || '输入答复…') : '输入小区名或房源情况…'"
        @keyup.enter="cur.ask ? sendDraftAsAnswer() : submit()" />
      <button v-if="store.busyHere" class="btn stop" title="停止当前思考"
              @click="store.stop()">
        <svg-icon name="stop" />
      </button>
      <button v-else class="btn" style="padding:9px 14px" :disabled="store.streaming || !draft.trim()"
              @click="cur.ask ? sendDraftAsAnswer() : submit()">
        <svg-icon name="send" />
      </button>
    </div>
  </div>
</template>
