"""9 工具面（V2-T01，ADR-0004）：发现层 2 + 取数层 2 + 行动层 5。

- 工具只经 DAL 取数（GuardedDAL 护栏三件套挂执行层），禁 SQL/禁臆造；
- 硬漏斗在**工具入口**执法（ADR-0003）：①多候选未确认拒绝社区归因操作
  ②③make_report 校验「四环各 ≥1 取证 + 已评分」，分值只出自 compute_checkup；
- 每个工具返回统一结构：ok / for_llm（喂回模型的结果）/ steps（额外轨迹步骤，
  如 supplement.received、ring.progress、report.ready）/ obs（observation 摘要字段）；
- ask_human 返回 suspend=True（运行时挂起等用户答复）；finish 返回 finished=True。
"""

import uuid

from datapack.meta import LAYOUT_AREA as _PACK_LAYOUT_AREA, SCHEMAS, TABLES, TABLE_BY_CODE
from rules.engine import run_checkup
from rules.indicators import floor_conflict

from api.guards import GuardError
from api.obs import log

RING_LABELS = {"market": "行情", "quality": "品质", "env": "配套环境", "credit": "信用"}
ALL_RINGS = ("market", "quality", "env", "credit")
MAX_ROWS = 30                       # 单次取数回喂模型的最大行数（超出截断并如实标注）
MAX_MATCHED_EVAL = 15               # 寻房批量评分上限（护栏查表预算内）
LAYOUT_AREA = {**_PACK_LAYOUT_AREA, "不限": 100}   # 估算总价假设面积（㎡）；「不限」为检索层假设口径（datapack.meta 单源 + 追加）
LAYOUT_DEFAULT_BUDGET_WAN = {"1房": (150, 250), "2房": (250, 350), "3房": (300, 400)}
                      # 未定预算的户型联动主流区间（万）——prompt 静态规则与 runtime 熔断回填
                      # 指令的共用 SSOT（2026-12-06 prompt 审计：此前两处双写且格式已漂移）
RENT_DEFAULT_BUDGET = {"1房": (2500, 4000), "2房": (3500, 5000), "3房": (4000, 5500)}
                      # 租房版户型联动默认月租带（元/月，T-R1 用户确认 2026-12-07：
                      # 从包内 92 小区月租带分布校准，中位 3600/4200/4750 各落带中）
RENT_PROFILES = ("default", "transition", "quality", "commuter", "family")
                      # 租客四画像（/grill Q4：过渡租/品质长租/通勤优先/家庭租）


def default_budget_text() -> str:
    """户型联动默认区间的规范文案：prompt 与 runtime 指令同源渲染，改常量即全量生效。"""
    return " / ".join(f"{la} {lo}–{hi} 万" for la, (lo, hi) in LAYOUT_DEFAULT_BUDGET_WAN.items())


def default_rent_budget_text() -> str:
    """租房版同款规范文案（元/月口径）。"""
    return " / ".join(f"{la} {lo}–{hi} 元/月" for la, (lo, hi) in RENT_DEFAULT_BUDGET.items())


class QueryUsageError(Exception):
    """query_data 过滤参数不足/不合法（拒绝执行而非臆测默认值）。"""


# ---- 通用返回构造 ----

def _err(msg: str, steps: list | None = None, **obs) -> dict:
    return {"ok": False, "for_llm": {"ok": False, "error": msg},
            "steps": steps or [], "obs": {"summary": msg[:120], **obs}}


def _funnel_step(tool: str, reason: str) -> dict:
    return {"type": "funnel.reject", "tool": tool, "reason": reason}


def _reject(tool: str, reason: str) -> dict:
    """硬漏斗拒绝：ok=False + 轨迹留痕（funnel.reject）。"""
    return _err(reason, steps=[_funnel_step(tool, reason)])


def _clean_literal_escapes(s: str) -> str:
    """面向用户展示的文案卫生：模型偶发把换行写成字面转义序列（repr 呈双反斜杠），
    在工具出口统一还原为真换行——「\n1\n2」→ 正常分行（2026-12-05 真机反馈）。"""
    return s.replace("\\n", "\n").replace("\\t", "\t")


def _cand_view(c: dict) -> dict:
    return {"key": c["key"], "name": c["name"], "addr_path": c["addr_path"],
            "built_span": c["built_span"], "buildings": c["buildings"],
            "base_price": c["base_price"], "real_entity": c.get("real_entity", False),
            "pending_calibration": c.get("pending_calibration", False)}


# ---- 发现层 ----

def _t_list_tables(sess, dal, args) -> dict:
    ring, kw = args.get("ring"), (args.get("keyword") or "").strip()
    rows = []
    for t in TABLES:
        if ring and t.get("ring") != ring:
            continue
        if kw and kw not in t["name"]:
            continue
        rows.append({"table_code": t["code"], "name": t["name"], "provider": t["provider"],
                     "ring": RING_LABELS.get(t.get("ring"), t.get("ring")), "cls": t["cls"],
                     "rows_orig": t["rows_orig"], "in_pack": bool(t.get("in_pack")),
                     "status": "已入包" if t.get("in_pack") else "数据缺口（未入包）"})
    return {"ok": True, "for_llm": {"count": len(rows), "tables": rows,
                                     "note": "in_pack=False 的表未入包，属数据缺口；可用 get_table_schema 看目录结构"},
            "steps": [], "obs": {"summary": f"目录命中 {len(rows)} 张表"}}


