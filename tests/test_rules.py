"""T03 规则引擎单测：每条规则的每个给分档位 + 边界（验收：覆盖率 ≥90%）。

只读用例走共享包（conftest.dal）；改数据用例走 tmp 包（build 到 tmp_path 后 SQL 改行）。
"""

import sqlite3

import pytest

from datapack import build_pack
from datapack.dal import DAL
from rules import indicators
from rules.engine import run_checkup

SUP = {"floor": "6/18", "reno": "精装:7"}


@pytest.fixture()
def tmp_dal(tmp_path):
    p = build_pack.build(tmp_path / "p.sqlite")
    conn = sqlite3.connect(p)
    yield DAL(conn), conn
    conn.close()


def _entries(dal, key, sup=SUP, today_year=2026):
    return {(e["rule_id"]): e for e in indicators.all_indicators(dal, dal.get_community(key), sup, today_year)}


# ---- R-MKT-01 单价带 ----

def test_mkt01_within(tmp_dal):
    dal, _ = tmp_dal
    e = _entries(dal, "wll")["R-MKT-01"]
    assert e["score"] == 7 and e["max"] == 10          # 均值不可能出 [0.96,1.04]×base → 恒合理带


def test_mkt01_below_and_above(tmp_dal):
    dal, conn = tmp_dal
    conn.execute("UPDATE price_agg SET avg_price = 20000 WHERE community='wll'")   # 远低于带
    conn.commit()
    assert _entries(dal, "wll")["R-MKT-01"]["score"] == 10
    conn.execute("UPDATE price_agg SET avg_price = 40000 WHERE community='wll'")   # 高于带上限
    conn.commit()
    assert _entries(dal, "wll")["R-MKT-01"]["score"] == 3


def test_mkt01_gap(tmp_dal):
    dal, conn = tmp_dal
    conn.execute("DELETE FROM price_agg WHERE community='wll'")
    conn.commit()
    e = _entries(dal, "wll")["R-MKT-01"]
    assert e["n_type"] == "gap" and e["max"] == 0


# ---- R-MKT-02 成交活跃 ----

def test_mkt02_active_weak_gap(tmp_dal):
    dal, conn = tmp_dal
    assert _entries(dal, "xjb")["R-MKT-02"]["score"] == 6       # 月均 4+ 套
    assert _entries(dal, "asl")["R-MKT-02"]["score"] == 2       # 月均 0 套（round 后全 0）
    conn.execute("DELETE FROM price_agg WHERE community='xjb'")
    conn.commit()
    e = _entries(dal, "xjb")["R-MKT-02"]
    assert e["n_type"] == "gap" and e["score"] == 0             # 缺数据 ≠ 流动性差


# ---- R-MKT-03 楼层（用户补充）----

def test_mkt03_floor_positions(dal):
    for floor, want in (("6/18", 6), ("10/18", 6), ("1/18", 3), ("18/18", 3)):
        e = {(x["rule_id"]): x for x in indicators.all_indicators(
            dal, dal.get_community("wll"), {"floor": floor, "reno": "精装:7"}, 2026)}["R-MKT-03"]
        assert e["score"] == want, floor
    e = _entries(dal, "wll", sup={"floor": "垃圾输入", "reno": ""})["R-MKT-03"]
    assert e["n_type"] == "gap"                                 # 非法输入按缺失退出


# ---- R-MKT-04 性价比真交叉 ----

def test_mkt04_quality_tiers_and_credit_cap(dal):
    # xsa：品质 92%（高档）+ 价格 0.84 ≤ 0.95 → 本应满分，但开发主体严重处罚 → 封顶 5
    e = _entries(dal, "xsa")["R-MKT-04"]
    assert e["score"] == 5 and "封顶" in e["note"] and "高档" in e["note"]
    # wll：品质 100%（高档）+ 比值 1.09 ∈ [0.95,1.15] → 合理带 5
    e = _entries(dal, "wll")["R-MKT-04"]
    assert e["score"] == 5 and "高档" in e["note"] and "处于合理带" in e["note"]
    # asl：品质 54%（低档）+ 比值 1.02 > 0.95 → 溢价 2
    e = _entries(dal, "asl")["R-MKT-04"]
    assert e["score"] == 2 and "低档" in e["note"] and "溢价" in e["note"]


