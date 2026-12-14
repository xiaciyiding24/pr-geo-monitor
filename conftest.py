# -*- coding: utf-8 -*-
"""pytest 全局配置：禁写字节码 + 启动即清缓存 + 强制离线（skill 交付不允许 .pyc，
且 SKILL.md 承诺"全离线零网络"）。"""
import os
import shutil
import sys
import time

sys.dont_write_bytecode = True

_HERE = os.path.dirname(os.path.abspath(__file__))
if os.environ.get("PYTHONDONTWRITEBYTECODE") != "1":
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

# ---- 离线隔离（必须在任何 scripts/ 模块被 import 之前设好）----
# v1.7 及以前：套件里混着活体请求（media_searcher.broad_pass 未被 mock 时直接打百度），
# 整轮 76 秒、单条用例 41 秒，且每次跑测试都在烧真实 IP 的百度信誉——"全离线"
# 只是文档里的承诺。现在把它变成硬约束：未 mock 的出网直接抛错，真实 sleep 全部短路。
# 需要真联网自测时显式放行：set PR_GEO_ALLOW_NET=1。
if os.environ.get("PR_GEO_ALLOW_NET") != "1":
    os.environ.setdefault("PR_GEO_OFFLINE", "1")
os.environ.setdefault("PR_GEO_NO_SLEEP", "1")
time.sleep = lambda s: None  # noqa: ARG005  渠道节流/退避/轮询在测试里一律不真等

for _name in ("__pycache__", ".pytest_cache"):
    _p = os.path.join(_HERE, _name)
    if os.path.isdir(_p):
        shutil.rmtree(_p, ignore_errors=True)

# tests/ 下的 __pycache__ 一并清理
_tp = os.path.join(_HERE, "tests", "__pycache__")
if os.path.isdir(_tp):
    shutil.rmtree(_tp, ignore_errors=True)
