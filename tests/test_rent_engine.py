"""T-R3（租房工单组）：租房体检后端全链——租房指标族/四画像/机构核查双层/性价比真交叉/
租房六锚基线/报告租房扩展（房源面+房东核查清单+deal 徽标）/prompt 租房流程段。"""

import sqlite3

import pytest

from api.agent import build_system_prompt
from api.agent import tools as T
from datapack.dal import DAL
from rules.engine import run_checkup
from rules.indicators_rent import RUBRIC_RENT, _validate_rubric_rent

# 租房六锚基线（T-R3 重录；default 画像 + 典型房源补充：2房·带中位报价·精装·4件家电·直租）
RENT_BASELINE = {"wll": 91, "yla": 89, "xwf": 89, "xsa": 88, "asl": 77, "xjb": 80}


def _rent_sup(dal, key, **over):
    band = dal.get_rent_band(key, "2房")
    sup = {"layout": "2房", "rent_offer": band["median_rent"], "rent_reno": "精装",
           "rent_appliances": "空调,洗衣机,冰箱,热水器", "renter_type": "个人直租",
           "from_listing": True}
    sup.update(over)
    return sup


def test_rubric_rent_valid():
    _validate_rubric_rent(RUBRIC_RENT)      # 缺 key/缺真交叉参数当场点名
    assert RUBRIC_RENT["RR-MKT-01"]["anomaly_floor"] == 0.70


def test_rent_six_anchor_baseline(pack):
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    for k, want in RENT_BASELINE.items():
        r = run_checkup(dal, k, _rent_sup(dal, k), profile="default", deal="rent")
        assert r["score"] == want, f"{k}: {r['score']} != {want}"
        assert r["deal"] == "rent"
        assert all(0 <= (x["rate"] or 0) <= 100 for x in r["rings"])   # 分不超满分（ind 租房感知）
    conn.close()


def test_rent_value_branches(pack):
    """性价比四分支：good/fair/poor/anomaly（钓鱼盘不给满分但强警示）。"""
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    b = dal.get_rent_band("xjb", "2房")
    cases = {
        "good": int(b["p25"] * 0.85),      # 低于合理带下限（未到异常线）
        "fair": b["median_rent"],
        "poor": int(b["p75"] * 1.25),
        "anomaly": int(b["p25"] * 0.5),
    }
    for tag, offer in cases.items():
        r = run_checkup(dal, "xjb", _rent_sup(dal, "xjb", rent_offer=offer),
                        profile="default", deal="rent")
        vm = [e for e in r["rings"][0]["entries"] if e["rule_id"] == "RR-MKT-01"][0]
        if tag == "anomaly":
            assert vm["score"] == RUBRIC_RENT["RR-MKT-01"]["anomaly"]
            assert "钓鱼盘" in vm["note"] or "异常低价" in vm["note"]
        elif tag == "good":
            assert vm["score"] == RUBRIC_RENT["RR-MKT-01"]["good"]
        elif tag == "poor":
            assert vm["score"] == RUBRIC_RENT["RR-MKT-01"]["poor"]
    # 缺报价 → gap 退出
    r = run_checkup(dal, "xjb", _rent_sup(dal, "xjb", rent_offer=None), profile="default", deal="rent")
    vm = [e for e in r["rings"][0]["entries"] if e["rule_id"] == "RR-MKT-01"][0]
    assert vm["n_type"] == "gap"
    conn.close()


