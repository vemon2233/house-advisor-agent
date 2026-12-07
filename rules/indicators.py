"""指标注册表（v4，2026-12-05：得分率制/占比制）—— T01a 起统一经 DAL 取数，T03 起量规进配置。

每指标 = 满分(max) + 按表现给分(score)。总分 = Σ给分 / Σ(有值项满分) × 100。
缺失(gap)/不适用(na)同时退出分子与分母——数据缺失不惩罚，结构内建。
画像权重作用于满分分配（×环权重/25）。重大项 = 大满分给 0，置顶展示。
给分由确定性规则计算，LLM 只解释不打分（决议 3 不变）。
来源标签（A/B/USER）与表 code 从 DAL 行级元数据取；量规（满分与各档给分）从
config/rubric.json 读取——「默认值进配置文件」（决议原则），改档位即改判定，不动代码。
"""

import json

from api.paths import runtime_root

_ROOT = runtime_root()   # HA_HOME/APK 与 exe 覆盖语义见 api/paths.py（T-P1 收拢）
CONF = json.loads((_ROOT / "config" / "weights.json").read_text(encoding="utf-8"))

# 评分量规 SSOT：config/rubric.json（T03 迁出代码；六锚基线迁移前后不变）
RUBRIC = json.loads((_ROOT / "config" / "rubric.json").read_text(encoding="utf-8"))


def _validate_rubric(r: dict):
    """量规自检：缺 key 直接点名失败（配置可调 → 必须可读的错误，而不是裸 KeyError）。"""
    problems = []
    for rid in ("R-MKT-01", "R-MKT-02", "R-MKT-03", "R-MKT-04", "R-MKT-05",
                "R-QUAL-01", "R-QUAL-02", "R-QUAL-03", "R-QUAL-04",
                "R-QUAL-06", "R-QUAL-07", "R-QUAL-08",
                "R-ENV-XX", "R-ENV-01", "R-ENV-02", "R-ENV-03", "R-ENV-04", "R-ENV-05",
                "R-ENV-06", "R-CRE-01", "R-CRE-02"):
        if rid not in r:
            problems.append(f"缺规则 {rid}")
        elif "max" not in r[rid]:
            problems.append(f"{rid} 缺 max")
    r4 = r.get("R-MKT-04", {})
    for k in ("quality_tiers", "price_bands", "credit_major_cap"):
        if r4 and k not in r4:
            problems.append(f"R-MKT-04 缺 {k}（真交叉参数）")
    if problems:
        raise ValueError("config/rubric.json 校验失败：" + "；".join(problems))


_validate_rubric(RUBRIC)


def ind(ring, rule_id, name, score, note, source, table_code, major=False, n_type=""):
    mx = RUBRIC.get(rule_id, RUBRIC["R-ENV-XX"])["max"] if n_type == "" else 0
    return {"ring": ring, "rule_id": rule_id, "name": name, "score": score, "max": mx,
            "note": note, "source": source, "table_code": table_code, "major": major, "n_type": n_type}


def parse_floor(s):
    """楼层解析：层/总层数（4/6），容忍口语尾缀（4/6层、4层/6层——R4 实测：挂牌
    floor_desc 带「层」字直传时旧解析直接失败，多烧一轮工具重试）。"""
    try:
        parts = [p for p in s.strip().replace("层", "/").split("/") if p.strip()]
        if len(parts) >= 2:
            return int(parts[0]), int(parts[1])
    except (ValueError, AttributeError):
        pass
    return None


