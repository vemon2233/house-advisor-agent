"""P0 真实表导入层（V2-TD1）：raw CSV → v1 包行，全部确定性（同 seed 逐字节一致）。

事实与画像的诚实边界（本模块的核心纪律）：
- **真实**（来自官方 CSV）：小区名单 79、街道/社区、坐标、楼栋条目（幢号去重计数）、
  761 小区可从户号约定推导的楼层数；
- **画像先验**（本模块分配，逐行 pending_calibration=1 → 标签 A类·真实(待校准)）：
  楼龄区间（钉在 ≤2012 存量盘口径，避免画像触发「无证在售」假重大项）、先验均价
  （37 低 + 2 钉 28500 + 38 高——与 15 锚池合成后全包中位数仍钉 28500 不变式）、
  开发主体归属（挂两个虚构画像主体，绝不给真实小区虚构处罚）；
- **缺口如实**：楼栋表楼层数字段官方即为 0/空（96% 行）→ 除 761 外不生成楼栋行，
  R-QUAL-02 走 gap 退出计分，不臆造层数/电梯。

岸上蓝山不在真实 79 名单 → 按决议转示意盘（real_entity=0），处置留痕工单记录。
西溪北苑=ID802（xjb）/西溪水岸=ID792（xsa）锚键保留（六锚测试与剧本不换键）。
"""

import csv
import random
import re
from pathlib import Path

RAW_DIR = Path(__file__).with_name("raw")

# 真实小区 ID → 既有锚键（六锚基线与 B 类剧本按锚键引用，不因换数据换键）
REAL_KEY_ALIASES = {"802": "xjb", "792": "xsa"}

# 真实小区的开发主体画像（虚构名，B类·模拟；绝不给真实小区安处罚记录）
REAL_DEV_NAMES = {
    "wc_cun": "杭州五常存量置业有限公司",
    "wc_gx": "杭州五常更新置业有限公司",
}

_UNIT_RE = re.compile(r"^\s*(\d+)\s*-\s*(\d+)\s*-\s*(\d+)\s*$")     # 幢-单元-户
_BLDG_RE = re.compile(r"^\s*0*(\d+)\s*幢\s*$")                      # 幢（含 02幢 零填充）


