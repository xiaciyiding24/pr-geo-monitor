# AI 平台操作要点与已知坑（16 家：国内 12 + 国际 4）

完整配置在 `scripts/registry_ai.py`（家数以 `run.py channels --json` 的 `ai` 字段为准）。本文件是排障手册。

> v1.4：新增/停用 AI 平台首选 `customize add-ai / disable`（落盘 `data/user_channels.json`）；
> 自定义平台选择器异常时参照下表字段含义调参（编辑 JSON 即可），说明见 `custom_channels.md`。

## 各平台要点

下表前 13 家为 2026-08-20 实测口径；扣子/百川智能/零一万物为 v1.7 按注册表补录，**通道字段（输入/发送/联网）取自 `registry_ai.py`，行为尚未逐家实测**，首轮跑测后请回填状态列。

| 平台 | 输入 | 发送 | 联网 | 状态 | 坑与对策 |
|---|---|---|---|---|---|
| Kimi | contenteditable | 回车 | 默认开 | ✅ 稳 | 命中率实测最高 |
| 豆包 | contenteditable | 回车+按钮兜底 | 默认开 | ✅ 稳 | isTrusted 检查→CDP 可信输入兜底（smart_type 已内置） |
| DeepSeek | textarea | 回车 | 需开『智能搜索』 | ✅ 稳 | 服务端偶发超时→wait_answer 失败自动重发一次 |
| 腾讯元宝 | textarea | 回车 | 默认开 | ✅ 稳 | 命中靠微信公众号收录（建议公众号矩阵必发） |
| 智谱清言 | textarea | 回车 | 自动 | ✅ 稳 | 有幻觉→判定比对数字 |
| 文心一言 | textarea | 回车 | 自动（带『共参考X篇』） | ✅ 稳 | 偶发严重幻觉 |
| 通义千问 | textarea | 回车 | 自动 | ⚠ 受限 | 回答不生成（登录态/服务端）→重试后标『渠道受限』 |
| 纳米AI | textarea | 回车 | 自动 | ⚠ 受限 | chat 页持续空白→标『渠道受限』 |
| 讯飞星火 | textarea | 回车 | 自动 | ⚠ 受限 | 强制登录→浏览器有登录态则可用，否则标受限 |
| 扣子 | textarea | 回车 | 自动 | 🔍 待实测 | 字节跳动智能体平台，`login_required=true`：无登录态时按渠道受限处理，不判『未收录』 |
| 百川智能 | textarea | 回车 | 自动 | 🔍 待实测 | 未登录可用；入口 `baichuan-ai.com` |
| 零一万物 | textarea | 回车 | 自动 | 🔍 待实测 | 未登录可用；入口 `lingyiwanwu.com` |
| ChatGPT | textarea#prompt-textarea | 回车 | 提问触发 | intl | 网络不可达自动跳过 |
| Perplexity | textarea | 回车 | 默认开 | intl | GEO 价值高 |
| Gemini | rich-textarea | 回车 | 自动 | intl | 需 Google 登录态 |
| Copilot | textarea | 回车 | 默认开 | intl | 必应系，国内可直达概率高 |

## 输入/发送兜底链（wb.py 已内置）

```
输入：fill → type_js(原生setter+事件) → CDP Input.insertText（可信）
发送：CDP 回车(keyDown+keyUp) → CDP 鼠标点按钮坐标 → JS 合成回车
回答：wait_answer 轮询 page_text，连续3次长度稳定即完成（最长150s）
```

## Windows 大坑（必读）

- **中文参数不得经 shell 内联**：必须走 JSON 文件 + `curl.exe --data-binary @file`，否则中文被 corrupt 成 `?`（wb.py 的 call() 内部 json.dumps 已规避，直接调 Python API 无此问题；只在手工 curl 时注意）
- webbridge daemon 启动：`~/.kimi-webbridge/bin/kimi-webbridge.exe start`，接口 `http://127.0.0.1:10086/command`
- 截图保存路径必须是绝对路径（webbridge 以 daemon 进程视角写文件）

## 判定规则（ai_prober.judge_hit）

- 命中(true)：标题出现/高相似 且 关键数字过半正确
- 部分(partial)：标题相似 0.35~0.55 或 数字部分命中（典型=同源通稿变体）
- 未命中(false)：明确『检索不到/不知道』话术，或数字全错
- **铁律：必须比对 key_facts 数字**——实测案例：元宝把 78.02% 答成 52.6%（通稿变体数字幻觉）
