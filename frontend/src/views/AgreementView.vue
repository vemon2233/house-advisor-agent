<script setup>
// 安全工单 T-S3：用户协议与隐私政策全文页（首启弹窗与设置页入口都指向这里）。
</script>

<template>
  <main class="page stack">
    <div class="spread">
      <div class="h2">用户协议与隐私政策</div>
      <button class="btn ghost" style="padding:7px 12px;font-size:13px" onclick="history.back()">返回</button>
    </div>

    <div class="card stack">
      <b>一、服务说明</b>
      <div class="muted">
        「好居智检Agent」是基于大模型（DeepSeek）与浙江省政务开放数据的 AI 购房参考工具。
        它是 AI，不是真人；提供的信息仅为参考，不构成投资建议或买卖决策依据，
        重大决策请以实地核查与官方权属登记为准。
      </div>
    </div>

    <div class="card stack">
      <b>二、数据处理与隐私</b>
      <div class="muted">
        1. 对话内容处理：你输入的文字会发送给所配置的大模型服务（DeepSeek）用于生成回复，
        这是 AI 对话工作的必要环节；请勿在对话中输入与购房无关的敏感个人信息。<br>
        2. 本地日志：交互日志仅保存在设备本机（不自动上传），按天滚动保留约 7 天后自动清除。<br>
        3. 权限最小化：本应用仅申请网络权限（INTERNET），不读取通讯录、定位、相册、文件等，
        不收集设备标识。<br>
        4. 数据删除：清除应用数据即删除本机全部会话与日志，无云端留存。<br>
        5. 数据来源：政务公开数据以官方发布为准；部分演示数据为模拟生成，界面会明确标注。
      </div>
    </div>

    <div class="card stack">
      <b>三、AI 生成内容与免责</b>
      <div class="muted">
        AI 生成内容可能存在错误或遗漏；评分与结论仅基于所查数据与你补充的信息计算。
        涉及违规、有害或与购房无关的请求，AI 将拒绝回答。使用本服务产生的决策与后果由
        使用者自行承担。
      </div>
    </div>
  </main>
</template>
