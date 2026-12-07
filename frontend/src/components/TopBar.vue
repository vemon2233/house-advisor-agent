<script setup>
// 全站顶部栏（T-F1，质询定案①）：项目 icon + 应用名 + 买/租分段开关。
// 四主页面常驻（路由 meta.topbar 控制）；设置页走「当前模式」行、日志/协议页不渲染本栏。
// 手动切换语义（质询定案：页面跟随）——在会话页拨开关即跳同模式兄弟路由
// （同组件复用不重挂载，内容换槽），首页/报告页原地换内容；四会话槽保活互不打断
// （T-R4 架构：流式槽捕获，切换不串台）。
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import SvgIcon from './SvgIcon.vue'
import { useSession } from '../stores/session'

const store = useSession()
const route = useRoute()
const router = useRouter()
const isRent = computed(() => store.deal === 'rent')

// 会话类路由的兄弟路径（体检/找房 × 买/租）；首页与报告页内容自跟随，无需跳转
const SIBLING = { '/checkup': '/rent/checkup', '/rent/checkup': '/checkup',
                  '/hunt': '/rent/hunt', '/rent/hunt': '/hunt' }

function flip (d) {
  if (store.deal === d) return
  store.setDeal(d)
  const to = SIBLING[route.path]
  if (to) router.replace(to)
}
</script>

<template>
  <header class="topbar">
    <div class="brand">
      <!-- 应用图标（2026-12-07 用户提供，与安装 logo 同源） -->
      <img src="/icon-192.png" alt="logo" style="width:22px;height:22px;border-radius:5px" />
      <span>好居智检Agent</span>
    </div>
    <div class="deal-seg" role="tablist">
      <button :class="{ on: !isRent }" @click="flip('buy')">买房</button>
      <button :class="{ on: isRent }" @click="flip('rent')">租房</button>
    </div>
  </header>
</template>
