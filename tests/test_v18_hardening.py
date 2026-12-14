# -*- coding: utf-8 -*-
"""test_v18_hardening.py — v1.8 加固专项（全部离线，网络原语一律 mock）。

覆盖四条主线：
1. 传输层：TLS 默认真实校验、瞬态失败有界退避、deflate/gzip 与编码回退、原子写
2. 结论层：通道没跑通一律 error，绝不落成"未收录"（本工具唯一输出，假阴性最伤）
3. 数据层：历史/趋势取最近 N 轮、新增命中按 id 比对、run_id 不再同秒相撞、
   关键词三形态（list / JSON 串 / 逗号串）都能正确解析
4. 呈现层：docx 超链接 rId 各文档自持、Excel 不把网页文本当公式、情感词典不重复计分
"""
import gzip
import io
import json
import os
import ssl
import urllib.error
import urllib.request
import zlib

import _base  # noqa: F401
import common
import pytest


# ================ 一、TLS：默认校验，放行必须显式 ================
class TestTls:
    def test_default_context_verifies(self):
        if common._env_on("PR_GEO_INSECURE_TLS"):
            pytest.skip("运行环境显式设了 PR_GEO_INSECURE_TLS，默认校验断言不适用")
        assert common.CTX.verify_mode == ssl.CERT_REQUIRED
        assert common.CTX.check_hostname is True

    def test_unverified_only_via_helper(self):
        assert common.CTX_UNVERIFIED.verify_mode == ssl.CERT_NONE
        assert common.build_context(verify=False).verify_mode == ssl.CERT_NONE

    @pytest.mark.parametrize("raw", ["1", "TRUE", "yes", "on"])
    def test_insecure_flag_parsing(self, raw, monkeypatch):
        monkeypatch.setenv("PR_GEO_INSECURE_TLS", raw)
        assert common._env_on("PR_GEO_INSECURE_TLS") is True

    @pytest.mark.parametrize("raw", ["", "0", "no", "  "])
    def test_insecure_flag_off(self, raw, monkeypatch):
        monkeypatch.setenv("PR_GEO_INSECURE_TLS", raw)
        assert common._env_on("PR_GEO_INSECURE_TLS") is False


# ================ 二、http_get：重试 / 解压 / 解码 / 离线 ================
class _Resp:
    """最小 urlopen 应答替身（可作上下文管理器）。"""

    def __init__(self, body, headers=None, url="https://x.test/p"):
        self._body = body
        self.headers = headers or {}
        self.url = url

    def read(self):
        return self._body

    def geturl(self):
        return self.url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _http_error(code, headers=None):
    return urllib.error.HTTPError("https://x.test/p", code, "err", headers or {}, None)


