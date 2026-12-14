# 自媒体站内直搜通道手册（v1.1，5 平台）

完整配置在 `scripts/social_insite.py` 的 `INSITE_CONFIGS`。本文件是排障与选择器维护手册。

## 为什么做站内直搜

抖音/小红书/快手/知乎/头条的网页端搜索都有登录墙或 JS 渲染，v1.0 只能走"百度 site:域名"间接侧写——漏检率高（平台内容未必被百度收录）。v1.1 利用 webbridge 驱动**用户真实浏览器（带登录态）**直接在各平台站内搜索，检出的是平台真实索引。

## 各平台要点（2026-08 实测基线）

| 平台 | 搜索入口 | 抽取方式 | 已知坑 |
|---|---|---|---|
| 抖音 | `douyin.com/search/{q}?type=general` | URL 直达；视频卡片链接 `/video/` | 无登录态触发登录墙 → 降级百度侧写 |
| 小红书 | `xiaohongshu.com/search_result?keyword={q}&type=1` | URL 直达；笔记卡片 | 无登录态强制登录弹窗 → 降级 |
| 快手 | `kuaishou.com/search/video?searchKey={q}` | URL 直达，页面过薄时用站内输入框补搜 | 网页端结果稀疏，如实标注 |
| 知乎 | `zhihu.com/search?type=content&q={q}` | URL 直达 + 输入框补搜 | 登录墙最严，有登录态才可取条目 |
| 头条 | `so.toutiao.com/search?keyword={q}&pd=information` | URL 直达；资讯条目+来源 | JS 渲染，等稳参数已放宽 |

## 判定与降级链（social_searcher.check_social wb_insite 分支）

```
webbridge 可用？
├─ 否 → 百度 site: 侧写（报告标注"检索方式=百度侧写"）
└─ 是 → 站内直搜
        ├─ 抽出结果 → hit/partial/miss（相似度判定，与其他通道一致）
        ├─ 无结果且页面命中登录墙/风控特征词 → 渠道异常 → 降级百度侧写
        └─ 无结果且平台明确"暂无结果" → miss（站内真实确认，不降级）
```

`--social-mode baidu` 可强制走旧通道（快速/无浏览器环境）；`webbridge` 模式强推站内（不可用仍如实降级）。

## 抽取双层设计

1. **结构化抽取**：平台专属选择器（`card_selector`/`title_selector`/`author_selector`）在页面内取卡片 → {title,url,author}
2. **通用行抽取**（结构化失败兜底）：从 `page_text()` 按行切分，过滤噪声行（纯数字/时间/计数、纯 UI 词），保留命中关键词或与目标标题相似度 ≥0.35 的行

两层都抽不出才考虑登录墙/无结果判定——**绝不在有结果时误报渠道异常**。

## 选择器维护（平台改版时）

1. 手工在浏览器打开该平台搜索页，F12 定位结果卡片/标题/作者的 class
2. 改 `INSITE_CONFIGS[pid]` 对应字段（多候选逗号分隔，脚本逐一尝试）
3. 跑 `py -3.11 -m pytest tests/test_v11_insite.py -q` 确认抽取链路无回归
4. 结构化选择器失效期间，通用行抽取自动兜底，不影响出报告

## 排障速查

| 症状 | 原因 | 对策 |
|---|---|---|
| 5 平台全部"登录墙降级" | 真实浏览器未登录对应平台 | 用浏览器手工登录一次（登录态持久） |
| 某平台条目为 0 但页面有结果 | 选择器改版 | 通用抽取兜底；按上文更新选择器 |
| 截图缺失 | webbridge screenshot 失败 | 报告自动降级不嵌图，不影响判定 |
| 站内直搜很慢 | wait_answer 等稳 40s 上限 | 属正常（渲染等待）；赶时间用 `--social-mode baidu` |
