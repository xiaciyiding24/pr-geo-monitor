# -*- coding: utf-8 -*-
"""test_v15_upgrade.py — v1.5 全面升级防回归测试（全部离线 mock）。

覆盖：
1. 百度通道四重防护：会话指纹 / 全局配速 / 熔断跨进程落盘 / SERP 解析失败识别
2. 媒体层：熔断跳过与实际撞验证码的文案区分 / 关键词二次检索 / 数字指纹辅助判定
3. 财经网补录（TIER2 21→22，核心 36→37）
4. URL 指纹稳定目标 ID（复跑自动链历史）
5. 引用溯源三级判定 + 评分卡溯源加分 + geo_summary 溯源分布
6. AI 层断点续跑缓存（TTL）
7. storage.geo_history 衰减矩阵 + charts.geo_decay_chart
8. jobs D+N 衰减复测计划（一次性任务）
"""
import os
import time

import _base  # noqa: F401
import engine_search
import media_searcher
import registry_media
import input_loader
import ai_prober
import metrics
import storage
import jobs

try:
    import charts  # matplotlib 缺失时相关用例跳过
except Exception:
    charts = None


# ================ 一、百度通道 ================
class TestBaiduSessionAndPace:
    def test_session_stable_within_process(self):
        h1 = engine_search._baidu_headers()
        h2 = engine_search._baidu_headers()
        assert h1["User-Agent"] == h2["User-Agent"]
        assert h1["Cookie"] == h2["Cookie"]
        assert "BAIDUID=" in h1["Cookie"] and h1["Cookie"] != "BAIDUID=1"  # 不再假 cookie

    def test_pace_enforces_interval(self, monkeypatch):
        slept = []
        monkeypatch.setattr(engine_search.time, "sleep", lambda s: slept.append(s))
        engine_search._LAST_BAIDU_TS["t"] = time.time()  # 刚请求过
        engine_search._baidu_pace()
        assert any(s > 0 for s in slept)  # 必须补足最小间隔


class TestParseFailDetection:
    def setup_method(self):
        engine_search.CAPTCHA_COOLDOWN["until"] = 0.0
        engine_search.LAST_PARSE_FAILED = False

    def test_no_result_page_is_genuine_empty(self, monkeypatch):
        page = "<html><body>很抱歉，没有找到与您的查询相关的内容</body></html>"
        monkeypatch.setattr(engine_search, "http_get", lambda u, headers=None, timeout=25: (page, u))
        r = engine_search.baidu_search("q")
        assert r == []
        assert engine_search.LAST_PARSE_FAILED is False  # 真无结果 ≠ 解析失败

    def test_unknown_page_marks_parse_failed(self, monkeypatch):
        monkeypatch.setattr(engine_search, "http_get",
                            lambda u, headers=None, timeout=25: ("<html><div>未知结构</div></html>", u))
        r = engine_search.baidu_search("q")
        assert r == []
        assert engine_search.LAST_PARSE_FAILED is True  # 结构异常 → 调用方须标 error

    def test_site_check_raises_on_parse_fail(self, monkeypatch):
        monkeypatch.setattr(engine_search, "http_get",
                            lambda u, headers=None, timeout=25: ("<html><div>未知结构</div></html>", u))
        engine_search._LAST_BAIDU_TS["t"] = 0.0
        try:
            engine_search.baidu_site_check("q", ["x.com"], "")
            assert False, "应抛 RuntimeError"
        except RuntimeError as e:
            assert "SERP 解析失败" in str(e)

    def test_media_marks_error_on_parse_fail(self, monkeypatch):
        monkeypatch.setattr(engine_search, "http_get",
                            lambda u, headers=None, timeout=25: ("<html><div>未知结构</div></html>", u))
        monkeypatch.setattr(media_searcher, "site_search", lambda media, q, want=8: [])
        engine_search._LAST_BAIDU_TS["t"] = 0.0
        hit = media_searcher.check_media({"title": "t", "keywords": []},
                                         registry_media.get_media("xinhua"))
        assert hit["status"] == "error"
        assert "SERP 解析失败" in hit["note"]


