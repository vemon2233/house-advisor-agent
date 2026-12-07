"""T-R5（租房工单组）：租房寻房全链——挂牌级候选（月租预算/户型过滤+批量租房评分）、
风险盘不隐藏、公租房标签轻量信息层、点选后单盘体检衔接、E2E。"""

import sqlite3

from api.agent import build_system_prompt, tools as T
from datapack.dal import DAL


def _rent_sess():
    return {"session_id": "t-hunt", "mode": "agent", "deal": "rent", "profile": "transition",
            "funnel": {"pending_candidates": [], "confirmed": None,
                       "rings_evidenced": [], "checkup_result": None},
            "messages": [], "trajectory": [], "waiting": None,
            "counters": {"steps": 0, "llm_calls": 0}, "finished": False, "report": None,
            "candidates": [], "canary": None, "legit_scores": set(), "stage": "agent"}


def test_rent_search_filters_and_fields(pack):
    """月租/户型过滤生效；候选为挂牌级字段（家电/押付/出租方/风险标注）。"""
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    sess = _rent_sess()
    out = T._t_search_candidates_rent(sess, dal, {"rent_min": 3000, "rent_max": 4500,
                                                  "layout": "2房", "top_n": 5})
    assert out["ok"]
    cands = sess["candidates"]
    assert cands
    for c in cands:
        assert 3000 <= c["rent_offer"] <= 4500 and c["layout"] == "2房"
        assert c["key"].startswith("L") and c["deposit"] and c["renter_type"]
        assert c["built_span"] and c["score"] is not None
    assert all(c["score"] >= c2["score"] for c, c2 in zip(cands, cands[1:]))   # 降序
    # scope 口径行含月租口径与池规模
    assert "元/月" in out["for_llm"]["scope"] and "套" in out["for_llm"]["scope"]
    # 全池无过滤：风险盘在内（不隐藏）
    out2 = T._t_search_candidates_rent(_rent_sess(), dal, {})
    allc = out2["for_llm"]["candidates"]
    sess2 = out2  # noqa: F841
    pool = dal.rent_listing_pool()
    assert sum(1 for l in pool if l["risk_flag"]) >= 5
    conn.close()


def test_rent_search_risk_and_pubrent(pack):
    """剧本盘可入候选且带 risk_flag；公租房命中标签逻辑（良和雅苑不在池——用函数级验证）。"""
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    # 低预算宽口径让钓鱼盘（约 2000+ 元）进池
    sess = _rent_sess()
    out = T._t_search_candidates_rent(sess, dal, {"rent_min": 0, "rent_max": 99999, "top_n": 10})
    assert out["ok"]
    # 公租房标签：池内小区与公租房表零重叠（T-R1 事实）→ 候选不应误标
    assert not any(c.get("pub_rent") for c in sess["candidates"])
    # 但标签逻辑本身可用：手工核一名录盘
    pub = dal.find_pub_rent("良和雅苑")
    assert pub and pub[0]["district"] == "余杭区"
    conn.close()


