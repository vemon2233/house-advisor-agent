"""租房版指标族（T-R3，租房工单组 /grill 定案：四环照搬、指标租房化）。

与购房版（rules/indicators.py）的关系：
- **复用**：环境环六项（空气/水/噪声/幼儿园/医疗/山洪）整族复用——对租客同样成立；
  楼龄/电梯/物业/朝向/采光/通风共用同一取数与档位逻辑；
- **租房化**：行情环换「月租带性价比 + 楼层 + 在租供给」（砍单价带/成交活跃度/预售证）；
  品质环装修提一线并新增家电配置；信用环换「机构名录核查 + 挂牌风险标注」（砍开发商族）；
- **诚实边界**：RR-MKT-01 性价比基于 B 类模拟租金带（RENT_AGG pending=1，备案表画像先验）；
  个人直租不适用机构名录（n/a 退出，报告走房东核查清单——不打分只提示，Q5 定案）。
量规 SSOT：config/rubric_rent.json（RR-* 新族）+ config/rubric.json（R-ENV-* 复用族）。
"""

import json

from api.paths import runtime_root
from rules.indicators import (RUBRIC, _user_rated_ind, env_indicators,
                              parse_floor, parse_orientation, parse_reno)

RUBRIC_RENT = json.loads((runtime_root() / "config" / "rubric_rent.json").read_text(encoding="utf-8"))


def ind(ring, rule_id, name, score, note, source, table_code, major=False, n_type=""):
    """租房感知版 ind()：RR-* 新族满分取 rubric_rent，R-ENV-*/R-QUAL-* 共用族取 rubric
    （共享 ind() 全局绑定购房 RUBRIC，RR-* 会落到 R-ENV-XX 兜底 max=5——分超满分）。"""
    rub = RUBRIC_RENT if rule_id.startswith("RR-") else RUBRIC
    mx = rub.get(rule_id, RUBRIC["R-ENV-XX"])["max"] if n_type == "" else 0
    return {"ring": ring, "rule_id": rule_id, "name": name, "score": score, "max": mx,
            "note": note, "source": source, "table_code": table_code, "major": major, "n_type": n_type}

_RENO_GRADES = ("毛坯", "简装", "精装", "豪装")


def _validate_rubric_rent(r: dict):
    problems = []
    for rid in ("RR-MKT-01", "RR-MKT-02", "RR-MKT-03", "RR-QUAL-04", "RR-QUAL-09",
                "RR-CRE-01", "RR-CRE-02"):
        if rid not in r:
            problems.append(f"缺规则 {rid}")
        elif "max" not in r[rid]:
            problems.append(f"{rid} 缺 max")
    r1 = r.get("RR-MKT-01", {})
    for k in ("quality_tiers", "price_bands", "credit_major_cap", "anomaly_floor"):
        if r1 and k not in r1:
            problems.append(f"RR-MKT-01 缺 {k}（真交叉/警示参数）")
    if problems:
        raise ValueError("config/rubric_rent.json 校验失败：" + "；".join(problems))


_validate_rubric_rent(RUBRIC_RENT)


def rent_market_base(dal, com, sup):
    """行情环基础项：楼层位置（用户补充）+ 在租供给（RENT_LISTING）。性价比 RR-MKT-01
    需品质环先算（真交叉），由 all_indicators_rent 回填到行情环首位。"""
    out = []
    r2 = RUBRIC_RENT["RR-MKT-02"]
    fl = parse_floor(sup.get("floor", ""))
    if fl:
        f, t = fl
        edge = f in (1, t)
        out.append(ind("market", "RR-MKT-02", "楼层位置", r2["edge"] if edge else r2["mid"],
                       f"{f}/{t} 层" + ("（顶层/一层）" if edge else "（中间楼层）"), "USER", None))
    else:
        out.append(ind("market", "RR-MKT-02", "楼层位置", 0, "未提供楼层（可补充）", "USER", None, n_type="gap"))
    r3 = RUBRIC_RENT["RR-MKT-03"]
    listings = dal.get_rent_listings(com["key"])
    n = len(listings)
    if listings:
        sc = r3["rich"] if n >= 4 else (r3["some"] if n >= 2 else r3["sparse"])
        risky = sum(1 for x in listings if x.get("risk_flag"))
        out.append(ind("market", "RR-MKT-03", "在租供给", sc,
                       f"本小区在租挂牌 {n} 套" + (f"（含风险标注 {risky} 套）" if risky else ""),
                       listings[0]["cls"], listings[0]["table_code"]))
    else:
        lm = dal.table_meta("RENT_LISTING")
        out.append(ind("market", "RR-MKT-03", "在租供给", 0, "本小区无挂牌样本",
                       lm["cls"], lm["table_code"], n_type="gap"))
    return out