class TestCooldownPersist:
    def test_set_and_load_roundtrip(self, tmp_path, monkeypatch):
        state = tmp_path / "baidu_state.json"
        monkeypatch.setattr(engine_search, "BAIDU_STATE_PATH", str(state))
        engine_search.CAPTCHA_COOLDOWN["until"] = 0.0
        engine_search.CAPTCHA_COOLDOWN["triggered_at"] = 0.0
        engine_search._set_cooldown(seconds=600)
        assert state.exists()
        # 模拟新进程：清内存后从盘上恢复
        engine_search.CAPTCHA_COOLDOWN["until"] = 0.0
        engine_search.CAPTCHA_COOLDOWN["triggered_at"] = 0.0
        engine_search._load_cooldown()
        assert engine_search.cooldown_status()["active"] is True
        assert engine_search.cooldown_status()["triggered_at"] > 0

    def test_expired_state_not_restored(self, tmp_path, monkeypatch):
        import common
        state = tmp_path / "old.json"
        common.write_json(str(state), {"captcha_until": time.time() - 10, "captcha_at": time.time() - 610})
        monkeypatch.setattr(engine_search, "BAIDU_STATE_PATH", str(state))
        engine_search.CAPTCHA_COOLDOWN["until"] = 0.0
        engine_search._load_cooldown()
        assert engine_search.cooldown_status()["active"] is False


class TestCaptchaNoteDistinction:
    """v1.5：熔断期内跳过 vs 本轮实际撞验证码，导出文案必须可区分。"""

    def test_cooldown_skip_note(self, monkeypatch):
        monkeypatch.setattr(media_searcher.engine_search, "baidu_site_check",
                            lambda q, domains, title="": (None, 0.1))
        monkeypatch.setattr(media_searcher, "site_search", lambda media, q, want=8: [])
        # 熔断在"很久以前"已触发 → 本轮是跳过，不是实际请求被拦
        monkeypatch.setattr(media_searcher.engine_search, "cooldown_status",
                            lambda: {"active": True, "until": time.time() + 500,
                                     "triggered_at": time.time() - 300})
        hit = media_searcher.check_media({"title": "t", "keywords": []},
                                         registry_media.get_media("xinhua"))
        assert hit["status"] == "error"
        assert "熔断期内跳过" in hit["note"] and "未实际检索" in hit["note"]
        assert "安全验证" in hit["note"]  # 兼容旧断言口径

    def test_fresh_captcha_note(self, monkeypatch):
        monkeypatch.setattr(media_searcher.engine_search, "baidu_site_check",
                            lambda q, domains, title="": (None, 0.1))
        monkeypatch.setattr(media_searcher, "site_search", lambda media, q, want=8: [])
        monkeypatch.setattr(media_searcher.engine_search, "cooldown_status",
                            lambda: {"active": True, "until": time.time() + 500,
                                     "triggered_at": time.time() + 0.01})  # 本轮内触发
        hit = media_searcher.check_media({"title": "t", "keywords": []},
                                         registry_media.get_media("xinhua"))
        assert hit["status"] == "error"
        assert "本轮实际请求被拦截" in hit["note"]


class TestKeywordFallback:
    """标题查询 0 条时用关键词补一查（召回增强）。"""

    def test_fallback_finds_hits(self, monkeypatch):
        calls = []

        def fake_search(q):
            calls.append(q)
            if "品牌词" in q:  # 关键词补查命中（返回条目标题与目标一致 → 判定 hit）
                return [{"title": "一篇查不到的超长标题", "url": "https://x.com/a"}]
            return []

        monkeypatch.setattr(media_searcher.engine_search, "baidu_search", fake_search)
        monkeypatch.setattr(media_searcher.engine_search, "resolve_baidu_link",
                            lambda u, timeout=12, headers=None: u)
        monkeypatch.setattr(media_searcher.engine_search, "polite_sleep", lambda a=1, b=2: None)
        monkeypatch.setattr(media_searcher, "site_search", lambda media, q, want=8: [])
        target = {"title": "一篇查不到的超长标题", "keywords": ["品牌词"]}
        hit = media_searcher.check_media(target, registry_media.get_media("thepaper"))
        assert len(calls) >= 2  # 标题查询 + 关键词补查
        assert any("品牌词" in c for c in calls)
        assert hit["status"] == "hit"

    def test_no_keywords_no_fallback(self, monkeypatch):
        calls = []

        def fake_search(q):
            calls.append(q)
            return []

        monkeypatch.setattr(media_searcher.engine_search, "baidu_search", fake_search)
        monkeypatch.setattr(media_searcher.engine_search, "polite_sleep", lambda a=1, b=2: None)
        monkeypatch.setattr(media_searcher, "site_search", lambda media, q, want=8: [])
        hit = media_searcher.check_media({"title": "t", "keywords": []},
                                         registry_media.get_media("thepaper"))
        assert len(calls) <= 2  # 只有域名轮次，无关键词补查
        assert hit["status"] == "miss"


