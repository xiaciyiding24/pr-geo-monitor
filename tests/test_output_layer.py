# -*- coding: utf-8 -*-
"""test_output_layer.py — Excel/存储/策略/图表/调度测试。全部离线。"""
import json
import os

import _base  # noqa: F401


def _run_data():
    return {
        "run_id": "RTEST1", "created_at": "2026-08-25T10:00:00",
        "target": {"id": "T1", "title": "标题X", "url": "https://e.com/a", "media": "M",
                   "date": "2026-08-25", "keywords": ["k1"]},
        "channels": [
            {"channel_id": "baidu", "channel_name": "百度", "group": "search", "status": "hit",
             "items": [{"title": "标题X", "url": "https://e.com/r", "similarity": 1.0,
                        "sentiment": {"label": "positive", "score": 0.5, "keywords": [], "alarm": False}}],
             "note": "", "elapsed": 1},
            {"channel_id": "ai:kimi", "channel_name": "Kimi", "group": "ai", "region": "cn",
             "status": "hit", "items": [], "note": "", "elapsed": 1},
        ],
        "metrics": None,
    }


class TestStorage:
    def test_save_and_history(self, tmp_path):
        import storage
        import metrics as m
        rd = _run_data()
        __import__("sentiment").enrich_channel_items(rd["channels"])
        rd["metrics"] = m.aggregate(rd["channels"])
        db = str(tmp_path / "t.db")
        rid = storage.save_run(rd, db_path=db)
        assert rid
        h = storage.history("T1", db_path=db)
        assert len(h) == 1 and h[0]["cov_rate"] > 0

    def test_diff_last(self, tmp_path):
        import storage
        import metrics as m
        db = str(tmp_path / "t.db")
        for i in range(2):
            rd = _run_data()
            rd["run_id"] = f"R{i}"
            __import__("sentiment").enrich_channel_items(rd["channels"])
            rd["metrics"] = m.aggregate(rd["channels"])
            storage.save_run(rd, db_path=db)
        d = storage.diff_last("T1", "R1", db_path=db)
        assert d  # 两轮可对比

    def test_diff_first_round_empty(self, tmp_path):
        import storage
        import metrics as m
        db = str(tmp_path / "t.db")
        rd = _run_data()
        __import__("sentiment").enrich_channel_items(rd["channels"])
        rd["metrics"] = m.aggregate(rd["channels"])
        storage.save_run(rd, db_path=db)
        assert storage.diff_last("T1", rd["run_id"], db_path=db) == {}

    def test_new_channel_diff(self, tmp_path):
        import storage
        import metrics as m
        db = str(tmp_path / "t.db")
        # 第1轮：kimi 未命中
        rd = _run_data()
        rd["channels"][1]["status"] = "miss"
        __import__("sentiment").enrich_channel_items(rd["channels"])
        rd["metrics"] = m.aggregate(rd["channels"])
        storage.save_run(rd, db_path=db)
        # 第2轮：kimi 命中 → 新增渠道
        rd2 = _run_data()
        rd2["run_id"] = "R2"
        __import__("sentiment").enrich_channel_items(rd2["channels"])
        rd2["metrics"] = m.aggregate(rd2["channels"])
        storage.save_run(rd2, db_path=db)
        added = storage.new_channel_diff("T1", db_path=db)
        assert "Kimi" in added


class TestExcel:
    def test_export(self, tmp_path):
        import excel_exporter
        import metrics as m
        rd = _run_data()
        __import__("sentiment").enrich_channel_items(rd["channels"])
        rd["metrics"] = m.aggregate(rd["channels"])
        out = str(tmp_path / "x.xlsx")
        assert excel_exporter.export_excel(rd, out) == out
        assert os.path.getsize(out) > 3000

    def test_excel_content(self, tmp_path):
        from openpyxl import load_workbook
        import excel_exporter
        import metrics as m
        rd = _run_data()
        __import__("sentiment").enrich_channel_items(rd["channels"])
        rd["metrics"] = m.aggregate(rd["channels"])
        out = str(tmp_path / "y.xlsx")
        excel_exporter.export_excel(rd, out)
        wb = load_workbook(out)
        # v1.3：新增 GEO 评分卡 sheet（存在可评分 AI 平台时创建）
        assert {"总览", "覆盖矩阵", "全量明细"} <= set(wb.sheetnames)
        if rd["metrics"].get("geo_scores"):
            assert "GEO评分卡" in wb.sheetnames
        ws3 = wb["全量明细"]
        assert ws3.max_row >= 2


