# -*- coding: utf-8 -*-
"""test_v13_upgrade.py — v1.3 升级：地区媒体层 / 多格式导入 / 元数据 / 量化分析。

全离线：不发网络请求、不驱动浏览器。
"""
import argparse
import sys

import _base  # noqa: F401


def _ns(**kw):
    ns = argparse.Namespace()
    for k, v in kw.items():
        setattr(ns, k, v)
    return ns


# ---------------- 一、地区媒体层（TIER3_REGIONAL） ----------------
class TestTier3Registry:
    def test_count_and_structure(self):
        import registry_media
        assert len(registry_media.TIER3_REGIONAL) == 27
        for m in registry_media.TIER3_REGIONAL:
            assert m.get("region"), f"{m['name']} 缺 region 字段"
            assert m.get("domains"), f"{m['name']} 缺域名（无法 site: 检索）"
            assert m.get("site_search") is None  # 地区层全走 site: 检索

    def test_no_overlap_with_core(self):
        import registry_media
        core_ids = {m["id"] for m in registry_media.CORE_MEDIA}
        core_names = {m["name"] for m in registry_media.CORE_MEDIA}
        for m in registry_media.TIER3_REGIONAL:
            assert m["id"] not in core_ids, f"{m['name']} 与核心层 id 重复"
            assert m["name"] not in core_names, f"{m['name']} 与核心层重名"

    def test_all_media_conservation(self):
        import registry_media
        assert registry_media.ALL_MEDIA == registry_media.CORE_MEDIA + registry_media.TIER3_REGIONAL
        assert registry_media.group_of(registry_media.TIER1_NATIONAL[0]) == "tier1"
        assert registry_media.group_of(registry_media.TIER2_FINANCE[0]) == "tier2"
        assert registry_media.group_of(registry_media.TIER3_REGIONAL[0]) == "tier3"

    def test_regional_pool(self):
        import registry_media
        assert len(registry_media.regional_pool("all")) == 27
        assert len(registry_media.regional_pool(None)) == 27
        bj = registry_media.regional_pool(["北京"])
        assert bj and all(m["region"] == "北京" for m in bj)
        gd = registry_media.regional_pool(["广东"])
        assert any(m["name"].startswith("南方日报") for m in gd)
        assert registry_media.regional_pool(["不存在的省"]) == []

    def test_regions_parse(self):
        import run as run_mod
        assert run_mod._parse_regions("") is None
        assert run_mod._parse_regions("  ") is None
        assert run_mod._parse_regions("all") == "all"
        assert run_mod._parse_regions("北京,广东") == ["北京", "广东"]
        assert run_mod._parse_regions("四川；湖北") == ["四川", "湖北"]


class TestChannelsRegional:
    def test_counts_new_baseline(self):
        import run as run_mod
        c = run_mod.channel_counts()
        assert c["regional"] == 27
        # v1.7: 121 -> 124 (97 核心 + 27 地区)
        assert c["total"] == 124

    def test_region_filter(self, capsys):
        import run as run_mod
        run_mod.cmd_channels(_ns(layer="regional", detail=True, json=False, region="北京"))
        out = capsys.readouterr().out
        assert "北京日报" in out
        assert "解放日报" not in out  # 上海媒体被过滤
        assert "走 site: 检索" in out  # detail 展示通道说明

    def test_region_filter_json(self, capsys):
        import json as _json
        import run as run_mod
        run_mod.cmd_channels(_ns(layer="regional", detail=True, json=True, region="广东"))
        payload = _json.loads(capsys.readouterr().out)
        names = [m["name"] for m in payload["channels"]["regional"]]
        assert names and all("广东" in m["region"]
                             for m in payload["channels"]["regional"])


