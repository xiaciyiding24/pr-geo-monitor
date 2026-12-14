# -*- coding: utf-8 -*-
"""自媒体平台检测（10 平台）。

通道实现：
- sogou_wechat：搜狗微信三段式（Playwright 真实 Chrome：搜索 → /link 中间页 → mp.weixin 正文），来自 tools_icbc/crawl_wechat.py 已验证方案
- wb_insite：webbridge 真实浏览器（登录态）站内直搜（v1.1，social_insite.py），失败降级百度 site: 侧写
- baidu_site：百度 site:域名 检索（urllib，engine_search.baidu_site_check 复用）
- weibo_api：m.weibo.cn 容器接口（可取博文+互动数）
- bilibili_api：B站 web 搜索接口（可取视频/专栏+播放量）
- none：无公开通道（视频号），如实标注
"""
import json
import re
import urllib.parse

import engine_search
from common import http_get, clean_space, title_similarity, polite_sleep, domain_of


# ---------------- 搜狗微信三段式（Playwright） ----------------
class SogouWechat:
    """搜狗微信搜索：真实 Chrome 通道（无头也可，antispider 时暂停重试一次）。"""

    def __init__(self):
        self._pw = None
        self._browser = None
        self._page = None
        self.nav_error = ""  # v1.8：检索是否真的发生过（启动失败/导航异常/反爬未破 → 不能报"未命中"）

    def _ensure(self):
        if self._page is not None:
            return
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.nav_error = "Playwright 未安装"
            raise
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(channel="chrome", headless=True)
        except Exception as e:
            self.nav_error = f"Chrome 启动失败：{e}"
            self._pw.stop()
            self._pw = None
            raise
        ctx = self._browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            locale="zh-CN")
        self._page = ctx.new_page()
        try:  # 预热首页降低风控
            self._page.goto("https://weixin.sogou.com/", timeout=15000)
            self._page.wait_for_timeout(1200)
        except Exception:
            pass

    def search(self, query, max_pages=1):
        """搜索 → [(title, sogou_link)]。"""
        self._ensure()
        import time
        out = []
        for pg in range(1, max_pages + 1):
            q = urllib.parse.quote(query)
            url = f"https://weixin.sogou.com/weixin?type=2&query={q}&page={pg}"
            try:
                self._page.goto(url, timeout=20000)
                self._page.wait_for_timeout(2500)
                html = self._page.content()
                if "antispider" in html.lower() or "验证" in html[:3000]:
                    time.sleep(30)
                    self._page.goto(url, timeout=20000)
                    self._page.wait_for_timeout(2500)
                    html = self._page.content()
                    if "antispider" in html.lower() or "验证" in html[:3000]:
                        # 复打仍是验证页：本轮等于没检索到，解析空白页得到 0 条不是"未收录"
                        self.nav_error = "搜狗微信持续触发反爬（antispider）"
                        break
            except Exception as e:
                self.nav_error = f"搜狗微信检索页导航失败：{e}"
                break
            items = re.findall(r'<h3>\s*<a[^>]+href="(/link\?url=[^"]+)"[^>]*>(.*?)</a>', html, re.S)
            if not items:
                items = re.findall(r'<a[^>]+href="(/link\?url=[^"]+)"[^>]*uigs[^>]*>(.*?)</a>', html, re.S)
            for link, t in items:
                title = clean_space(re.sub(r"<[^>]+>", "", t))
                if title:
                    out.append((title, "https://weixin.sogou.com" + link.replace("&amp;", "&")))
            if len(items) < 10:
                break
            time.sleep(2)
        return out

    def resolve(self, sogou_link):
        """sogou /link 中间页 → mp.weixin 真实 URL。"""
        try:
            body = self._page.evaluate(
                "async (l) => { const r = await fetch(l, {redirect:'follow'}); return await r.text(); }",
                sogou_link)
            if "window.location.replace" not in body and "mp.weixin.qq.com" not in body:
                return ""
            pg2 = self._page.context.new_page()
            try:
                pg2.set_content(body)
                pg2.wait_for_timeout(3500)
                url = pg2.url
                return url if "mp.weixin.qq.com" in url else ""
            finally:
                pg2.close()
        except Exception:
            return ""

    def fetch_wechat_article(self, url):
        """抓 mp.weixin 正文页 → (title, account, pub_time, content)。"""
        # v1.8：改走 common.http_get——此前这里手搓 urlopen + _create_unverified_context，
        # 等于在 TLS 校验之外另开一条永久放行的旁路（正文直接进情感/GEO 判定）。
        body, _ = http_get(url, timeout=20, mobile=True)
        t = re.search(r'id="activity-name"[^>]*>(.*?)</h1>', body, re.S)
        acc = re.search(r'id="js_name"[^>]*>(.*?)</', body, re.S)
        import time as _t
        pub = ""
        m = re.search(r"var createTime\s*=\s*['\"](\d{4}-\d{2}-\d{2}[^'\"]*)['\"]", body)
        if m:
            pub = m.group(1)
        else:
            m = re.search(r"var oriCreateTime\s*=\s*['\"]([0-9]{9,11})['\"]", body)
            if m:
                pub = _t.strftime("%Y-%m-%d", _t.localtime(int(m.group(1))))
        c = re.search(r'<div[^>]*id="js_content"[^>]*>(.*?)</div>\s*<script', body, re.S)
        content = clean_space(re.sub(r"<[^>]+>", "", c.group(1))) if c else ""
        return (clean_space(re.sub(r"<[^>]+>", "", t.group(1))) if t else "",
                clean_space(re.sub(r"<[^>]+>", "", acc.group(1))) if acc else "",
                pub, content[:600])

    def close(self):
        for x in (self._page, self._browser):
            try:
                if x is not None:
                    x.close()
            except Exception:
                pass
        try:
            if self._pw is not None:
                self._pw.stop()
        except Exception:
            pass
        self._page = self._browser = self._pw = None


