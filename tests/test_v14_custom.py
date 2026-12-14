# -*- coding: utf-8 -*-
"""test_v14_custom.py — v1.4 用户可维护渠道名单 + 定时任务库测试。全部离线。

隔离策略：PR_GEO_USER_CHANNELS / PR_GEO_JOBS 环境变量指向临时文件，绝不触碰真实配置。
"""
import os

import pytest

import _base  # noqa: F401

import user_channels
import jobs as jobs_mod
import registry_media
import registry_social
import registry_ai


@pytest.fixture
def custom_env(tmp_path, monkeypatch):
    monkeypatch.setenv("PR_GEO_USER_CHANNELS", str(tmp_path / "user_channels.json"))
    monkeypatch.setenv("PR_GEO_JOBS", str(tmp_path / "monitor_jobs.json"))
    yield tmp_path


# ================ 一、默认行为零变化（无配置文件） ================
class TestDefaultParity:
    def test_effective_equals_builtin(self, custom_env):
        assert len(user_channels.effective_media()) == len(registry_media.ALL_MEDIA)
        assert len(user_channels.effective_tier1()) == len(registry_media.TIER1_NATIONAL)
        assert len(user_channels.effective_tier2()) == len(registry_media.TIER2_FINANCE)
        assert len(user_channels.effective_tier3()) == len(registry_media.TIER3_REGIONAL)
        assert len(user_channels.effective_core()) == len(registry_media.CORE_MEDIA)
        assert len(user_channels.effective_social()) == len(registry_social.SOCIAL_PLATFORMS)
        assert len(user_channels.effective_ai()) == len(registry_ai.AI_PLATFORMS)

    def test_registry_accessors_unchanged(self, custom_env):
        assert registry_media.get_media("xinhua")["name"] == "新华网"
        assert registry_media.get_media("nope") is None
        assert registry_social.get_platform("weibo")["method"] == "weibo_api"
        assert registry_ai.get_platform("doubao")["name"] == "豆包"

    def test_regional_pool_unchanged(self, custom_env):
        assert len(registry_media.regional_pool("all")) == len(registry_media.TIER3_REGIONAL)
        bj = registry_media.regional_pool(["北京"])
        assert bj and all("北京" in m["region"] for m in bj)

    def test_corrupt_config_degrades_to_default(self, custom_env, tmp_path):
        os.environ["PR_GEO_USER_CHANNELS"] = str(tmp_path / "user_channels.json")
        with open(user_channels.config_path(), "w", encoding="utf-8") as f:
            f.write("{损坏的 JSON")
        assert len(user_channels.effective_media()) == len(registry_media.ALL_MEDIA)


# ================ 二、自定义新闻媒体 ================
class TestCustomMedia:
    def test_add_and_effective(self, custom_env):
        user_channels.add("media", {"id": "mypaper", "name": "某某财经报",
                                    "domains": "mypaper.cn,m.mypaper.cn", "group": "tier2"})
        ids = [m["id"] for m in user_channels.effective_tier2()]
        assert "mypaper" in ids
        assert len(user_channels.effective_tier2()) == len(registry_media.TIER2_FINANCE) + 1
        entry = registry_media.get_media("mypaper")
        assert entry and entry["name"] == "某某财经报" and entry.get("custom")

    def test_group_of_respects_explicit(self, custom_env):
        e = user_channels.add("media", {"id": "myt1", "name": "某某权威", "domains": ["myt1.cn"],
                                        "group": "tier1"})
        assert registry_media.group_of(e) == "tier1"
        assert e in user_channels.effective_tier1()

    def test_tier3_requires_region(self, custom_env):
        with pytest.raises(ValueError):
            user_channels.add("media", {"id": "reg1", "name": "某某地方报",
                                        "domains": ["reg1.cn"], "group": "tier3"})
        user_channels.add("media", {"id": "reg1", "name": "某某地方报",
                                    "domains": ["reg1.cn"], "group": "tier3", "region": "安徽"})
        assert any(m["id"] == "reg1" for m in registry_media.regional_pool(["安徽"]))
        assert not any(m["id"] == "reg1" for m in registry_media.regional_pool(["北京"]))
        assert any(m["id"] == "reg1" for m in registry_media.regional_pool("all"))

    def test_media_by_domain_includes_custom(self, custom_env):
        user_channels.add("media", {"id": "mypaper", "name": "某某财经报",
                                    "domains": ["mypaper.cn"], "group": "tier2"})
        assert registry_media.media_by_domain("www.mypaper.cn")["id"] == "mypaper"

    def test_site_search_needs_placeholder(self, custom_env):
        with pytest.raises(ValueError):
            user_channels.add("media", {"id": "ss1", "name": "A报", "domains": ["a.cn"],
                                        "site_search": "https://a.cn/search"})

    def test_validation_errors(self, custom_env):
        with pytest.raises(ValueError):  # 无名称
            user_channels.add("media", {"id": "x1", "domains": ["x.cn"]})
        with pytest.raises(ValueError):  # 非法 id
            user_channels.add("media", {"id": "Bad-ID!", "name": "X", "domains": ["x.cn"]})
        with pytest.raises(ValueError):  # 与内置撞 id
            user_channels.add("media", {"id": "cs", "name": "X", "domains": ["x.cn"]})
        with pytest.raises(ValueError):  # 无域名又无 note
            user_channels.add("media", {"id": "x2", "name": "X"})
        with pytest.raises(ValueError):  # 未知层
            user_channels.add("nope", {"id": "x3", "name": "X"})


