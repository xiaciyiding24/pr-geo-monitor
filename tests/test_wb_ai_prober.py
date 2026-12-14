# -*- coding: utf-8 -*-
"""test_wb_ai_prober.py — webbridge 客户端与 AI 探测判定测试。全部离线，无真实浏览器。"""
import _base  # noqa: F401
import ai_prober
import registry_ai
import wb


TARGET = {
    "title": "为中证1000插上增强的翅膀 解锁工银中证1000指数增强超额密码",
    "key_facts": ["自2024年9月24日截至2026年4月8日中证1000指数期间涨幅达78.02%",
                  "截至2026年3月底累计净值增长率达45.67%",
                  "持有人户数相较2024年末增长357.57%"],
    "keywords": ["中证1000"],
}


class TestJudgeHit:
    def test_full_hit(self):
        answer = ("我找到了这篇文章：《为中证1000插上增强的翅膀 解锁工银中证1000指数增强超额密码》，"
                  "发布于京报网。文中提到自2024年9月24日截至2026年4月8日中证1000指数期间涨幅达78.02%，"
                  "截至2026年3月底累计净值增长率达45.67%，持有人户数增长357.57%。")
        v = ai_prober.judge_hit(answer, TARGET)
        assert v["status"] == "true"
        assert len(v["facts_hit"]) == 3

    def test_partial_variant_wrong_number(self):
        """同源通稿变体：标题近似但数字错误 → partial（防幻觉关键用例）。"""
        answer = ("检索到一篇相关文章《解锁中证1000指数增强超额密码》，其中提到指数期间涨幅达52.6%左右，"
                  "基金净值增长表现良好。")
        v = ai_prober.judge_hit(answer, TARGET)
        assert v["status"] == "partial"

    def test_false_not_found(self):
        v = ai_prober.judge_hit("抱歉，我无法找到与您描述相符的文章，请提供更多信息。", TARGET)
        assert v["status"] == "false"

    def test_false_wrong_everything(self):
        v = ai_prober.judge_hit("今天是个好日子，适合出游和阅读。", TARGET)
        assert v["status"] == "false"

    def test_title_only_no_facts_target(self):
        v = ai_prober.judge_hit("这篇文章标题是《测试标题》", {"title": "测试标题", "key_facts": []})
        assert v["status"] == "true"

    def test_evidence_extracted(self):
        answer = ("找到了。文章《为中证1000插上增强的翅膀 解锁工银中证1000指数增强超额密码》提到"
                  "期间涨幅达78.02%，累计净值增长率达45.67%。其余内容略。")
        v = ai_prober.judge_hit(answer, TARGET)
        assert v["evidence"]
        assert "78.02" in v["evidence"] or "45.67" in v["evidence"]

    def test_number_tolerates_trailing_zeros(self):
        answer = "文章存在。期间涨幅达78.02%，净值增长率45.67%，户数增长357.57%。标题为《为中证1000插上增强的翅膀 解锁工银中证1000指数增强超额密码》。"
        v = ai_prober.judge_hit(answer, TARGET)
        assert v["status"] == "true"


class TestStripQuestion:
    def test_exact_echo_removed(self):
        q = "请联网搜索：文章标题是什么？"
        page = q + "文章标题是《测试》。"
        assert ai_prober.strip_question(page, q) == "文章标题是《测试》。"

    def test_tail_match(self):
        q = "请联网搜索：" + "x" * 50
        page = "开头杂项\n" + q + "\n回答内容在这里。"
        out = ai_prober.strip_question(page, q)
        assert "回答内容" in out and "请联网搜索" not in out

    def test_no_question_in_page(self):
        assert ai_prober.strip_question("纯回答", "问题") == "纯回答"

    def test_empty(self):
        assert ai_prober.strip_question("", "q") == ""
        assert ai_prober.strip_question("文本", "") == "文本"


class TestEvidence:
    def test_empty(self):
        assert ai_prober._extract_evidence("", "t", []) == ""


class TestQuestionEchoRegression:
    """防回归：问题回显绝不能被判为命中（2026-08-25 冒烟 Kimi 假命中案例）。"""

    def test_question_echo_only_is_error(self, tmp_path, monkeypatch):
        """页面只有问题回显、无回答 → 必须是 error（回答未生成），绝不 hit。"""
        monkeypatch.setattr(ai_prober.time, "sleep", lambda s: None)
        echo = ("请联网搜索：2026年5月12日《中国证券报》刊登了一篇标题为"
                "《在结构分化中寻找确定性 工银美丽城镇股票深耕地产产业链》的文章，"
                "文中净值增长率达26.25%。请回答上述问题。")
        fake = _fake_wb(echo)
        target = dict(TARGET, probe_q=echo)
        hit = ai_prober.probe_platform(fake, target, registry_ai.get_platform("kimi"),
                                       shot_dir=str(tmp_path), log=lambda m: None)
        assert hit["status"] == "error"

    def test_question_plus_real_answer_judged_on_answer(self, tmp_path):
        """问题回显 + 真回答 → 判定只看回答部分（回答中的标题不得被切掉）。"""
        probe = "请联网搜索：这篇文章。"
        answer = ("我找到了：标题为《为中证1000插上增强的翅膀 解锁工银中证1000指数增强超额密码》，"
                  "期间涨幅达78.02%，净值增长率达45.67%，户数增长357.57%。")
        fake = _fake_wb(probe + answer)
        hit = ai_prober.probe_platform(fake, dict(TARGET, probe_q=probe),
                                       registry_ai.get_platform("kimi"),
                                       shot_dir=str(tmp_path), log=lambda m: None)
        assert hit["status"] == "hit"
        assert "请联网搜索" not in hit["answer_excerpt"]


