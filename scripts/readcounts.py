# -*- coding: utf-8 -*-
"""阅读量/播放量/互动数据抓取：对检测结果中可识别平台的 URL 逐条探测。

覆盖（2026-08 实测可用性）：
- 东方财富/财富号：页面内嵌 showCount/readCount，或 emcreative 接口
- 网易：c.m.163.com/nc/article/{docid}/full.html 与跟贴接口
- 腾讯新闻：页面内 read_count / r.inews.qq.com get_full_info
- 雪球：先访问首页拿 cookie 再调 statuses/show.json（view_count）
- B站（v1.3）：video/BV* → web-interface/view 接口 stat.view（type=video 播放量）
- 头条号/百家号（v1.3）：页面内嵌计数尽力探测（type=article）
- 微信公众号：阅读量需登录态，公开通道拿不到——如实返回 None+note
- 抖音/快手/小红书（v1.3）：播放量需登录态——如实标注，绝不编造。
其余平台返回 None。
"""
import json
import re
import time
import urllib.request
from urllib.parse import urlparse

from common import http_get, CTX, UA_POOL_DESKTOP


def _count_from_patterns(page, keys=("readCount", "read_count", "showCount", "viewCount",
                                     "view_count", "clickCount", "pv", "cnt")):
    for k in keys:
        for m in re.finditer(r'"%s"\s*:\s*"?(\d{3,})' % k, page):
            return int(m.group(1))
    return None


def probe(url, timeout=15):
    """单 URL 阅读量/播放量探测 → dict 或 None。永不抛异常。
    返回字段：{platform, reads, type(article|video), note?}。reads=None 表示拿不到（附 note）。"""
    try:
        host = (urlparse(url).hostname or "").lower()
        if "mp.weixin.qq.com" in host:
            return {"platform": "微信公众号", "reads": None, "type": "article",
                    "note": "微信阅读量需登录态，公开通道不可得（如实标注）"}
        if "douyin.com" in host or "iesdouyin.com" in host:
            return {"platform": "抖音", "reads": None, "type": "video",
                    "note": "播放量需登录态，公开通道不可得（如实标注）"}
        if "kuaishou.com" in host or "chenzhongtech.com" in host:
            return {"platform": "快手", "reads": None, "type": "video",
                    "note": "播放量需登录态，公开通道不可得（如实标注）"}
        if "xiaohongshu.com" in host or "xhscdn.com" in host:
            return {"platform": "小红书", "reads": None, "type": "article",
                    "note": "互动数据需登录态，公开通道不可得（如实标注）"}
        if "bilibili.com" in host or "b23.tv" in host:
            return _bilibili(url, timeout)
        if "eastmoney.com" in host:
            return _eastmoney(url, timeout)
        if "163.com" in host:
            return _netease(url, timeout)
        if "qq.com" in host:
            return _tencent(url, timeout)
        if "xueqiu.com" in host:
            return _xueqiu(url, timeout)
        page, _ = http_get(url, timeout=timeout, mobile=True)
        n = _count_from_patterns(page)
        if n is not None:
            platform = "头条号" if "toutiao.com" in host else (
                "百家号" if "baijiahao.baidu.com" in host else host)
            return {"platform": platform, "reads": n, "type": "article"}
        return None
    except Exception:
        return None


def _bilibili(url, timeout):
    """B站视频播放量：api.bilibili.com/x/web-interface/view?bvid=... → stat.view。"""
    m = re.search(r"/(BV[0-9A-Za-z]+)", url)
    if not m:
        return {"platform": "B站", "reads": None, "type": "video",
                "note": "非 /video/BV* 链接，无法取播放量"}
    try:
        api = "https://api.bilibili.com/x/web-interface/view?bvid=" + m.group(1)
        txt, _ = http_get(api, timeout=timeout, headers={"Referer": "https://www.bilibili.com/"})
        d = json.loads(txt)
        view = (d.get("data") or {}).get("stat", {}).get("view")
        if view is None:
            return {"platform": "B站", "reads": None, "type": "video",
                    "note": "B站接口未返回播放量（接口风控或稿件已删）"}
        return {"platform": "B站", "reads": int(view), "type": "video"}
    except Exception:
        return None


