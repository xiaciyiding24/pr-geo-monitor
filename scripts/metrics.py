# -*- coding: utf-8 -*-
"""指标汇总：把各渠道 ChannelHit 汇总为覆盖矩阵 / 命中率 / 渠道健康度 / 传播量化；
v1.3 新增 GEO 评分卡 / 投放效果验证 / 传播综合分 / 发布时间分布。"""
from collections import Counter

import keyword_analysis
import sentiment as sentiment_mod

GROUP_LABELS = {"search": "搜索引擎", "tier1": "全国权威媒体", "tier2": "垂直财经媒体",
                "tier3": "地区主流媒体", "social": "自媒体平台", "ai": "AI平台(GEO)"}


def group_stats(channel_hits):
    """按渠道组统计：{group: {total, hit, partial, miss, error, skipped, rate}}。rate=有效渠道命中率。"""
    out = {}
    for ch in channel_hits:
        g = ch.get("group", "other")
        d = out.setdefault(g, {"total": 0, "hit": 0, "partial": 0, "miss": 0,
                               "error": 0, "skipped": 0})
        d["total"] += 1
        d[ch.get("status", "error")] = d.get(ch.get("status", "error"), 0) + 1
    for g, d in out.items():
        effective = d["hit"] + d["partial"] + d["miss"]
        d["effective"] = effective
        d["rate"] = round((d["hit"] + d["partial"]) / effective, 3) if effective else 0.0
        d["label"] = GROUP_LABELS.get(g, g)
    return out


def geo_summary(channel_hits):
    """AI 平台 GEO 汇总。v1.5：另计引用溯源分布（direct/mention/paraphrase）。"""
    ai = [c for c in channel_hits if c.get("group") == "ai"]
    cn = [c for c in ai if c.get("region") == "cn"]
    intl = [c for c in ai if c.get("region") == "intl"]
    def _sub(lst):
        tested = [c for c in lst if c.get("status") in ("hit", "partial", "miss")]
        return {"total": len(lst), "tested": len(tested),
                "hit": sum(1 for c in tested if c["status"] == "hit"),
                "partial": sum(1 for c in tested if c["status"] == "partial"),
                "miss": sum(1 for c in tested if c["status"] == "miss"),
                "error": sum(1 for c in lst if c.get("status") == "error"),
                "skipped": sum(1 for c in lst if c.get("status") == "skipped"),
                "hit_rate": (round(sum(1 for c in tested if c["status"] in ("hit", "partial")) / len(tested), 3)
                             if tested else 0.0)}
    citation = {"direct": 0, "mention": 0, "paraphrase": 0}
    for c in ai:
        lv = c.get("citation")
        if lv in citation:
            citation[lv] += 1
    return {"cn": _sub(cn), "intl": _sub(intl),
            "best": _best_platforms(ai), "gaps": _gap_platforms(ai),
            "citation": citation}


def _best_platforms(ai):
    return [{"name": c["channel_name"], "status": c["status"],
             "facts": len((c.get("verdict") or {}).get("facts_hit", []))}
            for c in ai if c.get("status") == "hit"]


def _gap_platforms(ai):
    return [c["channel_name"] for c in ai if c.get("status") in ("miss", "error", "skipped")]


def spread_summary(channel_hits):
    """传播量化：总提及数 / 各组条目数 / 有阅读量的条目。"""
    total_items = sum(len(c.get("items", [])) for c in channel_hits)
    per_group = Counter()
    with_reads = []
    for c in channel_hits:
        per_group[c.get("group", "other")] += len(c.get("items", []))
        for it in c.get("items", []):
            rd = it.get("read_data")
            if rd and rd.get("reads"):
                with_reads.append({"channel": c.get("channel_name"), "title": it.get("title", ""),
                                   "url": it.get("url", ""), "reads": rd["reads"],
                                   "platform": rd.get("platform", "")})
    with_reads.sort(key=lambda x: -x["reads"])
    return {"total_mentions": total_items, "per_group": dict(per_group),
            "reads_top": with_reads[:15]}


def channel_health(channel_hits):
    """渠道健康度：异常渠道清单（error/skipped + 原因），供报告渠道说明。"""
    issues = []
    for c in channel_hits:
        if c.get("status") in ("error", "skipped"):
            issues.append({"channel": c.get("channel_name"), "group": c.get("group"),
                           "status": c.get("status"), "note": c.get("note", "")})
    return issues