def test_mkt04_quality_empty_fallback(dal):
    # 品质环无已核指标 → 纯价格带判断（中档带 [0.88,1.06]）；wll 比值 1.0877 > 1.06 → 溢价
    com = dal.get_community("wll")
    e = indicators._value_for_money(dal, com, [])
    assert "无已核指标" in e["note"] and e["score"] == 2


def test_mkt04_tier_boundaries(tmp_dal):
    dal, conn = tmp_dal
    # 拉高/压低先验价触发各档给分（品质不变，动 communities.base_price）
    conn.execute("UPDATE communities SET base_price=25000 WHERE key='wll'")     # 0.877 ≤ 0.95 高档带下限 → good
    conn.commit()
    assert _entries(dal, "wll")["R-MKT-04"]["score"] == 8
    conn.execute("UPDATE communities SET base_price=36000 WHERE key='wll'")     # 1.26 > 1.15 → poor
    conn.commit()
    assert _entries(dal, "wll")["R-MKT-04"]["score"] == 2


# ---- R-MKT-05 预售证 ----

def test_mkt05_states(tmp_dal):
    dal, _ = tmp_dal
    assert _entries(dal, "wll")["R-MKT-05"]["score"] == 12       # 有效
    assert _entries(dal, "xwf")["R-MKT-05"]["score"] == 5        # 抵押
    e = _entries(dal, "xjb")["R-MKT-05"]                          # 现房 → 不适用
    assert e["n_type"] == "na" and e["max"] == 0


def test_mkt05_no_record_new_estate_is_major(tmp_dal):
    dal, conn = tmp_dal
    conn.execute("DELETE FROM presale_permits WHERE community='wkl'")   # 2020–2023 新盘无证
    conn.commit()
    e = _entries(dal, "wkl")["R-MKT-05"]
    assert e["score"] == 0 and e["major"] is True


def test_mkt05_revoked_is_major(tmp_dal):
    dal, conn = tmp_dal
    conn.execute("UPDATE presale_permits SET status='注销' WHERE community='wll'")
    conn.commit()
    e = _entries(dal, "wll")["R-MKT-05"]
    assert e["score"] == 0 and e["major"] is True


# ---- R-QUAL-01 楼龄（边界：≤15 young / 16–25 mid / ≥26 old）----

def test_qual01_age_boundaries(dal):
    com = dal.get_community("xjb")                                # built_from 1998
    for ty, want in ((2013, 8), (2014, 5), (2023, 5), (2024, 2)):
        e = {(x["rule_id"]): x for x in indicators.quality_indicators(
            dal, com, SUP, ty)}["R-QUAL-01"]
        assert e["score"] == want, ty


# ---- R-QUAL-02 电梯覆盖 ----

def test_qual02_elevator(tmp_dal):
    dal, conn = tmp_dal
    assert _entries(dal, "wll")["R-QUAL-02"]["score"] == 6        # 新盘全电梯
    assert _entries(dal, "r761")["R-QUAL-02"]["score"] == 2       # v1 真实楼栋 6–11 层无电梯（xjb 本身已是缺口）
    conn.execute("DELETE FROM buildings WHERE community='r761'")
    conn.commit()
    e = _entries(dal, "r761")["R-QUAL-02"]
    assert e["n_type"] == "gap"                                   # 楼栋缺失 → 缺口（grill F2）
    assert _entries(dal, "xjb")["R-QUAL-02"]["n_type"] == "gap"   # v1.0：官方未公开楼层数 → 如实缺口


# ---- R-QUAL-03 物业 ----

def test_qual03_grades(tmp_dal):
    dal, conn = tmp_dal
    assert _entries(dal, "wll")["R-QUAL-03"]["score"] == 8        # A
    assert _entries(dal, "xjb")["R-QUAL-03"]["score"] == 6        # B
    assert _entries(dal, "asl")["R-QUAL-03"]["score"] == 3        # C
    conn.execute("UPDATE property_projects SET grade='D' WHERE community='xjb'")
    conn.commit()
    e = _entries(dal, "xjb")["R-QUAL-03"]
    assert e["score"] == 0 and e["major"] is True                 # D = 重大
    conn.execute("DELETE FROM property_projects WHERE community='xjb'")
    conn.commit()
    assert _entries(dal, "xjb")["R-QUAL-03"]["n_type"] == "gap"   # 无行 → 缺口


# ---- R-QUAL-04 装修 ----