class TestNumericAssistClassify:
    def test_shared_numbers_promotes_weak_variant(self):
        title = "工银中证1000指数增强基金净值增长率达45.67%"
        weak_variant = {"title": "工银中证1000指增基金净值增长率45.67%表现", "similarity": 0.45}
        strong, weak = media_searcher._classify([weak_variant], title)
        assert len(strong) == 1 and not weak  # 数字指纹一致 → 升强命中

    def test_no_shared_numbers_stays_weak(self):
        title = "工银中证1000指数增强基金净值增长率达45.67%"
        weak_variant = {"title": "另一只基金发布了完全不同的观点内容", "similarity": 0.45}
        strong, weak = media_searcher._classify([weak_variant], title)
        assert not strong and len(weak) == 1


class TestRequestBudget:
    def test_resolve_limit_default_3(self, monkeypatch):
        results = [{"title": f"结果{i}", "url": f"http://www.baidu.com/link?url={i}"} for i in range(8)]
        monkeypatch.setattr(engine_search, "baidu_search", lambda q: list(results))
        monkeypatch.setattr(engine_search, "resolve_baidu_link",
                            lambda u, timeout=12, headers=None: u)
        monkeypatch.setattr(engine_search, "polite_sleep", lambda a=1, b=2: None)
        hits, _ = engine_search.baidu_site_check("q", ["x.com"], "")
        assert len(hits) == 3  # 8→3：单域名解析上限收紧


# ================ 二、财经网补录 ================
class TestCaijingRegistry:
    def test_caijing_present(self):
        m = registry_media.get_media("caijing")
        assert m and m["name"] == "财经网"
        assert "caijing.com.cn" in m["domains"]

    def test_media_by_domain(self):
        assert registry_media.media_by_domain("www.caijing.com.cn")["name"] == "财经网"


# ================ 三、URL 指纹稳定 ID ================
class TestUrlFingerprint:
    def test_canonical_strips_tracking(self):
        a = input_loader.canonical_url("https://www.example.com/news/a.html?utm_source=x&spm=123")
        b = input_loader.canonical_url("http://m.example.com/news/a.html#anchor")
        assert a == b == "http://example.com/news/a.html"

    def test_different_paths_different_ids(self):
        assert input_loader.url_fingerprint_id("https://x.com/a") != \
            input_loader.url_fingerprint_id("https://x.com/b")

    def test_same_article_same_id_across_param_variants(self):
        u1 = "https://www.cs.com.cn/a.html?utm_medium=sina&from=timeline"
        u2 = "https://cs.com.cn/a.html"
        assert input_loader.url_fingerprint_id(u1) == input_loader.url_fingerprint_id(u2)

    def test_build_target_uses_fingerprint(self, monkeypatch):
        # 有 url 且显式给 content → 不触发网络抓取
        t = input_loader.build_target(url="https://www.cs.com.cn/a.html", content="正文" * 100,
                                      keywords="k", enrich=False)
        assert t["id"] == input_loader.url_fingerprint_id("https://www.cs.com.cn/a.html")
        t2 = input_loader.build_target(url="https://www.cs.com.cn/a.html?utm_source=wx",
                                       content="正文" * 100, keywords="k", enrich=False)
        assert t2["id"] == t["id"]  # 复跑同文章 → 同 ID → 历史串联


# ================ 四、引用溯源 ================
CIT_TARGET = {"url": "https://www.cs.com.cn/a.html", "title": "为中证1000插上增强的翅膀",
              "media": "中国证券报"}


class TestClassifyCitation:
    def test_direct_by_domain(self):
        links = [{"href": "https://www.cs.com.cn/a.html", "text": "原文链接"}]
        lv, href = ai_prober.classify_citation(links, "见原文", CIT_TARGET)
        assert lv == "direct" and href.endswith("a.html")

    def test_direct_by_anchor_title(self):
        links = [{"href": "https://other.site/x", "text": "为中证1000插上增强的翅膀"}]
        lv, _ = ai_prober.classify_citation(links, "相关阅读如下", CIT_TARGET)
        assert lv == "direct"

    def test_mention_by_media_report(self):
        lv, _ = ai_prober.classify_citation([], "据中国证券报报道，该基金表现稳健。", CIT_TARGET)
        assert lv == "mention"

    def test_paraphrase_default(self):
        lv, _ = ai_prober.classify_citation([], "该基金近期表现稳健，规模有所增长。", CIT_TARGET)
        assert lv == "paraphrase"

    def test_collect_links_bad_evaluate(self):
        class BadWB:
            def evaluate(self, code):
                raise IOError("no dom")

        assert ai_prober._collect_links(BadWB()) == []

    def test_collect_links_parses_json(self):
        class WB:
            def evaluate(self, code):
                return '[{"href":"https://a.com/x","text":"链接"}]'

        assert ai_prober._collect_links(WB()) == [{"href": "https://a.com/x", "text": "链接"}]