def test_rent_credit_two_layers(pack):
    """租方信用双层：机构名录（在册满分/不在册 0 分 major/直租 na 退出）+ 挂牌风险。
    注意：engine 层分值带画像系数（score=max×环系数），裸量规值断言走指标层。"""
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    # 在册：从挂牌取一个真实中介名
    real_agency = [l["agency_name"] for l in dal.get_rent_listings("xjb")
                   if l["renter_type"] == "中介" and not l["risk_flag"]][0]
    r = run_checkup(dal, "xjb", _rent_sup(dal, "xjb", renter_type="中介", rent_agency=real_agency),
                    profile="default", deal="rent")
    cre1 = [e for e in r["rings"][3]["entries"] if e["rule_id"] == "RR-CRE-01"][0]
    assert cre1["score"] == cre1["max"] and "在册" in cre1["note"]      # 满分（乘系数后）
    # 不在册：虚构品牌 → major，0 分
    r = run_checkup(dal, "xjb", _rent_sup(dal, "xjb", renter_type="品牌公寓",
                                          rent_agency="杭州速寓公寓管理有限公司"),
                    profile="default", deal="rent")
    cre1 = [e for e in r["rings"][3]["entries"] if e["rule_id"] == "RR-CRE-01"][0]
    assert cre1["major"] and cre1["score"] == 0
    assert any(m["rule_id"] == "RR-CRE-01" for m in r["major_hits"])
    # 直租 → na（走核查清单，不进分母）
    r = run_checkup(dal, "xjb", _rent_sup(dal, "xjb"), profile="default", deal="rent")
    cre1 = [e for e in r["rings"][3]["entries"] if e["rule_id"] == "RR-CRE-01"][0]
    assert cre1["n_type"] == "na"
    # 隔断 → major；挂牌正常 → clean
    r = run_checkup(dal, "xjb", _rent_sup(dal, "xjb", risk_flag="partition"),
                    profile="default", deal="rent")
    cre2 = [e for e in r["rings"][3]["entries"] if e["rule_id"] == "RR-CRE-02"][0]
    assert cre2["major"] and cre2["score"] == 0
    # 指标层裸量规值复核（无画像系数）
    from rules.indicators_rent import all_indicators_rent
    com = dal.get_community("xjb")
    raw = {e["rule_id"]: e for e in all_indicators_rent(dal, com, _rent_sup(
        dal, "xjb", renter_type="中介", rent_agency=real_agency), 2026)}
    assert raw["RR-CRE-01"]["score"] == RUBRIC_RENT["RR-CRE-01"]["registered"]
    conn.close()


def test_rent_profiles_and_quality_focus(pack):
    """四画像权重生效（engine 层 max 对比）；家电/装修档位裸值走指标层。"""
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    sup_full = _rent_sup(dal, "xjb", rent_appliances="空调,洗衣机,冰箱,热水器,微波炉,烤箱")
    r_t = run_checkup(dal, "xjb", sup_full, profile="transition", deal="rent")
    r_q = run_checkup(dal, "xjb", sup_full, profile="quality", deal="rent")
    rate = lambda res, ring: [x for x in res["rings"] if x["ring"] == ring][0]
    assert rate(r_q, "quality")["max"] > rate(r_t, "quality")["max"]
    assert rate(r_t, "market")["max"] > rate(r_q, "market")["max"]
    # 指标层：家电满配/空配；装修档位 max=8（购房版 4）
    from rules.indicators_rent import all_indicators_rent
    com = dal.get_community("xjb")
    raw_full = {e["rule_id"]: e for e in all_indicators_rent(dal, com, sup_full, 2026)}
    raw_none = {e["rule_id"]: e for e in all_indicators_rent(
        dal, com, _rent_sup(dal, "xjb", rent_appliances=""), 2026)}
    assert raw_full["RR-QUAL-09"]["score"] == RUBRIC_RENT["RR-QUAL-09"]["full"]
    assert raw_none["RR-QUAL-09"]["n_type"] == "gap"
    for grade, want in (("毛坯", "poor"), ("豪装", "good")):
        raw = {e["rule_id"]: e for e in all_indicators_rent(
            dal, com, _rent_sup(dal, "xjb", rent_reno=grade), 2026)}
        e = raw["RR-QUAL-04"]
        assert e["score"] == RUBRIC_RENT["RR-QUAL-04"][want] and e["max"] == 8
    conn.close()


