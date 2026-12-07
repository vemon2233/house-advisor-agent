import { createRouter, createWebHashHistory } from 'vue-router'
import AgreementView from './views/AgreementView.vue'
import ChatView from './views/ChatView.vue'
import HomeView from './views/HomeView.vue'
import HuntView from './views/HuntView.vue'
import LogsView from './views/LogsView.vue'
import ReportView from './views/ReportView.vue'
import SettingsView from './views/SettingsView.vue'

export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    // meta.topbar：四主页面渲染全站顶部栏（T-F1 质询定案①）；设置/日志/协议页不带
    { path: '/', component: HomeView, meta: { topbar: true } },
    { path: '/checkup', component: ChatView, meta: { topbar: true } },
    { path: '/rent/checkup', component: ChatView, meta: { topbar: true } },
    { path: '/hunt', component: HuntView, meta: { topbar: true } },
    { path: '/rent/hunt', component: HuntView, meta: { topbar: true } },
    { path: '/report', component: ReportView, meta: { topbar: true } },
    { path: '/settings', component: SettingsView, meta: { topbar: true } },
    { path: '/logs', component: LogsView },
    { path: '/agreement', component: AgreementView }
  ]
})
