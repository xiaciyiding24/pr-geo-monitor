# -*- coding: utf-8 -*-
"""test_v16_upgrade.py — v1.6 升级回归测试。全部离线（FakeWB 注入 + sleep patch）。

覆盖：
- 财经媒体名单补全（30 家新进 TIER2，22→52，id 唯一/域名齐全/分组正确）
- 媒体层广撒网预检 broad_pass（域名映射/验证码与异常兜底/解析上限）
- check_all_media 两阶段集成（强命中免 site: 复查/弱命中并入 miss/broad=False 关闭）
- humanize 拟人化（逐字输入/曲线点击/分段滚动/阅读停顿/落地停顿/禁用退化）
- ai_prober.probe_platform 与 social_insite.insite_search 的拟人化集成
"""
import json

import _base  # noqa: F401
import humanize
import media_searcher
import registry_media
import engine_search

TITLE = "为中证1000插上增强的翅膀 解锁工银中证1000指数增强超额密码"


# ---------------- 通用替身 ----------------
class RecWB:
    """记录型 webbridge 替身：call/evaluate/wait 全记录，evaluate 按代码内容分流。"""

    def __init__(self, rect=None, val_after="已输入内容", extract_cards=None):
        self.events = []          # (action, method, params)
        self.waits = []
        self.rect = rect          # getBoundingClientRect 返回（None=找不到元素）
        self.val_after = val_after
        self.extract_cards = extract_cards

    def call(self, action, args=None, timeout=None):
        args = args or {}
        self.events.append((action, args.get("method"), args.get("params", {})))
        return {"ok": True}

    def evaluate(self, code):
        if "getBoundingClientRect" in code:
            return json.dumps(self.rect) if self.rect else None
        if "el.value || el.innerText" in code:
            return self.val_after
        if "querySelectorAll" in code and self.extract_cards is not None:
            return json.dumps(self.extract_cards, ensure_ascii=False)
        return None

    def wait(self, s):
        self.waits.append(s)

    def navigate(self, *a, **k):
        return {"ok": True}

    def screenshot(self, path):
        return {"ok": True}

    def cdp_press_enter(self):
        self.events.append(("cdp", "Input.dispatchKeyEvent", {"key": "Enter"}))
        return True

    def smart_type(self, sel, text):
        self.events.append(("smart_type", sel, {}))
        return True


def _cdp_events(wb, method=None, evt_type=None):
    out = []
    for action, m, params in wb.events:
        if action != "cdp":
            continue
        if method and m != method:
            continue
        if evt_type and params.get("type") != evt_type:
            continue
        out.append(params)
    return out


def _no_sleep(monkeypatch):
    sleeps = []
    import time as _t
    monkeypatch.setattr(_t, "sleep", lambda s: sleeps.append(s))
    return sleeps


# ---------------- 注册表补全 ----------------
class TestV16Registry:
    NEW_IDS = ("jjckb", "jrtzb", "qhrb", "dzzq", "cbimc", "hongzhoukan",
               "cb", "chinatimes", "ceweekly", "cbt", "bbtnews", "cenn", "xcf", "time_weekly",
               "wallstreetcn", "lanjinger", "jrj", "hexun", "cnfol", "stockstar", "p5w",
               "sohu_fin", "ftchinese", "zhitong", "gelonghui",
               "kr36", "huxiu", "tmtpost", "iyiou", "pedaily")

    def test_30_new_entries_present(self):
        ids = {m["id"] for m in registry_media.TIER2_FINANCE}
        for nid in self.NEW_IDS:
            assert nid in ids, f"缺少 v1.6 补录媒体 {nid}"

    def test_new_entries_have_domains_and_notes(self):
        for m in registry_media.TIER2_FINANCE:
            if m["id"] in self.NEW_IDS:
                assert m["domains"], f"{m['name']} 缺域名"
                assert "v1.6" in m.get("note", ""), f"{m['name']} 缺 v1.6 备注"

    def test_ids_globally_unique(self):
        ids = [m["id"] for m in registry_media.ALL_MEDIA]
        assert len(ids) == len(set(ids))

    def test_new_entries_grouped_tier2(self):
        for nid in ("wallstreetcn", "kr36", "jjckb"):
            m = next(m for m in registry_media.TIER2_FINANCE if m["id"] == nid)
            assert registry_media.group_of(m) == "tier2"

    def test_media_by_domain_new(self):
        assert registry_media.media_by_domain("www.hexun.com")["name"] == "和讯网"
        assert registry_media.media_by_domain("m.36kr.com")["name"] == "36氪"


