# -*- coding: utf-8 -*-
"""test_v11_insite.py — v1.1 自媒体站内直搜升级回归测试。

覆盖：
- INSITE_CONFIGS 5 平台配置完整性与注册表一致性
- 通用行抽取（噪声过滤/关键词命中/相似度/去重/上限）
- 登录墙/风控检测
- insite_search 主流程（结构化抽取/通用兜底/登录墙降级/无结果/异常/截图/输入框补搜）
- check_social wb_insite 分支（命中/部分/未命中/降级链/模式开关）
- run.py CLI（social 子命令与 --social-mode）
- Word 报告第六板块（检索方式列与站内截图两态）

全部离线：FakeWebBridge 注入，零网络零真实浏览器。
"""
import base64
import json
import os
import sys

import _base  # noqa: F401
import registry_social
import social_insite
import social_searcher

# 1x1 透明 PNG（Word 嵌图测试用）
_PNG_B64 = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ"
            "AAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


class FakeWebBridge:
    """可编排的 webbridge 替身。"""

    def __init__(self, page_text="", evaluate_result=None, fail_eval=False,
                 fail_shot=False, fail_nav=False):
        self.page_text_value = page_text
        self.evaluate_result = evaluate_result
        self.fail_eval = fail_eval
        self.fail_shot = fail_shot
        self.fail_nav = fail_nav
        self.navigated = []
        self.screenshotted = []
        self.typed = []
        self.enters = 0

    def navigate(self, url, new_tab=False, group_title=None, timeout=None):
        if self.fail_nav:
            raise IOError("navigate fail")
        self.navigated.append(url)
        return {"ok": True}

    def wait(self, seconds):
        pass

    def page_text(self):
        return self.page_text_value

    def smart_type(self, selector, text):
        self.typed.append((selector, text))
        return True

    def cdp_press_enter(self):
        self.enters += 1
        return True

    def wait_answer(self, stable_rounds=3, interval=4, max_wait=120, min_len=30, exclude=""):
        return self.page_text_value

    def evaluate(self, code):
        if self.fail_eval:
            raise IOError("evaluate fail")
        return self.evaluate_result

    def screenshot(self, path):
        if self.fail_shot:
            raise IOError("shot fail")
        self.screenshotted.append(path)
        return {"ok": True}


# ---------------- 配置与注册表一致性 ----------------
class TestConfigs:
    def test_five_platforms(self):
        assert set(social_insite.INSITE_CONFIGS.keys()) == \
            {"douyin", "xiaohongshu", "kuaishou", "zhihu", "toutiao"}

    def test_search_url_placeholder(self):
        for cfg in social_insite.INSITE_CONFIGS.values():
            assert "{q}" in cfg["search_url"]
            assert cfg["search_url"].startswith("https://")
            assert cfg.get("name") and cfg.get("card_selector")

    def test_registry_five_wb_insite(self):
        for pid in ("douyin", "xiaohongshu", "kuaishou", "zhihu", "toutiao"):
            p = registry_social.get_platform(pid)
            assert p["method"] == "wb_insite", pid
            assert p["fallback"] == "baidu_site", pid

    def test_registry_others_unchanged(self):
        assert registry_social.get_platform("weibo")["method"] == "weibo_api"
        assert registry_social.get_platform("bilibili")["method"] == "bilibili_api"
        assert registry_social.get_platform("wechat_mp")["method"] == "sogou_wechat"
        assert registry_social.get_platform("baijiahao")["method"] == "baidu_site"
        assert registry_social.get_platform("channels")["method"] == "none"

    def test_registry_count_still_10(self):
        assert len(registry_social.SOCIAL_PLATFORMS) == 10