def _t_get_table_schema(sess, dal, args) -> dict:
    code = (args.get("table_code") or "").strip()
    t = TABLE_BY_CODE.get(code)
    if not t:
        return _err(f"表代码不存在：{code}（用 list_tables 查看目录）")
    payload = {"table_code": code, "name": t["name"], "provider": t["provider"],
               "cls": t["cls"], "ring": RING_LABELS.get(t.get("ring"), t.get("ring")),
               "in_pack": bool(t.get("in_pack")),
               "fields": [{"name": n, "desc": d} for n, d in SCHEMAS.get(code, [])]}
    if not t.get("in_pack"):
        payload["fields"] = []
        payload["note"] = "未入包——数据缺口，暂无可查数据（字段结构未录入）"
    elif not SCHEMAS.get(code):
        payload["note"] = "字段结构未录入"
    # obs 不带 table_code：目录浏览是过程噪音，对话流只留一行人话摘要
    # （2026-12-05 用户反馈：不显示 WC_LD 这类表代码卡片）
    return {"ok": True, "for_llm": payload, "steps": [],
            "obs": {"summary": f"看表结构：{t['name']}"}}


# ---- 取数层 ----

def _t_search_communities(sess, dal, args) -> dict:
    q = (args.get("query") or "").strip()
    cands = dal.find_community_candidates(q) if q else []
    f = sess["funnel"]
    if not cands:
        return {"ok": True, "for_llm": {"matched": 0, "candidates": [],
                "hint": "查无此小区；建议换个名称，或提供 市-区-街道-小区 完整地址"},
                "steps": [], "obs": {"summary": "0 命中", "rows": 0}}
    if len(cands) == 1:
        f["confirmed"] = cands[0]
        f["pending_candidates"] = []
        return {"ok": True, "for_llm": {"matched": 1, "confirmed": _cand_view(cands[0]),
                "note": "唯一命中，已确认为体检对象，可直接继续"},
                "steps": [], "obs": {"summary": f"唯一命中：{cands[0]['addr_path']}{cands[0]['name']}", "rows": 1}}
    f["pending_candidates"] = cands
    return {"ok": True, "for_llm": {"matched": len(cands),
            "candidates": [_cand_view(c) for c in cands],
            "instruction": "同名/相近多候选：必须调用 ask_human 把这些候选（选项 id 用候选 key）"
                           "交给用户点选，点选即确认；用户确认前涉小区操作会被拒绝"},
            "steps": [], "obs": {"summary": f"{len(cands)} 个候选待用户确认", "rows": len(cands)}}


def _query_dispatch(dal, code: str, flt: dict) -> tuple[list, str]:
    com = flt.get("community")

    def _need(field: str):
        raise QueryUsageError(f"{code} 需要 filters.{{{field}}}")

    if code == "WC_XQ":
        if com:
            r = dal.get_community(com)
            return ([r] if r else []), (f"小区画像 1 行（开发主体：{r['dev_name']}）" if r else "0 行（键不存在）")
        if flt.get("name_like"):
            cs = dal.find_community_candidates(flt["name_like"])
            return cs, f"按名检索 {len(cs)} 行"
        rows = dal.list_communities()
        return rows, f"小区清单 {len(rows)} 行（全包锚小区）"
    if code == "WC_LD":
        if not com:
            _need("community")
        b = dal.get_buildings(com)
        return b, f"楼栋 {len(b)} 行，电梯楼 {sum(x['has_elev'] for x in b)} 栋"
    if code in ("DEV_QUAL", "PENALTY"):
        dev = flt.get("dev_key")
        if not dev and com:
            c = dal.get_community(com)
            dev = c and c.get("dev_key")
        if not dev:
            _need("dev_key 或 community")
        if code == "DEV_QUAL":
            r = dal.get_developer(dev)
            return ([r] if r else []), (f"开发主体 1 行：{r['name']}（{r['qual']} 级）" if r else "0 行（键不存在）")
        pens = dal.get_penalties(dev, flt.get("since_year"))
        sev = sum(1 for p in pens if p["severe"])
        return pens, f"处罚记录 {len(pens)} 条" + (f"（其中严重 {sev} 条）" if pens else "")
    if code == "PRESALE":
        if not com:
            _need("community")
        r = dal.get_presale(com)
        return ([r] if r else []), (f"预售许可 1 行：{r['status']}（{r['issue_year']} 年核发）" if r else "查无预售许可记录（0 行）")
    if code == "PROPERTY":
        if not com:
            _need("community")
        r = dal.get_property_project(com)
        return ([r] if r else []), (f"物业项目 1 行：{r['grade']} 级（{r['company']}）" if r else "物业表无本小区数据（0 行）")
    if code in ("KINDER", "MED"):
        if not com:
            _need("community")
        cc = dal.get_community(com)
        fac = dal.get_env_facility("kinder" if code == "KINDER" else "med", cc["district"]) if cc else None
        return ([fac] if fac else []), (f"{fac['detail']}（区县级核实）" if fac else "名录无本区数据（0 行）")
    if code in ("AIR", "WATER", "NOISE"):
        mon = dal.get_env_monitor({"AIR": "air", "WATER": "water", "NOISE": "noise"}[code])
        return ([mon] if mon else []), (f"{mon['detail']}（{mon['window']}）" if mon else "监测聚合无数据（0 行）")
    if code == "FLOOD":
        if not com:
            _need("community")
        r = dal.get_flood_hit(com)
        return ([r] if r else []), (f"防御清单命中 1 行：{r['street']}·{r['village']}（{r['level']}）" if r else "防御对象清单 0 行命中")
    if code == "PRICE_AGG":
        if not com:
            _need("community")
        rows = dal.get_price_rows(com)
        sy = flt.get("since_year")
        if sy:      # prompt-lab Round 3 E24：schema 宣传的过滤参数不许静默忽略
            rows = [r for r in rows if str(r["month"])[:4] >= str(int(sy))]
            return rows, f"成交聚合 {len(rows)} 行（since_year≥{sy} 过滤后）"
        return rows, f"近12月成交聚合 {len(rows)} 行（2房/3房 × 月度）"
    if code == "RENT_AGG":
        if not com:
            _need("community")
        la = flt.get("layout")
        if la:
            r = dal.get_rent_band(com, la)
            return ([r] if r else []), (f"月租带 1 行：{la} 中位 {r['median_rent']} 元/月"
                                        f"（P25–P75 {r['p25']}–{r['p75']}，{r['listings']} 套样本）"
                                        if r else "该户型无挂牌样本（0 行）")
        rows = [dal.get_rent_band(com, x) for x in ("1房", "2房", "3房")]
        rows = [r for r in rows if r]
        return rows, f"月租带 {len(rows)} 行（户型 × 中位/P25/P75）"
    if code == "RENT_LISTING":
        if not com:
            _need("community")
        rows = dal.get_rent_listings(com, flt.get("layout"))
        rm = flt.get("rent_max")
        if rm:      # 与 PRICE_AGG 的 since_year 同纪律：宣传的过滤参数必须生效
            rows = [r for r in rows if r["rent_offer"] <= int(rm)]
        risky = sum(1 for r in rows if r.get("risk_flag"))
        return rows, f"在租挂牌 {len(rows)} 套（含风险标注 {risky} 套）"
    if code == "AGENCY":
        nm = flt.get("name") or flt.get("name_like")   # R4 实测：schema 宣传的 name_like 在此也收（省一轮试错）
        if not nm:
            _need("name")
        rows = dal.find_agency(nm)
        if rows:
            return rows, f"名录命中 {len(rows)} 家：{rows[0]['name']}（{rows[0].get('reg_year')} 年注册）"
        return [], (f"名录未命中「{nm}」（0 行）——该名称不在本名录（名录为杭州市住建租赁平台"
                    "注册机构，覆盖范围有限；未命中不等于违规，需用户另行核实机构属地与资质）")
    if code == "PUB_RENT":
        nm = flt.get("name")
        if not nm:
            _need("name")
        rows = dal.find_pub_rent(nm)
        if rows:
            r = rows[0]
            return rows, f"公租房小区命中：{r['name']}（{r['district']}，{r['households']} 户）"
        return [], f"「{nm}」不在公租房房源小区名录（0 行）"
    raise QueryUsageError(f"{code} 不支持取数（未入包）")