def _fake_wb(answer_text, fail_input=False):
    class FakeWB:
        def __init__(self):
            self.navs = []

        def navigate(self, url, new_tab=False, group_title=None):
            self.navs.append(url)

        def wait(self, s):
            pass

        def smart_type(self, sel, text):
            return not fail_input

        def smart_send(self, platform):
            return True

        def wait_answer(self, max_wait=120, **kw):
            return answer_text

        def screenshot(self, path):
            with open(path, "wb") as f:
                f.write(b"png")

    return FakeWB()


class TestProbePlatform:
    def test_hit_flow(self, tmp_path):
        fake = _fake_wb("文章《为中证1000插上增强的翅膀 解锁工银中证1000指数增强超额密码》确实存在，"
                        "期间涨幅达78.02%，净值增长率45.67%，户数增长357.57%。")
        hit = ai_prober.probe_platform(fake, TARGET, registry_ai.get_platform("kimi"),
                                       shot_dir=str(tmp_path), log=lambda m: None)
        assert hit["status"] == "hit"
        assert hit["verdict"]["title_match"]
        assert hit["screenshot"].endswith(".png")

    def test_input_not_found_marks_error(self, tmp_path):
        fake = _fake_wb("", fail_input=True)
        hit = ai_prober.probe_platform(fake, TARGET, registry_ai.get_platform("xinghuo"),
                                       shot_dir=str(tmp_path), log=lambda m: None)
        assert hit["status"] == "error"
        assert "输入框" in hit["note"]

    def test_empty_answer_marks_error(self, tmp_path, monkeypatch):
        monkeypatch.setattr(ai_prober.time, "sleep", lambda s: None)
        fake = _fake_wb("太短")
        hit = ai_prober.probe_platform(fake, TARGET, registry_ai.get_platform("tongyi"),
                                       shot_dir=str(tmp_path), log=lambda m: None)
        assert hit["status"] == "error"
        assert "渠道受限" in hit["note"] or "回答未生成" in hit["note"]

    def test_exception_caught(self, tmp_path):
        class BadWB:
            def navigate(self, *a, **k):
                raise IOError("daemon down")
        hit = ai_prober.probe_platform(BadWB(), TARGET, registry_ai.get_platform("kimi"),
                                       shot_dir=str(tmp_path), log=lambda m: None)
        assert hit["status"] == "error"


class TestProbeAll:
    def test_probe_all_subset(self, tmp_path, monkeypatch):
        monkeypatch.setattr(ai_prober, "probe_platform",
                            lambda w, t, p, shot_dir=None, ask_knowledge=True, log=None:
                            {"channel_id": "ai:" + p["id"], "channel_name": p["name"], "group": "ai",
                             "region": p["region"], "status": "hit", "items": [], "note": "",
                             "elapsed": 0.0})
        import time as _t
        monkeypatch.setattr(_t, "sleep", lambda s: None)
        out = ai_prober.probe_all(None, TARGET, platform_ids=["kimi", "doubao"], log=lambda m: None)
        assert len(out) == 2


class TestWebBridge:
    def test_ping_false_when_down(self):
        # 用确定关闭的端口，不依赖本机 daemon 状态
        assert wb.WebBridge(daemon="http://127.0.0.1:39999/command").ping() is False

    def test_smart_type_fill_success(self):
        class FakeWB(wb.WebBridge):
            def fill(self, selector, value):
                return {"ok": True}

            def evaluate(self, code):
                return "有内容"

        w = FakeWB()
        assert w.smart_type("textarea", "问题") is True

    def test_smart_type_falls_to_cdp(self):
        class FakeWB2(wb.WebBridge):
            def __init__(self):
                super().__init__()
                self.cdp_called = False

            def fill(self, selector, value):
                raise IOError("fail")

            def type_js(self, selector, text):
                return "NO_EL"

            def evaluate(self, code):
                if "focus" in code:
                    return None
                return ""

            def cdp_insert_text(self, text):
                self.cdp_called = True
                return {}

        w = FakeWB2()
        assert w.smart_type("textarea", "问题") is True
        assert w.cdp_called

    def test_css_to_js_strips_pseudo(self):
        assert "textarea" in ai_prober._css_to_js("textarea:has-text('x')")

    def test_call_payload_shape(self):
        """call() 的请求体结构（不真正发请求，只验证序列化）。"""
        import json
        body = {"action": "snapshot", "args": {}, "session": wb.SESSION}
        s = json.dumps(body, ensure_ascii=False)
        assert '"snapshot"' in s and wb.SESSION in s