# ---------------- 通用行抽取 ----------------
class TestGenericExtract:
    def test_keyword_line_kept(self):
        text = "首页 推荐 全部 视频 用户\n工银美丽城镇基金业绩亮眼引发关注热议话题讨论\n"
        items = social_insite.generic_extract(text, ["工银美丽城镇"])
        assert len(items) == 1
        assert "工银美丽城镇" in items[0]["title"]
        assert items[0]["url"] == ""

    def test_noise_filtered(self):
        text = "登录\n1.2万\n3小时前 5万次浏览\n工银美丽城镇基金业绩表现持续稳健向好发展态势明显啊"
        items = social_insite.generic_extract(text, ["工银美丽城镇"])
        assert len(items) == 1

    def test_similarity_line_kept_without_keyword(self):
        text = "工银美丽城镇基金业绩亮眼\n"
        items = social_insite.generic_extract(text, [], target_title="工银美丽城镇基金业绩亮眼")
        assert len(items) == 1 and items[0]["similarity"] == 1.0

    def test_unrelated_dropped(self):
        text = "今天天气不错适合出门散步游玩放松一下心情很好的呀朋友们快点来吧"
        assert social_insite.generic_extract(text, ["工银美丽城镇"]) == []

    def test_max_items_cap(self):
        lines = "\n".join(f"工银美丽城镇相关条目第{i}条内容测试样本数据填充" for i in range(20))
        items = social_insite.generic_extract(lines, ["工银美丽城镇"], max_items=5)
        assert len(items) == 5

    def test_dedup(self):
        text = "工银美丽城镇基金业绩亮眼内容重复行测试样本数据填充用啊哈呀哦嗯的了吧呢么"
        items = social_insite.generic_extract((text + "\n" + text), ["工银美丽城镇"])
        assert len(items) == 1

    def test_short_lines_dropped(self):
        assert social_insite.generic_extract("工银美丽", ["工银美丽"]) == []
        assert social_insite.generic_extract("", ["k"]) == []


# ---------------- 登录墙检测 ----------------
class TestLoginWall:
    def test_marker_detected(self):
        assert social_insite.detect_login_wall("请扫码登录后继续查看结果")
        assert social_insite.detect_login_wall("访问过于频繁，请完成验证")

    def test_normal_text_not_wall(self):
        assert not social_insite.detect_login_wall("搜索结果：共找到 12 条相关内容")
        assert not social_insite.detect_login_wall("")