# ---------------- 广撒网预检 ----------------
class TestBroadPass:
    def _patch(self, monkeypatch, results, resolved="https://www.hexun.com/a.html"):
        monkeypatch.setattr(engine_search, "baidu_search",
                            lambda q, want_top=20: results)
        monkeypatch.setattr(engine_search, "resolve_baidu_link",
                            lambda u, timeout=12, headers=None: resolved)

    def test_maps_domain_to_media(self, monkeypatch):
        self._patch(monkeypatch, [{"title": TITLE, "url": "http://www.baidu.com/link?url=A",
                                   "snippet": "s", "rank": 1}])
        out = media_searcher.broad_pass({"title": TITLE, "keywords": []},
                                        registry_media.CORE_MEDIA)
        assert "hexun" in out
        assert out["hexun"][0]["url"] == "https://www.hexun.com/a.html"
        assert out["hexun"][0]["similarity"] == 1.0

    def test_non_baidu_link_not_resolved(self, monkeypatch):
        calls = {"n": 0}

        def counting(u, timeout=12, headers=None):
            calls["n"] += 1
            return u
        monkeypatch.setattr(engine_search, "baidu_search",
                            lambda q, want_top=20: [{"title": TITLE,
                                                     "url": "https://xueqiu.com/s/1"}])
        monkeypatch.setattr(engine_search, "resolve_baidu_link", counting)
        out = media_searcher.broad_pass({"title": TITLE, "keywords": []},
                                        registry_media.CORE_MEDIA)
        assert calls["n"] == 0  # 非跳转短链直接使用，不浪费解析请求
        assert "xueqiu" in out

    def test_captcha_none_returns_empty(self, monkeypatch):
        monkeypatch.setattr(engine_search, "baidu_search", lambda q, want_top=20: None)
        assert media_searcher.broad_pass({"title": TITLE}, registry_media.CORE_MEDIA) == {}

    def test_exception_returns_empty(self, monkeypatch):
        def boom(q, want_top=20):
            raise IOError("net down")
        monkeypatch.setattr(engine_search, "baidu_search", boom)
        assert media_searcher.broad_pass({"title": TITLE}, registry_media.CORE_MEDIA) == {}

    def test_empty_results_returns_empty(self, monkeypatch):
        self._patch(monkeypatch, [])
        assert media_searcher.broad_pass({"title": TITLE}, registry_media.CORE_MEDIA) == {}

    def test_resolve_cap(self, monkeypatch):
        results = [{"title": TITLE, "url": f"http://www.baidu.com/link?url={i}"}
                   for i in range(20)]
        calls = {"n": 0}

        def counting(u, timeout=12, headers=None):
            calls["n"] += 1
            return "https://www.hexun.com/a.html"
        monkeypatch.setattr(engine_search, "baidu_search", lambda q, want_top=20: results)
        monkeypatch.setattr(engine_search, "resolve_baidu_link", counting)
        media_searcher.broad_pass({"title": TITLE}, registry_media.CORE_MEDIA, max_resolve=10)
        assert calls["n"] == 10

    def test_unmapped_domain_ignored(self, monkeypatch):
        self._patch(monkeypatch, [{"title": TITLE, "url": "https://unknown-blog.example.com/x"}])
        assert media_searcher.broad_pass({"title": TITLE}, registry_media.CORE_MEDIA) == {}


