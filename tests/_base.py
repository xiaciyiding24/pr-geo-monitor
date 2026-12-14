# -*- coding: utf-8 -*-
"""tests/_base.py：全部测试共享的路径注入与 mock 工具。"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

# v1.5：运行时状态文件隔离——百度熔断落盘与 AI 探测缓存必须指向临时目录，
# 否则测试会写脏真实 data/（甚至让测试触发的一次熔断锁死之后 10 分钟内的真实运行）
_TMP = tempfile.gettempdir()
os.environ.setdefault("PR_GEO_BAIDU_STATE", os.path.join(_TMP, "pr_geo_test_baidu_state.json"))
os.environ.setdefault("PR_GEO_AI_CACHE", os.path.join(_TMP, "pr_geo_test_ai_cache"))
# v1.8：把 SQLite 库、报告输出、截图目录一并挪出包内。跑一次测试就在源码树里
# 造出 monitor.db / *.docx / *.xlsx / *.png 是上传被拒的直接原因（平台禁二进制文件），
# 也让"测试即验证离线行为"变成"测试顺手改了用户历史"。
os.environ.setdefault("PR_GEO_DB", os.path.join(_TMP, "pr_geo_test_monitor.db"))
os.environ.setdefault("PR_GEO_OUT_DIR", os.path.join(_TMP, "pr_geo_test_output"))
os.environ.setdefault("PR_GEO_SHOTS_DIR", os.path.join(_TMP, "pr_geo_test_shots"))
if os.path.exists(os.environ["PR_GEO_BAIDU_STATE"]):
    os.remove(os.environ["PR_GEO_BAIDU_STATE"])
import shutil as _shutil
_shutil.rmtree(os.environ["PR_GEO_AI_CACHE"], ignore_errors=True)
_shutil.rmtree(os.environ["PR_GEO_OUT_DIR"], ignore_errors=True)
_shutil.rmtree(os.environ["PR_GEO_SHOTS_DIR"], ignore_errors=True)
if os.path.exists(os.environ["PR_GEO_DB"]):
    os.remove(os.environ["PR_GEO_DB"])

# v1.6：测试套件全局关闭拟人化节奏（随机停顿/滚动/阅读停留），
# 否则每个浏览器流程用例会被真实 sleep 拖慢数秒。各函数退化为机械路径：
# 输入走 smart_type 兜底、落地停顿委托 wb.wait（FakeWB 中为 no-op）。
# 拟人化本身的行为测试在 test_v16_upgrade.py 中按需局部开启。
os.environ["PR_GEO_HUMANIZE"] = "0"

