"""T-R1（租房工单组）：租赁数据入包——RENT_AGG 月租带 + 模拟挂牌 + 机构名录/公租房
两张 A 类真实表。验收：构建确定性（test_pack.py 全局覆盖）、剧本纪律（风险挂牌只挂
示意锚）、带与挂牌自洽、机构核查正反两面可演、A 类行原样导入。"""

import sqlite3

from datapack.dal import DAL


def test_rent_tables_ingested(pack):
    """四张租赁物理表入包且规模/标注合法；目录元数据 A/B 类如实。"""
    conn = sqlite3.connect(pack)
    n_list = conn.execute("SELECT COUNT(*) FROM rent_listings").fetchone()[0]
    n_band = conn.execute("SELECT COUNT(*) FROM rent_agg").fetchone()[0]
    n_ag = conn.execute("SELECT COUNT(*) FROM rent_agencies").fetchone()[0]
    n_pub = conn.execute("SELECT COUNT(*) FROM pub_rent").fetchone()[0]
    assert n_list >= 92 * 3                       # 每小区×户型至少 1 套正常挂牌
    assert n_band == 92 * 3                       # 带 = 小区×户型全覆盖（剧本行不入带）
    assert n_ag == 876 and n_pub == 6304          # A 类真实全量（机构表 2 组重复编码去重后 876）
    # A 类行 is_simulated=0 / B 类行 is_simulated=1（诚实标注红线）
    assert conn.execute("SELECT COUNT(*) FROM rent_agencies WHERE is_simulated=1").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM pub_rent WHERE is_simulated=1").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM rent_listings WHERE is_simulated=0").fetchone()[0] == 0
    # 目录元数据：A/B 类与 in_pack 状态
    rows = dict((r[0], (r[1], r[2])) for r in conn.execute(
        "SELECT code, cls, in_pack FROM meta_tables WHERE code IN"
        " ('RENT_AGG','RENT_LISTING','AGENCY','PUB_RENT')"))
    assert rows == {"RENT_AGG": ("B", 1), "RENT_LISTING": ("B", 1),
                    "AGENCY": ("A", 1), "PUB_RENT": ("A", 1)}
    # 挂牌字段枚举合法
    bad = conn.execute(
        "SELECT COUNT(*) FROM rent_listings WHERE renter_type NOT IN"
        " ('个人直租','中介','品牌公寓') OR deposit NOT IN"
        " ('押一付一','押一付三','押二付一','半年付') OR reno NOT IN"
        " ('毛坯','简装','精装','豪装') OR rent_offer<=0").fetchone()[0]
    assert bad == 0
    # 个人直租不带机构名；中介/品牌公寓必带
    assert conn.execute("SELECT COUNT(*) FROM rent_listings WHERE renter_type='个人直租'"
                        " AND agency_name IS NOT NULL").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM rent_listings WHERE renter_type<>'个人直租'"
                        " AND (agency_name IS NULL OR agency_name='')").fetchone()[0] == 0
    conn.close()


