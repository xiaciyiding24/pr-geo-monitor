# -*- coding: utf-8 -*-
"""test_common.py — 共享工具测试（xml_safe/domain_of/title_similarity/extract_numbers/JSON）。
全部离线，无网络请求。"""
import os
import sys

import _base  # noqa: F401
import common


class TestXmlSafe:
    def test_removes_control_chars(self):
        assert "\x0c" not in common.xml_safe("abc\x0cdef\x00g\x1f")

    def test_keeps_normal_chinese(self):
        assert common.xml_safe("净值增长率25.27%") == "净值增长率25.27%"

    def test_zero_width_removed(self):
        assert "\u200b" not in common.xml_safe("a\u200bb\ufeffc")

    def test_nbsp_to_space(self):
        assert common.xml_safe("a\u00a0b") == "a b"

    def test_non_string_coerced(self):
        assert common.xml_safe(123) == "123"

    def test_none_coerced(self):
        assert common.xml_safe(None) == "None"

    def test_newline_kept(self):
        assert "\n" in common.xml_safe("a\nb")


class TestDomainOf:
    def test_plain(self):
        assert common.domain_of("https://www.cs.com.cn/a.html") == "cs.com.cn"

    def test_m_prefix(self):
        assert common.domain_of("https://m.163.com/dy/article/x.html") == "163.com"

    def test_no_scheme(self):
        assert common.domain_of("example.com/path") == "example.com"

    def test_bad_input(self):
        assert common.domain_of("") == ""
        assert isinstance(common.domain_of("not a url"), str)


class TestTitleSimilarity:
    def test_identical(self):
        assert common.title_similarity("工银美丽城镇股票深耕地产产业链", "工银美丽城镇股票深耕地产产业链") == 1.0

    def test_variant_detected(self):
        s = common.title_similarity("为中证1000插上增强的翅膀 解锁工银中证1000指数增强超额密码",
                                    "中证1000指数增强超额密码解锁 工银瑞信量化投资")
        assert 0.3 < s < 1.0

    def test_unrelated(self):
        assert common.title_similarity("今天天气不错", "半导体产业投资逻辑分析") < 0.2

    def test_empty(self):
        assert common.title_similarity("", "abc") == 0.0
        assert common.title_similarity(None, "abc") == 0.0


class TestExtractNumbers:
    def test_percent(self):
        assert "78.02" in common.extract_numbers("期间涨幅达78.02%")

    def test_decimal(self):
        assert "25.27" in common.extract_numbers("净值增长率25.27")

    def test_integer(self):
        assert "159665" in common.extract_numbers("ETF代码159665")

    def test_empty(self):
        assert common.extract_numbers("") == set()
        assert common.extract_numbers(None) == set()


class TestJsonRound:
    def test_roundtrip(self, tmp_path):
        p = str(tmp_path / "j.json")
        data = {"a": 1, "b": "中文"}
        common.write_json(p, data)
        assert common.read_json(p) == data

    def test_default_on_missing(self):
        assert common.read_json("Z:/nonexistent/x.json", {"d": 1}) == {"d": 1}

    def test_default_on_corrupt(self, tmp_path):
        p = str(tmp_path / "bad.json")
        with open(p, "w", encoding="utf-8") as f:
            f.write("{not json")
        assert common.read_json(p, None) is None


class TestStripTags:
    def test_basic(self):
        assert common.strip_tags("<b>标题</b>") == "标题"

    def test_entity(self):
        assert "中" in common.strip_tags("&#20013;文")

    def test_empty(self):
        assert common.strip_tags("") == ""
        assert common.strip_tags(None) == ""


class TestUaPool:
    def test_desktop(self):
        assert "Mozilla" in common.ua()

    def test_mobile(self):
        u = common.ua(mobile=True)
        assert "Mobile" in u or "iPhone" in u or "Android" in u


class TestCleanSpace:
    def test_collapses(self):
        assert common.clean_space("a\n\n  b\t c") == "a b c"
