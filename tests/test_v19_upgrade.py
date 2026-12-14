# -*- coding: utf-8 -*-
"""test_v19_upgrade.py — v1.9 分析维度补齐与多格式导出（全离线）。

覆盖：关键词统计 / AI 回答情感与预警 / 趋势口径对齐 / JSON+CSV+XLSX+DOCX 导出 /
CLI 导出参数与强制重测透传。所有文件写进 conftest/_base 指定的包外临时目录。
"""
import csv
import json
import os
import sys
from types import SimpleNamespace

import _base  # noqa: F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(_base.__file__)))


def _channels():
    return [
        {"channel_id": "baidu", "channel_name": "百度", "group": "search", "status": "hit",
         "items": [
             {"title": "品牌X 违规处罚被查", "url": "https://e.com/a", "snippet": "品牌X 与 品牌Y 合作",
              "similarity": 0.9, "pub_date": "2026-12-01",
              "sentiment": {"label": "negative", "score": -0.8, "keywords": ["违规", "处罚"],
                            "alarm": True, "alarm_words": ["违规", "处罚"]}},
             {"title": "品牌X 稳健增长", "url": "https://e.com/b", "snippet": "品牌X 业绩向好",
              "sentiment": {"label": "positive", "score": 0.5, "keywords": ["增长"],
                            "alarm": False, "alarm_words": []}},
         ]},
        {"channel_id": "ai:kimi", "channel_name": "Kimi", "group": "ai", "region": "cn",
         "status": "hit", "items": [], "answer_excerpt": "品牌X 出现重大违规处罚，利润巨亏。",
         "sentiment": {"label": "negative", "score": -0.9, "keywords": ["违规", "巨亏"],
                       "alarm": True, "alarm_words": ["违规"]}},
    ]


def _run_data(target=None, channels=None):
    return {"run_id": "RV19TEST", "created_at": "2026-12-11T10:00:00",
            "target": target or {"id": "TV19", "title": "品牌X发布新产品",
                                 "url": "https://e.com/a", "keywords": ["品牌X", "品牌Y"]},
            "channels": channels if channels is not None else _channels(),
            "history": [{"date": "2026-12-10", "cov_rate": 0.5, "geo_rate": 0.3,
                         "mentions": 4, "neg": 1}],
            "geo_history": [{"date": "2026-12-10", "platforms": {"Kimi": "hit", "豆包": "miss"}}]}


# ================ 关键词分析 ================
class TestKeywordAnalysis:
    def test_normalize_keywords_three_forms(self):
        import keyword_analysis as ka
        assert ka.normalize_keywords("品牌X,品牌Y 品牌Z") == ["品牌X", "品牌Y", "品牌Z"]
        assert ka.normalize_keywords(["品牌X", "品牌X"]) == ["品牌X"]
        assert ka.normalize_keywords('["品牌X", "品牌Y"]') == ["品牌X", "品牌Y"]

    def test_monitored_stats_share_and_channels(self):
        import keyword_analysis as ka
        r = ka.analyze(["品牌X", "品牌Y"], _channels())
        x = next(d for d in r["monitored"] if d["keyword"] == "品牌X")
        y = next(d for d in r["monitored"] if d["keyword"] == "品牌Y")
        assert x["mentions"] == 5  # 4 处条目文本（标题+摘要）+ 1 处 AI 回答
        assert x["channels"] == 2  # 百度 + Kimi（v1.9：AI 回答计入检出内容）
        assert y["mentions"] == 1
        assert x["share"] > y["share"]
        assert r["coverage"]["total_items"] == 3  # 2 条目 + 1 条 AI 回答
        assert r["coverage"]["items_with_keyword"] == 3

    def test_cooccurrence_and_top_terms(self):
        import keyword_analysis as ka
        r = ka.analyze(["品牌X", "品牌Y"], _channels())
        assert any(d["a"] == "品牌X" and d["b"] == "品牌Y" and d["count"] == 1
                   for d in r["cooccurrence"])
        assert r["top_terms"] and all("公司" not in t["term"] for t in r["top_terms"])
        assert "AI 回答" not in r["summary"]  # 文案自洽

    def test_empty_inputs_do_not_crash(self):
        import keyword_analysis as ka
        r = ka.analyze(None, [])
        assert r["monitored"] == [] and r["coverage"]["total_items"] == 0
        assert "未指定" in r["summary"]


