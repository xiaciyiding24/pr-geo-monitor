# 搜索引擎通道现状与降级链（2026-08 实测）

## 通道现状

| 引擎 | 通道 | 状态 | 说明 |
|---|---|---|---|
| 百度 | urllib（Referer + BAIDUID cookie） | ✅ 主力 | `rn=50`，解析 `h3.c-title`；验证码时返回 None 触发重试 |
| 必应 | webbridge 真实浏览器 | ✅ 唯一可行 | urllib 已被降级返回无关结果（2026-08 确认失效）；SERP 渲染后解析 `li.b_algo` |
| 搜狗(网页) | urllib | ⚠ 尽力 | antispider 高发，触发即暂停 30s 重试一次 |
| 360 | urllib | ⚠ 尽力 | `h3.res-title` 解析；无结果或反爬时如实标注 |
| 夸克 | — | ❌ 未接入 | 网页端访问超时（2026-08），不在默认渠道内 |

## 关键事实（GEO 根基）

- **必应收录是 AI 命中率的根基**：实测必应全收录的文章，Kimi/DeepSeek 命中最好。优化建议中「Bing URL Submission 提交」由此而来。
- 百度收录偏向：自有生态（百家号）+ 白名单媒体域名；转载通稿经常只收录首发源。
- 百度 `baidu.com/link?url=...` 跳转需二次请求解析真实 URL（`engine_search.resolve_baidu_link`）。

## 降级链

```
百度 urllib → (验证码) → 暂停重试1次 → 标 error
必应 webbridge → (daemon未启动) → 标 skipped（提示启动命令）
搜狗 urllib → (antispider) → 标 error
```

## 相关代码
- `scripts/engine_search.py` — 全部搜索引擎通道
- 收录判定：标题 2-gram 相似度（`common.title_similarity`）≥0.60 命中 / 0.35~0.60 疑似变体
