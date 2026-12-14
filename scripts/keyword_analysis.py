# -*- coding: utf-8 -*-
"""监控关键词统计（v1.9）：把「用户输入的监控词」和「本轮实际检出内容」对上账。

此前 keywords 只用于检索式与 AI 提问锚点，报告从不回答「品牌词在检出稿件里出现多少次、
被哪些渠道覆盖、份额如何」。本模块补齐这一维度，并输出可导出的结构化结果。

口径（与报告/CSV/JSON 完全同源）：
  - 文本来源：每条检出条目的 标题+摘要；AI 平台没有 items，改用本轮 answer_excerpt。
  - 提及次数：关键词在文本中出现的次数（子串计数，允许同一条出现多次）。
  - 覆盖渠道：至少出现一次的渠道去重计数；share = 该词提及数 / 全部监控词提及数（SOV）。
  - 高频词：中文 2~6 字/英文词的近似切分统计，停用词过滤，仅作内容画像，不作精确分词。
"""
import json
import re
from collections import Counter

STOPWORDS = set("""的 了 和 与 及 在 是 有 也 就 都 而 或 为 对 从 中 上 下 等 更 最 这 那 其 之
公司 集团 有限 股份 表示 记者 报道 消息 目前 今年 昨日 今日 认为 方面 相关 情况 进行 通过
一个 一项 一家 一些 可以 已经 将 被 把 并 以 于 由 但 后 前 时 日 年 月 亿元 万元 同比 环比
我们 你们 他们 这个 那个 如果 因为 所以 但是 以及 其中 此外 同时""".split())

_TOKEN_RE = re.compile(r"[\u4e00-\u9fa5]{2,6}|[A-Za-z][A-Za-z0-9_-]{1,}")


def normalize_keywords(keywords):
    """兼容 list / 逗号串 / JSON 数组串（历史库读回的形态）。"""
    if not keywords:
        return []
    if isinstance(keywords, str):
        raw = keywords.strip()
        if raw.startswith("["):
            try:
                keywords = json.loads(raw)
            except (ValueError, TypeError):
                keywords = raw.split(",")
        else:
            keywords = re.split(r"[,，\s]+", raw)
    out = []
    for k in keywords or []:
        k = str(k).strip()
        if k and k not in out:
            out.append(k)
    return out


def _iter_texts(channel_hits):
    """统一产出 {channel, group, text, sentiment} 文档流。"""
    for ch in channel_hits or []:
        name = ch.get("channel_name", "")
        group = ch.get("group", "")
        for it in ch.get("items", []) or []:
            text = " ".join(str(it.get(k) or "") for k in ("title", "snippet")).strip()
            if text:
                yield {"channel": name, "group": group, "text": text,
                       "sentiment": (it.get("sentiment") or {}).get("label", "neutral")}
        # v1.9：AI 回答同样是本轮检出内容，不能只统计搜索/媒体条目
        answer = ch.get("answer_excerpt") or ""
        if group == "ai" and str(answer).strip():
            yield {"channel": name, "group": "ai", "text": str(answer),
                   "sentiment": (ch.get("sentiment") or {}).get("label", "neutral")}


def analyze(keywords=None, channel_hits=None, top_n=15):
    """→ {monitored, top_terms, cooccurrence, coverage, summary}。"""
    kws = normalize_keywords(keywords)
    docs = list(_iter_texts(channel_hits))
    monitored, total_mentions = [], 0
    for kw in kws:
        hits = [d for d in docs if kw in d["text"]]
        mentions = sum(d["text"].count(kw) for d in hits)
        total_mentions += mentions
        channels = sorted({d["channel"] for d in hits if d["channel"]})
        sent = Counter(d["sentiment"] for d in hits)
        monitored.append({
            "keyword": kw, "mentions": mentions, "channels": len(channels),
            "channel_names": channels,
            "group_hits": dict(Counter(d["group"] for d in hits)),
            "sentiment": {s: sent.get(s, 0) for s in ("positive", "neutral", "negative")},
        })
    for row in monitored:
        row["share"] = round(row["mentions"] / total_mentions, 3) if total_mentions else 0.0

    cooccurrence = []
    for i, a in enumerate(kws):
        for b in kws[i + 1:]:
            n = sum(1 for d in docs if a in d["text"] and b in d["text"])
            if n:
                cooccurrence.append({"a": a, "b": b, "count": n})
    cooccurrence.sort(key=lambda x: -x["count"])

    counter = Counter()
    for d in docs:
        for tok in _TOKEN_RE.findall(d["text"]):
            if tok not in STOPWORDS and not tok.isdigit():
                counter[tok] += 1
    top_terms = [{"term": t, "count": n} for t, n in counter.most_common(top_n)]

    with_kw = [d for d in docs if any(k in d["text"] for k in kws)] if kws else []
    coverage = {
        "total_items": len(docs), "items_with_keyword": len(with_kw),
        "rate": round(len(with_kw) / len(docs), 3) if docs else 0.0,
        "channels_with_keyword": len({d["channel"] for d in with_kw if d["channel"]}),
    }
    top_kw = sorted(monitored, key=lambda x: -x["mentions"])[:3]
    if not kws:
        summary = "本轮未指定监控关键词，仅统计检出内容高频词。"
    elif not docs:
        summary = "本轮未取得检出内容，关键词统计无样本。"
    elif total_mentions == 0:
        summary = (f"已监控 {len(kws)} 个关键词，检出 {len(docs)} 条内容但均未出现监控词"
                   "（可能是转载改写了标题/摘要，建议结合高频词与人工抽检）。")
    else:
        summary = (f"已监控 {len(kws)} 个关键词，在 {len(docs)} 条检出内容中命中 "
                   f"{total_mentions} 次，覆盖 {coverage['channels_with_keyword']} 个渠道；"
                   "份额最高：" + "、".join(f"{r['keyword']} {r['share']*100:.0f}%" for r in top_kw) + "。")
    return {"monitored": monitored, "top_terms": top_terms,
            "cooccurrence": cooccurrence, "coverage": coverage, "summary": summary}
