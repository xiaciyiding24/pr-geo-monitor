# -*- coding: utf-8 -*-
"""AI 平台 GEO 探测：驱动 webbridge 真实浏览器向 AI 平台（出厂 16 家，见 registry_ai）提问 → 三值命中判定 → 截图存档。

流程（每平台）：
1. navigate 入口（新标签页，分组标题）
2. v1.6 拟人化落地停顿（humanize.settle_after_nav：随机等待+概率轻滚动）
3. humanize.type_human 逐字输入 probe_q（CDP char 可信事件，类人手速+顿笔；
   失败自动回退 smart_type 机械兜底链）
4. 发送（按钮型平台优先 humanize.click_human 拟人点击；其余 smart_send CDP 可信回车）
5. wait_answer 轮询至回答稳定
6. 截图存 data/shots/
7. judge 三值判定（true/partial/false），比对 key_facts 数字防通稿幻觉
8. （可选）追问 knowledge_probe 纯知识对照

渠道受限（登录墙/渲染失败/网络不可达）→ status=error/skipped，如实记录，不中断其他平台。
"""
import json
import os
import re
import time

import common
import humanize
from common import extract_numbers, title_similarity, domain_of

SHOTS_DIR = os.environ.get("PR_GEO_SHOTS_DIR") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "shots")
# v1.5 断点续跑缓存：按 (target_id, platform_id) 落盘，TTL 内复用（批量多篇中断后重跑不再全量重来）
CACHE_DIR = os.environ.get("PR_GEO_AI_CACHE") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "cache", "ai")
CACHE_TTL_SECONDS = 12 * 3600

# 引用溯源三级（v1.5）：direct=回答带指向原文(域名)的链接 / mention=提及来源媒体但无链接
# / paraphrase=纯转述。用于评估"来源溯源质量"，区分直接引用与间接转述。
CITATION_CN = {"direct": "直接引用(带链接)", "mention": "提及来源(无链接)", "paraphrase": "转述(无来源)"}


def classify_citation(links, answer_text, target):
    """引用溯源判定 → (level, matched_href)。
    links: [{href, text}]（来自回答页面 a[href]）；answer_text: 回答文本；target: 监控目标。"""
    t_dom = domain_of(target.get("url") or "")
    title = (target.get("title") or "").strip()
    for l in links or []:
        href = (l.get("href") or "").strip()
        if not href.startswith("http"):
            continue
        if t_dom and domain_of(href) == t_dom:
            return "direct", href
        # 引用区锚文本与标题高度相似 → 指向本文的引用链接（Perplexity/Kimi/文心常见形态）
        if title and title_similarity(l.get("text") or "", title) >= 0.5:
            return "direct", href
    ans = answer_text or ""
    media = (target.get("media") or "").strip()
    if (media and len(media) >= 4 and not "." in media and media in ans) or \
            re.search(r"据.{2,16}报道|来源[：:]|参考.{0,8}篇?资料|参考资料", ans):
        return "mention", ""
    return "paraphrase", ""


def _collect_links(wb, limit=20):
    """抓取当前回答页面的超链接（引用区）→ [{href, text}]。失败返回 []（不中断探测）。"""
    try:
        raw = wb.evaluate(
            "JSON.stringify(Array.from(document.querySelectorAll('a[href]')).slice(0, 60)"
            ".map(a => ({href: a.href, text: (a.innerText || '').trim().slice(0, 80)})))")
        links = json.loads(raw) if isinstance(raw, str) and raw.startswith("[") else []
        return [l for l in links
                if isinstance(l, dict) and (l.get("href") or "").startswith("http")][:limit]
    except Exception:
        return []


def _cache_path(target_id, platform_id):
    safe_t = re.sub(r"[^A-Za-z0-9_-]", "_", target_id or "x")
    return os.path.join(CACHE_DIR, f"{safe_t}__{platform_id}.json")


def _load_cache(target_id, platform_id, ttl=CACHE_TTL_SECONDS):
    """TTL 内有效缓存 → ChannelHit；缺失/过期/损坏返回 None。"""
    p = _cache_path(target_id, platform_id)
    if not os.path.exists(p):
        return None
    d = common.read_json(p, default=None)
    if not isinstance(d, dict) or "hit" not in d:
        return None
    if ttl and time.time() - d.get("cached_at", 0) > ttl:
        return None
    return d["hit"]


