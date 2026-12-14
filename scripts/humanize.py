# -*- coding: utf-8 -*-
"""拟人化浏览器操作层（v1.6 新增）：把机械的 fill/click/固定等待升级为类人节奏。

背景：AI 平台与社媒站内风控（字节/腾讯/知乎系）不只看 UA/cookie，还看行为指纹——
整段文本瞬时注入、点元素几何正中心、固定 4 秒等待，都是典型机器人特征。v1.5 冒烟
实测中通义/纳米/星火出现"回答不生成/持续空白"，除登录墙外行为指纹是可疑诱因之一。

本模块全部基于 wb.WebBridge 的 CDP 通道（Input.dispatchKeyEvent / dispatchMouseEvent
均为浏览器可信事件，天然过 isTrusted 检查）：

  settle_after_nav  导航落地：2.2~4.6s 随机停顿 + 50% 概率轻滚动（顺带触发懒加载）
  type_human        逐字输入：4.5~7.5 字/秒基速（每字间隔 ±50% 抖动），每 6~14 字
                    顿笔 0.25~0.85s，6% 概率"想措辞"长停顿 0.9~1.8s；打完校验非空，
                    空则走 fallback（通常为 wb.smart_type 机械兜底链）
  click_human       按选择器点击：贝塞尔二次曲线移动鼠标（3~6 个路径点，垂直方向
                    随机偏转 8%~22% 距离），落点取元素 30%~70% 区域内随机点（绝不点
                    正中心），瞄准停顿 0.12~0.45s 后按下/抬起（按住 40~130ms）
  click_at          已知坐标版本（动态元素无稳定选择器时用，如 deepseek 联网开关）
  scroll_human      分段滚轮：2~5 段、每段 240~560px、段间 0.15~0.6s，20% 概率末段
                    小幅回滚（真人回看动作）；对信息流平台兼具触发懒加载的功能收益
  read_pause        按内容长度模拟阅读停留：0.9s + 每 900 字加 1s，封顶 6s + 抖动

工程约定：
- 所有等待收敛到 time.sleep，测试整体 patch 即可离线；
- PR_GEO_HUMANIZE=0 一键退化（测试/急跑/调试）：输入走 fallback 机械兜底链，
  点击退化为 CDP 中心点按，滚动/阅读停顿归零，落地停顿退化为 wb.wait(2.5)
  （委托给客户端——FakeWB 替身里它是 no-op，测试不会被真实 sleep 拖慢）；
- 鼠标位置模块级记忆（_LAST_POS），跨调用移动轨迹连续，不瞬移。
"""
import json
import math
import os
import random
import time

_ENABLED = os.environ.get("PR_GEO_HUMANIZE", "1") != "0"
_LAST_POS = {"x": 480.0, "y": 360.0}


def enabled():
    return _ENABLED


def _sleep(seconds):
    if seconds > 0:
        time.sleep(seconds)


def jitter(a, b):
    return random.uniform(a, b) if a < b else a


def think_pause(lo=0.25, hi=0.9):
    """动作前的类人小停顿，返回实际停顿秒数。"""
    t = jitter(lo, hi) if _ENABLED else 0.0
    _sleep(t)
    return t


def settle_after_nav(wb, lo=2.2, hi=4.6, scroll_p=0.5):
    """导航后落地停顿 + 概率性轻滚动（触发懒加载）。返回停顿秒数。
    禁用时退化为 wb.wait(2.5)——委托客户端（测试替身中通常是 no-op）。"""
    if not _ENABLED:
        try:
            wb.wait(2.5)
        except Exception:
            pass
        return 0.0
    t = jitter(lo, hi)
    _sleep(t)
    if random.random() < scroll_p:
        try:
            scroll_human(wb, steps=random.randint(1, 2))
        except Exception:
            pass
    return t


def _js_focus(wb, selector):
    """JS 聚焦兜底（click_human 找不到元素时）。"""
    return wb.evaluate(
        "(() => { const el = document.querySelector(" + json.dumps(selector) + ") "
        "|| document.querySelector('[contenteditable=\"true\"]') || document.querySelector('textarea'); "
        "if (el) { el.focus(); return 'FOCUSED'; } return ''; })()")


def _move_path(wb, tx, ty):
    """鼠标从 _LAST_POS 沿二次贝塞尔曲线移到 (tx,ty)，3~6 个路径点带垂直偏转。"""
    global _LAST_POS
    x0, y0 = _LAST_POS["x"], _LAST_POS["y"]
    dist = math.hypot(tx - x0, ty - y0)
    if dist < 3:  # 已在落点附近，不空发事件
        _LAST_POS = {"x": tx, "y": ty}
        return
    n = max(3, min(6, int(dist / 120) + random.randint(1, 2)))
    mx, my = (x0 + tx) / 2.0, (y0 + ty) / 2.0
    px, py = -(ty - y0), (tx - x0)  # 垂直方向
    plen = math.hypot(px, py) or 1.0
    off = dist * random.uniform(0.08, 0.22) * random.choice((-1.0, 1.0))
    cx, cy = mx + px / plen * off, my + py / plen * off
    for i in range(1, n + 1):
        t = i / n
        x = (1 - t) * (1 - t) * x0 + 2 * (1 - t) * t * cx + t * t * tx + random.uniform(-2, 2)
        y = (1 - t) * (1 - t) * y0 + 2 * (1 - t) * t * cy + t * t * ty + random.uniform(-2, 2)
        wb.call("cdp", {"method": "Input.dispatchMouseEvent",
                        "params": {"type": "mouseMoved", "x": x, "y": y}})
        _sleep(random.uniform(0.006, 0.02))
    _LAST_POS = {"x": tx, "y": ty}


