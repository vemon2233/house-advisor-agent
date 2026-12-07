# 好居智检Agent

**一个替你找房的 AI 参谋——帮你检验房源、帮你筛选房源。**

说一句话，Agent 自主查证政务数据、追问关键细节、逐盘四环体检，给出一份每笔分都有出处的百分制报告。推理归 Agent，打分归规则，决策归用户。

## 功能

- **房源体检**：输入小区与房源情况（楼层/装修/朝向…），Agent 从**行情 / 品质 / 配套环境 / 信用**四环取证打分，产出百分制体检报告（重大风险置顶、指标明细带记法说明），可导出 PDF
- **智能找房**：说出预算与偏好，Agent 渐进问清后检索候选、逐盘精简体检、按分排序推荐（低分沉底不隐藏）
- **买/租双模式**：一句话表达租房意图即自动无感切换，已确认的上下文随身带走
- **过程透明可控**：思考过程（查了什么表、返回什么、想到什么）可展开回看；思考中可随时停止、停止后可继续
- **可信设计**：分值全部由确定性规则引擎计算，AI 不造数；A 类真实 / B 类模拟 / 用户补充 / 数据缺口全程显式标注

## 技术栈

FastAPI + DeepSeek function calling（Plan→Act→Observe→Re-plan，9 类自主工具面）· 本地 SQLite 政务数据包 · Vue3 移动端 · Android App（Chaquopy 内嵌 Python，数据与推理全程本地，仅 LLM 调用联网）

## 目录

```
api/          Agent 后端（运行时/工具面/安全门/SSE 轨迹/报告导出）
rules/        四环评分规则引擎（量规 SSOT，得分率制 + 重大项乘法）
datapack/     数据包构建与 DAL（含 A 类政务数据与 B 类模拟剧本）
frontend/     Vue3 移动端（轮次三段式会话流）
android/      Android 工程（WebView + 内嵌 Python 后端）
build_tools/  Windows 混淆打包管线
tests/        pytest 272 项（含红队安全回归）
```

## 运行

```bash
# 后端（Python 3.12+）
pip install -r requirements.txt
cp .env.example .env        # 填入 LLM_API_KEY（DeepSeek）
uvicorn api.app:app --port 8000

# 前端
cd frontend && npm install && npm run build   # 产物由后端同源挂载

# 测试（空 Key 零外呼）
pytest tests/

# Android APK
bash android/sync_assets.sh   # 同步数据包/前端/.env 进 assets
cd android && gradle assembleRelease
```

## 数据与合规

基于浙江省数据开放平台等公开政务数据构建本地数据包（下载日期 2026-12-04，应用内报告与导出件均已按赛事要求注明来源与日期）；模拟数据显式标注，仅用于演示推理链路。工具输出不构成投资或买卖建议。
