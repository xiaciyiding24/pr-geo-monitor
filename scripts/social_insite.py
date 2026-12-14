# -*- coding: utf-8 -*-
"""自媒体平台站内直搜（v1.1 新增）：驱动 webbridge 真实浏览器（带登录态）
在抖音/小红书/快手/知乎/头条站内直接搜索，替代百度 site: 间接侧写。

主流程（每平台）：
1. navigate 站内搜索页（URL 直达，带查询词）
2. 站内输入框型平台（知乎/快手）：URL 直达无果时用输入框补搜一次
3. wait_answer 轮询页面文本至渲染稳定
4. 结构化抽取（平台专属选择器）→ 失败降级通用行抽取
5. 登录墙/风控检测：仅当抽不出任何结果且页面命中风控特征词时才判渠道异常
6. 截图存 data/shots/social/（默认路径，可被 PR_GEO_SHOTS_DIR 重定位；webbridge 要求绝对路径）

返回值约定（与 social_searcher 各通道一致）：
  (items, note, screenshot)
  items=None  → 渠道异常（登录墙/风控/异常），调用方降级百度 site: 侧写
  items=[]    → 站内真实确认无结果（miss，不是渠道问题）
"""
import json
import os
import re
import time
import urllib.parse

from common import clean_space, title_similarity
import humanize

# 与 ai_prober.SHOTS_DIR 同一口径：PR_GEO_SHOTS_DIR 必须生效，
# 否则"运行时状态改到包外"只对 AI 层成立，社媒直搜截图照常写进包内（交付残留 + 覆盖用户历史）。
SHOTS_SOCIAL_DIR = os.path.join(
    os.environ.get("PR_GEO_SHOTS_DIR") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "shots"),
    "social")

# 登录墙/风控特征词：仅在抽不出结果时参考（页面页脚出现不算）
LOGIN_WALL_MARKERS = ("扫码登录", "请登录", "登录后查看", "登录后继续", "安全验证",
                      "请完成验证", "滑动验证", "滑块", "验证码拦截", "访问过于频繁")
# 平台明确的"无结果"话术
EMPTY_MARKERS = ("暂无结果", "暂无相关内容", "没有找到相关", "无相关视频", "无相关笔记",
                 "没有找到相关内容", "换个关键词试试")

# ---------------- 平台配置 ----------------
# search_url     站内搜索直达链接（{q}=已编码查询词）
# card_selector  结果卡片选择器（多候选逗号分隔，尽力而为；平台改版按
#                references/insite_search.md 手册维护）
# title_selector / author_selector  卡片内标题/作者选择器（可空→取链接全文）
# input_selector 站内输入框（URL 直达无果时补搜用；None 表示纯 URL 直达）
# pre_wait/max_wait/min_len  等待参数
INSITE_CONFIGS = {
    "douyin": {
        "name": "抖音",
        "search_url": "https://www.douyin.com/search/{q}?type=general",
        "card_selector": "ul[class*='search-result-card'] li, a[href*='/video/']",
        "title_selector": "",
        "author_selector": "span[class*='author-card-user-name'], a[class*='author']",
        "input_selector": None,
        "pre_wait": 5, "max_wait": 40, "min_len": 120,
        "note": "抖音网页搜索（登录态内视频卡片；无登录态时触发登录墙降级）",
    },
    "xiaohongshu": {
        "name": "小红书",
        "search_url": "https://www.xiaohongshu.com/search_result?keyword={q}&type=1",
        "card_selector": "section.note-item, div[class*='note-item'], a[href*='/explore/']",
        "title_selector": "a[class*='title'] span, span[class*='title']",
        "author_selector": "span[class*='author'] span[class*='name'], a[class*='author']",
        "input_selector": None,
        "pre_wait": 5, "max_wait": 40, "min_len": 120,
        "note": "小红书网页搜索（登录态内笔记卡片；无登录态时触发登录墙降级）",
    },
    "kuaishou": {
        "name": "快手",
        "search_url": "https://www.kuaishou.com/search/video?searchKey={q}",
        "card_selector": "div[class*='video-card'], a[href*='/short-video/']",
        "title_selector": "p[class*='video-info-title'], span[class*='title']",
        "author_selector": "span[class*='user-name'], a[class*='user']",
        "input_selector": "input[class*='search-input'], input[placeholder*='搜索']",
        "pre_wait": 5, "max_wait": 40, "min_len": 100,
        "note": "快手网页搜索结果较稀疏，如实标注；无果时站内输入框补搜一次",
    },
    "zhihu": {
        "name": "知乎",
        "search_url": "https://www.zhihu.com/search?type=content&q={q}",
        "card_selector": "div[class*='SearchResult-Card'], div[class*='List-item']",
        "title_selector": "h2, a[class*='ContentItem-title']",
        "author_selector": "meta[itemprop='name'], div[class*='AuthorInfo-head'] span",
        "input_selector": "input#popover-search-input, input[class*='SearchBar']",
        "pre_wait": 5, "max_wait": 40, "min_len": 120,
        "note": "知乎网页搜索（登录墙较严；有登录态时可取回答/文章条目）",
    },
    "toutiao": {
        "name": "今日头条",
        "search_url": "https://so.toutiao.com/search?keyword={q}&pd=information",
        "card_selector": "div[class*='result-content'], div[class*='result-content-wrapper']",
        "title_selector": "h3, a[class*='title']",
        "author_selector": "span[class*='source'], div[class*='media-name']",
        "input_selector": None,
        "pre_wait": 5, "max_wait": 40, "min_len": 120,
        "note": "头条搜索资讯频道（JS 渲染，取资讯条目+来源媒体）",
    },
}

