# -*- coding: utf-8 -*-
"""test_doc_style_word.py — Word 样式库与报告组装测试（防错红线专项）。全部离线。"""
import os

import _base  # noqa: F401
import doc_style as ds
import word_report
from docx import Document
from docx.oxml.ns import qn


class TestFonts:
    def test_eastasia_written(self):
        doc = Document()
        p = doc.add_paragraph()
        run = p.add_run("中文测试")
        ds.set_run_font(run, cn="宋体", size=12)
        rPr = run._element.get_or_add_rPr()
        rFonts = rPr.get_or_add_rFonts()
        assert rFonts.get(qn("w:eastAsia")) == "宋体"

    def test_setup_styles_idempotent(self):
        doc = Document()
        ds.setup_styles(doc)
        ds.setup_styles(doc)
        n = doc.styles["Normal"]
        assert n.element.get_or_add_rPr().get_or_add_rFonts().get(qn("w:eastAsia")) == "宋体"

    def test_control_chars_never_enter_doc(self):
        doc = Document()
        p = ds.add_para(doc, "带控制符\x0c的文本\u200b")
        assert "\x0c" not in p.runs[0].text
        assert "\u200b" not in p.runs[0].text


class TestTable:
    def test_table_grid_style(self):
        doc = Document()
        t = ds.add_table(doc, ["A", "B"], [["1", "2"], ["3", "4"]])
        assert t.style.name == "Table Grid"
        assert len(t.rows) == 3

    def test_header_shaded(self):
        doc = Document()
        t = ds.add_table(doc, ["A"], [["x"]])
        shd = t.cell(0, 0)._tc.get_or_add_tcPr().find(qn("w:shd"))
        assert shd is not None and shd.get(qn("w:fill")) == "1F4E79"

    def test_repeat_header_flag(self):
        doc = Document()
        t = ds.add_table(doc, ["A"], [["x"]])
        assert t.rows[0]._tr.get_or_add_trPr().find(qn("w:tblHeader")) is not None

    def test_many_columns_ok(self):
        doc = Document()
        t = ds.add_table(doc, ["a", "b", "c", "d", "e"], [["1"] * 5] * 3,
                         col_widths=[2, 3, 3, 3, 3])
        assert len(t.columns) == 5


class TestFigure:
    def test_missing_figure_no_crash(self, tmp_path):
        doc = Document()
        p = ds.add_figure(doc, str(tmp_path / "nope.png"), caption="图X")
        assert p is None  # 降级不中断

    def test_real_figure(self, tmp_path):
        # 造一个 1x1 PNG
        png = tmp_path / "ok.png"
        import struct
        import zlib
        sig = b"\x89PNG\r\n\x1a\n"

        def chunk(t, d):
            c = struct.pack(">I", len(d)) + t + d
            return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
        ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
        idat = zlib.compress(b"\x00\xff\x00\x00")
        png.write_bytes(sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b""))
        doc = Document()
        p = ds.add_figure(doc, str(png), caption="图Y")
        assert p is not None


class TestHyperlink:
    def _ext_rels(self, doc):
        return {r.rId: r for r in doc.part.rels.values()
                if r.reltype.endswith("hyperlink")}

    def test_same_url_reuses_one_relationship(self):
        """同一文档内重复链接不膨胀 relationship（原 LINK_CACHE 想解决的问题，
        python-docx 的 get_or_add_ext_rel 本身就会按 part 去重）。"""
        doc = Document()
        ds.add_hyperlink(doc.add_paragraph(), "显示文本", "https://example.com/a", size=9)
        ds.add_hyperlink(doc.add_paragraph(), "再显示", "https://example.com/a", size=9)
        assert len(self._ext_rels(doc)) == 1

    def test_rid_belongs_to_own_document(self):
        """v1.8 回归：rId 只在本文档 part 内有意义。旧 LINK_CACHE 按 URL 跨文档复用
        rId，第二份报告的超链接会指向不存在/错误的关系——批量监控每目标一份 docx，必现。"""
        url = "https://example.com/a"
        d1 = Document()
        ds.add_hyperlink(d1.add_paragraph(), "第一份", url)
        d2 = Document()
        hl = ds.add_hyperlink(d2.add_paragraph(), "第二份", url)
        rid = hl.get(qn("r:id"))
        rels = self._ext_rels(d2)
        assert rid in rels, "第二份文档的 rId 必须能在自己的 rels 里解析"
        assert rels[rid].target_ref == url

    def test_hyperlink_cell(self):
        doc = Document()
        t = ds.add_table(doc, ["标题"], [["占位"]])
        ds.hyperlink_cell(t.cell(1, 0), "标题文本", "https://example.com/b")
        cell_xml = t.cell(1, 0)._tc.xml
        assert "<w:hyperlink" in cell_xml and "r:id=\"rId" in cell_xml


