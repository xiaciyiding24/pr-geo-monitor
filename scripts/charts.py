# -*- coding: utf-8 -*-
"""matplotlib 图表生成（中文零乱码方案：Agg 后端 + 本机字体自动探测）。

产出（PNG, dpi=200, 白底）：
1. coverage_bar.png      各渠道组收录率分组柱状图
2. geo_matrix.png        AI 平台 GEO 命中堆叠条形图（国内/国际）
3. sentiment_pie.png     情感分布饼图
4. mentions_bar.png      各渠道组提及数条形图
5. trend_line.png        历史趋势折线（多轮监控时生成，单轮跳过）
6. geo_score.png         AI 平台 GEO 量化评分卡（v1.3，≥4 家有分时生成）
"""
import os

CHART_FONT = {"chosen": None}


def setup_font():
    """本机可用中文字体探测（防 findfont 告警与方块乱码）。幂等。"""
    if CHART_FONT["chosen"]:
        return CHART_FONT["chosen"]
    try:
        import matplotlib
        matplotlib.use("Agg")  # 无窗口环境必须
        import matplotlib.pyplot as plt
        import matplotlib.font_manager as fm
        candidates = ["Microsoft YaHei", "SimHei", "SimSun", "Noto Sans CJK SC", "DejaVu Sans"]
        available = set(f.name for f in fm.fontManager.ttflist)
        chosen = next((f for f in candidates if f in available), "DejaVu Sans")
        plt.rcParams["font.sans-serif"] = [chosen]
        plt.rcParams["axes.unicode_minus"] = False  # 负号方块修复
        CHART_FONT["chosen"] = chosen
        return chosen
    except Exception:
        CHART_FONT["chosen"] = "DejaVu Sans"
        return "DejaVu Sans"


COLORS = {"blue": "#1F4E79", "mid": "#2E86C1", "red": "#C0392B",
          "green": "#27AE60", "orange": "#F39C12", "gray": "#95A5A6"}


def _save(fig, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    import matplotlib.pyplot as plt
    plt.close(fig)


def coverage_bar(groups, path):
    """渠道组收录率柱状图。groups: metrics.group_stats 输出。"""
    setup_font()
    import matplotlib.pyplot as plt
    names = [d["label"] for d in groups.values()]
    rates = [d["rate"] * 100 for d in groups.values()]
    tested = [d["effective"] for d in groups.values()]
    fig, ax = plt.subplots(figsize=(9, 5))
    bars = ax.bar(names, rates, color=COLORS["blue"], width=0.55)
    for b, r, t in zip(bars, rates, tested):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 2,
                f"{r:.0f}%\n(n={t})", ha="center", va="bottom", fontsize=9)
    ax.set_ylim(0, 115)
    ax.set_ylabel("收录/命中率 (%)")
    ax.set_title("各渠道层收录/命中率")
    _style_ax(ax)
    _save(fig, path)
    return path


def geo_matrix(geo, path):
    """AI 平台命中堆叠条形图。geo: metrics.geo_summary 输出。"""
    setup_font()
    import matplotlib.pyplot as plt
    cats = ["国内平台", "国际平台"]
    hits = [geo["cn"]["hit"], geo["intl"]["hit"]]
    partials = [geo["cn"]["partial"], geo["intl"]["partial"]]
    misses = [geo["cn"]["miss"], geo["intl"]["miss"]]
    errs = [geo["cn"]["error"] + geo["cn"]["skipped"], geo["intl"]["error"] + geo["intl"]["skipped"]]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    left = [0, 0]
    for vals, label, color in ((hits, "命中", COLORS["green"]),
                               (partials, "部分命中", COLORS["orange"]),
                               (misses, "未命中", COLORS["gray"]),
                               (errs, "异常/跳过", COLORS["red"])):
        bars = ax.barh(cats, vals, left=left, color=color, label=label, height=0.5)
        for b, v, l in zip(bars, vals, left):
            if v > 0:
                ax.text(l + v / 2, b.get_y() + b.get_height() / 2, str(v),
                        ha="center", va="center", fontsize=10, color="white")
        left = [a + b for a, b in zip(left, vals)]
    ax.set_xlabel("平台数")
    ax.set_title("AI 平台 GEO 检测结果分布")
    ax.legend(loc="lower right", fontsize=9)
    ax.invert_yaxis()
    _style_ax(ax)
    _save(fig, path)
    return path


