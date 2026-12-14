# -*- coding: utf-8 -*-
"""test_registries.py — 三大渠道注册表完整性测试。全部离线。"""
import _base  # noqa: F401
import registry_media
import registry_social
import registry_ai


class TestMediaRegistry:
    def test_tier1_count(self):
        assert len(registry_media.TIER1_NATIONAL) == 15

    def test_tier2_count(self):
        # v1.5：财经网补录 21 → 22；v1.6：财经媒体名单补全 30 家，22 → 52
        assert len(registry_media.TIER2_FINANCE) == 52

    def test_core_and_all(self):
        # v1.3 口径 36 家；v1.5 财经网补录后 37；v1.6 补全 30 家后 CORE=67；ALL_MEDIA 含地区层 27 家
        assert len(registry_media.CORE_MEDIA) == 67
        assert len(registry_media.ALL_MEDIA) == 67 + len(registry_media.TIER3_REGIONAL)

    def test_required_media_present(self):
        names = " ".join(m["name"] for m in registry_media.ALL_MEDIA)
        for expect in ("新华网", "人民网", "央视网", "新京报", "羊城晚报", "上海证券报",
                       "中国基金报", "中国证券报", "21世纪经济报道", "每日经济新闻", "财联社", "财经网",
                       "华尔街见闻", "和讯网", "经济参考报", "36氪", "FT中文网", "蓝鲸财经"):
            assert expect in names, f"缺少媒体 {expect}"

    def test_unique_ids(self):
        ids = [m["id"] for m in registry_media.ALL_MEDIA]
        assert len(ids) == len(set(ids))

    def test_every_media_has_domains_or_note(self):
        for m in registry_media.ALL_MEDIA:
            assert m.get("domains") is not None
            if not m["domains"]:  # Wind 无公开网页，必须有说明
                assert m.get("note")

    def test_get_media(self):
        assert registry_media.get_media("xinhua")["name"] == "新华网"
        assert registry_media.get_media("nope") is None

    def test_media_by_domain(self):
        m = registry_media.media_by_domain("www.cs.com.cn")
        assert m and m["name"] == "中国证券报"
        assert registry_media.media_by_domain("m.21jingji.com")["name"] == "21世纪经济报道"
        assert registry_media.media_by_domain("unknown.example.com") is None

    def test_site_search_template_placeholder(self):
        for m in registry_media.ALL_MEDIA:
            if m.get("site_search"):
                assert "{q}" in m["site_search"], m["name"]


class TestSocialRegistry:
    def test_count_10(self):
        assert len(registry_social.SOCIAL_PLATFORMS) == 10

    def test_required_platforms(self):
        ids = {p["id"] for p in registry_social.SOCIAL_PLATFORMS}
        for expect in ("wechat_mp", "weibo", "douyin", "xiaohongshu", "kuaishou",
                       "bilibili", "zhihu", "toutiao", "baijiahao", "channels"):
            assert expect in ids

    def test_channels_is_none_method(self):
        p = registry_social.get_platform("channels")
        assert p["method"] == "none" and not p["domains"]

    def test_wechat_has_fallback(self):
        p = registry_social.get_platform("wechat_mp")
        assert p["fallback"] == "baidu_site"

    def test_get_platform(self):
        assert registry_social.get_platform("weibo")["method"] == "weibo_api"
        assert registry_social.get_platform("xxx") is None


class TestAiRegistry:
    def test_count_16(self):
        # v1.7: 13 -> 16 platforms (added coze, baichuan, wanwu)
        assert len(registry_ai.AI_PLATFORMS) == 16

    def test_cn_12_intl_4(self):
        # v1.7: CN 9 -> 12, INTL 4 (unchanged)
        assert len(registry_ai.CN_PLATFORMS) == 12
        assert len(registry_ai.INTL_PLATFORMS) == 4

    def test_required_platforms(self):
        ids = {p["id"] for p in registry_ai.AI_PLATFORMS}
        for expect in ("kimi", "doubao", "deepseek", "yuanbao", "chatglm", "wenxin",
                       "tongyi", "nano", "xinghuo", "coze", "baichuan", "wanwu",
                       "chatgpt", "perplexity", "gemini", "copilot"):
            assert expect in ids

    def test_entry_https(self):
        for p in registry_ai.AI_PLATFORMS:
            assert p["entry"].startswith("https://")

    def test_stability_limited_flagged(self):
        for p in registry_ai.AI_PLATFORMS:
            if p["stability"] == "limited":
                assert p.get("notes")  # 受限平台必须有说明

    def test_send_mode_valid(self):
        for p in registry_ai.AI_PLATFORMS:
            assert p["send_mode"] in ("enter", "button", "enter_then_button")

    def test_get_platform(self):
        assert registry_ai.get_platform("doubao")["name"] == "豆包"
        assert registry_ai.get_platform("none") is None

    def test_intl_skip_semantics(self):
        for p in registry_ai.INTL_PLATFORMS:
            assert p["region"] == "intl"