def rent_quality(dal, com, sup, today_year):
    """品质环租房版：楼龄/电梯/物业共用购房逻辑；装修提一线（挂牌档位或用户自评）；
    新增家电配置（挂牌清单或用户口述）。"""
    key = com["key"]
    out = []
    rq = RUBRIC["R-QUAL-01"]
    age = today_year - com["built_from"]
    sc = rq["young"] if age <= 15 else (rq["old"] if age > 25 else rq["mid"])
    out.append(ind("quality", "R-QUAL-01", "楼龄", sc, f"最早建成 {com['built_from']} 年（最高楼龄 {age} 年）",
                   com["cls"], com["table_code"]))
    re_ = RUBRIC["R-QUAL-02"]
    bld = dal.get_buildings(key)
    if bld:
        n_b, n_e = len(bld), sum(b["has_elev"] for b in bld)
        ratio = (n_e or 0) / n_b
        out.append(ind("quality", "R-QUAL-02", "电梯覆盖", re_["good"] if ratio >= 0.70 else re_["poor"],
                       f"电梯楼占比 {ratio:.0%}（{n_b} 栋）", bld[0]["cls"], bld[0]["table_code"]))
    else:
        ld = dal.table_meta("WC_LD")
        out.append(ind("quality", "R-QUAL-02", "电梯覆盖", 0, "楼栋表无本小区数据", ld["cls"], ld["table_code"], n_type="gap"))
    rp = RUBRIC["R-QUAL-03"]
    pp = dal.get_property_project(key)
    if pp:
        sc = rp.get(pp["grade"], 0)
        out.append(ind("quality", "R-QUAL-03", "物业评级", sc, f"{pp['grade']} 级（{pp['company']}）",
                       pp["cls"], pp["table_code"], major=(pp["grade"] == "D")))
    else:
        pg = dal.table_meta("PROPERTY")
        out.append(ind("quality", "R-QUAL-03", "物业评级", 0, "物业项目表无本小区数据", pg["cls"], pg["table_code"], n_type="gap"))
    # 装修（租房一线权重 max 8）：优先挂牌档位（毛坯/简装/精装/豪装），次用户自评（档:分）
    rr = RUBRIC_RENT["RR-QUAL-04"]
    rent_reno = (sup.get("rent_reno") or "").strip()
    if rent_reno in _RENO_GRADES:
        sc = rr["good"] if rent_reno in ("精装", "豪装") else (rr["fair"] if rent_reno == "简装" else rr["poor"])
        out.append(ind("quality", "RR-QUAL-04", "装修水平", sc, f"{rent_reno}（挂牌/口述档位）", "USER", None))
    else:
        reno_grade, reno_score = parse_reno(sup.get("reno", ""))
        if reno_score is not None:
            out.append(ind("quality", "RR-QUAL-04", "装修水平",
                           rr["good"] if reno_score >= 7 else rr["fair"],
                           f"{reno_grade}，自评 {reno_score}/10", "USER", None))
        else:
            out.append(ind("quality", "RR-QUAL-04", "装修水平", 0,
                           "未提供装修信息（可补充档位或打分）", "USER", None, n_type="gap"))
    # 家电配置（Q1 定案：租房一线新增）
    ra = RUBRIC_RENT["RR-QUAL-09"]
    appl_raw = (sup.get("rent_appliances") or "").strip()
    if appl_raw:
        items = [x.strip() for x in appl_raw.replace("，", ",").split(",") if x.strip()]
        n = len(items)
        sc = ra["full"] if n >= 5 else (ra["most"] if n >= 3 else (ra["basic"] if n >= 1 else ra["none"]))
        out.append(ind("quality", "RR-QUAL-09", "家电配置", sc,
                       f"{'、'.join(items[:8])}（{n} 件）" if n else "无家电",
                       "USER", None))
    else:
        out.append(ind("quality", "RR-QUAL-09", "家电配置", 0,
                       "未提供家电清单（可补充）", "USER", None, n_type="gap"))
    ro = RUBRIC["R-QUAL-06"]
    ori = parse_orientation(sup.get("orientation", ""))
    if ori:
        sc, zh = {"south": (ro["south"], "南向（含南北通透）"), "semi": (ro["semi"], "东南/西南向"),
                  "eastwest": (ro["eastwest"], "东/西向（西晒扣分）"), "north": (ro["north"], "北向")}[ori]
        out.append(ind("quality", "R-QUAL-06", "朝向", sc, f"用户补充：{zh}", "USER", None))
    else:
        out.append(ind("quality", "R-QUAL-06", "朝向", 0, "未提供朝向（可补充）", "USER", None, n_type="gap"))
    out.append(_user_rated_ind(sup, "daylight", "R-QUAL-07", "采光"))
    out.append(_user_rated_ind(sup, "ventilation", "R-QUAL-08", "通风"))
    return out


