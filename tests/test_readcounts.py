# -*- coding: utf-8 -*-
"""test_readcounts.py — 阅读量探测测试（mock http_get）。全部离线。"""
import _base  # noqa: F401
import readcounts


class TestProbe:
    def test_wechat_honest_none(self):
        r = readcounts.probe("https://mp.weixin.qq.com/s/abc123")
        assert r["platform"] == "微信公众号"
        assert r["reads"] is None
        assert "登录态" in r["note"]

    def test_eastmoney_page_count(self, monkeypatch):
        monkeypatch.setattr(readcounts, "http_get",
                            lambda u, timeout=15, headers=None, **kw: ('{"readCount": "12345"}', u))
        r = readcounts.probe("https://finance.eastmoney.com/a/123456.html")
        assert r["platform"] == "东方财富"
        assert r["reads"] == 12345

    def test_netease_api(self, monkeypatch):
        monkeypatch.setattr(readcounts, "http_get",
                            lambda u, timeout=15, headers=None, **kw: ('{"pv": 9999}', u))
        r = readcounts.probe("https://www.163.com/dy/article/ABC123XYZ.html")
        assert r["platform"] == "网易"
        assert r["reads"] == 9999

    def test_tencent_count(self, monkeypatch):
        monkeypatch.setattr(readcounts, "http_get",
                            lambda u, timeout=15, headers=None, **kw: ('{"read_count": 4567}', u))
        r = readcounts.probe("https://news.qq.com/rain/a/20260813A069BO00")
        assert r["platform"] == "腾讯新闻"
        assert r["reads"] == 4567

    def test_generic_page(self, monkeypatch):
        monkeypatch.setattr(readcounts, "http_get",
                            lambda u, timeout=15, headers=None, **kw: ('var viewCount = "777";', u))
        r = readcounts.probe("https://other.example.com/news/1.html")
        assert r is None  # viewCount 变量形式不支持，返回 None 而不是编造

    def test_exception_returns_none(self, monkeypatch):
        def boom(u, timeout=15, headers=None, **kw):
            raise IOError("down")
        monkeypatch.setattr(readcounts, "http_get", boom)
        assert readcounts.probe("https://www.163.com/dy/article/XYZ.html") is None

    def test_bad_url(self):
        assert readcounts.probe("not-a-url") is None


class TestEnrichItems:
    def test_enrich_adds_read_data(self, monkeypatch):
        monkeypatch.setattr(readcounts, "probe",
                            lambda u: {"platform": "东方财富", "reads": 100})
        monkeypatch.patch_sleep = True
        import time as _t
        monkeypatch.setattr(_t, "sleep", lambda s: None)
        channels = [{"group": "tier2", "items": [{"url": "https://x.eastmoney.com/a/1.html"},
                                                 {"url": "https://y.eastmoney.com/a/2.html"}]},
                    {"group": "search", "items": [{"url": "https://s.baidu.com/x"}]}]
        readcounts.enrich_items(channels, max_probe=5)
        assert channels[0]["items"][0].get("read_data", {}).get("reads") == 100
        assert "read_data" not in channels[1]["items"][0]

    def test_environ_no_http_items(self):
        channels = [{"group": "tier1", "items": []}]
        readcounts.enrich_items(channels)
        assert channels == [{"group": "tier1", "items": []}]


class TestCountFromPatterns:
    def test_found(self):
        assert readcounts._count_from_patterns('{"showCount": "888"}') == 888
        assert readcounts._count_from_patterns('{"viewCount": 889}') == 889

    def test_not_found(self):
        assert readcounts._count_from_patterns("{}") is None
        assert readcounts._count_from_patterns('{"pv": "12"}') is None  # 太短（<3位）不取