def test_rent_buy_isolation(pack):
    """deal 隔离：buy 路径六锚基线不受租房侧影响（与 test_engine_baseline 同口径复验一枚）。"""
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    r = run_checkup(dal, "wll", {"floor": "6/18", "reno": "精装:7"}, profile="first_need")
    assert r["score"] == 95                      # 购房版六锚基线（conftest 同值）
    assert r["deal"] == "buy"
    conn.close()


def _rent_sess(dal, key="xjb"):
    """make_report/compute_checkup 工具层测试会话（最小可跑形态）。"""
    return {"session_id": "t-rent", "mode": "agent", "deal": "rent", "profile": "transition",
            "funnel": {"pending_candidates": [], "confirmed": {"key": key, "name": "西溪北苑"},
                       "rings_evidenced": ["market", "quality", "env", "credit"],
                       "checkup_result": None},
            "messages": [], "trajectory": [], "waiting": None,
            "counters": {"steps": 0, "llm_calls": 0}, "finished": False, "report": None,
            "candidates": [], "canary": None, "legit_scores": set(), "stage": "agent"}


def test_compute_checkup_rent_tool(pack):
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    sess = _rent_sess(dal)
    band = dal.get_rent_band("xjb", "2房")
    out = T._t_compute_checkup(sess, dal, {
        "profile": "transition", "layout": "2房", "rent_offer": band["median_rent"],
        "rent_reno": "精装", "rent_appliances": "空调,洗衣机",
        "floor": "3/18", "orientation": "南", "daylight": "8", "ventilation": "好"})
    assert out["ok"], out["for_llm"]
    kinds = [s["kind"] for s in out["steps"] if s["type"] == "supplement.received"]
    assert {"rent_offer", "layout", "rent_reno", "floor"} <= set(kinds)
    # 购房画像混入租房会话 → 拒绝
    bad = T._t_compute_checkup(sess, dal, {"profile": "first_need"})
    assert not bad["ok"] and "租客画像" in bad["for_llm"]["error"]
    # 非法装修档/户型/报价类型 → 拒绝
    for args in ({"rent_reno": "奢华"}, {"layout": "4房"}, {"rent_offer": "四千"}):
        bad = T._t_compute_checkup(sess, dal, args)
        assert not bad["ok"]
    conn.close()


def test_make_report_rent_extras(pack):
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    sess = _rent_sess(dal)
    res = run_checkup(dal, "xjb", _rent_sup(dal, "xjb", renter_type="个人直租"),
                      profile="transition", deal="rent")
    sess["funnel"]["checkup_result"] = res
    out = T._t_make_report(sess, dal, {"narrative": "租房体检完成", "user_notes": []})
    assert out["ok"]
    rep = sess["report"]
    assert rep["deal"] == "rent"
    assert rep["listing_view"]["rent_offer"] == dal.get_rent_band("xjb", "2房")["median_rent"]
    assert rep["listing_view"]["layout"] == "2房"
    assert len(rep["landlord_checklist"]) == 5
    assert any("产证" in x["topic"] for x in rep["landlord_checklist"])
    # HTML 导出含租房徽标/房源面/核查清单
    from api.report_html import render_html
    html = render_html(rep, [])
    for frag in ("租房体检报告", "房源面", "月租报价", "房东核查清单", "租金贷"):
        assert frag in html
    conn.close()


def test_rent_prompt_flow_and_runtime_default():
    """租房流程段关键指令在位；熔断默认带为月租口径。"""
    p = build_system_prompt(deal="rent")
    for frag in ("房源级", "机构核查", "钓鱼盘", "transition", "不适用租房会话",
                 "RENT_LISTING", "房东核查清单"):
        assert frag in p, frag
    assert "{rent_default}" not in p          # 无未渲染占位符
    from api.agent import tools as TT
    assert "元/月" in TT.default_rent_budget_text()
    # buy 金样不因 T-R3 改动漂移（共享段/购房段未被触碰的证据）
    assert build_system_prompt(deal="buy") == build_system_prompt()


