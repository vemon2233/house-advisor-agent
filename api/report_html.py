"""打印友好 HTML 导出（报告接口的 export 端点）。

无 emoji、无外部资源、无框架——浏览器「打印 → 另存 PDF」即可归档。
报告结构（V2 唯一渲染实现）：总分与计算链 → 重大项置顶 → 四环 → 指标明细 → 来源/缺口 → 免责。
"""

from datapack.meta import SEED


def _esc(s) -> str:
    return (str(s) if s is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _score_txt(e) -> str:
    if e["n_type"] == "gap":
        return "—（缺口）"
    if e["n_type"] == "na":
        return "—（不适用）"
    return f"{e['score']:g}/{e['max']:g}"


# 赛事合规落款（花盆反馈二轮用户裁定 2026-12-07）：使用平台数据需注明来源与下载日期
ATTRIBUTION = "数据来源：浙江省数据开放平台（下载日期 2026-12-04）"


def render_html(res, tables_meta) -> str:
    com = res["community"]
    deal = res.get("deal", "buy")
    deal_zh = "租房" if deal == "rent" else "购房"
    lv = res.get("listing_view") or {}
    listing_html = ""
    if deal == "rent":
        lv_rows = [
            ("户型", lv.get("layout") or "—"),
            ("月租报价", f"{lv.get('rent_offer') or '—'} 元/月" if lv.get("rent_offer") else "—"),
            ("装修", lv.get("reno") or "—"),
            ("家电", lv.get("appliances") or "—"),
            ("出租方", (lv.get("renter_type") or "—") + (f"（{lv['agency']}）" if lv.get("agency") else "")),
            ("信息来源", "挂牌表（含风险标注）" if lv.get("from_listing") else "用户自述"),
        ]
        lv_trs = "\n".join(f"<tr><td>{_esc(k)}</td><td>{_esc(v)}</td></tr>" for k, v in lv_rows)
        listing_html = (f"<h2>房源面（用户体检对象）</h2>"
                        f"<table><tr><th>项</th><th>值</th></tr>{lv_trs}</table>")
        cl = res.get("landlord_checklist") or []
        if cl:
            cl_li = "\n".join(f"<li><b>{_esc(x['topic'])}</b>：{_esc(x['note'])}</li>" for x in cl)
            listing_html += (f"<h2>房东核查清单（参谋提示，不打分）</h2>"
                             f"<p class=\"meta\">个人出租人不适用机构名录核查——签约前逐项核对：</p>"
                             f"<ul>{cl_li}</ul>")
    elif lv:
        # 购房版房源面（T-R6：一等公民直出，缺项如实「未补充」）
        lv_rows = [
            ("楼层", lv.get("floor") or "未补充"),
            ("装修", lv.get("reno") or "未补充"),
            ("朝向", lv.get("orientation") or "未补充"),
            ("采光", lv.get("daylight") or "未补充"),
            ("通风", lv.get("ventilation") or "未补充"),
        ]
        lv_trs = "\n".join(f"<tr><td>{_esc(k)}</td><td>{_esc(v)}</td></tr>" for k, v in lv_rows)
        listing_html = (f"<h2>房源面（用户补充）</h2>"
                        f"<table><tr><th>项</th><th>值</th></tr>{lv_trs}</table>")
    rows_meta = "\n".join(
        f"<tr><td>{_esc(t['table_name'])}（{_esc(t['table_code'])}）</td><td>{_esc(t['provider'])}</td>"
        f"<td>{t['rows_orig']:,}</td><td>{_esc(t['cls'])}类</td><td>{st}</td></tr>"
        for t, st in tables_meta)

    major = "\n".join(
        f"<li><b>{_esc(m['name'])}</b> · {_esc(m['ring_name'])}环 · 给 {m['score']:g}/{m['max']:g} 分"
        f" —— {_esc(m['note'])}</li>"
        for m in res["major_hits"]) or "<li>无</li>"

    # T-G4 花盆反馈⑩：三列瘦身（指标|给分/满分|说明）——规则 ID 与逐行来源整体移除，
    # 溯源保留在 App 内明细与尾部数据来源汇总表
    ring_secs = []
    for r in res["rings"]:
        head = (f"{_esc(r['name'])}环 · 数据不足（覆盖率 {r['coverage']:.0%}，退出计分）" if r["insufficient"]
                else f"{_esc(r['name'])}环 · {r['score']:g}/{r['max']:g}（{r['rate']}%）")
        trs = "\n".join(
            f"<tr><td>{_esc(e['name'])}</td><td>{_esc(_score_txt(e))}</td><td>{_esc(e['note'])}</td></tr>"
            for e in r["entries"])
        ring_secs.append(f"<h3>{head}</h3><table><tr><th>指标</th><th>给分/满分</th>"
                         f"<th>说明</th></tr>{trs}</table>")
    rings_html = "\n".join(ring_secs)

    chain = (f"得分率 = {res['total_score']:g} / {res['total_max']:g}（已核项满分，缺失项退出分子分母）"
             + (f" → {res['raw_score']} 分 × 重大系数 {res['major_factor']}×{res['major_count']} = <b>{res['score']} 分</b>"
                if res["major_count"]
                else f" → <b>{res['score']} 分</b>"))
    ring_chain = " → ".join(f"{_esc(r['name'])} {('数据不足' if r['insufficient'] else str(r['rate']) + '%')}"
                            for r in res["rings"])
    # R1 实测回灌：导出 HTML 缺参谋总结（narrative）——月供估算等关键口径只在 JSON 里
    narrative_html = (f'<h2>参谋总结</h2><p style="white-space:pre-wrap">{_esc(res.get("narrative") or "")}</p>'
                      if res.get("narrative") else "")

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{deal_zh}体检报告 · {_esc(com['name'])}</title>
<style>
  body{{font-family:"PingFang SC","Microsoft YaHei",sans-serif;max-width:760px;margin:24px auto;
       color:#1f2937;line-height:1.6;padding:0 16px}}
  h1{{font-size:22px}} h2{{font-size:18px;border-bottom:2px solid #16a34a;padding-bottom:4px}}
  h3{{font-size:15px;margin-bottom:4px}}
  table{{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0 20px}}
  th,td{{border:1px solid #d1d5db;padding:4px 8px;text-align:left;vertical-align:top}}
  th{{background:#f3f4f6}}
  tr{{page-break-inside:avoid}}   /* T-G4 打印适配：行不跨页断裂 */
  td:first-child{{width:22%}} td:nth-child(2){{width:18%;white-space:nowrap}}
  .chain{{background:#f0fdf4;border:1px solid #bbf7d0;padding:8px 12px;border-radius:6px;font-size:14px}}
  .meta{{color:#6b7280;font-size:13px}}
  .disclaimer{{font-size:12px;color:#6b7280;border-top:1px solid #e5e7eb;padding-top:8px}}
  @media print{{body{{margin:0}}}}
</style></head><body>
<h1>{deal_zh}体检报告 · {_esc(com['name'])}（{_esc(com['street'])}）</h1>
<p class="meta">体检对象：{_esc(com['name'])} · {_esc(com['buildings'])} 栋 · {_esc(com['built_from'])}–{_esc(com['built_to'])} 年建成
　用户补充：楼层 {_esc(res['supplement'].get('floor') or '—')}　装修 {_esc(res['supplement'].get('reno') or '—')}
　画像：{_esc(res['profile'])}　数据包：v0 画像锚（seed {SEED}）</p>
{listing_html}
<h2>总分：{res['score']}/100（{_esc(res['band'])}）</h2>
<p class="chain">{chain}</p>
<h2>重大失分项（置顶，每项对总分 ×{res['major_factor']}）</h2>
<ul>{major}</ul>
<h2>四环得分率链</h2>
<p class="chain">{ring_chain}</p>
{narrative_html}
<h2>分值明细</h2>
{rings_html}
<h2>数据来源与缺口</h2>
<table><tr><th>表</th><th>提供方</th><th>原表量</th><th>类</th><th>v0 状态</th></tr>{rows_meta}</table>
<p class="disclaimer">{ATTRIBUTION}<br />本报告基于公开政务数据表结构与界面标注的模拟数据（v0 画像锚）生成。总分为得分率
（Σ给分 ÷ 已核项满分，缺失项退出分子分母不惩罚），由确定性规则计算（LLM 不打分）。开发商与处罚记录均为
虚构主体（模拟），不指向任何真实企业。参谋不决策：本报告不构成{deal_zh}建议。合同类数据仅使用聚合统计。</p>
</body></html>
"""