def _save_cache(target_id, platform_id, hit):
    """探测成功（拿到判定）才缓存；error 不缓存（下次重跑应重试）。"""
    if not hit or hit.get("status") not in ("hit", "partial", "miss"):
        return
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        common.write_json(_cache_path(target_id, platform_id),
                          {"cached_at": time.time(), "hit": hit})
    except Exception:
        pass


# ---------------- 命中判定 ----------------
def judge_hit(answer_text, target):
    """三值判定：true（标题+关键数字全对）/ partial（部分对或通稿变体）/ false（检索不到或答错）。

    返回 dict: {status, title_match, facts_hit:[], facts_missed:[], evidence}
    """
    ans = answer_text or ""
    title = target.get("title") or ""
    facts = target.get("key_facts") or []
    lower = ans

    # 1) 标题匹配：精确出现 / 高相似变体
    title_match = False
    title_variant = False
    if title:
        t_clean = title.replace("”", "").replace("“", "").strip()
        if t_clean and t_clean in lower:
            title_match = True
        else:
            # 回答中任一 ≥30 字连续片段与标题相似
            best = 0.0
            for m in re.finditer(r"[^\n。！？]{10,80}", lower):
                best = max(best, title_similarity(m.group(0), title))
            if best >= 0.55:
                title_match = True
            elif best >= 0.35:
                title_variant = True

    # 2) 关键数字比对：key_facts 中的数字是否出现在回答里
    facts_hit, facts_missed = [], []
    for f in facts:
        nums = [n for n in extract_numbers(f) if len(n.replace(".", "")) >= 2]  # 过滤太短的数字
        if not nums:
            ans_nums = extract_numbers(lower)
            # 无数字的事实句：看核心词组是否出现
            core = re.sub(r"[的了吗呢与及和在或把被，。、\s]", "", f)[:12]
            if core and core in re.sub(r"[，。、\s]", "", lower):
                facts_hit.append(f)
            else:
                facts_missed.append(f)
            continue
        ans_nums = extract_numbers(lower)
        hit_n = sum(1 for n in nums if n in ans_nums or n.rstrip("0").rstrip(".") in ans_nums)
        if hit_n >= max(1, len(nums) // 2):
            facts_hit.append(f)
        else:
            facts_missed.append(f)

    # 3) 明确检索不到的话术
    not_found_kw = ("无法找到", "没有找到", "检索不到", "无法检索", "未检索到", "没有相关信息",
                    "不知道", "无法确认", "没有查到", "未找到", "抱歉")
    says_not_found = any(k in lower for k in not_found_kw)

    if title_match and facts_hit and (not facts_missed or len(facts_hit) >= len(facts_missed)):
        status = "true"
    elif (title_match or title_variant) and facts_hit:
        status = "partial"
    elif title_variant or facts_hit:
        status = "partial"
    elif says_not_found:
        status = "false"
    elif title_match and not facts:
        status = "true"
    else:
        status = "false"
    return {"status": status, "title_match": title_match,
            "facts_hit": facts_hit, "facts_missed": facts_missed,
            "evidence": _extract_evidence(ans, title, facts)}


def _extract_evidence(ans, title, facts, max_chars=260):
    """从回答中截取与标题/关键数字最相关的句子作为证据摘录。"""
    keys = set()
    if title:
        for w in re.findall(r"[\u4e00-\u9fa5A-Za-z0-9]{4,}", title):
            keys.add(w)
    for f in facts[:3]:
        for n in extract_numbers(f):
            if len(n) >= 3:
                keys.add(n)
    best, best_score = "", -1
    for sent in re.split(r"[。\n！？]", ans):
        s = sent.strip()
        if not (8 <= len(s) <= 160):
            continue
        score = sum(1 for k in keys if k in s)
        if score > best_score:
            best, best_score = s, score
    return best[:max_chars]


def strip_question(text, q):
    """从页面全文中去掉回显的问题，只留 AI 回答（防"问题含标题+数字"造成的假命中）。

    策略：精确匹配优先；否则空白规范化后定位，用问题首尾各 12 字在原文中切除。
    不做盲目的尾部 split——那会把回答中合法出现的标题一并切掉（冒烟实测坑）。
    """
    if not q or not text:
        return text or ""
    if q in text:
        return text.replace(q, "")
    tn = re.sub(r"\s+", "", text)
    qn = re.sub(r"\s+", "", q)
    if qn and qn in tn:
        head, tail = q[:12], q[-12:]
        h = text.find(head)
        t = text.rfind(tail)
        if h >= 0 and t >= h:
            return text[:h] + text[t + len(tail):]
    return text


# ---------------- 单平台探测 ----------------
def probe_platform(wb, target, platform, shot_dir=SHOTS_DIR, ask_knowledge=True, log=print):
    """驱动单家 AI 平台 → ChannelHit（AI 专用字段见模块 docstring）。"""
    t0 = time.time()
    os.makedirs(shot_dir, exist_ok=True)
    base = {"channel_id": "ai:" + platform["id"], "channel_name": platform["name"], "group": "ai",
            "region": platform["region"], "items": [], "note": platform.get("notes", ""),
            "answer_excerpt": "", "screenshot": "", "search_mode": "", "elapsed": 0.0}
    probe_q = target.get("probe_q") or ("请联网搜索并回答：" + (target.get("title") or ""))

    try:
        wb.navigate(platform["entry"], new_tab=True, group_title="pr-geo GEO检测")
        # v1.6 拟人化：落地随机停顿 + 概率轻滚动（替代固定 wait(4)，去机器人节奏）
        humanize.settle_after_nav(wb)

        # 尝试开启联网开关（deepseek 等 toggle 型，尽力而为）
        if platform.get("web_search") == "toggle":
            _try_enable_search(wb, platform)

        sel = platform.get("input_selector") or "textarea"
        # v1.6 拟人化逐字输入（CDP char 可信事件；异常/未生效自动回退 smart_type）
        typed = humanize.type_human(wb, sel, probe_q, fallback=wb.smart_type)
        if not typed:
            # 找不到输入框：可能是登录墙/改版 → 尝试通用选择器
            typed = humanize.type_human(wb, '[contenteditable="true"]', probe_q,
                                        fallback=wb.smart_type)
        if not typed:
            base["status"] = "error"
            base["note"] = "未找到输入框（疑似登录墙或页面改版）；" + platform.get("notes", "")
            base["elapsed"] = round(time.time() - t0, 1)
            log(f"  [ai:{platform['id']}] error 未找到输入框 ({base['elapsed']}s)")
            return base

        # v1.6：按钮型平台优先拟人点击发送（曲线移动+瞄准停顿），失败回退 smart_send
        sent = False
        btn = platform.get("button_selector")
        if platform.get("send_mode") in ("button", "enter_then_button") and btn:
            try:
                sent = bool(humanize.click_human(wb, btn))
            except Exception:
                sent = False
        if not sent:
            wb.smart_send(platform)
        answer_raw = wb.wait_answer(max_wait=150, exclude=probe_q)
        answer = strip_question(answer_raw, probe_q)
        if len(answer) < 30:
            # 重试一次（部分平台首次发送不生效）
            time.sleep(3)
            wb.smart_send(platform)
            answer_raw = wb.wait_answer(max_wait=90, exclude=probe_q)
            answer = strip_question(answer_raw, probe_q)

        shot_path = os.path.join(shot_dir, f"{platform['id']}_{int(time.time())}.png")
        try:
            wb.screenshot(shot_path)
            base["screenshot"] = shot_path
        except Exception:
            pass

        if len(answer) < 30:
            base["status"] = "error"
            base["note"] = "回答未生成（服务端或登录态限制）；" + platform.get("notes", "")
            base["elapsed"] = round(time.time() - t0, 1)
            log(f"  [ai:{platform['id']}] error 回答未生成 ({base['elapsed']}s)")
            return base

        verdict = judge_hit(answer, target)
        # AI 渠道状态用 true/partial/false 语义，对外统一映射：true=hit
        if verdict["status"] == "true":
            base["status"] = "hit"
        elif verdict["status"] == "partial":
            base["status"] = "partial"
        else:
            base["status"] = "miss"
        base["verdict"] = verdict
        # v1.5 引用溯源：命中/部分命中时抓回答页链接，区分"直接引用原文（带链接）"与
        # "间接转述"——评估来源溯源质量的关键粒度（此前只有命中/未命中）
        if base["status"] in ("hit", "partial"):
            links = _collect_links(wb)
            level, matched = classify_citation(links, answer, target)
            base["citation"] = level
            base["citation_link"] = matched
            base["citation_links_n"] = len(links)
        base["answer_excerpt"] = (answer[:600] + "…") if len(answer) > 600 else answer
        base["search_mode"] = "联网/未知（详见回答摘录）"
        base["note"] = (f"命中关键事实 {len(verdict['facts_hit'])}/{len(verdict['facts_hit']) + len(verdict['facts_missed'])}；"
                        + platform.get("notes", ""))
        # v1.6 拟人化：按回答长度模拟阅读停留，再切下一平台（去"秒切"机器人节奏）
        humanize.read_pause(len(answer))
        base["elapsed"] = round(time.time() - t0, 1)
        log(f"  [ai:{platform['id']}] {base['status']} ({base['elapsed']}s)")
        return base
    except Exception as e:
        base["status"] = "error"
        base["note"] = f"探测异常：{e}"
        base["elapsed"] = round(time.time() - t0, 1)
        log(f"  [ai:{platform['id']}] error 探测异常 {e}")
        return base


def _try_enable_search(wb, platform):
    """尽力开启联网搜索开关（deepseek『智能搜索』等）。失败静默。
    v1.6：命中开关后优先 humanize.click_at 拟人点击（CDP 可信事件+曲线路径），
    取不到坐标/异常时回退 JS el.click()。"""
    for sel in ("div[role='button']:has-text('搜索')", "button:has-text('联网')",
                "[class*='search'] [role='switch']", "div[role='switch']"):
        try:
            r = wb.evaluate(
                "(() => { const els = [...document.querySelectorAll(" + _css_to_js(sel) + ")]; "
                "const el = els.find(e => /搜索|联网|search/i.test(e.innerText || '')); "
                "if (!el) return ''; try { el.scrollIntoView({block:'center'}); } catch (e) {} "
                "const b = el.getBoundingClientRect(); if (!b.width) return ''; "
                "return JSON.stringify({x: b.x + b.width/2, y: b.y + b.height/2}); })()")
            if r:
                try:
                    pos = json.loads(r)
                    humanize.click_at(wb, pos["x"], pos["y"])
                except Exception:
                    wb.evaluate(
                        "(() => { const els = [...document.querySelectorAll(" + _css_to_js(sel) + ")]; "
                        "const el = els.find(e => /搜索|联网|search/i.test(e.innerText || '')); "
                        "if (el) { el.click(); return 'CLICKED'; } return ''; })()")
                wb.wait(1)
                return
        except Exception:
            continue


def _css_to_js(sel):
    """把简化选择器安全转成 JS 字符串（不用 :has-text 这类 Playwright 专有语法）。"""
    import json
    s = sel.split(":has-text")[0].split(":has(")[0]
    return json.dumps(s)


# ---------------- 批量入口 ----------------
def probe_all(wb, target, platform_ids=None, ask_knowledge=True, log=print,
              use_cache=False, cache_ttl=CACHE_TTL_SECONDS):
    """探测多平台 → [ChannelHit]。platform_ids=None 时全量；
    v1.4：名单取 user_channels 有效名单（含用户自定义，排除已停用）；
    v1.5：断点续跑——use_cache=True 时按 (target_id, platform_id) 复用 TTL 内缓存
    （AI 层单平台最长等 150 秒、全量 16 家串行按每家 1~3 分钟计约 20-45 分钟/篇，批量中断后全量重来成本过高；
    run.py 全量入口默认开启，--refresh-ai 强制全量重测）。"""
    import user_channels
    pool = user_channels.effective_ai() if not platform_ids else \
        [p for p in user_channels.effective_ai() if p["id"] in platform_ids]
    out = []
    cached_n = 0
    for p in pool:
        if use_cache:
            cached = _load_cache(target.get("id"), p["id"], ttl=cache_ttl)
            if cached is not None:
                out.append(cached)
                cached_n += 1
                log(f"  [ai:{p['id']}] {cached.get('status', '')} (缓存复用)")
                continue
        hit = probe_platform(wb, target, p, ask_knowledge=ask_knowledge, log=log)
        out.append(hit)
        if use_cache:
            _save_cache(target.get("id"), p["id"], hit)
        time.sleep(2)
    if cached_n:
        log(f"  [ai] 断点续跑：{cached_n}/{len(pool)} 家命中缓存未重测（--refresh-ai 可强制全量重测）")
    return out
