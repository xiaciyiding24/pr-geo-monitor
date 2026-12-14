# -*- coding: utf-8 -*-
"""test_engine_search.py — 搜索引擎通道测试（mock http_get 与 webbridge）。全部离线。"""
import _base  # noqa: F401
import engine_search


BAIDU_HTML = """<html><body>
<h3 class="c-title en"><a href="http://www.baidu.com/link?url=AAA">工银美丽城镇股票深耕地产产业链</a></h3>
<h3 class="c-title"><a href="http://www.baidu.com/link?url=BBB">另一条结果标题</a></h3>
</body></html>"""

CAPTCHA_HTML = "<html>百度安全验证 wappass.baidu.com</html>"


class TestBaiduSearch:
    def setup_method(self):
        engine_search.CAPTCHA_COOLDOWN["until"] = 0.0

    def teardown_method(self):
        engine_search.CAPTCHA_COOLDOWN["until"] = 0.0

    def test_parse_results(self, monkeypatch):
        monkeypatch.setattr(engine_search, "http_get", lambda u, headers=None, timeout=25: (BAIDU_HTML, u))
        r = engine_search.baidu_search("测试")
        assert len(r) == 2
        assert r[0]["title"] == "工银美丽城镇股票深耕地产产业链"

    def test_captcha_returns_none(self, monkeypatch):
        import time as _t
        monkeypatch.setattr(_t, "sleep", lambda s: None)
        monkeypatch.setattr(engine_search, "http_get", lambda u, headers=None, timeout=25: (CAPTCHA_HTML, u))
        assert engine_search.baidu_search("测试") is None
        assert engine_search.CAPTCHA_COOLDOWN["until"] > _t.time()

    def test_empty_page(self, monkeypatch):
        monkeypatch.setattr(engine_search, "http_get", lambda u, headers=None, timeout=25: ("<html></html>", u))
        assert engine_search.baidu_search("测试") == []

    def test_want_top_limit(self, monkeypatch):
        monkeypatch.setattr(engine_search, "http_get", lambda u, headers=None, timeout=25: (BAIDU_HTML, u))
        assert len(engine_search.baidu_search("x", want_top=1)) == 1


class TestResolveBaiduLink:
    def test_passthrough(self):
        assert engine_search.resolve_baidu_link("https://cs.com.cn/a.html") == "https://cs.com.cn/a.html"

    def test_redirect_resolved(self, monkeypatch):
        monkeypatch.setattr(engine_search, "http_get",
                            lambda u, timeout=12, headers=None: ("", "https://real.example.com/x.html"))
        assert engine_search.resolve_baidu_link("http://www.baidu.com/link?url=X") == \
            "https://real.example.com/x.html"

    def test_redirect_fail_returns_original(self, monkeypatch):
        def boom(u, timeout=12):
            raise IOError("net down")
        monkeypatch.setattr(engine_search, "http_get", boom)
        link = "http://www.baidu.com/link?url=X"
        assert engine_search.resolve_baidu_link(link) == link


class TestBaiduSiteCheck:
    def test_mock_site_hits(self, monkeypatch):
        monkeypatch.setattr(engine_search, "baidu_search",
                            lambda q: [{"title": "工银美丽城镇股票深耕地产产业链",
                                        "url": "http://www.baidu.com/link?url=A"}])
        monkeypatch.setattr(engine_search, "resolve_baidu_link",
                            lambda u, timeout=12, headers=None: "https://www.cs.com.cn/real.html")
        monkeypatch.setattr(engine_search, "polite_sleep", lambda a=1, b=2: None)
        hits, elapsed = engine_search.baidu_site_check("工银美丽城镇", ["cs.com.cn"], "工银美丽城镇股票深耕地产产业链")
        assert len(hits) == 1
        assert hits[0]["url"] == "https://www.cs.com.cn/real.html"
        assert hits[0]["similarity"] >= 0.6

    def test_no_hits(self, monkeypatch):
        monkeypatch.setattr(engine_search, "baidu_search", lambda q: [])
        monkeypatch.setattr(engine_search, "polite_sleep", lambda a=1, b=2: None)
        hits, _ = engine_search.baidu_site_check("q", ["x.com"], "")
        assert hits == []


