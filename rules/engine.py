"""规则引擎（v4，2026-12-05：得分率制/占比制）。

- 每指标 = (给分, 满分)，最终分值 = 基础值 × (环权重/25)（画像作用于满分分配）。
- 环（诊断分组）：环得分率 = Σ给分 / Σ满分（仅有值项）；覆盖率 <50% → 「数据不足」整环退出计分。
- 总分 = Σ给分 / Σ满分 × 100（仅有值项）——缺失/不适用同时退出分子分母，结构内建不惩罚。
- 重大项（大满分给 0：严重处罚/预售证注销或无证在售/山洪高风险/物业D/无资质）置顶展示。
- 档位（纯文字）：≥85 良好 / ≥70 需重点核实 / ≥55 风险较多 / <55 高风险。
"""

import json

from api.paths import runtime_root
from rules import indicators, indicators_rent

CONF = json.loads((runtime_root() / "config" / "weights.json").read_text(encoding="utf-8"))
# 租房版画像权重（T-R3）：独立配置——购房基线不受租房侧调权波及
CONF_RENT = json.loads((runtime_root() / "config" / "weights_rent.json").read_text(encoding="utf-8"))


def _band(pct):
    for b in CONF["bands"]:
        if pct >= b["min"]:
            return b["label"]
    return CONF["bands"][-1]["label"]


def run_checkup(dal, community_key, supplement, profile="first_need", today_year=2026,
                deal="buy"):
    """确定性体检评分（购房/租房共用引擎，T-R3 起 deal 分叉指标族与画像权重）。

    - deal="buy"：indicators.all_indicators + weights.json（既有行为，字节不变）；
    - deal="rent"：indicators_rent.all_indicators_rent + weights_rent.json
      （四画像 transition/quality/commuter/family，未知名回落 default）。"""
    com = dal.get_community(community_key)
    if deal == "rent":
        inds = indicators_rent.all_indicators_rent(dal, com, supplement, today_year)
        conf = CONF_RENT
        weights = conf["profiles"].get(profile, conf["profiles"]["default"])
    else:
        inds = indicators.all_indicators(dal, com, supplement, today_year)
        conf = CONF
        weights = conf["profiles"][profile]
    factor = lambda ring: weights[ring] / conf["weight_norm"]  # noqa: E731

    entries = []
    for i in inds:
        f = factor(i["ring"])
        entries.append({**i, "ring_name": conf["ring_names"][i["ring"]],
                        "score": round(i["score"] * f, 1), "max": round(i["max"] * f, 1)})

    rings = []
    for ring in conf["ring_order"]:
        r_inds = [e for e in entries if e["ring"] == ring]
        # 覆盖率衡量**政务数据源**可得性：用户可选补充（source=USER）未答不是数据缺口，
        # 不计入分母——否则可选问项越多、环越容易被误判「数据不足」退出计分（2026-12-05）
        denom = [e for e in r_inds if e["n_type"] != "na"
                 and not (e["n_type"] == "gap" and e["source"] == "USER")]
        covered = [e for e in denom if e["n_type"] != "gap"]
        coverage = len(covered) / len(denom) if denom else 1.0
        insufficient = coverage < conf["coverage_gray_threshold"]
        s = sum(e["score"] for e in covered)
        m = sum(e["max"] for e in covered)
        rings.append({"ring": ring, "name": conf["ring_names"][ring], "entries": r_inds,
                      "score": None if insufficient else s, "max": None if insufficient else m,
                      "rate": None if (insufficient or not m) else round(s / m * 100),
                      "coverage": coverage, "insufficient": insufficient})

    tot_s = sum(r["score"] for r in rings if not r["insufficient"])
    tot_m = sum(r["max"] for r in rings if not r["insufficient"])
    raw_pct = round(tot_s / tot_m * 100) if tot_m else None

    # 失分项（丢失满分排序）与重大项
    losses = sorted([e for e in entries if e["n_type"] == "" and e["max"] - e["score"] > 0],
                    key=lambda e: -(e["max"] - e["score"]))
    major_hits = [e for e in losses if e["major"]]

    # 乘法惩罚：每个重大项对得分率总分 ×major_factor（雷越多折越多）
    mf = conf.get("major_factor", 0.8)
    score = raw_pct if raw_pct is None else round(raw_pct * mf ** len(major_hits))

    return {"community": com, "profile": profile, "deal": deal, "rings": rings,
            "score": score, "band": _band(score) if score is not None else "—",
            "raw_score": raw_pct, "major_factor": mf, "major_count": len(major_hits),
            "total_score": round(tot_s, 1), "total_max": round(tot_m, 1),
            "full_max": 100.0, "losses": losses, "major_hits": major_hits,
            "supplement": supplement}