def floor_conflict(dal, community_key: str, val: str) -> tuple[bool | None, str]:
    """楼层一致性校验（T04 起）：用户楼层 vs 楼栋表层数。

    返回 (ok, msg)：ok=None 格式没看懂；ok=False 与楼栋表矛盾（须追问，不静默采信）；
    ok=True 通过（楼栋表缺数据时放行并走缺口诚实标注，不臆断）。
    V2-T01 起为规则层公共实现——checkup_flow（V1）与 agent 工具层（compute_checkup）共用。"""
    fl = parse_floor(val)
    if not fl:
        return None, f"没看懂楼层「{val}」，请按 层/总层数 输入（如 3/6），或回复「跳过」。"
    f, t = fl
    if f < 1 or f > t:
        return None, f"楼层 {f}/{t} 不合常理（层数应 ≥1 且 ≤ 总层数），请重新输入，或回复「跳过」。"
    bld = dal.get_buildings(community_key)
    if not bld:
        return True, ""
    max_f = max(b["floors"] for b in bld)
    if t > max_f or f > max_f:
        return False, (f"查了楼栋表（A类·真实(待校准)·WC_LD，{len(bld)} 栋）：本小区楼栋最高 {max_f} 层，"
                       f"与你输入的 {f}/{t} 层矛盾。请核对楼层后重新输入，或回复「跳过」不补充楼层。")
    return True, ""


def parse_reno(s):
    """装修补充解析：优先「档位:自评分」（精装:7）；纯档位（精装）按约定分折算
    （R1 实测：prompt input_hint 示例引导纯档位答复，旧解析直接落 gap——链路断裂）。"""
    grade_only = {"毛坯": 3, "简装": 5, "精装": 8, "豪装": 9}
    s = (s or "").strip()
    if s in grade_only:
        return s, grade_only[s]
    try:
        grade, score = s.split(":")
        return grade.strip(), int(score)
    except Exception:
        return None, None


def parse_orientation(s):
    """朝向（2026-12-05 用户补充进分值）：南北/南→south，东南/西南→semi，东/西→eastwest，北→north。
    R3 实测回灌：先剥口语前缀「朝/向」——「朝南」旧解析落 None（south 分支只认南北子串
    或精确「南」），与同报告 narrative 自相矛盾。"""
    s = (s or "").strip()
    if not s:
        return None
    s = s.lstrip("朝向")
    if "南北" in s or s == "南":
        return "south"
    if "东南" in s or "西南" in s:
        return "semi"
    if "东" in s or "西" in s:
        return "eastwest"
    if "北" in s:
        return "north"
    return None


def parse_user_rating(s):
    """采光/通风用户自评：1-10 整数，或 好/良/中(一般)/差 档位词（映射 8/6/4/2）。
    R2 实测回灌：补 不错(8)/还行(6)——「不错」是最常见评价词，旧词表直接落 gap。"""
    s = (s or "").strip()
    if not s:
        return None
    for word, val in (("好", 8), ("不错", 8), ("良", 6), ("还行", 6), ("一般", 4), ("中", 4), ("差", 2)):
        if word in s:
            return val
    try:
        v = int(s)
        return v if 1 <= v <= 10 else None
    except ValueError:
        return None


def _user_rated_ind(sup, key, rule_id, name):
    """用户自评类指标（采光/通风）共用形态：与装修 R-QUAL-04 同构，缺失走 gap 退出。
    R2 实测回灌④：档位词折算的分值注明「档位折算」，不冒充用户直接给出的数字。"""
    r = RUBRIC[rule_id]
    raw = (sup.get(key, "") or "").strip()
    v = parse_user_rating(raw)
    if v is None:
        return ind("quality", rule_id, name, 0, f"未提供{name}（可补充/打分）", "USER", None, n_type="gap")
    sc = r["good"] if v >= 7 else (r["fair"] if v >= 4 else r["poor"])
    note = (f"用户自评 {v}/10" if raw.isdigit()
            else f"用户自评「{raw}」（档位折算 {v}/10）")
    return ind("quality", rule_id, name, sc, note, "USER", None)