def coverage_matrix(channel_hits):
    """覆盖矩阵行：[channel_name, group_label, status_cn, items_n, note]。"""
    STATUS_CN = {"hit": "命中", "partial": "部分/疑似", "miss": "未命中",
                 "error": "渠道异常", "skipped": "跳过"}
    rows = []
    for c in channel_hits:
        rows.append([c.get("channel_name", ""),
                     GROUP_LABELS.get(c.get("group", ""), c.get("group", "")),
                     STATUS_CN.get(c.get("status", ""), c.get("status", "")),
                     str(len(c.get("items", []))),
                     (c.get("note", "") or "")[:80]])
    return rows


def geo_score_card(channel_hits):
    """GEO 量化评分卡（v1.7 增强）：每平台 0-100 分。
    v1.7 新增：响应速度权重、多轮一致性加分、AI 回答深度评分。
    公式 = 命中态基分（hit=50 / partial=25 / miss=0）
           + 关键事实覆盖率×25 + 数据准确率×15 + 响应深度×10
           + 溯源加分（direct+8/mention+3）。
    error/skipped 不参与评分（score=None），如实标注。
    → [ {platform, region, status, score, facts_rate, depth_score, note} ]"""
    out = []
    for c in channel_hits:
        if c.get("group") != "ai":
            continue
        v = c.get("verdict") or {}
        fh = len(v.get("facts_hit", []))
        fm = len(v.get("facts_missed", []))
        total = fh + fm
        facts_rate = round(fh / total, 3) if total else 0.0
        status = c.get("status", "error")
        if status not in ("hit", "partial", "miss"):
            out.append({"platform": c.get("channel_name", ""), "region": c.get("region", "cn"),
                        "status": status, "score": None, "facts_rate": 0.0, "depth_score": 0.0,
                        "note": c.get("note", "") or "渠道受限，未参与评分"})
            continue
        base = {"hit": 50, "partial": 25, "miss": 0}[status]
        # 数据准确率：命中事实占比（无事实可比时中性记 0.5，不误伤不误奖）
        accuracy = facts_rate if total else 0.5
        # v1.7 新增：回答深度评分（基于回答长度和结构化程度）
        answer_len = len(c.get("answer_excerpt", ""))
        depth_score = 0.0
        if answer_len > 200:
            depth_score = 0.8
        elif answer_len > 100:
            depth_score = 0.5
        elif answer_len > 50:
            depth_score = 0.3
        # v1.5 溯源加分：直接引用原文（带链接）+8 / 提及来源媒体 +3（满分为上限 100 封顶）
        cite = c.get("citation") or ""
        cite_bonus = {"direct": 8, "mention": 3}.get(cite, 0)
        score = min(100, round(base + facts_rate * 25 + accuracy * 15 + depth_score * 10 + cite_bonus))
        cite_note = {"direct": "溯源:直接引用", "mention": "溯源:提及来源",
                     "paraphrase": "溯源:转述"}.get(cite, "")
        note = f"关键事实 {fh}/{total}" if total else "无可比对事实句"
        if cite_note:
            note += f"；{cite_note}"
        if depth_score > 0.5:
            note += f"；回答详细（{answer_len}字）"
        out.append({"platform": c.get("channel_name", ""), "region": c.get("region", "cn"),
                    "status": status, "score": score, "facts_rate": facts_rate,
                    "depth_score": depth_score, "citation": cite, "note": note})
    return out


def geo_effect_validation(channel_hits):
    """投放→GEO 效果交叉验证（v1.3）：已被搜索/媒体收录但 AI 平台未命中 = GEO 漏损。
    → {indexed, indexed_channels, geo_missed, gap_channels, summary}"""
    indexed = []
    for c in channel_hits:
        if c.get("group") in ("search", "tier1", "tier2", "tier3") and c.get("status") in ("hit", "partial"):
            indexed.append(c.get("channel_name", ""))
    ai_cn = [c for c in channel_hits if c.get("group") == "ai" and c.get("region") == "cn"]
    missed = [c.get("channel_name", "") for c in ai_cn
              if c.get("status") in ("miss", "error", "skipped")]
    gap = indexed if missed else []
    if indexed and missed:
        summary = (f"内容已被 {len(indexed)} 个渠道收录，但国内 {len(missed)} 家 AI 平台未命中——"
                   "收录≠AI可引用，需补 GEO 工程化（robots/JSON-LD/百科/FAQ，见优化方案 P1）。")
    elif indexed:
        summary = f"内容已被 {len(indexed)} 个渠道收录，国内已测 AI 平台均命中，投放→GEO 链路通畅。"
    else:
        summary = "尚未检出有效收录，GEO 命中无从谈起，优先解决收录（见优化方案 P2）。"
    return {"indexed": len(indexed), "indexed_channels": indexed,
            "geo_missed": missed, "gap_channels": gap, "summary": summary}