# ---------------- 两阶段集成 ----------------
class TestBroadIntegration:
    def _pool(self):
        return [{"id": f"m{i}", "name": f"媒体{i}", "domains": [f"m{i}.com"],
                 "group": "tier2", "site_search": None, "note": ""} for i in range(10)]

    def test_strong_hit_skips_site_check(self, monkeypatch):
        monkeypatch.setattr(media_searcher, "polite_sleep", lambda a=1, b=2: None)
        monkeypatch.setattr(media_searcher, "broad_pass",
                            lambda t, pool, **k: {"m3": [{"title": TITLE, "url": "https://m3.com/x",
                                                          "snippet": "", "rank": 1,
                                                          "similarity": 0.95}]})
        called = []

        def fake_check(target, media, max_domains=2):
            called.append(media["id"])
            return {"channel_id": "media:" + media["id"], "channel_name": media["name"],
                    "group": "tier2", "status": "miss", "items": [], "note": "未检出收录",
                    "elapsed": 0.1}
        monkeypatch.setattr(media_searcher, "check_media", fake_check)
        out = media_searcher.check_all_media({"title": TITLE, "keywords": []}, pool=self._pool())
        assert "m3" not in called  # 强命中免 site: 复查
        m3 = next(c for c in out if c["channel_id"] == "media:m3")
        assert m3["status"] == "hit" and "广撒网轮命中" in m3["note"]
        assert len(out) == 10

    def test_weak_merges_into_miss(self, monkeypatch):
        monkeypatch.setattr(media_searcher, "polite_sleep", lambda a=1, b=2: None)
        monkeypatch.setattr(media_searcher, "broad_pass",
                            lambda t, pool, **k: {"m2": [{"title": "变体标题", "url": "https://m2.com/v",
                                                          "snippet": "", "rank": 2,
                                                          "similarity": 0.5}]})
        monkeypatch.setattr(media_searcher, "check_media",
                            lambda target, media, max_domains=2:
                            {"channel_id": "media:" + media["id"], "channel_name": media["name"],
                             "group": "tier2", "status": "miss", "items": [], "note": "未检出收录",
                             "elapsed": 0.1})
        out = media_searcher.check_all_media({"title": TITLE, "keywords": []}, pool=self._pool())
        m2 = next(c for c in out if c["channel_id"] == "media:m2")
        assert m2["status"] == "partial"
        assert "广撒网轮疑似变体" in m2["note"]
        assert m2["items"][0]["url"] == "https://m2.com/v"

    def test_broad_false_disables(self, monkeypatch):
        monkeypatch.setattr(media_searcher, "polite_sleep", lambda a=1, b=2: None)

        def forbidden(t, pool, **k):
            raise AssertionError("broad=False 时不应调用 broad_pass")
        monkeypatch.setattr(media_searcher, "broad_pass", forbidden)
        monkeypatch.setattr(media_searcher, "check_media",
                            lambda target, media, max_domains=2:
                            {"channel_id": "media:" + media["id"], "channel_name": media["name"],
                             "group": "tier2", "status": "miss", "items": [], "note": "",
                             "elapsed": 0.1})
        out = media_searcher.check_all_media({"title": TITLE, "keywords": []},
                                             pool=self._pool(), broad=False)
        assert len(out) == 10

    def test_small_pool_skips_broad(self, monkeypatch):
        monkeypatch.setattr(media_searcher, "polite_sleep", lambda a=1, b=2: None)

        def forbidden(t, pool, **k):
            raise AssertionError("小池不应跑广撒网")
        monkeypatch.setattr(media_searcher, "broad_pass", forbidden)
        monkeypatch.setattr(media_searcher, "check_media",
                            lambda target, media, max_domains=2:
                            {"channel_id": "media:" + media["id"], "channel_name": media["name"],
                             "group": "tier2", "status": "miss", "items": [], "note": "",
                             "elapsed": 0.1})
        out = media_searcher.check_all_media({"title": TITLE, "keywords": []},
                                             pool=self._pool()[:5])
        assert len(out) == 5