# ---------------- 二、多格式导入 ----------------
class TestImageImport:
    def test_no_ocr_friendly_error(self, monkeypatch):
        import input_loader
        from errors import FriendlyError
        for mod in ("pytesseract", "PIL", "rapidocr_onnxruntime"):
            monkeypatch.setitem(sys.modules, mod, None)
        try:
            input_loader.ocr_image("whatever.png")
            assert False, "应抛 FriendlyError"
        except FriendlyError as e:
            assert e.code == "NO_OCR"
            assert "pip install" in e.next_step  # 安装指引
            assert "--title" in e.next_step       # 降级方案

    def test_stub_ocr_into_content(self, monkeypatch):
        import input_loader
        text = "这是一段足够长的图片识别文字内容，用于验证 OCR 结果进入监控正文。"
        monkeypatch.setattr(input_loader, "ocr_image", lambda p: text)
        t = input_loader.load_image("fake.png")
        assert t["content"] == text
        assert t["title"] == text[:60]
        assert "图片导入" in t["media"]

    def test_ocr_text_too_short(self, monkeypatch):
        """识别结果 <20 字视为失败（数据诚实）。"""
        import input_loader
        from errors import FriendlyError
        fake_pt = type(sys)("pytesseract")
        fake_pt.image_to_string = lambda img, lang=None: "短"
        monkeypatch.setitem(sys.modules, "pytesseract", fake_pt)
        fake_pil = type(sys)("PIL")
        fake_pil.Image = type("I", (), {"open": staticmethod(lambda p: None)})
        monkeypatch.setitem(sys.modules, "PIL", fake_pil)
        try:
            input_loader.ocr_image("x.png")
            assert False, "识别文字过短应报错"
        except FriendlyError as e:
            assert e.code == "NO_OCR"
            assert "过短" in e.why


class TestWordExcelCsvImport:
    def test_docx_import(self, tmp_path):
        import input_loader
        from docx import Document
        doc = Document()
        doc.add_heading("测试稿件大标题", level=1)
        doc.add_paragraph("正文第一段内容。")
        doc.add_paragraph("正文第二段内容。")
        p = tmp_path / "draft.docx"
        doc.save(str(p))
        targets = input_loader.load_batch(str(p))
        assert len(targets) == 1
        assert targets[0]["title"] == "测试稿件大标题"
        assert "正文第一段内容。" in targets[0]["content"]
        assert "正文第二段内容。" in targets[0]["content"]

    def test_xlsx_import_cn_headers(self, tmp_path):
        import input_loader
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.append(["标题", "关键词", "发布日期", "媒体"])
        ws.append(["测试标题A", "品牌词,产品词", "2026-08-25", "新华网"])
        ws.append(["测试标题B", "", "", ""])
        p = tmp_path / "batch.xlsx"
        wb.save(str(p))
        targets = input_loader.load_batch(str(p))
        assert len(targets) == 2
        assert targets[0]["title"] == "测试标题A"
        assert targets[0]["keywords"] == ["品牌词", "产品词"]
        assert targets[0]["date"] == "2026-08-25"
        assert targets[0]["media"] == "新华网"

    def test_csv_import(self, tmp_path):
        import input_loader
        p = tmp_path / "batch.csv"
        p.write_text("title,keywords\n测试标题C,品牌词\n", encoding="utf-8")
        targets = input_loader.load_batch(str(p))
        assert targets[0]["title"] == "测试标题C"
        assert targets[0]["keywords"] == ["品牌词"]


class TestMultiUrl:
    def test_split_urls(self):
        import input_loader
        assert input_loader.split_urls("https://a.com/1,https://b.com/2") == \
            ["https://a.com/1", "https://b.com/2"]
        assert input_loader.split_urls("https://a.com/1，https://b.com/2 https://c.com/3") == \
            ["https://a.com/1", "https://b.com/2", "https://c.com/3"]
        assert input_loader.split_urls("") == []

    def test_cmd_full_multi_url(self, monkeypatch):
        import run as run_mod
        import input_loader
        monkeypatch.setattr(input_loader, "fetch_article",
                            lambda u, timeout=25: ("标题", "正文", "example.com"))
        collected = []
        monkeypatch.setattr(run_mod, "_collect",
                            lambda target, **kw: (collected.append((target, kw)) or ([], None)))
        monkeypatch.setattr(run_mod, "_finalize", lambda rd, a: dict(
            rd, word_path="x.docx", excel_path=None,
            metrics={"geo": {"cn": {"hit": 1, "partial": 0, "miss": 0}},
                     "spread": {"total_mentions": 3},
                     "sentiment": {"distribution": {}}}))
        monkeypatch.setattr(run_mod, "_log", lambda m: None)
        ns = _ns(url="https://a.com/1,https://b.com/2", title=None, content=None,
                 keywords="品牌词", input_file=None, skip_ai=True, only_ai=False,
                 no_playwright=True, platforms="", social_mode="auto", regions="all")
        run_mod.cmd_full(ns)
        assert len(collected) == 2  # 每链接一个目标
        assert collected[0][0]["url"] == "https://a.com/1"
        assert collected[1][0]["url"] == "https://b.com/2"
        assert collected[0][1]["regions"] == "all"  # --regions 透传到采集
        # v1.4.1：多目标 id 必须唯一且带时间戳（固定 T1/T2 会导致复跑时历史互相覆盖）
        ids = [c[0]["id"] for c in collected]
        assert len(set(ids)) == 2
        assert all(i not in ("T1", "T2") and len(i) > 4 for i in ids)


