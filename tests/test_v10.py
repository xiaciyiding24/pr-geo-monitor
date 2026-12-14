# -*- coding: utf-8 -*-
"""test_v10.py — v1.0 版本防回归：全管线端到端（全 mock，无网络无浏览器）+ 关键防错点回归。"""
import json
import os

import _base  # noqa: F401


TITLE = "为中证1000插上增强的翅膀 解锁工银中证1000指数增强超额密码"
CONTENT = ("工银中证1000指数增强基金持有人户数相较2024年末增长357.57%。自2024年9月24日截至2026年4月8日，"
           "中证1000指数期间涨幅达78.02%。截至2026年3月底，A类累计净值增长率达45.67%。"
           "工银瑞信指数及量化投资部秉承多因子、多模型、多策略协同创造超额收益的投资理念。") * 3


def _mk_target():
    import input_loader
    return input_loader.build_target(title=TITLE, content=CONTENT,
                                     keywords="中证1000,工银瑞信,指数增强")


def _mock_all(monkeypatch, tmp_path):
    """把全管线所有网络/浏览器依赖替换为离线 mock（统一在 engine_search 模块打一份规范 mock）。"""
    import engine_search
    import media_searcher
    import social_searcher
    import readcounts

    def fake_baidu_search(q, want_top=20):
        if "site:" in q:
            if "mp.weixin" in q:
                return [{"title": TITLE, "url": "https://mp.weixin.qq.com/s/wx1"}]
            return []
        return [{"title": TITLE, "url": "https://www.bjd.com.cn/a.html"}]

    monkeypatch.setattr(engine_search, "baidu_search", fake_baidu_search)
    monkeypatch.setattr(engine_search, "resolve_baidu_link", lambda u, timeout=12: u)
    monkeypatch.setattr(engine_search, "sogou_web_check", lambda q, t="": ([], "", 0.0))
    monkeypatch.setattr(engine_search, "so360_check", lambda q, t="": ([], "", 0.0))

    def fake_site_check(q, domains, target_title=""):
        for d in domains:
            if d == "cs.com.cn":
                return ([{"title": TITLE, "url": "https://www.cs.com.cn/x.html", "similarity": 1.0}], 0.1)
            if d == "mp.weixin.qq.com":
                return ([{"title": TITLE, "url": "https://mp.weixin.qq.com/s/wx1", "similarity": 1.0}], 0.1)
        return [], 0.1

    monkeypatch.setattr(engine_search, "baidu_site_check", fake_site_check)
    monkeypatch.setattr(media_searcher, "site_search", lambda media, q, want=8: [])
    monkeypatch.setattr(media_searcher, "polite_sleep", lambda a=1, b=2: None)
    monkeypatch.setattr(social_searcher, "polite_sleep", lambda a=1, b=2: None)

    monkeypatch.setattr(social_searcher, "weibo_check",
                        lambda t, want=10: ([{"title": TITLE, "url": "https://m.weibo.cn/detail/1",
                                               "author": "博主", "reposts": 2, "comments": 3,
                                               "likes": 8, "rank": 1, "similarity": 1.0}], "命中1条"))
    monkeypatch.setattr(social_searcher, "bilibili_check", lambda t, want=10: ([], "未命中"))

    monkeypatch.setattr(readcounts, "probe", lambda u: None)
    import metadata  # 隔离发布时间探测：避免对命中条目 URL 真实联网
    monkeypatch.setattr(metadata, "enrich_item",
                        lambda u, timeout=15: {"pub_date": "", "title": ""})
    import wb as wb_mod

    class DeadWB:
        def ping(self):
            return False

    monkeypatch.setattr(wb_mod, "WebBridge", lambda *a, **k: DeadWB())
    import time as _t
    monkeypatch.setattr(_t, "sleep", lambda s: None)
    import common
    monkeypatch.setattr(common, "polite_sleep", lambda a=1, b=2: None)