class TestHttpGet:
    def _run(self, monkeypatch, seq, **kw):
        """seq: 依次返回 _Resp 或抛异常；返回 (结果, 次数的 holder)"""
        # 本文件的 http_get 全部走 mock，因此要临时关掉"禁真实出网"闸门：
        # 该闸门由 conftest 的 PR_GEO_OFFLINE 打开，真实网络测试不在这里发生。
        monkeypatch.setattr(common, "OFFLINE", False)
        calls = []

        def fake_open(req, timeout=None, context=None):
            calls.append({"timeout": timeout, "context": context})
            item = seq[min(len(calls) - 1, len(seq) - 1)]
            if isinstance(item, Exception):
                raise item
            return item
        monkeypatch.setattr(common.urllib.request, "urlopen", fake_open)
        waits = []
        monkeypatch.setattr(common, "_sleep", lambda s: waits.append(s))
        out = [None]
        try:
            out[0] = common.http_get("https://x.test/p", **kw)
        except Exception as e:  # noqa: BLE001
            out[0] = e
        return out[0], calls, waits

    def test_offline_guard_blocks_real_calls(self, monkeypatch):
        monkeypatch.setattr(common, "OFFLINE", True)
        with pytest.raises(RuntimeError, match="PR_GEO_OFFLINE"):
            common.http_get("https://x.test/p")

    def test_plain_fetch(self, monkeypatch):
        res, calls, _ = self._run(monkeypatch,
                                  [_Resp("正文".encode("utf-8"), {"Content-Type": "text/html; charset=utf-8"})])
        assert res[0] == "正文" and calls[0]["context"] is common.CTX

    def test_retries_transient_5xx_then_succeeds(self, monkeypatch):
        res, calls, waits = self._run(monkeypatch, [_http_error(503), _Resp(b"ok", {"Content-Type": "text/plain"})])
        assert res[0] == "ok" and len(calls) == 2
        assert waits and waits[0] >= common.RETRY_BASE_WAIT

    def test_respects_retry_after_seconds(self, monkeypatch):
        res, calls, waits = self._run(
            monkeypatch, [_http_error(429, {"Retry-After": "3"}), _Resp(b"ok", {"Content-Type": "text/plain"})])
        assert len(calls) == 2 and waits[0] == 3.0

    def test_retry_after_capped(self, monkeypatch):
        _res, _c, waits = self._run(
            monkeypatch, [_http_error(429, {"Retry-After": "3600"}),
                          _Resp(b"ok", {"Content-Type": "text/plain"})])
        assert waits[0] == common.RETRY_AFTER_CAP

    def test_no_retry_on_404(self, monkeypatch):
        res, calls, _ = self._run(monkeypatch, [_http_error(404)])
        assert isinstance(res, urllib.error.HTTPError) and len(calls) == 1

    def test_no_retry_on_cert_error(self, monkeypatch):
        err = ssl.SSLCertVerificationError(18, "certificate verify failed")
        res, calls, _ = self._run(monkeypatch, [err])
        assert len(calls) == 1
        assert isinstance(res, RuntimeError) and "PR_GEO_INSECURE_TLS" in str(res)

    def test_timeout_wrapped_and_retried(self, monkeypatch):
        res, calls, _ = self._run(monkeypatch,
                                  [TimeoutError("timed out"), _Resp(b"ok", {"Content-Type": "text/plain"})])
        assert res[0] == "ok" and len(calls) == 2

    def test_timeout_final_raises_friendly(self, monkeypatch):
        res, calls, _ = self._run(monkeypatch, [TimeoutError("timed out")], max_attempts=2)
        assert isinstance(res, TimeoutError) and len(calls) == 2

    def test_max_attempts_one_disables_retry(self, monkeypatch):
        _res, calls, _ = self._run(monkeypatch, [_http_error(500)], max_attempts=1)
        assert len(calls) == 1

    def test_deflate_raw_and_wrapped(self, monkeypatch):
        payload = "压缩内容".encode("utf-8")
        raw = zlib.compressobj(wbits=-zlib.MAX_WBITS)
        raw_body = raw.compress(payload) + raw.flush()
        for body in (raw_body, zlib.compress(payload)):  # raw deflate 与 zlib 包装
            res, _c, _w = self._run(monkeypatch,
                                    [_Resp(body, {"Content-Encoding": "deflate",
                                                  "Content-Type": "text/plain"})])
            assert res[0] == "压缩内容"

    def test_gzip_body_mislabeled_as_identity(self, monkeypatch):
        res, _c, _w = self._run(monkeypatch, [_Resp(gzip.compress("伪装".encode("utf-8")),
                                                    {"Content-Type": "text/plain"})])
        assert res[0] == "伪装"

    def test_gbk_page_without_charset_is_not_mojibake(self, monkeypatch):
        # 旧实现在回退链尾用 latin-1：它对任意字节都"解码成功"，未声明编码的 GBK 页
        # 会以乱码身份进报告。现在按 gbk 命中。
        res, _c, _w = self._run(monkeypatch,
                                [_Resp("财经新闻稿收录情况".encode("gbk"), {"Content-Type": "text/html"})])
        assert "收录情况" in res[0]

    def test_gb2312_declared_uses_gbk_superset(self, monkeypatch):
        res, _c, _w = self._run(monkeypatch,
                                [_Resp("人民币净值增长".encode("gbk"),
                                        {"Content-Type": "text/html; charset=gb2312"})])
        assert "净值增长" in res[0]

    def test_undecodable_bytes_degrade_to_replace_not_crash(self, monkeypatch):
        res, _c, _w = self._run(monkeypatch,
                                 [_Resp(b"\xff\xfe broken bytes", {"Content-Type": "text/html; charset=utf-8"})])
        assert isinstance(res[0], str)