class TestStrategy:
    def test_strategy_with_gaps(self):
        import strategy
        rd = _run_data()
        rd["metrics"] = {"groups": {"tier1": {"rate": 0.2, "hit": 1, "partial": 0, "effective": 5,
                                              "total": 15, "miss": 4, "error": 0, "skipped": 10,
                                              "label": "全国权威媒体"}},
                         "geo": {"cn": {"tested": 9, "hit": 2, "partial": 1, "miss": 6,
                                        "error": 0, "skipped": 0, "hit_rate": 0.33},
                                 "gaps": ["通义千问", "纳米AI"]},
                         "sentiment": {"alarms": [{"channel": "微博", "title": "投诉帖",
                                                   "url": "u", "keywords": ["投诉"]}]},
                         "spread": {}}
        rd["channels"] = [{"group": "tier1", "channel_name": "人民网", "status": "miss"}] + \
                         [{"group": "ai", "channel_name": n, "status": "miss"} for n in ["通义千问", "纳米AI"]]
        out = strategy.build_strategy(rd)
        prios = [s["priority"] for s in out]
        assert "P0" in prios  # 有负面预警
        assert "P1" in prios  # GEO 缺口
        geo_s = next(s for s in out if s["priority"] == "P1")
        assert any("JSON-LD" in a or "llms.txt" in a for a in geo_s["actions"])

    def test_strategy_no_issues_still_has_retest(self):
        import strategy
        rd = _run_data()
        rd["metrics"] = {"groups": {}, "geo": {"cn": {}, "gaps": []},
                         "sentiment": {"alarms": []}, "spread": {}}
        out = strategy.build_strategy(rd)
        assert any("复测" in s["title"] for s in out)


class TestCharts:
    def test_generate_all(self, tmp_path):
        import charts
        m = {"groups": {"search": {"label": "搜索引擎", "rate": 0.5, "effective": 2, "total": 4,
                                   "hit": 1, "partial": 0, "miss": 1, "error": 0, "skipped": 2}},
             "geo": {"cn": {"hit": 2, "partial": 1, "miss": 3, "error": 1, "skipped": 2},
                     "intl": {"hit": 0, "partial": 0, "miss": 0, "error": 1, "skipped": 3}},
             "sentiment": {"distribution": {"positive": 3, "neutral": 5, "negative": 1}},
             "spread": {"per_group": {"search": 3}, "reads_top": [], "total_mentions": 3}}
        c = charts.generate_all(m, str(tmp_path))
        assert "coverage_bar" in c and os.path.exists(c["coverage_bar"])
        assert "geo_matrix" in c and os.path.exists(c["geo_matrix"])
        assert "sentiment_pie" in c and os.path.exists(c["sentiment_pie"])

    def test_trend_needs_history(self, tmp_path):
        import charts
        h = [{"date": "2026-08-20", "cov_rate": 0.3, "geo_rate": 0.2},
             {"date": "2026-08-25", "cov_rate": 0.5, "geo_rate": 0.4}]
        p = charts.trend_line(h, str(tmp_path / "t.png"))
        assert p and os.path.exists(p)
        assert charts.trend_line([h[0]], str(tmp_path / "t2.png")) is None

    def test_font_setup_idempotent(self):
        import charts
        f1 = charts.setup_font()
        f2 = charts.setup_font()
        assert f1 == f2


class TestScheduler:
    def test_health_written(self, tmp_path, monkeypatch):
        import scheduler
        monkeypatch.setattr(scheduler, "HEALTH_PATH", str(tmp_path / "h.json"))
        calls = {"n": 0}

        def job():
            calls["n"] += 1
            raise RuntimeError("boom") if calls["n"] == 1 else None
        # 跑一轮失败 + 退避0分钟后成功一轮 → 退出
        monkeypatch.setattr("time.sleep", lambda s: None)

        import time as _t
        orig_sleep = _t.sleep
        monkeypatch.setattr(_t, "sleep", lambda s: None)
        monkeypatch.setattr(scheduler, "_next_sleep_minutes", lambda c: 0)
        scheduler.run_loop(job, cron_expr="* * * * *", max_rounds=2, log=lambda m: None)
        assert os.path.exists(scheduler.HEALTH_PATH)
        with open(scheduler.HEALTH_PATH, encoding="utf-8") as f:
            d = json.loads(f.read())
        assert d["rounds"] >= 1

    def test_next_sleep_fallback(self):
        import scheduler
        # 无 croniter 环境兜底 60 分钟
        assert scheduler._next_sleep_minutes("bad") >= 1