def market_indicators(dal, com, sup, today_year):
    key, base, built_to = com["key"], com["base_price"], com["built_to"]
    rows = dal.get_price_rows(key)
    pm = rows[0] if rows else dal.table_meta("PRICE_AGG")   # 来源标签取实际读到的行
    r = RUBRIC["R-MKT-01"]
    out = []
    if rows:
        avg = sum(x["avg_price"] for x in rows) / len(rows)
        lo, hi = base * 0.92, base * 1.08
        if avg < lo:
            sc, extra = r["below"], "低于合理带下限（捡漏信号，满分）"
        elif avg > hi:
            sc, extra = r["above"], "高于合理带上限"
        else:
            sc, extra = r["within"], "处于合理带"
        out.append(ind("market", "R-MKT-01", "单价带 vs 小区历史", sc,
                       f"近12月成交均价 {avg/10000:.2f}万/㎡（合理带 {lo/10000:.2f}–{hi/10000:.2f}），{extra}",
                       pm["cls"], pm["table_code"]))
    else:
        out.append(ind("market", "R-MKT-01", "单价带 vs 小区历史", 0, "成交聚合无数据",
                       pm["cls"], pm["table_code"], n_type="gap"))
    r2 = RUBRIC["R-MKT-02"]
    if rows:
        per_month = sum(x["deals"] for x in rows) / 12
        out.append(ind("market", "R-MKT-02", "近12月成交活跃度", r2["active"] if per_month >= 1 else r2["weak"],
                       f"月均成交 {per_month:.1f} 套（全户型合计）", pm["cls"], pm["table_code"]))
    else:
        # 成交聚合零行 = 数据缺失，不是流动性差——缺失退出分子分母，不得按 weak 惩罚
        out.append(ind("market", "R-MKT-02", "近12月成交活跃度", 0, "成交聚合无数据",
                       pm["cls"], pm["table_code"], n_type="gap"))
    r3 = RUBRIC["R-MKT-03"]
    fl = parse_floor(sup.get("floor", ""))
    if fl:
        f, t = fl
        edge = f in (1, t)
        out.append(ind("market", "R-MKT-03", "楼层位置", r3["edge"] if edge else r3["mid"],
                       f"{f}/{t} 层" + ("（顶层/一层）" if edge else "（中间楼层）"), "USER", None))
    else:
        out.append(ind("market", "R-MKT-03", "楼层位置", 0, "未提供楼层（可补充）", "USER", None, n_type="gap"))
    r5 = RUBRIC["R-MKT-05"]
    pr = dal.get_presale(key)
    if pr:
        st = pr["status"]
        sc, major = {"有效": (r5["valid"], False), "抵押": (r5["mortgaged"], False),
                     "注销": (r5["invalid"], True), "失效": (r5["invalid"], True)}.get(st, (r5["mortgaged"], False))
        out.append(ind("market", "R-MKT-05", "预售许可证", sc, f"状态：{st}" + ("（重大：给 0 分）" if major else ""),
                       pr["cls"], pr["table_code"], major=major))
    else:
        pmeta = dal.table_meta("PRESALE")
        if built_to >= today_year - 3:
            out.append(ind("market", "R-MKT-05", "预售许可证", r5["invalid"],
                           "在建/新盘但查无预售证记录（重大：无证在售，给 0 分）",
                           pmeta["cls"], pmeta["table_code"], major=True))
        else:
            out.append(ind("market", "R-MKT-05", "预售许可证", 0, "存量现房，预售证不适用",
                           pmeta["cls"], pmeta["table_code"], n_type="na"))
    return out


def quality_indicators(dal, com, sup, today_year):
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
    rr = RUBRIC["R-QUAL-04"]
    reno_grade, reno_score = parse_reno(sup.get("reno", ""))
    if reno_score is not None:
        out.append(ind("quality", "R-QUAL-04", "装修水平", rr["good"] if reno_score >= 7 else rr["fair"],
                       f"{reno_grade}，自评 {reno_score}/10", "USER", None))
    else:
        out.append(ind("quality", "R-QUAL-04", "装修水平", 0, "未提供装修信息（可补充/打分）", "USER", None, n_type="gap"))
    # 房源属性用户补充（2026-12-05 进分值）：朝向/采光/通风——同走「缺失退出计分」，
    # 未补充时基线字节不变；覆盖率分母也不计入（engine 侧排除 USER gap）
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
    fy = dal.table_meta("FY_SCORE")
    out.append(ind("quality", "R-QUAL-05", "小区第三方评分", 0, "富阳区评分表仅覆盖富阳，本小区无数据",
                   fy["cls"], fy["table_code"], n_type="gap"))
    return out