def _t_query_data(sess, dal, args) -> dict:
    code = (args.get("table_code") or "").strip()
    filters = args.get("filters") or {}
    t = TABLE_BY_CODE.get(code)
    if not t:
        return _err(f"表代码不存在：{code}（用 list_tables 查看目录）")
    if not t.get("in_pack"):
        return _err(f"{code}（{t['name']}）未入包——数据缺口，无法取数；向用户如实说明", table_code=code)
    f = sess["funnel"]
    if f["pending_candidates"] and filters.get("community"):
        reason = "存在未确认的同名/相近候选——先用 ask_human 让用户点选确认小区"
        return _reject("query_data", reason)
    try:
        rows, note = _query_dispatch(dal, code, filters)
    except QueryUsageError as e:
        return _err(f"过滤参数不足：{e}", table_code=code)
    ring = t.get("ring")
    if ring and ring not in f["rings_evidenced"]:
        f["rings_evidenced"].append(ring)          # 漏斗③取证登记（按表归环）
    meta = dal.table_meta(code)
    prov = {"table_code": code, "table_name": meta["table_name"], "provider": meta["provider"],
            "cls": meta["cls"], "source_code": meta["source_code"],
            "pending_calibration": meta.get("pending", False)}
    shown = rows[:MAX_ROWS]
    return {"ok": True, "for_llm": {"table": prov, "count": len(rows),
            "truncated": len(rows) > len(shown),
            "note": f"仅返回前 {len(shown)} 行" if len(rows) > len(shown) else note,
            "rows": shown},
            "steps": [], "obs": {"table_code": code, "ring": ring, "rows": len(rows),
                                 "summary": note, "evidence": prov}}


# ---- 行动层 ----

