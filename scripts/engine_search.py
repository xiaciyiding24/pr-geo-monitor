# -*- coding: utf-8 -*-
"""搜索引擎收录检测：百度（urllib 主力）/ 必应（webbridge 真实浏览器）/ 搜狗 / 360 / 夸克（尽力）。

背景（2026-08 实测）：
- 百度 urllib 脚本化可用（Referer + BAIDUID cookie），是主力通道
- 必应对无头 urllib 请求降级返回无关结果，必须走真实浏览器（webbridge）
- 360/夸克尽力而为，失败标 error 不中断

v1.5 百度通道四重防护（修复"触发一次安全验证后整轮大面积跳过"）：
1. 会话指纹一致性：进程内固定 UA + 随机 BAIDUID（原 BAIDUID=1 假 cookie + 每请求换 UA
   是典型风控指纹，为触发安全验证的主要诱因之一）
2. 全局配速：搜索与跳转解析共用最小间隔（BAIDU_MIN_INTERVAL），请求量增速受控
3. 熔断器跨进程落盘：触发后写 data/baidu_state.json，复跑进程尊重冷却期，避免重启即再撞
4. SERP 解析失败识别：页面非空、非验证码、非"无结果"页但解析 0 条 → LAST_PARSE_FAILED=True，
   调用方标 error 而非 miss（原先解析失败被误标"未收录"，造成假阴性）
"""
import hashlib
import json as _json
import os
import random
import re
import time
import urllib.parse

import common
from common import http_get, strip_tags, polite_sleep, domain_of, title_similarity


def _mk_hit(channel_id, channel_name, status, items=None, note="", elapsed=0.0):
    return {"channel_id": channel_id, "channel_name": channel_name, "group": "search",
            "status": status, "items": items or [], "note": note, "elapsed": round(elapsed, 1)}


# ---------------- 百度（urllib 主力） ----------------
# 验证码熔断器：触发安全验证后 10 分钟内不再请求百度（2026-08-25 冒烟实测：
# 连续高频 site: 查询会触发百度安全验证，若不熔断会持续恶化封锁）
# v1.5：triggered_at 记录触发时刻（调用方区分"本轮实际撞验证码"与"熔断期内跳过"）；
# 冷却状态落盘 data/baidu_state.json（PR_GEO_BAIDU_STATE 可覆写，测试隔离用）
CAPTCHA_COOLDOWN = {"until": 0.0, "triggered_at": 0.0}
CAPTCHA_COOLDOWN_SECONDS = 600
BAIDU_STATE_PATH = os.environ.get("PR_GEO_BAIDU_STATE") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "baidu_state.json")

# 全局配速：任意两次百度请求（搜索 + 跳转解析）之间的最小间隔秒。
# v1.5 实测口径：单目标全量 67 家核心媒体 ≈ 150~260 次百度请求，无配速时 10 分钟内打完必触发风控
BAIDU_MIN_INTERVAL = 2.2
_LAST_BAIDU_TS = {"t": 0.0}

# 会话指纹：进程内生成一次并全程复用（同一 cookie 配同一 UA 才像真实浏览器会话）
_BAIDU_SESSION = {"ua": None, "baiduid": ""}

# 最近一次 baidu_search 是否 SERP 解析失败（True=页面结构变化风险，调用方应标 error 而非 miss）
LAST_PARSE_FAILED = False

# 百度"确实无结果"页特征（命中任一 → 真 miss；否则解析 0 条视为结构异常）
_BAIDU_NO_RESULT_MARKERS = ("很抱歉，没有找到", "抱歉没有找到", "没有找到相关", "无相关结果",
                            "找不到相关")


def _baidu_session():
    if not _BAIDU_SESSION["ua"]:
        _BAIDU_SESSION["ua"] = random.choice(common.UA_POOL_DESKTOP)
        _BAIDU_SESSION["baiduid"] = hashlib.md5(
            (str(random.random()) + str(time.time())).encode("utf-8")).hexdigest().upper()[:32]
    return _BAIDU_SESSION


def _baidu_headers():
    s = _baidu_session()
    return {"User-Agent": s["ua"], "Referer": "https://www.baidu.com/",
            "Cookie": "BAIDUID=" + s["baiduid"]}


def _baidu_pace():
    """全局配速：保证与上一次百度请求间隔 ≥ BAIDU_MIN_INTERVAL（含随机抖动）。"""
    wait = _LAST_BAIDU_TS["t"] + BAIDU_MIN_INTERVAL - time.time()
    if wait > 0:
        time.sleep(wait + random.uniform(0.2, 0.9))
    _LAST_BAIDU_TS["t"] = time.time()


