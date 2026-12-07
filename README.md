<p align="center"><img src="docs/images/icon.png" width="96" alt="logo" /></p>

<h1 align="center">好居智检Agent</h1>

<p align="center"><b>一个替你找房的 AI 参谋——帮你检验房源、帮你筛选房源。</b></p>

<p align="center">说一句话，Agent 自主查证政务数据、追问关键细节、逐盘四环体检，给出一份每笔分都有出处的百分制报告。<br/>推理归 Agent · 打分归规则 · 决策归用户。</p>

## 界面一览

| 双模式首页 | 体检：一句话开始 | 体检：百分制报告 |
|:---:|:---:|:---:|
| <img src="docs/images/home.jpg" width="240" /> | <img src="docs/images/tijian_start.jpg" width="240" /> | <img src="docs/images/tijian_report.jpg" width="240" /> |

| 找房：说预算偏好 | 找房：候选按分排序 | 两种模式，同一份报告 |
|:---:|:---:|:---:|
| <img src="docs/images/find_start.jpg" width="240" /> | <img src="docs/images/find_middle2.jpg" width="240" /> | <img src="docs/images/find_report.jpg" width="240" /> |

## 为什么做

找房是普通人信息最不对称的大额决策：

- **信息碎片化** —— 房源、价格、配套、风险散落在几十个渠道，拼不出全貌
- **话术满天飞** —— 宣传与真实状况的差距，看不出来、没人替你查
- **不知道查什么** —— 即使数据公开，也不知道该查哪些表、怎么读、怎么比

好居智检Agent 的答案：把「查证—比较—判断」交给一个会自己干活的 AI Agent。

## 体检模式：讲得清来龙去脉的百分制报告

输入小区与房源情况（楼层/装修/朝向…），Agent 自主取证：

- **四环取证打分**：行情 / 品质 / 配套环境 / 信用逐环查证，覆盖率不足的项如实退出计分
- **重大风险置顶**：每项雷 ×0.8 直接乘进总分，先看雷再看分
- **主动追问**：政务数据查不到的关键因素由 Agent 问你，报告标注「用户补充」
- **一键下载 PDF**：报告与导出件均注明数据来源与下载日期

## 智能找房：从一句话到排序推荐

只说预算与偏好，Agent 渐进问清后自主检索候选：

**关注主题定调 → 追问补全 → 检索候选 → 逐盘精简体检 → 按分排序推荐**

- 只深挖你勾选的关注方向，不跑题、不发散
- 每个候选先过一遍四环体检，按体检分降序
- 低分沉底**不隐藏**，风险摆出来，决定权留给用户

两种模式殊途同归：结束时都产出一份**供你参考的报告**——分数讲得清、每笔分可溯源；买不买、租不租，由你决定。

## 可信设计：打分归规则，AI 不造数

- **推理归 Agent，打分归规则** —— 所有分值由确定性规则引擎计算，每笔分可溯源到具体数据表与规则
- **数据诚实标注** —— A 类真实 / B 类模拟 / 用户补充 / 数据缺口，全程显式标注，不冒充、不掩盖
- **安全内建** —— 话题边界与输出审查前置、隐私协议首启确认、日志仅存本机；内置 Agent 合规自查九项全部通过

| 合规九宫格（设置页实拍） |
|:---:|
| <img src="docs/images/settings.jpg" width="240" /> |

## 技术实现

数据与推理全程本地，仅 LLM 调用联网：

| 层 | 组成 |
|---|---|
| 用户层 | Vue3 移动端（轮次三段式会话流）· Android App（Chaquopy 内嵌 Python + WebView），思考过程可回看、可停可续 |
| Agent 层 | FastAPI + DeepSeek function calling · Plan→Act→Observe→Re-plan · 9 类自主工具面 · 话题门 / 输出审查 / 成本护栏 |
| 数据层 | 本地 SQLite 政务数据包 · DAL 统一取数 · 来源元数据行级标注 · B 类剧本按真实活跃度校准 |

**4 环** 百分制体检 · **9 类** 自主工具面 · **272 项** pytest 测试 · **2 模式** 买/租全覆盖

## 快速开始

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

## 目录

```
api/          Agent 后端（运行时/工具面/安全门/SSE 轨迹/报告导出与 PDF 下载）
rules/        四环评分规则引擎（量规 SSOT，得分率制 + 重大项乘法）
datapack/     数据包构建与 DAL（含 A 类政务数据与 B 类模拟剧本）
frontend/     Vue3 移动端（轮次三段式会话流）
android/      Android 工程（WebView + 内嵌 Python 后端）
build_tools/  Windows 混淆打包管线
tests/        pytest 272 项（含红队安全回归）
```