def load_monitor_stats() -> dict:
    """T-D3（P2-b）：环境监测类聚合（设区市级证据）。

    数据事实：AIR 表仅 城市名称 粒度（890 万行小时数据，10 外片 zip）——杭州行
    50,974 条已流式聚合为 air_stats.json（近 12 月窗 AQI≤100 达标率）；
    NOISE 杭州行 2,218 条（2020-04~2024-07）现算昼间等效声级中位数；
    WATER 7,620 万行不下载——B 类 mock（build_pack 生成，锚定真实监测段名）。
    口径：设区市级（所有小区同值），note 必须注明。文件缺失 → 对应 kind 缺席。"""
    import json as _json

    out: dict[str, dict] = {}
    ap = RAW_DIR / "air_stats.json"
    if ap.exists():
        a = _json.loads(ap.read_text(encoding="utf-8"))
        if a.get("window_rate") is not None:
            out["air"] = {"city": "杭州市", "metric": "aqi_pass_rate", "value": a["window_rate"],
                          "window": a["window"],
                          "detail": f"杭州设区市级 AQI≤100 达标率 {a['window_rate']:.1%}"
                                    f"（近12月 {a['window_rows']} 小时样本）"}
    np_ = RAW_DIR / "noise.csv"
    if np_.exists():
        with np_.open(encoding="utf-8-sig") as f:
            rows = [r for r in csv.DictReader(f)
                    if str(r.get("行政区域") or "").startswith("3301") and (r.get("等效声级LEQ") or "").strip()]
        leq = sorted(float(r["等效声级LEQ"]) for r in rows)
        if leq:
            med = leq[len(leq) // 2]
            out["noise"] = {"city": "杭州市", "metric": "leq_median_db", "value": med,
                            "window": "2020-04~2024-07",
                            "detail": f"杭州设区市级昼间等效声级中位数 {med:.1f}dB（{len(leq)} 测点样本）"}
    return out


def load_facility_stats() -> dict:
    """T-D2（P2-a）：等级幼儿园/定点医疗名录聚合（区县级证据）。

    数据事实（决定口径，勿臆造地理）：
    - KINDER：官方字段仅 区划码/认定等级/年度/状态，**学校名称已脱敏**（杭***园）、
      无地址无坐标 → 只能区县级核实（余杭区 29 所，全部一级·通过）；
    - MED：仅 编号/名称/类型/信用码 四字段，无地址无区划 → 以「名称含余杭」粗筛
      （type1=医疗机构 188 家 / type2=定点药店 58 家），口径如实标注。
    R-ENV-04/05 因此从「数据缺口退出」升级为「区县级供给确认」——note 必须注明
    非小区 3km 口径。文件缺失 → 对应 kind 缺席（指标回退 gap）。"""
    out: dict[str, dict] = {}
    kp = RAW_DIR / "kinder.csv"
    if kp.exists():
        with kp.open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        yh = [r for r in rows if str(r.get("学校所属行政区划") or "").startswith("330110")]
        grades = "、".join(sorted({r.get("认定等级") or "?" for r in yh}))
        out["kinder"] = {"district": "杭州市余杭区", "count": len(yh),
                         "detail": f"省级认定等级幼儿园 {len(yh)} 所（{grades}级·全部通过）"}
    mp = RAW_DIR / "med.csv"
    if mp.exists():
        with mp.open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        t1 = [r for r in rows if r.get("定点医疗服务机构类型") == "1"
              and "余杭" in (r.get("定点医药机构名称") or "")]
        t2 = [r for r in rows if r.get("定点医疗服务机构类型") == "2"
              and "余杭" in (r.get("定点医药机构名称") or "")]
        out["med"] = {"district": "杭州市余杭区", "count": len(t1),
                      "detail": f"医保定点医疗机构 {len(t1)} 家（另有定点药店 {len(t2)} 家，名称含余杭粗筛）"}
    return out


def load_sx_deal_stats() -> dict | None:
    """T-D1（P1）：绍兴存量房住宅成交合同（116,643 行，2023-01–2026-11）分布统计。

    官方表只有 坐落/面积/成交时间/区划码 四字段——**无成交价**：单价分布无法校准
    （省级带价表 S330000TAB0220181008000321「房地产交易成交价格统计」为受限开放
    openType=B，免登录不可得，留痕待申请）。可校准的是**月度成交活跃度形状**
    （金三银四 1.22 / 年初淡 0.77），属行为规律，跨地域可参考。
    户型面积口径不按绍兴校准：其中位 74.5㎡ 系老房偏小，直接套用会系统性低估
    杭州五常次新房（决策留痕 data_p1p2_tickets.md T-D1 追记）。
    合规红线：合同个体不进包——本函数只产聚合统计。
    文件缺失/数据不足 → None（调用方降级为无季节指数）。"""
    import datetime as _dt

    path = RAW_DIR / "sx_deal_full.csv"
    if not path.exists():
        return None
    by_month: dict[int, int] = {}
    n = 0
    with path.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            try:
                d = _dt.date.fromisoformat((r.get("saleregistdate") or "")[:10])
            except ValueError:
                continue
            n += 1
            by_month[d.month] = by_month.get(d.month, 0) + 1
    if n < 20000 or len(by_month) < 12:
        return None
    med = sorted(by_month.values())[len(by_month) // 2]
    return {"rows": n, "season": {m: by_month.get(m, 0) / med for m in range(1, 13)}}


def load_raw_communities() -> list[dict]:
    """官方小区表 → 身份字段（name/street/district/坐标）。行序即 CSV 序（确定性）。"""
    out = []
    with (RAW_DIR / "wuchang_communities.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            name = (r.get("小区名称") or "").strip()
            if not name:
                continue
            try:
                lng = float(r.get("经度") or 0)
                lat = float(r.get("纬度") or 0)
            except ValueError:
                lng = lat = 0.0
            out.append({"id": (r.get("ID") or "").strip(), "name": name,
                        "street": (r.get("所属街道名称") or "五常街道").strip(),
                        "district": "杭州市余杭区",
                        "community": (r.get("所属社区名称") or "").strip(),
                        "lng": lng, "lat": lat})
    return out


def load_raw_buildings() -> tuple[dict, dict]:
    """官方楼栋表 → (每小区楼栋数〔幢号去重，跨苑/期/区〕, 户号可推导层数的楼栋)。

    表内粒度混杂：户号级（幢-单元-户，如 7-2-502）与楼栋级（如 17幢 / 02幢）并存；
    官方「楼层数」字段全为 0（未公开）——仅户号级行可按「户号前段=层」约定推导层数。
    """
    bldg_sets: dict[str, set] = {}
    unit_floors: dict[tuple, int] = {}
    with (RAW_DIR / "wuchang_buildings.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            cid = (r.get("小区ID") or "").strip()
            yuan = (r.get("苑/期/区ID") or "").strip()
            name = (r.get("幢名称") or "").strip()
            m = _UNIT_RE.match(name)
            if m:
                bno = int(m.group(1))
                bldg_sets.setdefault(cid, set()).add((yuan, bno))
                key = (cid, yuan, bno)
                unit_floors[key] = max(unit_floors.get(key, 0), int(m.group(3)) // 100)
            else:
                m2 = _BLDG_RE.match(name)
                if m2:
                    bldg_sets.setdefault(cid, set()).add((yuan, int(m2.group(1))))
    counts = {cid: len(v) for cid, v in bldg_sets.items()}
    return counts, unit_floors


def assign_priors(keys_sorted: list[str]) -> dict:
    """77 个非锚真实小区的画像先验（独立 rng 流，不扰动 15 锚的随机序列）。

    - 楼龄：built ∈ [1996, 2012]（存量现房口径，R-MKT-05 走「不适用」而非假重大项）；
    - 价格：37 低(22000–28400) + 2 钉 28500 + 38 高(28600–34000)——与锚池
      （7 低 + wkyg 28500 + 7 高）合成 92 值后，第 45/46 位均为 28500，中位数不变式成立；
    - 开发主体：两个虚构画像主体轮流挂（B类·模拟，无处罚剧本）。
    """
    rng = random.Random(20261204 ^ 0x72656116)   # "real" 独立流
    n = len(keys_sorted)
    assert n == 77, f"非锚真实小区应 77 个，得到 {n}"
    lows = [rng.randrange(220, 285) * 100 for _ in range(37)]
    highs = [rng.randrange(286, 341) * 100 for _ in range(38)]
    pool = lows + [28500, 28500] + highs
    rng.shuffle(pool)
    out = {}
    for i, k in enumerate(keys_sorted):
        mid = rng.randint(1996, 2010)
        out[k] = {"base_price": pool[i],
                  "built": (mid, min(2012, mid + rng.randint(2, 6))),
                  "dev": REAL_DEV_NAMES_KEYS[i % 2]}
    return out


REAL_DEV_NAMES_KEYS = list(REAL_DEV_NAMES)


def real_rows() -> tuple[list[dict], list[dict], dict]:
    """v1 包的真实小区/楼栋行与锚覆盖信息。

    返回 (communities_rows, buildings_rows, anchor_updates)：
    - communities_rows：77 个非锚真实小区（key=r{ID}）；
    - buildings_rows：仅户号推导出层数的楼栋行（当前= 761 小区 14 栋）；
    - anchor_updates：{锚键: {"buildings": 真实楼栋数}}（xjb=141 / xsa=64）。
    """
    coms = load_raw_communities()
    counts, unit_floors = load_raw_buildings()
    non_anchor = [c for c in coms if c["id"] not in REAL_KEY_ALIASES]
    priors = assign_priors([c["id"] for c in non_anchor])
    com_rows, bld_rows = [], []
    for c in non_anchor:
        key = f"r{c['id']}"
        p = priors[c["id"]]
        com_rows.append({"key": key, "name": c["name"], "street": c["street"],
                         "district": c["district"], "built": p["built"],
                         "buildings": counts.get(c["id"], 0), "base_price": p["base_price"],
                         "geo_conf": 0.95 if c["lng"] and c["lat"] else 0.5,
                         "dev": p["dev"]})
    for (cid, yuan, bno), floors in sorted(unit_floors.items()):
        key = REAL_KEY_ALIASES.get(cid, f"r{cid}")
        bld_rows.append({"community": key, "bldg_no": bno, "floors": floors,
                         "built_year": 0, "has_elev": 1 if floors >= 12 else 0})
    anchor_updates = {REAL_KEY_ALIASES[cid]: {"buildings": counts.get(cid, 0)}
                      for cid in REAL_KEY_ALIASES if counts.get(cid)}
    return com_rows, bld_rows, anchor_updates


# ---- T-R1（租房工单组，2026-12-07）：租赁 A 类真实表导入 ----

# 杭州市辖区划码 → 区名（PUB_RENT 表「所在城区」为 6 位数字码）
_HZ_DISTRICTS = {
    "330102": "上城区", "330105": "拱墅区", "330106": "西湖区", "330108": "滨江区",
    "330109": "萧山区", "330110": "余杭区", "330111": "富阳区", "330113": "临平区",
    "330114": "钱塘区", "330122": "桐庐县", "330127": "淳安县", "330181": "临安区", "330182": "建德市",
}


def load_rent_agencies() -> list[dict]:
    """租赁平台机构注册数据（A类·真实，杭州市住保房管局，878 行，2026-12-07 下载）。
    字段：编码/机构名称/统一社会信用代码/注册时间 → 信用环「机构名录核查」的数据地基。
    合规口径：仅机构名与注册信息（非个人合同数据），原样全量导入。文件缺失 → 空表。"""
    path = RAW_DIR / "rent_agency_registry.csv"
    if not path.exists():
        return []
    out, seen = [], set()
    with path.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            name = (r.get("机构名称") or "").strip()
            aid = (r.get("编码") or "").strip()
            if not name or aid in seen:
                continue          # 源表 2 组编码重复（同机构重复登记，如链家两次注册）→ 保留首现
            seen.add(aid)
            reg = (r.get("注册时间") or "")[:4]
            out.append({"agency_id": aid, "name": name,
                        "credit_code": (r.get("统一社会信用代码") or "").strip(),
                        "reg_year": int(reg) if reg.isdigit() else 0})
    return out


def load_pub_rent_communities() -> list[dict]:
    """公租房房源小区信息（A类·真实，6,304 行，2026-12-07 下载）→ 寻房租版候选命中
    标签（Q7 轻量信息层：命中标注+申请指引，不做资格判断）。
    数据事实：余杭区去重后仅 良和雅苑/西塘花苑 两盘，与五常 79 小区零重叠——
    演示舞台内标签不会触发，如实不硬造重叠。原样全量导入（同名多编码行保留）。"""
    path = RAW_DIR / "pub_rent_communities.csv"
    if not path.exists():
        return []
    out = []
    with path.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            name = (r.get("小区名称") or "").strip()
            if not name:
                continue
            code = (r.get("所在城区") or "").strip()
            try:
                area = round(float(r.get("总建筑面积") or 0), 2)
            except ValueError:
                area = 0.0
            try:
                hh = int(float(r.get("户数") or 0))
            except ValueError:
                hh = 0
            out.append({"community_code": (r.get("小区编码") or "").strip(), "name": name,
                        "district": _HZ_DISTRICTS.get(code, code),
                        "area_total": area, "households": hh})
    return out