def test_rent_e2e_full_turn(monkeypatch):
    """E2E：建会话 deal=rent → 确认 → 四环取证 → 租房评分 → 报告 → finish（FakeLLM 剧本）。"""
    from api import llm, store
    from conftest import FakeAgentLLM, call, tc
    from fastapi.testclient import TestClient
    from api.app import app as _app
    client = TestClient(_app)
    fake = FakeAgentLLM([
        call("先确认小区。", tc("c1", "search_communities", query="西溪北苑")),
        call("查租金带与挂牌。", tc("c2", "query_data", table_code="RENT_AGG",
                                    filters={"community": "xjb", "layout": "2房"})),
        call("", tc("c3", "query_data", table_code="RENT_LISTING",
                    filters={"community": "xjb", "layout": "2房"})),
        call("", tc("c4", "query_data", table_code="PROPERTY", filters={"community": "xjb"})),
        call("", tc("c5", "query_data", table_code="AIR")),
        call("个人直租，核查一下名录留痕。", tc("c6", "query_data", table_code="AGENCY",
                                                 filters={"name": "个人房东（无）"})),
        call("评分。", tc("c7", "compute_checkup", profile="transition", layout="2房",
                          rent_offer=4050, rent_reno="精装", rent_appliances="空调,洗衣机,冰箱",
                          renter_type="个人直租", floor="3/18", from_listing=True)),
        call("出报告。", tc("c8", "make_report", narrative="租房体检完成：四环与性价比见分值。")),
        call("收口。", tc("c9", "finish", summary="西溪北苑 2房 4050/月 租房体检完成。")),
        call("押金常见押一付一/押一付三，以合同为准；签约前过一遍报告里的房东核查清单。"),
    ])
    monkeypatch.setattr(llm, "AGENT_LLM", fake)
    r = client.post("/api/agent/sessions", json={"message": "帮我看看西溪北苑 2 房 4050 这套",
                                                 "deal": "rent"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["deal"] == "rent" and body["finished"] and body["report_available"]
    sid = body["session_id"]
    sess = store.get(sid)
    assert sess["deal"] == "rent"
    types = [s["type"] for s in sess["trajectory"]]
    assert "supplement.received" in types and "ring.progress" in types and "report.ready" in types
    rep = client.get(f"/api/agent/sessions/{sid}/report").json()
    assert rep["deal"] == "rent"
    assert rep["listing_view"]["rent_offer"] == 4050 and rep["listing_view"]["layout"] == "2房"
    assert len(rep["landlord_checklist"]) == 5
    html = client.get(f"/api/agent/sessions/{sid}/report/export").text
    assert "租房体检报告" in html and "房东核查清单" in html
    # 响应与 turn.end 的 deal 回显（AgentTurnResponse 契约）
    r2 = client.post(f"/api/agent/sessions/{sid}/messages", json={"text": "押金一般是多少"})
    assert r2.status_code == 200


def test_buy_retro_listing_view(pack):
    """T-R6 购房版房源级改造：make_report buy 分支出 listing_view（楼层/装修/朝向/采光/通风）；
    prompt 购房段带房源级问询流标记；六锚分数不变（既有基线测试已钉，此处验叙事面）。"""
    import sqlite3 as sq
    from rules.engine import run_checkup as rc
    conn = sq.connect(pack)
    dal = DAL(conn)
    sess = {"session_id": "t-buy6", "mode": "agent", "deal": "buy", "profile": "first_need",
            "funnel": {"pending_candidates": [], "confirmed": {"key": "wll", "name": "未来里"},
                       "rings_evidenced": ["market", "quality", "env", "credit"],
                       "checkup_result": None},
            "messages": [], "trajectory": [], "waiting": None,
            "counters": {"steps": 0, "llm_calls": 0}, "finished": False, "report": None,
            "candidates": [], "canary": None, "legit_scores": set(), "stage": "agent"}
    res = rc(dal, "wll", {"floor": "6/18", "reno": "精装:7", "orientation": "南",
                          "daylight": "8", "ventilation": "好"}, profile="first_need")
    assert res["score"] == 95                       # 六锚分数不变（T-R6 只动叙事）
    sess["funnel"]["checkup_result"] = res
    out = T._t_make_report(sess, dal, {"narrative": "体检完成"})
    assert out["ok"]
    rep = sess["report"]
    assert rep["deal"] == "buy" and rep["listing_view"]["floor"] == "6/18"
    assert rep["listing_view"]["orientation"] == "南"
    assert "landlord_checklist" not in rep          # 核查清单是租房专属
    from api.report_html import render_html
    html = render_html(rep, [])
    assert "房源面（用户补充）" in html and "南" in html      # 全字段补充 → 值直出
    rep2 = dict(rep, listing_view={**rep["listing_view"], "ventilation": None})
    html2 = render_html(rep2, [])
    assert "通风" in html2 and "未补充" in html2              # 缺项如实标「未补充」
    p = build_system_prompt(deal="buy")
    assert "房源级问询流" in p and "房源面（用户补充的楼层" in p
    conn.close()


def test_buy_reno_plain_grade_r1_fix(pack):
    """R1 实测回灌：装修纯档位答复（prompt input_hint 示例引导「精装」裸词）不再落缺口——
    parse_reno 纯档位折算约定分；「档:分」格式与六锚基线不受影响。"""
    from rules.indicators import parse_reno
    assert parse_reno("精装:7") == ("精装", 7)          # 既有格式不动
    assert parse_reno("精装") == ("精装", 8)
    assert parse_reno("毛坯") == ("毛坯", 3)
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    r = run_checkup(dal, "wll", {"floor": "6/18", "reno": "精装"}, profile="first_need")
    qual = [e for x in r["rings"] if x["ring"] == "quality" for e in x["entries"]
            if e["rule_id"] == "R-QUAL-04"][0]
    assert qual["n_type"] != "gap" and "精装" in qual["note"]
    # 导出 HTML 含参谋总结（R1 发现②）
    from api.report_html import render_html
    rep = {**r, "narrative": "测试总结：月供约 5980 元/月（演示口径）。", "deal": "buy",
           "listing_view": {}, "user_notes": []}
    assert "参谋总结" in render_html(rep, [])
    conn.close()


def test_rating_words_r2_fix(pack):
    """R2 实测回灌①④：「不错/还行」档位词不再落 gap；档位折算分值注明不冒充数字自评。"""
    from rules.indicators import parse_user_rating
    assert parse_user_rating("不错") == 8 and parse_user_rating("还行") == 6
    assert parse_user_rating("8") == 8 and parse_user_rating("很差") == 2
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    r = run_checkup(dal, "wll", {"floor": "6/18", "reno": "精装:7", "daylight": "不错",
                                 "ventilation": "一般"}, profile="first_need")
    inds = {e["rule_id"]: e for x in r["rings"] for e in x["entries"]}
    assert inds["R-QUAL-07"]["n_type"] != "gap"
    assert "档位折算 8/10" in inds["R-QUAL-07"]["note"]
    assert "档位折算 4/10" in inds["R-QUAL-08"]["note"]
    conn.close()


def test_orientation_colloquial_r3_fix(pack):
    """R3 实测回灌：「朝南/向东南/朝南北」口语前缀可解析——同族（精装/不错/4/6层）第四例。"""
    from rules.indicators import parse_orientation
    assert parse_orientation("朝南") == "south"
    assert parse_orientation("向东南") == "semi"
    assert parse_orientation("朝南北") == "south"
    assert parse_orientation("南") == "south" and parse_orientation("南北") == "south"
    assert parse_orientation("朝北") == "north"
    assert parse_orientation("不知道") is None