def _t_compute_checkup(sess, dal, args) -> dict:
    f = sess["funnel"]
    if f["pending_candidates"]:
        return _reject("compute_checkup", "同名/相近候选未确认——先 ask_human 让用户点选")
    c = f["confirmed"]
    if not c:
        return _reject("compute_checkup", "尚未确认体检小区——先 search_communities"
                       "（唯一命中自动确认；多候选需用户点选）")
    floor = (args.get("floor") or "").strip()
    reno = (args.get("reno") or "").strip()
    extra = {k: (args.get(k) or "").strip()
             for k in ("orientation", "daylight", "ventilation")}   # 房源属性补充（进分值）
    if floor:
        ok, msg = floor_conflict(dal, c["key"], floor)
        if ok is not True:
            return _err(msg or f"楼层「{floor}」无法采信——请向用户追问（可跳过）",
                        table_code="WC_LD")
    profile = args.get("profile") or sess.get("profile", "first_need")
    deal = sess.get("deal", "buy")
    steps = []
    if deal == "rent":
        # 租房版（T-R3）：房源级参数族——报价/户型/装修档/家电/出租方只传挂牌或用户原话
        if profile not in RENT_PROFILES:
            return _err(f"租房会话的 profile 只能取 {'/'.join(RENT_PROFILES)}（租客画像），收到「{profile}」")
        try:
            offer = int(args.get("rent_offer")) if args.get("rent_offer") not in (None, "") else None
        except (TypeError, ValueError):
            return _err("rent_offer 应为月租报价整数（元/月），传用户/挂牌原值")
        layout = (args.get("layout") or "").strip()
        if layout and layout not in LAYOUT_AREA:
            return _err(f"layout 只能取 1房/2房/3房，收到「{layout}」")
        rent_reno = (args.get("rent_reno") or "").strip()
        if rent_reno and rent_reno not in ("毛坯", "简装", "精装", "豪装"):
            return _err("rent_reno 只能取 毛坯/简装/精装/豪装（挂牌档位或用户原话归档）")
        rent_fields = {"rent_offer": offer, "layout": layout, "rent_reno": rent_reno,
                       "rent_appliances": (args.get("rent_appliances") or "").strip(),
                       "rent_agency": (args.get("rent_agency") or "").strip(),
                       "renter_type": (args.get("renter_type") or "").strip(),
                       "risk_flag": (args.get("risk_flag") or "").strip(),
                       "from_listing": bool(args.get("from_listing"))}
        res = run_checkup(dal, c["key"], {"floor": floor, "reno": reno, **extra, **rent_fields},
                          profile=profile, deal="rent")
        for k, v in (("rent_offer", offer), ("layout", layout), ("rent_reno", rent_reno),
                     ("rent_appliances", rent_fields["rent_appliances"]),
                     ("rent_agency", rent_fields["rent_agency"])):
            if v:
                steps.append({"type": "supplement.received", "kind": k, "value": v})
    else:
        res = run_checkup(dal, c["key"], {"floor": floor, "reno": reno, **extra}, profile=profile)
    f["checkup_result"] = res
    if floor:
        steps.append({"type": "supplement.received", "kind": "floor", "value": floor})
    if reno:
        steps.append({"type": "supplement.received", "kind": "reno", "value": reno})
    for k, v in extra.items():
        if v:
            steps.append({"type": "supplement.received", "kind": k, "value": v})
    for r in res["rings"]:
        steps.append({"type": "ring.progress", "ring": r["ring"], "name": r["name"],
                      "rate": r["rate"], "coverage": round(r["coverage"], 2),
                      "insufficient": r["insufficient"]})
    chain = f"得分率 {res['total_score']:g}/{res['total_max']:g}"
    if res["major_count"]:
        chain += f" × 0.8×{res['major_count']}"
    return {"ok": True, "for_llm": {"score": res["score"], "band": res["band"],
            "raw_score": res["raw_score"], "chain": chain,
            "major_count": res["major_count"], "major_factor": res["major_factor"],
            "rings": [{"ring": r["name"], "rate": r["rate"], "insufficient": r["insufficient"]}
                      for r in res["rings"]],
            "major_hits": [m["name"] for m in res["major_hits"]],
            "note": "分值已由确定性规则引擎计算并归档；make_report 直接引用，不得修改或发明分值"},
            "steps": steps, "obs": {"summary": f"体检分 {res['score']}（{res['band']}）· {chain}"}}


def _t_make_report(sess, dal, args) -> dict:
    f = sess["funnel"]
    sid = sess["session_id"]
    problems = []
    if f["pending_candidates"]:
        problems.append("同名/相近候选未确认")
    if not f["confirmed"]:
        problems.append("未确认体检小区")
    if not f["checkup_result"]:
        problems.append("尚未调用 compute_checkup 评分")
    missing = [RING_LABELS[r] for r in ALL_RINGS if r not in f["rings_evidenced"]]
    if missing:
        problems.append("四环取证不全，缺：" + "、".join(missing))
    if problems:
        reason = "；".join(problems)
        return _reject("make_report", "硬漏斗拒绝出报告：" + reason)
    res = f["checkup_result"]
    report = dict(res)
    report["narrative"] = _clean_literal_escapes((args.get("narrative") or "").strip())
    notes = []                                          # 用户口述补充（缺口兜底，只进报告不进分值）
    for n in (args.get("user_notes") or [])[:8]:
        if isinstance(n, dict) and (str(n.get("topic", "")).strip() or str(n.get("note", "")).strip()):
            notes.append({"topic": _clean_literal_escapes(str(n.get("topic", "补充")).strip())[:40],
                          "note": _clean_literal_escapes(str(n.get("note", "")).strip())[:200]})
    report["user_notes"] = notes
    report["deal"] = sess.get("deal", "buy")
    sup_r = res.get("supplement") or {}
    if report["deal"] == "rent":
        # 租房版报告（T-R3 /grill Q2/Q5）：房源面一等公民 + 房东核查清单（不打分只提示）
        report["listing_view"] = {
            "layout": sup_r.get("layout") or None,
            "rent_offer": sup_r.get("rent_offer") or None,
            "reno": sup_r.get("rent_reno") or sup_r.get("reno") or None,
            "appliances": sup_r.get("rent_appliances") or None,
            "renter_type": sup_r.get("renter_type") or None,
            "agency": sup_r.get("rent_agency") or None,
            "from_listing": bool(sup_r.get("from_listing")),
        }
        report["landlord_checklist"] = [
            {"topic": "产证核对", "note": "要求查看不动产权证（或购房合同），确认房屋地址与出租房源一致"},
            {"topic": "出租人身份", "note": "出租人身份证与证载权利人一致；二房东须出示原租约与转租/委托凭证"},
            {"topic": "押金条款", "note": "押金金额、退还条件、违约扣减范围写进合同，警惕「押金变贷款/分期」话术"},
            {"topic": "租金贷陷阱", "note": "任何要求签贷款/分期协议抵押金或返利的，一律拒绝并留存证据"},
            {"topic": "房屋现状留证", "note": "入住前对家电家具与房屋瑕疵拍照存档，退租纠纷的唯一凭证"},
        ]
    else:
        # 购房版房源面（T-R6：从脚注提一等公民——字段进报告结构化区，前端/导出直出）
        report["listing_view"] = {
            "floor": sup_r.get("floor") or None,
            "reno": sup_r.get("reno") or None,
            "orientation": sup_r.get("orientation") or None,
            "daylight": sup_r.get("daylight") or None,
            "ventilation": sup_r.get("ventilation") or None,
        }
    sess["report"] = report
    url = f"/api/agent/sessions/{sid}/report"
    log("report.ready", sid=sid, mode="agent", deal=report["deal"],
        community=res["community"]["name"],
        score=res["score"], raw=res["raw_score"], majors=res["major_count"])
    return {"ok": True, "for_llm": {"report_url": url, "score": res["score"], "band": res["band"],
            "major_count": res["major_count"],
            "note": "报告已生成并归档（分值全部来自 compute_checkup 归档结果）；总结后调用 finish"},
            "steps": [{"type": "report.ready", "report_url": url, "score": res["score"],
                       "band": res["band"], "major_count": res["major_count"],
                       "major_factor": res["major_factor"]}],
            "obs": {"summary": f"报告就绪：{res['score']} 分（{res['band']}）"}}