class TestCleanup:
    def test_cleanup_removes_pycache(self, tmp_path):
        import cleanup_cache
        d = tmp_path / "scripts" / "__pycache__"
        d.mkdir(parents=True)
        (d / "x.cpython-311.pyc").write_bytes(b"")
        monkey_root = str(tmp_path)
        orig = cleanup_cache.ROOT
        cleanup_cache.ROOT = monkey_root
        try:
            cleanup_cache.clean()
        finally:
            cleanup_cache.ROOT = orig
        assert not d.exists()

    def test_purge_shots_and_charts_keeps_reports_and_db(self, tmp_path):
        """--shots --output 语义：截图/图表清空，报告与 monitor.db 保留。"""
        import cleanup_cache
        shots = tmp_path / "data" / "shots"
        (shots / "social").mkdir(parents=True)
        (shots / "kimi_1.png").write_bytes(b"x")
        (shots / "social" / "douyin_1.png").write_bytes(b"x")
        out = tmp_path / "data" / "output"
        (out / "charts_R1").mkdir(parents=True)
        (out / "charts_R1" / "coverage_bar.png").write_bytes(b"x")
        (out / "报告.docx").write_bytes(b"x")
        db = tmp_path / "data" / "monitor.db"
        db.write_bytes(b"x")
        orig = cleanup_cache.ROOT
        cleanup_cache.ROOT = str(tmp_path)
        try:
            n = cleanup_cache.purge_artifacts(shots=True, output_charts=True)
        finally:
            cleanup_cache.ROOT = orig
        assert n == 4  # social 目录 + kimi_1.png + charts_R1 + 清空后的 shots 目录本身
        assert not shots.exists(), "空目录要一并移除：留着它 --check 会一直报运行产物残留"
        assert out.exists()  # 还有报告，不能顺手删目录
        assert not (shots / "kimi_1.png").exists()
        assert not (out / "charts_R1").exists()
        assert (out / "报告.docx").exists() and db.exists()

    def test_purge_all_removes_reports_but_keeps_db(self, tmp_path):
        import cleanup_cache
        out = tmp_path / "data" / "output"
        out.mkdir(parents=True)
        (out / "报告.docx").write_bytes(b"x")
        (out / "明细.xlsx").write_bytes(b"x")
        db = tmp_path / "data" / "monitor.db"
        db.write_bytes(b"x")
        orig = cleanup_cache.ROOT
        cleanup_cache.ROOT = str(tmp_path)
        try:
            cleanup_cache.purge_artifacts(shots=True, output_charts=True, reports=True)
        finally:
            cleanup_cache.ROOT = orig
        assert not (out / "报告.docx").exists() and not (out / "明细.xlsx").exists()
        assert db.exists()  # 默认绝不删历史库

    def test_check_detects_residue(self, tmp_path):
        """--check 模式：能扫出 __pycache__/.pyc 残留（不清理）。"""
        import cleanup_cache
        d = tmp_path / "scripts" / "__pycache__"
        d.mkdir(parents=True)
        (d / "x.cpython-311.pyc").write_bytes(b"")
        (tmp_path / "loose.pyc").write_bytes(b"")
        orig = cleanup_cache.ROOT
        cleanup_cache.ROOT = str(tmp_path)
        try:
            found = cleanup_cache.check()
        finally:
            cleanup_cache.ROOT = orig
        assert len(found) == 3  # __pycache__ 目录 + 其中 .pyc + 散落 loose.pyc
        assert d.exists()  # check 只扫不删
        assert (tmp_path / "loose.pyc").exists()

    def test_check_clean_returns_empty(self, tmp_path):
        import cleanup_cache
        (tmp_path / "scripts").mkdir(parents=True)
        orig = cleanup_cache.ROOT
        cleanup_cache.ROOT = str(tmp_path)
        try:
            assert cleanup_cache.check() == []
        finally:
            cleanup_cache.ROOT = orig

    def test_repo_delivery_guard_no_cache_residue(self):
        """交付守卫：仓库内不得有 .pyc/__pycache__/.pytest_cache（上传平台禁二进制）。"""
        import cleanup_cache
        assert cleanup_cache.check() == [], \
            "发现缓存残留，交付前请执行：py -3.11 scripts/cleanup_cache.py"