# ---------------- insite_search 主流程 ----------------
class TestInsiteSearch:
    def test_structured_hit(self, tmp_path):
        ev = json.dumps([{"title": "工银美丽城镇基金业绩亮眼", "url": "https://www.douyin.com/video/1",
                          "author": "财经号"}])
        wb = FakeWebBridge(page_text="页面已渲染" * 30, evaluate_result=ev)
        items, note, shot = social_insite.insite_search(
            wb, "douyin", "工银美丽城镇", target_title="工银美丽城镇基金业绩亮眼",
            shot_dir=str(tmp_path))
        assert items and items[0]["similarity"] == 1.0
        assert items[0]["url"].endswith("/video/1")
        assert "站内直搜命中" in note and "结构化" in note
        assert shot.endswith(".png") and os.path.isabs(shot)
        assert wb.navigated and "douyin.com/search" in wb.navigated[0]

    def test_generic_fallback_when_eval_fails(self, tmp_path):
        page = "首页 推荐 视频 用户\n1.2万\n工银美丽城镇基金业绩亮眼引发关注热议话题讨论"
        wb = FakeWebBridge(page_text=page, fail_eval=True)
        items, note, _ = social_insite.insite_search(
            wb, "zhihu", "工银美丽城镇", target_title="", shot_dir=str(tmp_path))
        assert len(items) == 1
        assert "通用" in note

    def test_login_wall_returns_none(self, tmp_path):
        wb = FakeWebBridge(page_text="请扫码登录后继续查看搜索结果内容" * 3, fail_eval=True)
        items, note, shot = social_insite.insite_search(
            wb, "xiaohongshu", "某查询", shot_dir=str(tmp_path))
        assert items is None
        assert "登录墙" in note

    def test_empty_marker_returns_empty_list(self, tmp_path):
        wb = FakeWebBridge(page_text="暂无结果，换个关键词试试吧" + "填充内容" * 30, fail_eval=True)
        items, note, _ = social_insite.insite_search(wb, "kuaishou", "冷门查询词",
                                                     shot_dir=str(tmp_path))
        assert items == []
        assert "无结果" in note

    def test_no_result_no_marker(self, tmp_path):
        wb = FakeWebBridge(page_text="这是一段与查询完全无关的页面文字内容填充样本" * 5,
                           fail_eval=True)
        items, note, _ = social_insite.insite_search(wb, "toutiao", "冷门查询词",
                                                     shot_dir=str(tmp_path))
        assert items == []
        assert "未解析出" in note

    def test_unknown_platform(self):
        items, note, shot = social_insite.insite_search(FakeWebBridge(), "weibo", "q")
        assert items is None and "无站内直搜配置" in note and shot == ""

    def test_empty_query(self):
        items, note, _ = social_insite.insite_search(FakeWebBridge(), "douyin", "")
        assert items is None and "无查询词" in note

    def test_navigate_exception(self):
        wb = FakeWebBridge(fail_nav=True)
        items, note, shot = social_insite.insite_search(wb, "douyin", "q")
        assert items is None and "异常" in note and shot == ""

    def test_shot_failure_does_not_break(self, tmp_path):
        ev = json.dumps([{"title": "工银美丽城镇基金业绩亮眼", "url": "https://x/v", "author": ""}])
        wb = FakeWebBridge(page_text="x" * 200, evaluate_result=ev, fail_shot=True)
        items, note, shot = social_insite.insite_search(
            wb, "douyin", "工银美丽城镇", target_title="工银美丽城镇基金业绩亮眼",
            shot_dir=str(tmp_path))
        assert items and shot == ""

    def test_input_selector_used_when_page_thin(self):
        wb = FakeWebBridge(page_text="加载中", evaluate_result="[]")
        social_insite.insite_search(wb, "kuaishou", "某查询词")
        assert wb.typed and wb.enters == 1

    def test_input_selector_skipped_when_page_rich(self):
        wb = FakeWebBridge(page_text="内容充分" * 60, evaluate_result="[]")
        social_insite.insite_search(wb, "zhihu", "某查询词")
        assert not wb.typed and wb.enters == 0


# ---------------- check_social wb_insite 分支 ----------------
def _patch_insite(monkeypatch, ret):
    monkeypatch.setattr(social_insite, "insite_search",
                        lambda wb, pid, q, target_title="", keys=None, **kw: ret)


def _patch_baidu(monkeypatch, hits):
    """hits=None 表示百度验证码。"""
    monkeypatch.setattr(social_searcher, "_baidu_site_items",
                        lambda p, q, t: (None, "百度触发安全验证") if hits is None
                        else (hits, f"site: 检索 {len(hits)} 条"))