def _set_cooldown(seconds=CAPTCHA_COOLDOWN_SECONDS):
    CAPTCHA_COOLDOWN["until"] = time.time() + seconds
    CAPTCHA_COOLDOWN["triggered_at"] = time.time()
    try:
        common.write_json(BAIDU_STATE_PATH,
                          {"captcha_until": CAPTCHA_COOLDOWN["until"],
                           "captcha_at": CAPTCHA_COOLDOWN["triggered_at"]})
    except Exception:
        pass


def _load_cooldown():
    """从磁盘恢复冷却状态（跨进程共享；文件缺失/损坏时静默忽略）。"""
    d = common.read_json(BAIDU_STATE_PATH, default=None)
    if isinstance(d, dict):
        until = float(d.get("captcha_until") or 0)
        if until > time.time():
            CAPTCHA_COOLDOWN["until"] = until
            CAPTCHA_COOLDOWN["triggered_at"] = float(d.get("captcha_at") or 0)


def cooldown_status():
    """当前熔断状态 → {active, until, triggered_at}。调用方据此生成如实文案。"""
    return {"active": time.time() < CAPTCHA_COOLDOWN["until"],
            "until": CAPTCHA_COOLDOWN["until"],
            "triggered_at": CAPTCHA_COOLDOWN.get("triggered_at", 0.0)}


_load_cooldown()  # 模块加载即尊重上一次进程留下的冷却期


def baidu_search(query, want_top=20, retry_on_captcha=True):
    """百度网页搜索 → 结果列表；触发验证码时返回 None（=渠道异常，调用方降级）。

    v1.5：会话指纹一致 + 全局配速 + 熔断跨进程；
    解析 0 条且页面不像"无结果页"时置 LAST_PARSE_FAILED=True（调用方应标 error 防
    假阴性——此前这类情况被误标 miss"未收录"）。
    """
    global LAST_PARSE_FAILED
    if time.time() < CAPTCHA_COOLDOWN["until"]:
        return None  # 熔断期内直接失败，不再请求
    LAST_PARSE_FAILED = False
    _baidu_pace()
    url = "https://www.baidu.com/s?wd=" + urllib.parse.quote(query) + "&rn=50"
    page, _ = http_get(url, headers=_baidu_headers())
    captcha = ("百度安全验证" in page) or ("wappass.baidu.com" in page)
    if captcha:
        if retry_on_captcha:
            time.sleep(30)  # 冷却后重试一次（配合全局配速，比 v1.4 的 45s 更快解锁）
            return baidu_search(query, want_top=want_top, retry_on_captcha=False)
        _set_cooldown()
        return None
    results = []
    for m in re.finditer(r'<h3[^>]*class="[^"]*c-title[^"]*"[^>]*>.*?<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
                         page, re.S):
        u, t = m.group(1), strip_tags(m.group(2))
        if u.startswith("http"):
            results.append({"title": t, "url": u})
    if not results:
        for m in re.finditer(r'<h3[^>]*>\s*<a[^>]+href="(http[^"]+)"[^>]*>(.*?)</a>', page, re.S):
            results.append({"title": strip_tags(m.group(2)), "url": m.group(1)})
    if not results and page and not _is_no_result_page(page):
        LAST_PARSE_FAILED = True  # 页面非空、非验证码、非"无结果"页 → 结构解析失败
    return results[:want_top]


def _is_no_result_page(page):
    return any(k in page for k in _BAIDU_NO_RESULT_MARKERS)


def resolve_baidu_link(link_url, timeout=12):
    """解析 baidu.com/link?url=... 跳转拿真实 URL。失败返回原链接。
    v1.5：跳转解析同样计入百度全局配速与会话（此前不受限，是请求量主源头）。"""
    if "baidu.com/link" not in link_url:
        return link_url
    try:
        _baidu_pace()
        _, final = http_get(link_url, timeout=timeout, headers=_baidu_headers())
        return final
    except Exception:
        return link_url