def _eastmoney(url, timeout):
    page, _ = http_get(url, timeout=timeout, headers={"Referer": "https://www.eastmoney.com/"})
    n = _count_from_patterns(page)
    if n is None:
        m = re.search(r"/news/(\d{6,})", url)
        if m:
            try:
                api = ("https://emcreative.eastmoney.com/app_fortune/article/info?articleId="
                       + m.group(1) + "&version=1&product=fortune&device=web")
                txt, _ = http_get(api, timeout=timeout)
                n = _count_from_patterns(txt)
            except Exception:
                pass
    if n is None:
        return None
    return {"platform": "东方财富", "reads": n, "type": "article"}


def _netease(url, timeout):
    m = re.search(r"/(?:dy/article|v2/article/detail)/([A-Za-z0-9]+)\.html", url)
    if not m:
        return None
    docid = m.group(1)
    for api in (f"https://c.m.163.com/nc/article/{docid}/full.html",
                "https://comment.api.163.com/api/v1/products/a2869674571f77b5a0867c3d71db5856"
                f"/lists?ibc=newspc&limit=5&show=ttl&tpl=1&docId={docid}"):
        try:
            txt, _ = http_get(api, timeout=timeout, headers={"Referer": "https://www.163.com/"})
            n = _count_from_patterns(txt, keys=("pv", "views", "readCount", "totalCount", "tcount"))
            if n is not None:
                return {"platform": "网易", "reads": n, "type": "article"}
            cm = re.search(r'"(?:commentCount|comments)"\s*:\s*"?(\d+)', txt)
            if cm:
                return {"platform": "网易", "reads": None, "comments": int(cm.group(1)),
                        "type": "article", "note": "仅取得跟贴数"}
        except Exception:
            continue
    return None


def _tencent(url, timeout):
    page, _ = http_get(url, timeout=timeout, headers={"Referer": "https://news.qq.com/"})
    n = _count_from_patterns(page)
    if n is None:
        m = re.search(r"/rain/a/([0-9A-Za-z]+)", url)
        if m:
            try:
                api = ("https://r.inews.qq.com/web_feed/get_full_info?aid=" + m.group(1)
                       + "&tm=1&chlid=1&src=1&rows=1&tag=1")
                txt, _ = http_get(api, timeout=timeout, headers={"Referer": "https://news.qq.com/"})
                n = _count_from_patterns(txt)
            except Exception:
                pass
    if n is None:
        return None
    return {"platform": "腾讯新闻", "reads": n, "type": "article"}


def _xueqiu(url, timeout):
    import http.cookiejar
    m = re.search(r"/(\d{6,})", url)
    if not m:
        return None
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj),
                                     urllib.request.HTTPSHandler(context=CTX))
    op.addheaders = [("User-Agent", UA_POOL_DESKTOP[0]), ("Accept-Language", "zh-CN,zh;q=0.9")]
    try:
        op.open("https://xueqiu.com/", timeout=timeout).read()
        time.sleep(1)
        with op.open(f"https://xueqiu.com/statuses/show.json?id={m.group(1)}", timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8", "ignore"))
        n = d.get("view_count")
        if n is None:
            return None
        return {"platform": "雪球", "reads": int(n), "type": "article"}
    except Exception:
        return None


def enrich_items(channel_hits, max_probe=30):
    """对检测结果条目批量补充阅读量/播放量。就地在 item 上加 read_data 字段。"""
    probed = 0
    for ch in channel_hits:
        if ch.get("group") not in ("tier1", "tier2", "tier3", "social"):
            continue
        for it in ch.get("items", []):
            if probed >= max_probe:
                return
            url = it.get("url") or ""
            if not url.startswith("http"):
                continue
            rd = probe(url)
            if rd:
                it["read_data"] = rd
                probed += 1
            time.sleep(0.6)