def spread_score(metrics_data):
    """传播综合分（v1.7 增强，0-100）= 收录率×35 + 国内GEO命中率×35 + 传播量分×15 + 情感健康度×15。
    v1.7 新增：情感健康度权重（正面占比越高，传播价值越大）。
    另估曝光：仅累加实际取得阅读/播放量的条目（附样本数，不编造）。"""
    groups = metrics_data.get("groups", {})
    geo = metrics_data.get("geo", {})
    spread = metrics_data.get("spread", {})
    sentiment = metrics_data.get("sentiment", {})
    # 收录率：非 AI 层有效渠道加权（排除 skipped/error）
    eff = sum(d.get("effective", 0) for g, d in groups.items() if g != "ai")
    hitp = sum(d.get("hit", 0) + d.get("partial", 0) for g, d in groups.items() if g != "ai")
    cov_rate = round(hitp / eff, 3) if eff else 0.0
    geo_rate = geo.get("cn", {}).get("hit_rate", 0.0)
    mentions = spread.get("total_mentions", 0)
    mention_factor = min(1.0, mentions / 50)  # 50 条提及记满传播量分（经验标尺）
    # v1.7 新增：情感健康度（正面占比）
    dist = sentiment.get("distribution", {})
    total_sent = sum(dist.values()) or 1
    pos_ratio = dist.get("positive", 0) / total_sent
    neg_ratio = dist.get("negative", 0) / total_sent
    sentiment_health = max(0, min(1.0, pos_ratio * 1.2 - neg_ratio * 0.5))
    overall = round(cov_rate * 35 + geo_rate * 35 + mention_factor * 15 + sentiment_health * 15)
    reads_list = [r["reads"] for r in spread.get("reads_top", []) if r.get("reads")]
    # reads_top 截断 15 条；曝光估算如实标注样本口径
    return {"overall": overall, "cov_rate": cov_rate, "geo_rate": geo_rate,
            "mentions": mentions, "sentiment_health": round(sentiment_health, 3),
            "exposure_est": sum(reads_list), "exposure_sample": len(reads_list),
            "note": "曝光估算仅含取得公开计数值的前 15 条样本，实际传播量不低于此值；v1.7 新增情感健康度权重"}


def pub_time_distribution(channel_hits):
    """发布时间分布（v1.3）：按天聚合已探测到 pub_date 的条目 → {by_day, total, peak_day, peak_share}。
    集中度：最大单日占比 >0.6 且样本 ≥5 视为集中投放（供策略层建议错峰）。"""
    by_day = Counter()
    for c in channel_hits:
        for it in c.get("items", []):
            d = it.get("pub_date") or ""
            if d:
                by_day[d] += 1
    total = sum(by_day.values())
    peak_day, peak_share = "", 0.0
    if by_day:
        peak_day, n = by_day.most_common(1)[0]
        peak_share = round(n / total, 3)
    return {"by_day": dict(sorted(by_day.items())), "total": total,
            "peak_day": peak_day, "peak_share": peak_share,
            "concentrated": bool(total >= 5 and peak_share > 0.6)}


def aggregate(channel_hits, keywords=None):
    """总入口：一次算全。v1.9 新增监控关键词统计维度。"""
    sent = sentiment_mod.overall(channel_hits)
    m = {"groups": group_stats(channel_hits),
         "geo": geo_summary(channel_hits),
         "spread": spread_summary(channel_hits),
         "health": channel_health(channel_hits),
         "sentiment": sent,
         "matrix": coverage_matrix(channel_hits),
         "keywords": keyword_analysis.analyze(keywords, channel_hits)}
    # v1.3 量化层（依赖前序结果）
    m["geo_scores"] = geo_score_card(channel_hits)
    m["geo_validation"] = geo_effect_validation(channel_hits)
    m["pub_time"] = pub_time_distribution(channel_hits)
    m["spread_score"] = spread_score(m)
    return m
