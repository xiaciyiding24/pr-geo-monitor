# -*- coding: utf-8 -*-
"""Word 报告组装：12 板块图文报告（封面/摘要/方法/搜索引擎/权威媒体/财经媒体/自媒体/AI-GEO/情感/量化/优化方案/附录）。"""
import os

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import RGBColor

import doc_style as ds
import ai_prober
from common import now_iso, today_str, xml_safe
from docx.shared import Pt

STATUS_CN = {"hit": "命中", "partial": "部分/疑似", "miss": "未命中",
             "error": "渠道异常", "skipped": "跳过"}
SENT_CN = {"positive": "正面", "neutral": "中性", "negative": "负面"}
_NUMS = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二", "十三"]


def _num(n):
    return _NUMS[n - 1] if 1 <= n <= len(_NUMS) else str(n)


def _group_channels(channels, group):
    return [c for c in channels if c.get("group") == group]


def build_report(run_data, out_path):
    """run_data: {target, channels, metrics, charts, strategy, history} → 生成 Word。
    v1.3：章节编号动态化（地区媒体层存在时插入一级章节并顺延后续编号）。"""
    doc = ds.new_doc()
    t = run_data["target"]
    m = run_data.get("metrics", {})
    charts = run_data.get("charts") or {}
    strategy = run_data.get("strategy") or []
    history = run_data.get("history") or []
    tier3_channels = _group_channels(run_data["channels"], "tier3")
    _sec = [0]

    def _h(title, level=1, page_break=False):
        _sec[0] += 1
        ds.add_heading(doc, f"{_num(_sec[0])}、{title}", level=level, page_break=page_break)
        return _sec[0]

    # ---------- 1 封面 ----------
    for _ in range(5):
        doc.add_paragraph()
    ds.add_para(doc, "网络公关新闻稿与 GEO 监控报告", size=26, bold=True, cn="黑体",
                color=ds.BLUE, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, space_after=14)
    ds.add_para(doc, t.get("title") or "（未提供标题）", size=15, bold=True,
                align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, space_after=8)
    if t.get("url"):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        ds.add_hyperlink(p, "原文链接", t["url"], size=10.5)
    ds.add_para(doc, f"监控对象关键词：{'、'.join(t.get('keywords') or []) or '（未提供）'}",
                size=11, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False)
    ds.add_para(doc, f"报告生成时间：{now_iso()}", size=11,
                align=WD_ALIGN_PARAGRAPH.CENTER, indent=False)
    ds.add_para(doc, "pr-geo-monitor skill 自动生成", size=10, color=ds.GRAY,
                align=WD_ALIGN_PARAGRAPH.CENTER, indent=False)
    doc.add_page_break()

    # ---------- 2 目录 ----------
    ds.add_heading(doc, "目录", level=1)
    ds.add_toc(doc)
    doc.add_page_break()

    # ---------- 3 执行摘要 ----------
    sec_summary = _h("执行摘要", page_break=True)
    groups = m.get("groups", {})
    geo = m.get("geo", {})
    sent = m.get("sentiment", {})
    spread = m.get("spread", {})
    total = spread.get("total_mentions", 0)
    lines = []
    for g in ("search", "tier1", "tier2", "tier3", "social", "ai"):
        d = groups.get(g)
        if d:
            lines.append(f"{d['label']}：有效渠道 {d['effective']}/{d['total']}，"
                         f"命中 {d['hit']} + 部分 {d['partial']}，覆盖率 {d['rate']*100:.0f}%")
    ss = m.get("spread_score") or {}
    if ss:
        lines.append(f"传播综合分：{ss.get('overall', 0)}/100（收录率 {ss.get('cov_rate',0)*100:.0f}% / "
                     f"国内GEO {ss.get('geo_rate',0)*100:.0f}% / 提及 {ss.get('mentions',0)} 条）")
    ds.add_bullets(doc, lines)
    cn_g, intl_g = geo.get("cn", {}), geo.get("intl", {})
    ds.add_para(doc, f"GEO 检测（AI 平台）：国内 {cn_g.get('hit',0)} 命中 / "
                     f"{cn_g.get('partial',0)} 部分 / {cn_g.get('miss',0)} 未命中"
                     f"（另有 {cn_g.get('error',0)+cn_g.get('skipped',0)} 家渠道受限）；"
                     f"国际 {intl_g.get('hit',0)}/{intl_g.get('partial',0)}/{intl_g.get('miss',0)}"
                     f"（{intl_g.get('error',0)+intl_g.get('skipped',0)} 家不可达跳过）。"
                     f"国内 GEO 命中率 {cn_g.get('hit_rate',0)*100:.0f}%。")
    dist = sent.get("distribution", {})
    ds.add_para(doc, f"全网提及共 {total} 条；情感分布：正面 {dist.get('positive',0)} / "
                     f"中性 {dist.get('neutral',0)} / 负面 {dist.get('negative',0)}。")
    alarms = sent.get("alarms", [])
    if alarms:
        ds.add_para(doc, f"⚠ 负面预警：检测到 {len(alarms)} 条疑似负面/风险提及，详见情感与舆情章节。",
                    size=12, bold=True, color=ds.RED)
    if strategy:
        p0 = [s for s in strategy if s.get("priority") == "P0"]
        ds.add_para(doc, f"优化方案共 {len(strategy)} 项（P0 紧急 {len(p0)} 项），详见末章推广优化方案。")
    sec_summary = _sec[0]  # noqa: F841（保留章节号引用变量，供后续扩展）

    # ---------- 4 检测方法与渠道说明 ----------
    _h("检测方法与渠道健康度")
    ds.add_para(doc, "本报告采用『指纹句提问法』进行 GEO 检测：从原文提取独特指纹句与可验证关键数字，"
                     "以模拟真人的方式在各大 AI 平台提问，通过比对回答中的标题与关键数字判定三值命中"
                     "（命中=标题与关键数字相符；部分=疑似同源通稿变体或数据不全；未命中=明确检索不到）。"
                     "同时以纯知识对照题区分『训练语料收录』与『联网检索可达』。")
    health = m.get("health", [])
    if health:
        ds.add_heading(doc, "渠道受限说明（如实披露）", level=2)
        rows = [[h["channel"], STATUS_CN.get(h["status"], h["status"]), h["note"][:70]] for h in health]
        ds.add_table(doc, ["渠道", "状态", "原因/说明"], rows, col_widths=[3.2, 2.2, 10.0])
    else:
        ds.add_para(doc, "本轮全部渠道均正常执行，无异常。")
    # 指纹句展示
    if t.get("fingerprints"):
        ds.add_heading(doc, "本轮使用的指纹句（节选）", level=2)
        ds.add_bullets(doc, [f[:80] for f in t["fingerprints"][:3]])
        ds.add_bullets(doc, [f"关键数字事实：{f[:60]}" for f in (t.get("key_facts") or [])[:3]])

    # ---------- 5 搜索引擎收录 ----------
    _h("搜索引擎收录检测", page_break=True)
    _render_channels(doc, _group_channels(run_data["channels"], "search"),
                     ["引擎", "状态", "条数", "说明"], col_widths=[3.0, 2.4, 1.6, 8.8])
    if charts.get("coverage_bar"):
        ds.add_figure(doc, charts["coverage_bar"], "图1 各渠道层收录/命中率")
    _render_items_table(doc, _group_channels(run_data["channels"], "search"),
                        "主要收录结果", max_rows=12)

    # ---------- 6 全国权威媒体 ----------
    t1_channels = _group_channels(run_data["channels"], "tier1")
    _h(f"全国权威媒体收录（{len(t1_channels)} 家）", page_break=True)
    _render_channels(doc, t1_channels,
                     ["媒体", "状态", "条数", "说明"], col_widths=[3.4, 2.2, 1.6, 9.6])
    _render_items_table(doc, t1_channels,
                        "权威媒体收录明细（点击标题可跳转）", max_rows=15)

    # ---------- 7 垂直财经媒体 ----------
    t2_channels = _group_channels(run_data["channels"], "tier2")
    _h(f"垂直财经媒体收录（{len(t2_channels)} 家）", page_break=True)
    _render_channels(doc, t2_channels,
                     ["媒体", "状态", "条数", "说明"], col_widths=[3.4, 2.2, 1.6, 9.6])
    _render_items_table(doc, t2_channels,
                        "财经媒体收录明细（点击标题可跳转）", max_rows=15)

    # ---------- 7.5 地区主流媒体（v1.3，--regions 启用时才出现，后续章节编号顺延） ----------
    if tier3_channels:
        _h(f"地区主流媒体收录（{len(tier3_channels)} 家）", page_break=True)
        _render_channels(doc, tier3_channels,
                         ["媒体", "状态", "条数", "说明"], col_widths=[3.4, 2.2, 1.6, 9.6])
        _render_items_table(doc, tier3_channels,
                            "地区媒体收录明细（点击标题可跳转）", max_rows=15)

    # ---------- 8 自媒体平台 ----------
    social = _group_channels(run_data["channels"], "social")
    _h(f"自媒体平台传播（{len(social)} 平台）", page_break=True)
    _render_social_channels(doc, social)
    if charts.get("mentions_bar"):
        ds.add_figure(doc, charts["mentions_bar"], "图2 各渠道层提及条数")
    _render_items_table(doc, social, "自媒体提及明细", max_rows=15)
    # 站内直搜截图（v1.1：真实浏览器检索结果佐证，缺图自动降级不报错）
    shot_channels = [c for c in social if c.get("screenshot") and os.path.exists(c["screenshot"])]
    if shot_channels:
        ds.add_heading(doc, "站内直搜检索截图", level=2)
        for c in shot_channels:
            ds.add_figure(doc, c["screenshot"], f"{c['channel_name']} 站内搜索截图", width_cm=13.5)

    # ---------- 9 AI 平台 GEO ----------
    ai_channels = _group_channels(run_data["channels"], "ai")
    _h(f"AI 平台 GEO 检测矩阵（{len(ai_channels)} 家）", page_break=True)
    rows = []
    for c in ai_channels:
        v = c.get("verdict") or {}
        facts_n = len(v.get("facts_hit", [])) + len(v.get("facts_missed", []))
        cite = c.get("citation") or ""
        cite_cn = ai_prober.CITATION_CN.get(cite, "—") if cite else "—"
        if c.get("status") not in ("hit", "partial"):
            cite_cn = "—"
        rows.append([c["channel_name"], "国内" if c.get("region") == "cn" else "国际",
                     STATUS_CN.get(c.get("status"), c.get("status")),
                     f"{len(v.get('facts_hit', []))}/{facts_n}" if facts_n else "—",
                     cite_cn,
                     (v.get("evidence") or c.get("note", ""))[:60]])
    ds.add_table(doc, ["AI平台", "区域", "判定", "关键数字", "引用溯源", "证据摘录/说明"], rows,
                 col_widths=[2.4, 1.2, 1.8, 1.6, 2.4, 6.4])
    cite_dist = (m.get("geo", {}) or {}).get("citation", {})
    if cite_dist and (cite_dist.get("direct") or cite_dist.get("mention") or cite_dist.get("paraphrase")):
        ds.add_para(doc, f"引用溯源分布：直接引用（带原文链接）{cite_dist.get('direct', 0)} 家 / "
                         f"提及来源（无链接）{cite_dist.get('mention', 0)} 家 / "
                         f"纯转述 {cite_dist.get('paraphrase', 0)} 家。"
                         "直接引用=AI 给出了可回溯的原文入口（溯源质量最高）；"
                         "纯转述占比高说明信息被吸收但来源不可回溯，可加强结构化标注（JSON-LD/作者/日期）。",
                    size=10, color=ds.GRAY)
    if charts.get("geo_matrix"):
        ds.add_figure(doc, charts["geo_matrix"], "图3 AI 平台 GEO 检测结果分布")
    # 每家平台回答摘录 + 截图
    for c in ai_channels:
        if c.get("status") in ("skipped",) and not c.get("answer_excerpt"):
            continue
        ds.add_heading(doc, f"{c['channel_name']}（{STATUS_CN.get(c['status'], c['status'])}）", level=3)
        if c.get("answer_excerpt"):
            ds.add_para(doc, "回答摘录：" + c["answer_excerpt"][:300], size=10, indent=False)
        if c.get("screenshot") and os.path.exists(c["screenshot"]):
            ds.add_figure(doc, c["screenshot"], f"{c['channel_name']} 检测问答截图", width_cm=13.5)

    # ---------- 10 关键词 · 情感 · 舆情（v1.9：关键词统计入报告） ----------
    _h("关键词、情感与舆情分析", page_break=True)
    kw = m.get("keywords") or {}
    if kw.get("monitored") or kw.get("top_terms"):
        ds.add_heading(doc, "监控关键词统计", level=2)
        rows = [[d.get("keyword", ""), str(d.get("mentions", 0)), str(d.get("channels", 0)),
                 f"{d.get('share',0)*100:.0f}%", "、".join(d.get("channel_names", []))[:40]]
                for d in kw.get("monitored", [])[:12]]
        if rows:
            ds.add_table(doc, ["监控词", "提及次数", "覆盖渠道", "份额", "主要渠道"], rows,
                         col_widths=[3.2, 2.2, 2.2, 2.0, 6.0])
        if kw.get("top_terms"):
            ds.add_para(doc, "检出内容高频词：" + "、".join(
                f"{x['term']}({x['count']})" for x in kw["top_terms"][:12]), size=10)
        if kw.get("summary"):
            ds.add_para(doc, kw["summary"], size=10, color=ds.GRAY)
    if charts.get("sentiment_pie"):
        ds.add_figure(doc, charts["sentiment_pie"], "图4 提及内容情感分布")
    if alarms:
        ds.add_heading(doc, "负面预警条目（按级别排序，完整清单见独立 CSV/XLSX）", level=2)
        rows = [[a.get("level", ""), a["channel"], a["title"][:36],
                 "、".join(a.get("keywords", []))[:20], str(a.get("score", ""))]
                for a in alarms[:10]]
        ds.add_table(doc, ["级别", "渠道", "标题", "命中负面词", "情感分"], rows,
                     col_widths=[1.6, 3.0, 6.4, 3.4, 1.6])
        ds.add_para(doc, "建议对以上条目逐条核实来源与事实准确性，按公关预案分级响应。", color=ds.RED)
    else:
        ds.add_para(doc, "未检测到需要预警的负面提及。")

    # ---------- 11 传播量化 ----------
    _h("传播效果量化")
    ds.add_para(doc, f"全网共检出提及 {spread.get('total_mentions', 0)} 条，分布于 "
                     f"{len(groups)} 个渠道层。")
    # v1.3 投放效果量化：综合分 + 曝光估算 + GEO 评分卡 + 发布时间分布 + 投放→GEO 验证
    ss = m.get("spread_score") or {}
    if ss:
        ds.add_heading(doc, "投放效果量化（综合分与曝光估算）", level=2)
        ds.add_para(doc, f"传播综合分 {ss.get('overall', 0)}/100 = 收录率 {ss.get('cov_rate',0)*100:.0f}%×35"
                         f" + 国内GEO命中率 {ss.get('geo_rate',0)*100:.0f}%×35 + 传播量分×15"
                         f" + 情感健康度 {ss.get('sentiment_health',0):.2f}×15；"
                         f"提及共 {ss.get('mentions', 0)} 条。")
        if ss.get("exposure_sample"):
            ds.add_para(doc, f"曝光估算：取得公开阅读/播放量的 {ss['exposure_sample']} 条样本合计 "
                             f"{ss['exposure_est']:,} 次（{ss.get('note','')}）。")
        else:
            ds.add_para(doc, "曝光估算：本轮未取得任何公开阅读/播放量样本，不做估算（数据诚实）。")
        gv = m.get("geo_validation") or {}
        if gv.get("summary"):
            ds.add_para(doc, "投放→GEO 效果验证：" + gv["summary"], size=11)
    geo_scores = m.get("geo_scores", [])
    if geo_scores:
        ds.add_heading(doc, "GEO 量化评分卡（满分 100）", level=2)
        rows = [[s["platform"], "国内" if s["region"] == "cn" else "国际",
                 STATUS_CN.get(s["status"], s["status"]),
                 str(s["score"]) if s["score"] is not None else "—",
                 (s.get("note") or "")[:40]] for s in geo_scores]
        ds.add_table(doc, ["AI平台", "区域", "判定", "评分", "关键事实/说明"], rows,
                     col_widths=[2.6, 1.4, 2.0, 1.6, 8.0])
        ds.add_para(doc, "评分公式：命中态基分（命中50/部分25/未命中0）+ 关键事实覆盖率×25 + 数据准确率×15"
                         " + 回答深度×10 + 溯源加分（直接引用+8/提及来源+3，满分 100 封顶）；"
                         "渠道异常/跳过不参与评分。",
                    size=9, color=ds.GRAY)
        if charts.get("geo_score"):
            ds.add_figure(doc, charts["geo_score"], "图5 AI 平台 GEO 量化评分卡")
    pt = m.get("pub_time") or {}
    if pt.get("total"):
        ds.add_heading(doc, "发布时间分布（已探测条目）", level=2)
        rows = [[d, str(n)] for d, n in list(pt["by_day"].items())[:14]]
        ds.add_table(doc, ["发布日期", "条数"], rows, col_widths=[4.0, 3.0])
        if pt.get("concentrated"):
            ds.add_para(doc, f"⚠ 投放时间高度集中：{pt['peak_share']*100:.0f}% 的条目落在 "
                             f"{pt['peak_day']}，建议错峰投放（见优化方案）。", color=ds.RED)
    reads_top = spread.get("reads_top", [])
    if reads_top:
        rows = [[r["platform"] or r["channel"], r["title"][:36], f"{r['reads']:,}"] for r in reads_top[:10]]
        ds.add_table(doc, ["平台", "文章", "阅读/播放量"], rows, col_widths=[3.2, 9.6, 2.8])
        ds.add_para(doc, "注：计数来自各平台公开接口（视频为播放量）；微信阅读量需登录态不可公开获取，"
                         "未列出者不代表无阅读。", size=10, color=ds.GRAY)
    else:
        ds.add_para(doc, "本轮未能获取公开阅读量数据（微信阅读量需登录态；部分平台不开放）。")
    if history and charts.get("trend_line"):
        ds.add_heading(doc, "历史趋势", level=2)
        ds.add_figure(doc, charts["trend_line"], "图6 监控指标趋势")
    # v1.5：GEO 曝光衰减（多轮对比矩阵 + 衰减率摘要）
    geo_hist = run_data.get("geo_history") or []
    geo_hist = [r for r in geo_hist if r.get("platforms")]
    if len(geo_hist) >= 2:
        ds.add_heading(doc, "GEO 曝光衰减（多轮对比）", level=2)
        ds.add_para(doc, f"该目标已累计 {len(geo_hist)} 轮检测，各 AI 平台命中态演进如下"
                         "（命中>部分>未命中；衰减=由命中退化为部分/未命中）。")
        names = []
        for r in geo_hist:
            for n in r["platforms"]:
                if n not in names:
                    names.append(n)
        st_cn = {"hit": "命中", "partial": "部分", "miss": "未命中",
                 "error": "异常", "skipped": "跳过"}
        rows = [[n] + [st_cn.get(r["platforms"].get(n), "—") for r in geo_hist] for n in names]
        ds.add_table(doc, ["AI平台"] + [r["date"] for r in geo_hist], rows,
                     col_widths=[3.0] + [2.6] * len(geo_hist), size=8)
        if charts.get("geo_decay"):
            ds.add_figure(doc, charts["geo_decay"], "图7 GEO 曝光衰减矩阵")
        first, last = geo_hist[0]["platforms"], geo_hist[-1]["platforms"]
        decayed = [n for n in names if first.get(n) in ("hit", "partial")
                   and last.get(n) in ("miss",) and n in last]
        risen = [n for n in names if first.get(n) in ("miss",) and last.get(n) in ("hit", "partial")]
        if decayed:
            ds.add_para(doc, f"⚠ 曝光衰减：{len(decayed)} 家平台由命中退化为未命中"
                             f"（{('、'.join(decayed))[:60]}）——建议针对衰减平台补投/更新内容。",
                        color=ds.RED)
        if risen:
            ds.add_para(doc, f"曝光回升：{len(risen)} 家平台由未命中转为命中"
                             f"（{('、'.join(risen))[:60]}）。")
        if not decayed and not risen:
            ds.add_para(doc, "各平台命中态与首轮一致，暂无明显衰减或回升。")

    # ---------- 12 推广优化方案 ----------
    _h("推广优化方案（按优先级）", page_break=True)
    if not strategy:
        ds.add_para(doc, "本轮无生成建议（输入不足）。")
    for s in strategy:
        title = f"【{s.get('priority','')}】{s.get('title','')}"
        ds.add_heading(doc, title, level=2)
        ds.add_para(doc, s.get("why", ""), size=11)
        if s.get("actions"):
            ds.add_bullets(doc, s["actions"])

    # ---------- 13 附录 ----------
    _h("附录", page_break=True)
    ds.add_heading(doc, "覆盖矩阵总表", level=2)
    ds.add_table(doc, ["渠道", "所属层", "状态", "条数", "备注"],
                 m.get("matrix", []), col_widths=[3.4, 2.8, 2.0, 1.2, 6.2], size=9)
    ds.add_heading(doc, "方法学与免责声明", level=2)
    ds.add_para(doc, "本报告全部数据来自公开渠道自动化检测（搜索引擎、媒体网站、平台接口、AI 平台网页版）。"
                     "收录与命中结果受各渠道索引延迟、反爬策略与登录态影响，『未命中』不等同于『不存在』，"
                     "建议结合人工复核。AI 平台回答具有随机性，判定基于当次问答快照。"
                     "微信视频号无公开网页搜索通道，相关结论需在 APP 内人工复核。"
                     "本报告不构成投资建议。", size=10, color=ds.GRAY)
    files = run_data.get("analysis_files") or {}
    if files:
        ds.add_heading(doc, "本轮分析文件清单", level=2)
        ds.add_bullets(doc, [f"{fmt}：{path}" for fmt, path in files.items()])
        ds.add_para(doc, "CSV 为 UTF-8 BOM 编码，可直接用 Excel 打开；JSON 含全量结果与覆盖口径声明。",
                    size=9, color=ds.GRAY)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    doc.save(out_path)
    return out_path