def test_qual04_reno(dal):
    for reno, want in (("精装:7", 4), ("精装:10", 4), ("简装:5", 2), ("毛坯:2", 2)):
        e = {(x["rule_id"]): x for x in indicators.all_indicators(
            dal, dal.get_community("wll"), {"floor": "6/18", "reno": reno}, 2026)}["R-QUAL-04"]
        assert e["score"] == want, reno


# ---- R-ENV-06 山洪 ----

def test_env06_levels(tmp_dal):
    dal, conn = tmp_dal
    assert _entries(dal, "xsa")["R-ENV-06"]["score"] == 6         # 低风险命中
    assert _entries(dal, "xjb")["R-ENV-06"]["score"] == 6         # 未命中 = safe
    conn.execute("UPDATE flood_points SET level='中' WHERE hit_community='xsa'")
    conn.commit()
    assert _entries(dal, "xsa")["R-ENV-06"]["score"] == 2
    conn.execute("UPDATE flood_points SET level='高' WHERE hit_community='xsa'")
    conn.commit()
    e = _entries(dal, "xsa")["R-ENV-06"]
    assert e["score"] == 0 and e["major"] is True


# ---- R-CRE-01/02 信用 ----

def test_cre01_penalty_levels(dal):
    assert _entries(dal, "xjb")["R-CRE-01"]["score"] == 0         # 严重（重大）
    e = _entries(dal, "xjb")["R-CRE-01"]
    assert e["major"] is True
    assert _entries(dal, "asl")["R-CRE-01"]["score"] == 6         # 一般
    assert _entries(dal, "wll")["R-CRE-01"]["score"] == 20        # 无


def test_cre01_three_year_window(tmp_dal):
    dal, conn = tmp_dal
    conn.execute("UPDATE penalties SET year=2023 WHERE dev_key='xiji_touzi'")  # 移出近3年窗口
    conn.commit()
    assert _entries(dal, "xjb")["R-CRE-01"]["score"] == 20


def test_cre02_qualifications(dal):
    assert _entries(dal, "wll")["R-CRE-02"]["score"] == 8         # 一级
    assert _entries(dal, "xjb")["R-CRE-02"]["score"] == 8         # 二级
    assert _entries(dal, "asl")["R-CRE-02"]["score"] == 4         # 三级


def test_cre02_no_qual_major(tmp_dal):
    dal, conn = tmp_dal
    conn.execute("UPDATE developers SET qual='无' WHERE dev_key='anshan_js'")
    conn.commit()
    e = _entries(dal, "asl")["R-CRE-02"]
    assert e["score"] == 0 and e["major"] is True


# ---- 引擎层：量规迁移不变式 + 环退出 ----

def test_rubric_config_is_sot():
    from pathlib import Path
    import json
    r = json.loads((Path(__file__).resolve().parent.parent / "config" / "rubric.json").read_text(encoding="utf-8"))
    assert indicators.RUBRIC == r                                 # 代码读的必须是配置文件
    assert r["R-CRE-01"]["max"] == 20 and r["R-MKT-05"]["invalid"] == 0


def test_rubric_validator_names_missing_keys():
    broken = {k: dict(v) for k, v in indicators.RUBRIC.items()}
    broken.pop("R-QUAL-03")
    broken["R-MKT-04"].pop("quality_tiers")
    with pytest.raises(ValueError) as ei:
        indicators._validate_rubric(broken)
    msg = str(ei.value)
    assert "R-QUAL-03" in msg and "R-MKT-04" in msg and "quality_tiers" in msg   # 点名失败，不裸 KeyError


def test_ring_insufficient_threshold(tmp_dal):
    dal, conn = tmp_dal
    res = run_checkup(dal, "wll", SUP)
    env = next(r for r in res["rings"] if r["ring"] == "env")
    assert not env["insufficient"] and env["coverage"] == pytest.approx(1.0)  # T-D3：env 6/6 全亮
    conn.execute("DELETE FROM env_facilities")
    conn.execute("DELETE FROM env_monitor")
    conn.commit()
    res2 = run_checkup(dal, "wll", SUP)
    env2 = next(r for r in res2["rings"] if r["ring"] == "env")
    assert env2["coverage"] == pytest.approx(1 / 6)                # 山洪未命中=safe 计分，仍算有值
    assert env2["insufficient"]                                    # 整环依旧退出计分
