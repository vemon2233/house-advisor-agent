"""生成器复现性：同 seed 两次构建逐字节一致（T01a 验收标准，T00 已验证，此处守住）。"""

import hashlib
import sqlite3

from datapack import build_pack

SIX_ANCHOR_KEYS = ["xjb", "asl", "xsa", "wll", "xwf", "yla"]


def _sha(p) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_same_seed_two_builds_byte_identical(tmp_path):
    a = build_pack.build(tmp_path / "a.sqlite")
    b = build_pack.build(tmp_path / "b.sqlite")
    assert _sha(a) == _sha(b)


def test_rebuild_over_existing_identical(tmp_path):
    p = tmp_path / "p.sqlite"
    first = _sha(build_pack.build(p))
    second = _sha(build_pack.build(p))          # 覆盖已存在文件重建
    assert first == second


def test_pack_row_counts(pack):
    conn = sqlite3.connect(pack)
    n_comm = conn.execute("SELECT COUNT(*) FROM communities").fetchone()[0]
    assert n_comm == 92                         # v1.0：79 真实 + 13 示意锚（xjb/xsa 真实化）
    assert conn.execute("SELECT COUNT(*) FROM communities WHERE real_entity=1").fetchone()[0] == 79
    # 楼栋行不变式（v1 语义）：有楼栋行的小区，行数 == communities.buildings；
    # 无行小区 = 官方楼栋表未公开楼层数（R-QUAL-02 缺口退出，communities.buildings 仍载真实栋数）
    for ckey, n_declared in conn.execute("SELECT key, buildings FROM communities"):
        n_rows = conn.execute("SELECT COUNT(*) FROM buildings WHERE community=?",
                              (ckey,)).fetchone()[0]
        assert n_rows in (0, n_declared), f"{ckey}: 行 {n_rows} != 声明 {n_declared}"
    assert conn.execute("SELECT COUNT(*) FROM buildings WHERE community='r761'").fetchone()[0] > 0
    # 成交聚合：15 个 B 类剧本锚 + 77 真实小区（T-D5 mock 扩展，is_simulated=1）各 12 月 × 2 户型
    assert conn.execute("SELECT COUNT(*) FROM price_agg").fetchone()[0] == (15 + 77) * 12 * 2
    n_real_mock = conn.execute(
        "SELECT COUNT(*) FROM price_agg p JOIN communities c ON p.community=c.key"
        " WHERE c.real_entity=1 AND p.community LIKE 'r%' AND p.is_simulated=1").fetchone()[0]
    assert n_real_mock == 77 * 12 * 2                        # 真实小区 mock 行全标注模拟
    n_prop = conn.execute(
        "SELECT COUNT(*) FROM property_projects p JOIN communities c ON p.community=c.key"
        " WHERE c.real_entity=1 AND p.community LIKE 'r%'").fetchone()[0]
    assert n_prop == 77 and not conn.execute(
        "SELECT COUNT(*) FROM property_projects p JOIN communities c ON p.community=c.key"
        " WHERE p.community LIKE 'r%' AND p.grade='D'").fetchone()[0]   # 红剧本只在示意锚
    months = [r[0] for r in conn.execute("SELECT DISTINCT month FROM price_agg ORDER BY month")]
    assert months[0] == "2026-01" and months[-1] == "2026-12"
    for k in SIX_ANCHOR_KEYS:
        assert conn.execute("SELECT COUNT(*) FROM communities WHERE key=?", (k,)).fetchone()[0] == 1
    # 岸上蓝山不在真实 79 名单 → 示意盘处置（V2-TD1 决议留痕）
    assert conn.execute("SELECT real_entity FROM communities WHERE key='asl'").fetchone()[0] == 0
    conn.close()


def test_sx_seasonality_calibration(pack):
    """T-D1（P1）：绍兴成交 116,643 行 → 月度活跃度按真实季节形状校准。

    - load_sx_deal_stats 有值（raw 文件在测试环境可见）；season 非全 1（金三银四）；
    - 包内 deals 体现季节性（3 月聚合 > 1 月聚合）；
    - 中位不变式：全包先验价中位数钉 28500（R-MKT-04 分母基准）；
    - 诚实层：SX_DEAL/PRICE_AGG 带 calibrated 标志。"""
    from datapack import real as real_data

    stats = real_data.load_sx_deal_stats()
    assert stats and stats["rows"] == 116643
    assert set(stats["season"]) == set(range(1, 13))
    assert any(abs(v - 1.0) > 0.1 for v in stats["season"].values())

    conn = sqlite3.connect(pack)
    mar = conn.execute("SELECT SUM(deals) FROM price_agg WHERE month LIKE '%-03'").fetchone()[0]
    jan = conn.execute("SELECT SUM(deals) FROM price_agg WHERE month LIKE '%-01'").fetchone()[0]
    assert mar > jan > 0                                    # 金三 > 年初淡
    med = conn.execute("SELECT AVG(base_price) FROM (SELECT base_price FROM communities"
                       " ORDER BY base_price LIMIT 2 OFFSET 45)").fetchone()[0]
    assert med == 28500.0                                   # 中位不变式（v1.1 保持）
    meta_rows = dict(conn.execute("SELECT code, calibrated FROM meta_tables"))
    assert meta_rows["SX_DEAL"] == 1 and meta_rows["PRICE_AGG"] == 1
    # 合规红线：合同个体不进包——包内无任何 SX_DEAL 行级表
    assert [r for r in conn.execute("SELECT name FROM sqlite_master WHERE name='sx_deal'")] == []
    conn.close()


def test_env_facilities_ingested(pack):
    """T-D2（P2-a）：机构名录区县级聚合入包（A类·真实，29 所一级园 / 188 家定点医疗）。"""
    conn = sqlite3.connect(pack)
    rows = {r[0]: r for r in conn.execute("SELECT kind, district, count, detail FROM env_facilities")}
    assert set(rows) == {"kinder", "med"}
    assert rows["kinder"][2] == 29 and "一级" in rows["kinder"][3]
    assert rows["med"][2] == 188
    for code in ("KINDER", "MED"):
        in_pack = conn.execute("SELECT in_pack, cls FROM meta_tables WHERE code=?", (code,)).fetchone()
        assert in_pack == (1, "A")
    conn.close()


def test_env_monitor_ingested(pack):
    """T-D3（P2-b）：监测聚合入包——air/noise A类真实（近12月 AQI 达标率 94.52% /
    声级中位 53.7dB），water B类模拟（is_simulated=1）。"""
    conn = sqlite3.connect(pack)
    rows = {r[0]: r for r in conn.execute(
        "SELECT kind, metric, value, window, is_simulated FROM env_monitor")}
    assert set(rows) == {"air", "noise", "water"}
    assert rows["air"][1] == "aqi_pass_rate" and rows["air"][2] == 0.9452 and rows["air"][4] == 0
    assert rows["noise"][1] == "leq_median_db" and 53 < rows["noise"][2] < 55 and rows["noise"][4] == 0
    assert rows["water"][4] == 1                                    # B类·模拟如实标注
    for code, cls in (("AIR", "A"), ("NOISE", "A"), ("WATER", "B")):
        assert conn.execute("SELECT in_pack, cls FROM meta_tables WHERE code=?",
                            (code,)).fetchone() == (1, cls)
    conn.close()