def click_at(wb, x, y, hold=(0.04, 0.13)):
    """已知坐标拟人点击：曲线路径 + 瞄准停顿 + 按住时长。返回 True。"""
    if not _ENABLED:
        for t in ("mousePressed", "mouseReleased"):
            wb.call("cdp", {"method": "Input.dispatchMouseEvent",
                            "params": {"type": t, "x": x, "y": y, "button": "left", "clickCount": 1}})
        _LAST_POS.update({"x": x, "y": y})
        return True
    _move_path(wb, x, y)
    _sleep(random.uniform(0.12, 0.45))
    wb.call("cdp", {"method": "Input.dispatchMouseEvent",
                    "params": {"type": "mousePressed", "x": x, "y": y, "button": "left", "clickCount": 1}})
    _sleep(random.uniform(*hold))
    wb.call("cdp", {"method": "Input.dispatchMouseEvent",
                    "params": {"type": "mouseReleased", "x": x, "y": y, "button": "left", "clickCount": 1}})
    return True


def click_human(wb, selector, hold=(0.04, 0.13)):
    """按选择器拟人点击：滚动入视口后取 30%~70% 区域随机落点。找不到元素返回 False。"""
    try:
        raw = wb.evaluate(
            "(() => { const el = document.querySelector(" + json.dumps(selector) + "); "
            "if (!el) return null; try { el.scrollIntoView({block:'center'}); } catch (e) {} "
            "const r = el.getBoundingClientRect(); if (!r.width || !r.height) return null; "
            "return JSON.stringify({x:r.x, y:r.y, w:r.width, h:r.height}); })()")
        if not raw:
            return False
        r = json.loads(raw)
    except Exception:
        return False
    tx = r["x"] + r["w"] * random.uniform(0.3, 0.7)
    ty = r["y"] + r["h"] * random.uniform(0.3, 0.7)
    try:
        return click_at(wb, tx, ty, hold=hold)
    except Exception:
        return False


def type_human(wb, selector, text, fallback=None, focus=True, cps=(4.5, 7.5)):
    """逐字 CDP char 事件输入（可信事件，过 isTrusted；React 受控组件触发 onChange）。

    打完后校验输入框非空；空或异常时走 fallback(selector, text)（通常传 wb.smart_type）。
    PR_GEO_HUMANIZE=0 时直接走 fallback。返回是否成功。
    """
    if not _ENABLED or not text:
        return fallback(selector, text) if fallback else False
    if focus:
        try:
            if not click_human(wb, selector):
                _js_focus(wb, selector)
        except Exception:
            try:
                _js_focus(wb, selector)
            except Exception:
                pass
    speed = random.uniform(*cps)
    since_pause, next_pause = 0, random.randint(6, 14)
    try:
        for ch in text:
            wb.call("cdp", {"method": "Input.dispatchKeyEvent",
                            "params": {"type": "char", "text": ch}})
            since_pause += 1
            _sleep((1.0 / speed) * random.uniform(0.6, 1.5))
            if since_pause >= next_pause:
                since_pause, next_pause = 0, random.randint(6, 14)
                _sleep(random.uniform(0.25, 0.85))
                if random.random() < 0.06:
                    _sleep(random.uniform(0.9, 1.8))
    except Exception:
        return fallback(selector, text) if fallback else False
    try:  # 打完校验：元素存在但内容为空 → 认为输入未生效，走兜底链
        val = wb.evaluate(
            "(() => { const el = document.querySelector(" + json.dumps(selector) + "); "
            "return el ? (el.value || el.innerText || '') : null; })()")
        if val is not None and not val.strip():
            return fallback(selector, text) if fallback else False
    except Exception:
        pass
    return True


def scroll_human(wb, steps=None, direction=1):
    """分段拟人滚轮（兼具触发懒加载的功能收益）。返回滚动段数。"""
    if not _ENABLED:
        return 0
    steps = steps or random.randint(2, 5)
    x = _LAST_POS["x"] + random.uniform(-40, 40)
    y = _LAST_POS["y"] + random.uniform(-40, 40)
    for _ in range(steps):
        dy = direction * random.randint(240, 560)
        wb.call("cdp", {"method": "Input.dispatchMouseEvent",
                        "params": {"type": "mouseWheel", "x": x, "y": y, "deltaX": 0, "deltaY": dy}})
        _sleep(random.uniform(0.15, 0.6))
    if random.random() < 0.2:  # 末段小幅回滚（真人回看）
        wb.call("cdp", {"method": "Input.dispatchMouseEvent",
                        "params": {"type": "mouseWheel", "x": x, "y": y, "deltaX": 0,
                                   "deltaY": -direction * random.randint(120, 300)}})
        _sleep(random.uniform(0.15, 0.4))
    return steps


def read_pause(text_len, lo=1.2, hi=6.0):
    """按内容长度模拟阅读停留（0.9s + 每 900 字 1s，封顶 hi，加 0~0.8s 抖动）。"""
    if not _ENABLED:
        return 0.0
    t = 0.9 + max(0, text_len) / 900.0
    t = min(max(t, lo), hi) + random.uniform(0, 0.8)
    _sleep(t)
    return t