# ================ 三、停用/启用/移除 ================
class TestEnableDisable:
    def test_disable_builtin(self, custom_env):
        user_channels.set_enabled("media", "cs", enabled=False)
        assert registry_media.get_media("cs") is None
        ids = [m["id"] for m in user_channels.effective_media()]
        assert "cs" not in ids and "xinhua" in ids
        user_channels.set_enabled("media", "cs", enabled=True)
        assert registry_media.get_media("cs") is not None

    def test_remove_builtin_disables(self, custom_env):
        assert user_channels.remove("media", "kimi" if False else "stcn") == "disabled"
        assert registry_media.get_media("stcn") is None

    def test_remove_custom_deletes(self, custom_env):
        user_channels.add("social", {"id": "myapp", "name": "某某APP",
                                     "domains": ["myapp.com"], "method": "baidu_site"})
        assert user_channels.remove("social", "myapp") == "removed"
        assert registry_social.get_platform("myapp") is None

    def test_remove_unknown_raises(self, custom_env):
        with pytest.raises(KeyError):
            user_channels.remove("media", "ghost")

    def test_reset(self, custom_env):
        user_channels.add("media", {"id": "m1", "name": "X报", "domains": ["x.cn"]})
        user_channels.set_enabled("ai", "kimi", enabled=False)
        assert user_channels.reset() is True
        assert len(user_channels.effective_media()) == len(registry_media.ALL_MEDIA)
        assert registry_ai.get_platform("kimi") is not None
        assert user_channels.reset() is False  # 再清一次：无文件


# ================ 四、自定义自媒体平台 ================
class TestCustomSocial:
    def test_add_social(self, custom_env):
        e = user_channels.add("social", {"id": "myapp", "name": "某某APP",
                                         "domains": "myapp.com", "method": "baidu_site",
                                         "fallback": "baidu_site"})
        assert registry_social.get_platform("myapp")["method"] == "baidu_site"
        assert len(user_channels.effective_social()) == len(registry_social.SOCIAL_PLATFORMS) + 1
        assert e.get("custom")

    def test_method_whitelist(self, custom_env):
        with pytest.raises(ValueError):
            user_channels.add("social", {"id": "s1", "name": "X", "domains": ["x.com"],
                                         "method": "weibo_api"})  # API 通道为内置专属
        with pytest.raises(ValueError):
            user_channels.add("social", {"id": "s2", "name": "X", "domains": ["x.com"],
                                         "method": "baidu_site", "fallback": "weibo_api"})

    def test_none_method_allows_no_domains(self, custom_env):
        user_channels.add("social", {"id": "s3", "name": "某封闭APP",
                                     "method": "none",
                                     "note": "无公开通道，建议 APP 内人工复核"})
        p = registry_social.get_platform("s3")
        assert p["method"] == "none" and p["domains"] == []

    def test_baidu_site_needs_domains(self, custom_env):
        with pytest.raises(ValueError):
            user_channels.add("social", {"id": "s4", "name": "X", "method": "baidu_site"})

    def test_check_all_social_includes_custom(self, custom_env, monkeypatch):
        import social_searcher
        user_channels.add("social", {"id": "myapp", "name": "某某APP",
                                     "domains": ["myapp.com"], "method": "baidu_site"})
        seen = []

        def fake_check(target, platform, **kw):
            seen.append(platform["id"])
            return {"channel_id": "social:" + platform["id"], "status": "miss", "items": []}

        monkeypatch.setattr(social_searcher, "check_social", fake_check)
        monkeypatch.setattr(social_searcher, "polite_sleep", lambda a, b: None)
        social_searcher.check_all_social({"title": "t", "keywords": []})
        assert "myapp" in seen and "weibo" in seen

    def test_wb_insite_custom_without_config_degrades(self, custom_env, monkeypatch):
        import social_searcher
        user_channels.add("social", {"id": "mysite", "name": "某某站",
                                     "domains": ["mysite.com"], "method": "wb_insite"})
        monkeypatch.setattr(social_searcher, "_baidu_site_items",
                            lambda p, q, t: ([{"title": "某某站结果", "url": "https://mysite.com/a",
                                               "similarity": 0.9}], "site: 检索 1 条"))
        hit = social_searcher.check_social({"title": "某某站结果", "keywords": []},
                                           registry_social.get_platform("mysite"),
                                           wb=object(), social_mode="auto")
        # 无 INSITE_CONFIGS 配置 → insite_search 返回 None → 降级百度侧写
        assert hit["status"] == "hit"
        assert "百度侧写" in hit["search_mode"]


