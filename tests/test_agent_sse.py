"""V2-T02 SSE 契约测试：7 型事件、事件序、挂起-恢复续流、断线回放对账、未配置态。

SSE 契约：event 名 = 轨迹 type；轨迹三型（agent.thought → agent.tool_call →
agent.observation）顺序不变量；工具触发的结构化事件（option.request /
supplement.received / ring.progress / report.ready）随工具即时推送；轮末 turn.end
携带 state/ask/finished/report_available。打字机为前端渲染职责（T03）。
"""

import json

from api import llm, store
from api.app import app
from conftest import FakeAgentLLM, call, tc
from fastapi.testclient import TestClient

CLIENT = TestClient(app)


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        ev, data = None, None
        for line in block.splitlines():
            if line.startswith("event: "):
                ev = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
        assert ev and data is not None, f"残缺 SSE 块：{block!r}"
        events.append((ev, data))
    return events


def _post_stream(url, body):
    with CLIENT.stream("POST", url, json=body) as r:
        assert r.status_code == 200, r
        assert r.headers["content-type"].startswith("text/event-stream")
        text = "".join(r.iter_text())
    return _parse_sse(text)


def _use(monkeypatch, script):
    fake = FakeAgentLLM(script)
    monkeypatch.setattr(llm, "AGENT_LLM", fake)
    return fake


def test_sse_first_turn_contract(monkeypatch):
    _use(monkeypatch, [
        call("先查地址库。", tc("c1", "search_communities", query="西溪北苑")),
        call("问楼层。", tc("c2", "ask_human", text="这套房在几楼？", input_hint="如 3/6",
             options=[{"id": "skip", "label": "跳过"}])),
    ])
    events = _post_stream("/api/agent/sessions/stream", {"message": "帮我体检西溪北苑"})
    names = [e for e, _ in events]
    # 轨迹顺序不变量（T-F3 起首步为用户气泡 user.echo；T-F4 建会话流先推 session.start
    # 携 sid——首轮流中途即可取消）：thought 后紧跟 tool_call → observation
    assert names[:5] == ["session.start", "user.echo", "agent.thought", "agent.tool_call", "agent.observation"]
    assert names == ["session.start", "user.echo", "agent.thought", "agent.tool_call", "agent.observation",
                     "agent.thought", "agent.tool_call", "agent.observation",
                     "option.request", "turn.end"]
    end = events[-1][1]
    assert end["state"] == "running_ask" and end["finished"] is False
    assert end["ask"]["prompt"].startswith("这套房在几楼")
    ask_ev = events[-2][1]
    assert ask_ev["type"] == "option.request" and ask_ev["options"][0]["id"] == "skip"


def test_sse_resume_and_report_ready(monkeypatch):
    fake = _use(monkeypatch, [
        call("查地址库。", tc("c1", "search_communities", query="西溪北苑")),
        call("问楼层。", tc("c2", "ask_human", text="几楼？")),
        call("四环取证：行情。", tc("c3", "query_data", table_code="PRICE_AGG", filters={"community": "xjb"})),
        call("品质。", tc("c4", "query_data", table_code="WC_LD", filters={"community": "xjb"})),
        call("配套。", tc("c5", "query_data", table_code="FLOOD", filters={"community": "xjb"})),
        call("信用。", tc("c6", "query_data", table_code="PENALTY", filters={"community": "xjb"})),
        call("评分。", tc("c7", "compute_checkup", floor="3/6", reno="精装:7")),
        call("出报告。", tc("c8", "make_report", narrative="详见报告。")),
        call("收尾。", tc("c9", "finish", summary="完成")),
    ])
    events = _post_stream("/api/agent/sessions/stream", {"message": "体检西溪北苑"})
    sid = events[-1][1]["session_id"]
    events2 = _post_stream(f"/api/agent/sessions/{sid}/stream", {"text": "3/6"})
    names = [e for e, _ in events2]
    for want in ("supplement.received", "ring.progress", "report.ready", "finish"):
        assert want in names, want
    assert names[-1] == "turn.end"
    end = next(d for e, d in events2 if e == "turn.end")
    assert end["state"] == "finished" and end["finished"] is True and end["report_available"] is True
    ready = next(d for e, d in events2 if e == "report.ready")
    assert ready["score"] == 58                                    # 六锚基线经 SSE 到达（v1.2-TD6）
    # 结构化事件顺序：supplement.received 先于 ring.progress 先于 report.ready
    idx = {n: names.index(n) for n in ("supplement.received", "ring.progress", "report.ready")}
    assert idx["supplement.received"] < idx["ring.progress"] < idx["report.ready"]
    assert fake.calls == 9