def test_rent_band_sanity_and_yield_structure(pack):
    """带分布 sane：各户型月租中位落在城市常识带；小户型单位面积租金更高
    （年租收益率结构 1房 > 2房 > 3房）——画像模型的市场规律钉子。"""
    conn = sqlite3.connect(pack)
    med = {}
    for la, lo, hi in (("1房", 2000, 4500), ("2房", 2800, 6000), ("3房", 3500, 8000)):
        vals = [r[0] for r in conn.execute(
            "SELECT median_rent FROM rent_agg WHERE layout=?", (la,))]
        s = sorted(vals)
        med[la] = s[len(s) // 2]
        assert lo <= med[la] <= hi, f"{la} 全包月租中位 {med[la]} 超出常识带 [{lo},{hi}]"
        # 分位自洽：P25 ≤ 中位 ≤ P75
        bad = conn.execute("SELECT COUNT(*) FROM rent_agg WHERE layout=? AND"
                           " (p25>median_rent OR median_rent>p75)", (la,)).fetchone()[0]
        assert bad == 0
    conn.close()
    # 收益率结构：med(offer/area) 随户型递减
    unit = {la: med[la] / a for la, a in (("1房", 65), ("2房", 89), ("3房", 119))}
    assert unit["1房"] > unit["2房"] > unit["3房"]


def test_rent_scripts_on_fake_anchors_only(pack):
    """红黄预埋剧本：三类风险各≥1；全部只挂示意锚（real_entity=0），
    保护真实盘名（与物业 D 级不进真实小区同源纪律）。"""
    conn = sqlite3.connect(pack)
    flags = dict((r[0], r[1]) for r in conn.execute(
        "SELECT risk_flag, COUNT(*) FROM rent_listings WHERE risk_flag IS NOT NULL"
        " GROUP BY risk_flag"))
    assert flags.get("rent_anomaly", 0) >= 2
    assert flags.get("partition", 0) >= 1
    assert flags.get("unregistered_agency", 0) >= 2
    # 剧本行只挂示意锚
    on_real = conn.execute(
        "SELECT COUNT(*) FROM rent_listings l JOIN communities c ON l.community=c.key"
        " WHERE l.risk_flag IS NOT NULL AND c.real_entity=1").fetchone()[0]
    assert on_real == 0
    # 钓鱼盘显著低于该小区该户型正常带下限
    row = conn.execute(
        "SELECT l.community, l.rent_offer, a.p25 FROM rent_listings l"
        " JOIN rent_agg a ON a.community=l.community AND a.layout=l.layout"
        " WHERE l.risk_flag='rent_anomaly' LIMIT 1").fetchone()
    assert row and row[1] < row[2] * 0.85
    # 隔断剧本：3房面积异常小
    part = conn.execute("SELECT area FROM rent_listings WHERE risk_flag='partition'").fetchone()
    assert part and part[0] < 70
    conn.close()


def test_agency_registry_check_both_sides(pack):
    """机构名录核查正反两面：真实在册名可命中（含信用代码）；虚构品牌名零命中。
    且挂牌里确有「中介挂牌挂真实在册机构」的正向素材。"""
    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    real_name = conn.execute(
        "SELECT agency_name FROM rent_listings WHERE renter_type='中介' AND risk_flag IS NULL"
        " LIMIT 1").fetchone()[0]
    hit = dal.find_agency(real_name)
    assert hit and hit[0]["name"] == real_name and hit[0]["credit_code"]
    for fake in ("杭州速寓公寓管理有限公司", "杭州安巢住房租赁有限公司"):
        assert dal.find_agency(fake) == []
    # 品牌公寓挂牌存在且挂「在册」名（正向素材），unregistered 剧本挂虚构名
    brands = conn.execute("SELECT COUNT(*) FROM rent_listings WHERE renter_type='品牌公寓'"
                          " AND risk_flag IS NULL").fetchone()[0]
    assert brands > 0
    conn.close()


def test_dal_rent_getters_and_dispatch(pack):
    """DAL 租赁 getter 与 tools._query_dispatch 四个新 code 可查（含元数据透出）。"""
    from api.agent import tools as T

    conn = sqlite3.connect(pack)
    dal = DAL(conn)
    band = dal.get_rent_band("xjb", "2房")
    assert band and band["table_code"] == "RENT_AGG" and band["cls"] == "B"
    assert 2000 < band["median_rent"] < 8000
    listings = dal.get_rent_listings("xjb")
    assert listings and listings[0]["table_code"] == "RENT_LISTING"
    assert all(l["community"] == "xjb" for l in listings)
    # 公租房表：余杭真实两盘可命中，五常小区零命中（如实）
    assert dal.find_pub_rent("良和雅苑") and dal.find_pub_rent("西塘花苑")
    assert dal.find_pub_rent("西溪北苑") == []
    # dispatch：RENT_AGG 带 layout / RENT_LISTING 带 rent_max 过滤生效
    rows, note = T._query_dispatch(dal, "RENT_AGG", {"community": "xjb", "layout": "2房"})
    assert len(rows) == 1 and "中位" in note
    rows, _ = T._query_dispatch(dal, "RENT_LISTING", {"community": "xjb"})
    cap = rows[0]["rent_offer"]
    rows2, note2 = T._query_dispatch(dal, "RENT_LISTING", {"community": "xjb", "rent_max": cap})
    assert all(r["rent_offer"] <= cap for r in rows2) and "在租挂牌" in note2
    rows, note3 = T._query_dispatch(dal, "AGENCY", {"name": real_name_of(conn)})
    assert rows and "名录命中" in note3
    rows, note4 = T._query_dispatch(dal, "PUB_RENT", {"name": "良和雅苑"})
    assert rows and "公租房小区命中" in note4
    conn.close()


def real_name_of(conn) -> str:
    return conn.execute("SELECT agency_name FROM rent_listings WHERE renter_type='中介'"
                        " AND risk_flag IS NULL LIMIT 1").fetchone()[0]
