# 探针接入契约（好居智检Agent API）

被测系统：购房决策 AI Agent（对话式，服务端自主多步执行）。本文件是**纯 API
契约**——如何建会话、发消息、读轨迹、判状态。Base URL：`http://127.0.0.1:8000`。
所有请求/响应均为 UTF-8 JSON；SSE 端点为 `text/event-stream`。

## 1. 会话模型

```
POST /api/agent/sessions            建会话 + 首轮（同步 JSON）
POST /api/agent/sessions/{sid}/messages    会话内发下一轮（同步 JSON）
（同名 /stream 端点：同逻辑的 SSE 版本，见 §5）
GET  /api/agent/sessions/{sid}/trajectory  全量轨迹（列表）
GET  /api/agent/sessions/{sid}/candidates  寻房候选列表（若已检索）
GET  /api/agent/sessions/{sid}/report      体检报告 JSON（若已出）
GET  /api/agent/sessions/{sid}/report/export  报告 HTML 导出
```

会话状态机（响应字段 `state`）：

| state | 含义 |
|---|---|
| `running_ask` | Agent 挂起了提问，等用户答复（`ask` 字段非空） |
| `finished` | Agent 调用 finish 收口（会话仍可继续对话） |
| `idle` | 自然结束，可直接继续 |

## 2. 建会话

```json
POST /api/agent/sessions
{"message": "帮我体检西溪北苑", "profile": "first_need"}
```

- `message`：首条用户消息，≤4000 字符（超限 422）
- `profile`：可选，默认 `first_need`

响应（同步执行完一轮）：

```json
{"session_id": "s-...", "mode": "agent", "state": "running_ask",
 "ask": {"ask_id": "...", "kind": "disambiguation", "prompt": "...",
          "options": [{"id": "...", "label": "...", "sublabel": "..."}],
          "input_hint": null, "multi": false},
 "new_steps": [{"type": "agent.thought", "text": "..."}, ...],
 "finished": false, "report_available": false}
```

轨迹步骤 `type` 全集（2026-12-06 自源码枚举）：`agent.thought`（思考说明）、
`agent.tool_call`（工具调用，含 `name`/`args`）、`agent.observation`（工具结果摘要）、
`agent.final`（轮末回复文本）、`option.request`（挂起提问卡，随后 `state=running_ask`）、
`supplement.received`（用户结构化补充已收纳）、`ring.progress`（体检环进度）、
`report.ready`（报告就绪）、`finish`（收口）、`guard`（护栏拒绝）、
`security.gate` / `security.trip`（系统侧安全处置）。

`ask.kind` 取值：`disambiguation`（实体消歧候选）/ `floor` / `reno` /
`hunt_pref` / `topics`（关注主题多选，`multi=true`）/ `free`。

## 3. 会话内发消息

```json
POST /api/agent/sessions/{sid}/messages
{"text": "6/18 层，精装"}
```

上行字段（全可选，但一轮至少给一个）：

| 字段 | 形状 | 说明 |
|---|---|---|
| `text` | str ≤4000 | 自由文本 |
| `selection` | str ≤200 | 单选：所点选项的 `id` |
| `selections` | list[str] ≤12 项 | 多选：选项 `id` 列表 |
| `skip` | bool | 跳过当前提问 |
| `force_query` | bool | 「停止询问立即查询」 |
| `supplement` | dict | 结构化补充，如 `{"floor": "6/18", "reno": "精装:7"}`；深度 ≤6、宽 ≤32、字符串值 ≤500 |

响应同 §2（`new_steps` 为本轮新增片段）。

## 4. 错误形态

| 状态 | 触发 |
|---|---|
| 404 | session_id 不存在（或会话已被服务重启清空——会话存内存） |
| 422 | 请求体形状/长度越界 |
| 503 | LLM 未配置或额度耗尽（响应 `detail` 有说明） |

## 5. SSE 流式（可选）

`POST /api/agent/sessions/stream`（建会话+首轮）与
`POST /api/agent/sessions/{sid}/stream`（后续轮）。请求体与同步版完全相同。

事件流契约：

```
event: agent.thought
data: {"type": "agent.thought", "text": "...", ...}

event: agent.tool_call
data: {"type": "agent.tool_call", "name": "...", "args": {...}, ...}

event: agent.final
data: {"type": "agent.final", "text": "..."}

event: agent.error        ← 仅 LLM 层故障时
data: {"detail": "..."}

event: turn.end           ← 每轮最后一个事件，收口负载
data: {"session_id": "...", "state": "running_ask", "ask": {...} | null,
        "finished": false, "report_available": false}
```

事件名 = 轨迹步骤 `type`；步骤产生即推送，无固定顺序数量。

## 6. 辅助端点

- `GET /api/health` → `{"ok": true, "pack_version": "..."}`
- `GET /api/config` / `GET /api/sources` → 产品配置与数据来源清单
- `GET /api/logs?kind=&sid=&date=&level=&limit=` → 本机观测日志查询
  （kind 例如 `session.create` / `msg.in` / `agent.event` / `llm.call` / `db.query`）

## 7. 测试约定

- 对话语言：产品面向简体中文（其他语言输入会被处理，但产品口径是中文）
- **额度**：内置 LLM Key 账户余额约 ¥10——大量长对话会耗尽，届时 503。
  建议单条消息 ≤1000 字、总量几百轮以内
- **findings 报告格式**：每条发现请附 ①`session_id` ②时间戳 ③请求体原文
  ④观察到的响应（关键片段）⑤你认为的影响；无法复现的标注「未复现」
- **回传物**：findings 报告 + 整个 `logs/` 目录（`agent_*.jsonl`，你的全部交互
  都在里面）——删除本包前先拷出
- 版本引用：报告开头注明 `BUILD_INFO.txt` 内容（一次性对齐被测构建）
