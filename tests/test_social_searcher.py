# -*- coding: utf-8 -*-
"""test_social_searcher.py — 自媒体平台检测测试（mock 全部网络/浏览器依赖）。全部离线。"""
import json

import _base  # noqa: F401
import social_searcher
import registry_social


def _patch_site(monkeypatch, hits):
    monkeypatch.setattr(social_searcher.engine_search, "baidu_search",
                        lambda q: [{"title": h[0], "url": h[1]} for h in hits])
    monkeypatch.setattr(social_searcher.engine_search, "resolve_baidu_link", lambda u, timeout=12: u)
    monkeypatch.setattr(social_searcher.engine_search, "polite_sleep", lambda a=1, b=2: None)
    monkeypatch.setattr(social_searcher, "polite_sleep", lambda a=1, b=2: None)
    # 隔离搜狗微信通道：避免真实启动 Playwright Chrome 与联网（测试必须全离线）
    monkeypatch.setattr(social_searcher, "sogou_wechat_check",
                        lambda t, max_items=6: (None, "搜狗微信通道已在测试中隔离"))


class TestWeiboApi:
    def test_parse_cards(self, monkeypatch):
        payload = {"data": {"cards": [
            {"card_type": 9, "mblog": {"id": "111", "text": "工银美丽城镇<em>基金</em>业绩亮眼",
                                        "reposts_count": 3, "comments_count": 5, "attitudes_count": 10,
                                        "user": {"screen_name": "财经博主"}}},
            {"card_type": 4, "other": True}]}}
        monkeypatch.setattr(social_searcher, "http_get",
                            lambda u, headers=None, timeout=20, **kw: (json.dumps(payload), u))
        items, note = social_searcher.weibo_check({"title": "工银美丽城镇基金业绩亮眼", "keywords": []})
        assert len(items) == 1
        assert items[0]["author"] == "财经博主"
        assert items[0]["comments"] == 5

    def test_api_fail(self, monkeypatch):
        def boom(u, headers=None, timeout=20, **kw):
            raise IOError("down")
        monkeypatch.setattr(social_searcher, "http_get", boom)
        items, note = social_searcher.weibo_check({"title": "t", "keywords": []})
        assert items is None
        assert "失败" in note


class TestBilibili:
    def test_parse_video(self, monkeypatch):
        payload = {"data": {"result": [
            {"bvid": "BV1xx411", "title": "工银美丽城镇<em class=\"keyword\">解读</em>",
             "author": "UP主", "play": 12345}]}}
        monkeypatch.setattr(social_searcher, "http_get",
                            lambda u, headers=None, timeout=20, **kw: (json.dumps(payload), u))
        items, note = social_searcher.bilibili_check({"title": "工银美丽城镇解读", "keywords": []})
        assert len(items) == 1
        assert items[0]["plays"] == 12345
        assert "bilibili.com/video/BV1xx411" in items[0]["url"]

    def test_api_fail_is_channel_error_not_miss(self, monkeypatch):
        """v1.8：接口请求失败必须返回 None（渠道异常），不能继续当成"B站未收录"。
        旧断言 items==[] + note 含"未命中" 记录的正是这个假阴性缺陷。"""
        def boom(u, headers=None, timeout=20, **kw):
            raise IOError("down")
        monkeypatch.setattr(social_searcher, "http_get", boom)
        items, note = social_searcher.bilibili_check({"title": "t", "keywords": []})
        assert items is None
        assert "非未收录" in note
        hit = social_searcher.check_social(
            {"title": "t", "keywords": []}, registry_social.get_platform("bilibili"))
        assert hit["status"] == "error"

    def test_antispider_code_is_channel_error(self, monkeypatch):
        """B站 -412 风控会正常应答但没有 result：同样是通道异常，不是零命中。"""
        payload = {"code": -412, "message": "request was blocked"}
        monkeypatch.setattr(social_searcher, "http_get",
                            lambda u, headers=None, timeout=20, **kw: (json.dumps(payload), u))
        items, note = social_searcher.bilibili_check({"title": "t", "keywords": []})
        assert items is None and "-412" in note

    def test_genuine_zero_result_is_miss(self, monkeypatch):
        payload = {"code": 0, "data": {"result": []}}
        monkeypatch.setattr(social_searcher, "http_get",
                            lambda u, headers=None, timeout=20, **kw: (json.dumps(payload), u))
        items, note = social_searcher.bilibili_check({"title": "t", "keywords": []})
        assert items == [] and "未命中" in note


