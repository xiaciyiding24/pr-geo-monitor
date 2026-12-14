# -*- coding: utf-8 -*-
"""Excel 明细附表（openpyxl）：全渠道命中记录 + 链接 + 时间 + 情感 + 阅读量/播放量；
v1.3 增发布时间/播放量/类型列与 GEO 量化评分卡 sheet。缺失 openpyxl 时返回 None。"""
import os


def export_excel(run_data, out_path):
    """→ out_path 或 None（依赖缺失时）。"""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter
    except ImportError:
        return None

    t = run_data["target"]
    channels = run_data.get("channels", [])
    wb = Workbook()

    # ---------- Sheet1 总览 ----------
    ws = wb.active
    ws.title = "总览"
    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(color="FFFFFF", bold=True, name="微软雅黑", size=10)
    body_font = Font(name="微软雅黑", size=10)

    ws.append(["网络公关新闻稿与GEO监控明细附表"])
    ws["A1"].font = Font(name="微软雅黑", size=14, bold=True, color="1F4E79")
    ws.append([])
    info = [["文章标题", t.get("title", "")], ["原文链接", t.get("url", "")],
            ["来源媒体", t.get("media", "")], ["发布日期", t.get("date", "")],
            ["关键词", "、".join(t.get("keywords") or [])], ["生成时间", run_data.get("created_at", "")]]
    for row in info:
        ws.append(row)
    for r in range(3, 3 + len(info)):
        ws.cell(row=r, column=1).font = Font(name="微软雅黑", size=10, bold=True)

    # ---------- Sheet2 覆盖矩阵 ----------
    ws2 = wb.create_sheet("覆盖矩阵")
    headers = ["渠道", "所属层", "状态", "条数", "备注"]
    ws2.append(headers)
    from metrics import GROUP_LABELS
    for c in channels:
        ws2.append([c.get("channel_name", ""), GROUP_LABELS.get(c.get("group", ""), c.get("group", "")),
                    c.get("status", ""), len(c.get("items", [])), (c.get("note", "") or "")[:120]])

    # ---------- Sheet3 全量明细（v1.3：发布时间/播放量/类型列） ----------
    ws3 = wb.create_sheet("全量明细")
    headers3 = ["渠道", "标题", "链接", "相似度", "发布时间", "情感", "情感分",
                "预警级别", "预警", "负面词", "阅读量", "播放量", "类型", "作者/账号", "渠道ID"]
    ws3.append(headers3)
    SENT_CN = {"positive": "正面", "neutral": "中性", "negative": "负面"}
    TYPE_CN = {"article": "图文", "video": "视频"}
    for c in channels:
        for it in c.get("items", []):
            s = it.get("sentiment") or {}
            rd = it.get("read_data") or {}
            reads = rd.get("reads") if rd.get("reads") is not None else ""
            is_video = rd.get("type") == "video"
            sent_cn = SENT_CN.get(s.get("label"), "")
            if s.get("alarm"):
                sent_cn += "·预警"
            level = "高" if s.get("alarm_words") else ("中" if s.get("score", 0) <= -0.5 else
                                                    ("低" if s.get("alarm") else ""))
            ws3.append([c.get("channel_name", ""), it.get("title", ""), it.get("url", ""),
                        it.get("similarity", "") if it.get("similarity") != "" else "",
                        it.get("date", "") or it.get("pub_date", ""),
                        sent_cn, s.get("score", ""), level, "是" if s.get("alarm") else "",
                        "、".join((s.get("keywords") or [])[:6]),
                        "" if is_video else reads,      # 阅读量（图文）
                        reads if is_video else "",      # 播放量（视频）
                        TYPE_CN.get(rd.get("type", ""), ""),
                        it.get("author", "") or it.get("account", ""),
                        c.get("channel_id", "")])

    # ---------- Sheet4 GEO 量化评分卡（v1.3） ----------
    geo_scores = (run_data.get("metrics") or {}).get("geo_scores", [])
    if geo_scores:
        ws4 = wb.create_sheet("GEO评分卡")
        ws4.append(["AI平台", "区域", "判定", "评分(满分100)", "关键事实", "说明",
                    "回答深度分", "引用溯源"])
        STATUS_CN = {"hit": "命中", "partial": "部分/疑似", "miss": "未命中",
                     "error": "渠道异常", "skipped": "跳过"}
        for s in geo_scores:
            ws4.append([s.get("platform", ""), "国内" if s.get("region") == "cn" else "国际",
                        STATUS_CN.get(s.get("status", ""), s.get("status", "")),
                        s["score"] if s.get("score") is not None else "不参与评分",
                        f"{s.get('facts_rate', 0)*100:.0f}%", s.get("note", ""),
                        s.get("depth_score", ""), s.get("citation", "") or "—"])
        for cell in ws4[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")
        for row in ws4.iter_rows(min_row=2):
            for cell in row:
                cell.font = body_font
        for j, w in enumerate([18, 8, 12, 14, 10, 40, 12, 12], start=1):
            ws4.column_dimensions[get_column_letter(j)].width = w

    # ---------- v1.9 分析 Sheet：关键词 / 负面预警 / 趋势 / GEO衰减 ----------
    met = run_data.get("metrics") or {}
    kw = met.get("keywords") or {}
    ws_kw = wb.create_sheet("关键词分析")
    ws_kw.append(["类型", "关键词/词组", "提及数", "覆盖渠道数", "占比/覆盖率", "情感分布", "渠道/说明"])
    for d in kw.get("monitored", []):
        sd = d.get("sentiment", {})
        ws_kw.append(["监控词", d.get("keyword", ""), d.get("mentions", 0), d.get("channels", 0),
                      d.get("share", 0),
                      f"正{sd.get('positive',0)}/中{sd.get('neutral',0)}/负{sd.get('negative',0)}",
                      "、".join(d.get("channel_names", []))])
    for d in kw.get("top_terms", []):
        ws_kw.append(["高频词", d.get("term", ""), d.get("count", 0), "", "", "", ""])
    for d in kw.get("cooccurrence", []):
        ws_kw.append(["共现", f"{d.get('a','')} × {d.get('b','')}", d.get("count", 0), "", "", "", ""])
    cov = kw.get("coverage", {})
    ws_kw.append(["覆盖率", "含监控词条目", cov.get("items_with_keyword", 0),
                  cov.get("channels_with_keyword", 0), cov.get("rate", 0), "",
                  f"检出条目总数 {cov.get('total_items',0)}"])

    ws_alarm = wb.create_sheet("负面预警")
    ws_alarm.append(["预警级别", "渠道", "标题", "链接", "命中负面词", "情感分", "判定原因", "发布日期"])
    for a in ((met.get("sentiment") or {}).get("alarms", [])):
        ws_alarm.append([a.get("level", ""), a.get("channel", ""), a.get("title", ""),
                         a.get("url", ""), "、".join(a.get("keywords") or []), a.get("score", ""),
                         a.get("reason", ""), a.get("pub_date", "")])

    ws_trend = wb.create_sheet("趋势数据")
    ws_trend.append(["轮次", "日期", "收录率(非AI)", "国内GEO命中率", "提及数", "负面数"])
    for i, h in enumerate(run_data.get("history") or [], 1):
        ws_trend.append([i, h.get("date", ""), h.get("cov_rate", 0), h.get("geo_rate", 0),
                         h.get("mentions", 0), h.get("neg", 0)])

    ws_geo_hist = wb.create_sheet("GEO衰减")
    ws_geo_hist.append(["日期", "AI平台", "判定"])
    for h in run_data.get("geo_history") or []:
        for platform, status in (h.get("platforms") or {}).items():
            ws_geo_hist.append([h.get("date", ""), platform, status])

    # ---------- 样式统一 ----------
    for ws_x, widths in ((ws2, [24, 16, 12, 8, 60]),
                         (ws3, [18, 50, 55, 10, 12, 8, 10, 10, 8, 24, 12, 12, 8, 18, 18]),
                         (ws_kw, [12, 24, 10, 12, 14, 22, 50]),
                         (ws_alarm, [10, 18, 40, 45, 24, 10, 28, 12]),
                         (ws_trend, [8, 12, 14, 16, 10, 10]),
                         (ws_geo_hist, [12, 20, 12])):
        for j, w in enumerate(widths, start=1):
            ws_x.column_dimensions[get_column_letter(j)].width = w
        for cell in ws_x[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")
        for row in ws_x.iter_rows(min_row=2):
            for cell in row:
                cell.font = body_font
                cell.alignment = Alignment(vertical="center", wrap_text=(cell.column == 2 or cell.column == 5))
    # 明细表链接列转超链接
    for row in ws3.iter_rows(min_row=2):
        url = row[2].value
        if isinstance(url, str) and url.startswith("http"):
            row[2].hyperlink = url
            row[2].font = Font(name="微软雅黑", size=10, color="0563C1", underline="single")

    _neutralize_formulas(wb)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    wb.save(out_path)
    return out_path


def _neutralize_formulas(wb):
    """把以 = 开头的字符串单元格从公式改回文本。

    明细表的标题/账号/备注全部来自不可信网页，openpyxl 会把 "=..." 当公式存成
    data_type='f'，Excel/WPS 打开时按公式求值（=HYPERLINK/=cmd|… 一类注入有真实先例）。
    结论数据不需要公式，统一降回文本。"""
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if cell.data_type == "f" and isinstance(cell.value, str):
                    cell.data_type = "s"
