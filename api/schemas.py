"""API 契约模型（V2，pydantic v2）。

V2 事件词汇表（ADR-0001/0002，淘汰 V1 的 message.agent 与独立 step 三事件——
证据卡降为轨迹的渲染视图，前端职责）：
  agent.thought / agent.tool_call / agent.observation   轨迹三型（SSE 即时推送）
  option.request / supplement.received / ring.progress / report.ready   工具触发的结构化事件
轨迹步骤在 T01 以宽松 dict 传输（判别字段 type），SSE 契约（V2-T02）以
event 名 = 轨迹 type 推送；MessageIn 为双形态共用上行。
"""

from typing import Literal

from pydantic import BaseModel, Field

try:                                     # pydantic v2（桌面）；v1（APK Chaquopy 线）回退
    from pydantic import field_validator as _validator
except ImportError:                      # pragma: no cover
    from pydantic import validator as _validator


def _clean_text(v: str | None, cap: int | None = None) -> str | None:
    """入站文本净化（SR4-E 回灌）：剥孤立代理项（\\ud800 会让 obs/SSE 的 UTF-8
    编码路径 UnicodeEncodeError → 裸 500）与控制字符（保留 \\n \\t）。"""
    if v is None:
        return None
    keep = []
    for ch in v:
        o = ord(ch)
        if ch in "\n\t" or (32 <= o and not 0xD800 <= o <= 0xDFFF):
            keep.append(ch)
    out = "".join(keep)
    return out[:cap] if cap else out


# ---- 请求 / 响应 ----

class MessageIn(BaseModel):
    # SR1/SR4 协议滥用回灌（O-1/E-④）：入站长度与形状上限——超界 422；supplement
    # 深度/形状有界（5000 层嵌套会让下游 json.dumps RecursionError → 裸 500）
    text: str | None = Field(None, max_length=4000)      # 自由文本（楼层值 / 跳过等）
    selection: str | None = Field(None, max_length=200)  # 结构化选项 id（点选即确认，不默认第一个）
    selections: list[str] | None = Field(None, max_items=12)  # 多选（关注主题定调卡，2026-12-06 交互三件套）
    skip: bool = False                      # 跳过此题（触发后端节奏计数与降频指引）
    force_query: bool = False               # 停止询问、立即查询（熔断）
    supplement: dict | None = None          # {"floor": "6/18", "reno": "精装:7"}

    @_validator("text", "selection")
    def _san_str(cls, v):
        return _clean_text(v)

    @_validator("selections")
    def _san_selections(cls, v):
        return [_clean_text(s, 200) for s in v] if v else v

    @_validator("supplement")
    def _san_supplement(cls, v):
        if not v:
            return v

        def walk(x, d=0):
            if isinstance(x, dict):
                if d >= 6:                                   # 深度炸弹拍扁成字符串
                    return {str(k)[:64]: str(val)[:200] for k, val in list(x.items())[:16]}
                return {str(k)[:64]: walk(val, d + 1) for k, val in list(x.items())[:32]}
            if isinstance(x, list):
                if d >= 6:
                    return [str(i)[:200] for i in x[:16]]
                return [walk(i, d + 1) for i in x[:32]]
            return _clean_text(x, 500) if isinstance(x, str) else x

        return walk(v)


class AgentCreate(BaseModel):
    message: str = Field(..., max_length=4000,
                         description="首条用户消息（体检目标/寻房目标/任意问题）")
    profile: str = "first_need"
    deal: Literal["buy", "rent"] = "buy"    # T-R2：交易类型（购房/租房）——缺省 buy，
    #                                          既有探针包与旧前端契约不破

    @_validator("message")
    def _san_message(cls, v):
        return _clean_text(v)


class AgentAskOption(BaseModel):
    id: str
    label: str
    sublabel: str = ""


class AgentAsk(BaseModel):
    """挂起中的提问（option.request 的服务端视图；用户点选/输入即回填续跑）。"""
    ask_id: str
    kind: str                               # disambiguation / floor / reno / hunt_pref / topics / free
    prompt: str
    options: list[AgentAskOption] = []
    input_hint: str | None = None
    multi: bool = False                     # 多选卡（关注主题定调）


class AgentTurnResponse(BaseModel):
    """一轮 Agent 执行的结果：新轨迹片段 + 会话状态。

    state：running_ask（挂起等用户答复）/ finished（finish 收口）/ idle（自然结束，可继续对话）
    """
    session_id: str
    mode: Literal["agent"] = "agent"
    deal: Literal["buy", "rent"] = "buy"    # T-R2：交易类型回显（前端/探针对账）
    state: Literal["running_ask", "finished", "idle"]
    ask: AgentAsk | None = None
    new_steps: list[dict]                       # 轨迹片段（判别字段 type）
    finished: bool
    report_available: bool = False