# ================ 三、write_json 原子性 ================
class TestAtomicWrite:
    def test_roundtrip(self, tmp_path):
        p = str(tmp_path / "s.json")
        common.write_json(p, {"a": [1, 2]})
        assert common.read_json(p) == {"a": [1, 2]}

    def test_failed_dump_keeps_previous_file(self, tmp_path, monkeypatch):
        p = tmp_path / "s.json"
        common.write_json(str(p), {"good": 1})

        def boom(*a, **kw):
            raise RuntimeError("进程在这里被杀掉")
        monkeypatch.setattr(common.json, "dump", boom)
        with pytest.raises(RuntimeError):
            common.write_json(str(p), {"good": 2})
        assert common.read_json(str(p)) == {"good": 1}
        assert list(p.parent.glob("*.tmp")) == []  # 不留半截临时文件


# ================ 四、storage：历史取最近 N 轮、按 id 比对、run_id 不撞 ================
class TestStorage:
    @pytest.fixture()
    def db(self, tmp_path):
        import storage
        return str(tmp_path / "t.db")

    def _add(self, storage, db, run_id, target_id, created, cov):
        conn = storage.connect(db)
        conn.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?,?)",
                     (run_id, target_id, created, cov, 0.0, 0, 0, "{}"))
        conn.commit()
        conn.close()

    def test_history_returns_latest_n(self, db):
        import storage
        for i in range(1, 26):
            self._add(storage, db, f"R{i:02d}", "T1", f"2026-10-{i:02d}T09:00:00", i / 100)
        rows = storage.history("T1", db_path=db, limit=5)
        assert [r["date"] for r in rows] == [f"2026-10-{d:02d}" for d in range(21, 26)]
        assert rows[-1]["cov_rate"] == 0.25  # 升序，最后一行是最新

    def test_geo_history_returns_latest_n(self, db):
        import storage
        self._add(storage, db, "R1", "T1", "2026-10-01T09:00:00", 0.1)
        self._add(storage, db, "R2", "T1", "2026-10-02T09:00:00", 0.2)
        conn = storage.connect(db)
        for rid, status in (("R1", "miss"), ("R2", "hit")):
            conn.execute("INSERT OR REPLACE INTO channel_hits VALUES (?,?,?,?,?,?,?)",
                         (rid, "ai:kimi", "Kimi", "ai", status, 1, ""))
        conn.commit()
        conn.close()
        rows = storage.geo_history("T1", db_path=db, limit=1)
        assert len(rows) == 1 and rows[0]["platforms"] == {"Kimi": "hit"}  # 丢的是最早那轮

    def test_new_channel_diff_compares_ids_not_names(self, db):
        import storage
        self._add(storage, db, "R1", "T1", "2026-10-01T09:00:00", 0.1)
        self._add(storage, db, "R2", "T1", "2026-10-02T09:00:00", 0.2)
        conn = storage.connect(db)
        conn.executemany("INSERT OR REPLACE INTO channel_hits VALUES (?,?,?,?,?,?,?)", [
            ("R1", "media:cs", "中国证券报", "tier1", "hit", 1, ""),
            ("R1", "media:ec", "经济观察网", "tier2", "miss", 0, ""),
            ("R2", "media:cs", "中国证券报", "tier1", "hit", 1, ""),      # 上轮已命中 → 不算新增
            ("R2", "media:ec", "经济观察网", "tier2", "hit", 1, ""),      # miss → hit：新增
        ])
        conn.commit()
        conn.close()
        assert storage.new_channel_diff("T1", db_path=db) == ["经济观察网"]

    def test_run_id_unique_within_same_second(self, db):
        """同一秒跑两个目标不得共用 run_id（旧格式只到秒，runs 表会吃掉一轮）。"""
        import storage
        ids = set()
        for i, tid in enumerate(("TA", "TB", "TC")):
            ids.add(storage.save_run(
                {"target": {"id": tid, "title": f"t{tid}", "url": "", "media": "", "date": "",
                            "keywords": []},
                 "channels": [{"channel_id": f"media:cs", "channel_name": "中国证券报",
                               "group": "tier1", "status": "hit", "items": [{}]}]},
                db_path=db))
        assert len(ids) == 3
        conn = storage.connect(db)
        assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 3
        assert conn.execute("SELECT COUNT(*) FROM channel_hits").fetchone()[0] == 3
        conn.close()