# ---------------- 拟人化：输入 ----------------
class TestHumanizeTyping:
    def test_char_by_char_cdp(self, monkeypatch):
        monkeypatch.setattr(humanize, "_ENABLED", True)
        sleeps = _no_sleep(monkeypatch)
        wb = RecWB()
        fb = {"n": 0}

        def fallback(sel, text):
            fb["n"] += 1
            return True
        assert humanize.type_human(wb, "textarea", "你好abc", fallback=fallback) is True
        chars = _cdp_events(wb, "Input.dispatchKeyEvent", "char")
        assert [p["text"] for p in chars] == list("你好abc")
        assert fb["n"] == 0
        assert len(sleeps) >= 5  # 每字间隔 + 顿笔

    def test_fallback_when_field_empty(self, monkeypatch):
        monkeypatch.setattr(humanize, "_ENABLED", True)
        _no_sleep(monkeypatch)
        wb = RecWB(val_after="")  # 打完仍为空 → 未生效
        fb = {"n": 0}

        def fallback(sel, text):
            fb["n"] += 1
            return True
        assert humanize.type_human(wb, "textarea", "hi", fallback=fallback) is True
        assert fb["n"] == 1

    def test_fallback_on_cdp_exception(self, monkeypatch):
        monkeypatch.setattr(humanize, "_ENABLED", True)
        _no_sleep(monkeypatch)

        class BoomWB(RecWB):
            def call(self, action, args=None, timeout=None):
                raise IOError("cdp down")
        fb = {"n": 0}
        assert humanize.type_human(BoomWB(), "textarea", "hi",
                                   fallback=lambda s, t: fb.__setitem__("n", fb["n"] + 1) or True)
        assert fb["n"] == 1

    def test_disabled_goes_fallback(self, monkeypatch):
        monkeypatch.setattr(humanize, "_ENABLED", False)
        wb = RecWB()
        fb = {"n": 0}
        humanize.type_human(wb, "textarea", "hi",
                            fallback=lambda s, t: fb.__setitem__("n", fb["n"] + 1) or True)
        assert fb["n"] == 1
        assert _cdp_events(wb) == []


# ---------------- 拟人化：点击 ----------------
class TestHumanizeClick:
    RECT = {"x": 100, "y": 100, "w": 80, "h": 24}

    def test_curved_path_and_random_point(self, monkeypatch):
        monkeypatch.setattr(humanize, "_ENABLED", True)
        _no_sleep(monkeypatch)
        humanize._LAST_POS.update({"x": 500.0, "y": 400.0})
        wb = RecWB(rect=self.RECT)
        assert humanize.click_human(wb, "button.send") is True
        moves = _cdp_events(wb, "Input.dispatchMouseEvent", "mouseMoved")
        assert len(moves) >= 3  # 曲线路径
        pressed = _cdp_events(wb, "Input.dispatchMouseEvent", "mousePressed")
        released = _cdp_events(wb, "Input.dispatchMouseEvent", "mouseReleased")
        assert len(pressed) == 1 and len(released) == 1
        px, py = pressed[0]["x"], pressed[0]["y"]
        # 落点在元素 30%~70% 区域内（±2px 抖动容忍）
        assert 100 + 80 * 0.3 - 2 <= px <= 100 + 80 * 0.7 + 2
        assert 100 + 24 * 0.3 - 2 <= py <= 100 + 24 * 0.7 + 2

    def test_no_element_returns_false(self, monkeypatch):
        monkeypatch.setattr(humanize, "_ENABLED", True)
        _no_sleep(monkeypatch)
        wb = RecWB(rect=None)
        assert humanize.click_human(wb, "button.ghost") is False
        assert _cdp_events(wb, "Input.dispatchMouseEvent", "mousePressed") == []

    def test_disabled_click_at_is_mechanical(self, monkeypatch):
        monkeypatch.setattr(humanize, "_ENABLED", False)
        wb = RecWB()
        assert humanize.click_at(wb, 150, 160) is True
        assert _cdp_events(wb, "Input.dispatchMouseEvent", "mouseMoved") == []
        pressed = _cdp_events(wb, "Input.dispatchMouseEvent", "mousePressed")
        assert pressed[0]["x"] == 150 and pressed[0]["y"] == 160


