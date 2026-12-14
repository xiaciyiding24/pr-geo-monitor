# -*- coding: utf-8 -*-
"""权威媒体收录检测：67 家核心媒体（Tier1 全国 15 + Tier2 财经 52，v1.6 补全 30 家），
v1.3 另支持 Tier3 地区主流媒体（--regions 按需启用，见 registry_media.TIER3_REGIONAL）。

方法：
1. v1.6 广撒网预检（broad_pass）：一次百度标题检索解析 top 链接按域名映射回媒体，
   命中的媒体免 site: 复查——名单扩到 67 家后控制百度请求量的关键（请求量随分发
   广度等比下降，而非随名单长度线性上升）；对"标题分词稀释"的 site: 漏检有互补召回
2. site:域名 + 标题/关键词（百度通道，engine_search.baidu_site_check）
3. 有公开站内搜索的媒体，叠加站内搜索结果合并去重
4. 标题相似度判定：≥0.60 视为收录命中；0.35~0.60 视为疑似转载变体（partial）
"""
import re
import time
import urllib.parse

import engine_search
from common import http_get, strip_tags, title_similarity, extract_numbers, polite_sleep, domain_of
import registry_media


def _site_query_text(target):
    """site: 检索用的查询词：标题（去书名号/空格）优先，退化到关键词。"""
    title = (target.get("title") or "").replace("”", "").replace("“", "").strip()
    if title:
        return title
    return " ".join(target.get("keywords") or [])


def _classify(hits, target_title):
    """按标题相似度把命中条目分为 hit / partial。
    v1.5：0.40~0.60 的"疑似变体"若与标题共享特征小数（净值增长率/涨幅等，如 45.67），
    升为强命中——转载媒体常保留数字但改写文字，纯文字相似度会低估（同媒体不同文章
    判定不一致的诱因之一）。仅认小数类数字：1000 这类常见整数区分度不足，不作为指纹。"""
    strong, weak = [], []
    title_nums = {n for n in extract_numbers(target_title) if "." in n}
    for h in hits:
        sim = h.get("similarity", 0)
        if sim >= 0.60:
            strong.append(h)
        elif sim >= 0.35:
            if sim >= 0.40 and title_nums and \
                    ({n for n in extract_numbers(h.get("title", "")) if "." in n} & title_nums):
                strong.append(h)
            else:
                weak.append(h)
    return strong, weak


def _captcha_note(t0):
    """v1.5：区分"本轮实际撞验证码"与"熔断期内直接跳过"（导出报告如实披露，
    两种情形此前写同一句"查询过频"，导致大量行看似检索过实则未发请求）。"""
    cd = engine_search.cooldown_status()
    if cd["active"] and cd["triggered_at"] and cd["triggered_at"] < t0:
        until = time.strftime("%H:%M", time.localtime(cd["until"]))
        return (f"百度安全验证熔断期内跳过（本轮未实际检索；冷却至 {until}），"
                f"建议间隔 30 分钟后复测该媒体")
    return "百度触发安全验证（本轮实际请求被拦截），已进入熔断冷却；建议降低频率或稍后复测"


def check_media(target, media, max_domains=2):
    """检测单家媒体 → ChannelHit。group 由 registry_media.group_of 判定（含地区层）。"""
    t0 = time.time()
    q = _site_query_text(target)
    domains = media["domains"][:max_domains]
    if not domains:
        return {"channel_id": "media:" + media["id"], "channel_name": media["name"],
                "group": registry_media.group_of(media),
                "status": "skipped", "items": [],
                "note": media.get("note", "") + "；无公开网页域名，跳过站内检测",
                "elapsed": 0.0}
    try:
        hits, _ = engine_search.baidu_site_check(q, domains, target.get("title") or "")
        # v1.5 关键词二次检索：标题查询 0 条且有关键词时，用关键词组合补一查
        # （长标题被百度分词稀释是"同一媒体时有时无"的召回诱因；配合全局配速不增风控压力）
        if hits == [] and (target.get("keywords") or []):
            kw_q = " ".join(target["keywords"][:4])
            if kw_q and kw_q != q:
                hits, _ = engine_search.baidu_site_check(kw_q, domains, target.get("title") or "")
    except Exception as e:
        return {"channel_id": "media:" + media["id"], "channel_name": media["name"],
                "group": registry_media.group_of(media),
                "status": "error", "items": [], "note": f"渠道异常：{e}",
                "elapsed": round(time.time() - t0, 1)}
    if hits is None:  # 百度触发安全验证 → 渠道异常，不是"未收录"
        return {"channel_id": "media:" + media["id"], "channel_name": media["name"],
                "group": registry_media.group_of(media),
                "status": "error", "items": [],
                "note": _captcha_note(t0),
                "elapsed": round(time.time() - t0, 1)}
    # 站内搜索补充（有模板的媒体）
    if media.get("site_search"):
        try:
            extra = site_search(media, q)
            seen = {h["url"] for h in hits}
            for e in extra:
                if e["url"] not in seen:
                    e["similarity"] = round(title_similarity(e["title"], target.get("title") or ""), 2)
                    hits.append(e)
        except Exception:
            pass
    strong, weak = _classify(hits, target.get("title") or "")
    if strong:
        status, items, note = "hit", strong, f"收录 {len(strong)} 条"
        if weak:
            note += f"；另有 {len(weak)} 条疑似转载变体"
            items = strong + weak[:3]
    elif weak:
        status, items, note = "partial", weak[:3], f"疑似转载变体 {len(weak)} 条（标题相似度 0.35~0.60）"
    else:
        status, items, note = "miss", [], "未检出收录"
    return {"channel_id": "media:" + media["id"], "channel_name": media["name"],
            "group": registry_media.group_of(media),
            "status": status, "items": items, "note": note,
            "elapsed": round(time.time() - t0, 1)}