# ================ 五、input_loader：关键词三形态 ================
class TestKeywordsNormalization:
    def test_comma_string(self):
        import input_loader as il
        assert il._as_keywords("品牌词, 产品词；热点") == ["品牌词", "产品词", "热点"]

    def test_list_passthrough_keeps_spaces(self):
        import input_loader as il
        assert il._as_keywords(["中期 纯债", "泓德"]) == ["中期 纯债", "泓德"]

    def test_json_array_string_from_db(self):
        """schedule/jobs --target-id 从 SQLite 读回的 keywords 是 JSON 字符串。
        旧实现直接 re.split，切出 '["品牌词"' 这种带引号括号的脏关键词。"""
        import input_loader as il
        assert il._as_keywords('["品牌词", "产品词"]') == ["品牌词", "产品词"]
        joined = "".join(il._as_keywords('["a b", "c"]'))
        assert "[" not in joined and '"' not in joined

    def test_empty_variants(self):
        import input_loader as il
        assert il._as_keywords(None) == [] and il._as_keywords("") == [] and il._as_keywords("[]") == []

    def test_build_target_accepts_list(self):
        import input_loader as il
        t = il.build_target(title="标题", keywords=["a b", "c"], target_id="TX", enrich=False)
        assert t["keywords"] == ["a b", "c"]


# ================ 六、通道异常 ≠ 未收录（360 / 搜狗微信） ================
class TestChannelErrorVsMiss:
    def test_so360_antispider_is_error(self, monkeypatch):
        import engine_search
        monkeypatch.setattr(engine_search, "http_get",
                            lambda u, headers=None, timeout=25, **kw: ("<html>请输入验证码</html>", u))
        hits, note, _ = engine_search.so360_check("q")
        assert hits == [] and "反爬" in note

    def test_so360_genuine_empty_is_miss(self, monkeypatch):
        import engine_search
        monkeypatch.setattr(engine_search, "http_get",
                            lambda u, headers=None, timeout=25, **kw: ("<html>无结果</html>", u))
        hits, note, _ = engine_search.so360_check("q")
        assert hits == [] and note == ""

    def test_check_search_engines_marks_360_error(self, monkeypatch):
        import engine_search
        monkeypatch.setattr(engine_search, "baidu_search", lambda q, **kw: [])
        monkeypatch.setattr(engine_search, "sogou_web_check", lambda q, t="": ([], "", 0.1))
        monkeypatch.setattr(engine_search, "so360_check",
                            lambda q, t="": ([], "so360 触发安全验证/反爬拦截，本轮未完成检索", 0.1))
        out = {c["channel_id"]: c for c in engine_search.check_search_engines({"title": "t"}, wb_client=None)}
        assert out["so360"]["status"] == "error"
        assert out["baidu"]["status"] == "miss"

    def test_sogou_wechat_nav_failure_is_not_miss(self, monkeypatch):
        import social_searcher

        class FakeCrawler:
            nav_error = "搜狗微信检索页导航失败：timeout"

            def search(self, q, max_pages=1):
                return []

            def close(self):
                pass
        monkeypatch.setattr(social_searcher, "SogouWechat", FakeCrawler)
        items, note = social_searcher.sogou_wechat_check({"title": "t", "keywords": []})
        assert items is None and "未完成检索" in note

    def test_broad_pass_degrades_on_transport_error(self, monkeypatch):
        """广撒网预检在传输异常时必须返回 {} 让主流程退回逐家 site:，不得抛出。"""
        import media_searcher
        monkeypatch.setattr(media_searcher.engine_search, "baidu_search",
                            lambda q, **kw: (_ for _ in ()).throw(RuntimeError("offline")))
        assert media_searcher.broad_pass({"title": "t"}, [{"id": "cs", "name": "x",
                                                           "domains": ["cnstock.com"]}]) == {}


