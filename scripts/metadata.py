# -*- coding: utf-8 -*-
"""元数据抓取（v1.3）：投放/发布时间与标题的页面级解析。

四级日期解析链（全部失败返回空串，绝不编造）：
1. meta 标签：article:published_time / pubdate / publishdate / weibo:article:create_at
2. JSON-LD：datePublished
3. 正文常见日期正则（2026-08-25 10:30 / 2026年08月25日 等）
4. URL 路径日期（/202608/25/、/2026-08-25/、c123_20260825）
"""
import re

from common import http_get, clean_space

# meta 日期：property 或 name 属性匹配，再取同标签内 content 值
_META_DATE_KEYS = ("article:published_time", "publishdate", "pubdate", "publish_time",
                   "publication_date", "weibo:article:create_at", "og:release_date")


def _normalize_date(raw):
    """各种日期表述 → YYYY-MM-DD（失败返回 ""）。"""
    if not raw:
        return ""
    m = re.search(r"(20\d{2})[-/年.](\d{1,2})[-/月.](\d{1,2})", raw)
    if not m:
        return ""
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return ""
    return f"{y:04d}-{mo:02d}-{d:02d}"


def parse_pubdate(html, url=""):
    """从文章页 HTML 解析发布日期 → 'YYYY-MM-DD' 或 ''（不编造）。"""
    if not html:
        return _pubdate_from_url(url)
    # 1) meta 标签
    for key in _META_DATE_KEYS:
        pat = r'<meta[^>]+(?:property|name|itemprop)="%s"[^>]+content="([^"]+)"' % re.escape(key)
        m = re.search(pat, html, re.I)
        if not m:  # 属性顺序颠倒的情况
            pat2 = r'<meta[^>]+content="([^"]+)"[^>]+(?:property|name)="%s"' % re.escape(key)
            m = re.search(pat2, html, re.I)
        if m:
            d = _normalize_date(m.group(1))
            if d:
                return d
    # 2) JSON-LD datePublished
    m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', html)
    if m:
        d = _normalize_date(m.group(1))
        if d:
            return d
    # 3) 正文日期（限定常见来源前缀，降低误抓）
    for pat in (r"(?:发布时间|发布日期|来源|时间)[：:\s]*(20\d{2}[-/年.]\d{1,2}[-/月.]\d{1,2}日?)",
                r"(20\d{2}[-/年.]\d{1,2}[-/月.]\d{1,2})\s+\d{1,2}:\d{2}",
                r"(20\d{2}[-/年.]\d{1,2}[-/月.]\d{1,2}日?)"):
        m = re.search(pat, html)
        if m:
            d = _normalize_date(m.group(1))
            if d:
                return d
    # 4) URL 路径日期兜底
    return _pubdate_from_url(url)


def _pubdate_from_url(url):
    """URL 路径中的日期（如 /202608/25/、/2026-08/25/、/c123_20260825.htm）。"""
    if not url:
        return ""
    for pat in (r"/(20\d{2})-(\d{2})-(\d{2})/",
                r"/(20\d{2})(\d{2})/(\d{2})/",
                r"(20\d{2})(\d{2})(\d{2})\.(?:s?html?|php|aspx)"):
        m = re.search(pat, url)
        if m:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if 1 <= mo <= 12 and 1 <= d <= 31:
                return f"{y:04d}-{mo:02d}-{d:02d}"
    return ""


def _page_title(html):
    for pat in (r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"',
                r"<title[^>]*>(.*?)</title>"):
        m = re.search(pat, html, re.S)
        if m:
            t = clean_space(re.sub(r"<[^>]+>", "", m.group(1)))
            if t:
                return t[:120]
    return ""


def enrich_item(url, timeout=15):
    """抓文章页 → {'pub_date', 'title'}。永不抛异常；失败返回 {'pub_date': '', 'title': ''}。"""
    empty = {"pub_date": "", "title": ""}
    try:
        if not (url or "").startswith("http"):
            return empty
        html, final_url = http_get(url, timeout=timeout, mobile=True)
        return {"pub_date": parse_pubdate(html, final_url), "title": _page_title(html)}
    except Exception:
        return empty


def enrich_items(channel_hits, per_group=10, groups=("tier1", "tier2", "tier3", "social")):
    """对检测结果条目回填发布/投放时间（就地在 item 上加 pub_date 字段）。

    控量：每组渠道最多探测 per_group 条；永不抛异常。
    """
    import time
    counters = {g: 0 for g in groups}
    for ch in channel_hits:
        g = ch.get("group")
        if g not in counters:
            continue
        for it in ch.get("items", []):
            if counters[g] >= per_group:
                break
            if it.get("pub_date"):
                continue
            url = it.get("url") or ""
            if not url.startswith("http"):
                continue
            meta = enrich_item(url)
            if meta["pub_date"]:
                it["pub_date"] = meta["pub_date"]
                counters[g] += 1
            time.sleep(0.4)
    return channel_hits