def baidu_site_check(query, domains, target_title="", max_resolve=3):
    """百度收录检测：site:domain 关键词 → (命中条目, 耗时秒)。

    返回 hits=None 表示百度触发安全验证（渠道异常），调用方必须标 error 而非 miss。
    v1.5 变更：
    - 每域名跳转解析上限 8 → 3（max_resolve 可调；单目标请求量约降 60%，明细仍够判定）
    - SERP 解析失败直接抛 RuntimeError（调用方标 error，防假阴性 miss）
    - 熔断期内不再做无意义重试（旧重试在冷却期必返回 None，白等 3~5 秒/媒体）
    """
    global LAST_PARSE_FAILED
    t0 = time.time()
    hits = []
    for d in domains[:2]:  # 每媒体最多 2 个域名
        LAST_PARSE_FAILED = False  # 调用点自查自清：只认本次 baidu_search 的结果（防跨调用残留）
        raw = baidu_search(f"site:{d} {query}")
        if raw is None:
            return None, round(time.time() - t0, 1)  # 验证码熔断 → 渠道异常
        if LAST_PARSE_FAILED:
            raise RuntimeError(f"百度 SERP 解析失败（site:{d}），页面结构疑似变化，本轮无法判定")
        for r in raw[:max_resolve]:
            real = resolve_baidu_link(r["url"])
            hits.append({"title": r["title"], "url": real, "rank": len(hits) + 1,
                         "similarity": round(title_similarity(r["title"], target_title), 2) if target_title else 0.0})
        polite_sleep(1.5, 2.5)
    return hits, round(time.time() - t0, 1)


# ---------------- 搜狗网页 ----------------
def sogou_web_check(query, target_title=""):
    """搜狗网页搜索（与搜狗微信共用反爬特性，urllib 可用性一般，失败即降级）。"""
    import time
    t0 = time.time()
    url = "https://www.sogou.com/web?query=" + urllib.parse.quote(query)
    try:
        page, _ = http_get(url, headers={"Referer": "https://www.sogou.com/"})
    except Exception as e:
        return [], f"sogou_web 请求失败：{e}", round(time.time() - t0, 1)
    if "antispider" in page.lower() or "验证码" in page[:2000]:
        return [], "sogou_web 触发反爬（antispider）", round(time.time() - t0, 1)
    hits = []
    for m in re.finditer(r'<h3[^>]*>\s*<a[^>]+href="(/link\?url=[^"]+|https?://[^"]+)"[^>]*>(.*?)</a>', page, re.S):
        u, t = m.group(1), strip_tags(m.group(2))
        if u.startswith("/link"):
            u = "https://www.sogou.com" + u.replace("&amp;", "&")
        hits.append({"title": t, "url": u, "rank": len(hits) + 1,
                     "similarity": round(title_similarity(t, target_title), 2) if target_title else 0.0})
        if len(hits) >= 10:
            break
    return hits, "", round(time.time() - t0, 1)


# ---------------- 360 / 夸克（尽力） ----------------
_SO360_BLOCK_MARKERS = ("请输入验证码", "安全验证", "antispider", "verify.so.com",
                        "您的访问存在异常", "网络不给力")


def so360_check(query, target_title=""):
    import time
    t0 = time.time()
    url = "https://www.so.com/s?q=" + urllib.parse.quote(query)
    try:
        page, _ = http_get(url, headers={"Referer": "https://www.so.com/"})
    except Exception as e:
        return [], f"so360 请求失败：{e}", round(time.time() - t0, 1)
    hits = []
    for m in re.finditer(r'<h3[^>]*class="[^"]*res-title[^"]*"[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', page, re.S):
        u, t = m.group(1), strip_tags(m.group(2))
        if u.startswith("http"):
            hits.append({"title": t, "url": u, "rank": len(hits) + 1,
                         "similarity": round(title_similarity(t, target_title), 2) if target_title else 0.0})
        if len(hits) >= 10:
            break
    if hits:
        return hits, "", round(time.time() - t0, 1)
    # v1.8：反爬页与"确实无结果"分开返回——旧写法把两者合成一句含"无结果"的 note，
    # 调用方按 note 里有没有"无结果"判状态，于是拦截页被记成 360『未检索到』（假阴性）
    if any(k in page for k in _SO360_BLOCK_MARKERS):
        return [], "so360 触发安全验证/反爬拦截，本轮未完成检索", round(time.time() - t0, 1)
    return [], "", round(time.time() - t0, 1)


