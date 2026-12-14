# -*- coding: utf-8 -*-
"""test_media_searcher.py — 媒体收录检测测试（mock 百度通道）。全部离线。"""
import _base  # noqa: F401
import media_searcher
import registry_media


TITLE = "为中证1000插上增强的翅膀 解锁工银中证1000指数增强超额密码"


def _patch_baidu(monkeypatch, results):
    monkeypatch.setattr(media_searcher.engine_search, "baidu_search",
                        lambda q, want_top=20: results)
    monkeypatch.setattr(media_searcher.engine_search, "resolve_baidu_link",
                        lambda u, timeout=12, headers=None: u)
    monkeypatch.setattr(media_searcher.engine_search, "polite_sleep", lambda a=1, b=2: None)
    monkeypatch.setattr(media_searcher, "site_search", lambda media, q, want=8: [])
    monkeypatch.setattr(media_searcher, "polite_sleep", lambda a=1, b=2: None)


class TestClassify:
    def test_strong_hit(self):
        strong, weak = media_searcher._classify(
            [{"title": TITLE, "similarity": 0.95}], TITLE)
        assert len(strong) == 1 and not weak

    def test_variant_partial(self):
        strong, weak = media_searcher._classify(
            [{"title": "中证1000指数增强超额密码", "similarity": 0.5}], TITLE)
        assert not strong and len(weak) == 1

    def test_unrelated(self):
        strong, weak = media_searcher._classify(
            [{"title": "完全无关的另一篇文章标题", "similarity": 0.1}], TITLE)
        assert not strong and not weak


class TestCheckMedia:
    def test_hit_flow(self, monkeypatch):
        _patch_baidu(monkeypatch, [{"title": TITLE, "url": "https://www.cs.com.cn/a.html"}])
        target = {"title": TITLE, "keywords": ["中证1000"]}
        hit = media_searcher.check_media(target, registry_media.get_media("cs"))
        assert hit["status"] == "hit"
        assert hit["group"] == "tier2"
        assert hit["channel_id"] == "media:cs"

    def test_partial_variant(self, monkeypatch):
        monkeypatch.setattr(media_searcher.engine_search, "baidu_site_check",
                            lambda q, domains, title="": (
                                [{"title": "变体标题", "url": "https://x.com/a", "similarity": 0.5}], 0.1))
        monkeypatch.setattr(media_searcher, "site_search", lambda media, q, want=8: [])
        target = {"title": TITLE, "keywords": []}
        hit = media_searcher.check_media(target, registry_media.get_media("stcn"))
        assert hit["status"] == "partial"

    def test_miss(self, monkeypatch):
        _patch_baidu(monkeypatch, [])
        hit = media_searcher.check_media({"title": TITLE, "keywords": []},
                                         registry_media.get_media("xinhua"))
        assert hit["status"] == "miss"
        assert hit["group"] == "tier1"

    def test_captcha_marks_error_not_miss(self, monkeypatch):
        """验证码 → error（渠道异常），绝不 miss（未收录）。"""
        monkeypatch.setattr(media_searcher.engine_search, "baidu_site_check",
                            lambda q, domains, title="": (None, 0.1))
        monkeypatch.setattr(media_searcher, "site_search", lambda media, q, want=8: [])
        hit = media_searcher.check_media({"title": "t", "keywords": []},
                                         registry_media.get_media("xinhua"))
        assert hit["status"] == "error"
        assert "安全验证" in hit["note"]

    def test_wind_no_domains_skip(self, monkeypatch):
        _patch_baidu(monkeypatch, [])
        hit = media_searcher.check_media({"title": "t", "keywords": []},
                                         registry_media.get_media("wind"))
        assert hit["status"] == "skipped"
        assert "公众号" in hit["note"]

    def test_error_caught(self, monkeypatch):
        def boom(q, domains, title=""):
            raise IOError("net")
        monkeypatch.setattr(media_searcher.engine_search, "baidu_site_check", boom)
        monkeypatch.setattr(media_searcher, "site_search", lambda media, q, want=8: [])
        hit = media_searcher.check_media({"title": "t", "keywords": []},
                                         registry_media.get_media("thepaper"))
        assert hit["status"] == "error"
        assert "渠道异常" in hit["note"]

    def test_site_query_text_prefers_title(self):
        q = media_searcher._site_query_text({"title": "标题X", "keywords": ["k"]})
        assert q == "标题X"

    def test_site_query_text_fallback_keywords(self):
        q = media_searcher._site_query_text({"title": "", "keywords": ["a", "b"]})
        assert q == "a b"


class TestCheckAll:
    def test_all_media_returns_67(self, monkeypatch):
        # v1.5：财经网补录后核心媒体 36 → 37；v1.6：补全 30 家后 37 → 67
        _patch_baidu(monkeypatch, [])
        out = media_searcher.check_all_media({"title": "t", "keywords": []})
        assert len(out) == 67

    def test_tier1_only(self, monkeypatch):
        _patch_baidu(monkeypatch, [])
        out = media_searcher.check_all_media({"title": "t", "keywords": []}, tier="tier1")
        assert len(out) == 15
        assert all(c["group"] == "tier1" for c in out)

    def test_exception_recorded_not_raised(self, monkeypatch):
        _patch_baidu(monkeypatch, [])  # v1.6：广撒网预检也要离线
        def boom(target, media, max_domains=2):
            raise ValueError("unexpected")
        monkeypatch.setattr(media_searcher, "check_media", boom)
        monkeypatch.setattr(media_searcher, "polite_sleep", lambda a=1, b=2: None)
        out = media_searcher.check_all_media({"title": "t", "keywords": []}, tier="tier1")
        assert all(c["status"] == "error" for c in out)
