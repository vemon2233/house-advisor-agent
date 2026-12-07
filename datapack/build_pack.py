"""构建 v0 演示数据包（画像锚，零外部依赖）。

用法（在 04_program/ 下）：python -m datapack.build_pack
产物：datapack/pack_v0.sqlite —— 同 seed 两次构建逐字节一致（验收标准）。
月份轴钉在 seed 月（2026-12）前的 12 个月：包字节不随构建当天漂移，跨天复现才成立。
"""

import random
import sqlite3
import sys
from pathlib import Path

from datapack import anchors, meta

DB_PATH = Path(__file__).with_name("pack_v0.sqlite")


def _pinned_months() -> list[str]:
    """近 12 个月固定为 seed 月往前数，不用 date.today()（否则跨月重建字节不一致）。"""
    y0, m0 = meta.SEED // 10000, meta.SEED // 100 % 100
    out = []
    for back in range(11, -1, -1):
        y, m = y0, m0 - back
        while m <= 0:
            m += 12
            y -= 1
        out.append(f"{y}-{m:02d}")
    return out


def ensure_pack(db_path: Path | None = None) -> bool:
    """确保包存在且版本匹配（stale 检测的唯一实现，CLI 与 API 共用）。

    缺失 / pack_info.pack_version != meta.PACK_VERSION / 损坏 → 重建。返回是否发生了重建。"""
    db = Path(db_path) if db_path is not None else DB_PATH
    if db.exists():
        try:
            conn = sqlite3.connect(db)
            try:
                v = dict(conn.execute("SELECT k, v FROM pack_info")).get("pack_version")
            finally:
                conn.close()
            if v == meta.PACK_VERSION:
                return False
            print(f"[pack] 包版本 {v} != 代码版本 {meta.PACK_VERSION}，重建：{db}", file=sys.stderr)
        except sqlite3.Error:
            print(f"[pack] 数据包损坏，重建：{db}", file=sys.stderr)
    build(db)
    return True


