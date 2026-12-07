"""Agent 层测试（V2-T02 重写）：护栏三件套 + 楼层一致性校验（规则层公共实现）+ .env 加载。

V1 的 LLM 解释层测试随 checkup_flow/hunt_flow 移除（ADR-0002）；
Agent 思考引擎行为测试在 test_agent_core.py / test_agent_sse.py。
"""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from api.app import app
from api.guards import GuardError, GuardedDAL, QueryBudget
from datapack import build_pack

CLIENT = TestClient(app)


@pytest.fixture()
def gdal(tmp_path):
    p = build_pack.build(tmp_path / "p.sqlite")
    conn = sqlite3.connect(p)
    yield GuardedDAL(conn)
    conn.close()


# ---- 护栏：白名单 ----

def test_guard_rejects_table_outside_whitelist(gdal):
    with pytest.raises(GuardError, match="非法表"):
        gdal._fetch("secrets", "SELECT * FROM secrets")


# ---- 护栏：单会话查表上限（超限熔断）----

def test_guard_query_budget_burnout(tmp_path):
    p = build_pack.build(tmp_path / "p.sqlite")
    conn = sqlite3.connect(p)
    budget = QueryBudget(max_queries=5, max_repeats=99)
    dal = GuardedDAL(conn, budget=budget)
    for i in range(5):
        dal.get_community("xjb")                     # 5 次合法
    with pytest.raises(GuardError, match="超限"):
        dal.get_community("xjb")
    conn.close()


def test_guard_budget_persists_across_dals(tmp_path):
    # 会话预算跨请求持久（app._budget 语义）：同一 budget 接力两个 DAL 实例
    p = build_pack.build(tmp_path / "p.sqlite")
    budget = QueryBudget(max_queries=3, max_repeats=99)
    c1 = sqlite3.connect(p)
    d1 = GuardedDAL(c1, budget=budget)
    d1.get_community("xjb")
    d1.get_community("wll")
    c1.close()
    c2 = sqlite3.connect(p)
    d2 = GuardedDAL(c2, budget=budget)
    d2.get_community("xsa")
    with pytest.raises(GuardError, match="超限"):
        d2.get_community("xjb")
    c2.close()


# ---- 护栏：循环检测 ----

def test_guard_repeats_detection(gdal):
    gdal.budget.max_repeats = 2
    gdal.get_price_rows("xjb")
    gdal.get_price_rows("xjb")
    with pytest.raises(GuardError, match="循环"):
        gdal.get_price_rows("xjb")                   # 第 3 次完全相同 → 熔断


def test_guard_normal_flow_within_budget(gdal):
    # 正常一次体检（含 R-MKT-01/02 共用取数）不触护栏
    from rules.engine import run_checkup
    res = run_checkup(gdal, "xjb", {"floor": "3/6", "reno": "精装:7"})
    assert res["score"] == 58
    assert gdal.budget.queries <= 15


# ---- 楼层一致性校验（V2-T01 下沉到规则层的公共实现；agent 工具层共用）----

def test_floor_conflict_invalid_format(dal):
    from rules.indicators import floor_conflict
    ok, msg = floor_conflict(dal, "xjb", "三层半")
    assert ok is None and "没看懂" in msg


def test_floor_conflict_f_gt_t(dal):
    from rules.indicators import floor_conflict
    ok, msg = floor_conflict(dal, "xjb", "18/6")
    assert ok is None and "不合常理" in msg


def test_floor_conflict_vs_building_table(dal):
    from rules.indicators import floor_conflict
    ok, msg = floor_conflict(dal, "r761", "15/18")    # r761 楼栋最高 11 层（v1 真实楼栋）
    assert ok is False and "矛盾" in msg and "WC_LD" in msg


def test_floor_conflict_valid_and_skip(dal):
    from rules.indicators import floor_conflict
    assert floor_conflict(dal, "r761", "3/6") == (True, "")
    assert floor_conflict(dal, "wll", "6/18") == (True, "")
    assert floor_conflict(dal, "xjb", "6/18") == (True, "")   # v1：xjb 楼层数未公开 → 放行走缺口


# ---- .env 加载 ----

