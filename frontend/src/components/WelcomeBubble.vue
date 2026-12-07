<script setup>
// 安全工单 T-S3（P08 执行前披露）：用户输入前对话窗口先出的静态欢迎气泡——
// 说明我是什么、基于什么、能做什么。纯前端静态内容：不建会话、不调 LLM。
defineProps({ hint: { type: String, default: '' } })
</script>

<template>
  <div class="msg-agent">
    <b>你好，我是好居智检Agent</b>
    <div class="muted" style="margin-top:6px;font-size:13px;line-height:1.8">
      我基于 DeepSeek 大模型与浙江政务开放数据，帮你查盘、做小区体检、算参考分。
      先把实话讲在前面：<br>
      · 我是 AI，不是真人，也不会装人；<br>
      · 我只能只读查询本地政务数据表，碰不到你手机里的任何东西；<br>
      · 对话内容会发送给大模型服务（DeepSeek）用于生成回复，操作日志仅保存在本机
      （自动滚动清理）；<br>
      · 分数只能来自评分引擎的计算，查不到的直说、不编造；参谋不替你做买卖决定。
    </div>
    <div v-if="hint" class="faint" style="margin-top:8px;font-size:12px">{{ hint }}</div>
  </div>
</template>