class TestCheckSocialWbInsite:
    def test_insite_hit(self, monkeypatch):
        items = [{"title": "标题完全一致的文章标题", "url": "https://www.douyin.com/video/9",
                  "author": "", "rank": 1, "similarity": 1.0}]
        _patch_insite(monkeypatch, (items, "站内直搜命中 1 条（结构化抽取）", "/shot.png"))
        hit = social_searcher.check_social(
            {"title": "标题完全一致的文章标题", "keywords": []},
            registry_social.get_platform("douyin"), wb=object())
        assert hit["status"] == "hit"
        assert hit["search_mode"] == "站内直搜"
        assert hit["screenshot"] == "/shot.png"

    def test_insite_partial(self, monkeypatch):
        items = [{"title": "略有不同的内容", "url": "", "author": "", "rank": 1, "similarity": 0.3}]
        _patch_insite(monkeypatch, (items, "站内直搜命中 1 条", ""))
        hit = social_searcher.check_social(
            {"title": "完全不一样的标题文本", "keywords": []},
            registry_social.get_platform("zhihu"), wb=object())
        assert hit["status"] == "partial"

    def test_insite_empty_is_miss(self, monkeypatch):
        _patch_insite(monkeypatch, ([], "站内直搜：平台明确返回无结果", ""))
        hit = social_searcher.check_social(
            {"title": "某标题", "keywords": []},
            registry_social.get_platform("toutiao"), wb=object())
        assert hit["status"] == "miss"
        assert hit["search_mode"] == "站内直搜"

    def test_insite_error_degrades_to_baidu(self, monkeypatch):
        _patch_insite(monkeypatch, (None, "站内直搜遇登录墙/风控（抖音）", "/shot.png"))
        _patch_baidu(monkeypatch, [{"title": "标题完全一致的文章标题", "url": "https://www.douyin.com/v",
                                    "similarity": 1.0}])
        hit = social_searcher.check_social(
            {"title": "标题完全一致的文章标题", "keywords": []},
            registry_social.get_platform("douyin"), wb=object())
        assert hit["status"] == "hit"
        assert hit["search_mode"] == "百度侧写（站内失败降级）"
        assert "降级" in hit["note"] and "登录墙" in hit["note"]
        assert hit["screenshot"] == "/shot.png"  # 站内截图保留作证

    def test_insite_error_plus_baidu_captcha_is_error(self, monkeypatch):
        _patch_insite(monkeypatch, (None, "站内直搜遇登录墙/风控（小红书）", ""))
        _patch_baidu(monkeypatch, None)
        hit = social_searcher.check_social(
            {"title": "某标题", "keywords": []},
            registry_social.get_platform("xiaohongshu"), wb=object())
        assert hit["status"] == "error"
        assert "登录墙" in hit["note"] and "安全验证" in hit["note"]

    def test_no_wb_falls_back_baidu(self, monkeypatch):
        _patch_baidu(monkeypatch, [{"title": "标题完全一致的文章标题", "url": "https://www.zhihu.com/q/1",
                                    "similarity": 1.0}])
        called = []
        monkeypatch.setattr(social_insite, "insite_search",
                            lambda *a, **kw: called.append(1) or ([], "", ""))
        hit = social_searcher.check_social(
            {"title": "标题完全一致的文章标题", "keywords": []},
            registry_social.get_platform("zhihu"), wb=None)
        assert hit["status"] == "hit"
        assert hit["search_mode"] == "百度侧写"
        assert "webbridge 未启用" in hit["note"]
        assert not called

    def test_social_mode_baidu_skips_insite(self, monkeypatch):
        _patch_baidu(monkeypatch, [])
        called = []
        monkeypatch.setattr(social_insite, "insite_search",
                            lambda *a, **kw: called.append(1) or ([], "", ""))
        hit = social_searcher.check_social(
            {"title": "某标题", "keywords": []},
            registry_social.get_platform("kuaishou"), wb=object(), social_mode="baidu")
        assert hit["status"] == "miss"
        assert hit["search_mode"] == "百度侧写"
        assert not called

    def test_check_all_social_passes_wb(self, monkeypatch):
        seen = {}

        def fake_check(target, platform, use_playwright=True, wb=None, social_mode="auto"):
            seen["wb"] = wb
            seen["mode"] = social_mode
            return {"channel_id": "social:" + platform["id"], "status": "miss", "items": []}
        monkeypatch.setattr(social_searcher, "check_social", fake_check)
        monkeypatch.setattr(social_searcher, "polite_sleep", lambda a=1, b=2: None)
        wb = object()
        out = social_searcher.check_all_social({"title": "t", "keywords": []},
                                               wb=wb, social_mode="webbridge")
        assert len(out) == 10
        assert seen["wb"] is wb and seen["mode"] == "webbridge"

    def test_check_all_social_exception_record(self, monkeypatch):
        def boom(target, platform, use_playwright=True, wb=None, social_mode="auto"):
            raise ValueError("x")
        monkeypatch.setattr(social_searcher, "check_social", boom)
        monkeypatch.setattr(social_searcher, "polite_sleep", lambda a=1, b=2: None)
        out = social_searcher.check_all_social({"title": "t", "keywords": []})
        assert len(out) == 10
        assert all(c["status"] == "error" and c["search_mode"] == "" for c in out)


