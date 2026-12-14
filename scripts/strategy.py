# -*- coding: utf-8 -*-
"""推广优化方案生成：基于实际检测缺口动态生成分优先级行动清单。

P0 紧急（负面应对/大面积未收录） / P1 重要（GEO 命中缺口） / P2 常规（收录补投） / P3 长效（内容与工程优化）
"""
from metrics import GROUP_LABELS


def build_strategy(run_data):
    """→ [ {priority, title, why, actions:[...]} ]"""
    m = run_data.get("metrics", {})
    t = run_data.get("target", {})
    channels = run_data.get("channels", [])
    groups, geo, sent = m.get("groups", {}), m.get("geo", {}), m.get("sentiment", {})
    geo_scores = m.get("geo_scores", [])
    geo_val = m.get("geo_validation", {})
    pub_time = m.get("pub_time", {})
    out = []

    # ---------- P0 负面应对 ----------
    alarms = sent.get("alarms", [])
    if alarms:
        out.append({
            "priority": "P0", "title": "负面舆情应对（最高优先级）",
            "why": f"检测到 {len(alarms)} 条疑似负面/风险提及，可能影响品牌搜索画像与 AI 平台回答倾向。",
            "actions": [
                "48 小时内逐条核实负面提及的事实准确性，区分『事实错误』与『观点批评』；",
                "对失实内容向发布平台提交投诉/删改申请，并保留证据链（截图与本报告 Excel 附表）；",
                "对属实但可澄清的内容，通过官方渠道（官网公告、官方公众号）发布权威说明，并推动权威媒体（新华网/人民网等）转载正面报道对冲；",
                "按本轮导出的 PR-GEO负面预警_*.csv 的『高/中/低』级别分派责任人，并记录处置状态；",
                "一周后同参数复测（run.py full），用 history --target-id 对比负面数变化；",
            ]})

    # ---------- P1 GEO 命中缺口 ----------
    cn = geo.get("cn", {})
    if cn and cn.get("hit", 0) + cn.get("partial", 0) < max(1, cn.get("tested", 0)):
        gaps = geo.get("gaps", [])
        why = (f"国内 {cn.get('tested',0)} 家 AI 平台中仅 {cn.get('hit',0)} 家完整命中"
               f"（{cn.get('partial',0)} 家部分命中，缺口：{'、'.join(gaps[:8]) or '无'}）。"
               "AI 平台已成为公众获取信息的入口，未命中=品牌在该入口『不存在』。")
        # v1.3：GEO 效果交叉验证（收录但 AI 未命中 = 漏损）与最低分平台点名
        leak = geo_val.get("gap_channels", [])
        scored = [s for s in geo_scores if s.get("score") is not None]
        if leak:
            why += (f"交叉验证：内容已被 {geo_val.get('indexed',0)} 渠道收录但 "
                    f"{len(geo_val.get('geo_missed',[]))} 家 AI 未命中（漏损渠道见 P1 行动清单）。")
        if scored:
            lowest = min(scored, key=lambda s: s["score"])
            why += f" GEO 评分最低：{lowest['platform']}（{lowest['score']} 分）。"
        actions = [
            "结构化数据：在稿件落地页部署 JSON-LD NewsArticle schema（headline/datePublished/publisher/author），帮助 AI 爬虫正确理解内容；",
            "允许 AI 爬虫抓取：检查 robots.txt 对 GPTBot/ClaudeBot/PerplexityBot/Bytespider 等未设禁止，并发布 llms.txt 声明可供 AI 引用的内容清单；",
            "引擎侧提交：将稿件 URL 提交百度站长平台与 Bing URL Submission（必应收录是 Kimi/DeepSeek 等命中率的根基——实测必应全收录的文章 AI 命中最好）；",
            "微信生态必发：腾讯元宝高度依赖微信公众号收录，官方/媒体公众号矩阵发布可显著提升元宝命中；",
            "百科与知识图谱：为品牌/产品建立或更新百科词条，并在词条参考资料中引用权威媒体报道链接；",
            "长尾 FAQ 内容：围绕用户会向 AI 提问的问题（『XX 怎么样/XX 是什么』）产出标准答案式内容并多渠道分发。",
        ]
        if leak:
            actions.insert(0, f"优先修复 GEO 漏损：已收录但 AI 未命中，对以下渠道的落地页补 AI 友好化改造："
                              f"{'、'.join(leak[:8])}{'等' if len(leak) > 8 else ''}；")
        out.append({"priority": "P1", "title": "提升 AI 平台（GEO）命中率", "why": why,
                    "actions": actions})

    # ---------- P2 收录补投 ----------
    for g in ("search", "tier1", "tier2"):
        d = groups.get(g)
        if not d or d.get("effective", 0) == 0:
            continue
        if d["rate"] < 0.5:
            label = d.get("label", GROUP_LABELS.get(g, g))
            miss_list = [c["channel_name"] for c in channels
                         if c.get("group") == g and c.get("status") in ("miss", "partial")]
            out.append({
                "priority": "P2", "title": f"补强{label}收录（当前覆盖率 {d['rate']*100:.0f}%）",
                "why": f"{label}命中+部分 {d['hit']+d['partial']}/{d['effective']}。"
                       f"未覆盖渠道：{'、'.join(miss_list[:10]) or '见附表'}。",
                "actions": [
                    "对未收录的权威媒体定向投稿/推送通稿（优先通讯社系与指定信披媒体，转载网络更广）；",
                    "已发布渠道做二次传播：邀请同集团/合作媒体转载，转载时保留完整标题与关键数据表述；",
                    "搜索引擎主动推送：百度站长 API 推送 + sitemap 更新；",
                    "一周后复测验证收录变化。",
                ]})

    # ---------- P2 高效渠道复制 + 投放节奏（v1.3 数据驱动） ----------
    spread = m.get("spread", {})
    reads_top = spread.get("reads_top", [])
    if reads_top:
        from collections import Counter
        ch_counter = Counter(r.get("platform") or r.get("channel", "") for r in reads_top)
        top_ch = "、".join(ch for ch, _ in ch_counter.most_common(3) if ch)
        out.append({
            "priority": "P2", "title": "高效渠道复制（阅读量数据驱动）",
            "why": f"本轮取得公开阅读/播放量的条目中，传播效率最高的渠道：{top_ch}。",
            "actions": [
                f"向 {top_ch} 追加同类选题投放（同渠道二次传播成本低于开拓新渠道）；",
                "高效渠道的标题句式/配图风格可复用到其他渠道（保留品牌关键词与关键数字）；",
                "对阅读量 TOP 条目的评论区做舆情抽检（高曝光=高风险暴露面）。",
            ]})
    if pub_time.get("concentrated"):
        out.append({
            "priority": "P2", "title": "投放节奏错峰建议",
            "why": f"发布时间高度集中：{pub_time.get('total')} 条中 "
                   f"{pub_time['peak_share']*100:.0f}% 落在 {pub_time.get('peak_day')} 单日，"
                   "同日密集发布易被引擎降权且互相分流曝光。",
            "actions": [
                "将后续投放拆分到 2-3 个发布波次（间隔 24-48 小时），维持搜索热度曲线平滑；",
                "每波次保留 1-2 家头部权威媒体首发，其余转载错峰；",
                "复测后用 history --target-id 对比各波次的收录率差异，验证错峰效果。",
            ]})

    # ---------- P3 地区媒体补位（v1.3：--regions 启用且覆盖不足时） ----------
    tier3 = groups.get("tier3")
    if tier3 and tier3.get("rate", 0) < 0.5:
        out.append({
            "priority": "P3", "title": "地区主流媒体补位投放",
            "why": f"已启用地区媒体层检测，覆盖率仅 {tier3['rate']*100:.0f}%"
                   f"（命中+部分 {tier3['hit']+tier3['partial']}/{tier3['effective']}）。"
                   "地区党报/都市报在地方政务与商业决策场景影响力强，且是 AI 平台地方性问答的重要语料源。",
            "actions": [
                "向目标地区的省级党报客户端（如潮新闻/南方+/交汇点）定向供稿，客户端收录快于纸媒；",
                "地区稿件突出本地要素（本地项目/用户/数据），提升地方媒体采用率；",
                "复测时继续带 --regions 参数跟踪地区层收录变化。",
            ]})

    # ---------- P3 通稿规范（防数据幻觉） ----------
    partials = [c for c in channels if c.get("group") == "ai" and c.get("status") == "partial"]
    if partials:
        out.append({
            "priority": "P3", "title": "通稿数据表述规范（降低 AI 回答数据幻觉）",
            "why": f"{len(partials)} 家 AI 平台出现『部分命中』——多为同源通稿变体导致 AI 答出"
                   "近似标题或错误数字（实测案例：把 78.02% 答成 52.6%）。",
            "actions": [
                "通稿中的关键数字（收益率/规模/排名等）使用统一、唯一的表述格式，避免不同渠道版本数字不一致；",
                "关键事实句式固定（如『截至X年X月X日，…为X%』），便于 AI 检索后精确复述；",
                "在官方落地页显著位置放『关键数据速览』区块（结构化列表），AI 引用时优先取用；",
                "对已发现的错误数字回答，通过平台反馈入口（豆包/Kimi 等均支持反馈）提交纠错。",
            ]})

    # ---------- P3 自媒体矩阵 ----------
    social = groups.get("social")
    if social and social.get("rate", 0) < 0.6:
        out.append({
            "priority": "P3", "title": "自媒体分发矩阵补位",
            "why": f"自媒体平台覆盖率 {social['rate']*100:.0f}%（命中+部分 {social['hit']+social['partial']}/"
                   f"{social['effective']}）。自媒体是 AI 平台（尤其元宝）与搜索引擎的重要语料源。",
            "actions": [
                "公众号（品牌官方+高管个人+员工号）首发/转载，标题保留品牌关键词；",
                "百家号/头条号/知乎专栏同步发布（百度系收录快，知乎长尾问答流量持久）；",
                "B站/抖音制作 60 秒要点短视频版（视频标题含品牌词，可被搜索引擎收录）；",
                "小红书/快手视品牌调性选择，发布后用品牌词搜索自检收录。",
            ]})

    # ---------- 常规：复测节奏 ----------
    out.append({
        "priority": "P3", "title": "复测节奏建议",
        "why": "收录与 GEO 命中随引擎索引与 AI 检索动态变化，单轮快照需要趋势追踪。",
        "actions": [
            "发布后第 7 天、第 30 天各复测一次（jobs decay 计划或 run.py full --refresh-ai，趋势自动落库）；",
            "重大稿件/负面期可加密到每日：run.py schedule --every day；",
            "对比报告关注三个指标：整体收录率、国内 GEO 命中率、负面提及数。",
        ]})
    return out
