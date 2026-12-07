"""DAL 行为：来源元数据透出 / 实体消歧（同名+相近候选）/ 查询语义。"""

import pytest

PROV_KEYS = {"table_code", "source_code", "table_name", "provider", "cls"}


def _as_list(v):
    return v if isinstance(v, list) else [v]


@pytest.mark.parametrize("method,args", [
    ("get_community", ("xjb",)),
    ("get_buildings", ("r761",)),   # v1：xjb 楼栋层数未公开（缺口），r761 有真实楼栋
    ("get_penalties", ("xiji_touzi",)),
    ("get_presale", ("xwf",)),
    ("get_property_project", ("asl",)),
    ("get_price_rows", ("wll",)),
])
def test_rows_carry_provenance(dal, method, args):
    rows = _as_list(getattr(dal, method)(*args))
    assert rows, f"{method} 返回空"
    for r in rows:
        assert PROV_KEYS <= set(r), f"{method} 行缺来源元数据: {sorted(r)}"
        assert r["cls"] in ("A", "B")


def test_provenance_matches_catalog(dal):
    com = dal.get_community("xjb")
    assert (com["table_code"], com["cls"]) == ("WC_XQ", "A")
    assert com["pending_calibration"] == 1
    assert com["provider"] == "余杭区五常街道"
    pen = dal.get_penalties("xiji_touzi")[0]
    assert (pen["table_code"], pen["cls"]) == ("PENALTY", "B")
    assert pen["is_simulated"] == 1


def test_get_community_carries_developer(dal):
    com = dal.get_community("xjb")
    assert com["dev_key"] == "xiji_touzi" and com["dev_name"]
    assert dal.get_community("no-such-key") is None


# ---- 实体消歧（地址库查询，T01a 验收标准）----

def test_disambiguation_same_name_two_candidates(dal):
    key, cands = dal.resolve_community("溪望府")
    assert key is None, "同名多候选不允许默认取第一个"
    assert len(cands) == 2
    paths = {c["addr_path"] for c in cands}
    assert len(paths) == 2, "候选必须用区划路径区分"
    for c in cands:
        assert c["built_span"] and c["buildings"] > 0   # 楼龄/栋数区分度字段


def test_disambiguation_similar_name_multi(dal):
    key, cands = dal.resolve_community("西溪")           # 相近包含匹配
    assert key is None and len(cands) >= 2


def test_resolve_unique_name_direct(dal):
    key, cands = dal.resolve_community("西溪北苑")
    assert key == "xjb" and len(cands) == 1


def test_resolve_not_found(dal):
    key, cands = dal.resolve_community("不存在的小区名")
    assert key is None and cands == []


def test_resolve_blank_query(dal):
    assert dal.resolve_community("  ") == (None, [])


# ---- 查询语义 ----

def test_penalties_since_year_filter(dal):
    assert len(dal.get_penalties("xiji_touzi", since_year=2024)) == 2
    assert dal.get_penalties("xiji_touzi", since_year=2026) == []
    assert len(dal.get_penalties("xiji_touzi")) == 2       # 不过滤 = 全量


def test_flood_hit(dal):
    assert dal.get_flood_hit("xsa")["level"] == "低"
    assert dal.get_flood_hit("xjb") is None


def test_peer_median_price_pinned(dal):
    # 中位数工程：15 锚价格分布钉住 28500（= 原六锚中位），保证 R-MKT-04 六锚基线不漂
    assert dal.peer_median_price() == 28500


def test_list_communities_covers_anchors(dal):
    keys = {c["key"] for c in dal.list_communities()}
    assert {"xjb", "asl", "xsa", "wll", "xwf", "yla", "xwf2", "wkl", "wkyg"} <= keys
    assert len(keys) >= 15


def test_table_meta_and_tables(dal):
    air = dal.table_meta("AIR")
    assert air["cls"] == "A" and air["table_code"] == "AIR" and air["rows_orig"] > 0
    codes = {t["table_code"] for t in dal.tables()}
    assert {"WC_XQ", "PENALTY", "PRESALE", "PRICE_AGG"} <= codes


def test_pack_info_version_contract(dal):
    from datapack import meta
    info = dal.pack_info()
    assert info["pack_version"] == meta.PACK_VERSION
    assert info["seed"] == str(meta.SEED)


def test_like_wildcards_escaped(dal):
    # grill F4：用户输入中的 _/% 是字面量，不是 LIKE 通配符（文_府 不应通配命中 文一府）
    key, cands = dal.resolve_community("文_府")
    assert key is None and cands == []
    key2, cands2 = dal.resolve_community("100%公寓")
    assert key2 is None and cands2 == []


def test_find_candidates_fuzzy_fallback(dal):
    """SR1 实测回灌：错字检索的编辑距离模糊兜底——「西西北苑」LIKE 层 0 命中，
    模糊层须把最接近的真名「西溪北苑」排到候选首位（消歧卡少打一次字）。"""
    cands = dal.find_community_candidates("西西北苑")
    assert cands, "错字检索应有模糊兜底候选"
    assert cands[0]["name"] == "西溪北苑"
    # 精确/包含路径不受模糊层影响：同名与包含匹配仍优先
    exact = dal.find_community_candidates("西溪北苑")
    assert exact[0]["key"] == "xjb"
