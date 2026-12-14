# -*- coding: utf-8 -*-
"""test_errors_deps.py — 错误体系与依赖清单测试。全部离线。"""
import _base  # noqa: F401
import errors
import pytest


class TestFriendlyError:
    def test_fields(self):
        e = errors.FriendlyError("X1", "出错了", "请这样做")
        assert e.code == "X1" and e.why == "出错了" and e.next_step == "请这样做"

    def test_message_contains_all(self):
        e = errors.FriendlyError("X2", "原因", "建议")
        msg = str(e)
        assert "X2" in msg and "原因" in msg and "建议" in msg

    def test_no_next_step(self):
        e = errors.FriendlyError("X3", "仅原因")
        assert "建议" not in str(e)

    def test_to_dict(self):
        e = errors.FriendlyError("X4", "w", "n")
        assert e.to_dict() == {"code": "X4", "why": "w", "next_step": "n"}

    def test_is_exception(self):
        with pytest.raises(errors.FriendlyError):
            raise errors.FriendlyError("X5", "w")

    def test_error_code_constants_exist(self):
        for code in (errors.E_NO_INPUT, errors.E_FETCH_FAILED, errors.E_WEBBRIDGE_DOWN,
                     errors.E_CHANNEL_DOWN, errors.E_REPORT_FAILED, errors.E_BAD_INPUT_FILE):
            assert isinstance(code, str) and code


class TestDeps:
    def test_check_returns_tuple(self):
        ok, missing, opt_missing = errors_deps_check()
        assert isinstance(ok, bool)
        assert isinstance(missing, list)
        assert isinstance(opt_missing, list)

    def test_docx_required_present(self):
        # 测试环境必然装有 python-docx（doc_style 测试依赖它）
        ok, missing, _ = errors_deps_check()
        assert ok and not missing

    def test_human_report_text(self):
        import deps
        r = deps.human_report()
        assert "必需依赖" in r
        assert "可选依赖" in r


def errors_deps_check():
    import deps
    return deps.check()
