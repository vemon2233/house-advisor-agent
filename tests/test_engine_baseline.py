"""六锚回归基线（人工验收锁定；任何重构不得漂移）。

基线条件：默认用户补充 楼层 6/18 · 装修 精装:7，画像 first_need。
**v1.2-TD6（2026-12-06，共享指标量规降权后重录）**：未来里 95 / 云麓公寓 93 / 溪望府 88 /
西溪水岸 62 / 岸上蓝山 65 / 西溪北苑 58——市级共享指标 max 5→3、区县级 6→4（山洪盘级证据保留 6），
env 满档对总分的抬升减半。
（v1.1-TD3 留痕：95/94/89/63/69/60〔env 6/6 全亮〕；v1.1-TD2 留痕：95/92/87/60/62/56〔env 3/6〕；
v1.0 留痕：93/90/83/52/49/46〔env 退出〕；v4.1 留痕：93/90/83/54/49/46。）
"""

from conftest import SIX_ANCHOR_BASELINE as BASELINE
from rules.engine import run_checkup
SUP = {"floor": "6/18", "reno": "精装:7"}


def test_user_supplement_scoring(dal):
    """房源属性用户补充进分值（2026-12-05）：朝向/采光/通风——档位给分、缺失退出、USER gap 不拖累覆盖率。"""
    from rules import indicators as ind

    assert ind.parse_orientation("南北") == "south" and ind.parse_orientation("东南") == "semi"
    assert ind.parse_orientation("西") == "eastwest" and ind.parse_orientation("北") == "north"
    assert ind.parse_orientation("") is None
    assert ind.parse_user_rating("8") == 8 and ind.parse_user_rating("很好") == 8
    assert ind.parse_user_rating("一般") == 4 and ind.parse_user_rating("差") == 2
    assert ind.parse_user_rating("11") is None and ind.parse_user_rating("不知道") is None

    base = run_checkup(dal, "xjb", {"floor": "3/6", "reno": "精装:7"})
    full = run_checkup(dal, "xjb", {"floor": "3/6", "reno": "精装:7",
                                    "orientation": "南", "daylight": "8", "ventilation": "好"})
    q = next(r for r in full["rings"] if r["ring"] == "quality")
    got = {e["rule_id"]: e for e in q["entries"]}
    assert got["R-QUAL-06"]["score"] == 3.2 and got["R-QUAL-06"]["source"] == "USER"   # 4×品质系数0.8
    assert got["R-QUAL-07"]["score"] == 3.2 and got["R-QUAL-08"]["score"] == 3.2
    assert full["score"] > base["score"]                        # 补充优档 → 分数提升（进分值生效）

    empty = run_checkup(dal, "xjb", {"floor": "3/6", "reno": "精装:7"})
    qe = next(r for r in empty["rings"] if r["ring"] == "quality")
    ge = {e["rule_id"]: e for e in qe["entries"]}
    for rid in ("R-QUAL-06", "R-QUAL-07", "R-QUAL-08"):
        assert ge[rid]["n_type"] == "gap" and ge[rid]["max"] == 0
    assert qe["insufficient"] is False                          # USER gap 不拖累覆盖率，品质环不退出
    assert empty["score"] == base["score"]                      # 未补充时基线字节不变


def test_six_anchor_regression(dal):
    for key, want in BASELINE.items():
        res = run_checkup(dal, key, SUP, profile="first_need")
        assert res["score"] == want, f"{key}({res['community']['name']}) 得分 {res['score']} != 基线 {want}"


def test_major_multiplicative_penalty(dal):
    res = run_checkup(dal, "xjb", SUP)
    assert res["major_count"] == 1                      # 严重处罚 1 项（2 条记录并成 1 个指标）
    assert res["score"] == round(res["raw_score"] * 0.8)
    res2 = run_checkup(dal, "wll", SUP)
    assert res2["major_count"] == 0 and res2["score"] == res2["raw_score"]

def test_gap_and_na_exit_both_sides(dal):
    empty = {"floor": "", "reno": ""}                   # 楼层/装修缺失
    res = run_checkup(dal, "wll", empty)
    for ring in res["rings"]:
        for e in ring["entries"]:
            if e["rule_id"] in ("R-MKT-03", "R-QUAL-04"):
                assert e["n_type"] == "gap" and e["max"] == 0 and e["score"] == 0
    # 现房（xjb 2005 年建成）预售证不适用：给分与满分同时退出（max=0）
    res2 = run_checkup(dal, "xjb", empty)
    mkt = next(r for r in res2["rings"] if r["ring"] == "market")
    ps = next(e for e in mkt["entries"] if e["rule_id"] == "R-MKT-05")
    assert ps["n_type"] == "na" and ps["max"] == 0


def test_env_ring_insufficient_exits_scoring(dal):
    # T-D3 后：env 6/6 全亮（air/water/noise + 园/医 + 山洪），整环计分；
    # 构造「名录与监测都未覆盖地区」（删两聚合表，同连接不 commit 自动回滚）→ 回 1/6 退出
    res = run_checkup(dal, "wll", SUP)
    env = next(r for r in res["rings"] if r["ring"] == "env")
    assert not env["insufficient"] and env["coverage"] == 1.0
    dal.conn.execute("DELETE FROM env_facilities")
    dal.conn.execute("DELETE FROM env_monitor")
    res2 = run_checkup(dal, "wll", SUP)
    env2 = next(r for r in res2["rings"] if r["ring"] == "env")
    assert env2["insufficient"] and env2["score"] is None and env2["rate"] is None
    assert env2["coverage"] < 0.5


def test_deterministic_rerun(dal):
    a = run_checkup(dal, "xjb", SUP)
    b = run_checkup(dal, "xjb", SUP)
    assert a["score"] == b["score"] and a["total_score"] == b["total_score"]
    assert [e["score"] for e in a["losses"]] == [e["score"] for e in b["losses"]]


def test_new_anchor_sane_scores(dal):
    # 扩充锚不设基线，但必须落在合理区间且能出报告（未科新盘持有效预售证、无重大项）
    for key in ("wkl", "wkyg", "xwf2"):
        res = run_checkup(dal, key, SUP)
        assert 30 <= res["score"] <= 100
        assert res["major_count"] == 0, f"{key} 意外出现重大项"


def test_missing_price_rows_exit_not_punish(tmp_path):
    # grill F1：成交聚合零行 = 数据缺失 → R-MKT-01/02 双双 gap（退出分子分母），
    # 绝不允许按「月均 0 套」给 weak——那是把缺数据惩罚成流动性差
    import sqlite3

    from datapack import build_pack
    from datapack.dal import DAL

    p = build_pack.build(tmp_path / "p.sqlite")
    conn = sqlite3.connect(p)
    conn.execute("DELETE FROM price_agg WHERE community='wll'")
    conn.commit()
    d = DAL(conn)
    res = run_checkup(d, "wll", SUP)
    mkt = next(r for r in res["rings"] if r["ring"] == "market")
    for rid in ("R-MKT-01", "R-MKT-02"):
        e = next(e for e in mkt["entries"] if e["rule_id"] == rid)
        assert e["n_type"] == "gap" and e["max"] == 0, rid
    conn.close()