# ---------------- 三、元数据（发布时间） ----------------
class TestParsePubdate:
    def test_meta_tag(self):
        import metadata
        html = '<meta property="article:published_time" content="2026-08-25T10:30:00+08:00">'
        assert metadata.parse_pubdate(html) == "2026-08-25"

    def test_json_ld(self):
        import metadata
        html = '<script type="application/ld+json">{"datePublished": "2026/08/25 10:30"}</script>'
        assert metadata.parse_pubdate(html) == "2026-08-25"

    def test_body_cn_date(self):
        import metadata
        assert metadata.parse_pubdate("正文……发布时间：2026年08月25日 10:30 来源：xx") == "2026-08-25"

    def test_url_path_date(self):
        import metadata
        assert metadata.parse_pubdate("", "https://x.com/202608/25/c123.htm") == "2026-08-25"
        assert metadata.parse_pubdate("<html>无日期</html>",
                                      "https://x.com/2026-08-25/art.html") == "2026-08-25"

    def test_all_fail_returns_empty(self):
        import metadata
        assert metadata.parse_pubdate("<html>没有任何时间信息</html>", "https://x.com/a") == ""
        assert metadata.parse_pubdate("") == ""


# ---------------- 四、阅读量/播放量扩展 ----------------
class TestReadcountsV13:
    def test_bilibili_bv_route(self, monkeypatch):
        import readcounts
        seen = []

        def fake_http(u, timeout=15, headers=None, **kw):
            seen.append(u)
            return ('{"data": {"stat": {"view": 88888}}}', u)
        monkeypatch.setattr(readcounts, "http_get", fake_http)
        r = readcounts.probe("https://www.bilibili.com/video/BV1xx411c7mD/")
        assert r["platform"] == "B站"
        assert r["reads"] == 88888
        assert r["type"] == "video"
        assert "bvid=BV1xx411c7mD" in seen[0]  # 路由到 view API

    def test_bilibili_no_bv(self):
        import readcounts
        r = readcounts.probe("https://www.bilibili.com/read/cv123")
        assert r["reads"] is None and r["type"] == "video"

    def test_douyin_honest_none(self):
        import readcounts
        r = readcounts.probe("https://www.douyin.com/video/123456")
        assert r["platform"] == "抖音"
        assert r["reads"] is None  # 需登录态，如实返回
        assert r["type"] == "video"
        assert "登录态" in r["note"]

    def test_kuaishou_xiaohongshu_honest(self):
        import readcounts
        assert readcounts.probe("https://www.kuaishou.com/short-video/3x")["reads"] is None
        assert readcounts.probe("https://www.xiaohongshu.com/explore/abc")["reads"] is None


# ---------------- 五、GEO 量化评分与验证 ----------------
def _ai(name, status, fh=0, fm=0, region="cn", note=""):
    v = {"facts_hit": ["f"] * fh, "facts_missed": ["f"] * fm} if (fh or fm) else {}
    return {"channel_id": "ai:x", "channel_name": name, "group": "ai", "region": region,
            "status": status, "verdict": v, "note": note, "items": []}


