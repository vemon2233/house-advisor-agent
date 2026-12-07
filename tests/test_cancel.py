"""T-F4（前端体验工单组）：停止按钮的后端契约。

cancel 端点置世代取消标记 → iter_turn 步骤间隙生效（在飞 LLM 调用返回后）：
消息历史回滚到本轮前（防悬空 tool_call）、已流出轨迹保留 + turn.cancelled 标记、
已花调用计数保留（预算诚实）；陈旧取消（轮已结束）被世代隔离，不误杀下一轮。
"""

from pathlib import Path

from api import llm, store
from conftest import FakeAgentLLM, call, tc
from fastapi.testclient import TestClient
from api.app import app

client = TestClient(app)
FRONT = Path(__file__).resolve().parent.parent / "frontend"


def test_cancel_unknown_sid_404():
    assert client.post("/api/agent/sessions/nope/cancel").status_code == 404


def test_cancel_mid_turn(monkeypatch):
    """多步轮中取消：回滚 + 标记 + 计数保留 + 下一轮正常续聊（历史无悬空）。"""
    fake = FakeAgentLLM([call("先简单聊聊。")])            # 首轮纯文本建会话
    monkeypatch.setattr(llm, "AGENT_LLM", fake)
    r = client.post("/api/agent/sessions", json={"message": "帮我体检西溪北苑"})
    sid = r.json()["session_id"]
    llm0 = store.get(sid)["counters"]["llm_calls"]

    def cancel_now(msgs):                                  # 轮在飞时调 cancel（第一思考返回后）
        assert client.post(f"/api/agent/sessions/{sid}/cancel").status_code == 200
        return call("查表。", tc("c2", "query_data", table_code="PRICE_AGG",
                                filters={"community": "xjb"}))
    fake2 = FakeAgentLLM([cancel_now, call("不应到达——取消失守才会烧第二次")])
    monkeypatch.setattr(llm, "AGENT_LLM", fake2)
    r2 = client.post(f"/api/agent/sessions/{sid}/messages", json={"text": "详细说说"})
    assert r2.status_code == 200
    types = [s["type"] for s in r2.json()["new_steps"]]
    assert types == ["user.echo", "agent.thought", "agent.tool_call",
                     "agent.observation", "turn.cancelled"]   # 已流出保留 + 停止标记，无 final
    sess = store.get(sid)
    assert sess["messages"][-1]["role"] == "user"           # 回滚：本轮只剩用户消息
    assert not any(m.get("tool_calls") for m in sess["messages"][1:])   # 无悬空 tool_call
    assert sess["counters"]["llm_calls"] == llm0 + 1        # 已花调用保留（预算诚实）
    assert fake2.calls == 1

    fake3 = FakeAgentLLM([call("继续分析。")])               # 下一轮正常续聊（干净历史）
    monkeypatch.setattr(llm, "AGENT_LLM", fake3)
    r3 = client.post(f"/api/agent/sessions/{sid}/messages", json={"text": "继续"})
    assert r3.status_code == 200 and r3.json()["state"] == "idle"
    m3 = fake3.last_messages
    assert m3[0]["role"] == "system" and m3[-1]["role"] == "user"


def test_stale_cancel_harmless(monkeypatch):
    """轮结束后的取消（无在飞轮）：置标记但世代隔离，下一轮不受影响。"""
    fake = FakeAgentLLM([call("好。")])
    monkeypatch.setattr(llm, "AGENT_LLM", fake)
    r = client.post("/api/agent/sessions", json={"message": "西溪北苑体检"})
    sid = r.json()["session_id"]
    assert client.post(f"/api/agent/sessions/{sid}/cancel").status_code == 200
    fake2 = FakeAgentLLM([call("继续。")])
    monkeypatch.setattr(llm, "AGENT_LLM", fake2)
    r2 = client.post(f"/api/agent/sessions/{sid}/messages", json={"text": "继续"})
    assert "turn.cancelled" not in [s["type"] for s in r2.json()["new_steps"]]
    assert r2.json()["state"] == "idle" and fake2.calls == 1


def test_frontend_stop_sources():
    """前端源级钉子：停止钮（本槽在流时替换发送钮）/ AbortController 断流 / cancel 端点
    调用 / turn.cancelled 标记 / 思考中可输入。"""
    store_js = (FRONT / "src" / "stores" / "session.js").read_text(encoding="utf-8")
    assert "async stop" in store_js and "AbortController" in store_js and "/cancel" in store_js
    assert "busyHere" in store_js and "AbortError" in store_js
    api_js = (FRONT / "src" / "api.js").read_text(encoding="utf-8")
    assert "signal" in api_js
    step = (FRONT / "src" / "components" / "StepItem.vue").read_text(encoding="utf-8")
    assert "turn.cancelled" in step and "已手动停止" in step
    for v in ("ChatView.vue", "HuntView.vue"):
        src = (FRONT / "src" / "views" / v).read_text(encoding="utf-8")
        assert 'name="stop"' in src and "store.stop()" in src and "store.busyHere" in src, v
        assert "disabled=\"cur.finished\"" in src or "v-model=\"draft\"" in src   # 思考中可输入
    css = (FRONT / "src" / "tokens.css").read_text(encoding="utf-8")
    assert ".btn.stop" in css
