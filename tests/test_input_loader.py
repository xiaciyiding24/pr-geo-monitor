# -*- coding: utf-8 -*-
"""test_input_loader.py — 输入解析测试（mock 网络抓取）。全部离线。"""
import json
import os
import sys

import _base  # noqa: F401
import input_loader
import pytest
from errors import FriendlyError


class TestBuildTarget:
    def test_no_input_raises(self):
        with pytest.raises(FriendlyError):
            input_loader.build_target()

    def test_title_keywords_only(self):
        t = input_loader.build_target(title="标题A", keywords="品牌, 产品；另词",
                                      enrich=False)
        assert t["title"] == "标题A"
        assert t["keywords"] == ["品牌", "产品", "另词"]

    def test_content_only(self):
        t = input_loader.build_target(content="正文内容" * 50, enrich=False)
        assert t["content"].startswith("正文内容")

    def test_enrich_adds_fingerprints(self):
        content = ("该基金2026年一季度净值增长率达26.25%，跑赢基准。团队以挖掘预期差为核心投资框架，"
                   "聚焦建材轻工家电机械建筑等细分领域，不直接投资房地产开发企业。" * 3)
        t = input_loader.build_target(title="标题", content=content, keywords="基金", enrich=True)
        assert t["key_facts"] or t["fingerprints"]
        assert "请联网搜索" in t["probe_q"]

    def test_url_fetch_called(self, monkeypatch):
        def fake_fetch(url, timeout=25):
            return ("抓到的标题", "正文" * 100, "cs.com.cn")
        monkeypatch.setattr(input_loader, "fetch_article", fake_fetch)
        t = input_loader.build_target(url="https://www.cs.com.cn/x.html", enrich=False)
        assert t["title"] == "抓到的标题"
        assert t["media"] == "cs.com.cn"

    def test_url_fetch_fail_raises_friendly(self, monkeypatch):
        def bad_fetch(url, timeout=25):
            raise FriendlyError("FETCH_FAILED", "boom", "next")
        monkeypatch.setattr(input_loader, "fetch_article", bad_fetch)
        with pytest.raises(FriendlyError):
            input_loader.build_target(url="https://bad.example.com/x")


class TestFetchArticle:
    def test_extracts_title_and_content(self, monkeypatch):
        html = ('<html><head><meta property="og:title" content="OG标题"></head>'
                '<body><article>' + "正文句子。" * 80 + "</article></body></html>")
        monkeypatch.setattr(input_loader, "http_get", lambda u, timeout=25, **kw: (html, u))
        title, content, media = input_loader.fetch_article("https://x.com/a")
        assert title == "OG标题"
        assert len(content) > 200

    def test_wechat_activity_name(self, monkeypatch):
        html = ('<h1 id="activity-name">微信标题</h1><div id="js_name">公众号名</div>'
                '<div id="js_content">' + "微信正文。" * 100 + "</div><script>var createTime = '2026-08-01 10:00';</script>")
        monkeypatch.setattr(input_loader, "http_get", lambda u, timeout=25, **kw: (html, u))
        title, content, _ = input_loader.fetch_article("https://mp.weixin.qq.com/s/xx")
        assert title == "微信标题"
        assert "微信正文" in content

    def test_fallback_body(self, monkeypatch):
        html = "<html><body>" + "裸正文内容。" * 200 + "</body></html>"
        monkeypatch.setattr(input_loader, "http_get", lambda u, timeout=25, **kw: (html, u))
        title, content, _ = input_loader.fetch_article("https://x.com/b")
        assert "裸正文内容" in content


class TestLoadBatch:
    def test_json_dict_form(self, tmp_path, monkeypatch):
        monkeypatch.setattr(input_loader, "fetch_article",
                            lambda u, timeout=25: ("抓到的标题B", "正文" * 60, "x.com"))
        p = tmp_path / "b.json"
        p.write_text(json.dumps({"targets": [
            {"title": "A", "keywords": "k1"}, {"url": "https://x.com", "title": "B"}]}, ensure_ascii=False),
            encoding="utf-8")
        ts = input_loader.load_batch(str(p))
        assert len(ts) == 2
        assert ts[0]["title"] == "A"

    def test_json_array_form(self, tmp_path):
        p = tmp_path / "b.json"
        p.write_text(json.dumps([{"title": "C"}], ensure_ascii=False), encoding="utf-8")
        ts = input_loader.load_batch(str(p))
        assert ts[0]["title"] == "C"

    def test_csv_form(self, tmp_path):
        p = tmp_path / "b.csv"
        p.write_text("title,keywords\n标题D,词1\n标题E,词2\n", encoding="utf-8-sig")
        ts = input_loader.load_batch(str(p))
        assert [t["title"] for t in ts] == ["标题D", "标题E"]

    def test_missing_file(self):
        with pytest.raises(FriendlyError):
            input_loader.load_batch("Z:/no/such/file.json")

    def test_empty_raises(self, tmp_path):
        p = tmp_path / "e.json"
        p.write_text(json.dumps({"targets": []}), encoding="utf-8")
        with pytest.raises(FriendlyError):
            input_loader.load_batch(str(p))
