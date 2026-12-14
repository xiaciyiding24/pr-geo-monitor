# -*- coding: utf-8 -*-
"""test_sentiment_metrics.py — 情感分析与指标汇总测试。全部离线。"""
import _base  # noqa: F401
import sentiment
import metrics


class TestAnalyze:
    def test_positive(self):
        r = sentiment.analyze("该基金业绩亮眼，规模显著增长，荣获五星评级")
        assert r["label"] == "positive"
        assert r["score"] > 0

    def test_negative(self):
        r = sentiment.analyze("公司因违规被处罚，产品业绩大幅下滑，遭到投资者投诉")
        assert r["label"] == "negative"
        assert r["score"] < 0

    def test_neutral(self):
        r = sentiment.analyze("今天发布了一份关于市场情况的报告")
        assert r["label"] == "neutral"

    def test_negation_flips(self):
        r = sentiment.analyze("业绩并未增长，也未获认可")
        assert r["label"] == "negative"

    def test_empty(self):
        r = sentiment.analyze("")
        assert r["label"] == "neutral" and r["score"] == 0.0

    def test_alarm_on_hard_words(self):
        assert sentiment.analyze("公司被立案调查")["alarm"] is True

    def test_alarm_two_neg_words(self):
        assert sentiment.analyze("业绩下滑且口碑恶化")["alarm"] is True

    def test_no_alarm_positive(self):
        assert sentiment.analyze("业绩亮眼荣获大奖")["alarm"] is False

    def test_degree_up_amplifies(self):
        r1 = sentiment.analyze("业绩增长")
        r2 = sentiment.analyze("业绩显著增长")
        assert r2["score"] >= r1["score"]

    def test_keywords_recorded(self):
        r = sentiment.analyze("业绩增长且获得认可")
        assert r["keywords"]


class TestEnrichChannelItems:
    def test_items_get_sentiment(self):
        chs = [{"group": "tier1", "items": [{"title": "业绩亮眼增长"},
                                            {"title": "违规处罚下滑"}]}]
        sentiment.enrich_channel_items(chs)
        assert chs[0]["items"][0]["sentiment"]["label"] == "positive"
        assert chs[0]["items"][1]["sentiment"]["label"] == "negative"


class TestOverall:
    def test_distribution_and_alarms(self):
        chs = [{"group": "tier1", "items": [
            {"title": "增长亮眼", "sentiment": sentiment.analyze("增长亮眼")},
            {"title": "平稳发布", "sentiment": sentiment.analyze("平稳发布")},
            {"title": "立案调查", "sentiment": sentiment.analyze("立案调查"),
             "url": "https://x.com/a"}]}]
        o = sentiment.overall(chs)
        assert o["distribution"] == {"positive": 1, "neutral": 1, "negative": 1}
        assert len(o["alarms"]) == 1
        assert o["alarms"][0]["url"] == "https://x.com/a"


def _sample_channels():
    return [
        {"channel_id": "baidu", "channel_name": "百度", "group": "search", "status": "hit",
         "items": [{"title": "a", "url": "u1"}, {"title": "b", "url": "u2"}], "note": ""},
        {"channel_id": "bing", "channel_name": "必应", "group": "search", "status": "skipped",
         "items": [], "note": "webbridge 未启用"},
        {"channel_id": "media:xinhua", "channel_name": "新华网", "group": "tier1", "status": "hit",
         "items": [{"title": "c", "url": "u3"}], "note": ""},
        {"channel_id": "media:cs", "channel_name": "中国证券报", "group": "tier2", "status": "miss",
         "items": [], "note": ""},
        {"channel_id": "social:weibo", "channel_name": "微博", "group": "social", "status": "partial",
         "items": [{"title": "d", "url": "u4", "read_data": {"platform": "微博", "reads": 999}}], "note": ""},
        {"channel_id": "ai:kimi", "channel_name": "Kimi", "group": "ai", "region": "cn",
         "status": "hit", "items": [], "note": "", "verdict": {"facts_hit": ["f1"], "facts_missed": []}},
        {"channel_id": "ai:tongyi", "channel_name": "通义千问", "group": "ai", "region": "cn",
         "status": "error", "items": [], "note": "受限"},
        {"channel_id": "ai:chatgpt", "channel_name": "ChatGPT", "group": "ai", "region": "intl",
         "status": "skipped", "items": [], "note": "不可达"},
    ]


class TestGroupStats:
    def test_groups(self):
        g = metrics.group_stats(_sample_channels())
        assert g["search"]["total"] == 2 and g["search"]["hit"] == 1 and g["search"]["skipped"] == 1
        assert g["search"]["effective"] == 1
        assert g["search"]["rate"] == 1.0
        assert g["tier2"]["rate"] == 0.0
        assert g["ai"]["label"] == "AI平台(GEO)"


class TestGeoSummary:
    def test_cn_intl_split(self):
        geo = metrics.geo_summary(_sample_channels())
        assert geo["cn"]["total"] == 2
        assert geo["cn"]["hit"] == 1 and geo["cn"]["error"] == 1
        assert geo["cn"]["hit_rate"] == 1.0
        assert geo["intl"]["skipped"] == 1
        assert "Kimi" in [b["name"] for b in geo["best"]]
        assert "通义千问" in geo["gaps"]


class TestSpread:
    def test_mentions_and_reads(self):
        s = metrics.spread_summary(_sample_channels())
        assert s["total_mentions"] == 4
        assert s["reads_top"][0]["reads"] == 999


class TestHealth:
    def test_issues_listed(self):
        h = metrics.channel_health(_sample_channels())
        names = {i["channel"] for i in h}
        assert names == {"必应", "通义千问", "ChatGPT"}


class TestMatrix:
    def test_rows(self):
        rows = metrics.coverage_matrix(_sample_channels())
        assert len(rows) == 8
        assert rows[0][0] == "百度"
        assert rows[0][2] == "命中"


class TestAggregate:
    def test_full(self):
        m = metrics.aggregate(_sample_channels())
        for key in ("groups", "geo", "spread", "health", "sentiment", "matrix"):
            assert key in m