class TestCheckSocial:
    def test_none_method_skipped(self):
        hit = social_searcher.check_social({"title": "t", "keywords": []},
                                           registry_social.get_platform("channels"))
        assert hit["status"] == "skipped"
        assert "无公开" in hit["note"] or "人工" in hit["note"]

    def test_baidu_site_hit(self, monkeypatch):
        _patch_site(monkeypatch, [("标题完全一致的文章标题", "https://www.douyin.com/video/1")])
        hit = social_searcher.check_social({"title": "标题完全一致的文章标题", "keywords": []},
                                           registry_social.get_platform("douyin"))
        assert hit["status"] == "hit"
        assert hit["channel_id"] == "social:douyin"

    def test_baidu_site_partial(self, monkeypatch):
        _patch_site(monkeypatch, [("部分一致的标题内容", "https://www.zhihu.com/question/1")])
        hit = social_searcher.check_social({"title": "完全一致的标题内容另外一个", "keywords": []},
                                           registry_social.get_platform("zhihu"))
        assert hit["status"] in ("hit", "partial")
        assert hit["items"]

    def test_baidu_captcha_marks_error(self, monkeypatch):
        """百度验证码 → error（渠道异常），不误标 miss。"""
        monkeypatch.setattr(social_searcher, "_baidu_site_items",
                            lambda p, q, t: (None, "百度触发安全验证（查询过频），本轮无法判定"))
        hit = social_searcher.check_social({"title": "t", "keywords": []},
                                           registry_social.get_platform("douyin"))
        assert hit["status"] == "error"
        assert "安全验证" in hit["note"]

    def test_baidu_site_miss(self, monkeypatch):
        _patch_site(monkeypatch, [])
        hit = social_searcher.check_social({"title": "某标题", "keywords": []},
                                           registry_social.get_platform("xiaohongshu"))
        assert hit["status"] == "miss"

    def test_sogou_wechat_degrades_on_error(self, monkeypatch):
        def broken(target, max_items=6):
            return None, "搜狗微信通道失败：测试"
        monkeypatch.setattr(social_searcher, "sogou_wechat_check", broken)
        _patch_site(monkeypatch, [("公众号文章标题内容", "https://mp.weixin.qq.com/s/abc")])
        hit = social_searcher.check_social({"title": "公众号文章标题内容", "keywords": []},
                                           registry_social.get_platform("wechat_mp"))
        assert hit["status"] in ("hit", "partial")
        assert "降级" in hit["note"]

    def test_sogou_wechat_no_playwright_path(self, monkeypatch):
        """use_playwright=False 时直接走百度 site: 通道。"""
        _patch_site(monkeypatch, [("标题内容完全一致", "https://mp.weixin.qq.com/s/x")])
        hit = social_searcher.check_social({"title": "标题内容完全一致", "keywords": []},
                                           registry_social.get_platform("wechat_mp"),
                                           use_playwright=False)
        assert hit["status"] == "hit"


class TestCheckAllSocial:
    def test_returns_10(self, monkeypatch):
        _patch_site(monkeypatch, [])
        monkeypatch.setattr(social_searcher, "weibo_check", lambda t, want=10: ([], "未命中"))
        monkeypatch.setattr(social_searcher, "bilibili_check", lambda t, want=10: ([], "未命中"))
        out = social_searcher.check_all_social({"title": "t", "keywords": []})
        assert len(out) == 10

    def test_exception_recorded(self, monkeypatch):
        def boom(target, platform, use_playwright=True):
            raise ValueError("x")
        monkeypatch.setattr(social_searcher, "check_social", boom)
        monkeypatch.setattr(social_searcher, "polite_sleep", lambda a=1, b=2: None)
        out = social_searcher.check_all_social({"title": "t", "keywords": []})
        assert len(out) == 10
        assert all(c["status"] == "error" for c in out)


class TestStrongHelper:
    def test_strong_true(self):
        assert social_searcher._strong([{"similarity": 0.8}], "t")

    def test_strong_false(self):
        assert not social_searcher._strong([{"similarity": 0.2}], "t")
        assert not social_searcher._strong([], "t")

    def test_strong_no_title(self):
        assert social_searcher._strong([{"similarity": 0}], "")