def env_indicators(dal, com, sup):
    key = com["key"]
    out = []
    # T-D3（P2-b）：监测类设区市级口径——达标率/声级给档，无数据缺口退出。
    # air/water 越高越好（≥0.90 ok / ≥0.75 mid）；noise 越低越好（≤55 ok / ≤65 mid）。
    for rule_id, name, kind in (("R-ENV-01", "空气质量", "air"), ("R-ENV-02", "水质", "water"),
                                ("R-ENV-03", "区域噪声", "noise")):
        rm = RUBRIC[rule_id]
        mon = dal.get_env_monitor(kind)
        if mon:
            v = mon["value"]
            if kind == "noise":
                sc = rm["ok"] if v <= 55 else (rm["mid"] if v <= 65 else rm["poor"])
                note = f"{mon['detail']}（设区市级监测口径）"
            else:
                sc = rm["ok"] if v >= 0.90 else (rm["mid"] if v >= 0.75 else rm["poor"])
                note = f"{mon['detail']}（设区市级监测口径）"
            out.append(ind("env", rule_id, name, sc, note, mon["cls"], mon["table_code"]))
        else:
            m = dal.table_meta({"air": "AIR", "water": "WATER", "noise": "NOISE"}[kind])
            out.append(ind("env", rule_id, name, 0, "监测聚合无数据", m["cls"], m["table_code"],
                           n_type="gap"))
    # T-D2（P2-a）：机构名录区县级核实——有名录数据给档，无则缺口退出。
    # 口径纪律：区县级证据（名录无地址/名称脱敏），note 必须注明非小区 3km 口径。
    for rule_id, name, kind, rk in (("R-ENV-04", "等级幼儿园", "kinder", "R-ENV-04"),
                                    ("R-ENV-05", "医保定点医疗", "med", "R-ENV-05")):
        r4 = RUBRIC[rk]
        fac = dal.get_env_facility(kind, com["district"])
        if fac:
            sc = (r4["rich"] if fac["count"] >= 15 else
                  r4["some"] if fac["count"] >= 5 else r4["sparse"]) if kind == "kinder" else \
                 (r4["rich"] if fac["count"] >= 50 else
                  r4["some"] if fac["count"] >= 10 else r4["sparse"])
            out.append(ind("env", rule_id, name, sc,
                           f"{fac['detail']}（区县级核实，非小区3km口径）",
                           fac["cls"], fac["table_code"]))
        else:
            m = dal.table_meta("KINDER" if kind == "kinder" else "MED")
            out.append(ind("env", rule_id, name, 0, "机构名录无本区数据", m["cls"], m["table_code"],
                           n_type="gap"))
    rf = RUBRIC["R-ENV-06"]
    hit = dal.get_flood_hit(key)
    if hit:
        lv = hit["level"]
        sc, major = {"高": (rf["high"], True), "中": (rf["mid"], False), "低": (rf["safe"], False)}[lv]
        out.append(ind("env", "R-ENV-06", "山洪风险", sc,
                       f"防御清单命中：{lv}风险" + ("（重大：给 0 分）" if major else ""),
                       hit["cls"], hit["table_code"], major=major))
    else:
        fm = dal.table_meta("FLOOD")
        out.append(ind("env", "R-ENV-06", "山洪风险", rf["safe"],
                       f"未命中防御对象清单（{com['district']}风险点均已核对）",
                       fm["cls"], fm["table_code"]))
    return out


def credit_indicators(dal, com, sup, today_year):
    dev_key = com["dev_key"]
    pens = dal.get_penalties(dev_key, since_year=today_year - 2)
    rc = RUBRIC["R-CRE-01"]
    out = []
    if any(p["severe"] for p in pens):
        out.append(ind("credit", "R-CRE-01", "开发商行政处罚", rc["severe"],
                       f"近3年严重处罚 {sum(1 for p in pens if p['severe'])} 条（重大：给 0 分），主体：{com['dev_name']}（虚构名·模拟）",
                       pens[0]["cls"], pens[0]["table_code"], major=True))
    elif pens:
        out.append(ind("credit", "R-CRE-01", "开发商行政处罚", rc["minor"],
                       f"近3年一般处罚 {len(pens)} 条，主体：{com['dev_name']}（虚构名·模拟）",
                       pens[0]["cls"], pens[0]["table_code"]))
    else:
        pm = dal.table_meta("PENALTY")
        out.append(ind("credit", "R-CRE-01", "开发商行政处罚", rc["none"],
                       f"近3年无处罚记录，主体：{com['dev_name']}（虚构名·模拟）",
                       pm["cls"], pm["table_code"]))
    rq = RUBRIC["R-CRE-02"]
    qual = com["dev_qual"]
    sc = {"一级": rq["high"], "二级": rq["high"], "三级": rq["mid"]}.get(qual, rq["none"])
    dq = dal.table_meta("DEV_QUAL")
    out.append(ind("credit", "R-CRE-02", "开发商资质", sc,
                   f"资质{qual}" + ("，已列入重点监管名单" if com["dev_monitored"] else ""),
                   dq["cls"], dq["table_code"], major=(sc == rq["none"])))
    return out