# ---------------- 拟人化：滚动与停顿 ----------------
class TestHumanizeScrollPause:
    def test_scroll_segments(self, monkeypatch):
        monkeypatch.setattr(humanize, "_ENABLED", True)
        monkeypatch.setattr(humanize.random, "random", lambda: 0.99)  # 不触发回滚
        _no_sleep(monkeypatch)
        wb = RecWB()
        assert humanize.scroll_human(wb, steps=3) == 3
        wheels = _cdp_events(wb, "Input.dispatchMouseEvent", "mouseWheel")
        assert len(wheels) == 3
        assert all(240 <= p["deltaY"] <= 560 for p in wheels)

    def test_scroll_disabled_noop(self, monkeypatch):
        monkeypatch.setattr(humanize, "_ENABLED", False)
        wb = RecWB()
        assert humanize.scroll_human(wb, steps=3) == 0
        assert _cdp_events(wb) == []

    def test_read_pause_bounds(self, monkeypatch):
        monkeypatch.setattr(humanize, "_ENABLED", True)
        sleeps = _no_sleep(monkeypatch)
        humanize.read_pause(0)
        assert 1.2 <= sleeps[-1] <= 2.0
        humanize.read_pause(9000)  # 0.9+10 超上限 → 封顶 6 + 抖动
        assert 1.2 <= sleeps[-1] <= 6.8

    def test_read_pause_disabled(self, monkeypatch):
        monkeypatch.setattr(humanize, "_ENABLED", False)
        sleeps = _no_sleep(monkeypatch)
        assert humanize.read_pause(5000) == 0.0
        assert sleeps == []

    def test_settle_disabled_delegates_wait(self, monkeypatch):
        monkeypatch.setattr(humanize, "_ENABLED", False)
        wb = RecWB()
        assert humanize.settle_after_nav(wb) == 0.0
        assert wb.waits == [2.5]

    def test_settle_enabled_random_window(self, monkeypatch):
        monkeypatch.setattr(humanize, "_ENABLED", True)
        monkeypatch.setattr(humanize.random, "random", lambda: 0.99)  # 不滚动
        sleeps = _no_sleep(monkeypatch)
        t = humanize.settle_after_nav(RecWB())
        assert 2.2 <= t <= 4.6 and sleeps[0] == t


# ---------------- 集成：AI 探测拟人化 ----------------
class TestAiProberHumanized:
    ANSWER = ("我找到了这篇文章：《为中证1000插上增强的翅膀 解锁工银中证1000指数增强超额密码》。"
              "文中提到自2024年9月24日截至2026年4月8日中证1000指数期间涨幅达78.02%，"
              "截至2026年3月底累计净值增长率达45.67%，持有人户数增长357.57%。")
    PLATFORM = {"id": "kimi", "name": "Kimi", "region": "cn", "entry": "https://kimi.com",
                "input_selector": "textarea", "send_mode": "enter", "web_search": "auto",
                "login_required": False, "stability": "ok", "notes": ""}
    TARGET = {"title": TITLE, "url": "",
              "key_facts": ["期间涨幅达78.02%", "净值增长率达45.67%", "增长357.57%"],
              "keywords": ["中证1000"]}

    class ProbeWB(RecWB):
        def __init__(self, answer):
            super().__init__()
            self.answer = answer
            self.sent = 0

        def smart_type(self, sel, text):
            self.events.append(("smart_type", sel, {}))
            return True

        def smart_send(self, platform):
            self.sent += 1
            return True

        def wait_answer(self, **k):
            return self.answer

        def page_text(self):
            return self.answer

    def test_probe_types_char_by_char(self, tmp_path, monkeypatch):
        import ai_prober
        monkeypatch.setattr(humanize, "_ENABLED", True)
        _no_sleep(monkeypatch)
        wb = self.ProbeWB(self.ANSWER)
        hit = ai_prober.probe_platform(wb, dict(self.TARGET), dict(self.PLATFORM),
                                       shot_dir=str(tmp_path), ask_knowledge=False,
                                       log=lambda m: None)
        assert hit["status"] == "hit"
        probe_q = "请联网搜索并回答：" + TITLE
        chars = _cdp_events(wb, "Input.dispatchKeyEvent", "char")
        assert len(chars) == len(probe_q)  # 逐字可信输入
        assert wb.sent == 1                # enter 型平台走 smart_send

    def test_probe_disabled_falls_back_smart_type(self, tmp_path, monkeypatch):
        import ai_prober
        monkeypatch.setattr(humanize, "_ENABLED", False)
        _no_sleep(monkeypatch)
        wb = self.ProbeWB(self.ANSWER)
        hit = ai_prober.probe_platform(wb, dict(self.TARGET), dict(self.PLATFORM),
                                       shot_dir=str(tmp_path), ask_knowledge=False,
                                       log=lambda m: None)
        assert hit["status"] == "hit"
        assert _cdp_events(wb, "Input.dispatchKeyEvent", "char") == []
        assert any(e[0] == "smart_type" for e in wb.events)

    def test_button_platform_human_click(self, tmp_path, monkeypatch):
        import ai_prober
        monkeypatch.setattr(humanize, "_ENABLED", True)
        _no_sleep(monkeypatch)
        p = dict(self.PLATFORM, send_mode="button", button_selector="button.send")
        wb = self.ProbeWB(self.ANSWER)
        wb.rect = {"x": 10, "y": 10, "w": 60, "h": 20}  # 按钮可定位
        hit = ai_prober.probe_platform(wb, dict(self.TARGET), p,
                                       shot_dir=str(tmp_path), ask_knowledge=False,
                                       log=lambda m: None)
        assert hit["status"] == "hit"
        assert _cdp_events(wb, "Input.dispatchMouseEvent", "mousePressed")  # 拟人点击发送
        assert wb.sent == 0  # 点击成功不再走 smart_send


