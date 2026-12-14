# -*- coding: utf-8 -*-
"""分析结果导出（v1.9）：把同一份分析结果落成多种"对应格式"的文件。

    JSON  全量结果（target/channels/metrics/keywords/alarms/strategy/history + 覆盖口径）
    CSV   关键词统计、负面预警、历史趋势、GEO 衰减、渠道覆盖（utf-8-sig，Excel 直开）
    XLSX  Word 报告之外的全量工作簿（excel_exporter，含新增分析 Sheet）
    DOCX  图文主报告（word_report）
    PNG   统计图表（charts）

设计红线：
  1. 各分析维度共用 metrics.aggregate 的结果，不另算一套，避免"报告和导出对不上"。
  2. CSV 一律 utf-8-sig + 公式注入中和；JSON 原子写且可直接机器消费。
  3. 任一格式失败只记 error 并继续导出其余格式，不让分析产物全军覆没。
"""
import csv
import json
import os

import common

ALL_FORMATS = ("json", "keyword", "alarm", "trend", "geo_decay", "coverage")
_FILE_PREFIX = {
    "json": "PR-GEO分析结果_", "keyword": "PR-GEO关键词分析_",
    "alarm": "PR-GEO负面预警_", "trend": "PR-GEO趋势数据_",
    "geo_decay": "PR-GEO_GEO衰减_", "coverage": "PR-GEO覆盖矩阵_",
}
SCOPE = {
    "监控层": ["search 搜索引擎", "tier1 全国权威媒体", "tier2 垂直财经媒体",
             "tier3 地区主流媒体（--regions 启用）", "social 自媒体平台", "ai AI/GEO 平台"],
    "分析维度": ["监控关键词统计（提及/覆盖/份额SOV/共现/高频词）", "情感倾向与负面预警（含AI回答）",
             "渠道覆盖与收录率", "GEO 命中与评分卡/引用溯源", "传播量与曝光估算",
             "历史趋势与 GEO 衰减", "发布时间分布", "优化方案"],
}


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _safe_cell(value):
    """CSV 单元格：None→空串，结构化值序列化和，公式前缀加单引号防注入。"""
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        value = "、".join(str(x) for x in value)
    elif isinstance(value, dict):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    elif not isinstance(value, str):
        value = str(value)
    if value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        value = "'" + value
    return value


def _write_csv(path, headers, rows):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for row in rows:
            writer.writerow([_safe_cell(c) for c in row])
    return path


def _suffix_from(run_data):
    run_id = run_data.get("run_id") or ""
    return run_id[-12:] or "analysis"


def export_json(run_data, path):
    """全量分析结果（一个文件拿走所有维度，含覆盖范围声明）。"""
    exports = {k: v for k, v in (run_data.get("analysis_files") or {}).items() if v}
    payload = {
        "schema": "pr-geo-monitor/1.9",
        "run_id": run_data.get("run_id", ""),
        "generated_at": run_data.get("created_at", ""),
        "target": run_data.get("target", {}),
        "channels": run_data.get("channels", []),
        "metrics": run_data.get("metrics", {}),
        "strategy": run_data.get("strategy", []),
        "history": run_data.get("history", []),
        "geo_history": run_data.get("geo_history", []),
        "charts": run_data.get("charts", {}),
        "word_path": run_data.get("word_path", ""),
        "excel_path": run_data.get("excel_path", ""),
        "analysis_files": exports,
        "scope": SCOPE,
    }
    common.write_json(path, _jsonable(payload))
    return path


def export_keyword_csv(run_data, path):
    kw = (run_data.get("metrics") or {}).get("keywords") or {}
    rows = []
    for d in kw.get("monitored", []):
        s = d.get("sentiment", {})
        rows.append(["监控词", d.get("keyword", ""), d.get("mentions", 0), d.get("channels", 0),
                     d.get("share", 0), f"正{s.get('positive',0)}/中{s.get('neutral',0)}/负{s.get('negative',0)}",
                     "、".join(d.get("channel_names", []))[:120]])
    for d in kw.get("top_terms", []):
        rows.append(["高频词", d.get("term", ""), d.get("count", 0), "", "", "", ""])
    for d in kw.get("cooccurrence", []):
        rows.append(["共现", f"{d.get('a','')} × {d.get('b','')}", d.get("count", 0), "", "", "", ""])
    cov = kw.get("coverage", {})
    rows.append(["覆盖率", "含监控词的检出条目", cov.get("items_with_keyword", 0),
                 cov.get("channels_with_keyword", 0), cov.get("rate", 0), "",
                 f"检出条目总数 {cov.get('total_items',0)}"])
    return _write_csv(path, ["类型", "关键词/词组", "提及数", "覆盖渠道数", "占比/覆盖率",
                             "情感分布", "渠道/说明"], rows)