class TestGeoScoreCard:
    def test_hit_full_facts_100(self):
        import metrics
        # v1.7: base(50) + facts_rate(1.0)×25 + accuracy(1.0)×15 + depth×10
        # With answer_excerpt empty (depth=0), score = 50 + 25 + 15 = 90
        [s] = metrics.geo_score_card([_ai("Kimi", "hit", fh=2)])
        assert s["score"] == 90  # 50 + 25 + 15

    def test_partial_half_facts(self):
        import metrics
        # v1.7: base(25) + facts_rate(0.5)×25 + accuracy(0.5)×15
        # score = 25 + 12.5 + 7.5 = 45
        [s] = metrics.geo_score_card([_ai("豆包", "partial", fh=1, fm=1)])
        assert s["score"] == 45  # 25 + 12 + 7

    def test_miss_no_facts(self):
        import metrics
        # v1.7: base(0) + facts_rate(0)×25 + accuracy(0.5)×15 = 8
        [s] = metrics.geo_score_card([_ai("文心", "miss")])
        assert s["score"] == 8  # 0 + 0 + 8（中性准确率 0.5）

    def test_error_not_scored(self):
        import metrics
        [s] = metrics.geo_score_card([_ai("星火", "error", note="超时")])
        assert s["score"] is None


class TestGeoEffectValidation:
    def test_gap_channels(self):
        import metrics
        chs = [{"group": "tier1", "status": "hit", "channel_name": "新华网"},
               {"group": "search", "status": "partial", "channel_name": "必应"},
               {"group": "social", "status": "hit", "channel_name": "微博"},  # 不算收录层
               _ai("Kimi", "miss")]
        v = metrics.geo_effect_validation(chs)
        assert v["indexed"] == 2
        assert v["gap_channels"] == ["新华网", "必应"]
        assert v["geo_missed"] == ["Kimi"]

    def test_no_gap_when_ai_hits(self):
        import metrics
        chs = [{"group": "tier1", "status": "hit", "channel_name": "新华网"},
               _ai("Kimi", "hit", fh=1)]
        v = metrics.geo_effect_validation(chs)
        assert v["gap_channels"] == []
        assert "通畅" in v["summary"]


class TestSpreadAndPubTime:
    def test_spread_score_math(self):
        import metrics
        # v1.7: 新增 sentiment_health 权重，公式调整为：cov×35 + geo×35 + mention×15 + sentiment×15
        # sentiment_health = pos_ratio * 1.2 - neg_ratio * 0.5 (capped at 0-1)
        m = {"groups": {"tier1": {"effective": 2, "hit": 2, "partial": 0}},
             "geo": {"cn": {"hit_rate": 1.0}},
             "spread": {"total_mentions": 50,
                        "reads_top": [{"reads": 100}, {"reads": 200}, {"reads": None}]},
             "sentiment": {"distribution": {"positive": 10, "neutral": 5, "negative": 0}}}
        s = metrics.spread_score(m)
        assert s["cov_rate"] == 1.0 and s["geo_rate"] == 1.0
        # cov(1.0)×35 + geo(1.0)×35 + mention(1.0)×15 + sentiment(0.8)×15 = 97
        # sentiment_health = (10/15)×1.2 - 0×0.5 = 0.8
        assert s["overall"] == 97
        assert s["exposure_est"] == 300 and s["exposure_sample"] == 2  # 只计实际取得值

    def test_pub_time_concentration(self):
        import metrics
        chs = [{"items": [{"pub_date": "2026-08-25"}] * 4 + [{"pub_date": "2026-08-26"}]}]
        d = metrics.pub_time_distribution(chs)
        assert d["total"] == 5 and d["peak_day"] == "2026-08-25"
        assert d["concentrated"] is True  # 80% > 60% 且样本≥5
        d2 = metrics.pub_time_distribution([{"items": [{"pub_date": ""}]}])
        assert d2["total"] == 0 and d2["concentrated"] is False


# ---------------- 六、strategy 数据驱动提示 ----------------
def _metrics(**over):
    m = {"groups": {}, "geo": {"cn": {"tested": 2, "hit": 0, "partial": 0},
                               "gaps": ["Kimi", "豆包"]},
         "sentiment": {}, "spread": {}, "geo_scores": [],
         "geo_validation": {}, "pub_time": {}}
    m.update(over)
    return m