def sogou_wechat_check(target, max_items=6):
    """搜狗微信通道 → (items, note)。item: {title,url,account,date,similarity}"""
    crawler = SogouWechat()
    try:
        q = (target.get("title") or " ".join(target.get("keywords") or [])).strip()
        raw = crawler.search(q)
        keys = target.get("keywords") or ([target["title"]] if target.get("title") else [])
        picked, seen = [], set()
        for title, link in raw:
            if len(picked) >= max_items:
                break
            if keys and not any(k in title for k in keys):
                continue
            url = crawler.resolve(link)
            if not url or url in seen:
                continue
            seen.add(url)
            wtitle, account, pub, _ = crawler.fetch_wechat_article(url)
            item_title = wtitle or title
            picked.append({"title": item_title, "url": url, "account": account,
                           "date": pub[:10], "rank": len(picked) + 1,
                           "similarity": round(title_similarity(item_title, target.get("title") or ""), 2)})
        note = "搜狗微信主通道" + (f"，命中 {len(picked)} 篇" if picked else "，未命中（注意公开索引仅约6个月）")
        if crawler.nav_error and not picked:
            # 通道没跑完就一条没有 → 渠道异常（返回 None 让上层降级百度 site: 侧写），
            # 不能记作"该媒体未收录"：这是本工具唯一结论，假阴性直接误导公关判断
            return None, f"搜狗微信通道未完成检索（{crawler.nav_error}）"
        return picked, note
    except ImportError:
        return None, "Playwright 未安装，搜狗微信通道降级（可 pip install playwright && playwright install chromium）"
    except Exception as e:
        return None, f"搜狗微信通道失败：{e}"
    finally:
        crawler.close()


# ---------------- 微博 m站 API ----------------
def weibo_check(target, want=10):
    """m.weibo.cn 容器接口搜索 → (items, note)。可含转发/评论/点赞数。"""
    q = target.get("title") or " ".join(target.get("keywords") or [])
    url = ("https://m.weibo.cn/api/container/getIndex?containerid=100103type%3D1%26q%3D"
           + urllib.parse.quote(q) + "&page_type=searchall")
    try:
        txt, _ = http_get(url, headers={"Referer": "https://m.weibo.cn/"}, timeout=20, mobile=True)
        data = json.loads(txt)
    except Exception as e:
        return None, f"微博接口失败：{e}"
    items = []
    try:
        cards = data.get("data", {}).get("cards", [])
        for card in cards:
            card_group = card.get("card_group") or [card]
            for mb in card_group:
                if mb.get("card_type") not in (9, 11):
                    continue
                blog = mb.get("mblog") or mb
                text = clean_space(re.sub(r"<[^>]+>", "", blog.get("text") or ""))
                user = (blog.get("user") or {}).get("screen_name", "")
                items.append({
                    "title": text[:60], "url": f"https://m.weibo.cn/detail/{blog.get('id','')}",
                    "author": user, "reposts": blog.get("reposts_count", 0),
                    "comments": blog.get("comments_count", 0), "likes": blog.get("attitudes_count", 0),
                    "rank": len(items) + 1,
                    "similarity": round(title_similarity(text, target.get("title") or ""), 2)})
                if len(items) >= want:
                    break
            if len(items) >= want:
                break
    except Exception as e:
        return None, f"微博解析失败：{e}"
    return items, ("微博接口命中 " + str(len(items)) + " 条") if items else "微博接口未命中"


