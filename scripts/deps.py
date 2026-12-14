# -*- coding: utf-8 -*-
"""依赖清单（单一真源）。改本文件后需同步 scripts/requirements.txt。

本 skill 尽量零新依赖：python-docx / matplotlib / openpyxl / playwright 在
系统 Python 3.11 均已预装。可选项缺失时自动降级，不阻断报告生成。
"""

REQUIRED = {
    "docx": ("python-docx", "Word 报告生成（核心）"),
}

OPTIONAL = {
    "matplotlib": ("matplotlib", "图表生成；缺失时报告降级为纯表格"),
    "openpyxl": ("openpyxl", "Excel 明细附表；缺失时跳过该附表"),
    "playwright": ("playwright", "搜狗微信等需真实浏览器的渠道；缺失时该渠道标 skipped"),
    "croniter": ("croniter", "定时监控；缺失时 schedule 子命令不可用"),
}


def check(need_optional=True):
    """检查依赖，返回 (ok, missing, optional_missing)。"""
    import importlib

    missing = []
    for mod in REQUIRED:
        try:
            importlib.import_module(mod)
        except ImportError:
            missing.append(REQUIRED[mod][0])
    opt_missing = []
    if need_optional:
        for mod in OPTIONAL:
            try:
                importlib.import_module(mod)
            except ImportError:
                opt_missing.append(OPTIONAL[mod][0])
    return (not missing), missing, opt_missing


def human_report():
    ok, missing, opt_missing = check()
    lines = []
    lines.append("必需依赖：" + ("全部就绪" if ok else "缺失 " + ", ".join(missing)))
    if opt_missing:
        lines.append("可选依赖缺失（对应功能自动降级）：" + ", ".join(opt_missing))
    else:
        lines.append("可选依赖：全部就绪")
    return "\n".join(lines)