def export_alarm_csv(run_data, path):
    alarms = ((run_data.get("metrics") or {}).get("sentiment") or {}).get("alarms", [])
    rows = [[a.get("level", ""), a.get("channel", ""), a.get("title", ""), a.get("url", ""),
             a.get("keywords", []), a.get("score", 0), a.get("reason", ""),
             a.get("pub_date", ""), a.get("source", "")] for a in alarms]
    return _write_csv(path, ["预警级别", "渠道", "标题", "链接", "命中负面词", "情感分",
                             "判定原因", "发布日期", "来源"], rows)


def export_trend_csv(run_data, path):
    rows = []
    for i, h in enumerate(run_data.get("history") or [], 1):
        rows.append([i, h.get("date", ""), h.get("cov_rate", 0), h.get("geo_rate", 0),
                     h.get("mentions", 0), h.get("neg", 0)])
    return _write_csv(path, ["轮次", "日期", "收录率(非AI)", "国内GEO命中率", "提及数", "负面数"], rows)


def export_geo_decay_csv(run_data, path):
    rows = []
    for h in run_data.get("geo_history") or []:
        for platform, status in (h.get("platforms") or {}).items():
            rows.append([h.get("date", ""), platform, status])
    return _write_csv(path, ["日期", "AI平台", "判定"], rows)


def export_coverage_csv(run_data, path):
    from metrics import GROUP_LABELS
    rows = [[c.get("channel_id", ""), c.get("channel_name", ""),
             GROUP_LABELS.get(c.get("group", ""), c.get("group", "")),
             c.get("group", ""), c.get("status", ""), len(c.get("items", []) or []),
             c.get("note", "")] for c in run_data.get("channels", [])]
    return _write_csv(path, ["渠道ID", "渠道", "所属层", "分组", "状态", "条数", "备注"], rows)


_EXPORTERS = {
    "json": "export_json", "keyword": "export_keyword_csv", "alarm": "export_alarm_csv",
    "trend": "export_trend_csv", "geo_decay": "export_geo_decay_csv",
    "coverage": "export_coverage_csv",
}


def export_all(run_data, out_dir=None, suffix=None, formats=None, log=None):
    """导出全部（或指定）分析文件 → {format: path}。

    formats: None / "all" / 逗号串 / 集合；"none" 表示不导出。
    """
    requested = formats
    if requested is None or requested == "all":
        chosen = set(ALL_FORMATS)
    elif isinstance(requested, str):
        parts = {p.strip() for p in requested.replace("，", ",").split(",") if p.strip()}
        chosen = set(ALL_FORMATS) if "all" in parts else (parts & set(ALL_FORMATS))
    else:
        chosen = set(requested or []) & set(ALL_FORMATS)
    if not chosen:
        return {}
    out_dir = out_dir or os.environ.get("PR_GEO_OUT_DIR") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "output")
    suffix = suffix or _suffix_from(run_data)
    os.makedirs(out_dir, exist_ok=True)
    # 先声明本轮全部目标路径：JSON 里要能自述同批产出的其他分析文件
    expected = {fmt: os.path.join(out_dir, _FILE_PREFIX[fmt] + suffix +
                                  (".json" if fmt == "json" else ".csv"))
                for fmt in ALL_FORMATS if fmt in chosen}
    run_data["analysis_files"] = dict(expected)
    paths = {}
    for fmt in ALL_FORMATS:
        if fmt not in chosen:
            continue
        path = expected[fmt]
        try:
            exporter = globals()[_EXPORTERS[fmt]]  # 按名解析，便于局部替换/故障注入
            paths[fmt] = exporter(run_data, path)
            if log:
                log(f"   {fmt} 分析文件: {path}")
        except Exception as exc:  # 单一格式失败不拖垮其余格式
            if log:
                log(f"      {fmt} 导出失败：{exc}")
    run_data["analysis_files"] = paths
    return paths
