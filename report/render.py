"""markdown 报告渲染（v4：得分率制）——结构：
总分（得分率 + 已核满分）→ 重大项置顶 → 四环得分率链 → 失分明细（给分/满分 + 来源标签）→ 数据来源/缺口 → 免责。"""

from datetime import date

from datapack.meta import SEED, TABLE_BY_CODE, entry_label


def _src(i):
    return entry_label(i["source"], i["n_type"], i["table_code"])


def _score_txt(e):
    if e["n_type"] == "gap":
        return "—（缺口）"
    if e["n_type"] == "na":
        return "—（不适用）"
    return f"{e['score']:g}/{e['max']:g}"


def render(res) -> str:
    com = res["community"]
    lines = []
    lines.append(f"# 购房体检报告 · {com['name']}（{com['street']}）")
    lines.append("")
    lines.append(f"- 日期：{date.today().isoformat()}　数据包：v0 画像锚（seed {SEED}）　画像：{res['profile']}（首套刚需）")
    lines.append(f"- 体检对象：{com['name']} · {com['buildings']} 栋 · {com['built_from']}–{com['built_to']} 年建成"
                 f"　用户补充：楼层 {res['supplement'].get('floor', '—')}　装修 {res['supplement'].get('reno', '—')}")
    lines.append("")

    # 总分（得分率 × 重大系数）
    lines.append(f"## 总分：{res['score']}/100（{res['band']}）")
    lines.append("")
    head = f"得分率 = {res['total_score']:g} / {res['total_max']:g}（已核项满分，缺失项退出分子分母）"
    if res["major_count"]:
        lines.append(f"{head} → {res['raw_score']} 分 × 重大系数 {res['major_factor']}×{res['major_count']}"
                     f" = **{res['score']} 分**")
    else:
        lines.append(f"{head} → **{res['score']} 分**")
    lines.append("")

    # 重大项置顶
    if res["major_hits"]:
        lines.append(f"## 重大失分项（置顶，每项对总分 ×{res['major_factor']}）")
        for e in res["major_hits"]:
            lines.append(f"- {e['name']} · {e['ring_name']}环 · 给 {e['score']:g}/{e['max']:g} 分 · "
                         f"规则 {e['rule_id']} —— {e['note']}")
        lines.append("")

    # 四环得分率链
    chain = " → ".join(
        f"{r['name']} {('数据不足' if r['insufficient'] else str(r['rate']) + '%')}" for r in res["rings"])
    lines.append(f"## 四环得分率链：{chain}")
    lines.append("")

    # 分值明细（按环分组）
    for r in res["rings"]:
        head = (f"{r['name']}环 · 数据不足（覆盖率 {r['coverage']:.0%}，退出计分）" if r["insufficient"]
                else f"{r['name']}环 · {r['score']:g}/{r['max']:g}（{r['rate']}%）")
        lines.append(f"### {head}")
        lines.append("")
        lines.append("| 指标 | 给分/满分 | 规则 | 来源 | 说明 |")
        lines.append("|---|---|---|---|---|")
        for e in r["entries"]:
            lines.append(f"| {e['name']} | {_score_txt(e)} | {e['rule_id']} | {_src(e)} | {e['note']} |")
        lines.append("")

    # 数据来源与缺口
    lines.append("## 数据来源与缺口")
    lines.append("")
    lines.append("| 表 | 提供方 | 原表量 | 类 | v0 状态 |")
    lines.append("|---|---|---|---|---|")
    for t in TABLE_BY_CODE.values():
        st = "已入包·画像待校准" if t["in_pack"] and t.get("pending") else ("已入包·模拟" if t["in_pack"] else "**缺口**")
        lines.append(f"| {t['name']}（{t['code']}） | {t['provider']} | {t['rows_orig']:,} | {t['cls']} | {st} |")
    lines.append("")

    lines.append("## 免责声明")
    lines.append("")
    lines.append("本报告基于公开政务数据表结构与**界面标注的模拟数据（v0 画像锚）**生成。总分为得分率"
                 "（Σ给分 ÷ 已核项满分，缺失项退出分子分母不惩罚），由确定性规则计算（LLM 不打分）。"
                 "开发商与处罚记录均为虚构主体（模拟），不指向任何真实企业。参谋不决策：本报告不构成购房建议。"
                 "合同类数据仅使用聚合统计，不涉及个体记录。")
    return "\n".join(lines) + "\n"
