# 用户可维护渠道名单与定时任务（v1.4）

何时查看：需要增删/启停监控渠道（新闻媒体网站、自媒体平台、GEO 投放 AI 平台），或配置多任务定时监控时。

## 一、渠道名单维护（customize）

**内置注册表（`scripts/registry_*.py`）保持出厂状态不动**；全部用户定制落盘在
`data/user_channels.json`（可直接编辑，也可走 CLI）。有效名单 = 内置未停用 + 用户自定义启用，
采集管线（媒体层/自媒体层/AI 层）、`channels` 清单、报告与 Excel 全部自动消费有效名单。

无该文件时行为与出厂完全一致（渠道口径 124 / 默认采集 97，地区层 27 按需启用）。

### CLI 速查

```bash
# 查看当前定制与停用清单
!python "scripts/run.py" customize list

# 添加新闻媒体网站（group：tier1 全国权威 / tier2 垂直财经 / tier3 地区主流）
!python "scripts/run.py" customize add-media --id mypaper --name 某某财经报 --domains mypaper.cn,m.mypaper.cn --group tier2
!python "scripts/run.py" customize add-media --id hf_daily --name 合肥日报 --domains hf365.com --group tier3 --region 安徽
# 有公开站内搜索的媒体可带模板（{q}=关键词），命中更准：
!python "scripts/run.py" customize add-media --id mypaper --name 某某财经报 --domains mypaper.cn --site-search "https://so.mypaper.cn/search?kw={q}"

# 添加自媒体平台（method：baidu_site 百度侧写 / wb_insite webbridge 站内直搜 / none 无公开通道）
!python "scripts/run.py" customize add-social --id myapp --name 某某APP --domains myapp.com --method baidu_site

# 添加 GEO 投放 AI 平台（选择器缺省走通用 textarea，异常再按需调整）
!python "scripts/run.py" customize add-ai --id myai --name 某某AI --entry https://ai.example.com --login
!python "scripts/run.py" customize add-ai --id myai --name 某某AI --entry https://ai.example.com --input-mode contenteditable --send-mode enter_then_button

# 停用/启用内置或自定义渠道（停用不删除，随时恢复）
!python "scripts/run.py" customize disable --layer media --id cs      # 例：暂停监测中国证券报
!python "scripts/run.py" customize enable --layer media --id cs

# 移除：自定义渠道直接删除；内置渠道等效停用
!python "scripts/run.py" customize remove --layer social --id myapp

# 恢复出厂（清空全部定制）
!python "scripts/run.py" customize reset
```

### JSON 结构（直接编辑时）

```json
{
  "media":  [{"id": "mypaper", "name": "某某财经报", "domains": ["mypaper.cn"],
              "group": "tier2", "region": "", "site_search": null, "note": ""}],
  "social": [{"id": "myapp", "name": "某某APP", "domains": ["myapp.com"],
              "method": "baidu_site", "fallback": null, "note": ""}],
  "ai":     [{"id": "myai", "name": "某某AI", "entry": "https://ai.example.com",
              "region": "cn", "input_mode": "textarea", "input_selector": "textarea",
              "send_mode": "enter", "web_search": "auto", "login_required": false,
              "stability": "ok", "notes": ""}],
  "disabled": {"media": [], "social": [], "ai": []}
}
```

### 校验红线（非法配置会在添加时报错，不会静默写坏）
- `id`：小写字母/数字/下划线 2~32 位，且不得与同层内置/自定义渠道重名
- 媒体：`group` 限三层之一；tier3 必须带 `region`；无域名时必须给 `note`；`site_search` 必须含 `{q}`
- 自媒体：`method` 限 `baidu_site/wb_insite/none`（`weibo_api/bilibili_api/sogou_wechat` 为内置平台专属通道）；非 `none` 通道必须给域名
- AI 平台：`entry` 必须 https；`region` 限 cn/intl；其余字段缺省自动补齐
- 损坏的 JSON 自动降级为出厂名单（不中断监控），修复后自动生效

### 采集行为说明
- 自定义媒体按 `group` 并入对应层参与采集与报告（地区层同样受 `--regions` 控制）
- 自定义自媒体 `wb_insite` 但无站内选择器配置时，如实降级百度侧写并在报告标注检索方式
- 自定义 AI 平台选择器为通用默认值，首次探测失败参照 `ai_platforms.md` 调参（编辑 JSON 即可）
- 停用的渠道不出现在采集、清单与报告中；`channels` 明细里自定义渠道带『用户自定义』标记

## 二、定时监控（jobs / schedule）

两种模式按需选用：

| 模式 | 命令 | 适用 |
|---|---|---|
| 前台单任务 | `schedule` | 临时盯一个目标，窗口开着才跑（v1.3 模式，保留） |
| 落盘任务库 | `jobs` | **多目标、多频率长期监控**（v1.4 推荐）：任务落盘不丢，`watch` 常驻按各自 cron 到点执行 |

### 调度表达式
标准 5 段 cron 与中文友好写法均可（`schedule --cron` 与 `jobs add --cron` 通用）：

| 写法 | 等价 cron |
|---|---|
| `每天9点` / `每天09:30` | `0 9 * * *` / `30 9 * * *` |
| `每2小时` | `0 */2 * * *` |
| `每30分钟` | `*/30 * * * *` |
| `工作日9点` | `0 9 * * 1-5` |
| `0 9 * * *` | 原样（任意标准 cron） |

### jobs 用法

```bash
# 建任务：目标可给历史 target-id（推荐，口径一致）或 --url/--title/--content/--input-file
!python "scripts/run.py" jobs add --name 每日复测 --cron "每天9点" --target-id "T20260825..."
!python "scripts/run.py" jobs add --name 快讯盯盘 --cron "每2小时" --url "https://..." --keywords "品牌词" --only-ai
!python "scripts/run.py" jobs add --name 地区层周报 --cron "0 8 * * 1" --target-id "T..." --regions 北京,广东

# 查看 / 启停 / 删除 / 手动单跑一次
!python "scripts/run.py" jobs list
!python "scripts/run.py" jobs disable --name 快讯盯盘
!python "scripts/run.py" jobs run --name 每日复测
!python "scripts/run.py" jobs remove --name 快讯盯盘

# 常驻巡检：每 60 秒检查一次，到点任务自动跑（需 croniter：pip install croniter）
!python "scripts/run.py" jobs watch
```

- 任务库落盘 `data/monitor_jobs.json`（关机重启不丢）；每轮结果照常入库 `monitor.db` 并出 Word/Excel 报告，趋势图自动累积
- 每个任务记录 `last_run/last_status/next_run`，`jobs list` 可查；健康快照同步写 `data/scheduler_health.json`
- 任务同样支持 `--skip-ai/--only-ai/--platforms/--no-playwright/--social-mode/--regions` 全套采集选项
- 单任务失败不中断巡检（记 error 后按 cron 继续下一轮）；`watch` 缺 croniter 时如实报错不降级乱跑

## 三、相关文件

| 文件 | 职责 |
|---|---|
| `scripts/user_channels.py` | 用户名单存储/校验/合并（有效名单唯一出口） |
| `scripts/jobs.py` | 定时任务库 + 友好表达式转换 + 常驻巡检 |
| `data/user_channels.json` | 用户渠道定制（无文件 = 出厂名单） |
| `data/monitor_jobs.json` | 定时任务库（无文件 = 无任务） |