# ================ 五、自定义 AI 平台 ================
class TestCustomAi:
    def test_add_ai_defaults(self, custom_env):
        e = user_channels.add("ai", {"id": "myai", "name": "某某AI",
                                     "entry": "https://ai.example.com"})
        assert e["input_mode"] == "textarea" and e["input_selector"] == "textarea"
        assert e["send_mode"] == "enter" and e["region"] == "cn"
        assert registry_ai.get_platform("myai")["entry"] == "https://ai.example.com"
        assert len(user_channels.effective_ai()) == len(registry_ai.AI_PLATFORMS) + 1

    def test_ai_validation(self, custom_env):
        with pytest.raises(ValueError):
            user_channels.add("ai", {"id": "a1", "name": "X", "entry": "http://not-https.com"})
        with pytest.raises(ValueError):
            user_channels.add("ai", {"id": "a2", "name": "X",
                                     "entry": "https://x.com", "region": "mars"})

    def test_probe_all_pool_includes_custom(self, custom_env, monkeypatch):
        import ai_prober
        user_channels.add("ai", {"id": "myai", "name": "某某AI",
                                 "entry": "https://ai.example.com"})
        user_channels.set_enabled("ai", "gemini", enabled=False)
        probed = []

        def fake_probe(wb, target, p, ask_knowledge=True, log=print):
            probed.append(p["id"])
            return {"channel_id": "ai:" + p["id"], "status": "miss"}

        monkeypatch.setattr(ai_prober, "probe_platform", fake_probe)
        monkeypatch.setattr(ai_prober.time, "sleep", lambda s: None)
        ai_prober.probe_all(object(), {"title": "t"})
        assert "myai" in probed and "gemini" not in probed
        probed.clear()
        ai_prober.probe_all(object(), {"title": "t"}, platform_ids=["myai", "kimi"])
        assert set(probed) == {"myai", "kimi"}

    def test_check_all_media_pool_includes_custom(self, custom_env, monkeypatch):
        import media_searcher
        user_channels.add("media", {"id": "m2", "name": "X报", "domains": ["x.cn"],
                                    "group": "tier2"})
        seen = []
        monkeypatch.setattr(media_searcher, "check_media",
                            lambda t, m, **kw: seen.append(m["id"]))
        monkeypatch.setattr(media_searcher, "polite_sleep", lambda a, b: None)
        media_searcher.check_all_media({"title": "t"}, tier="tier2")
        assert "m2" in seen and "cs" in seen


# ================ 六、定时任务库：友好表达式 ================
class TestToCron:
    def test_passthrough_valid(self):
        assert jobs_mod.to_cron("0 9 * * *") == "0 9 * * *"
        assert jobs_mod.to_cron("*/30 * * * *") == "*/30 * * * *"
        assert jobs_mod.to_cron("0 9 * * 1-5") == "0 9 * * 1-5"

    def test_friendly_minutes(self):
        assert jobs_mod.to_cron("每30分钟") == "*/30 * * * *"
        assert jobs_mod.to_cron("每 5 分钟") == "*/5 * * * *"
        assert jobs_mod.to_cron("every 10m") == "*/10 * * * *"

    def test_friendly_hours(self):
        assert jobs_mod.to_cron("每2小时") == "0 */2 * * *"
        assert jobs_mod.to_cron("每 12 个小时") == "0 */12 * * *"

    def test_friendly_daily(self):
        assert jobs_mod.to_cron("每天9点") == "0 9 * * *"
        assert jobs_mod.to_cron("每天09:30") == "30 9 * * *"
        assert jobs_mod.to_cron("每天 18点05分") == "5 18 * * *"

    def test_friendly_weekdays(self):
        assert jobs_mod.to_cron("工作日9点") == "0 9 * * 1-5"

    def test_invalid(self):
        for bad in ("", "每周一", "每60分钟", "每25小时", "每天25点", "随便写写"):
            with pytest.raises(ValueError):
                jobs_mod.to_cron(bad)


