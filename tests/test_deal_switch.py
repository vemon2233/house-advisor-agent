"""T-F2（前端体验工单组）：AI 意图无感切换全链。

买页说租房 → LLM 调 switch_deal → 会话 deal 翻面 + 系统提示词重写（canary 同令牌重埋）
+ deal.switched 事件 + 固定模板收轮；deal 味漏斗清空、实体锚 confirmed 保留。
前端侧以源码级钉子覆盖（store 槽对象原地移交 / StepItem 标记 / 静默换 URL）。
"""

from pathlib import Path

from api import llm
from api.agent import build_system_prompt
from api.agent import tools as T
from api.app import _new_agent_session
from conftest import FakeAgentLLM, call, tc
from fastapi.testclient import TestClient
from api.app import app

client = TestClient(app)
FRONT = Path(__file__).resolve().parent.parent / "frontend"


def test_prompt_switch_instruction_shared():
    """switch_deal 指令进 _HEAD 共享段：买/租两向对称生效。"""
    for deal in ("buy", "rent"):
        p = build_system_prompt(deal=deal)
        assert "# 模式切换" in p and "switch_deal" in p
    # 工具 schema 在列
    names = [s["function"]["name"] for s in T.schemas()]
    assert "switch_deal" in names


def test_switch_tool_flips_state():
    """工具层：deal 翻面 + deal 味漏斗清空 + confirmed 实体锚保留；同 deal 幂等不翻。"""
    sess = _new_agent_session("first_need", "buy")
    sess["funnel"].update({"confirmed": "xjb", "rings_evidenced": ["market", "quality"],
                           "checkup_result": {"score": 88}, "pending_candidates": [{"key": "C1"}]})
    sess["candidates"] = [{"key": "C1"}]
    out = T._t_switch_deal(sess, None, {"deal": "rent"})
    assert out["ok"] and out["switched"] == "rent"
    assert sess["deal"] == "rent"
    assert sess["funnel"]["confirmed"] == "xjb"          # 小区共享，翻面不重消歧
    assert sess["funnel"]["rings_evidenced"] == [] and sess["funnel"]["checkup_result"] is None
    assert sess["candidates"] == []
    # 同 deal：幂等，无 switched 标志（runtime 不收轮）
    out2 = T._t_switch_deal(sess, None, {"deal": "rent"})
    assert out2["ok"] and "switched" not in out2 and "已处于" in out2["for_llm"]["note"]
    # 非法参数
    out3 = T._t_switch_deal(sess, None, {"deal": "sell"})
    assert not out3["ok"]


def test_e2e_switch_buy_to_rent(monkeypatch):
    """E2E：buy 会话说「不买了改租房」→ deal.switched + 固定模板收轮；下一轮 system
    已是租房版 prompt（canary 重埋）——无感切换的后端契约。"""
    fake = FakeAgentLLM([
        call("好的，换到租房模式。", tc("h1", "switch_deal", deal="rent")),
    ])
    monkeypatch.setattr(llm, "AGENT_LLM", fake)
    r = client.post("/api/agent/sessions", json={"message": "算了，不买了，我想租房"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["deal"] == "rent"
    types = [s["type"] for s in body["new_steps"]]
    assert "deal.switched" in types
    sw = next(s for s in body["new_steps"] if s["type"] == "deal.switched")
    assert sw["deal"] == "rent"
    finals = [s for s in body["new_steps"] if s["type"] == "agent.final"]
    assert finals and "已为你切换到租房模式" in finals[-1]["text"] and "月租预算" in finals[-1]["text"]
    assert fake.calls == 1                                    # 固定模板收轮：不烧第二次 LLM
    sid = body["session_id"]
    # 第二轮：system 消息已是租房版（startswith 租房 prompt + canary 尾块非空）
    fake2 = FakeAgentLLM([call("先确认小区。")])
    monkeypatch.setattr(llm, "AGENT_LLM", fake2)
    r2 = client.post(f"/api/agent/sessions/{sid}/messages", json={"text": "西溪北苑租两房怎么样"})
    assert r2.status_code == 200 and r2.json()["deal"] == "rent"
    m0 = fake2.last_messages[0]
    assert m0["role"] == "system"
    rent_p = build_system_prompt(deal="rent")
    assert m0["content"].startswith(rent_p) and len(m0["content"]) > len(rent_p)   # canary 已重埋
    # 消息完整性：switch 轮的 assistant(tool_calls) 已有 tool 回填（无悬空 → 第二轮 200 即证）


def test_e2e_switch_rent_to_buy_and_same_deal(monkeypatch):
    """反向（rent→buy）对称；同 deal 调用不触发事件、对话继续。"""
    fake = FakeAgentLLM([
        call("好，回到买房。", tc("h1", "switch_deal", deal="buy")),
    ])
    monkeypatch.setattr(llm, "AGENT_LLM", fake)
    r = client.post("/api/agent/sessions", json={"message": "算了，还是想买房", "deal": "rent"})
    assert r.status_code == 200
    body = r.json()
    assert body["deal"] == "buy"
    assert "deal.switched" in [s["type"] for s in body["new_steps"]]

    # 同 deal：观察返回「已处于」，无事件，轮不收束（LLM 继续正常回复）
    fake2 = FakeAgentLLM([
        call("", tc("h1", "switch_deal", deal="buy")),
        call("我们继续看房。"),
    ])
    monkeypatch.setattr(llm, "AGENT_LLM", fake2)
    r2 = client.post("/api/agent/sessions", json={"message": "帮我看看西溪北苑 3 房"})
    sid = r2.json()["session_id"]
    types = [s["type"] for s in r2.json()["new_steps"]]
    assert "deal.switched" not in types
    assert fake2.calls == 2                                   # 轮未因切换收束


def test_frontend_switch_sources():
    """前端源级钉子：store 槽对象原地移交 + 静默换 URL；StepItem 渲染切换标记。"""
    store_js = (FRONT / "src" / "stores" / "session.js").read_text(encoding="utf-8")
    assert "deal.switched" in store_js and "_switchDeal" in store_js
    assert "router.replace" in store_js and "_keyOf" in store_js
    step = (FRONT / "src" / "components" / "StepItem.vue").read_text(encoding="utf-8")
    assert "deal.switched" in step and "已切换到" in step