# ---------------- B站 ----------------
def bilibili_check(target, want=10):
    """B站 web 搜索接口 → (items, note)。视频与专栏均可命中；items=None 表示通道异常。

    v1.8：区分"接口没跑通"与"跑通但零结果"——旧实现把请求异常和 -412 风控响应
    都吞成空列表，最终在报告里显示为『B站未收录』，是假阴性的直接来源。"""
    q = target.get("title") or " ".join(target.get("keywords") or [])
    items = []
    failed = []
    for search_type in ("video", "article"):
        url = ("https://api.bilibili.com/x/web-interface/search/type?search_type="
               + search_type + "&keyword=" + urllib.parse.quote(q))
        try:
            txt, _ = http_get(url, headers={"Referer": "https://www.bilibili.com/"}, timeout=20)
            data = json.loads(txt)
        except Exception as e:
            failed.append(f"{search_type}:{type(e).__name__}")
            continue
        code = data.get("code")
        if code not in (0, None):
            # -412 风控 / -101 未登录 等：接口应答了但不是结果，不能当"未命中"
            failed.append(f"{search_type}:code={code}")
            continue
        for r in (data.get("data", {}).get("result") or [])[:want]:
            if search_type == "article" and not r.get("id"):
                continue  # article 结果缺 id 时无法构造链接，跳过
            title = clean_space(re.sub(r"<[^>]+>", "", r.get("title", "")))
            item = {"title": title,
                    "url": ("https://www.bilibili.com/video/" + r.get("bvid", "")
                            if search_type == "video"
                            else "https://www.bilibili.com/read/cv" + str(r.get("id", ""))),
                    "author": r.get("author", ""), "rank": len(items) + 1,
                    "similarity": round(title_similarity(title, target.get("title") or ""), 2)}
            if search_type == "video":
                item["plays"] = r.get("play", 0)
            items.append(item)
            if len(items) >= want:
                break
        if len(items) >= want:
            break
    if failed and len(items) == 0:
        return None, "B站接口本轮未完成检索（" + "、".join(failed) + "）——非未收录"
    note = "B站接口命中 " + str(len(items)) + " 条" if items else "B站接口未命中"
    if failed:
        note += f"（部分通道异常：{'、'.join(failed)}）"
    return items, note