class TestTocPage:
    def test_toc_field(self):
        doc = Document()
        ds.add_toc(doc)
        xml = doc.element.xml
        assert "TOC" in xml

    def test_page_number_footer(self):
        doc = Document()
        ds.add_page_number_footer(doc)
        fxml = doc.sections[0].footer.paragraphs[0]._p.xml
        assert "PAGE" in fxml

    def test_new_doc_setup(self):
        doc = ds.new_doc()
        assert doc.styles["Normal"].element.get_or_add_rPr().get_or_add_rFonts().get(qn("w:eastAsia")) == "宋体"


def _run_data():
    return {
        "target": {"id": "T1", "title": "测试文章标题", "url": "https://example.com/a.html",
                   "media": "测试媒体", "date": "2026-08-25", "keywords": ["品牌词"],
                   "key_facts": ["涨幅达78.02%"], "fingerprints": ["独特指纹句一"],
                   "probe_q": "请联网搜索…", "knowledge_probe": "不要联网…"},
        "created_at": "2026-08-25T10:00:00",
        "channels": [
            {"channel_id": "baidu", "channel_name": "百度", "group": "search", "status": "hit",
             "items": [{"title": "测试文章标题", "url": "https://example.com/r1",
                        "similarity": 0.95, "sentiment": {"label": "positive", "score": 0.5,
                                                          "keywords": [], "alarm": False}}],
             "note": "检索到 1 条", "elapsed": 1.0},
            {"channel_id": "media:xinhua", "channel_name": "新华网", "group": "tier1", "status": "miss",
             "items": [], "note": "未检出收录", "elapsed": 2.0},
            {"channel_id": "ai:kimi", "channel_name": "Kimi", "group": "ai", "region": "cn",
             "status": "hit", "items": [], "note": "命中", "elapsed": 60.0,
             "answer_excerpt": "找到了该文章，涨幅达78.02%。",
             "verdict": {"status": "true", "title_match": True, "facts_hit": ["涨幅达78.02%"],
                         "facts_missed": [], "evidence " : "涨幅达78.02%"}},
            {"channel_id": "ai:chatgpt", "channel_name": "ChatGPT", "group": "ai", "region": "intl",
             "status": "skipped", "items": [], "note": "不可达跳过", "elapsed": 0.0},
            {"channel_id": "social:channels", "channel_name": "微信视频号", "group": "social",
             "status": "skipped", "items": [], "note": "无公开检测通道，建议APP内人工复查", "elapsed": 0.0},
        ],
        "metrics": None,
        "charts": {},
        "strategy": [{"priority": "P1", "title": "提升GEO命中率", "why": "缺口大",
                      "actions": ["部署JSON-LD", "允许AI爬虫"]}],
        "history": [],
    }


class TestBuildReport:
    def test_full_report_generates(self, tmp_path):
        import metrics as m
        rd = _run_data()
        sentiment_mod = __import__("sentiment")
        sentiment_mod.enrich_channel_items(rd["channels"])
        rd["metrics"] = m.aggregate(rd["channels"])
        out = str(tmp_path / "report.docx")
        word_report.build_report(rd, out)
        assert os.path.exists(out) and os.path.getsize(out) > 10000

    def test_report_opens_and_has_sections(self, tmp_path):
        import metrics as m
        rd = _run_data()
        __import__("sentiment").enrich_channel_items(rd["channels"])
        rd["metrics"] = m.aggregate(rd["channels"])
        out = str(tmp_path / "r2.docx")
        word_report.build_report(rd, out)
        doc = Document(out)
        text = "\n".join(p.text for p in doc.paragraphs)
        for section in ("执行摘要", "搜索引擎收录检测", "AI 平台 GEO 检测矩阵", "推广优化方案", "附录"):
            assert section in text, f"缺板块 {section}"
        assert len(doc.tables) >= 5

    def test_report_with_no_strategy(self, tmp_path):
        import metrics as m
        rd = _run_data()
        rd["strategy"] = []
        __import__("sentiment").enrich_channel_items(rd["channels"])
        rd["metrics"] = m.aggregate(rd["channels"])
        out = str(tmp_path / "r3.docx")
        word_report.build_report(rd, out)
        assert os.path.exists(out)
