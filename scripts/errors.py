# -*- coding: utf-8 -*-
"""友好错误体系：所有面向用户的失败都用 FriendlyError 抛出，附人话 why 与 next_step。"""


class FriendlyError(Exception):
    """带错误码 / 人话原因 / 下一步建议的错误。

    code: 稳定错误码，脚本内部分支用（如 CHANNEL_DOWN / NO_INPUT / WEBBRIDGE_DOWN）
    why: 给用户看的一句话原因
    next_step: 给用户看的下一步建议
    """

    def __init__(self, code, why, next_step=""):
        self.code = code
        self.why = why
        self.next_step = next_step
        super().__init__(f"[{code}] {why}" + (f"（建议：{next_step}）" if next_step else ""))

    def to_dict(self):
        return {"code": self.code, "why": self.why, "next_step": self.next_step}


# 常用错误码常量
E_NO_INPUT = "NO_INPUT"            # 未提供任何监控输入
E_FETCH_FAILED = "FETCH_FAILED"    # 抓取正文失败
E_WEBBRIDGE_DOWN = "WEBBRIDGE_DOWN"  # webbridge daemon 未启动
E_PLAYWRIGHT_MISSING = "PLAYWRIGHT_MISSING"
E_CHANNEL_DOWN = "CHANNEL_DOWN"    # 单渠道失败（一般不抛，降级记录）
E_REPORT_FAILED = "REPORT_FAILED"  # 报告生成失败
E_DB_FAILED = "DB_FAILED"
E_BAD_INPUT_FILE = "BAD_INPUT_FILE"
E_NO_OCR = "NO_OCR"                  # 图片导入但无可用 OCR 库（v1.3）
E_SCHEDULE_FAILED = "SCHEDULE_FAILED"