# ================ 情感/预警与指标 ================
class TestSentimentAndMetrics:
    def test_ai_answer_is_scored_and_alarms_enriched(self):
        import sentiment
        chans = sentiment.enrich_channel_items(_channels())
        ai = chans[1]
        assert ai["sentiment"]["alarm"] is True
        out = sentiment.overall(chans)
        assert out["distribution"]["negative"] >= 1
        ai_alarm = [a for a in out["alarms"] if a["source"] == "ai_answer"]
        assert ai_alarm and ai_alarm[0]["level"] == "高"
        assert ai_alarm[0]["reason"] and "score" in ai_alarm[0]
        assert all({"level", "score", "reason", "pub_date", "source"} <= set(a) for a in out["alarms"])
        assert [a["level"] for a in out["alarms"]] == sorted(
            [a["level"] for a in out["alarms"]], key=lambda x: {"高": 0, "中": 1, "低": 2}[x])

    def test_alarm_words_reported_by_analyze(self):
        import sentiment
        r = sentiment.analyze("该公司被立案调查并处罚")
        assert r["alarm"] and r["alarm_words"]

    def test_aggregate_exposes_keywords(self):
        import metrics
        m = metrics.aggregate(_channels(), keywords=["品牌X"])
        assert m["keywords"]["monitored"][0]["keyword"] == "品牌X"
        assert m["sentiment"]["alarms"]


# ================ 趋势口径 ================
class TestTrendScope:
    def test_saved_cov_rate_excludes_ai(self, tmp_path):
        import metrics
        import storage
        rd = _run_data()
        rd["metrics"] = metrics.aggregate(rd["channels"])
        db = str(tmp_path / "v19.db")
        storage.save_run(rd, db_path=db)
        h = storage.history("TV19", db_path=db)
        # 非 AI 层 1 个有效渠道且命中；AI 层不计入分母
        assert h[-1]["cov_rate"] == rd["metrics"]["spread_score"]["cov_rate"] == 1.0