def rent_credit(dal, com, sup):
    """信用环租房版（Q5 双层诚实结构）：机构名录核查（计分）+ 挂牌风险标注（计分）；
    个人直租名录 n/a 退出；房东面不打分——由报告层渲染「房东核查清单」。"""
    out = []
    r1 = RUBRIC_RENT["RR-CRE-01"]
    agency = (sup.get("rent_agency") or "").strip()
    rtype = (sup.get("renter_type") or "").strip()
    am = dal.table_meta("AGENCY")
    if agency and rtype != "个人直租":
        rows = dal.find_agency(agency)
        if rows:
            hit = rows[0]
            out.append(ind("credit", "RR-CRE-01", "租赁机构名录核查", r1["registered"],
                           f"在册：{hit['name']}（{hit.get('reg_year')} 年注册，信用代码 {hit.get('credit_code')}）"
                           "——杭州市住保房管局租赁平台注册机构",
                           am["cls"], am["table_code"]))
        else:
            out.append(ind("credit", "RR-CRE-01", "租赁机构名录核查", r1["unregistered"],
                           f"「{agency}」不在租赁平台注册名录（重大：给 0 分）——名录覆盖杭州市，"
                           "不在册需用户另行核实机构属地与资质，警惕无资质中介/租金贷",
                           am["cls"], am["table_code"], major=True))
    else:
        out.append(ind("credit", "RR-CRE-01", "租赁机构名录核查", 0,
                       "个人直租（或未提供机构）——名录不适用于个人出租人，走房东核查清单",
                       am["cls"], am["table_code"], n_type="na"))
    r2 = RUBRIC_RENT["RR-CRE-02"]
    lm = dal.table_meta("RENT_LISTING")
    flag = (sup.get("risk_flag") or "").strip()
    if flag == "partition":
        out.append(ind("credit", "RR-CRE-02", "挂牌风险标注", r2["partition"],
                       "该挂牌带「疑似违规隔断」标注（重大：给 0 分）——隔断房涉及消防与合规风险",
                       lm["cls"], lm["table_code"], major=True))
    elif flag == "rent_anomaly":
        out.append(ind("credit", "RR-CRE-02", "挂牌风险标注", r2["anomaly"],
                       "该挂牌带「价格异常低于市场」标注——钓鱼盘信号，先核实房源真实性",
                       lm["cls"], lm["table_code"]))
    elif flag:
        out.append(ind("credit", "RR-CRE-02", "挂牌风险标注", r2["clean"],
                       f"挂牌标注：{flag}", lm["cls"], lm["table_code"]))
    elif sup.get("from_listing"):
        out.append(ind("credit", "RR-CRE-02", "挂牌风险标注", r2["clean"],
                       "挂牌无风险标注（正常盘）", lm["cls"], lm["table_code"]))
    else:
        out.append(ind("credit", "RR-CRE-02", "挂牌风险标注", 0,
                       "非挂牌来源（用户自述房源）——无挂牌标注可查，走房东核查清单",
                       lm["cls"], lm["table_code"], n_type="gap"))
    return out