class TestBingWebbridge:
    def test_bing_parse(self, monkeypatch):
        html = """<li class="b_algo"><h2><a href="https://www.jrtzb.cn/x.html">双五星评级 工银添慧债券</a></h2>
        <p>文章摘要内容……</p></li>"""
        calls = {}

        class FakeWB:
            def navigate(self, u, group_title=None):
                calls["nav"] = u

            def wait(self, s):
                pass

            def evaluate(self, code):
                calls["eval"] = True
                return html

        hits, note = engine_search.bing_check_via_webbridge("q", FakeWB(), "双五星评级 工银添慧债券")
        assert len(hits) == 1
        assert hits[0]["url"] == "https://www.jrtzb.cn/x.html"
        assert note == ""

    def test_bing_exception(self):
        class BadWB:
            def navigate(self, *a, **k):
                raise IOError("daemon down")

        hits, note = engine_search.bing_check_via_webbridge("q", BadWB())
        assert hits == []
        assert "失败" in note


class TestCaptchaCircuitBreaker:
    """防回归：验证码必须标渠道异常（error），绝不误标 miss（2026-08-25 冒烟坑）。"""

    def test_captcha_returns_none(self, monkeypatch):
        import time as _t
        monkeypatch.setattr(_t, "sleep", lambda s: None)
        monkeypatch.setattr(engine_search, "http_get",
                            lambda u, headers=None, timeout=25: (CAPTCHA_HTML, u))
        assert engine_search.baidu_search("q") is None

    def test_circuit_breaker_engages(self, monkeypatch):
        import time as _t
        monkeypatch.setattr(_t, "sleep", lambda s: None)
        monkeypatch.setattr(engine_search, "http_get",
                            lambda u, headers=None, timeout=25: (CAPTCHA_HTML, u))
        engine_search.CAPTCHA_COOLDOWN["until"] = 0.0
        assert engine_search.baidu_search("q") is None
        assert engine_search.CAPTCHA_COOLDOWN["until"] > _t.time()  # 熔断已开启
        calls = {"n": 0}

        def counting(u, headers=None, timeout=25):
            calls["n"] += 1
            return ("<html></html>", u)
        monkeypatch.setattr(engine_search, "http_get", counting)
        assert engine_search.baidu_search("q") is None  # 熔断期内不再请求
        assert calls["n"] == 0

    def test_site_check_none_on_captcha(self, monkeypatch):
        monkeypatch.setattr(engine_search, "baidu_search", lambda q, **kw: None)
        monkeypatch.setattr(engine_search, "polite_sleep", lambda a=1, b=2: None)
        hits, _ = engine_search.baidu_site_check("q", ["x.com"], "")
        assert hits is None

    def teardown_method(self):
        engine_search.CAPTCHA_COOLDOWN["until"] = 0.0


class TestCheckSearchEngines:
    def test_full_flow_with_mocks(self, monkeypatch):
        monkeypatch.setattr(engine_search, "baidu_search",
                            lambda q: [{"title": "某文章标题", "url": "https://x.com/a"}])
        monkeypatch.setattr(engine_search, "resolve_baidu_link", lambda u, timeout=12, headers=None: u)
        monkeypatch.setattr(engine_search, "sogou_web_check", lambda q, t="": ([], "", 0.0))
        monkeypatch.setattr(engine_search, "so360_check", lambda q, t="": ([], "", 0.0))
        target = {"title": "某文章标题", "keywords": ["k"]}
        out = engine_search.check_search_engines(target, wb_client=None)
        ids = [c["channel_id"] for c in out]
        assert "baidu" in ids and "bing" in ids and "sogou_web" in ids and "so360" in ids
        baidu = next(c for c in out if c["channel_id"] == "baidu")
        assert baidu["status"] == "hit"
        bing = next(c for c in out if c["channel_id"] == "bing")
        assert bing["status"] == "skipped"  # 无 webbridge 时如实跳过

    def test_baidu_error_flow(self, monkeypatch):
        monkeypatch.setattr(engine_search, "baidu_search", lambda q: None)
        monkeypatch.setattr(engine_search, "sogou_web_check", lambda q, t="": ([], "", 0.0))
        monkeypatch.setattr(engine_search, "so360_check", lambda q, t="": ([], "", 0.0))
        out = engine_search.check_search_engines({"title": "t", "keywords": []})
        baidu = next(c for c in out if c["channel_id"] == "baidu")
        assert baidu["status"] == "error"