# ================ 多格式导出 ================
class TestExporters:
    def test_export_all_creates_six_files(self, tmp_path):
        import metrics
        import results_exporter as rexp
        rd = _run_data()
        rd["metrics"] = metrics.aggregate(rd["channels"], keywords=rd["target"]["keywords"])
        paths = rexp.export_all(rd, str(tmp_path), suffix="v19", log=lambda m: None)
        assert set(paths) == set(rexp.ALL_FORMATS)
        for path in paths.values():
            assert os.path.getsize(path) > 20, path
        assert os.path.basename(paths["json"]) == "PR-GEO分析结果_v19.json"

    def test_json_is_full_machine_readable(self, tmp_path):
        import metrics
        import results_exporter as rexp
        rd = _run_data()
        rd["metrics"] = metrics.aggregate(rd["channels"], keywords=["品牌X"])
        path = rexp.export_all(rd, str(tmp_path), suffix="j", formats="json")["json"]
        data = json.loads(open(path, encoding="utf-8").read())
        assert data["schema"] == "pr-geo-monitor/1.9"
        assert data["metrics"]["keywords"]["monitored"]
        assert data["metrics"]["sentiment"]["alarms"]
        assert data["scope"]["分析维度"]
        assert data["analysis_files"]["json"].endswith("PR-GEO分析结果_j.json")

    def test_csv_headers_encoding_and_formula_safety(self, tmp_path):
        import metrics
        import results_exporter as rexp
        rd = _run_data()
        rd["channels"][0]["items"][0]["title"] = "=HYPERLINK(\"evil\")"
        rd["metrics"] = metrics.aggregate(rd["channels"], keywords=["品牌X", "品牌Y"])
        paths = rexp.export_all(rd, str(tmp_path), suffix="c", formats="keyword,alarm,trend,geo_decay,coverage")
        with open(paths["alarm"], encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        assert rows[0][0] == "预警级别" and len(rows) >= 2
        assert any(r[2].startswith("'=HYPERLINK") for r in rows)
        with open(paths["trend"], encoding="utf-8-sig", newline="") as f:
            trend = list(csv.reader(f))
        assert trend[0] == ["轮次", "日期", "收录率(非AI)", "国内GEO命中率", "提及数", "负面数"]
        with open(paths["geo_decay"], encoding="utf-8-sig", newline="") as f:
            assert len(list(csv.reader(f))) == 3
        with open(paths["coverage"], encoding="utf-8-sig", newline="") as f:
            assert len(list(csv.reader(f))) == 3
        with open(paths["keyword"], encoding="utf-8-sig", newline="") as f:
            kw_rows = list(csv.reader(f))
        assert {"监控词", "高频词", "共现", "覆盖率"} <= {r[0] for r in kw_rows}

    def test_formats_selection_and_failure_isolation(self, tmp_path, monkeypatch):
        import metrics
        import results_exporter as rexp
        rd = _run_data()
        rd["metrics"] = metrics.aggregate(rd["channels"])
        assert rexp.export_all(rd, str(tmp_path), suffix="n", formats="none") == {}
        monkeypatch.setattr(rexp, "export_keyword_csv", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
        paths = rexp.export_all(rd, str(tmp_path), suffix="p", formats="json,keyword,alarm")
        assert set(paths) == {"json", "alarm"}

    def test_excel_has_analysis_sheets_and_columns(self, tmp_path):
        import excel_exporter
        import metrics
        rd = _run_data()
        rd["metrics"] = metrics.aggregate(rd["channels"], keywords=["品牌X"])
        out = str(tmp_path / "v19.xlsx")
        excel_exporter.export_excel(rd, out)
        from openpyxl import load_workbook
        wb = load_workbook(out)
        assert {"总览", "覆盖矩阵", "全量明细", "GEO评分卡", "关键词分析", "负面预警",
                "趋势数据", "GEO衰减"} <= set(wb.sheetnames)
        assert "预警级别" in [c.value for c in wb["全量明细"][1]]
        assert "深度分" not in [c.value for c in wb["GEO评分卡"][1]]  # 表头为“回答深度分”
        assert "回答深度分" in [c.value for c in wb["GEO评分卡"][1]]
        assert wb["负面预警"].max_row >= 2

    def test_word_report_formulas_and_keyword_section(self, tmp_path):
        import metrics
        import word_report
        from docx import Document
        import base64
        rd = _run_data()
        rd["metrics"] = metrics.aggregate(rd["channels"], keywords=["品牌X"])
        pie = tmp_path / "pie.png"
        pie.write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="))
        rd["charts"] = {"sentiment_pie": str(pie)}
        out = str(tmp_path / "v19.docx")
        word_report.build_report(rd, out)
        text = "\n".join(p.text for p in Document(out).paragraphs)
        assert "×35" in text and "情感健康度" in text
        assert "关键事实覆盖率×25" in text and "回答深度×10" in text
        assert "监控关键词统计" in text
        assert "图4 提及内容情感分布" in text and "图5 AI 平台" not in text  # 无 geo_score 图时不渲染


# ================ CLI 与流程集成 ================
class TestCLIIntegration:
    def test_export_and_refresh_flags_parse(self, monkeypatch):
        import run as run_mod
        captured = {}

        def fake_full(args):
            captured["formats"] = args.analysis_formats

        monkeypatch.setattr(run_mod, "cmd_full", fake_full)
        monkeypatch.setattr(sys, "argv", ["run.py", "full", "--url", "https://e.com/a",
                                          "--analysis-formats", "alarm,trend"])
        run_mod.main()
        assert captured["formats"] == "alarm,trend"

    def test_schedule_passes_refresh_ai(self, monkeypatch):
        import run as run_mod
        import scheduler
        import input_loader
        monkeypatch.setattr(input_loader, "fetch_article",
                            lambda u, timeout=25: ("测试标题", "正文", "example.com"))
        seen = {}

        def fake_collect(target, **kw):
            seen.update(kw)
            return [], None

        monkeypatch.setattr(run_mod, "_collect", fake_collect)
        monkeypatch.setattr(run_mod, "_finalize", lambda rd, a: rd)
        monkeypatch.setattr(run_mod, "_log", lambda m: None)
        monkeypatch.setattr(scheduler, "run_loop", lambda job, **kw: job())
        ns = SimpleNamespace(target_id="", url="https://e.com", title=None, content=None,
                             keywords=None, media=None, date=None, input_file=None,
                             cron="0 9 * * *", max_rounds=1, platforms="", social_mode="auto",
                             regions="", refresh_ai=True)
        run_mod.cmd_schedule(ns)
        assert seen["refresh_ai"] is True

    def test_finalize_writes_all_analysis_files(self, tmp_path, monkeypatch):
        import run as run_mod
        monkeypatch.setenv("PR_GEO_OUT_DIR", str(tmp_path))
        monkeypatch.setattr(run_mod, "OUT_DIR", str(tmp_path))
        monkeypatch.setattr(run_mod, "_log", lambda m: None)
        rd = _run_data()
        out = run_mod._finalize(rd, SimpleNamespace(analysis_formats="all"))
        assert set(out["analysis_files"]) == set(__import__("results_exporter").ALL_FORMATS)
        assert os.path.getsize(out["word_path"]) > 1000
        assert os.path.getsize(out["excel_path"]) > 1000
        for path in out["analysis_files"].values():
            assert os.path.isfile(path)


# ================ 文档与交付闸 ================
class TestDocs:
    def test_analysis_dimensions_reference_exists(self):
        path = os.path.join(ROOT, "references", "analysis_dimensions.md")
        assert os.path.isfile(path)
        text = open(path, encoding="utf-8").read()
        for token in ("关键词", "情感", "趋势", "负面预警", "CSV", "JSON"):
            assert token in text

    def test_no_nonexistent_history_flag_in_scripts(self):
        scripts = os.path.join(ROOT, "scripts")
        for name in os.listdir(scripts):
            if not name.endswith(".py"):
                continue
            text = open(os.path.join(scripts, name), encoding="utf-8").read()
            assert "--history" not in text, f"{name} 仍推荐不存在的 --history 参数"

    def test_skill_declares_v19_exports(self):
        skill = open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8").read()
        assert "PR-GEO分析结果_" in skill and "PR-GEO负面预警_" in skill
        assert "v1.9" in skill