# ---------------- 总入口 ----------------
def check_social(target, platform, use_playwright=True, wb=None, social_mode="auto"):
    """检测单个自媒体平台 → ChannelHit。

    wb：webbridge 客户端（站内直搜用；None 时 wb_insite 通道降级百度）
    social_mode：auto（webbridge 可用则站内直搜）/ webbridge（强推站内，不可用仍降级）/
                 baidu（强制百度 site: 侧写，快速模式）
    """
    import time
    t0 = time.time()
    pid = platform["id"]
    group_field = "social"
    base = {"channel_id": "social:" + pid, "channel_name": platform["name"], "group": group_field,
            "items": [], "note": platform.get("note", ""), "elapsed": 0.0,
            "search_mode": "", "screenshot": ""}
    q_title = (target.get("title") or "").strip()
    q = q_title or " ".join(target.get("keywords") or [])

    method = platform["method"]
    if method == "none":
        base["status"] = "skipped"
        base["note"] = platform["note"]
        return base

    if method == "sogou_wechat" and use_playwright:
        items, note = sogou_wechat_check(target)
        if items is None:  # 渠道异常 → 降级 baidu_site
            items2, note2 = _baidu_site_items(platform, q, q_title)
            if items2 is None:  # 百度也验证码 → 渠道异常
                base["status"] = "error"
                base["note"] = f"{note}；{note2}"
            else:
                base["status"] = "hit" if _strong(items2, q_title) else ("partial" if items2 else "miss")
                base["items"] = items2
                base["note"] = f"{note}；已降级百度 site: 通道，{note2}"
        else:
            strong = [i for i in items if i.get("similarity", 0) >= 0.5] or items
            base["status"] = "hit" if strong else "miss"
            base["items"] = items
            base["note"] = note
            if not items and platform.get("fallback") == "baidu_site":
                items2, note2 = _baidu_site_items(platform, q, q_title)
                if items2:
                    base["status"] = "partial"
                    base["items"] = items2
                    base["note"] += f"；百度补链 {note2}"
        base["elapsed"] = round(time.time() - t0, 1)
        return base

    if method == "weibo_api":
        items, note = weibo_check(target)
        base["status"] = ("hit" if _strong(items, q_title) else ("partial" if items else "miss")) \
            if items is not None else "error"
        base["items"] = items or []
        base["note"] = (base["note"] + "；" + note) if note else base["note"]
        base["elapsed"] = round(time.time() - t0, 1)
        return base

    if method == "bilibili_api":
        items, note = bilibili_check(target)
        base["status"] = ("hit" if _strong(items, q_title) else ("partial" if items else "miss")) \
            if items is not None else "error"
        base["items"] = items or []
        base["note"] = (base["note"] + "；" + note) if note else base["note"]
        base["elapsed"] = round(time.time() - t0, 1)
        return base

    if method == "wb_insite" and social_mode != "baidu" and wb is not None:
        import social_insite
        base["search_mode"] = "站内直搜"
        items, note, shot = social_insite.insite_search(
            wb, pid, q, target_title=q_title, keys=target.get("keywords") or [])
        base["screenshot"] = shot or ""
        if items is None:  # 登录墙/风控/异常 → 降级百度 site: 侧写
            items2, note2 = _baidu_site_items(platform, q, q_title)
            base["search_mode"] = "百度侧写（站内失败降级）"
            if items2 is None:  # 百度也验证码 → 渠道异常（保留站内截图作证）
                base["status"] = "error"
                base["note"] = f"{note}；{note2}"
            else:
                base["status"] = "hit" if _strong(items2, q_title) else ("partial" if items2 else "miss")
                base["items"] = items2
                base["note"] = f"{note}；已降级百度 site: 通道，{note2}"
        else:
            base["status"] = "hit" if _strong(items, q_title) else ("partial" if items else "miss")
            base["items"] = items
            base["note"] = (base["note"] + "；" + note) if note else base["note"]
        base["elapsed"] = round(time.time() - t0, 1)
        return base

    # 默认 baidu_site（含 wb_insite 无 webbridge/social_mode=baidu 的降级）
    if method == "wb_insite":
        base["search_mode"] = "百度侧写"
        base["note"] = (base["note"] + "；webbridge 未启用或指定 baidu 模式，本轮走百度侧写")
    items, note = _baidu_site_items(platform, q, q_title)
    if items is None:  # 百度验证码 → 渠道异常
        base["status"] = "error"
        base["note"] = (base["note"] + "；" + note) if note else base["note"]
        base["elapsed"] = round(time.time() - t0, 1)
        return base
    base["status"] = "hit" if _strong(items, q_title) else ("partial" if items else "miss")
    base["items"] = items
    base["note"] = (base["note"] + "；" + note) if note else base["note"]
    base["elapsed"] = round(time.time() - t0, 1)
    return base


def _baidu_site_items(platform, q, q_title):
    if not q:
        return [], "无查询词"
    import time as _t
    t0 = _t.time()
    domains = platform.get("domains") or []
    hits, _ = engine_search.baidu_site_check(q, domains, q_title)
    if hits is None:
        # v1.5：区分"本轮实际撞验证码"与"熔断期内跳过"（与媒体层同一口径）
        cd = engine_search.cooldown_status()
        if cd["active"] and cd.get("triggered_at") and cd["triggered_at"] < t0:
            until = _t.strftime("%H:%M", _t.localtime(cd["until"]))
            return None, f"百度安全验证熔断期内跳过（本轮未实际检索；冷却至 {until}）"
        return None, "百度触发安全验证（本轮实际请求被拦截），已进入熔断冷却"
    return hits, (f"site: 检索 {len(hits)} 条" if hits else "site: 未检出")


def _strong(items, title):
    if not items:
        return False
    if not title:
        return bool(items)
    return any(i.get("similarity", 0) >= 0.6 for i in items)


def check_all_social(target, use_playwright=True, wb=None, social_mode="auto"):
    """检测全部自媒体平台（v1.4：含用户自定义，排除已停用渠道）。"""
    import user_channels
    out = []
    for p in user_channels.effective_social():
        try:
            out.append(check_social(target, p, use_playwright=use_playwright,
                                    wb=wb, social_mode=social_mode))
        except Exception as e:
            out.append({"channel_id": "social:" + p["id"], "channel_name": p["name"], "group": "social",
                        "status": "error", "items": [], "note": str(e), "elapsed": 0.0,
                        "search_mode": "", "screenshot": ""})
        polite_sleep(1.0, 2.0)
    return out