def site_search(media, query, want=8):
    """媒体站内搜索（有模板的）→ [{title,url,snippet,rank}]。"""
    url = media["site_search"].replace("{q}", urllib.parse.quote(query))
    page, _ = http_get(url, timeout=20)
    items = []
    for m in re.finditer(r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>', page, re.S):
        t = strip_tags(m.group(2))
        if 8 <= len(t) <= 80 and domain_of(m.group(1)):
            # 只保留属于该媒体域名的结果
            if any(domain_of(m.group(1)).endswith(d) for d in media["domains"]):
                items.append({"title": t, "url": m.group(1), "rank": len(items) + 1})
        if len(items) >= want:
            break
    return items


def broad_pass(target, pool, want_top=20, max_resolve=10):
    """v1.6 广撒网预检：一次百度标题检索，解析前 max_resolve 条真实链接按域名映射回媒体池。

    → {media_id: [items]}。仅作"已命中免 site: 复查"与弱命中补充依据；
    任何异常（含验证码 None）返回 {}——主流程退化为逐家 site:，不受影响。
    请求量：1 次检索 + ≤max_resolve 次链接解析，命中 ≥6 家媒体即回本。
    """
    q = _site_query_text(target)
    if not q:
        return {}
    try:
        results = engine_search.baidu_search(q, want_top=want_top)
    except Exception:
        return {}
    if not results:
        return {}
    dom2media = {}
    for m in pool:
        for d in m.get("domains") or []:
            dom2media[d] = m
    if not dom2media:
        return {}
    title = target.get("title") or ""
    out = {}
    for r in results[:max_resolve]:
        url = r.get("url") or ""
        if not url:
            continue
        try:
            real = engine_search.resolve_baidu_link(url) if "baidu.com/link" in url else url
        except Exception:
            continue
        dom = domain_of(real)
        if not dom:
            continue
        for d, m in dom2media.items():
            if dom == d or dom.endswith("." + d):
                out.setdefault(m["id"], []).append(
                    {"title": r.get("title", ""), "url": real,
                     "snippet": r.get("snippet", ""), "rank": r.get("rank", 0),
                     "similarity": round(title_similarity(r.get("title", ""), title), 2)})
                break
    return out


def check_all_media(target, tier=None, pool=None, broad=True):
    """检测全部（或指定层）媒体 → [ChannelHit]。tier: None|'tier1'|'tier2'|'tier3'；
    pool 显式传入时优先（地区层按 --regions 过滤后的子集）；
    v1.4：默认名单取 user_channels 有效名单（内置未停用 + 用户自定义）；
    v1.6：broad=True（默认）先做广撒网预检——强命中媒体免 site: 复查（请求量随分发
    广度等比下降），其弱命中可并入 miss 结果提升召回；broad=False 退回纯逐家 site:。"""
    if pool is None:
        import user_channels
        pools = {"tier1": user_channels.effective_tier1(),
                 "tier2": user_channels.effective_tier2(),
                 "tier3": user_channels.effective_tier3()}
        pool = pools.get(tier) if tier else None
        if pool is None:
            pool = user_channels.effective_core()
    pre_hits = {}
    if broad and len(pool) >= 8:
        try:
            pre_hits = broad_pass(target, pool)
        except Exception:
            pre_hits = {}
    title = target.get("title") or ""
    out = []
    for media in pool:
        try:
            pre = pre_hits.get(media["id"])
            if pre:
                strong_pre, weak_pre = _classify(pre, title)
                if strong_pre:
                    note = f"广撒网轮命中 {len(strong_pre)} 条（免 site: 复查）"
                    if weak_pre:
                        note += f"；另有 {len(weak_pre)} 条疑似转载变体"
                    out.append({"channel_id": "media:" + media["id"], "channel_name": media["name"],
                                "group": registry_media.group_of(media),
                                "status": "hit", "items": strong_pre + weak_pre[:3],
                                "note": note, "elapsed": 0.0})
                    continue
            hit = check_media(target, media)
            if pre and hit["status"] == "miss":
                # 广撒网轮弱命中（疑似变体）并入：site: 无结果时的互补召回
                weak_pre = _classify(pre, title)[1]
                if weak_pre:
                    hit["status"] = "partial"
                    hit["items"] = weak_pre[:3]
                    hit["note"] += f"；广撒网轮疑似变体 {len(weak_pre)} 条（标题相似度 0.35~0.60）"
            out.append(hit)
        except Exception as e:
            out.append({"channel_id": "media:" + media["id"], "channel_name": media["name"],
                        "group": registry_media.group_of(media),
                        "status": "error", "items": [], "note": str(e), "elapsed": 0.0})
        polite_sleep(1.2, 2.2)  # 媒体间隔节流，保护百度通道
    return out