class TestCitationScoring:
    def _ai_channel(self, citation=""):
        return {"group": "ai", "channel_name": "Kimi", "region": "cn", "status": "partial",
                "citation": citation,
                "verdict": {"facts_hit": ["a"], "facts_missed": ["b"]}}

    def test_citation_bonus(self):
        base = metrics.geo_score_card([self._ai_channel()])[0]["score"]
        direct = metrics.geo_score_card([self._ai_channel("direct")])[0]["score"]
        mention = metrics.geo_score_card([self._ai_channel("mention")])[0]["score"]
        assert direct == base + 8 and mention == base + 3
        assert "溯源:直接引用" in metrics.geo_score_card([self._ai_channel("direct")])[0]["note"]

    def test_score_capped_at_100(self):
        ch = {"group": "ai", "channel_name": "X", "region": "cn", "status": "hit",
              "citation": "direct", "answer_excerpt": "test answer excerpt for depth scoring",
              "verdict": {"facts_hit": ["a", "b"], "facts_missed": []}}
        # v1.7: base(50) + facts(1.0)×25 + accuracy(1.0)×15 + depth(0.5)×10 + cite(8) = 98
        # With longer excerpt for higher depth score:
        ch_long = {"group": "ai", "channel_name": "X", "region": "cn", "status": "hit",
                   "citation": "direct", "answer_excerpt": "x" * 250,
                   "verdict": {"facts_hit": ["a", "b"], "facts_missed": []}}
        assert metrics.geo_score_card([ch_long])[0]["score"] == 100

    def test_geo_summary_citation_dist(self):
        hits = [self._ai_channel("direct"), self._ai_channel("mention"),
                self._ai_channel("paraphrase"),
                {"group": "ai", "channel_name": "E", "region": "cn", "status": "miss"}]
        geo = metrics.geo_summary(hits)
        assert geo["citation"] == {"direct": 1, "mention": 1, "paraphrase": 1}


# ================ 五、AI 断点续跑缓存 ================
class TestAiProbeCache:
    def test_save_load_roundtrip(self, tmp_path, monkeypatch):
        monkeypatch.setattr(ai_prober, "CACHE_DIR", str(tmp_path))
        hit = {"channel_id": "ai:kimi", "status": "hit", "citation": "direct"}
        ai_prober._save_cache("T123", "kimi", hit)
        got = ai_prober._load_cache("T123", "kimi")
        assert got == hit

    def test_ttl_expiry(self, tmp_path, monkeypatch):
        monkeypatch.setattr(ai_prober, "CACHE_DIR", str(tmp_path))
        ai_prober._save_cache("T123", "kimi", {"channel_id": "ai:kimi", "status": "hit"})
        # 把缓存时间改到 13 小时前（默认 TTL 12h）
        p = ai_prober._cache_path("T123", "kimi")
        import common
        d = common.read_json(p)
        d["cached_at"] = time.time() - 13 * 3600
        common.write_json(p, d)
        assert ai_prober._load_cache("T123", "kimi") is None

    def test_error_not_cached(self, tmp_path, monkeypatch):
        monkeypatch.setattr(ai_prober, "CACHE_DIR", str(tmp_path))
        ai_prober._save_cache("T123", "kimi", {"channel_id": "ai:kimi", "status": "error"})
        assert ai_prober._load_cache("T123", "kimi") is None

    def test_probe_all_reuses_cache(self, tmp_path, monkeypatch):
        monkeypatch.setattr(ai_prober, "CACHE_DIR", str(tmp_path))
        probed = []

        def fake_probe(wb, target, p, ask_knowledge=True, log=print):
            probed.append(p["id"])
            return {"channel_id": "ai:" + p["id"], "status": "miss"}

        monkeypatch.setattr(ai_prober, "probe_platform", fake_probe)
        monkeypatch.setattr(ai_prober.time, "sleep", lambda s: None)
        target = {"id": "T123", "title": "t"}
        ai_prober.probe_all(object(), target, platform_ids=["kimi"], use_cache=True,
                            log=lambda m: None)
        assert probed == ["kimi"]
        probed.clear()
        ai_prober.probe_all(object(), target, platform_ids=["kimi"], use_cache=True,
                            log=lambda m: None)
        assert probed == []  # 第二轮命中缓存，未重测
        probed.clear()
        ai_prober.probe_all(object(), target, platform_ids=["kimi"], use_cache=False,
                            log=lambda m: None)
        assert probed == ["kimi"]  # 关缓存强制重测


