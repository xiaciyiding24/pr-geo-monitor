# -*- coding: utf-8 -*-
"""AI 平台注册表（GEO 检测目标）。

出厂规模以代码为准：`len(AI_PLATFORMS)` = 16（region=cn 12 家 + intl 4 家），
对账命令 `python scripts/run.py channels --json` 的 `ai` 字段（有防回归测试）。

字段说明：
  id / name / region  标识 / 展示名 / cn|intl
  entry               入口 URL
  input_mode          textarea | contenteditable（决定注入方式）
  input_selector      输入框选择器（找不到时自动回退 '[contenteditable="true"]' / 'textarea'）
  send_mode           enter=回车发送 | button=点发送按钮（selector） | enter_then_button=先回车再兜底点按钮
  web_search          auto=默认联网 | toggle=需手动开联网开关（尽力） | unknown
  login_required      是否需要登录才能对话
  stability           ok=实测稳定 | limited=有已知障碍（登录墙/渲染/回答不生成），带重试并如实标注
  notes               平台操作要点（2026-08-20 llm_crawl_survey 实测结论）
"""

AI_PLATFORMS = [
    # ---------------- 国内 12 家（v1.7：新增扣子/百川/零一万物） ----------------
    {"id": "kimi", "name": "Kimi", "region": "cn",
     "entry": "https://kimi.com", "input_mode": "contenteditable",
     "input_selector": '[contenteditable="true"]', "send_mode": "enter",
     "web_search": "auto", "login_required": False, "stability": "ok",
     "notes": "联网默认开，实测命中率最高（必应收录传导好）"},
    {"id": "doubao", "name": "豆包", "region": "cn",
     "entry": "https://www.doubao.com/chat/", "input_mode": "contenteditable",
     "input_selector": '[contenteditable="true"]', "send_mode": "enter_then_button",
     "button_selector": "div.send-btn-wrapper button",
     "web_search": "auto", "login_required": False, "stability": "ok",
     "notes": "未登录可用，联网默认开；contenteditable 编辑器，isTrusted 检测需 CDP 可信输入兜底"},
    {"id": "deepseek", "name": "DeepSeek", "region": "cn",
     "entry": "https://chat.deepseek.com/", "input_mode": "textarea",
     "input_selector": "textarea", "send_mode": "enter",
     "web_search": "toggle", "toggle_hint": "左下角『智能搜索』开关，尽力开启",
     "login_required": False, "stability": "ok",
     "notes": "需开『智能搜索』才联网；服务端偶发回答生成超时，内置指数退避重试"},
    {"id": "yuanbao", "name": "腾讯元宝", "region": "cn",
     "entry": "https://yuanbao.tencent.com/chat", "input_mode": "textarea",
     "input_selector": "textarea", "send_mode": "enter",
     "web_search": "auto", "login_required": False, "stability": "ok",
     "notes": "游客态可用；命中高度依赖微信公众号收录（建议公众号矩阵必发）"},
    {"id": "chatglm", "name": "智谱清言", "region": "cn",
     "entry": "https://chatglm.cn", "input_mode": "textarea",
     "input_selector": "textarea", "send_mode": "enter",
     "web_search": "auto", "login_required": False, "stability": "ok",
     "notes": "未登录自动联网；偶有幻觉，判定必须比对数字"},
    # v1.7 新增：扣子/Coze（字节跳动智能体平台）
    {"id": "coze", "name": "扣子", "region": "cn",
     "entry": "https://www.coze.cn/", "input_mode": "textarea",
     "input_selector": "textarea", "send_mode": "enter",
     "web_search": "auto", "login_required": True, "stability": "ok",
     "notes": "字节跳动智能体平台，需登录；内置联网搜索能力，GEO检测价值高"},
    # v1.7 新增：百川智能
    {"id": "baichuan", "name": "百川智能", "region": "cn",
     "entry": "https://www.baichuan-ai.com/", "input_mode": "textarea",
     "input_selector": "textarea", "send_mode": "enter",
     "web_search": "auto", "login_required": False, "stability": "ok",
     "notes": "百川大模型，支持联网搜索，未登录可用"},
    # v1.7 新增：零一万物
    {"id": "wanwu", "name": "零一万物", "region": "cn",
     "entry": "https://www.lingyiwanwu.com/", "input_mode": "textarea",
     "input_selector": "textarea", "send_mode": "enter",
     "web_search": "auto", "login_required": False, "stability": "ok",
     "notes": "零一万物大模型，支持联网搜索"},
    {"id": "wenxin", "name": "文心一言", "region": "cn",
     "entry": "https://yiyan.baidu.com", "input_mode": "textarea",
     "input_selector": "textarea", "send_mode": "enter",
     "web_search": "auto", "login_required": False, "stability": "ok",
     "notes": "未登录自动联网（回答带『共参考X篇资料』）；偶发数据幻觉"},
    {"id": "tongyi", "name": "通义千问", "region": "cn",
     "entry": "https://www.tongyi.com/", "input_mode": "textarea",
     "input_selector": "textarea", "send_mode": "enter",
     "web_search": "auto", "login_required": True, "stability": "limited",
     "notes": "2026-08 实测存在登录态/服务端限制（回答不生成），重试3次仍失败则标『渠道受限』"},
    {"id": "nano", "name": "纳米AI(360)", "region": "cn",
     "entry": "https://www.n.cn/", "input_mode": "textarea",
     "input_selector": "textarea", "send_mode": "enter",
     "web_search": "auto", "login_required": True, "stability": "limited",
     "notes": "2026-08 实测跳转 chat 页后偶发持续空白，重试后仍空白则标『渠道受限』"},
    {"id": "xinghuo", "name": "讯飞星火", "region": "cn",
     "entry": "https://xinghuo.xfyun.cn/disk", "input_mode": "textarea",
     "input_selector": "textarea", "send_mode": "enter",
     "web_search": "auto", "login_required": True, "stability": "limited",
     "notes": "强制登录；若 webbridge 浏览器内有已登录态则可用，否则标『需登录（渠道受限）』"},
    # ---------------- 国际 4 家（尽力，不可达自动跳过） ----------------
    {"id": "chatgpt", "name": "ChatGPT", "region": "intl",
     "entry": "https://chatgpt.com/", "input_mode": "textarea",
     "input_selector": "textarea#prompt-textarea", "send_mode": "enter",
     "web_search": "toggle", "toggle_hint": "回答联网问题会自动触发搜索",
     "login_required": False, "stability": "intl",
     "notes": "依赖网络可达与浏览器登录态；不可达自动标『跳过』，不中断整轮检测"},
    {"id": "perplexity", "name": "Perplexity", "region": "intl",
     "entry": "https://www.perplexity.ai/", "input_mode": "textarea",
     "input_selector": "textarea", "send_mode": "enter",
     "web_search": "auto", "login_required": False, "stability": "intl",
     "notes": "默认联网检索，GEO 检测价值高；依赖网络可达"},
    {"id": "gemini", "name": "Gemini", "region": "intl",
     "entry": "https://gemini.google.com/", "input_mode": "rich-textarea",
     "input_selector": "rich-textarea", "send_mode": "enter",
     "web_search": "auto", "login_required": True, "stability": "intl",
     "notes": "需 Google 登录态；国内网络不可达时自动跳过"},
    {"id": "copilot", "name": "Copilot", "region": "intl",
     "entry": "https://copilot.microsoft.com/", "input_mode": "textarea",
     "input_selector": "textarea", "send_mode": "enter",
     "web_search": "auto", "login_required": False, "stability": "intl",
     "notes": "必应系引擎，国内可直达概率较高"},
]

CN_PLATFORMS = [p for p in AI_PLATFORMS if p["region"] == "cn"]
INTL_PLATFORMS = [p for p in AI_PLATFORMS if p["region"] == "intl"]


def get_platform(pid):
    """查平台（v1.4：含用户自定义；已停用渠道视为不存在）。"""
    import user_channels
    return user_channels.find("ai", pid)
