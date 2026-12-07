<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import SvgIcon from './components/SvgIcon.vue'
import TopBar from './components/TopBar.vue'
import { useSession } from './stores/session'

const store = useSession()
const router = useRouter()
const route = useRoute()
// 顶部栏只在四主页面渲染（T-F1）：设置/日志/协议页不带
const showTop = computed(() => route.meta.topbar === true)
// 隐私门（安全工单 T-S3，grill 定案「同意才可用」）：首启弹窗，同意标记落
// localStorage；已同意过的设备不再打扰。不同意则无法进入应用。
const privacyOk = ref(localStorage.getItem('ha_privacy_ok') === '1')
// 真机反馈修复（2026-12-07）：点「查看完整协议」进 /agreement 时，隐私门遮罩必须让位
// （fixed z-50 + 背景模糊会把协议页盖在下面看不了）；返回未同意仍弹
const onAgreement = computed(() => route.path === '/agreement')
function agree () {
  localStorage.setItem('ha_privacy_ok', '1')
  privacyOk.value = true
  // 真机反馈修复：若用户先点过「查看完整协议」（路由已切到 /agreement），同意后
  // 必须回到首页开始使用，而不是停在协议页
  if (router.currentRoute.value.path !== '/') router.replace('/')
}
onMounted(() => {
  store.checkHealth()
  store.restore()
})
</script>

<template>
  <!-- 全站图标内联 SVG（Lucide 线性风格，无 emoji）——symbol 定义一次，各处 use -->
  <svg width="0" height="0" style="position:absolute">
    <symbol id="i-home" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M10 21v-6h4v6"/></symbol>
    <symbol id="i-pulse" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h4l2.5-6 4 12 2.5-6h5"/></symbol>
    <symbol id="i-search" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.8-3.8"/></symbol>
    <symbol id="i-doc" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 2.5h8L19 7.5V21a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V3.5a1 1 0 0 1 1-1z"/><path d="M13.5 2.5V8H19"/><path d="M8.5 13h7M8.5 17h5"/></symbol>
    <symbol id="i-gear" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.6 1.6 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06A1.6 1.6 0 0 0 15 19.4a1.6 1.6 0 0 0-1 1.47V21a2 2 0 1 1-4 0v-.09A1.6 1.6 0 0 0 9 19.4a1.6 1.6 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.6 1.6 0 0 0 4.6 15a1.6 1.6 0 0 0-1.47-1H3a2 2 0 1 1 0-4h.09A1.6 1.6 0 0 0 4.6 9a1.6 1.6 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.6 1.6 0 0 0 9 4.6 1.6 1.6 0 0 0 10 3.13V3a2 2 0 1 1 4 0v.09a1.6 1.6 0 0 0 1 1.47 1.6 1.6 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.6 1.6 0 0 0 19.4 9c.14.6.66 1.03 1.28 1.04H21a2 2 0 1 1 0 4h-.09a1.6 1.6 0 0 0-1.51 1z"/></symbol>
    <symbol id="i-send" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m3 11 18-8-8 18-2.5-7.5L3 11z"/></symbol>
    <symbol id="i-chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></symbol>
    <symbol id="i-db" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.66 3.58 3 8 3s8-1.34 8-3V5"/><path d="M4 12c0 1.66 3.58 3 8 3s8-1.34 8-3"/></symbol>
    <symbol id="i-user" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="4"/><path d="M4 21c.8-4 4-6 8-6s7.2 2 8 6"/></symbol>
    <symbol id="i-warn" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17.5v.5"/></symbol>
    <symbol id="i-dl" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12m0 0 4-4m-4 4-4-4"/><path d="M4 17v3h16v-3"/></symbol>
    <symbol id="i-refresh" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></symbol>
    <symbol id="i-loader" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-9-9"/></symbol>
    <symbol id="i-stop" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="6" width="12" height="12" rx="2"/></symbol>
  </svg>

  <div class="shell">
    <top-bar v-if="showTop" />
    <!-- T-G2 切页停留：会话/报告页 keep-alive 保活——切 tab 不卸载，滚动位置与已渲染
         状态天然保留（打字机不重播由 TurnList 历史即完配合） -->
    <router-view v-slot="{ Component }">
      <keep-alive include="ChatView,HuntView,ReportView">
        <component :is="Component" />
      </keep-alive>
    </router-view>
    <nav class="tabbar">
      <router-link to="/"><svg-icon name="home" /><span>首页</span></router-link>
      <router-link :to="store.deal === 'rent' ? '/rent/checkup' : '/checkup'"><svg-icon name="pulse" /><span>体检</span></router-link>
      <router-link :to="store.deal === 'rent' ? '/rent/hunt' : '/hunt'"><svg-icon name="search" /><span>找房</span></router-link>
      <router-link to="/report"><svg-icon name="doc" /><span>报告</span></router-link>
      <router-link to="/settings"><svg-icon name="gear" /><span>设置</span></router-link>
    </nav>
  </div>

  <!-- 首启隐私门（T-S3）：同意才可用 -->
  <div v-if="!privacyOk && !onAgreement" class="privacy-overlay">
    <div class="card stack" style="max-width:430px;width:88%;margin:auto">
      <b style="font-size:16px">欢迎使用「好居智检Agent」</b>
      <div class="muted" style="font-size:13px;line-height:1.8">
        开始使用前请了解：这是 AI 工具（基于 DeepSeek 大模型 + 政务开放数据）；
        你的对话内容会发送给大模型服务用于生成回复；操作日志仅保存在本机并自动滚动清理；
        应用仅申请网络权限，不读取通讯录/定位/文件等。AI 提供的内容仅为参考，
        不构成买卖决策依据。
      </div>
      <div class="row" style="justify-content:space-between;align-items:center">
        <router-link to="/agreement"
                     style="color:var(--blue);font-size:13px;text-decoration:none">
          查看完整用户协议与隐私政策
        </router-link>
        <button class="btn" style="padding:9px 18px" @click="agree()">同意并开始</button>
      </div>
      <div class="faint" style="font-size:11px">不同意协议内容则无法使用本应用。</div>
    </div>
  </div>
</template>

<style scoped>
.privacy-overlay {
  position: fixed; inset: 0; z-index: 50;
  background: rgba(15, 23, 42, 0.55);
  display: flex; align-items: center; justify-content: center;
  backdrop-filter: blur(2px);
}
</style>