# ================ 七、情感：不重复计分 ================
class TestSentimentDedup:
    def test_duplicate_lexicon_entry_does_not_double_score(self):
        """词典源文本里 夯实 写了 3 遍、亮眼/暴跌/巨亏 各 2 遍。旧实现按表逐条 find，
        同一个词在句中出现一次也被计 3 分——分值被词典笔误放大。"""
        import sentiment
        assert sentiment.analyze("基础夯实")["score"] == sentiment.analyze("基础领先")["score"]
        assert sentiment.analyze("业绩亮眼")["score"] == sentiment.analyze("业绩领先")["score"]

    def test_nested_word_counts_once(self):
        """一个"敷衍了事"既命中 敷衍 又命中 敷衍了事 → 旧实现记 2 条负面，
        单个词组自造出 len(neg_hits)>=2 的负面预警。"""
        import sentiment
        r = sentiment.analyze("该产品表现敷衍了事")
        assert r["keywords"].count("敷衍了事") == 1
        assert "敷衍" not in r["keywords"]

    def test_single_negative_does_not_alarm(self):
        import sentiment
        r = sentiment.analyze("该产品表现敷衍了事")
        assert r["label"] == "negative"
        assert r["alarm"] is False

    def test_repeated_word_scores_by_occurrence(self):
        """去重的是词典条目，不是文本里的出现次数：同一词出现两次仍算两次。"""
        import sentiment
        one = sentiment.analyze("业绩增长")
        two = sentiment.analyze("业绩增长，净值再增长")
        assert abs(two["score"]) > abs(one["score"])

    def test_degree_uses_this_occurrence_position(self):
        """程度词只作用在它紧邻的那一次命中上。旧实现固定用 text.find(w) 取上下文，
        第二次命中前的"十分"永远挂在第一次的位置 → 加成丢失。"""
        import sentiment
        boosted = sentiment.analyze("产品业绩增长，随后十分增长")
        plain = sentiment.analyze("产品业绩增长，随后增长")
        assert boosted["score"] > plain["score"]
        assert boosted["score"] >= 0.69  # 旧实现两处各 1 分 = 0.58，修正后 2.6 分 ≈ 0.70


# ================ 八、Excel：网页文本不当公式 ================
class TestExcelFormulaInjection:
    def test_equals_sign_title_stays_text(self, tmp_path):
        pytest.importorskip("openpyxl")
        import excel_exporter
        from openpyxl import load_workbook
        run_data = {
            "target": {"id": "T1", "title": "t", "url": "", "media": "", "date": "", "keywords": []},
            "created_at": "2026-10-20T09:00:00",
            "channels": [{"channel_id": "social:x", "channel_name": "某平台", "group": "social",
                          "status": "hit", "note": "",
                          "items": [{"title": '=HYPERLINK("http://evil","点我")', "url": "https://ok.test/1"}]}],
        }
        out = tmp_path / "e.xlsx"
        excel_exporter.export_excel(run_data, str(out))
        ws = load_workbook(str(out))["全量明细"]
        cell = ws.cell(row=2, column=2)
        assert cell.data_type == "s" and str(cell.value).startswith("=")


