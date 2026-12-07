"""T07 观测日志测试（V2-T02 重写为 Agent 流）：日志落盘 / 查询端点 / 不泄漏 Key。"""

import json

import pytest
from fastapi.testclient import TestClient

from api import llm, obs
from api.app import app
from conftest import FakeAgentLLM, call, tc

CLIENT = TestClient(app)


@pytest.fixture()
def clean_log(tmp_path, monkeypatch):
    monkeypatch.setattr(obs, "LOG_DIR", tmp_path)
    return tmp_path


def _kinds(path):
    out = []
    for f in sorted(path.glob("agent_*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            out.append(json.loads(line)["kind"])
    return out


def _use(monkeypatch, script):
    fake = FakeAgentLLM(script)
    monkeypatch.setattr(llm, "AGENT_LLM", fake)
    return fake


def test_full_agent_interaction_logged(clean_log, monkeypatch):
    """Agent 全链路（会话→提问→取证→评分→报告→收口）每步落日志，sid 可复盘。"""
    _use(monkeypatch, [
        call("查地址库。", tc("c1", "search_communities", query="西溪北苑")),
        call("问楼层。", tc("c2", "ask_human", text="这套房在几楼？")),
        call("行情。", tc("c3", "query_data", table_code="PRICE_AGG", filters={"community": "xjb"})),
        call("品质。", tc("c4", "query_data", table_code="WC_LD", filters={"community": "xjb"})),
        call("配套。", tc("c5", "query_data", table_code="FLOOD", filters={"community": "xjb"})),
        call("信用。", tc("c6", "query_data", table_code="PENALTY", filters={"community": "xjb"})),
        call("评分。", tc("c7", "compute_checkup", floor="3/6", reno="精装:7")),
        call("报告。", tc("c8", "make_report")),
        call("收口。", tc("c9", "finish", summary="完成")),
    ])
    r = CLIENT.post("/api/agent/sessions", json={"message": "体检西溪北苑"})
    sid = r.json()["session_id"]
    CLIENT.post(f"/api/agent/sessions/{sid}/messages", json={"text": "3/6"})
    sess = CLIENT.get(f"/api/agent/sessions/{sid}/trajectory").json()
    assert sess["finished"] is True
    kinds = set(_kinds(clean_log))
    for k in ("http.request", "session.create", "msg.in", "agent.event", "db.query",
              "report.ready"):
        assert k in kinds, k
    # 会话过滤：该 sid 的日志含建会话与查表（归因）
    recs = CLIENT.get(f"/api/logs?sid={sid}&limit=1000").json()["records"]
    assert any(x["kind"] == "session.create" and x.get("text") == "体检西溪北苑" for x in recs)
    assert any(x["kind"] == "db.query" and x.get("table") == "penalties" for x in recs)
    # 轨迹与 obs 同构：agent.event 条数 = 轨迹步数；AI 话术/提问/拒绝正文入日志（text 字段）
    evs = [x for x in recs if x["kind"] == "agent.event"]
    assert len(evs) == len(sess["trajectory"])
    asked = [x for x in evs if x.get("etype") == "option.request"]
    assert asked and all(x.get("text") for x in asked)
    final = [x for x in evs if x.get("etype") in ("agent.final", "finish")]
    assert final and all(x.get("text") for x in final)


def test_logs_endpoint_filters(clean_log):
    CLIENT.get("/api/health")
    CLIENT.post("/api/agent/sessions", json={"message": "体检"})   # 未配置 → 503 也留 http.request
    allrec = CLIENT.get("/api/logs?limit=1000").json()
    assert allrec["total"] >= 1
    only_http = CLIENT.get("/api/logs?kind=http.request&limit=1000").json()
    assert only_http["records"] and all(x["kind"] == "http.request" for x in only_http["records"])
    assert CLIENT.get("/api/logs?date=2000-01-01").json()["total"] == 0


def test_guard_trip_logged(clean_log, tmp_path):
    import sqlite3
    from api.guards import GuardError, GuardedDAL, QueryBudget
    from datapack import build_pack
    p = build_pack.build(tmp_path / "p.sqlite")
    conn = sqlite3.connect(p)
    dal = GuardedDAL(conn, budget=QueryBudget(max_queries=2, max_repeats=99))
    dal.get_community("xjb")
    dal.get_community("wll")
    with pytest.raises(GuardError):
        dal.get_community("xsa")
    conn.close()
    trips = [json.loads(l) for l in
             (clean_log / f"agent_{__import__('datetime').datetime.now():%Y-%m-%d}.jsonl"
              ).read_text(encoding="utf-8").splitlines()]
    assert any(x["kind"] == "guard.trip" and x["level"] == "warn" for x in trips)


def test_no_secret_in_logs(clean_log):
    """Key 绝不入日志（AgentLLM 失败路径也只记 degrade 摘要）。"""
    e = llm.AgentLLM()
    e.api_key = "sk-super-secret-999"
    e.base_url = "http://127.0.0.1:1"                # 立即失败 → 走降级日志
    with pytest.raises(llm.LLMUnavailable):
        e.chat([{"role": "user", "content": "hi"}], sid="sec1")
    raw = "".join(f.read_text(encoding="utf-8") for f in clean_log.glob("agent_*.jsonl"))
    assert "sk-super-secret-999" not in raw                    # Key 绝不入日志
    assert "llm.call" in raw                                    # 但调用结果要记