class TestEndToEnd:
    def test_full_pipeline_offline(self, tmp_path, monkeypatch):
        """全管线：采集→分析→图表→报告→Excel→入库，全程 mock。"""
        _mock_all(monkeypatch, tmp_path)
        import run as run_mod

        target = _mk_target()
        channels, _wb = run_mod._collect(target, skip_ai=True, use_playwright=False)
        assert len(channels) >= 4  # 4 引擎 + 36 媒体 + 10 自媒体 - ai
        assert len([c for c in channels if c["group"] == "tier1"]) == 15
        assert len([c for c in channels if c["group"] == "tier2"]) == 52  # v1.6 财经名单补全（22→52）
        assert len([c for c in channels if c["group"] == "social"]) == 10

        run_data = {"target": target, "channels": channels, "created_at": "2026-08-25T12:00:00"}

        import sentiment
        import metrics
        sentiment.enrich_channel_items(run_data["channels"])
        run_data["metrics"] = metrics.aggregate(run_data["channels"])
        assert run_data["metrics"]["spread"]["total_mentions"] >= 3

        import storage
        db = str(tmp_path / "e2e.db")
        monkeypatch.setattr(storage, "DB_PATH", db)
        run_data["run_id"] = storage.save_run(run_data)
        assert storage.history(target["id"], db_path=db)

        import charts
        run_data["charts"] = charts.generate_all(run_data["metrics"], str(tmp_path / "ch"))

        import strategy
        run_data["strategy"] = strategy.build_strategy(run_data)
        assert run_data["strategy"]

        import word_report
        out = str(tmp_path / "e2e.docx")
        word_report.build_report(run_data, out)
        assert os.path.getsize(out) > 20000

        import excel_exporter
        xout = str(tmp_path / "e2e.xlsx")
        assert excel_exporter.export_excel(run_data, xout)

    def test_collect_with_ai_skipped_channels(self, tmp_path, monkeypatch):
        """webbridge 不可用时：13 家 AI 全部标 skipped，不中断。"""
        _mock_all(monkeypatch, tmp_path)
        import run as run_mod
        monkeypatch.setattr(run_mod, "_log", lambda m: None)

        class DeadWB:
            def ping(self):
                return False

        import wb as wb_mod
        monkeypatch.setattr(wb_mod, "WebBridge", lambda: DeadWB())
        target = _mk_target()
        channels, wbc = run_mod._collect(target, skip_ai=False, use_playwright=False)
        ai = [c for c in channels if c["group"] == "ai"]
        # v1.7: 13 -> 16 platforms
        assert len(ai) == 16
        assert all(c["status"] == "skipped" for c in ai)
        assert any("webbridge" in c["note"] for c in ai)

    def test_collect_only_ai_mode(self, tmp_path, monkeypatch):
        _mock_all(monkeypatch, tmp_path)
        import run as run_mod
        monkeypatch.setattr(run_mod, "_log", lambda m: None)
        target = _mk_target()
        channels, _ = run_mod._collect(target, only_ai=True)
        assert all(c["group"] == "ai" for c in channels)


class TestRegressionGuards:
    """历史坑防回归（详见 references/word_report_spec.md）。"""

    def test_control_char_never_reaches_docx(self, tmp_path):
        import word_report
        from docx import Document
        rd = {"target": {"title": "标\x0c题", "url": "", "media": "", "date": "", "keywords": [],
                         "key_facts": ["带\x0b控制符的事实"], "fingerprints": []},
              "channels": [], "metrics": {"groups": {}, "geo": {"cn": {}, "intl": {}},
                                          "spread": {"total_mentions": 0, "per_group": {}, "reads_top": []},
                                          "health": [], "sentiment": {"distribution": {}, "alarms": []},
                                          "matrix": []},
              "charts": {}, "strategy": [], "history": []}
        out = str(tmp_path / "ctrl.docx")
        word_report.build_report(rd, out)
        Document(out)  # 能重新打开即未产生非法 XML

    def test_judge_variant_number_never_true(self):
        """通稿变体数字错误绝不判 true（2026-08 元宝 78.02→52.6 案例）。"""
        import ai_prober
        v = ai_prober.judge_hit(
            "找到了相关报道《中证1000指数增强解读》：期间涨幅达52.6%，净值增长率33%。",
            {"title": TITLE, "key_facts": ["期间涨幅达78.02%", "净值增长率达45.67%"]})
        assert v["status"] != "true"

    def test_channels_none_platform_documented(self):
        import registry_social
        p = registry_social.get_platform("channels")
        assert p["method"] == "none"
        assert "人工" in p["note"]  # 必须建议人工复查，不得静默

    def test_wx_reads_honest_none(self):
        import readcounts
        r = readcounts.probe("https://mp.weixin.qq.com/s/xyz")
        assert r["reads"] is None and "登录态" in r["note"]

    def test_link_dedup_within_document(self):
        """同文档重复 URL 只建一条 hyperlink relationship（v1.8 起由 python-docx 去重，
        进程级 LINK_CACHE 已删除——它会让第二份 docx 复用第一份的 rId）。"""
        import doc_style as ds
        from docx import Document
        doc = Document()
        ds.add_hyperlink(doc.add_paragraph(), "a", "https://x.com/1")
        ds.add_hyperlink(doc.add_paragraph(), "b", "https://x.com/1")
        ext = [r for r in doc.part.rels.values() if r.reltype.endswith("hyperlink")]
        assert len(ext) == 1


class TestCliSmoke:
    def test_check_env_runs(self, capsys):
        import run as run_mod
        run_mod.cmd_check_env(argparse_ns())

    def test_history_empty(self, capsys, tmp_path, monkeypatch):
        import storage
        monkeypatch.setattr(storage, "DB_PATH", str(tmp_path / "h.db"))
        import run as run_mod
        run_mod.cmd_history(argparse_ns(target_id="NOPE"))
        out = capsys.readouterr().out
        assert "暂无" in out


def argparse_ns(**kw):
    import argparse
    ns = argparse.Namespace()
    for k, v in kw.items():
        setattr(ns, k, v)
    return ns