def _rent_value_for_money(dal, com, sup, entries):
    """RR-MKT-01 租金性价比（真交叉，对称 R-MKT-04）：自报月租 vs 同小区同户型月租带中位，
    品质得分率定档校准合理带；比值 < anomaly_floor 为异常低价（钓鱼盘信号）——给 anomaly 分
    并强制警示，不给满分；租方信用重大未计价时封顶。"""
    r1 = RUBRIC_RENT["RR-MKT-01"]
    layout = (sup.get("layout") or "").strip() or "2房"
    offer = sup.get("rent_offer")
    band = dal.get_rent_band(com["key"], layout)
    bm = dal.table_meta("RENT_AGG")
    try:
        offer = int(offer) if offer not in (None, "") else None
    except (TypeError, ValueError):
        offer = None
    if not offer or not band:
        return ind("market", "RR-MKT-01", "租金性价比", 0,
                   "未提供月租报价或该户型无租金带样本——性价比待补充（用户报价/挂牌价均可）",
                   bm["cls"], bm["table_code"], n_type="gap")
    ratio = offer / band["median_rent"]
    q = [e for e in entries if e["ring"] == "quality" and e["n_type"] == ""]
    if q:
        q_rate = sum(e["score"] for e in q) / sum(e["max"] for e in q) * 100
        t = r1["quality_tiers"]
        tier = "hi" if q_rate >= t["hi_min"] else ("mid" if q_rate >= t["mid_min"] else "lo")
        lo, hi = r1["price_bands"][tier]
        tier_zh = {"hi": "高", "mid": "中", "lo": "低"}[tier]
    else:
        lo, hi = r1["price_bands"]["mid"]
        tier, tier_zh = "mid", "中"
    note = (f"报价 {offer} 元/月 vs {layout}月租带中位 {band['median_rent']}"
            f"（P25–P75 {band['p25']}–{band['p75']}，{band['listings']} 套样本，比值 {ratio:.2f}）")
    if q:
        note += f"；品质得分率 {q_rate:.0f}%（{tier_zh}档）→ 合理带 {lo:.2f}–{hi:.2f}"
    if ratio < r1["anomaly_floor"]:
        sc, verdict = r1["anomaly"], "异常低价（钓鱼盘信号：远低于片区租金带，先核实房源真实性）"
    elif ratio <= lo:
        sc, verdict = r1["good"], "低于合理带下限（质价优）"
    elif ratio > hi:
        sc, verdict = r1["poor"], "高于合理带上限（溢价）"
    else:
        sc, verdict = r1["fair"], "处于合理带"
    note += f"；{verdict}"
    if (any(e["ring"] == "credit" and e["n_type"] == "" and e["major"] for e in entries)
            and sc > r1["credit_major_cap"]):
        sc = r1["credit_major_cap"]
        note += f"；租方信用重大风险未计价，性价比给分封顶 {r1['credit_major_cap']}"
    return ind("market", "RR-MKT-01", "租金性价比（报价 × 租金带交叉）", sc, note,
               bm["cls"], bm["table_code"])


def all_indicators_rent(dal, com, sup, today_year):
    out = []
    out += rent_market_base(dal, com, sup)
    out += rent_quality(dal, com, sup, today_year)
    out += env_indicators(dal, com, sup)                    # 环境环六项整族复用购房版
    out += rent_credit(dal, com, sup)
    vm = _rent_value_for_money(dal, com, sup, out)          # 真交叉回填，行情环首位
    out.insert(0, vm)
    return out