def _t_ask_human(sess, dal, args) -> dict:
    text = _clean_literal_escapes((args.get("text") or "").strip()) or "请补充信息"
    options = []
    for o in (args.get("options") or [])[:8]:
        if not isinstance(o, dict) or not o.get("id"):
            continue
        options.append({"id": str(o["id"]),
                        "label": _clean_literal_escapes(str(o.get("label", ""))),
                        "sublabel": _clean_literal_escapes(str(o.get("sublabel", "")))})
    f = sess["funnel"]
    cand_keys = {c["key"] for c in f["pending_candidates"]}
    opt_ids = {o["id"] for o in options}
    bind_keys = opt_ids - {"agent_pick"}               # 代挑入口不破坏候选绑定语义（P4）
    bind = bool(cand_keys) and bool(bind_keys) and bind_keys <= cand_keys   # 选项=候选 → 点选即确认
    multi = bool(args.get("multi"))                                       # 多选卡（关注主题定调）
    kind = args.get("kind") or ("disambiguation" if bind else
                                "topics" if multi else "free")
    hunt_keys = {c["key"] for c in sess.get("candidates") or []}
    pick_card = (len(bind_keys) >= 2 and bind_keys <= hunt_keys and not multi)   # 寻房挑盘卡（选项=检索候选）
    if pick_card and "agent_pick" not in opt_ids and not any("帮我挑" in o["label"] for o in options):
        # P4 结构保证（R5 E27→R6 修正：挑盘卡选项来自 search_candidates 的 sess.candidates，
        # 不走 funnel.pending_candidates——那是实体消歧的机制，寻房流程恒空）。实体消歧卡
        # （同名小区确认）不追加——用户必须自己确认，不许代挑（金剧本钉住）
        options.append({"id": "agent_pick", "label": "你帮我挑",
                        "sublabel": "按综合判断直接选一个深挖"})
    ask = {"ask_id": uuid.uuid4().hex[:8], "kind": kind, "prompt": text, "options": options,
           "input_hint": _clean_literal_escapes((args.get("input_hint") or "").strip()) or None,
           "bind_confirm": bind, "multi": multi}
    # 提问节奏状态（2026-12-06 交互三件套）：topic 归属后端登记，跳过计数在 _ingest_inbound
    af = sess.setdefault("ask_flow", {"skips": 0, "topic_skips": {}, "current_topic": None,
                                      "topics": None, "forced": False})
    topic = (args.get("topic") or "").strip()
    if topic:
        af["current_topic"] = topic
    return {"ok": True, "suspend": True, "ask": ask,
            "for_llm": {"suspended": True,
                        "note": "已向用户发出提问，本轮挂起；用户答复后自动续跑"},
            "steps": [{"type": "option.request", "ask_id": ask["ask_id"], "kind": kind,
                       "prompt": text, "options": options, "input_hint": ask["input_hint"],
                       "multi": multi}],
            "obs": {"summary": f"向用户提问：{text[:60]}"}}


def _t_search_candidates(sess, dal, args) -> dict:
    if sess.get("deal") == "rent":
        return _t_search_candidates_rent(sess, dal, args)
    lo, hi = args.get("budget_min"), args.get("budget_max")
    layout = args.get("layout") or "不限"
    profile = args.get("profile") or sess.get("profile", "first_need")
    try:
        top_n = max(1, min(int(args.get("top_n") or 5), 10))
    except (TypeError, ValueError):
        top_n = 5
    area = LAYOUT_AREA.get(layout, 100)
    # 房龄硬线过滤（prompt-lab Round 3 E25/E7：用户说「2015年后」就该进检索，不该等选完才发现全灭）
    built_after = args.get("built_after")
    full = dal.list_communities()
    pool = [c for c in full if not (built_after and (c["built_from"] or 0) < int(built_after))]
    matched = []
    for c in pool:
        est = round(c["base_price"] * area / 10000)
        if (lo is None or est >= lo) and (hi is None or est <= hi):
            matched.append((c, est))
    # 口径透明（2026-12-06 用户反馈#1）：各户型口径的命中面一并返回——
    # 「2房 300 万起只匹配 2 盘」这类结果要让 Agent 能向用户解释并建议放宽
    per_layout = {la: sum(1 for c in pool
                          if (lo is None or round(c["base_price"] * LAYOUT_AREA[la] / 10000) >= lo)
                          and (hi is None or round(c["base_price"] * LAYOUT_AREA[la] / 10000) <= hi))
                  for la in ("1房", "2房", "3房", "不限")}
    age_note = f"、{built_after} 年后建成" if built_after else ""
    # 池规模/覆盖街道从数据派生（2026-12-06 prompt 审计 A1）：prompt 曾硬编码「79 个小区」，
    # 实包已是 92 个/三街道——覆盖声明唯一可信来源是这里，不进静态提示词
    streets = sorted({c["addr_path"].split("区", 1)[-1] for c in full})
    scope_note = (f"估价口径：{layout}（约{area}㎡）{age_note}；各口径命中：1房 {per_layout['1房']} 盘 / "
                  f"2房 {per_layout['2房']} 盘 / 3房 {per_layout['3房']} 盘 / 不限 {per_layout['不限']} 盘；"
                  f"候选池共 {len(full)} 个小区（仅覆盖{'、'.join(streets)}，非全杭州）")
    capped = matched[:MAX_MATCHED_EVAL]
    cands = []
    bulk = getattr(dal, "bulk_mode", None)
    if bulk:                                   # 批量评分走独立预算通道（不吃会话防失控预算）
        with bulk():
            for c, est in capped:
                res = run_checkup(dal, c["key"], {"floor": "", "reno": ""}, profile=profile)
                cands.append({"key": c["key"], "name": c["name"], "addr_path": c["addr_path"],
                              "est_total_wan": est, "score": res["score"], "band": res["band"],
                              "built_span": c["built_span"],
                              "major_count": res["major_count"],
                              "major_flags": [m["name"] for m in res["major_hits"]]})
    else:                                      # 裸 DAL（测试 fixture）：直评
        for c, est in capped:
            res = run_checkup(dal, c["key"], {"floor": "", "reno": ""}, profile=profile)
            cands.append({"key": c["key"], "name": c["name"], "addr_path": c["addr_path"],
                          "est_total_wan": est, "score": res["score"], "band": res["band"],
                          "built_span": c["built_span"],
                          "major_count": res["major_count"],
                          "major_flags": [m["name"] for m in res["major_hits"]]})
    cands.sort(key=lambda x: -(x["score"] if x["score"] is not None else -1))
    sess["candidates"] = cands
    note = f"命中 {len(matched)} 盘" + (f"，仅评估前 {MAX_MATCHED_EVAL} 盘" if len(matched) > MAX_MATCHED_EVAL else "")
    hint = ("低分盘沉底不隐藏；可对任一候选继续做单项体检（先 search_communities 确认）。" + scope_note)
    payload = {"matched": len(matched), "evaluated": len(capped), "note": note, "scope": scope_note,
               "candidates": cands[:top_n], "hint": hint}
    if len(matched) < 3:
        payload["instruction"] = ("匹配过少——如实向用户说明当前口径的匹配面（见 scope），"
                                  "并建议放宽：换户型口径、调整预算或放宽房龄下限，确认后再重新检索")
    return {"ok": True, "for_llm": payload,
            "steps": [], "obs": {"summary": note + f"，Top{top_n} 已返回"}}