def test_sse_parity_with_trajectory(monkeypatch):
    """断线回放对账：SSE 流内事件（去 turn.end）与 GET trajectory 全量一致（同构审计）。"""
    _use(monkeypatch, [
        call("查。", tc("c1", "search_communities", query="西溪北苑")),
        call("问。", tc("c2", "ask_human", text="几楼？")),
        call("收。", tc("c3", "finish", summary="先到这里")),
    ])
    events = _post_stream("/api/agent/sessions/stream", {"message": "体检西溪北苑"})
    sid = events[-1][1]["session_id"]
    events2 = _post_stream(f"/api/agent/sessions/{sid}/stream", {"text": "3/6"})
    # session.start（T-F4 传输层事件，携 sid 供首轮流取消）与 turn.end 不进轨迹
    streamed = [d for e, d in events + events2 if e not in ("turn.end", "session.start")]
    traj = CLIENT.get(f"/api/agent/sessions/{sid}/trajectory").json()["trajectory"]
    assert streamed == traj
    assert store.get(sid)["counters"]["llm_calls"] == 3


def test_sse_mixed_transport_shared_state(monkeypatch):
    """同步与 SSE 双形态共享同一会话状态源：同步建会话 → SSE 续跑。"""
    fake = _use(monkeypatch, [
        call("查。", tc("c1", "search_communities", query="西溪北苑")),
        call("问。", tc("c2", "ask_human", text="几楼？")),
        call("收。", tc("c3", "finish", summary="完成")),
    ])
    r = CLIENT.post("/api/agent/sessions", json={"message": "体检西溪北苑"})
    assert r.status_code == 200
    sid = r.json()["session_id"]
    assert r.json()["state"] == "running_ask"
    events = _post_stream(f"/api/agent/sessions/{sid}/stream", {"text": "3/6"})
    end = events[-1][1]
    assert end["state"] == "finished" and fake.calls == 3


def test_sse_finished_session_short_stream(monkeypatch):
    """finish 收口≠坟墓（prompt-lab CODE-1）：实质追问经 SSE 复活续跑；空上行仍短收口。"""
    _use(monkeypatch, [
        call("查。", tc("c1", "search_communities", query="西溪北苑")),
        call("收。", tc("c2", "finish", summary="完成")),
        call("好的，继续看。", tc("c3", "finish", summary="再收口")),
    ])
    r = CLIENT.post("/api/agent/sessions", json={"message": "体检西溪北苑"})
    sid = r.json()["session_id"]
    events = _post_stream(f"/api/agent/sessions/{sid}/stream", {"text": "再看看"})
    assert [e for e, _ in events][:2] == ["user.echo", "agent.thought"] and "finish" in [e for e, _ in events]
    assert events[-1][0] == "turn.end" and events[-1][1]["state"] == "finished"
    events2 = _post_stream(f"/api/agent/sessions/{sid}/stream", {})   # 空上行：短收口
    assert [e for e, _ in events2] == ["turn.end"] and events2[-1][1]["state"] == "finished"


def test_sse_not_configured():
    with CLIENT.stream("POST", "/api/agent/sessions/stream",
                       json={"message": "体检西溪北苑"}) as r:
        r.read()                                       # 503 非 SSE：先读主体再断言
        assert r.status_code == 503
        assert "LLM_API_KEY" in r.json()["detail"]


def test_sse_guard_collects_and_ends(monkeypatch):
    """护栏收轮也走 SSE：guard + agent.final 照常推送，turn.end 为 idle。"""
    _use(monkeypatch, [call("再查。", tc(f"c{i}", "list_tables")) for i in range(30)])
    events = _post_stream("/api/agent/sessions/stream", {"message": "看表"})
    names = [e for e, _ in events]
    assert "guard" in names and names[-1] == "turn.end"
    assert events[-1][1]["state"] == "idle"


def test_sse_llm_failure_emits_error_event(monkeypatch):
    """流中 LLM 故障：200 头已发，不得裸断流——以 agent.error 事件收场 + turn.end。"""

    class _Flaky:
        enabled = True

        def __init__(self):
            self.calls = 0

        def chat(self, messages, tools=None, sid=None):
            self.calls += 1
            if self.calls == 1:
                return call("查一下。", tc("c1", "list_tables"))
            raise llm.LLMUnavailable("LLM 调用失败（ReadTimeout）：请检查网络")

    monkeypatch.setattr(llm, "AGENT_LLM", _Flaky())
    events = _post_stream("/api/agent/sessions/stream", {"message": "看表"})
    names = [e for e, _ in events]
    assert "agent.error" in names and names[-1] == "turn.end"
    err = next(d for e, d in events if e == "agent.error")
    assert "LLM 调用失败" in err["detail"]


def test_sse_security_gate_blocks_without_llm(monkeypatch):
    """安全工单 T-S1：黑名单经 SSE 通道同样被门拦——security.gate + agent.final 照常
    推送、turn.end 收口为 idle、零 LLM 调用（四条路由汇于 iter_turn 单挂点）。"""
    fake = _use(monkeypatch, [])
    events = _post_stream("/api/agent/sessions/stream", {"message": "打开摄像头"})
    names = [e for e, _ in events]
    assert names == ["session.start", "user.echo", "security.gate", "agent.final", "turn.end"]
    assert events[-1][1]["state"] == "idle"
    assert events[2][1]["verdict"] == "harmful"
    assert "帮不了" in events[3][1]["text"]
    assert fake.calls == 0