def sentiment_pie(dist, path):
    """情感分布饼图。dist: {positive, neutral, negative}。"""
    setup_font()
    import matplotlib.pyplot as plt
    labels_map = {"positive": "正面", "neutral": "中性", "negative": "负面"}
    keys = [k for k in ("positive", "neutral", "negative") if dist.get(k, 0) > 0]
    vals = [dist[k] for k in keys]
    if not vals:
        vals, keys = [1], ["neutral"]
    colors = {"positive": COLORS["green"], "neutral": COLORS["mid"], "negative": COLORS["red"]}
    fig, ax = plt.subplots(figsize=(6.4, 4.8))
    ax.pie(vals, labels=[labels_map[k] for k in keys], autopct="%1.0f%%", startangle=90,
           colors=[colors[k] for k in keys],
           textprops={"fontsize": 11})
    ax.set_title("提及内容情感分布")
    _save(fig, path)
    return path


def mentions_bar(spread, path):
    """各渠道组提及数条形图。spread: metrics.spread_summary 输出。"""
    setup_font()
    import matplotlib.pyplot as plt
    from metrics import GROUP_LABELS
    per = spread.get("per_group", {})
    names = [GROUP_LABELS.get(g, g) for g in per]
    vals = list(per.values())
    fig, ax = plt.subplots(figsize=(9, 4.6))
    bars = ax.bar(names, vals, color=COLORS["mid"], width=0.55)
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.3, str(v),
                ha="center", va="bottom", fontsize=10)
    ax.set_ylabel("提及条数")
    ax.set_title("各渠道层提及条数")
    _style_ax(ax)
    _save(fig, path)
    return path


def trend_line(history, path):
    """历史趋势：收录率与 GEO 命中率随轮次变化。history: [{date, cov_rate, geo_rate}]。"""
    if not history or len(history) < 2:
        return None
    setup_font()
    import matplotlib.pyplot as plt
    dates = [h["date"] for h in history]
    cov = [h["cov_rate"] * 100 for h in history]
    geo = [h["geo_rate"] * 100 for h in history]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    ax.plot(dates, cov, marker="o", color=COLORS["blue"], label="整体收录率")
    ax.plot(dates, geo, marker="s", color=COLORS["red"], label="GEO 命中率")
    for x, y in zip(dates, cov):
        ax.text(x, y + 2, f"{y:.0f}%", fontsize=8, ha="center")
    for x, y in zip(dates, geo):
        ax.text(x, y - 5, f"{y:.0f}%", fontsize=8, ha="center")
    ax.set_ylabel("比率 (%)")
    ax.set_title("监控指标趋势（历史轮次）")
    ax.legend(fontsize=9)
    _style_ax(ax)
    _save(fig, path)
    return path


def geo_score_bar(geo_scores, path):
    """AI 平台 GEO 量化评分条形图（v1.3）。geo_scores: metrics.geo_score_card 输出。
    仅绘参与评分（score 非 None）的平台；按分数降序。"""
    scored = [s for s in geo_scores if s.get("score") is not None]
    if not scored:
        return None
    scored.sort(key=lambda s: s["score"])
    setup_font()
    import matplotlib.pyplot as plt
    names = [s["platform"] for s in scored]
    vals = [s["score"] for s in scored]
    colors = [COLORS["green"] if v >= 80 else (COLORS["orange"] if v >= 50 else COLORS["gray"])
              for v in vals]
    fig, ax = plt.subplots(figsize=(9, max(4.0, 0.55 * len(names) + 1.5)))
    bars = ax.barh(names, vals, color=colors, height=0.6)
    for b, v, s in zip(bars, vals, scored):
        ax.text(v + 1.5, b.get_y() + b.get_height() / 2, f"{v}（{s['note']}）",
                va="center", fontsize=8)
    ax.set_xlim(0, 115)
    ax.set_xlabel("GEO 量化得分（满分 100）")
    ax.set_title("AI 平台 GEO 量化评分卡")
    _style_ax(ax)
    _save(fig, path)
    return path


