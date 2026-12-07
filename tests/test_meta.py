"""元数据完整性：目录表 / A-B 标注 / 待校准与模拟标记互恰。"""

import sqlite3

from datapack import meta


def _conn(pack):
    return sqlite3.connect(pack)


def test_pack_meta_tables_match_catalog(pack):
    conn = _conn(pack)
    pack_codes = {r[0] for r in conn.execute("SELECT code FROM meta_tables")}
    conn.close()
    # 包内 meta_tables 收录全部目录表（含缺口表——报告的「数据来源与缺口」要用）
    assert pack_codes == {t["code"] for t in meta.TABLES}
    in_pack = {t["code"] for t in meta.TABLES if t["in_pack"]}
    physical = {"WC_XQ": "communities", "WC_LD": "buildings", "DEV_QUAL": "developers",
                "PENALTY": "penalties", "PRESALE": "presale_permits",
                "PROPERTY": "property_projects", "FLOOD": "flood_points", "PRICE_AGG": "price_agg"}
    conn = _conn(pack)
    for code, tbl in physical.items():
        assert code in in_pack, f"目录标 in_pack 但物理表缺失对齐：{code}"
        assert conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0] > 0, f"{tbl} 为空"
    conn.close()


def test_catalog_source_codes_unique():
    codes = [t["source"] for t in meta.TABLES]
    assert len(codes) == len(set(codes))
    for t in meta.TABLES:
        assert t["provider"] and t["rows_orig"] > 0 and t["cls"] in ("A", "B")
        assert t["ring"] in ("market", "quality", "env", "credit")


def test_a_class_in_pack_must_be_pending():
    # 诚实性红线：A 类入包的**画像值**必须带待校准标注。
    # 豁免（T-D2/T-D3）：KINDER/MED/AIR/NOISE 是官方名录/监测聚合——直接事实而非画像先验。
    # 豁免（T-R1）：AGENCY/PUB_RENT 同为官方名录直录（机构注册/公租房小区清单）。
    fact_direct = {"KINDER", "MED", "AIR", "NOISE", "AGENCY", "PUB_RENT"}
    for t in meta.TABLES:
        if t["in_pack"] and t["cls"] == "A" and t["code"] not in fact_direct:
            assert t.get("pending"), f"{t['code']} A类入包但未标待校准"


def test_b_class_rows_marked_simulated(pack):
    conn = _conn(pack)
    for tbl in ("penalties", "presale_permits", "property_projects",
                "flood_points", "price_agg", "developers"):
        n = conn.execute(f"SELECT COUNT(*) FROM {tbl} WHERE is_simulated<>1").fetchone()[0]
        assert n == 0, f"{tbl} 存在未标 is_simulated 的 B 类行"
    conn.close()


def test_real_entity_rows_pending_calibration(pack):
    conn = _conn(pack)
    n = conn.execute("SELECT COUNT(*) FROM communities WHERE real_entity=1 AND pending_calibration<>1").fetchone()[0]
    assert n == 0, "真实实体行必须 pending_calibration=1（画像值，待 P0 校准）"
    conn.close()


def test_penalty_script_only_on_fictional_devs(pack):
    # 合规红线：处罚只落在虚构主体，虚构开发商名单不得混入真实房企名
    conn = _conn(pack)
    devs = [r[0] for r in conn.execute("SELECT name FROM developers")]
    conn.close()
    for name in ("万科", "绿城", "滨江", "融创", "龙湖", "保利", "中海"):
        assert all(name not in d for d in devs), f"虚构开发商名单混入真实房企：{name}"