def _t_search_candidates_rent(sess, dal, args) -> dict:
    """租房寻房检索（T-R5，Q3 定案：候选 = 模拟挂牌）。

    月租预算/户型过滤在租挂牌池 → 批量租房评分（每套挂牌以其字段为体检补充）→ Top N。
    剧本挂牌（钓鱼/隔断/不在册）不隐藏：随候选返回，低分与风险标注自然沉底。
    公租房/人才公寓命中标 pub_rent（Q7 轻量信息层：标签+申请指引，不做资格判断）。"""
    lo, hi = args.get("rent_min"), args.get("rent_max")
    layout = args.get("layout") or "不限"
    profile = args.get("profile") or sess.get("profile") or "transition"
    if profile not in RENT_PROFILES:
        profile = "transition"
    try:
        top_n = max(1, min(int(args.get("top_n") or 5), 10))
    except (TypeError, ValueError):
        top_n = 5
    pool = dal.rent_listing_pool(None if layout == "不限" else layout)
    matched = [l for l in pool
               if (lo is None or l["rent_offer"] >= lo) and (hi is None or l["rent_offer"] <= hi)]
    per_layout = {}
    for la in ("1房", "2房", "3房", "不限"):
        rows = pool if la == "不限" else [l for l in pool if l["layout"] == la]
        per_layout[la] = sum(1 for l in rows
                             if (lo is None or l["rent_offer"] >= lo)
                             and (hi is None or l["rent_offer"] <= hi))
    streets = sorted({l["street"] for l in pool})
    scope_note = (f"月租口径：{layout}{f' {lo}–{hi} 元/月' if lo or hi else ' 不限'}；"
                  f"各口径命中：1房 {per_layout['1房']} 套 / 2房 {per_layout['2房']} 套 / "
                  f"3房 {per_layout['3房']} 套 / 不限 {per_layout['不限']} 套；"
                  f"在租挂牌池共 {len(pool)} 套（覆盖{'、'.join(streets)}，B类·模拟，"
                  f"待备案表真实替换）")
    capped = matched[:MAX_MATCHED_EVAL]
    cands = []
    bulk = getattr(dal, "bulk_mode", None)

    def _eval(l):
        sup = {"layout": l["layout"], "rent_offer": l["rent_offer"], "rent_reno": l["reno"],
               "rent_appliances": l["appliances"] or "", "rent_agency": l["agency_name"] or "",
               "renter_type": l["renter_type"] or "", "risk_flag": l["risk_flag"] or "",
               "from_listing": True, "floor": "", "reno": ""}
        return run_checkup(dal, l["community"], sup, profile=profile, deal="rent")

    def _row(l, res):
        pub = dal.find_pub_rent(l["name"])
        row = {"key": f"L{l['id']}", "community_key": l["community"], "name": l["name"],
               "addr_path": f"{l['district']}{l['street']}",
               "layout": l["layout"], "area": l["area"], "rent_offer": l["rent_offer"],
               "reno": l["reno"],
               "appliances": l["appliances"], "deposit": l["deposit"],
               "term_months": l["term_months"], "renter_type": l["renter_type"],
               "agency_name": l["agency_name"], "risk_flag": l["risk_flag"],
               "score": res["score"], "band": res["band"],
               "built_span": f"{l['built_from']}–{l['built_to']}",
               "major_count": res["major_count"],
               "major_flags": [m["name"] for m in res["major_hits"]]}
        if pub:
            row["pub_rent"] = True
            row["pub_rent_hint"] = f"公租房小区（{pub[0]['district']}，{pub[0]['households']} 户）——属保障性住房，需资格申请后轮候"
        return row

    if bulk:
        with bulk():
            for l in capped:
                cands.append(_row(l, _eval(l)))
    else:
        for l in capped:
            cands.append(_row(l, _eval(l)))
    cands.sort(key=lambda x: -(x["score"] if x["score"] is not None else -1))
    sess["candidates"] = cands
    note = f"命中 {len(matched)} 套在租房源" + (f"，仅评估前 {MAX_MATCHED_EVAL} 套" if len(matched) > MAX_MATCHED_EVAL else "")
    risky = sum(1 for c in cands if c["risk_flag"])
    payload = {"matched": len(matched), "evaluated": len(capped), "note": note, "scope": scope_note,
               "candidates": cands[:top_n],
               "hint": ("低分/风险盘沉底不隐藏；点选候选后进入单盘体检：search_communities 确认小区，"
                        "再把该挂牌字段（rent_offer/layout/rent_reno/rent_appliances/rent_agency/"
                        "renter_type/risk_flag，from_listing=true）传 compute_checkup。" + scope_note)}
    if risky:
        payload["hint"] += f"（候选含 {risky} 套风险标注盘——钓鱼低价/隔断/机构不在册，呈现时如实警示）"
    if len(matched) < 3:
        payload["instruction"] = ("匹配过少——如实向用户说明当前口径的匹配面（见 scope），"
                                  "并建议放宽：换户型口径或调整月租预算，确认后再重新检索")
    return {"ok": True, "for_llm": payload,
            "steps": [], "obs": {"summary": note + f"，Top{top_n} 已返回"}}