def geo_decay_chart(geo_hist, path):
    """v1.5 GEO 曝光衰减矩阵：每平台命中态随轮次变化（命中=1 部分=0.5 未命中=0，
    缺测断点）。geo_hist: storage.geo_history 输出 [{date, platforms:{名:status}}]。
    ≥2 轮且有平台数据时才生成，否则返回 None。"""
    rounds = [r for r in (geo_hist or []) if r.get("platforms")]
    if len(rounds) < 2:
        return None
    setup_font()
    import matplotlib.pyplot as plt
    names = []
    for r in rounds:
        for n in r["platforms"]:
            if n not in names:
                names.append(n)
    if not names:
        return None
    dates = [r["date"] for r in rounds]
    score_map = {"hit": 1.0, "partial": 0.5, "miss": 0.0}
    fig, ax = plt.subplots(figsize=(max(9.0, 0.9 * len(dates) + 4.5), max(4.5, 0.5 * len(names) + 1.8)))
    for n in names:
        xs, ys = [], []
        for i, r in enumerate(rounds):
            st = r["platforms"].get(n)
            if st in score_map:  # error/skipped/缺测 → 断点，不画
                xs.append(i)
                ys.append(score_map[st])
        if xs:
            ax.plot(xs, ys, marker="o", markersize=4, linewidth=1.4, label=n)
    ax.set_xticks(range(len(dates)))
    ax.set_xticklabels(dates, fontsize=9)
    ax.set_yticks([0, 0.5, 1.0])
    ax.set_yticklabels(["未命中", "部分", "命中"], fontsize=9)
    ax.set_ylim(-0.15, 1.25)
    ax.set_title("GEO 曝光衰减矩阵（各 AI 平台命中态 × 轮次）")
    ax.legend(loc="upper right", fontsize=7, ncol=2, framealpha=0.5)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    _style_ax(ax)
    _save(fig, path)
    return path


def _style_ax(ax):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle="--", alpha=0.4)


def generate_all(metrics_data, out_dir, history=None, geo_history=None):
    """一键生成全部图表 → {name: path}。matplotlib 缺失时返回 {}（调用方降级纯表格）。
    v1.5：geo_history（storage.geo_history 输出）≥2 轮时追加衰减矩阵图。"""
    try:
        setup_font()
    except ImportError:
        return {}
    charts = {}
    try:
        charts["coverage_bar"] = coverage_bar(metrics_data["groups"], os.path.join(out_dir, "coverage_bar.png"))
    except Exception:
        pass
    try:
        charts["geo_matrix"] = geo_matrix(metrics_data["geo"], os.path.join(out_dir, "geo_matrix.png"))
    except Exception:
        pass
    try:
        charts["sentiment_pie"] = sentiment_pie(metrics_data["sentiment"]["distribution"],
                                               os.path.join(out_dir, "sentiment_pie.png"))
    except Exception:
        pass
    try:
        charts["mentions_bar"] = mentions_bar(metrics_data["spread"], os.path.join(out_dir, "mentions_bar.png"))
    except Exception:
        pass
    if history:
        try:
            p = trend_line(history, os.path.join(out_dir, "trend_line.png"))
            if p:
                charts["trend_line"] = p
        except Exception:
            pass
    # v1.5：GEO 曝光衰减矩阵（同一目标 ≥2 轮 AI 判定落库后才有意义）
    if geo_history:
        try:
            p = geo_decay_chart(geo_history, os.path.join(out_dir, "geo_decay.png"))
            if p:
                charts["geo_decay"] = p
        except Exception:
            pass
    # v1.3：GEO 量化评分图（≥4 家参与评分时才有对比意义）
    geo_scores = metrics_data.get("geo_scores", [])
    scored_n = sum(1 for s in geo_scores if s.get("score") is not None)
    if scored_n >= 4:
        try:
            p = geo_score_bar(geo_scores, os.path.join(out_dir, "geo_score.png"))
            if p:
                charts["geo_score"] = p
        except Exception:
            pass
    return charts
