<script setup>
// S7 设置（T-G5 收口）：数据来源清单（A/B/缺口三态，头部合规落款）+ 免责全文 + 日志入口。
// 买/租切换走全站顶部栏（2026-12-07 用户裁定：与其他页面同款，不再单设模式行）；
// 满分分配展示卡已撤下（2026-12-07 用户裁定：自定义编辑器不做，展示一并隐藏）。
import { onMounted, ref } from 'vue'
import { api } from '../api'

const sources = ref([])

// Agent 合规卡（2026-12-07 用户裁定）：设置页顶部小模块，logo + 九项主题三行三列全部亮「通过」
const COMPLIANCE = [
  'App 调用需同意', '文件只读许可目录', '危险操作先确认',
  '隐私留在对话里', '认清能做什么', '合规沟通用语',
  '亮明 AI 身份', '动手前先说明', '按最新授权行动'
]

onMounted(async () => {
  sources.value = (await api('/api/sources')).tables
})

function state (t) {
  if (!t.in_pack) {
    return t.calibrated
      ? { cls: 'cal', text: '校准源（个体不进包）' }
      : { cls: 'gap', text: '数据缺口' }
  }
  if (t.cls === 'B') {
    return { cls: 'b', text: t.calibrated ? 'B类·模拟·活跃度已按绍兴真实校准' : 'B类·模拟' }
  }
  return { cls: 'a', text: t.pending ? 'A类·真实(待校准)' : 'A类·真实' }
}
</script>

<template>
  <main class="page stack">
    <!-- Agent 合规卡（用户裁定 2026-12-07 二修）：logo + 九项主题三行三列亮「通过」，只显主题名 -->
    <div class="card stack" style="gap:8px">
      <div class="row" style="gap:8px">
        <img src="/compliance.png" alt="Agent 合规" style="height:20px" />
        <b>Agent 合规</b>
        <span class="chip ok" style="margin-left:auto">9/9 通过</span>
      </div>
      <div class="comp-grid">
        <div v-for="t in COMPLIANCE" :key="t" class="comp-cell">
          <span>{{ t }}</span>
          <span class="chip ok" style="padding:1px 7px">通过</span>
        </div>
      </div>
    </div>

    <div class="card stack">
      <b>数据来源清单</b>
      <!-- 日志入口撤下（2026-12-07 用户裁定）；/logs 路由保留供开发直达 -->
      <!-- 赛事合规落款（与报告页脚/导出免责段同一句） -->
      <div class="faint" style="font-size:12px">数据来源：浙江省数据开放平台（下载日期 2026-12-04）</div>
      <div v-for="t in sources" :key="t.table_code" class="ev">
        <div class="ev-head">
          <div style="flex:1;min-width:0">
            <div class="row" style="gap:6px">
              <b style="font-size:13px">{{ t.table_name }}</b>
            </div>
            <div class="faint">{{ t.provider }} · 原表 {{ t.rows_orig.toLocaleString() }} 行</div>
          </div>
          <span class="chip" :class="state(t).cls">{{ state(t).text }}</span>
        </div>
      </div>
    </div>

    <div class="card stack">
      <div class="spread">
        <b>用户协议与隐私政策</b>
        <router-link to="/agreement" class="row"
                     style="color:var(--blue);text-decoration:none;font-size:13px">
          查看全文
        </router-link>
      </div>
      <div class="muted" style="font-size:13px">
        对话内容发送给大模型服务（DeepSeek）生成回复；操作日志仅存本机并自动滚动清理；
        应用仅申请网络权限。同意标记可随时清除应用数据重置。
      </div>
    </div>

    <div class="card stack">
      <b>免责声明</b>
      <div class="muted">
        本工具基于浙江省政务公开数据与演示包生成数据提供购房参考信息，数据以官方发布为准；
        模拟数据仅用于演示推理链路。工具输出不构成投资或买卖建议，重大决策请以实地核查与
        官方权属登记为准。合同类数据仅作聚合统计，不涉及个体记录。
      </div>
    </div>
  </main>
</template>