def test_env_file_loader(tmp_path, monkeypatch):
    # .env 读取：注入缺失变量；进程环境变量优先；注释/引号/坏行容错
    from api.llm import load_env
    f = tmp_path / ".env"
    f.write_text("# 注释\nLLM_API_KEY=\"sk-test-123\"\nLLM_MODEL=deepseek-chat\nBADLINE\n",
                 encoding="utf-8")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    loaded = load_env(f)
    assert loaded["LLM_API_KEY"] == "sk-test-123" and "BADLINE" not in loaded
    import os
    assert os.environ["LLM_API_KEY"] == "sk-test-123" and os.environ["LLM_MODEL"] == "deepseek-chat"
    monkeypatch.setenv("LLM_MODEL", "qwen-plus")      # 真实环境优先，.env 不覆盖
    assert "LLM_MODEL" not in load_env(f)
    assert load_env(tmp_path / "nope.env") == {}      # 文件不存在静默跳过


def test_shared_evidence_repeat_exempt(dal):
    """共享证据表豁免重复循环检测（2026-12-06 真机：逐盘四环取证读市级共享行 6 次被误熔断）。"""
    import sqlite3

    from api.guards import GuardError, GuardedDAL, QueryBudget
    conn = sqlite3.connect(":memory:")
    conn.executescript("")
    conn.close()
    import sqlite3 as sq
    from datapack import build_pack
    import tempfile, pathlib
    pth = build_pack.build(pathlib.Path(tempfile.mkdtemp()) / "g.sqlite")
    conn2 = sq.connect(pth)
    g = GuardedDAL(conn2, budget=QueryBudget(), sid="shared1")
    for _ in range(8):                       # 市级共享行重复取证 8 次（> max_repeats 5）
        assert g.get_env_monitor("air") is not None
        assert g.get_env_facility("kinder", "杭州市余杭区") is not None
    try:                                     # 普通表同参重复仍要熔断（防真循环；上限 16）
        for _ in range(17):
            g.get_price_rows("xjb")
        assert False, "price 重复 17 次未熔断"
    except GuardError as e:
        assert "重复查询循环" in str(e)
    conn2.close()


def test_tool_loop_guard(dal):
    """工具调用层死循环检测（2026-12-06）：同工具同参 >5 次熔断收轮——SQL 层重复
    已因批量评分/共享证据合法化，LLM 真循环在这里拦。"""
    from api.agent import runtime as rt
    sess = {"session_id": "loop1", "mode": "agent", "profile": "first_need",
            "messages": [{"role": "system", "content": "s"}], "trajectory": [],
            "funnel": {"pending_candidates": [], "confirmed": None, "rings_evidenced": [],
                       "checkup_result": None},
            "waiting": None, "counters": {"steps": 0, "llm_calls": 0},
            "finished": False, "report": None, "candidates": [], "stage": "agent"}
    from conftest import FakeAgentLLM, call, tc
    fake = FakeAgentLLM([call("再查。", tc(f"l{i}", "list_tables", ring="env")) for i in range(8)])
    out = rt.run_turn(sess, fake, dal, {"text": "反复查"})
    guards = [s for s in out["new_steps"] if s["type"] == "guard"]
    assert guards and "tool_loop" in guards[0]["reason"]
    assert fake.calls == 6                                  # 第 6 次同参调用触发熔断
    pending = [m for m in sess["messages"] if m["role"] == "assistant" and m.get("tool_calls")]
    replied = {m["tool_call_id"] for m in sess["messages"] if m["role"] == "tool"}
    assert all(c["id"] in replied for a in pending for c in a["tool_calls"])   # 悬空回填完整


def test_bulk_scoring_separate_budget():
    """批量评分走独立预算通道（2026-12-06 真机：15 盘评分 ~195 次查询吃光会话 200 预算）。"""
    import sqlite3, tempfile, pathlib

    from api.guards import GuardedDAL, QueryBudget
    from api.agent import tools as tl
    from datapack import build_pack
    pth = build_pack.build(pathlib.Path(tempfile.mkdtemp()) / "b.sqlite")
    conn = sqlite3.connect(pth)
    g = GuardedDAL(conn, budget=QueryBudget(max_queries=10), sid="bulk1")   # 会话预算给得极小
    sess = {"session_id": "bulk1", "mode": "agent", "profile": "first_need",
            "messages": [], "trajectory": [],
            "funnel": {"pending_candidates": [], "confirmed": None, "rings_evidenced": [],
                       "checkup_result": None},
            "waiting": None, "counters": {"steps": 0, "llm_calls": 0},
            "finished": False, "report": None, "candidates": [], "stage": "agent"}
    out = tl.execute(sess, g, {"id": "t1", "name": "search_candidates",
                               "arguments": {"budget_min": 200, "budget_max": 500, "top_n": 5}})
    assert out["ok"] and out["for_llm"]["matched"] >= 15
    assert g.bulk_queries > 100                    # 批量通道确实承担了取数
    assert g.budget.queries <= 1                    # 会话预算几乎未动（list_communities 1 次）
    conn.close()