# ================ 七、定时任务库：CRUD 与巡检 ================
class TestJobs:
    def test_add_list_remove(self, custom_env):
        job = jobs_mod.add_job("每日复测", "每天9点", {"target_id": "T1"},
                               {"skip_ai": True})
        assert job["cron"] == "0 9 * * *"
        assert jobs_mod.get_job("每日复测") is not None
        assert len(jobs_mod.load_jobs()) == 1
        jobs_mod.remove_job("每日复测")
        assert jobs_mod.get_job("每日复测") is None

    def test_add_validation(self, custom_env):
        jobs_mod.add_job("j1", "0 9 * * *", {"url": "https://a.com"})
        with pytest.raises(ValueError):  # 重名
            jobs_mod.add_job("j1", "0 9 * * *", {"url": "https://b.com"})
        with pytest.raises(ValueError):  # 空名
            jobs_mod.add_job("", "0 9 * * *", {"url": "https://b.com"})
        with pytest.raises(ValueError):  # 非法表达式
            jobs_mod.add_job("j2", "每周一", {"url": "https://b.com"})
        with pytest.raises(KeyError):
            jobs_mod.remove_job("ghost")

    def test_enable_disable(self, custom_env):
        jobs_mod.add_job("j1", "每天9点", {"url": "https://a.com"})
        jobs_mod.set_job_enabled("j1", False)
        assert jobs_mod.get_job("j1")["enabled"] is False
        jobs_mod.set_job_enabled("j1", True)
        assert jobs_mod.get_job("j1")["enabled"] is True

    def test_watch_fires_due_job(self, custom_env, monkeypatch):
        import sys
        import types
        from datetime import datetime, timedelta
        monkeypatch.setitem(sys.modules, "croniter", types.ModuleType("croniter"))
        monkeypatch.setattr(jobs_mod, "_write_watch_health", lambda js: None)
        jobs_mod.add_job("due", "*/5 * * * *", {"url": "https://a.com"})
        ran = []

        # 强制 next_run 已到期
        def fake_next(cron, now=None):
            return datetime.now() - timedelta(minutes=1)
        monkeypatch.setattr(jobs_mod, "_next_fire", fake_next)
        jobs_mod.run_watch(lambda job: ran.append(job["name"]),
                           check_seconds=0, max_cycles=1, log=lambda m: None)
        assert ran == ["due"]
        j = jobs_mod.get_job("due")
        assert j["last_status"] == "ok" and j["last_run"]

    def test_watch_skips_disabled_and_records_error(self, custom_env, monkeypatch):
        import sys
        import types
        from datetime import datetime, timedelta
        monkeypatch.setitem(sys.modules, "croniter", types.ModuleType("croniter"))
        monkeypatch.setattr(jobs_mod, "_write_watch_health", lambda js: None)
        jobs_mod.add_job("off", "*/5 * * * *", {"url": "https://a.com"}, enabled=False)
        jobs_mod.add_job("boom", "*/5 * * * *", {"url": "https://b.com"})
        monkeypatch.setattr(jobs_mod, "_next_fire",
                            lambda c, now=None: datetime.now() - timedelta(minutes=1))

        def bad_runner(job):
            raise RuntimeError("采集失败")

        ran = []
        jobs_mod.run_watch(lambda job: (ran.append(job["name"]), bad_runner(job)),
                           check_seconds=0, max_cycles=1, log=lambda m: None)
        assert ran == ["boom"]
        assert jobs_mod.get_job("off")["last_status"] == ""
        assert jobs_mod.get_job("boom")["last_status"].startswith("error")

    def test_watch_requires_croniter(self, custom_env, monkeypatch):
        import builtins
        import sys
        monkeypatch.delitem(sys.modules, "croniter", raising=False)
        real_import = builtins.__import__

        def fake_import(name, *a, **kw):
            if name == "croniter":
                raise ImportError("mocked")
            return real_import(name, *a, **kw)

        monkeypatch.setattr(builtins, "__import__", fake_import)
        with pytest.raises(RuntimeError):
            jobs_mod.run_watch(lambda job: None)