def _t_finish(sess, dal, args) -> dict:
    text = (args.get("summary") or "").strip() or "本轮服务完成。"
    sess["finished"] = True
    return {"ok": True, "finished": True, "for_llm": {"done": True},
            "steps": [{"type": "finish", "text": text}], "obs": {"summary": text[:60]}}


def _t_switch_deal(sess, dal, args) -> dict:
    """模式切换（T-F2 无感切换）：会话 deal 翻面 + deal 味漏斗状态清空。
    分层惯例同 finish——工具只翻状态，轮控制（系统提示词重写/固定模板收轮/deal.switched
    事件）在 runtime：工具层不 import prompt（prompt 反向依赖 tools 的常量，会成环）。
    实体锚 confirmed 保留：小区在买/租两侧共享，翻面后无需重新消歧。"""
    d = args.get("deal")
    if d not in ("buy", "rent"):
        return _err("deal 必须是 buy 或 rent")
    zh = "租房" if d == "rent" else "买房"
    if sess.get("deal", "buy") == d:
        return {"ok": True, "for_llm": {"note": f"会话已处于{zh}模式，无需切换；继续按{zh}流程服务。"},
                "steps": [], "obs": {"summary": f"已在{zh}模式（未切换）"}}
    sess["deal"] = d
    f = sess.setdefault("funnel", {})
    f["pending_candidates"] = []
    f["rings_evidenced"] = []
    f["checkup_result"] = None
    sess["candidates"] = []
    return {"ok": True, "switched": d,
            "for_llm": {"note": f"已切换到{zh}模式；本轮将立即收束，由固定话术引导用户继续。"},
            "steps": [], "obs": {"summary": f"已切换到{zh}模式"}}


# ---- 注册表与执行入口 ----

_HANDLERS = {
    "list_tables": _t_list_tables,
    "get_table_schema": _t_get_table_schema,
    "search_communities": _t_search_communities,
    "query_data": _t_query_data,
    "compute_checkup": _t_compute_checkup,
    "make_report": _t_make_report,
    "ask_human": _t_ask_human,
    "search_candidates": _t_search_candidates,
    "finish": _t_finish,
    "switch_deal": _t_switch_deal,
}


def execute(sess: dict, dal, tc: dict) -> dict:
    """执行一次工具调用（硬漏斗/护栏异常都在这里收敛为可观察的失败结果）。"""
    name, args = tc.get("name", ""), tc.get("arguments") or {}
    handler = _HANDLERS.get(name)
    if handler is None:
        return _err(f"未知工具：{name}（可用工具见系统提示词）")
    try:
        return handler(sess, dal, args)
    except GuardError as e:                       # 护栏熔断：转为失败观察，运行时强制收轮
        return {"ok": False, "guard_trip": str(e),
                "for_llm": {"ok": False, "error": f"护栏熔断：{e}"},
                "steps": [], "obs": {"summary": f"护栏熔断：{e}"}}


# ---- OpenAI function-calling schema（喂给 LLM 的工具面） ----