# ================ 九、CLI 参数不再被吞 ================
class TestCliFlagsHonored:
    def _ns(self, **kw):
        import argparse
        return argparse.Namespace(**kw)

    def test_media_honors_no_playwright(self, monkeypatch):
        import run as run_mod
        seen = {}

        def fake_full(args):
            seen["no_playwright"] = args.no_playwright
        monkeypatch.setattr(run_mod, "cmd_full", fake_full)
        run_mod.cmd_media(self._ns(skip_ai=False, only_ai=True, no_playwright=True))
        assert seen["no_playwright"] is True

    def test_jobs_add_persists_refresh_ai(self, tmp_path, monkeypatch):
        import run as run_mod
        import jobs as jobs_mod
        monkeypatch.setenv("PR_GEO_JOBS", str(tmp_path / "jobs.json"))
        captured = {}
        monkeypatch.setattr(jobs_mod, "add_job",
                            lambda name, cron, spec, options, enabled=True:
                            captured.update(options) or {"name": name, "cron": cron})
        run_mod.cmd_jobs(self._ns(
            action="add", name="J", cron="每天9点", url="https://x.test/1", title="t",
            content=None, keywords=None, media=None, date=None, input_file=None,
            target_id="", skip_ai=False, only_ai=False, no_playwright=False,
            platforms="", social_mode="auto", regions="", refresh_ai=True, disabled=False))
        assert captured.get("refresh_ai") is True

    def test_schedule_uses_input_file(self, tmp_path, monkeypatch):
        """--input-file 批量目标在 schedule 下曾被完全忽略（只盯第一条）。"""
        import run as run_mod
        import scheduler
        payload = tmp_path / "batch.json"
        payload.write_text(json.dumps({"targets": [
            {"title": "甲稿", "keywords": "a"}, {"title": "乙稿", "keywords": "b"}]},
            ensure_ascii=False), encoding="utf-8")
        monkeypatch.setattr(scheduler, "run_loop", lambda job, **kw: job())
        collected = []
        monkeypatch.setattr(run_mod, "_collect",
                            lambda target, **kw: (collected.append(target.get("title")) or ([], None)))
        monkeypatch.setattr(run_mod, "_finalize", lambda rd, args: rd)
        run_mod.cmd_schedule(self._ns(
            cron="0 9 * * *", max_rounds=1, input_file=str(payload), url=None, title=None,
            content=None, keywords=None, media=None, date=None, target_id="", platforms="",
            skip_ai=True, only_ai=False, no_playwright=True, social_mode="baidu", regions=""))
        assert collected == ["甲稿", "乙稿"]

    def test_job_targets_carries_media_date_and_json_keywords(self, tmp_path, monkeypatch):
        """_job_targets 是 schedule/jobs 共同的取目标入口：此前 --media/--date 被静默丢弃
        （两者正是 AI 探测问题锚点的输入，丢了直接影响 GEO 结论），而从 SQLite 读回的
        keywords 是 JSON 数组字符串，旧的 re.split 会切出 '["品牌词"' 这种带引号的脏词。"""
        import run as run_mod
        import storage
        db = str(tmp_path / "t.db")
        monkeypatch.setattr(storage, "DB_PATH", db)
        # url 留空：正文已入库的目标（粘贴文本型）复测不再抓链接，只走 DB 回读路径
        storage.save_run({"target": {"id": "T9", "title": "标题", "url": "",
                                     "media": "新华社", "date": "2026-10-01",
                                     "keywords": ["中期 纯债", "品牌词"]},
                          "channels": []}, db_path=db)
        from_db = run_mod._job_targets({"target_id": "T9"})[0]
        assert from_db["media"] == "新华社" and from_db["date"] == "2026-10-01"
        assert from_db["keywords"] == ["中期 纯债", "品牌词"]

        inline = run_mod._job_targets({"title": "t", "media": "中国青年报",
                                       "date": "2026-09-09", "keywords": "a,b"})[0]
        assert inline["media"] == "中国青年报" and inline["date"] == "2026-09-09"
        assert inline["keywords"] == ["a", "b"]
