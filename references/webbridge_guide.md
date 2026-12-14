# webbridge 使用指南（AI 平台驱动基础）

webbridge = 本地守护进程，驱动**用户真实浏览器**（带登录态），这是绕过 AI 平台反自动化的根本手段。
v1.1 起同样驱动自媒体站内直搜（抖音/小红书/快手/知乎/头条），详见 `references/insite_search.md`。

## 启动与探测

```bash
~/.kimi-webbridge/bin/kimi-webbridge.exe start    # Windows
# 接口：POST http://127.0.0.1:10086/command  {"action":..., "args":..., "session":...}
# 健康检查：python scripts/run.py probe
```

## Python API（scripts/wb.py，推荐用法）

```python
from wb import WebBridge
wb = WebBridge(session="pr-geo-monitor")
wb.ping()                        # 存活检查
wb.navigate("https://kimi.com", new_tab=True, group_title="pr-geo GEO检测")
wb.smart_type("textarea", "问题文本")   # 输入兜底链：fill→type_js→CDP
wb.smart_send(platform_cfg)             # 发送兜底链：CDP回车→点按钮→JS回车
answer = wb.wait_answer(max_wait=150)   # 轮询回答稳定
wb.screenshot(r"D:\abs\path.png")       # 截图（必须绝对路径）
```

## 命令清单（底层 action）

| action | 用途 |
|---|---|
| navigate | 打开 URL（newTab/group_title 分组） |
| snapshot | 无障碍树（找元素 ref） |
| click / fill | 按 selector 点击/填充 |
| evaluate | 执行 JS（async 支持） |
| cdp | 原始 CDP（Input.insertText / dispatchKeyEvent / dispatchMouseEvent）|
| screenshot | 截图 |
| network | 网络抓包（未在本 skill 使用，备用） |

## CDP 可信操作模板（对付 isTrusted 检查）

```python
# 文本输入（先 focus 输入框）
wb.cdp_insert_text("中文问题文本")
# 回车
wb.cdp_press_enter()
# 按坐标点击（先 evaluate getBoundingClientRect 算中心）
wb.cdp_click_xy("div.send-btn-wrapper button")
```

## 排障

| 症状 | 原因 | 对策 |
|---|---|---|
| ping() False | daemon 未启动 | 执行 start 命令 |
| 输入框找不到 | 登录墙/改版 | snapshot 人工看结构，更新 registry_ai.py 选择器 |
| 文本打入但不发送 | isTrusted 检查 | smart_type 已走 CDP；仍失败用 cdp_click_xy 点发送按钮 |
| 回答一直不出 | 服务端限流（DeepSeek 常见） | wait_answer 自动重发一次；仍失败标渠道受限 |
| 中文变问号 | shell 内联中文 | 一律走 Python API 或 JSON 文件 + curl.exe --data-binary @file |