def build(dest: Path | None = None) -> Path:
    db = Path(dest) if dest is not None else DB_PATH
    rng = random.Random(meta.SEED)
    if db.exists():
        db.unlink()
    conn = sqlite3.connect(db)
    c = conn.cursor()
    c.executescript(
        """
        CREATE TABLE meta_tables(code TEXT PRIMARY KEY, source TEXT, name TEXT, provider TEXT,
                                 rows_orig INTEGER, cls TEXT, ring TEXT, in_pack INTEGER, pending INTEGER,
                                 aggregate_only INTEGER DEFAULT 0, calibrated INTEGER DEFAULT 0);
        CREATE TABLE communities(key TEXT PRIMARY KEY, name TEXT, street TEXT, district TEXT,
                                 built_from INTEGER, built_to INTEGER, buildings INTEGER, base_price INTEGER,
                                 geo_conf REAL, real_entity INTEGER, pending_calibration INTEGER DEFAULT 1);
        CREATE TABLE buildings(community TEXT, bldg_no INTEGER, floors INTEGER, built_year INTEGER,
                               has_elev INTEGER, pending_calibration INTEGER DEFAULT 1,
                               FOREIGN KEY(community) REFERENCES communities(key));
        CREATE TABLE developers(dev_key TEXT PRIMARY KEY, name TEXT, qual TEXT, monitored INTEGER,
                                is_simulated INTEGER DEFAULT 1);
        CREATE TABLE dev_community(dev_key TEXT, community TEXT);
        CREATE TABLE penalties(id INTEGER PRIMARY KEY, dev_key TEXT, year INTEGER, type TEXT,
                               severe INTEGER, is_simulated INTEGER DEFAULT 1);
        CREATE TABLE presale_permits(community TEXT PRIMARY KEY, dev_key TEXT, status TEXT, issue_year INTEGER,
                                     is_simulated INTEGER DEFAULT 1);
        CREATE TABLE property_projects(community TEXT PRIMARY KEY, company TEXT, grade TEXT, fee REAL,
                                       is_simulated INTEGER DEFAULT 1);
        CREATE TABLE flood_points(street TEXT, village TEXT, level TEXT, hit_community TEXT,
                                  is_simulated INTEGER DEFAULT 1);
        CREATE TABLE price_agg(community TEXT, month TEXT, layout TEXT, avg_price INTEGER, deals INTEGER,
                               is_simulated INTEGER DEFAULT 1);
        CREATE TABLE env_facilities(kind TEXT, district TEXT, count INTEGER, detail TEXT);
        CREATE TABLE env_monitor(kind TEXT, city TEXT, metric TEXT, value REAL,
                                 window TEXT, detail TEXT, is_simulated INTEGER DEFAULT 0);
        CREATE TABLE rent_listings(id INTEGER PRIMARY KEY, community TEXT, layout TEXT, area INTEGER,
                                   reno TEXT, floor_desc TEXT, rent_offer INTEGER, deposit TEXT,
                                   term_months INTEGER, appliances TEXT, renter_type TEXT,
                                   agency_name TEXT, risk_flag TEXT, is_simulated INTEGER DEFAULT 1);
        CREATE TABLE rent_agg(community TEXT, layout TEXT, median_rent INTEGER, p25 INTEGER,
                              p75 INTEGER, listings INTEGER, is_simulated INTEGER DEFAULT 1,
                              PRIMARY KEY(community, layout));
        CREATE TABLE rent_agencies(agency_id TEXT PRIMARY KEY, name TEXT, credit_code TEXT,
                                   reg_year INTEGER, is_simulated INTEGER DEFAULT 0);
        CREATE TABLE pub_rent(community_code TEXT, name TEXT, district TEXT, area_total REAL,
                              households INTEGER, is_simulated INTEGER DEFAULT 0);
        CREATE TABLE pack_info(k TEXT PRIMARY KEY, v TEXT);
        """
    )

    # ---- 包版本契约（stale 检测用）----
    months = _pinned_months()
    c.execute("INSERT INTO pack_info VALUES('pack_version', ?)", (meta.PACK_VERSION,))
    c.execute("INSERT INTO pack_info VALUES('seed', ?)", (str(meta.SEED),))
    c.execute("INSERT INTO pack_info VALUES('months_axis', ?)", (",".join(months),))

    # ---- 元数据（L0）----
    for t in meta.TABLES:
        c.execute("INSERT INTO meta_tables VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (t["code"], t["source"], t["name"], t["provider"], t["rows_orig"],
                   t["cls"], t["ring"], int(t["in_pack"]), int(t.get("pending", False)),
                   int(t.get("aggregate_only", False)), int(t.get("calibrated", False))))

    # ---- 锚小区 / 楼栋 / 开发商 ----
    for a in anchors.ANCHORS:
        c.execute("INSERT INTO communities VALUES(?,?,?,?,?,?,?,?,?,?,1)",
                  (a["key"], a["name"], a["street"], "杭州市余杭区",
                   a["built"][0], a["built"][1], a["buildings"], a["base_price"],
                   a["geo_conf"], int(a["real"])))
        for i in range(1, a["buildings"] + 1):
            built_year = rng.randint(*a["built"])
            new_estate = a["built"][0] >= 2012
            floors = rng.randint(18, 26) if new_estate else rng.randint(6, 11)
            has_elev = 1 if (built_year >= 2008 or floors >= 12) else 0
            c.execute("INSERT INTO buildings VALUES(?,?,?,?,?,1)",
                      (a["key"], i, floors, built_year, has_elev))
    for d in anchors.DEVELOPERS:
        c.execute("INSERT INTO developers VALUES(?,?,?, ?,1)", (d["key"], d["name"], d["qual"], int(d["monitored"])))
    for a in anchors.ANCHORS:  # 楼栋均价口径的开发归属
        c.execute("INSERT INTO dev_community VALUES(?,?)", (a["dev"], a["key"]))

    # ---- 处罚 / 预售证 / 物业 / 山洪 / 成交聚合（B 类模拟）----
    for i, p in enumerate(anchors.PENALTY_SCRIPT, 1):
        c.execute("INSERT INTO penalties VALUES(?,?,?,?,?,1)", (i, p["dev"], p["year"], p["type"], int(p["severe"])))
    for ck, ps in anchors.PRESALE_SCRIPT.items():
        dev = next(a["dev"] for a in anchors.ANCHORS if a["key"] == ck)
        c.execute("INSERT INTO presale_permits VALUES(?,?,?, ?,1)", (ck, dev, ps["status"], ps["year"]))
    prop_companies = {"xjb": "西溪物业服务有限公司", "asl": "岸山物业管理有限公司", "xsa": "西溪物业服务有限公司",
                      "wll": "未来里物业服务有限公司", "xwf": "溪望物业服务有限公司", "yla": "云麓物业管理有限公司",
                      "xwf2": "转塘溪望物业服务有限公司", "wkl": "未科澜庭物业服务有限公司",
                      "wkyg": "云谷物业服务有限公司", "xjyx": "西溪逸家物业服务有限公司",
                      "xjhj": "汇景苑物业管理有限公司", "wcgx": "五常港物业服务有限公司",
                      "jcd": "荆长苑物业管理有限公司", "wcty": "庭院物业服务有限公司", "wyf": "文一府物业服务有限公司"}
    for a in anchors.ANCHORS:
        fee = round(rng.uniform(1.2, 3.5), 2)
        c.execute("INSERT INTO property_projects VALUES(?,?,?,?,1)",
                  (a["key"], prop_companies[a["key"]], anchors.PROPERTY_GRADES[a["key"]], fee))
    for f in anchors.FLOOD_POINTS:
        c.execute("INSERT INTO flood_points VALUES(?,?,?,?,1)", (f["street"], f["village"], f["level"], f["hit"]))
    # ---- T-D1（P1）：月度成交活跃度按绍兴真实季节形状校准（金三银四/年初淡）。
    # rng 调用序列保持不变（每行仍恰好消耗 price/deals 各一次 uniform）——
    # 仅把 deals 的乘子从裸 u 改为 u×季节指数，15 锚 B 类其余数字与 v1.0 逐字节一致。
    from datapack import real as real_data
    sx_stats = real_data.load_sx_deal_stats()
    season = (sx_stats or {}).get("season") or {m: 1.0 for m in range(1, 13)}
    for a in anchors.ANCHORS:
        for m in months:
            for layout in ("2房", "3房"):
                price = int(a["base_price"] * rng.uniform(0.96, 1.04))
                u = rng.uniform(0.4, 1.6)
                deals = max(0, round(anchors.DEALS_PER_MONTH[a["key"]] / 2 * u * season[int(m[5:])]))
                c.execute("INSERT INTO price_agg VALUES(?,?,?,?,?,1)", (a["key"], m, layout, price, deals))

    # ---- P0 真实表导入（V2-TD1，v1.0）：真实身份 + 画像先验 + 如实缺口 ----
    # rng 序列到此为止与 v0 完全一致（15 锚的 B 类数字不变）；真实导入用独立确定性流。
    for dk, dname in real_data.REAL_DEV_NAMES.items():
        c.execute("INSERT INTO developers VALUES(?,?,?, ?,1)", (dk, dname, "二级", 0))
    com_rows, bld_rows, anchor_updates = real_data.real_rows()
    for r in com_rows:
        c.execute("INSERT INTO communities VALUES(?,?,?,?,?,?,?,?,?,?,1)",
                  (r["key"], r["name"], r["street"], r["district"],
                   r["built"][0], r["built"][1], r["buildings"], r["base_price"],
                   r["geo_conf"], 1))
        c.execute("INSERT INTO dev_community VALUES(?,?)", (r["dev"], r["key"]))
    for b in bld_rows:
        c.execute("INSERT INTO buildings VALUES(?,?,?,?,?,1)",
                  (b["community"], b["bldg_no"], b["floors"], b["built_year"], b["has_elev"]))
    # 锚区真实化：xjb/xsa 换真实楼栋数与坐标置信；其 rng 楼栋删除——官方楼栋表
    # 未公开楼层数 → R-QUAL-02 走「楼栋表无本小区数据」缺口退出，不臆造层数。
    for key, upd in anchor_updates.items():
        c.execute("UPDATE communities SET buildings=?, geo_conf=0.95 WHERE key=?",
                  (upd["buildings"], key))
        c.execute("DELETE FROM buildings WHERE community=?", (key,))
    # 岸上蓝山不在真实 79 名单 → 按决议转示意盘（V2-TD1 处置留痕）
    c.execute("UPDATE communities SET real_entity=0 WHERE key='asl'")

    # ---- T-D5（用户裁定 2026-12-06）：B 类剧本扩展覆盖 77 真实小区 ----
    # 推翻 v1.0「真实小区无价格数据→缺口退出」子决议：寻房批量评分需行情/品质环可计分。
    # 为真实小区 mock 价格聚合（锚定各盘先验价±4%，活跃度复用绍兴季节形状）与物业评级
    # （A/B/C 分布，不给 D——红剧本只在示意锚，不误伤真实盘名）。
    # is_simulated=1 / B类·模拟 如实标注；楼栋层数（A类 WC_LD）仍不臆造。
    rng2 = random.Random(meta.SEED ^ 0x6D6F636B)          # "mock" 独立流，不动已冻结的锚序列
    prop_pool = ["西溪", "五常", "和睦", "荆长", "文一", "云谷"]
    for r0 in com_rows:
        k0 = r0["key"]
        for m0 in months:
            for layout0 in ("2房", "3房"):
                price0 = int(r0["base_price"] * rng2.uniform(0.96, 1.04))
                u0 = rng2.uniform(0.4, 1.6)
                deals0 = max(0, round(rng2.uniform(0.8, 1.8) / 2 * u0 * season[int(m0[5:])]))
                c.execute("INSERT INTO price_agg VALUES(?,?,?,?,?,1)",
                          (k0, m0, layout0, price0, deals0))
        grade0 = rng2.choices(("A", "B", "C"), weights=(25, 50, 25))[0]
        c.execute("INSERT INTO property_projects VALUES(?,?,?,?,1)",
                  (k0, f"杭州{rng2.choice(prop_pool)}物业服务有限公司", grade0,
                   round(rng2.uniform(1.2, 3.5), 2)))

    # ---- T-D2（P2-a）：机构名录区县级聚合（A类·真实；文件缺失则空表 → 指标回退缺口）----
    for kind, st in real_data.load_facility_stats().items():
        c.execute("INSERT INTO env_facilities VALUES(?,?,?,?)",
                  (kind, st["district"], st["count"], st["detail"]))

    # ---- T-D3（P2-b）：环境监测设区市级聚合 ----
    # air/noise：A类·真实（raw 聚合）；water：B类·模拟（7,620 万行不下载，锚定真实段名，值留痕）
    for kind, st in real_data.load_monitor_stats().items():
        c.execute("INSERT INTO env_monitor VALUES(?,?,?,?,?,?,0)",
                  (kind, st["city"], st["metric"], st["value"], st["window"], st["detail"]))
    c.execute("INSERT INTO env_monitor VALUES(?,?,?,?,?,?,1)",
              ("water", "杭州市", "pass_rate", 0.92, "模拟",
               "钱塘江流域杭州段水质达标率 92%（B类·模拟：7,620 万行原表未下载，锚定真实监测段名）"))

    # ---- T-R1（租房工单组，2026-12-07）：租赁数据层 ----
    # rng_rent 独立流（"rent"），置于全部既有生成之后——锚/mock/rng2 序列不动，
    # 既有表行与 v1.2 逐值一致；只有新表是新增字节。
    rng_rent = random.Random(meta.SEED ^ 0x72656E74)
    # 定价核：先验价 × 户型年租收益率 / 12 = 元/㎡·月（小户型收益率高是市场规律）× 装修档系数
    # × ±8% 噪声。验算 2房 28500 元/㎡ → 42.75 元/㎡·月 × 89 ㎡ ≈ 3800 元/月，落在
    # 五常/未科城市常识带。省建设厅备案表（B 类受限）不可得 → 先验画像，RENT_AGG pending=1，
    # schema 预留真实替换（他日备案表到手同位换数）。
    rent_yields = {"1房": 0.022, "2房": 0.018, "3房": 0.015}
    rent_areas = meta.LAYOUT_AREA
    reno_mult = {"毛坯": 0.75, "简装": 1.00, "精装": 1.18, "豪装": 1.35}
    appliance_pool = ("空调", "洗衣机", "冰箱", "热水器", "微波炉", "烤箱")
    appliance_k = {"毛坯": (0, 0), "简装": (2, 4), "精装": (4, 5), "豪装": (5, 6)}
    agencies_real = [a["name"] for a in real_data.load_rent_agencies()]
    # 「在册品牌公寓」从真名录取样（机构核查的正向演示面）；unregistered 剧本用虚构名
    brand_registered = [n for n in agencies_real if "公寓" in n or "住房租赁" in n][:2] or agencies_real[:2]
    fake_brands = ["杭州速寓公寓管理有限公司", "杭州安巢住房租赁有限公司"]
    assert not any(fb in set(agencies_real) for fb in fake_brands), "虚构品牌名不得与真实名录撞名"

    all_comms = ([(a["key"], a["base_price"], a["built"][0]) for a in anchors.ANCHORS]
                 + [(r0["key"], r0["base_price"], r0["built"][0]) for r0 in com_rows])
    fl_map = {ck: mx for ck, mx in c.execute(
        "SELECT community, MAX(floors) FROM buildings WHERE floors>0 GROUP BY community")}

    def _wchoice(pairs):
        v = rng_rent.uniform(0, sum(w for _, w in pairs))
        acc = 0.0
        for val, w in pairs:
            acc += w
            if v <= acc:
                return val
        return pairs[-1][0]

    lid = 0
    for ck, bp, built0 in all_comms:
        for layout in ("1房", "2房", "3房"):
            for _ in range(1 + rng_rent.choices((0, 1, 2), weights=(50, 35, 15))[0]):
                reno = rng_rent.choices(("毛坯", "简装", "精装", "豪装"), weights=(8, 42, 40, 10))[0]
                area = int(rent_areas[layout] * rng_rent.uniform(0.95, 1.08))
                rpq = bp * rent_yields[layout] / 12 * reno_mult[reno] * rng_rent.uniform(0.92, 1.08)
                offer = int(round(rpq * area / 50.0)) * 50
                total = fl_map.get(ck) or (rng_rent.randint(18, 26) if built0 >= 2012
                                           else rng_rent.randint(6, 11))
                floor_desc = f"{rng_rent.randint(1, total)}/{total}层"
                deposit = _wchoice([("押一付一", 20), ("押一付三", 55), ("押二付一", 10), ("半年付", 15)])
                term = _wchoice([(12, 70), (6, 20), (24, 10)])
                k_lo, k_hi = appliance_k[reno]
                appl = ",".join(sorted(rng_rent.sample(appliance_pool, rng_rent.randint(k_lo, k_hi)))) \
                    if k_hi else ""
                rtype = _wchoice([("个人直租", 45), ("中介", 40), ("品牌公寓", 15)])
                ag = None
                if rtype == "中介":
                    ag = rng_rent.choice(agencies_real)
                elif rtype == "品牌公寓":
                    ag = rng_rent.choice(brand_registered)
                lid += 1
                c.execute("INSERT INTO rent_listings VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
                          (lid, ck, layout, area, reno, floor_desc, offer, deposit, term,
                           appl, rtype, ag, None))

    # 月租带 = 正常挂牌聚合（风险剧本行不入带——它们本身就是异常值）
    by: dict[tuple, list] = {}
    for ck, la, offer in c.execute(
            "SELECT community, layout, rent_offer FROM rent_listings WHERE risk_flag IS NULL"):
        by.setdefault((ck, la), []).append(offer)
    for (ck, la), vals in sorted(by.items()):
        vals.sort()
        n = len(vals)
        pct = lambda p: vals[min(n - 1, int(p * n))]  # noqa: E731
        c.execute("INSERT INTO rent_agg VALUES(?,?,?,?,?,?,1)", (ck, la, pct(0.5), pct(0.25), pct(0.75), n))

    # 红黄预埋剧本（只挂示意锚 real_entity=0，不误伤真实盘名——与物业 D 级纪律同源）
    fake_keys = [k0 for (k0,) in c.execute(
        "SELECT key FROM communities WHERE real_entity=0 ORDER BY key")]
    def _add_script(ck, layout, area, reno, mult, rtype, ag, flag, appl):
        nonlocal lid
        band = [r0 for r0 in c.execute(
            "SELECT rent_offer FROM rent_listings WHERE community=? AND layout=? AND risk_flag IS NULL",
            (ck, layout))]
        base = min(r0[0] for r0 in band) if band else int(bp0 * rent_yields[layout] / 12 * area)
        lid += 1
        c.execute("INSERT INTO rent_listings VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
                  (lid, ck, layout, area, reno, "2/18层", int(round(base * mult / 50.0)) * 50,
                   "押一付三", 12, appl, rtype, ag, flag))
    bp0 = 28500  # 剧本兜底定价核（band 通常有值，此为防御）
    _add_script(fake_keys[0], "2房", 89, "简装", 0.62, "个人直租", None, "rent_anomaly", "空调,洗衣机")
    _add_script(fake_keys[1], "1房", 65, "精装", 0.60, "个人直租", None, "rent_anomaly", "空调,洗衣机,冰箱")
    _add_script(fake_keys[2], "3房", 58, "简装", 0.80, "中介", agencies_real[0], "partition", "空调")
    _add_script(fake_keys[3], "2房", 89, "精装", 0.95, "品牌公寓", fake_brands[0], "unregistered_agency",
                "空调,洗衣机,冰箱,热水器")
    _add_script(fake_keys[4], "3房", 119, "精装", 0.92, "品牌公寓", fake_brands[1], "unregistered_agency",
                "空调,洗衣机,冰箱,热水器,微波炉")

    # A 类真实表原样导入
    for a in real_data.load_rent_agencies():
        c.execute("INSERT INTO rent_agencies VALUES(?,?,?,?,0)",
                  (a["agency_id"], a["name"], a["credit_code"], a["reg_year"]))
    for p in real_data.load_pub_rent_communities():
        c.execute("INSERT INTO pub_rent VALUES(?,?,?,?,?,0)",
                  (p["community_code"], p["name"], p["district"], p["area_total"], p["households"]))

    conn.commit()
    n_comm = c.execute("SELECT COUNT(*) FROM communities").fetchone()[0]
    n_real = c.execute("SELECT COUNT(*) FROM communities WHERE real_entity=1").fetchone()[0]
    n = c.execute("SELECT COUNT(*) FROM price_agg").fetchone()[0]
    n_list = c.execute("SELECT COUNT(*) FROM rent_listings").fetchone()[0]
    n_band = c.execute("SELECT COUNT(*) FROM rent_agg").fetchone()[0]
    n_ag = c.execute("SELECT COUNT(*) FROM rent_agencies").fetchone()[0]
    n_pub = c.execute("SELECT COUNT(*) FROM pub_rent").fetchone()[0]
    conn.close()
    print(f"[build_pack] {meta.PACK_VERSION} 包已生成：{db}（小区 {n_comm} 个〔真实 {n_real}〕，"
          f"成交聚合 {n} 行；租赁：挂牌 {n_list} 套/带 {n_band} 行/机构名录 {n_ag} 行/"
          f"公租房小区 {n_pub} 行，seed={meta.SEED}）")
    return db


if __name__ == "__main__":
    build()