# ---------------- CLI ----------------
class TestCli:
    def test_social_subcommand(self, monkeypatch):
        import run
        captured = {}
        monkeypatch.setattr(run, "cmd_social", lambda args: captured.update(vars(args)))
        monkeypatch.setattr(sys, "argv",
                            ["run.py", "social", "--url", "https://e.com/a",
                             "--social-mode", "baidu"])
        run.main()
        assert captured["cmd"] == "social"
        assert captured["social_mode"] == "baidu"
        assert captured["url"] == "https://e.com/a"

    def test_full_default_social_mode_auto(self, monkeypatch):
        import run
        captured = {}
        monkeypatch.setattr(run, "cmd_full", lambda args: captured.update(vars(args)))
        monkeypatch.setattr(sys, "argv", ["run.py", "full", "--title", "t"])
        run.main()
        assert captured["social_mode"] == "auto"


# ---------------- Word 报告第六板块 ----------------
def _social_run_data(tmp_path, shot_exists):
    import metrics as m
    shot_path = ""
    if shot_exists:
        shot_path = str(tmp_path / "douyin_test.png")
        with open(shot_path, "wb") as f:
            f.write(base64.b64decode(_PNG_B64))
    rd = {
        "run_id": "RVSOC1", "created_at": "2026-08-25T11:00:00",
        "target": {"id": "T1", "title": "标题X", "url": "https://e.com/a", "media": "M",
                   "date": "2026-08-25", "keywords": ["k1"]},
        "channels": [
            {"channel_id": "social:douyin", "channel_name": "抖音", "group": "social",
             "status": "hit",
             "items": [{"title": "标题X 相关视频", "url": "https://www.douyin.com/video/1",
                        "similarity": 0.9}],
             "note": "站内直搜命中 1 条", "elapsed": 5,
             "search_mode": "站内直搜", "screenshot": shot_path},
            {"channel_id": "social:weibo", "channel_name": "微博", "group": "social",
             "status": "miss", "items": [], "note": "", "elapsed": 1,
             "search_mode": "", "screenshot": ""},
        ],
        "charts": {}, "strategy": [], "history": [],
    }
    __import__("sentiment").enrich_channel_items(rd["channels"])
    rd["metrics"] = m.aggregate(rd["channels"])
    return rd


class TestWordReportSocial:
    def test_report_with_screenshot(self, tmp_path):
        import word_report
        rd = _social_run_data(tmp_path, shot_exists=True)
        out = str(tmp_path / "r.docx")
        word_report.build_report(rd, out)
        assert os.path.getsize(out) > 10000
        from docx import Document
        doc = Document(out)
        text = "\n".join(p.text for p in doc.paragraphs)
        assert "站内直搜检索截图" in text
        assert len(doc.inline_shapes) >= 1
        # 检索方式列存在于自媒体表格
        table_texts = [c.text for t in doc.tables for r in t.rows for c in r.cells]
        assert any("检索方式" in t for t in table_texts)
        assert any("站内直搜" in t for t in table_texts)

    def test_report_without_screenshot(self, tmp_path):
        import word_report
        rd = _social_run_data(tmp_path, shot_exists=False)
        rd["channels"][0]["screenshot"] = str(tmp_path / "not_exist.png")  # 缺图降级
        out = str(tmp_path / "r2.docx")
        word_report.build_report(rd, out)
        assert os.path.getsize(out) > 10000
        from docx import Document
        doc = Document(out)
        text = "\n".join(p.text for p in doc.paragraphs)
        assert "站内直搜检索截图" not in text  # 无截图板块但不报错

    def test_report_screenshot_missing_file(self, tmp_path):
        """screenshot 字段指向不存在的文件 → 板块自动省略，构建不中断。"""
        import word_report
        rd = _social_run_data(tmp_path, shot_exists=False)
        rd["channels"][0]["screenshot"] = str(tmp_path / "ghost.png")
        out = str(tmp_path / "r3.docx")
        assert word_report.build_report(rd, out) == out