# 通用行抽取的噪声行特征（纯 UI 词/纯数字/时间戳等）
_NOISE_EXACT = {"登录", "注册", "下载", "扫码", "关注", "分享", "评论", "点赞", "收藏",
                "搜索", "首页", "消息", "我的", "更多", "加载更多", "展开", "收起",
                "广告", "热门", "推荐", "视频", "文章", "用户", "综合", "全部"}


# ---------------- 结构化抽取 ----------------
def _extract_js(cfg):
    """按平台配置构造抽取 JS：卡片 → {title, url, author} 列表（JSON 字符串）。"""
    card = json.dumps(cfg["card_selector"])
    title_sel = cfg.get("title_selector") or ""
    author_sel = cfg.get("author_selector") or ""
    title_code = ("const tEl = c.querySelector(" + json.dumps(title_sel) + "); "
                  "title = tEl ? (tEl.innerText || '') : (a.innerText || ''); "
                  if title_sel else "title = a.innerText || ''; ")
    author_code = ("const aEl = c.querySelector(" + json.dumps(author_sel) + "); "
                   "author = aEl ? (aEl.innerText || '').trim() : ''; "
                   if author_sel else "")
    return (
        "(() => { const out = []; const seen = new Set(); "
        "let cards = []; try { cards = Array.from(document.querySelectorAll(" + card + ")); } catch (e) {} "
        "cards = cards.slice(0, 40); "
        "for (const c of cards) { "
        "const a = (c.tagName === 'A') ? c : (c.querySelector('a[href]') || null); "
        "if (!a) continue; "
        "let url = ''; try { url = a.href || ''; } catch (e) {} "
        "if (!url || url.indexOf('javascript') === 0 || seen.has(url)) continue; seen.add(url); "
        "let title = ''; " + title_code +
        "title = (title || '').replace(/\\s+/g, ' ').trim(); "
        "if (!title || title.length < 4 || title.length > 120) continue; "
        "let author = ''; " + author_code +
        "out.push({title: title, url: url, author: (author || '').slice(0, 40)}); "
        "if (out.length >= 15) break; } "
        "return JSON.stringify(out); })()"
    )


def _extract_structured(wb, cfg, target_title, max_items):
    """平台专属选择器抽取 → items；任何异常返回 []。"""
    try:
        raw = wb.evaluate(_extract_js(cfg))
        if not raw:
            return []
        data = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return []
    items, seen = [], set()
    for r in data if isinstance(data, list) else []:
        title = clean_space(r.get("title") or "")
        url = r.get("url") or ""
        if not title or len(title) < 4:
            continue
        key = url or title
        if key in seen:
            continue
        seen.add(key)
        items.append({"title": title[:100], "url": url, "author": clean_space(r.get("author") or ""),
                      "rank": len(items) + 1,
                      "similarity": round(title_similarity(title, target_title), 2)})
        if len(items) >= max_items:
            break
    return items


# ---------------- 通用行抽取（结构化失败兜底） ----------------
def _is_noise(line):
    if line in _NOISE_EXACT:
        return True
    if re.fullmatch(r"[\d\s:：.·\-—/年月日天小时分钟秒万次万个条]+", line):
        return True  # 纯数字/时间/计数行（如 "1.2万" "3小时前"）
    return False


