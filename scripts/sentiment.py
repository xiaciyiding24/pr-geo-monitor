# -*- coding: utf-8 -*-
"""情感分析（词典法 + 否定/程度规则）：判定每条提及/回答的情感倾向。

输出：{"label": "positive"|"neutral"|"negative", "score": -1.0~1.0,
       "keywords": [命中的情感词], "alarm": bool（负面预警）}
"""
import re


def _lex(words):
    """词条去重且保序（词典里同一词写两遍 = 同一次命中计两分，v1.8 前 POS 的"夯实"
    出现 3 次、"亮眼"2 次，NEG 的"暴跌/巨亏"各 2 次，长负面句会被系统性放大）。"""
    return list(dict.fromkeys(words))

POS_WORDS = _lex("""领先 显著 突破 增长 提升 上涨 创新 优质 亮眼 卓越 杰出 权威 认可 斩获 获奖
五星 荣获 深耕 稳健 优化 突出 优异 出色 强劲 夯实 赋能 助力 打造 完善 布局 拓展
把握 挖掘 机遇 前景 向好 回暖 攀升 新高 佳绩 活力 韧性 潜力 优势 核心 龙头 头部
标杆 示范 引领 推动 促进 积极 良好 出众 亮眼 满意 信赖 好评 点赞 热议 关注 热捧
火爆 出圈 破圈 盛大 圆满 成功 顺利 落地 达成 合作 共赢 战略 全面 深化 加码 提速
收获 利好 强势 飙升 翻倍 暴增 超预期 达标 领跑 夯实 夯实 加速 稳步 高质量 增量""".split())

NEG_WORDS = _lex("""下跌 下滑 亏损 暴跌 大跌 重挫 落后 衰退 恶化 违规 处罚 罚款 警示 通报
立案 调查 质疑 争议 投诉 举报 维权 诉讼 仲裁 赔偿 道歉 辞职 离职 离任 变更 清仓
减持 套现 萎缩 低迷 疲软 承压 受挫 失败 风险 隐患 暴雷 踩雷 违约 逾期 延期 暂停
终止 取消 缩水 蒸发 腰斩 转亏 预亏 巨亏 大幅下降 不及预期 低于预期 滑坡 恶劣
负面 利空 利空消息 失信 处分 整改 约谈 敷衍 敷衍了事 应付 堆砌 拷贝 抄袭 洗稿
失实 造谣 辟谣 澄清 误导 混淆 翻车 打脸 质量问题 服务问题 口碑下滑 暴跌 跌停
巨亏 预减 下挫 闪崩 崩盘 爆仓 熔断 危机 寒冬 凛冬 黑天鹅 灰犀牛""".split())

NEGATION = ["不", "没", "没有", "未", "别", "莫", "非", "无", "难以", "并非", "并非是"]
DEGREE_UP = ["非常", "十分", "极其", "格外", "大幅", "显著", "明显", "更", "最", "特别"]
DEGREE_DOWN = ["略微", "稍微", "略", "稍", "有点", "一些"]

ALARM_WORDS = ["立案调查", "处罚", "罚款", "违规", "诉讼", "赔偿", "道歉", "暴雷", "违约",
               "巨亏", "预亏", "严重", "造假", "失实", "维权", "集体投诉"]


def _tokenize(text):
    return re.findall(r"[\u4e00-\u9fa5]{2,4}|[a-zA-Z]+", text or "")


def _match_spans(words, text):
    """词典在文本中的所有命中 → [(start, end, word)]，丢弃被同库更长命中整体包含的短命中。

    "敷衍了事"同时命中 敷衍 与 敷衍了事，"利空消息"同时命中 利空——旧实现按词各计一次，
    单个词组就能凑出 len(neg_hits)>=2 的负面预警（alarm 直接进报告红色标记）。"""
    spans = []
    for w in words:
        start = 0
        while True:
            i = text.find(w, start)
            if i < 0:
                break
            spans.append((i, i + len(w), w))
            start = i + 1
    kept = []
    for idx, s in enumerate(spans):
        covered = any(j != idx and o[0] <= s[0] and s[1] <= o[1] and len(o[2]) > len(s[2])
                      for j, o in enumerate(spans))
        if not covered:
            kept.append(s)
    return kept