def _render_channels(doc, channels, headers, col_widths):
    if not channels:
        ds.add_para(doc, "本轮未执行该层检测。", color=ds.GRAY)
        return
    rows = [[c.get("channel_name", ""), STATUS_CN.get(c.get("status"), c.get("status", "")),
             str(len(c.get("items", []))), (c.get("note", "") or "")[:66]] for c in channels]
    ds.add_table(doc, headers, rows, col_widths=col_widths)


def _render_social_channels(doc, channels):
    """自媒体层专用：比通用表多一列『检索方式』（站内直搜/百度侧写，v1.1）。"""
    if not channels:
        ds.add_para(doc, "本轮未执行该层检测。", color=ds.GRAY)
        return
    rows = [[c.get("channel_name", ""), STATUS_CN.get(c.get("status"), c.get("status", "")),
             str(len(c.get("items", []))), c.get("search_mode") or "—",
             (c.get("note", "") or "")[:58]] for c in channels]
    ds.add_table(doc, ["平台", "状态", "条数", "检索方式", "说明"], rows,
                 col_widths=[2.4, 1.8, 1.2, 2.8, 8.6])


def _render_items_table(doc, channels, caption, max_rows=12):
    """明细表：标题（超链接）+ 渠道 + 相似度 + 情感。"""
    rows_meta = []
    for c in channels:
        for it in c.get("items", []):
            s = it.get("sentiment") or {}
            rows_meta.append({
                "title": it.get("title", ""), "url": it.get("url", ""),
                "channel": c.get("channel_name", ""),
                "sim": it.get("similarity", ""), "sent": SENT_CN.get(s.get("label"), "")})
            if len(rows_meta) >= max_rows:
                break
        if len(rows_meta) >= max_rows:
            break
    if not rows_meta:
        return
    ds.add_heading(doc, caption, level=2)
    t = ds.add_table(doc, ["标题", "渠道", "相似度", "情感"],
                     [[r["title"][:52], r["channel"],
                       f"{r['sim']:.2f}" if isinstance(r["sim"], float) else "—",
                       r["sent"] or "—"] for r in rows_meta],
                     col_widths=[8.6, 3.0, 1.6, 1.6])
    # 标题列转超链接（第二段渲染：直接改第一列单元格）
    for i, r in enumerate(rows_meta, start=1):
        if r["url"].startswith("http"):
            try:
                ds.hyperlink_cell(t.cell(i, 0), r["title"][:52] or r["url"], r["url"], size=9)
            except Exception:
                pass
    ds.add_para(doc, "（明细超链接可直接点击跳转；完整清单见同目录 Excel 附表）",
                size=9, color=ds.GRAY, indent=False)