def generic_extract(page_text, keys, target_title="", max_items=10):
    """从页面全文按行切分抽候选条目（无链接）。

    过滤规则：行 8~80 字、非噪声、且命中任一关键词或与目标标题相似度 ≥0.35。
    """
    items, seen = [], set()
    keys = [k for k in (keys or []) if k]
    for line in (page_text or "").splitlines():
        s = clean_space(line)
        if not (8 <= len(s) <= 80) or _is_noise(s):
            continue
        by_kw = bool(keys) and any(k in s for k in keys)
        sim = title_similarity(s, target_title) if target_title else 0.0
        if not by_kw and sim < 0.35:
            continue
        if s in seen:
            continue
        seen.add(s)
        items.append({"title": s, "url": "", "author": "", "rank": len(items) + 1,
                      "similarity": round(sim, 2)})
        if len(items) >= max_items:
            break
    return items


def detect_login_wall(page_text):
    """页面文本命中登录墙/风控特征词 → True（仅在无结果时作为渠道异常依据）。"""
    head = (page_text or "")[:3000]
    return any(m in head for m in LOGIN_WALL_MARKERS)


# ---------------- 单平台主入口 ----------------
def insite_search(wb, pid, query, target_title="", keys=None,
                  shot_dir=None, max_items=10):
    """站内直搜单平台 → (items, note, screenshot)。

    items=None 表示渠道异常（调用方降级）；[] 表示站内确认无结果。
    """
    cfg = INSITE_CONFIGS.get(pid)
    if cfg is None:
        return None, f"平台 {pid} 无站内直搜配置", ""
    if not query:
        return None, "无查询词", ""
    shot_dir = shot_dir or SHOTS_SOCIAL_DIR
    keys = [k for k in (keys or []) if k] or [query]
    url = cfg["search_url"].format(q=urllib.parse.quote(query))
    try:
        wb.navigate(url, new_tab=True, group_title="pr-geo 站内检索")
        # v1.6 拟人化：落地随机停顿 + 概率轻滚动（替代固定 pre_wait；滚动对信息流
        # 平台兼具触发懒加载的功能收益）
        humanize.settle_after_nav(wb, lo=max(1.5, cfg.get("pre_wait", 5) - 2.0),
                                  hi=cfg.get("pre_wait", 5) + 1.5, scroll_p=0.6)

        # 站内输入框型平台：URL 直达无果时用输入框补搜一次
        if cfg.get("input_selector"):
            first_text = ""
            try:
                first_text = wb.page_text()
            except Exception:
                pass
            if len(first_text or "") < cfg.get("min_len", 120):
                try:
                    # v1.6 拟人化逐字输入（失败回退 smart_type 机械兜底链）
                    if humanize.type_human(wb, cfg["input_selector"], query,
                                           fallback=wb.smart_type):
                        wb.cdp_press_enter()
                        humanize.think_pause(2.2, 4.2)
                except Exception:
                    pass

        text = wb.wait_answer(stable_rounds=3, interval=3,
                              max_wait=cfg.get("max_wait", 40),
                              min_len=cfg.get("min_len", 120), exclude=query)
        # v1.6 结果增强：拟人滚动再触发一屏懒加载，提高卡片召回
        try:
            humanize.scroll_human(wb, steps=2)
            wb.wait(1.2)
        except Exception:
            pass
        shot = _screenshot(wb, pid, shot_dir)

        items = _extract_structured(wb, cfg, target_title, max_items)
        mode = "结构化"
        if not items:
            items = generic_extract(text, keys or [], target_title, max_items)
            mode = "通用"
        if not items:
            if detect_login_wall(text):
                return None, f"站内直搜遇登录墙/风控（{cfg['name']}）", shot
            empty_hint = any(mk in (text or "") for mk in EMPTY_MARKERS)
            note = ("站内直搜：平台明确返回无结果" if empty_hint
                    else "站内直搜：页面已加载但未解析出相关条目")
            return [], note, shot
        return items, f"站内直搜命中 {len(items)} 条（{mode}抽取）", shot
    except Exception as e:
        return None, f"站内直搜异常：{e}", ""


def _screenshot(wb, pid, shot_dir):
    """截图存档（绝对路径；失败静默返回 ''）。"""
    try:
        os.makedirs(shot_dir, exist_ok=True)
        path = os.path.abspath(os.path.join(shot_dir, f"{pid}_{int(time.time())}.png"))
        wb.screenshot(path)
        return path
    except Exception:
        return ""