def analyze(text):
    """情感分析主入口。v1.7 多维度情感判定 + 否定词距离优化；
    v1.8 修正：词典去重、嵌套词只按最长计、程度词按本次命中位置取上下文（旧实现固定
    取 text.find(w) 的第一处，同一词出现多次时程度加成挂到了错误的那一处）。"""
    if not text or not text.strip():
        return {"label": "neutral", "score": 0.0, "keywords": [], "alarm": False,
                "alarm_words": []}
    text_clean = re.sub(r"\s+", " ", text)
    pos_hits, neg_hits = [], []

    # 否定词检测窗口：命中词前 8 个字符内出现否定即翻负
    negation_patterns = NEGATION + ["不太", "不够", "仍未", "尚未", "依然未", "还没"]

    for i, _e, w in _match_spans(POS_WORDS, text_clean):
        ctx = text_clean[max(0, i - 8):i]
        if any(n in ctx for n in negation_patterns):
            neg_hits.append("否定:" + w)
        else:
            pos_hits.append((i, w))
    for _i, _e, w in _match_spans(NEG_WORDS, text_clean):
        neg_hits.append(w)

    score = 0.0
    for i, w in pos_hits:
        score += 1.0
        ctx = text_clean[max(0, i - 6):i]
        if any(d in ctx for d in DEGREE_UP):
            score += 0.6  # 增强程度词权重
        elif any(d in ctx for d in DEGREE_DOWN):
            score -= 0.3
    score -= len(neg_hits)

    pos_words = [w for _i, w in pos_hits]
    # 归一化到 -1~1（tanh 压缩）
    import math
    norm = math.tanh(score / 3.0)
    # 优化阈值判定：更灵敏的正面/负面捕捉
    if norm > 0.12:
        label = "positive"
    elif norm < -0.12:
        label = "negative"
    else:
        label = "neutral"
    alarm_words = [a for a in ALARM_WORDS if a in text_clean]
    alarm = bool(alarm_words)
    # 增强预警逻辑：多个负面词命中也触发预警
    if label == "negative" and not alarm:
        alarm = len(neg_hits) >= 2
    return {"label": label, "score": round(norm, 2),
            "keywords": sorted(set(pos_words + neg_hits))[:15], "alarm": alarm,
            "alarm_words": alarm_words}


def enrich_channel_items(channel_hits):
    """就地为每条检测条目（title+snippet）加 sentiment 字段。

    v1.9：AI 平台没有 items，但回答摘录里出现的负面/风险表述同样是舆情——
    此前完全漏检，现按渠道级 sentiment 纳入同一套预警口径。"""
    for ch in channel_hits:
        for it in ch.get("items", []):
            txt = (it.get("title") or "") + " " + (it.get("snippet") or "")
            it["sentiment"] = analyze(txt)
        if ch.get("group") == "ai" and ch.get("answer_excerpt"):
            ch["sentiment"] = analyze(ch["answer_excerpt"])
    return channel_hits


def _alarm_level(s, alarm_words):
    """预警分级：硬风险词=高，强负面情感=中，其余=低（供独立预警文件排序）。"""
    if alarm_words:
        return "高"
    if s.get("score", 0) <= -0.5:
        return "中"
    return "低"


def overall(channel_hits):
    """整体情感分布 → {positive, neutral, negative, alarms:[分级条目]}。

    alarms 在 v1.9 补齐 score / level / reason / pub_date / source，
    让导出的预警清单可直接分派，而不只是一个标题。旧字段保持不变。"""
    dist = {"positive": 0, "neutral": 0, "negative": 0}
    alarms = []

    def _add(channel, title, url, s, source, pub_date=""):
        dist[s["label"]] = dist.get(s["label"], 0) + 1
        if not s.get("alarm"):
            return
        words = s.get("alarm_words") or []
        neg_n = len([k for k in s.get("keywords", []) if not k.startswith("否定:")])
        reason = ("硬风险词：" + "、".join(words[:4])) if words else f"负面词命中 {max(1, neg_n)} 个"
        alarms.append({
            "channel": channel, "title": title, "url": url,
            "keywords": s.get("keywords", []), "score": s.get("score", 0.0),
            "level": _alarm_level(s, words), "reason": reason,
            "pub_date": pub_date or "", "source": source,
        })

    for ch in channel_hits:
        for it in ch.get("items", []):
            s = it.get("sentiment") or analyze((it.get("title") or ""))
            _add(ch.get("channel_name"), it.get("title", ""), it.get("url", ""),
                 s, "item", it.get("pub_date", ""))
        # v1.9：AI 回答摘录（渠道级 sentiment）纳入情感分布与负面预警
        if ch.get("group") == "ai" and ch.get("answer_excerpt"):
            s = ch.get("sentiment") or analyze(ch["answer_excerpt"])
            _add(ch.get("channel_name"), "AI回答：" + (ch.get("channel_name") or ""),
                 "", s, "ai_answer", "")
    alarms.sort(key=lambda a: ({"高": 0, "中": 1, "低": 2}.get(a["level"], 3), a["score"]))
    return {"distribution": dist, "alarms": alarms}