# ================ 六、衰减观测 ================
class TestGeoHistory:
    def _mk_runs(self, db):
        for i, (plats, cov) in enumerate([
                ({"ai:kimi": ("Kimi", "hit"), "ai:doubao": ("豆包", "hit")}, 0.5),
                ({"ai:kimi": ("Kimi", "partial"), "ai:doubao": ("豆包", "miss")}, 0.4)], 1):
            run_data = {"run_id": f"R{i}", "target": {"id": "T9", "title": "t", "url": "",
                                                      "media": "", "date": "", "keywords": []},
                        "channels": [{"channel_id": cid, "channel_name": name, "group": "ai",
                                      "status": st, "items": [], "note": ""} for cid, (name, st) in plats.items()],
                        "metrics": {}}
            storage.save_run(run_data, db_path=db)

    def test_matrix(self, tmp_path):
        db = str(tmp_path / "m.db")
        self._mk_runs(db)
        gh = storage.geo_history("T9", db_path=db)
        assert len(gh) == 2
        assert gh[0]["platforms"]["Kimi"] == "hit"
        assert gh[1]["platforms"]["Kimi"] == "partial"
        assert gh[1]["platforms"]["豆包"] == "miss"

    def test_decay_chart(self, tmp_path):
        matplotlib = __import__("pytest").importorskip("matplotlib")
        import charts
        db = str(tmp_path / "m.db")
        self._mk_runs(db)
        gh = storage.geo_history("T9", db_path=db)
        out = tmp_path / "geo_decay.png"
        p = charts.geo_decay_chart(gh, str(out))
        assert p and out.exists()

    def test_decay_chart_needs_two_rounds(self, tmp_path):
        __import__("pytest").importorskip("matplotlib")
        p = tmp_path / "none.png"
        assert charts.geo_decay_chart([{"date": "d", "platforms": {"Kimi": "hit"}}], str(p)) is None
        assert not p.exists()


# ================ 七、D+N 衰减复测计划 ================
class TestDecayPlan:
    def test_add_decay_plan(self, tmp_path, monkeypatch):
        monkeypatch.setenv("PR_GEO_JOBS", str(tmp_path / "jobs.json"))
        from datetime import datetime
        created = jobs.add_decay_plan("某稿", {"url": "https://x.com/a"}, base_date=datetime(2026, 8, 31, 8))
        assert [j["name"] for j in created] == ["某稿_D1", "某稿_D7", "某稿_D30"]
        d1 = created[0]
        assert d1["once"] is True and d1["enabled"] is True
        assert d1["cron"] == "0 9 1 9 *"  # 2026-09-01 09:00
        d30 = created[2]
        assert d30["cron"] == "0 9 30 9 *"  # 2026-09-30

    def test_custom_days_and_time(self, tmp_path, monkeypatch):
        monkeypatch.setenv("PR_GEO_JOBS", str(tmp_path / "jobs.json"))
        from datetime import datetime
        created = jobs.add_decay_plan("p", {"title": "t"}, days=(3,), at="14:30",
                                      base_date=datetime(2026, 8, 31, 8))
        assert len(created) == 1 and created[0]["cron"] == "30 14 3 9 *"

    def test_add_job_once_field(self, tmp_path, monkeypatch):
        monkeypatch.setenv("PR_GEO_JOBS", str(tmp_path / "jobs.json"))
        j = jobs.add_job("oncejob", "0 9 * * *", {"title": "t"}, once=True)
        assert j["once"] is True
        j2 = jobs.add_job("normal", "0 9 * * *", {"title": "t"})
        assert j2["once"] is False

class TestSocialCooldownNote:
    """v1.5：自媒体层与媒体层同一口径——熔断跳过与实际撞验证码文案可区分。"""

    def test_cooldown_skip_note(self, monkeypatch):
        import social_searcher
        plat = {"id": "douyin", "name": "抖音", "domains": ["douyin.com"]}
        monkeypatch.setattr(social_searcher.engine_search, "baidu_site_check",
                            lambda q, domains, title="": (None, 0.1))
        monkeypatch.setattr(social_searcher.engine_search, "cooldown_status",
                            lambda: {"active": True, "until": time.time() + 500,
                                     "triggered_at": time.time() - 300})
        items, note = social_searcher._baidu_site_items(plat, "q", "t")
        assert items is None
        assert "熔断期内跳过" in note and "安全验证" in note