class TestStrategyV13:
    def test_p1_leak_and_lowest(self):
        import strategy
        rd = {"metrics": _metrics(
            geo_validation={"gap_channels": ["新华网"], "geo_missed": ["Kimi"], "indexed": 1},
            geo_scores=[{"platform": "Kimi", "score": 10}, {"platform": "豆包", "score": 60}]),
            "target": {}, "channels": []}
        p1 = [x for x in strategy.build_strategy(rd) if x["priority"] == "P1"][0]
        assert "优先修复 GEO 漏损" in p1["actions"][0]
        assert "新华网" in p1["actions"][0]
        assert "GEO 评分最低：Kimi（10 分）" in p1["why"]

    def test_p1_no_leak_default_actions(self):
        import strategy
        rd = {"metrics": _metrics(), "target": {}, "channels": []}
        p1 = [x for x in strategy.build_strategy(rd) if x["priority"] == "P1"][0]
        assert p1["actions"][0].startswith("结构化数据")
        assert "交叉验证" not in p1["why"]

    def test_p2_efficient_channels(self):
        import strategy
        rd = {"metrics": _metrics(spread={"reads_top": [
            {"platform": "东方财富", "channel": "东方财富", "reads": 200},
            {"platform": "东方财富", "channel": "东方财富", "reads": 100}]}),
            "target": {}, "channels": []}
        titles = [x["title"] for x in strategy.build_strategy(rd)]
        assert any("高效渠道复制" in t for t in titles)
        # 无阅读量数据时不触发
        rd2 = {"metrics": _metrics(), "target": {}, "channels": []}
        assert not any("高效渠道复制" in t for t in
                       [x["title"] for x in strategy.build_strategy(rd2)])

    def test_p2_peak_spreading(self):
        import strategy
        rd = {"metrics": _metrics(pub_time={"concentrated": True, "total": 6,
                                            "peak_share": 0.834, "peak_day": "2026-08-25"}),
              "target": {}, "channels": []}
        titles = [x["title"] for x in strategy.build_strategy(rd)]
        assert any("错峰" in t for t in titles)
        rd2 = {"metrics": _metrics(pub_time={"concentrated": False, "total": 2,
                                             "peak_share": 0.5, "peak_day": "2026-08-25"}),
               "target": {}, "channels": []}
        assert not any("错峰" in t for t in
                       [x["title"] for x in strategy.build_strategy(rd2)])

    def test_p3_regional_trigger(self):
        import strategy
        low = {"metrics": _metrics(groups={"tier3": {"rate": 0.2, "hit": 1,
                                                     "partial": 0, "effective": 5}}),
               "target": {}, "channels": []}
        assert any("地区主流媒体补位" in x["title"] for x in strategy.build_strategy(low))
        # 未启用地区层（无 tier3 组）不触发；覆盖率达标也不触发
        assert not any("地区主流媒体补位" in x["title"]
                       for x in strategy.build_strategy({"metrics": _metrics(), "target": {},
                                                         "channels": []}))
        high = {"metrics": _metrics(groups={"tier3": {"rate": 0.8, "hit": 4,
                                                      "partial": 0, "effective": 5}}),
                "target": {}, "channels": []}
        assert not any("地区主流媒体补位" in x["title"] for x in strategy.build_strategy(high))


# ---------------- 七、--regions 参数透传 ----------------
class TestRegionsPassthrough:
    def test_schedule_passes_regions(self, monkeypatch):
        import run as run_mod
        import scheduler
        captured = {}

        def fake_collect(target, skip_ai=False, only_ai=False, platforms=None,
                         use_playwright=True, social_mode="auto", regions=None):
            captured["regions"] = regions
            return [], None

        monkeypatch.setattr(run_mod, "_collect", fake_collect)
        monkeypatch.setattr(run_mod, "_finalize", lambda rd, a: rd)
        monkeypatch.setattr(run_mod, "_log", lambda m: None)
        monkeypatch.setattr(scheduler, "run_loop",
                            lambda job, cron_expr=None, max_rounds=None, log=None: job())
        ns = _ns(target_id="", url=None, title="测试稿件标题", content="正文", keywords=None,
                 platforms="", cron="0 9 * * *", max_rounds=1, regions="北京,广东")
        run_mod.cmd_schedule(ns)
        assert captured["regions"] == ["北京", "广东"]
