# -*- coding: utf-8 -*-
"""kimi-webbridge 客户端（增强版）：驱动用户真实浏览器（登录态）操作 AI 平台。

在 llm_crawl_survey/wb.py 基础上封装为类，增加：
- daemon 存活检查（ping）
- navigate / snapshot / click / fill / evaluate / screenshot
- CDP 可信输入兜底（Input.insertText + dispatchKeyEvent，对付 isTrusted 检查的平台）
- wait_answer 轮询（snapshot 文本稳定即认为回答完成）
- Windows 坑：中文参数全部走 JSON 内部编码，不经 shell

daemon 启动（Windows）：~/.kimi-webbridge/bin/kimi-webbridge.exe start
"""
import json
import time
import urllib.request

DAEMON = "http://127.0.0.1:10086/command"
SESSION = "pr-geo-monitor"


class WebBridgeError(Exception):
    pass


class WebBridge:
    def __init__(self, daemon=DAEMON, session=SESSION, timeout=180):
        self.daemon = daemon
        self.session = session
        self.timeout = timeout

    # ---------- 基础 ----------
    def call(self, action, args=None, timeout=None):
        body = {"action": action, "args": args or {}, "session": self.session}
        req = urllib.request.Request(
            self.daemon, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def ping(self):
        try:
            r = self.call("list_tabs", timeout=5)
            return bool(r.get("ok", True) or r.get("data"))
        except Exception:
            return False

    # ---------- 页面操作 ----------
    def navigate(self, url, new_tab=False, group_title=None, timeout=None):
        args = {"url": url}
        if new_tab:
            args["newTab"] = True
        if group_title:
            args["group_title"] = group_title
        return self.call("navigate", args, timeout=timeout)

    def snapshot(self):
        return self.call("snapshot")

    def snapshot_text(self):
        """无障碍树转纯文本（用于判断页面状态与找输入框 ref）。"""
        r = self.snapshot()
        tree = r.get("data", {}).get("tree")
        if isinstance(tree, str):
            return tree
        return json.dumps(tree, ensure_ascii=False)

    def page_text(self):
        r = self.call("evaluate", {"code": "document.body.innerText"})
        return r.get("data", {}).get("value", "") or ""

    def click(self, selector):
        return self.call("click", {"selector": selector})

    def click_ref(self, ref):
        return self.call("click", {"ref": ref})

    def fill(self, selector, value):
        return self.call("fill", {"selector": selector, "value": value})

    def evaluate(self, code):
        r = self.call("evaluate", {"code": code})
        return r.get("data", {}).get("value")

    def screenshot(self, path):
        return self.call("screenshot", {"format": "png", "path": path})

    def wait(self, seconds):
        time.sleep(seconds)

    # ---------- 输入兜底链 ----------
    def type_js(self, selector, text):
        """原生 setter + input/change 事件注入（适配 React 受控 textarea/contenteditable）。"""
        code = (
            "(() => { const el = document.querySelector(" + json.dumps(selector) + ") "
            "|| document.querySelector('[contenteditable=\"true\"]') || document.querySelector('textarea'); "
            "if (!el) return 'NO_EL'; el.focus(); "
            "if (el.tagName === 'TEXTAREA' || el.tagName === 'INPUT') { "
            "const proto = el.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype; "
            "const setter = Object.getOwnPropertyDescriptor(proto, 'value').set; "
            "setter.call(el, " + json.dumps(text) + "); "
            "el.dispatchEvent(new Event('input', {bubbles:true})); "
            "el.dispatchEvent(new Event('change', {bubbles:true})); } "
            "else { const s = window.getSelection(); s.selectAllChildren(el); s.deleteFromDocument(); "
            "document.execCommand('insertText', false, " + json.dumps(text) + "); } "
            "return 'TYPED'; })()"
        )
        return self.evaluate(code)

    def cdp_insert_text(self, text):
        """CDP 可信文本输入（绕过 isTrusted 检查）。需先 focus 输入框。"""
        return self.call("cdp", {"method": "Input.insertText", "params": {"text": text}})

    def cdp_press_enter(self):
        """CDP 可信回车（keyDown char=Enter → keyUp）。"""
        for method, extra in (("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Enter",
                                                          "code": "Enter", "windowsVirtualKeyCode": 13}),
                              ("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Enter",
                                                          "code": "Enter", "windowsVirtualKeyCode": 13})):
            self.call("cdp", {"method": method, "params": extra})
        return True

    def cdp_click_xy(self, selector):
        """按元素中心坐标做 CDP 可信鼠标点击（对付合成 click 无效的发送按钮）。"""
        rect = self.evaluate(
            "(() => { const el = document.querySelector(" + json.dumps(selector) + "); "
            "if (!el) return null; const r = el.getBoundingClientRect(); "
            "return JSON.stringify({x: r.x + r.width/2, y: r.y + r.height/2}); })()")
        if not rect:
            return False
        try:
            pos = json.loads(rect)
        except Exception:
            return False
        x, y = pos["x"], pos["y"]
        for t in ("mousePressed", "mouseReleased"):
            self.call("cdp", {"method": "Input.dispatchMouseEvent",
                              "params": {"type": t, "x": x, "y": y, "button": "left",
                                         "clickCount": 1}})
        return True

    def smart_type(self, selector, text):
        """输入兜底链：fill → type_js → CDP insertText。成功任一即返回 True。"""
        try:
            self.fill(selector, text)
            val = self.evaluate(
                "(() => { const el = document.querySelector(" + json.dumps(selector) + "); "
                "return el ? (el.value || el.innerText || '').slice(0, 20) : ''; })()")
            if val and val.strip():
                return True
        except Exception:
            pass
        try:
            if self.type_js(selector, text) == "TYPED":
                return True
        except Exception:
            pass
        try:
            self.evaluate(
                "(() => { const el = document.querySelector(" + json.dumps(selector) + ") "
                "|| document.querySelector('[contenteditable=\"true\"]'); if (el) el.focus(); })()")
            self.cdp_insert_text(text)
            return True
        except Exception:
            return False

    def smart_send(self, platform):
        """发送兜底链：CDP 回车 → 点发送按钮（selector 可配）→ JS 合成回车。"""
        try:
            self.cdp_press_enter()
            return True
        except Exception:
            pass
        btn = platform.get("button_selector")
        if btn:
            try:
                if self.cdp_click_xy(btn):
                    return True
            except Exception:
                pass
        try:
            self.evaluate(
                "(() => { const el = document.activeElement || document.querySelector('textarea'); "
                "if (el) el.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', code:'Enter', keyCode:13, bubbles:true})); })()")
            return True
        except Exception:
            return False

    # ---------- 回答轮询 ----------
    def wait_answer(self, stable_rounds=3, interval=4, max_wait=120, min_len=30, exclude=""):
        """轮询页面文本直到连续 stable_rounds 次长度稳定且超过 min_len → 全文。

        exclude：问题文本。页面回显的问题不计入长度（否则问题本身超过 min_len
        会造成"回答未开始即稳定"的假完成——2026-08-25 冒烟实测坑）。
        """
        def eff_len(text):
            return len(text.replace(exclude, "")) if exclude else len(text)

        last, stable = -1, 0
        deadline = time.time() + max_wait
        text = ""
        while time.time() < deadline:
            time.sleep(interval)
            try:
                text = self.page_text()
            except Exception:
                continue
            n = eff_len(text)
            if n > min_len and n == last:
                stable += 1
                if stable >= stable_rounds:
                    return text
            else:
                stable = 0
            last = n
        return text
