# -*- coding: utf-8 -*-
"""test_fingerprint.py — 指纹提取与探测题生成测试。全部离线。"""
import _base  # noqa: F401
import fingerprint


SAMPLE = """工银美丽城镇股票基金聚焦地产产业链。该基金不直接投资房地产开发企业，
而是聚焦建材、轻工、家电、机械、建筑等细分领域的优质龙头机遇。2026年一季报显示，
工银美丽城镇股票A过去一年净值增长率达26.25%，显著领先于同期业绩比较基准收益率的12.11%。
截至2026年3月底，该基金规模达到35.6亿元，持有人户数突破12万户。
该团队构建了一套以挖掘预期差为核心的投资框架，市场的线性外推思维容易在行业景气度的极端位置
形成认知偏差，而超额收益正来源于发现基本面与市场普遍认知之间的差值。晨星数据显示近十年回报居同类前1/5。
免责声明：市场有风险，投资须谨慎。过往业绩不代表未来表现。"""


class TestKeyFacts:
    def test_extracts_number_sentences(self):
        facts = fingerprint.extract_key_facts(SAMPLE)
        assert len(facts) >= 2
        joined = "；".join(facts)
        assert "26.25" in joined

    def test_prefers_percent(self):
        facts = fingerprint.extract_key_facts(SAMPLE)
        assert any("%）" not in f and ("26.25" in f or "12.11" in f) for f in facts)

    def test_topn_limit(self):
        assert len(fingerprint.extract_key_facts(SAMPLE, topn=3)) <= 3

    def test_empty(self):
        assert fingerprint.extract_key_facts("") == []

    def test_no_numbers_no_facts(self):
        assert fingerprint.extract_key_facts("今天天气很好适合出门散步看电影") == []


class TestFingerprints:
    def test_extracts_fingerprints(self):
        fps = fingerprint.extract_fingerprints(SAMPLE, keywords=["工银美丽城镇"])
        assert len(fps) >= 3

    def test_excludes_boilerplate(self):
        fps = fingerprint.extract_fingerprints(SAMPLE)
        joined = "".join(fps)
        assert "免责声明" not in joined
        assert "投资须谨慎" not in joined

    def test_keyword_boost(self):
        fps = fingerprint.extract_fingerprints(SAMPLE, keywords=["挖掘预期差"])
        assert any("预期差" in f for f in fps)

    def test_topn(self):
        assert len(fingerprint.extract_fingerprints(SAMPLE, topn=2)) <= 2

    def test_empty(self):
        assert fingerprint.extract_fingerprints("") == []


class TestProbeQ:
    def _target(self):
        return {"title": "为中证1000插上增强的翅膀", "media": "京报网", "date": "2026-04-09",
                "content": SAMPLE, "keywords": ["中证1000", "工银瑞信"],
                "key_facts": ["期间涨幅达78.02%", "超越基准回报35.03%"],
                "fingerprints": ["x"]}

    def test_probe_contains_anchors(self):
        q = fingerprint.build_probe_q(self._target())
        assert "2026-04-09" in q
        assert "京报网" in q
        assert "请联网搜索" in q
        assert "78.02" in q

    def test_probe_without_media(self):
        t = self._target()
        t["media"] = ""
        q = fingerprint.build_probe_q(t)
        assert "《》" not in q

    def test_knowledge_probe(self):
        k = fingerprint.build_knowledge_probe(self._target())
        assert "不要联网" in k
        assert "不知道" in k

    def test_knowledge_probe_empty(self):
        k = fingerprint.build_knowledge_probe({"title": "", "key_facts": []})
        assert k


class TestEnrich:
    def test_enrich_fills_all(self):
        t = {"title": "T", "media": "M", "date": "2026-01-01", "content": SAMPLE,
             "keywords": ["k"], "key_facts": [], "fingerprints": [], "probe_q": "", "knowledge_probe": ""}
        fingerprint.enrich(t)
        assert t["key_facts"] and t["fingerprints"]
        assert "请联网搜索" in t["probe_q"]
        assert "不要联网" in t["knowledge_probe"]