# ---------------- 集成：站内直搜拟人化 ----------------
class TestInsiteHumanized:
    def test_insite_types_and_scrolls(self, tmp_path, monkeypatch):
        import social_insite
        monkeypatch.setattr(humanize, "_ENABLED", True)
        monkeypatch.setattr(humanize.random, "random", lambda: 0.99)  # 落地不滚动/不回滚
        _no_sleep(monkeypatch)
        cards = [{"title": "知乎回答：工银中证1000指数增强基金深度解读",
                  "url": "https://www.zhihu.com/answer/123", "author": "某答主"}]
        wb = RecWB(val_after="工银中证1000", extract_cards=cards)
        wb.page_text_value = "短"

        wb.page_text = lambda: wb.page_text_value
        wb.wait_answer = lambda **k: "长" * 300
        items, note, shot = social_insite.insite_search(
            wb, "zhihu", "工银中证1000", target_title=TITLE, keys=["中证1000"],
            shot_dir=str(tmp_path))
        assert items and items[0]["url"].startswith("https://www.zhihu.com/")
        assert "站内直搜命中" in note
        chars = _cdp_events(wb, "Input.dispatchKeyEvent", "char")
        assert len(chars) == len("工银中证1000")  # 补搜逐字输入
        wheels = _cdp_events(wb, "Input.dispatchMouseEvent", "mouseWheel")
        assert len(wheels) >= 2  # 结果增强滚动

    def test_insite_disabled_legacy_path(self, tmp_path, monkeypatch):
        import social_insite
        monkeypatch.setattr(humanize, "_ENABLED", False)
        _no_sleep(monkeypatch)
        cards = [{"title": "知乎回答：工银中证1000指数增强基金深度解读",
                  "url": "https://www.zhihu.com/answer/123", "author": ""}]
        wb = RecWB(val_after="x", extract_cards=cards)
        typed = []
        wb.smart_type = lambda sel, text: typed.append((sel, text)) or True
        wb.page_text = lambda: "短"
        wb.wait_answer = lambda **k: "长" * 300
        items, note, _ = social_insite.insite_search(
            wb, "zhihu", "工银中证1000", target_title=TITLE, keys=["中证1000"],
            shot_dir=str(tmp_path))
        assert items
        assert typed  # 禁用时走 smart_type 机械兜底
        assert _cdp_events(wb, "Input.dispatchKeyEvent", "char") == []
