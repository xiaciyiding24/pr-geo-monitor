# pr-geo-monitor

<a id="top"></a>

![封面：公关收录 与 GEO 监控 — PR & GEO Monitor](assets/cover.png)

> **中文** · 公关稿收录与 GEO 监控：4 个搜索引擎 + 15 家权威媒体 + 52 家财经媒体 + AI 平台引用检测，导出 Word / Excel
>
> **English** · PR newswire indexing and GEO monitor: 4 search engines, 15 authoritative outlets, 52 financial media plus AI-platform citation checks; Word / Excel export

**Start here / 从这里开始** · [⚡ Quickstart / 30 秒上手](#quickstart) · [English](#english) · [Download ZIP / 下载](https://github.com/xiaciyiding24/pr-geo-monitor/releases/latest/download/pr-geo-monitor.zip) · [All 30 Skills / 全部合集](https://github.com/xiaciyiding24/xiaciyiding24)

**中文** · [English](#english)

---

<!-- quickstart:start -->
## ⚡ 30 秒上手 · 30-second quickstart

**1. 让 Agent 自己装（推荐）**：把本仓库链接发给支持 `SKILL.md` 的 Agent（Claude Code / Codex / WorkBuddy 等），直接说：

> 帮我安装这个 Skill：https://github.com/xiaciyiding24/pr-geo-monitor。阅读 SKILL.md 后，用 pr-geo-monitor 监测这篇新闻稿的全网收录和 AI 平台引用。

**Let your Agent install it (English)**: send this repo URL to a `SKILL.md`-compatible Agent and say:

> Install this skill: https://github.com/xiaciyiding24/pr-geo-monitor. Read SKILL.md and help me with my first task.

**2. 下载 ZIP / Download ZIP**

[![Download ZIP](https://img.shields.io/badge/Download_ZIP-2ea44f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/pr-geo-monitor/releases/latest/download/pr-geo-monitor.zip) [![All 30 Skills](https://img.shields.io/badge/All_30_Skills-0969da?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/xiaciyiding24)

⭐ [喜欢就点个 Star / Star this repo](https://github.com/xiaciyiding24/pr-geo-monitor/stargazers) — 你的 Star 会帮助更多人发现这个 Skill。/ Your star helps more people discover it.

解压后，把仓库根目录（`SKILL.md` 所在处）放进 Agent 的 Skills 目录；也可以从命令行安装：

```bash
# 一条命令安装（推荐，自动识别 SKILL.md）/ one-command install via skills CLI
npx skills@latest add xiaciyiding24/pr-geo-monitor
# 或者 / or clone the repo
git clone https://github.com/xiaciyiding24/pr-geo-monitor.git
```

**English**: unzip the download and put the repository root (where `SKILL.md` lives) into your Agent’s skills directory, or run the git clone command above.

**环境 / Requires**：Python · supports URL / PDF / text / image · [完整说明 / Docs ↓](#english) · [回到顶部 / Top ↑](#top)
<!-- quickstart:end -->

---
网络公关新闻稿与 GEO 监控（v1.9.0）。输入文章链接/标题/正文/关键词（任意组合，支持多链接多目标），自动检测新闻稿的**全网收录与 AI 平台命中情况**。

## 监控范围

- **搜索引擎收录**：百度 / 必应 / 搜狗 / 360
- **全国权威媒体 15 家**：新华网、人民网、央视网、光明网、中国新闻网、新京报、羊城晚报、澎湃、经济日报等
- **垂直财经媒体 52 家**：上海证券报、中国证券报、中国基金报、证券时报、21 世纪经济报道、第一财经、每经、财新、财经网、财联社、Wind 资讯等
- **AI 平台命中**：生成式引擎对稿件的引用与提及

## 输入支持

Word / Excel / CSV / JSON / 图片（OCR）多格式导入，链接、标题、正文、关键词任意组合。

## 目录结构

```
scripts/           # 监控与采集脚本
references/        # 媒体清单与监控方法论
tests/             # 24 个测试用例
v*_验证报告.md     # 版本验证记录(v1.5/v1.6/v1.9)
```



## 使用边界 / Usage boundaries

- **中文**：请先阅读 `SKILL.md` 与仓库内的 `references/`；核验输入、来源、假设与输出，再用于实际决策。涉及外部发送、提交、付款、投资或隐私数据时，最终操作由用户确认。
- **English**: Read `SKILL.md` and the repository references first. Verify inputs, sources, assumptions and outputs before acting. For external messages, submissions, payments, investments or private data, the user should make the final decision.

## License

MIT License © 2026 xiaciyiding24 · 可自由使用、复制、修改、合并、发布、分发、再许可及销售，须保留版权与许可声明。见 [LICENSE](LICENSE)。
## English

**PR newswire indexing & GEO monitor (v1.9.0).** Given article links/titles/text/keywords in any combination (multi-link, multi-target supported), detects nationwide indexing and AI-platform hits: search-engine indexing (Baidu/Bing/Sogou/360), 15 national authoritative media (Xinhua, People's Daily, CCTV...), 52 vertical financial media (Shanghai Securities News, 21st Century Business Herald, Yicai, Caixin...), plus generative-engine citations. Imports Word/Excel/CSV/JSON and images via OCR.

<p align="right"><sub><a href="#top">↑ 中文 / Back to top</a></sub></p>
