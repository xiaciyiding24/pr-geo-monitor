# -*- coding: utf-8 -*-
"""test_v12_channels.py — v1.2：渠道数量查询命令（channels）+ schedule 参数透传修复。

全离线：不发网络请求、不驱动浏览器。
"""
import argparse

import _base  # noqa: F401


def _ns(**kw):
    ns = argparse.Namespace()
    for k, v in kw.items():
        setattr(ns, k, v)
    return ns


class TestChannelInventory:
    def test_counts_match_registries(self):
        import run as run_mod
        import registry_media
        import registry_social
        import registry_ai
        inv = run_mod.channel_inventory()
        assert len(inv["search"]) == 4
        assert len(inv["tier1"]) == len(registry_media.TIER1_NATIONAL)
        assert len(inv["tier2"]) == len(registry_media.TIER2_FINANCE)
        assert len(inv["social"]) == len(registry_social.SOCIAL_PLATFORMS)
        assert len(inv["ai"]) == len(registry_ai.AI_PLATFORMS)

    def test_total_is_sum_of_layers(self):
        import run as run_mod
        c = run_mod.channel_counts()
        assert c["total"] == c["search"] + c["tier1"] + c["tier2"] + c["regional"] + c["social"] + c["ai"]
        # v1.7: 4 引擎 + 15 权威 + 52 财经 + 27 地区 + 10 自媒体 + 16 AI = 124
        assert c["total"] == 124
        # 默认采集口径（核心层）：97
        assert c["total"] - c["regional"] == 97

    def test_every_channel_has_name(self):
        import run as run_mod
        for layer, items in run_mod.channel_inventory().items():
            for c in items:
                assert c.get("name"), f"{layer} 渠道缺 name：{c}"


class TestCmdChannels:
    def test_summary_output(self, capsys):
        import run as run_mod
        run_mod.cmd_channels(_ns(layer="all", detail=False, json=False))
        out = capsys.readouterr().out
        # v1.7: 121 -> 124
        assert "合计 124 个渠道" in out
        assert "默认采集口径 97 个" in out
        assert "新华网" in out and "抖音" in out and "Kimi" in out

    def test_layer_filter(self, capsys):
        import run as run_mod
        run_mod.cmd_channels(_ns(layer="tier1", detail=False, json=False))
        out = capsys.readouterr().out
        assert "全国权威媒体】15 个" in out
        assert "抖音" not in out  # 其他层不出现

    def test_detail_shows_method_and_domains(self, capsys):
        import run as run_mod
        run_mod.cmd_channels(_ns(layer="social", detail=True, json=False))
        out = capsys.readouterr().out
        assert "wb_insite" in out and "sogou_wechat" in out
        run_mod.cmd_channels(_ns(layer="tier2", detail=True, json=False))
        out2 = capsys.readouterr().out
        assert "cs.com.cn" in out2

    def test_json_mode(self, capsys):
        import json as _json
        import run as run_mod
        run_mod.cmd_channels(_ns(layer="all", detail=True, json=True))
        payload = _json.loads(capsys.readouterr().out)
        # v1.7: 121 -> 124, 13 -> 16
        assert payload["counts"]["total"] == 124
        assert len(payload["channels"]["ai"]) == 16

    def test_check_env_shows_channel_counts(self, capsys):
        import run as run_mod
        run_mod.cmd_check_env(_ns())
        out = capsys.readouterr().out
        # v1.7: 94 -> 97
        assert "可监控渠道: 核心 97 个" in out
        assert "地区主流媒体 27 家" in out


class TestScheduleFlagPassthrough:
    """v1.2 bug 修复：schedule 曾把 --skip-ai 等参数全部丢弃。"""

    def test_job_passes_all_flags(self, monkeypatch, tmp_path):
        import run as run_mod
        import scheduler
        captured = {}

        def fake_collect(target, skip_ai=False, only_ai=False, platforms=None,
                         use_playwright=True, social_mode="auto", regions=None):
            captured.update(skip_ai=skip_ai, only_ai=only_ai, platforms=platforms,
                            use_playwright=use_playwright, social_mode=social_mode,
                            regions=regions)
            return [], None

        monkeypatch.setattr(run_mod, "_collect", fake_collect)
        monkeypatch.setattr(run_mod, "_finalize", lambda rd, a: rd)
        monkeypatch.setattr(run_mod, "_log", lambda m: None)
        monkeypatch.setattr(scheduler, "run_loop",
                            lambda job, cron_expr=None, max_rounds=None, log=None: job())

        ns = _ns(target_id="", url=None, title="测试稿件标题", content="正文", keywords="测试",
                 media=None, date=None, input_file=None,
                 skip_ai=True, only_ai=False, no_playwright=True,
                 platforms="kimi,doubao", social_mode="baidu",
                 cron="0 9 * * *", max_rounds=1)
        run_mod.cmd_schedule(ns)
        assert captured["skip_ai"] is True
        assert captured["only_ai"] is False
        assert captured["platforms"] == ["kimi", "doubao"]
        assert captured["use_playwright"] is False
        assert captured["social_mode"] == "baidu"
        assert captured["regions"] is None

    def test_job_defaults_when_flags_absent(self, monkeypatch, tmp_path):
        """旧式参数缺失时不抛错，走默认值（与 v1.1 行为一致）。"""
        import run as run_mod
        import scheduler
        captured = {}

        def fake_collect(target, skip_ai=False, only_ai=False, platforms=None,
                         use_playwright=True, social_mode="auto", regions=None):
            captured.update(skip_ai=skip_ai, platforms=platforms, social_mode=social_mode,
                            regions=regions)
            return [], None

        monkeypatch.setattr(run_mod, "_collect", fake_collect)
        monkeypatch.setattr(run_mod, "_finalize", lambda rd, a: rd)
        monkeypatch.setattr(run_mod, "_log", lambda m: None)
        monkeypatch.setattr(scheduler, "run_loop",
                            lambda job, cron_expr=None, max_rounds=None, log=None: job())

        ns = _ns(target_id="", url=None, title="测试稿件标题", content=None, keywords=None,
                 cron="0 9 * * *", max_rounds=1)  # 无 --platforms 等新参数
        run_mod.cmd_schedule(ns)
        assert captured["skip_ai"] is False
        assert captured["platforms"] is None
        assert captured["social_mode"] == "auto"
        assert captured["regions"] is None
