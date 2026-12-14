# 媒体清单与站内搜索模板（核心 67 家 + 地区 27 家）

完整数据在 `scripts/registry_media.py`（Python 注册表，改它即改全 skill）。本文件说明设计原则与增删方法。

渠道口径：`CORE_MEDIA`（Tier1 15 + Tier2 52 = 67 家）默认采集；`ALL_MEDIA`（+Tier3 地区层，共 94 家）供清单/反查；地区层需 `--regions` 显式启用。总渠道口径 124（另含搜索引擎 4 + 自媒体 10 + AI 平台 16），出厂数字一律以 `run.py channels --json` 为准（有防回归测试对账，勿在本文件写死）。

## 分层

### Tier1 全国权威媒体（15 家）
新华网、人民网、央视网、光明网、中国新闻网、新京报、羊城晚报、澎湃新闻、经济日报、中国青年报、环球网、工人日报、法治日报、科技日报、农民日报

### Tier2 垂直财经媒体（52 家，v1.5 补财经网、v1.6 补全 30 家）
上海证券报、中国证券报、中国基金报、证券时报、证券日报、21世纪经济报道、第一财经、每日经济新闻、财新、财经网、界面新闻、经济观察报、金融时报(中国)、财联社、新浪财经、腾讯新闻/腾讯财经、网易财经/网易号、凤凰财经、东方财富、同花顺、雪球、Wind资讯、经济参考报、金融投资报、期货日报、大众证券报、中国银行保险报、证券市场红周刊、中国经营报、华夏时报、中国经济周刊、中华工商时报、北京商报、中国企业报、新财富、时代周报/时代财经、华尔街见闻、蓝鲸财经、金融界、和讯网、中金在线、证券之星、全景网、搜狐财经、FT中文网、智通财经、格隆汇、36氪、虎嗅、钛媒体、亿欧、投资界

### Tier3 地区主流媒体（27 家，14 省市，v1.3 新增，--regions 按需启用）

| 地区 | 媒体（域名） |
|---|---|
| 北京 | 北京日报（bjd.com.cn）、北京青年报（ynet.com） |
| 上海 | 解放日报/上观新闻（jfdaily.com）、文汇报（whb.cn）、新民晚报（xinmin.cn） |
| 广东 | 南方日报/南方网（southcn.com）、南方都市报（oeeee.com）、广州日报/大洋网（dayoo.com）、深圳特区报/深圳新闻网（sznews.com） |
| 浙江 | 浙江日报/潮新闻（zjol.com.cn）、钱江晚报（qjwb.com.cn）、都市快报/杭州网（hangzhou.com.cn） |
| 江苏 | 新华日报/交汇点（xhby.net）、扬子晚报（yzwb.net）、中国江苏网（jschina.com.cn） |
| 四川 | 四川在线（scol.com.cn）、封面新闻（thecover.cn） |
| 湖北 | 湖北日报/荆楚网（cnhubei.com）、长江日报/长江网（cjn.cn） |
| 山东 | 大众日报/大众网（dzwww.com）、齐鲁晚报/齐鲁壹点（qlwb.com.cn） |
| 重庆 | 重庆日报/重庆新闻网（cqnews.net） |
| 陕西 | 华商报/华商网（hsw.cn） |
| 湖南 | 湖南日报/华声在线（voc.com.cn） |
| 河南 | 大河报/大河网（dahe.cn） |
| 天津 | 北方网（enorth.com.cn） |
| 河北 | 河北日报/河北新闻网（hebnews.cn） |

地区层说明：每家必带 `region` 字段（省/市名）与可 `site:` 检索的域名；无站内搜索模板（全走 `site:`）；`regional_pool(regions)` 按省/市筛选（`all` 或列表，支持“北京”命中“北京市”类包含匹配）；与核心层零重复。

## 检测方法

1. **site: 检索**（主通道）：`site:域名 标题` → 百度通道 → 标题相似度判定
2. **站内搜索**（补充，仅部分媒体有公开模板）：`site_search` 字段非 None 的媒体（人民网/光明网/澎湃/环球/中证网/一财/每经/财新/界面/财联社/新浪）会叠加站内搜索结果去重合并
3. Wind资讯：无公开网页（终端产品），`domains=[]` 自动标 skipped 并注明走公众号通道（自媒体层检测『Wind资讯』）

## 增删媒体

> **v1.4 起首选 `customize` 子命令**（用户定制落盘 `data/user_channels.json`，内置注册表保持出厂不动）：
> `python scripts/run.py customize add-media --id xxx --name 媒体名 --domains example.com --group tier2`；
> 字段规范与停用/恢复见 `custom_channels.md`。以下直接改代码的方式仅适用于修改出厂内置名单。

在 `registry_media.py` 对应列表加/删一条：
```python
{"id": "xxx", "name": "媒体名", "domains": ["example.com"], "site_search": None 或 "https://.../{q}", "note": "一句话备注"}
# 地区层（TIER3_REGIONAL）额外必带："region": "省/市名"
```
要求：id 唯一；domains 至少一个（否则视为无公开网页）；site_search 模板用 `{q}` 占位；地区层与核心层不得重复。改后跑 `py -3.11 -m pytest tests -q` 验证（注册表完整性有测试守护）。

## 注意

- 部分媒体移动站/子站域名不同（如新京报 bjnews.com.cn 与北京日报集团 bjd.com.cn），`domains` 列表可放多个，`site:` 检测默认只取前 2 个（`check_media(max_domains=2)`）。
- `media_by_domain()` 可按 URL 反查媒体——用于把搜索引擎层的结果归属到媒体层。