_SCHEMAS = [
    ("list_tables", "列出数据目录中的表（可按环/关键词过滤）。in_pack=False 的表是数据缺口。",
     {"type": "object", "properties": {
         "ring": {"type": "string", "enum": list(ALL_RINGS), "description": "按四环过滤（可选）"},
         "keyword": {"type": "string", "description": "表名关键词（可选）"}}}),
    ("get_table_schema", "查看某张表的字段结构与来源元数据。",
     {"type": "object", "required": ["table_code"],
      "properties": {"table_code": {"type": "string", "description": "表代码，如 WC_LD"}}}),
    ("search_communities", "按小区名/地址检索小区（实体消歧专用入口）。唯一命中自动确认为体检对象；多候选须让用户点选。",
     {"type": "object", "required": ["query"],
      "properties": {"query": {"type": "string", "description": "小区名或地址片段"}}}),
    ("query_data", "按结构化过滤条件读一张已入包的表（禁 SQL）。涉小区的表需 filters.community；信用环表可用 filters.dev_key。",
     {"type": "object", "required": ["table_code"],
      "properties": {"table_code": {"type": "string"},
                     "filters": {"type": "object", "description": "如 {\"community\": \"xjb\"} / {\"dev_key\": \"D01\"}",
                                 "properties": {"community": {"type": "string"},
                                               "dev_key": {"type": "string"},
                                               "name_like": {"type": "string"},
                                               "since_year": {"type": "integer"}}}}}),
    ("compute_checkup", "对已确认小区跑确定性体检评分（分值唯一来源）。楼层/装修/朝向/采光/通风只能传用户的原话。"
     "租房会话（deal=rent）另收房源级参数：rent_offer/layout/rent_reno/rent_appliances 只传挂牌或用户原话；profile 用租客画像。",
     {"type": "object",
      "properties": {"floor": {"type": "string", "description": "层/总层数，如 6/18（用户原话，可空）"},
                     "reno": {"type": "string", "description": "装修水平（用户原话，可空；租房会话优先用 rent_reno 档位）"},
                     "orientation": {"type": "string", "description": "朝向，如 南 / 南北 / 东南（用户原话，可空）"},
                     "daylight": {"type": "string", "description": "采光自评 1-10 或 好/中/差（用户原话，可空）"},
                     "ventilation": {"type": "string", "description": "通风自评 1-10 或 好/中/差（用户原话，可空）"},
                     "profile": {"type": "string",
                                 "enum": ["default", "first_need", "improve", "invest",
                                          "transition", "quality", "commuter", "family"],
                                 "description": "购房会话用 first_need 族；租房会话用 transition/quality/commuter/family 族"},
                     "rent_offer": {"type": "integer", "description": "租房：月租报价 元/月（挂牌价或用户报价原值）"},
                     "layout": {"type": "string", "enum": ["1房", "2房", "3房"], "description": "租房：体检房源户型"},
                     "rent_reno": {"type": "string", "enum": ["毛坯", "简装", "精装", "豪装"], "description": "租房：装修档（挂牌档位或用户原话归档）"},
                     "rent_appliances": {"type": "string", "description": "租房：家电清单（挂牌或用户原话，逗号分隔，如 空调,洗衣机,冰箱）"},
                     "rent_agency": {"type": "string", "description": "租房：出租机构名（中介/品牌公寓；个人直租留空）"},
                     "renter_type": {"type": "string", "enum": ["个人直租", "中介", "品牌公寓"], "description": "租房：出租方类型"},
                     "risk_flag": {"type": "string", "description": "租房：挂牌风险标注（rent_anomaly/partition/unregistered_agency，来自 RENT_LISTING 行，无则空）"},
                     "from_listing": {"type": "boolean", "description": "租房：本房源信息是否来自挂牌表（区别于用户自述）"}}}),
    ("make_report", "生成体检报告（硬漏斗：四环各≥1次取证 + 已评分）。分值全部引用 compute_checkup 归档结果。",
     {"type": "object",
      "properties": {"narrative": {"type": "string", "description": "报告人话总结（不得新增数字/事实）"},
                     "user_notes": {"type": "array", "description": "用户口述补充的其他情况（查表缺口时问到的），逐条 {topic, note}；只整理用户原话，不加推断",
                                    "items": {"type": "object",
                                              "properties": {"topic": {"type": "string", "description": "主题，如 物业体验"},
                                                             "note": {"type": "string", "description": "用户原话要点"}}}}}}),
    ("ask_human", "向用户提问/要补充信息（可带结构化选项）。用户点选选项即视为确认；发出后本轮挂起。"
     "寻房开场用 multi=true 的关注主题多选卡定调（选项 id 用主题键）；常规提问可带 topic 标注所属主题（跳过降频由后端计数）。",
     {"type": "object", "required": ["text"],
      "properties": {"text": {"type": "string"},
                     "options": {"type": "array", "description": "结构化选项（消歧时 id 用候选 key）",
                                 "items": {"type": "object", "required": ["id", "label"],
                                           "properties": {"id": {"type": "string"},
                                                          "label": {"type": "string"},
                                                          "sublabel": {"type": "string"}}}},
                     "kind": {"type": "string", "description": "disambiguation/floor/reno/hunt_pref/topics（可选）"},
                     "topic": {"type": "string", "description": "本问所属关注主题键（commute/finance/environment/layout/support，可选）"},
                     "multi": {"type": "boolean", "description": "多选卡（关注主题定调用）"},
                     "input_hint": {"type": "string", "description": "自由输入提示，如 如 6/18（层/总层数）"}}}),
    ("search_candidates", "寻房检索：按预算/户型/房龄过滤候选池并批量四环评分，返回 Top N。"
     "购房会话用 budget_min/max（万）；租房会话用 rent_min/max（元/月）——候选为在租挂牌级"
     "（含家电/押付/租期/风险标注，公租房命中带 pub_rent 标签）。",
     {"type": "object",
      "properties": {"budget_min": {"type": "integer", "description": "购房：预算下限（万）"},
                     "budget_max": {"type": "integer", "description": "购房：预算上限（万，可空=不限）"},
                     "rent_min": {"type": "integer", "description": "租房：月租下限（元/月）"},
                     "rent_max": {"type": "integer", "description": "租房：月租上限（元/月，可空=不限）"},
                     "layout": {"type": "string", "enum": ["1房", "2房", "3房", "不限"]},
                     "built_after": {"type": "integer", "description": "房龄下限（建成起始年，如 2015=只要2015年后；用户没提房龄就不传）"},
                     "profile": {"type": "string"},
                     "top_n": {"type": "integer", "description": "返回条数，默认 5，≤10"}}}),
    ("finish", "目标达成时收尾：给出简短总结，结束本轮目标。",
     {"type": "object", "properties": {"summary": {"type": "string"}}}),
    ("switch_deal", "用户明确表达要切换买房/租房模式时调用（如买房会话里说「不买了，我想租房」，"
     "或租房会话里说「还是想买房」）。模糊表述（如「买还是租划算？」）不是切换意图，不要调用。",
     {"type": "object", "required": ["deal"],
      "properties": {"deal": {"type": "string", "enum": ["buy", "rent"], "description": "目标模式"}}}),
]


def schemas() -> list[dict]:
    return [{"type": "function",
             "function": {"name": n, "description": d, "parameters": p}}
            for n, d, p in _SCHEMAS]