def _value_for_money(dal, com, entries):
    """R-MKT-04 性价比真交叉（T03，T00 遗留#3）。

    两遍计算的回填项：先算完品质环与信用环，再按
    品质得分率定档（hi≥80 / mid≥55 / lo<55）→ 合理价格带 = 片区中位 × 档位系数
    → 实际比值对比给分；开发主体信用重大风险未计价时给分封顶（credit_major_cap）。
    品质环无已核指标时退化为纯价格带判断（中档带），如实注明。
    """
    r4 = RUBRIC["R-MKT-04"]
    base, peer = com["base_price"], dal.peer_median_price()
    ratio = base / peer
    pm = dal.table_meta("PRICE_AGG")
    q = [e for e in entries if e["ring"] == "quality" and e["n_type"] == ""]
    if q:
        q_rate = sum(e["score"] for e in q) / sum(e["max"] for e in q) * 100
        t = r4["quality_tiers"]
        tier = "hi" if q_rate >= t["hi_min"] else ("mid" if q_rate >= t["mid_min"] else "lo")
        lo, hi = r4["price_bands"][tier]
        tier_zh = {"hi": "高", "mid": "中", "lo": "低"}[tier]
        if ratio <= lo:
            sc, verdict = r4["good"], "低于合理带下限（质价优，满分）"
        elif ratio > hi:
            sc, verdict = r4["poor"], "高于合理带上限（溢价）"
        else:
            sc, verdict = r4["fair"], "处于合理带"
        note = (f"先验均价 {base/10000:.2f}万/㎡ vs 片区中位 {peer/10000:.2f}（比值 {ratio:.2f}）；"
                f"品质得分率 {q_rate:.0f}%（{tier_zh}档）→ 合理带 {lo:.2f}–{hi:.2f}，{verdict}")
    else:
        lo, hi = r4["price_bands"]["mid"]
        sc = r4["good"] if ratio <= lo else (r4["poor"] if ratio > hi else r4["fair"])
        note = (f"先验均价 {base/10000:.2f}万/㎡ vs 片区中位 {peer/10000:.2f}（比值 {ratio:.2f}）；"
                f"品质环无已核指标，仅按价格带判断（合理带 {lo:.2f}–{hi:.2f}）")
    if (any(e["ring"] == "credit" and e["n_type"] == "" and e["major"] for e in entries)
            and sc > r4["credit_major_cap"]):
        sc = r4["credit_major_cap"]
        note += f"；开发主体信用重大风险未计价，性价比给分封顶 {r4['credit_major_cap']}"
    return ind("market", "R-MKT-04", "性价比（价格 × 品质交叉）", sc, note, pm["cls"], pm["table_code"])


def all_indicators(dal, com, sup, today_year):
    out = []
    out += market_indicators(dal, com, sup, today_year)      # R-MKT-04 不在此列（需品质/信用先算）
    out += quality_indicators(dal, com, sup, today_year)
    out += env_indicators(dal, com, sup)
    out += credit_indicators(dal, com, sup, today_year)
    vm = _value_for_money(dal, com, out)                     # 真交叉回填，插回行情环展示位
    idx = next((out.index(e) for e in out if e["ring"] == "market" and e["rule_id"] == "R-MKT-05"), None)
    if idx is None:
        out.append(vm)
    else:
        out.insert(idx, vm)
    return out