# ---------------- 必应（webbridge 真实浏览器） ----------------
def bing_check_via_webbridge(query, wb_client, target_title=""):
    """必应收录检测：webbridge 真实浏览器渲染必应 SERP（urllib 已被降级，不可用）。

    wb_client: wb.WebBridge 实例（调用方负责 daemon 存活检查）。
    返回 (hits, note)。
    """
    import json as _json
    url = "https://www.bing.com/search?q=" + urllib.parse.quote(query) + "&mkt=zh-CN&count=20"
    try:
        wb_client.navigate(url, group_title="pr-geo 必应检测")
        wb_client.wait(2.5)
        try:  # v1.6 拟人化轻滚动（去机器人节奏；不影响 SERP 解析）
            import humanize
            humanize.scroll_human(wb_client, steps=2)
            wb_client.wait(0.8)
        except Exception:
            pass
        html = wb_client.evaluate("document.documentElement.outerHTML")
        if not isinstance(html, str):
            return [], "必应：webbridge 未返回页面 HTML"
        hits = []
        for m in re.finditer(r'<li class="b_algo".*?<h2[^>]*><a[^>]+href="(http[^"]+)"[^>]*>(.*?)</a></h2>(.*?)</li>',
                             html, re.S):
            u, t = m.group(1), strip_tags(m.group(2))
            snip = strip_tags(re.search(r'<p[^>]*>(.*?)</p>', m.group(3), re.S).group(1)
                              if re.search(r'<p[^>]*>(.*?)</p>', m.group(3), re.S) else "")
            hits.append({"title": t, "url": u, "snippet": snip[:120], "rank": len(hits) + 1,
                         "similarity": round(title_similarity(t, target_title), 2) if target_title else 0.0})
            if len(hits) >= 15:
                break
        return hits, ""
    except Exception as e:
        return [], f"必应 webbridge 检测失败：{e}"


# ---------------- 总入口 ----------------
def check_search_engines(target, wb_client=None, engines=None):
    """对一个 target 跑全部搜索引擎收录检测 → [ChannelHit]。

    查询词：标题精确（加引号）+ 关键词组合；site: 检索在 media/social 层使用。
    """
    kw = " ".join(target.get("keywords") or [])
    title = target.get("title") or ""
    q_exact = f'"{title}"' if title else kw
    out = []

    # 百度（主力）
    global LAST_PARSE_FAILED
    LAST_PARSE_FAILED = False  # 调用点自查自清（防跨调用残留）
    try:
        raw = baidu_search(q_exact)
        if raw is None:
            out.append(_mk_hit("baidu", "百度", "error", note="触发安全验证，稍后重试或降低频率"))
        elif LAST_PARSE_FAILED:
            out.append(_mk_hit("baidu", "百度", "error", note="SERP 解析失败（页面结构疑似变化），本轮无法判定"))
        elif not raw:
            out.append(_mk_hit("baidu", "百度", "miss", note="未检索到（标题精确匹配）"))
        else:
            for r in raw:
                r["url"] = resolve_baidu_link(r["url"])
                r["similarity"] = round(title_similarity(r["title"], title), 2) if title else 0.0
            out.append(_mk_hit("baidu", "百度", "hit", items=raw, note=f"检索到 {len(raw)} 条"))
    except Exception as e:
        out.append(_mk_hit("baidu", "百度", "error", note=str(e)))

    # 必应（webbridge）
    if wb_client is not None:
        hits, note = bing_check_via_webbridge(q_exact, wb_client, title)
        if hits:
            out.append(_mk_hit("bing", "必应", "hit", items=hits, note=f"检索到 {len(hits)} 条"))
        elif note:
            out.append(_mk_hit("bing", "必应", "error", note=note))
        else:
            out.append(_mk_hit("bing", "必应", "miss", note="未检索到（标题精确匹配）"))
    else:
        out.append(_mk_hit("bing", "必应", "skipped", note="webbridge 未启用，必应纯脚本通道已失效故跳过"))

    # 搜狗网页
    hits, note, _ = sogou_web_check(q_exact, title)
    if hits:
        out.append(_mk_hit("sogou_web", "搜狗(网页)", "hit", items=hits, note=f"检索到 {len(hits)} 条"))
    elif note:
        out.append(_mk_hit("sogou_web", "搜狗(网页)", "error", note=note))
    else:
        out.append(_mk_hit("sogou_web", "搜狗(网页)", "miss", note="未检索到"))

    # 360
    hits, note, _ = so360_check(q_exact, title)
    if hits:
        out.append(_mk_hit("so360", "360搜索", "hit", items=hits, note=f"检索到 {len(hits)} 条"))
    elif note:  # 请求失败 / 反爬拦截：本轮没跑通，不是"未收录"
        out.append(_mk_hit("so360", "360搜索", "error", note=note))
    else:
        out.append(_mk_hit("so360", "360搜索", "miss", note="未检索到"))

    return out