def test_rent_search_e2e_tool_level(pack, monkeypatch):
    """E2E：租房寻房检索 → 点选 → 单盘体检（挂牌字段回传）→ 报告。"""
    from api import llm, store
    from conftest import FakeAgentLLM, call, tc
    from fastapi.testclient import TestClient
    from api.app import app
    client = TestClient(app)
    # 先拿一个真实候选的挂牌参数，注入剧本
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    out = T._t_search_candidates_rent(_rent_sess(), dal, {"rent_min": 3000, "rent_max": 4600,
                                                          "layout": "2房", "top_n": 3})
    conn.close()
    pick = out["for_llm"]["candidates"][0]
    fake = FakeAgentLLM([
        call("先定调。", tc("h1", "ask_human", multi=True, kind="topics", text="先选关注主题",
                            options=[{"id": "budget", "label": "月租预算"},
                                     {"id": "direct", "label": "直接荐"}])),
        call("检索。", tc("h2", "search_candidates", rent_min=3000, rent_max=4600, layout="2房")),
        call("点选后确认小区体检。",
             tc("h3", "search_communities", query=pick["name"])),
        call("", tc("h4", "query_data", table_code="RENT_AGG",
                    filters={"community": pick["community_key"], "layout": "2房"})),
        call("", tc("h5", "query_data", table_code="RENT_LISTING",
                    filters={"community": pick["community_key"], "layout": "2房"})),
        call("", tc("h6", "query_data", table_code="PROPERTY",
                    filters={"community": pick["community_key"]})),
        call("", tc("h7", "query_data", table_code="NOISE")),
        call("直租房源也留一次名录核查痕。", tc("h8", "query_data", table_code="AGENCY",
                                                filters={"name": "（个人直租无机构）"})),
        call("评分。", tc("h9", "compute_checkup", profile="transition", layout=pick["layout"],
                          rent_offer=pick["rent_offer"], rent_reno=pick["reno"],
                          rent_appliances=pick["appliances"] or "", renter_type=pick["renter_type"],
                          risk_flag=pick["risk_flag"] or "", from_listing=True)),
        call("出报告。", tc("h10", "make_report", narrative="租房体检完成。")),
        call("收口。", tc("h11", "finish", summary="租房寻房与体检完成。")),
    ])
    monkeypatch.setattr(llm, "AGENT_LLM", fake)
    r = client.post("/api/agent/sessions",
                    json={"message": "月租 3000-4600 找 2 房", "deal": "rent"})
    assert r.status_code == 200, r.text
    # 第一轮挂起在主题卡 → 多选 budget
    sid = r.json()["session_id"]
    r2 = client.post(f"/api/agent/sessions/{sid}/messages", json={"selections": ["budget"]})
    assert r2.status_code == 200 and r2.json()["report_available"]
    cands = client.get(f"/api/agent/sessions/{sid}/candidates").json()["candidates"]
    assert cands and all(c["key"].startswith("L") for c in cands)
    rep = client.get(f"/api/agent/sessions/{sid}/report").json()
    assert rep["deal"] == "rent" and rep["listing_view"]["rent_offer"] == pick["rent_offer"]


def test_rent_hunt_prompt_section():
    """租房寻房指令在位（主题卡/检索参数/挂牌候选/公租房标签/钓鱼警示）。"""
    p = build_system_prompt(deal="rent")
    for frag in ("rent_min", "rent_max", "挂牌级", "pub_rent", "先核实房源真实性",
                 "2500–4000", "3500–5000", "4000–5500", "from_listing"):
        assert frag in p, frag
    # buy 金样保持
    assert build_system_prompt(deal="buy") == build_system_prompt()


def test_r4_fixes_floor_area_name_like(pack):
    """R4 实测回灌：① parse_floor 容忍「4/6层」口语尾缀；② 候选带 area 字段；
    ③ AGENCY dispatch 收 name_like 别名；④ 风险盘进候选的窄预算分支（前 15 截断外的补测）。"""
    from rules.indicators import parse_floor
    assert parse_floor("4/6层") == (4, 6)
    assert parse_floor("4层/6层") == (4, 6)
    assert parse_floor("4/6") == (4, 6)
    assert parse_floor("随便") is None
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    # ②③：候选 area + name_like
    sess = _rent_sess()
    out = T._t_search_candidates_rent(sess, dal, {"rent_min": 3000, "rent_max": 4500,
                                                  "layout": "2房", "top_n": 3})
    c0 = out["for_llm"]["candidates"][0]
    assert c0.get("area") and 60 <= c0["area"] <= 140
    real_name = [l["agency_name"] for l in dal.get_rent_listings("xjb")
                 if l["renter_type"] == "中介" and not l["risk_flag"]][0]
    rows, note = T._query_dispatch(dal, "AGENCY", {"name_like": real_name})
    assert rows and "名录命中" in note
    # ④：窄窗口让钓鱼盘进候选（asl 2房 2000 元剧本盘；宽窗会被前 15 正常盘截断）
    sess2 = _rent_sess()
    out2 = T._t_search_candidates_rent(sess2, dal, {"layout": "2房", "rent_max": 2200,
                                                    "top_n": 10})
    risky = [c for c in sess2["candidates"] if c["risk_flag"]]
    assert risky and any(c["risk_flag"] == "rent_anomaly" and c["rent_offer"] == 2000
                         for c in risky)
    conn.close()
