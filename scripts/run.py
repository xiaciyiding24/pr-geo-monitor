# -*- coding: utf-8 -*-
"""pr-geo-monitor 主入口：网络公关新闻稿与 GEO 监控。

子命令：
  check-env   环境自检（依赖/webbridge/Playwright）
  probe       渠道健康快测（不跑全量）
  channels    查询可监控渠道数量与清单（离线，不发请求）
  customize   用户维护渠道名单（v1.4：add-media/add-social/add-ai/remove/enable/disable/list/reset）
  full        一键全量监控：搜索引擎+核心媒体+自媒体+AI平台 → Word+Excel+JSON/CSV 分析文件
              （v1.3：--regions 按需启用地区媒体层；--url 支持逗号分隔多链接；
               v1.5：同 URL 复跑目标 ID 稳定（历史/衰减曲线串联）；--refresh-ai 忽略缓存全量重测；
               v1.9：--analysis-formats 控制分析文件导出范围）
  ai          仅 GEO（AI 平台）检测
  media       仅媒体与自媒体层检测（跳过 AI 平台）
  social      仅自媒体层检测（10 平台，v1.1 站内直搜优先）
  history     查看目标历史轮次
  schedule    定时监控（前台 cron，支持友好表达式如 “每天9点”）
  jobs        定时任务库（v1.4：add/list/remove/run/watch，落盘保存多任务定时监控；
              v1.5：decay 一键创建 D+1/D+7/D+30 衰减复测计划，一次性任务跑完自动停用）

示例：
  python run.py full --url https://... --keywords "品牌词,产品词"
  python run.py full --url "https://a.com/1,https://b.com/2" --keywords "品牌词"   # 多目标
  python run.py full --input-file batch.xlsx                                       # Excel/Word/图片导入同入口
  python run.py full --url https://... --regions all                               # 启用地区媒体层
  python run.py channels --layer regional --region 北京
  python run.py customize add-media --id mypaper --name 某某报 --domains mypaper.cn --group tier2
  python run.py customize disable --layer media --id cs
  python run.py jobs add --name 每日复测 --cron "每天9点" --target-id T20260825...
  python run.py jobs watch
  python run.py schedule --target-id T20260825... --cron "0 9 * * *"
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True

import common  # noqa: E402
from common import now_iso  # noqa: E402

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# PR_GEO_OUT_DIR：测试/多实例隔离用。缺省仍落包内，但跑测试时指到包外，
# 否则源码树里会多出 docx/xlsx/PNG——上传平台一律按二进制拒收。
OUT_DIR = os.environ.get("PR_GEO_OUT_DIR") or os.path.join(SKILL_ROOT, "data", "output")


def _log(msg):
    print(msg, flush=True)


# ---------------- 渠道清单（v1.2：查询可监控媒体数量） ----------------
_SEARCH_ENGINES = [
    {"id": "baidu", "name": "百度", "note": "urllib 主力通道（v1.5：会话指纹一致+全局配速+熔断跨进程落盘）"},
    {"id": "bing", "name": "必应", "note": "webbridge 真实浏览器渲染（需 daemon 在线，否则跳过）"},
    {"id": "sogou_web", "name": "搜狗(网页)", "note": "尽力通道，反爬时标 error"},
    {"id": "so360", "name": "360搜索", "note": "尽力通道，反爬时标 error"},
]

_LAYER_TITLES = {
    "search": "搜索引擎",
    "tier1": "全国权威媒体",
    "tier2": "垂直财经媒体",
    "regional": "地区主流媒体",
    "social": "自媒体平台",
    "ai": "AI 平台(GEO)",
}


def channel_inventory():
    """全量可监控渠道盘点（纯离线读有效名单）→ {层: [渠道条目]}。

    v1.4：名单 = 内置未停用 + 用户自定义（见 user_channels）；
    口径：搜狗微信三段式通道计入公众号平台主通道，不单独计数；
    地区层（v1.3）计入总量但默认不采集，--regions 按需启用。
    """
    import user_channels
    return {
        "search": _SEARCH_ENGINES,
        "tier1": user_channels.effective_tier1(),
        "tier2": user_channels.effective_tier2(),
        "regional": user_channels.effective_tier3(),
        "social": user_channels.effective_social(),
        "ai": user_channels.effective_ai(),
    }


def channel_counts():
    """各层渠道数量 → {层: n, 'total': 总数}。"""
    inv = channel_inventory()
    counts = {k: len(v) for k, v in inv.items()}
    counts["total"] = sum(counts.values())
    return counts


def cmd_channels(args):
    import json as _json
    inv = channel_inventory()
    region_filter = getattr(args, "region", "") or ""
    if region_filter:  # 仅对地区层按省/市过滤（其他地区不受影响）
        inv = dict(inv)
        inv["regional"] = [m for m in inv["regional"] if region_filter in (m.get("region") or "")]
    counts = {k: len(v) for k, v in inv.items()}
    counts["total"] = sum(counts.values())
    if args.json:
        payload = {"counts": counts}
        if args.detail:
            payload["channels"] = inv
        _log(_json.dumps(payload, ensure_ascii=False, indent=2))
        return
    core_total = counts["total"] - counts["regional"]
    _log("== pr-geo-monitor 可监控渠道清单 ==")
    _log(f"合计 {counts['total']} 个渠道：" + " + ".join(
        f"{_LAYER_TITLES[k]} {counts[k]}" for k in inv))
    _log(f"（默认采集口径 {core_total} 个；地区层 {counts['regional']} 家由 --regions 按需启用；"
         "搜狗微信三段式计入自媒体层）")
    layers = list(inv) if args.layer == "all" else [args.layer]
    for k in layers:
        _log(f"\n【{_LAYER_TITLES[k]}】{counts[k]} 个")
        for i, c in enumerate(inv[k], 1):
            line = f"  {i:>2}. {c['name']}" + ("（用户自定义）" if c.get("custom") else "")
            if args.detail:
                if k in ("tier1", "tier2"):
                    line += (f"（域名：{', '.join(c['domains']) or '无'}｜"
                             f"{'有站内搜索' if c.get('site_search') else '走 site: 检索'}）")
                elif k == "regional":
                    line += (f"（{c.get('region', '')}｜域名：{', '.join(c['domains']) or '无'}｜"
                             "走 site: 检索）")
                elif k == "social":
                    line += f"（主通道：{c['method']}｜降级：{c['fallback'] or '无'}）"
                elif k == "ai":
                    line += f"（{'国内' if c['region'] == 'cn' else '国际'}｜稳定性：{c['stability']}）"
                note = (c.get("note") or c.get("notes") or "")[:70]
                if note:
                    line += f"\n      └ {note}"
            _log(line)


# ---------------- 环境自检 ----------------
def cmd_check_env(args):
    import deps
    ok, missing, opt_missing = deps.check()
    _log("== pr-geo-monitor 环境自检 ==")
    _log("Python: " + sys.version.split()[0])
    _log(deps.human_report())
    # webbridge
    try:
        from wb import WebBridge
        wb = WebBridge()
        alive = wb.ping()
        _log("kimi-webbridge daemon: " + ("✅ 在线（AI 平台 GEO 检测可用）" if alive else
             "❌ 未启动（GEO 检测将跳过）。启动：~/.kimi-webbridge/bin/kimi-webbridge.exe start"))
    except Exception as e:
        _log(f"kimi-webbridge daemon: ❌ 检查失败 {e}")
    # playwright
    try:
        import playwright  # noqa: F401
        _log("Playwright: ✅（搜狗微信通道可用）")
    except ImportError:
        _log("Playwright: ❌ 未安装（搜狗微信通道降级；pip install playwright && playwright install chromium）")
    c = channel_counts()
    _log(f"可监控渠道: 核心 {c['total'] - c['regional']} 个（搜索引擎 {c['search']} / 全国权威媒体 {c['tier1']} / "
         f"垂直财经媒体 {c['tier2']} / 自媒体 {c['social']} / AI 平台 {c['ai']}）"
         f"+ 地区主流媒体 {c['regional']} 家（--regions 按需启用）"
         f"——明细：python scripts/run.py channels --detail")
    import user_channels
    s = user_channels.summary()
    if s["custom_media"] + s["custom_social"] + s["custom_ai"] + s["disabled"]:
        _log(f"用户定制（v1.4）: 自定义 媒体{s['custom_media']} / 自媒体{s['custom_social']} / "
             f"AI平台{s['custom_ai']}；停用 {s['disabled']} 家"
             f"——维护：python scripts/run.py customize list")
    if not ok:
        _log("⚠ 必需依赖缺失：" + ", ".join(missing))
        sys.exit(1)


# ---------------- 渠道快测 ----------------
def cmd_probe(args):
    import engine_search
    _log("== 渠道健康快测 ==")
    # 百度
    try:
        r = engine_search.baidu_search("新华网")
        _log("百度 urllib 通道: " + ("✅ 返回 %d 条" % len(r) if r else "⚠ 空结果/验证码"))
    except Exception as e:
        _log(f"百度 urllib 通道: ❌ {e}")
    # webbridge
    try:
        from wb import WebBridge
        wb = WebBridge()
        alive = wb.ping()
        _log("webbridge: " + ("✅" if alive else "❌ 未启动"))
        if alive:
            _log("自媒体站内直搜: ✅ 可用（抖音/小红书/快手/知乎/头条，登录态内直搜）")
    except Exception as e:
        _log(f"webbridge: ❌ {e}")
    # 搜狗微信（仅测 Playwright 可导入）
    try:
        import playwright  # noqa: F401
        _log("搜狗微信通道: ✅ Playwright 就绪")
    except ImportError:
        _log("搜狗微信通道: ❌ Playwright 未安装")


# ---------------- 全管线 ----------------
def _parse_regions(s):
    """--regions 解析：空→None（不启用）；'all'→全层；'北京,广东'→[北京,广东]。"""
    s = (s or "").strip()
    if not s:
        return None
    if s.lower() == "all":
        return "all"
    import re
    return [x.strip() for x in re.split(r"[,，;；\s]+", s) if x.strip()]


def _collect(target, skip_ai=False, only_ai=False, platforms=None, use_playwright=True,
             social_mode="auto", regions=None, refresh_ai=False):
    """执行采集 → (channels, wb_or_None)。social_mode：auto/webbridge/baidu；
    regions（v1.3）：None 不跑地区层 / 'all' 全部 / [省/市列表]；
    refresh_ai（v1.5）：True 时忽略 AI 层断点续跑缓存，强制全量重测。"""
    channels = []
    wb_client = None
    try:
        from wb import WebBridge
        wb_client = WebBridge()
        if not wb_client.ping():
            wb_client = None
            _log("⚠ webbridge daemon 未启动：必应/自媒体站内直搜与 AI 平台检测将降级/跳过"
                 "（启动：~/.kimi-webbridge/bin/kimi-webbridge.exe start）")
    except Exception as e:
        _log(f"⚠ webbridge 初始化失败：{e}")

    import registry_media
    import registry_ai
    import user_channels

    total_steps = 6 if (regions and not only_ai) else 5

    if not only_ai:
        _log(f"[1/{total_steps}] 搜索引擎收录检测…")
        import engine_search
        channels += engine_search.check_search_engines(target, wb_client=wb_client)
        _log(f"      完成 {len(channels)} 个引擎")
        import media_searcher

        t1, t2 = user_channels.effective_tier1(), user_channels.effective_tier2()
        _log(f"[2/{total_steps}] 全国权威媒体检测（{len(t1)} 家）…")
        channels += media_searcher.check_all_media(target, tier="tier1")

        _log(f"[3/{total_steps}] 垂直财经媒体检测（{len(t2)} 家）…")
        channels += media_searcher.check_all_media(target, tier="tier2")

        step = 4
        if regions:  # v1.3：地区媒体层（按需启用）
            pool = registry_media.regional_pool(regions)
            if pool:
                _log(f"[{step}/{total_steps}] 地区主流媒体检测（{len(pool)} 家，--regions 启用）…")
                channels += media_searcher.check_all_media(target, tier="tier3", pool=pool)
            else:
                _log(f"      ⚠ --regions 未匹配到任何地区媒体（可用地区见 channels --layer regional）")
            step += 1

        _log(f"[{step}/{total_steps}] 自媒体平台检测（{len(user_channels.effective_social())} 平台，站内直搜优先）…")
        import social_searcher
        channels += social_searcher.check_all_social(target, use_playwright=use_playwright,
                                                     wb=wb_client, social_mode=social_mode)

        _log("      阅读量/播放量探测（可获取平台）…")
        import readcounts
        try:
            readcounts.enrich_items(channels, max_probe=25)
        except Exception as e:
            _log(f"      阅读/播放量探测跳过：{e}")

        _log("      发布时间元数据探测（每组渠道控量）…")
        import metadata
        try:
            metadata.enrich_items(channels, per_group=10)
        except Exception as e:
            _log(f"      发布时间探测跳过：{e}")

    if not skip_ai:
        if wb_client is None:
            _log(f"[{total_steps}/{total_steps}] AI 平台 GEO 检测：跳过（webbridge 未启动）")
            for p in (platforms or [x["id"] for x in user_channels.effective_ai()]):
                meta = registry_ai.get_platform(p)
                channels.append({"channel_id": "ai:" + p, "channel_name": meta["name"] if meta else p,
                                 "group": "ai", "region": (meta or {}).get("region", "cn"),
                                 "status": "skipped", "items": [],
                                 "note": "webbridge 未启动，跳过 GEO 检测", "elapsed": 0.0})
        else:
            _log(f"[{total_steps}/{total_steps}] AI 平台 GEO 检测（{len(user_channels.effective_ai())} 家，需数分钟）…")
            import ai_prober
            channels += ai_prober.probe_all(wb_client, target, platform_ids=platforms, log=_log,
                                            use_cache=not refresh_ai)
    return channels, wb_client


def _finalize(run_data, args):
    """分析→图表→分析文件→报告→Excel→入库。→ run_data"""
    import sentiment
    import metrics
    _log("[分析] 关键词、情感分析与指标汇总…")
    sentiment.enrich_channel_items(run_data["channels"])
    run_data["metrics"] = metrics.aggregate(
        run_data["channels"], keywords=run_data["target"].get("keywords"))

    import storage
    _log("[入库] 保存历史…")
    run_data["run_id"] = storage.save_run(run_data)
    hist = []
    try:
        hist = storage.history(run_data["target"]["id"])
    except Exception as e:
        _log(f"      历史读取失败：{e}")
    run_data["history"] = hist

    import charts
    chart_dir = os.path.join(OUT_DIR, "charts_" + run_data["run_id"])
    _log("[图表] 生成统计图…")
    # v1.5：geo_history（同目标历史轮次的 AI 平台判定矩阵）喂衰减矩阵图
    try:
        run_data["geo_history"] = storage.geo_history(run_data["target"]["id"])
    except Exception:
        run_data["geo_history"] = []
    run_data["charts"] = charts.generate_all(run_data["metrics"], chart_dir, history=hist,
                                             geo_history=run_data["geo_history"])

    import strategy
    run_data["strategy"] = strategy.build_strategy(run_data)

    from common import today_str
    stamp = today_str()
    t = run_data["target"]
    safe_title = "".join(c for c in (t.get("title") or "监控报告")[:24] if c not in "\\/:*?\"<>|")
    batch = run_data.get("run_id", "")[-6:] or stamp.replace("-", "")
    suffix = f"{safe_title}_{stamp}_{batch}"
    word_path = os.path.join(OUT_DIR, f"PR-GEO监控报告_{suffix}.docx")
    excel_path = os.path.join(OUT_DIR, f"PR-GEO明细_{suffix}.xlsx")
    run_data["word_path"] = word_path
    run_data["excel_path"] = excel_path  # 先声明，便于全量 JSON 自述同批产物路径

    # v1.9：各类分析结果按对应格式导出（JSON + 5 类 CSV）
    import results_exporter
    _log("[导出] 生成分析文件（JSON/CSV）…")
    results_exporter.export_all(
        run_data, OUT_DIR, suffix=suffix,
        formats=getattr(args, "analysis_formats", None) if args else None, log=_log)

    # Word
    import word_report
    _log("[报告] 生成 Word…")
    word_report.build_report(run_data, word_path)
    _log(f"   Word 报告: {word_path}")

    # Excel
    try:
        import excel_exporter
        if excel_exporter.export_excel(run_data, excel_path) is None:
            run_data["excel_path"] = None
            _log("      Excel 附表跳过（openpyxl 未安装）")
        else:
            _log(f"   Excel 附表: {excel_path}")
    except Exception as e:
        run_data["excel_path"] = None
        _log(f"      Excel 附表失败：{e}")
    return run_data


def cmd_full(args):
    import input_loader
    if args.input_file:
        targets = input_loader.load_batch(args.input_file)
    else:
        urls = input_loader.split_urls(args.url or "")
        if len(urls) > 1 and not args.title and not args.content:
            # v1.3：--url 逗号分隔多链接 → 每链接一个目标，逐个采集汇总；
            # v1.5：目标 ID 改用 URL 指纹（同链接复跑 ID 不变 → 历史与衰减曲线自动串联，
            # 取代 v1.4.1 的时间戳前缀 ID——那会让复跑变成"新目标"，历史断链）
            targets = [input_loader.build_target(url=u, keywords=args.keywords,
                                                 media=getattr(args, "media", None),
                                                 date=getattr(args, "date", None))
                       for u in urls]
        else:
            targets = [input_loader.build_target(
                url=args.url, title=args.title, content=args.content, keywords=args.keywords,
                media=getattr(args, "media", None), date=getattr(args, "date", None))]
    platforms = args.platforms.split(",") if args.platforms else None
    regions = _parse_regions(getattr(args, "regions", ""))
    refresh_ai = getattr(args, "refresh_ai", False)
    for i, target in enumerate(targets, 1):
        _log(f"===== 目标 {i}/{len(targets)}：{target.get('title') or target.get('url')}（id={target.get('id')}）=====")
        channels, _wb = _collect(target, skip_ai=args.skip_ai, only_ai=args.only_ai,
                                 platforms=platforms, use_playwright=not args.no_playwright,
                                 social_mode=getattr(args, "social_mode", "auto"),
                                 regions=regions, refresh_ai=refresh_ai)
        run_data = {"target": target, "channels": channels, "created_at": now_iso()}
        run_data = _finalize(run_data, args)
        _log("✅ 完成（产物路径见上方导出日志）：")
        m = run_data["metrics"]
        geo = (m.get("geo") or {}).get("cn", {})
        sent = m.get("sentiment") or {}
        kw_cov = (m.get("keywords") or {}).get("coverage") or {}
        _log(f"   摘要: 提及 {(m.get('spread') or {}).get('total_mentions', 0)} 条；"
             f"国内GEO {geo.get('hit',0)}命中/{geo.get('partial',0)}部分/{geo.get('miss',0)}未命中；"
             f"负面 {sent.get('distribution', {}).get('negative', 0)} 条；"
             f"负面预警 {len(sent.get('alarms', []))} 条；"
             f"关键词命中 {kw_cov.get('items_with_keyword', 0)} 条")


def cmd_ai(args):
    args.skip_ai = False
    args.only_ai = True
    args.no_playwright = True
    cmd_full(args)


def cmd_media(args):
    args.skip_ai = True
    args.only_ai = False
    # v1.8：不再强制 args.no_playwright = False——那是 argparse 默认值，
    # 却把用户显式传的 --no-playwright 覆盖掉（媒体层命令下该开关形同虚设）
    cmd_full(args)


def cmd_social(args):
    """仅自媒体层：跳过搜索引擎/媒体层与 AI 层，只跑 10 个自媒体平台（站内直搜优先）。"""
    import input_loader
    if args.input_file:
        targets = input_loader.load_batch(args.input_file)
    else:
        # v1.9：与 full 一致支持逗号分隔多链接，避免整串 URL 被当成单个目标
        urls = input_loader.split_urls(args.url or "")
        if len(urls) > 1 and not args.title and not args.content:
            targets = [input_loader.build_target(
                url=u, keywords=args.keywords, media=getattr(args, "media", None),
                date=getattr(args, "date", None)) for u in urls]
        else:
            targets = [input_loader.build_target(
                url=args.url, title=args.title, content=args.content, keywords=args.keywords,
                media=getattr(args, "media", None), date=getattr(args, "date", None))]
    for i, target in enumerate(targets, 1):
        _log(f"===== 目标 {i}/{len(targets)}：{target.get('title') or target.get('url')}（仅自媒体层）=====")
        wb_client = None
        try:
            from wb import WebBridge
            wb_client = WebBridge()
            if not wb_client.ping():
                wb_client = None
        except Exception:
            wb_client = None
        import social_searcher
        channels = social_searcher.check_all_social(
            target, use_playwright=not args.no_playwright, wb=wb_client,
            social_mode=getattr(args, "social_mode", "auto"))
        import readcounts
        try:
            readcounts.enrich_items(channels, max_probe=25)
        except Exception as e:
            _log(f"      阅读量抓取失败：{e}")
        # v1.9：与 full 对齐——仅自媒体层也要有发布时间维度
        import metadata
        try:
            metadata.enrich_items(channels, per_group=10)
        except Exception as e:
            _log(f"      发布时间探测失败：{e}")
        run_data = {"target": target, "channels": channels, "created_at": now_iso()}
        run_data = _finalize(run_data, args)
        _log("✅ 自媒体层完成（产物路径见上方导出日志）")


def cmd_history(args):
    import storage
    rows = storage.history(args.target_id)
    if not rows:
        _log("该目标暂无历史记录。")
        return
    _log(f"目标 {args.target_id} 历史（{len(rows)} 轮）：")
    for r in rows:
        _log(f"  {r['date']}  收录率 {r['cov_rate']*100:.0f}%  GEO命中率 {r['geo_rate']*100:.0f}%  "
             f"提及 {r['mentions']}  负面 {r['neg']}")


# ---------------- v1.4：用户维护渠道名单 ----------------
_LAYER_CN = {"media": "新闻媒体", "social": "自媒体平台", "ai": "AI 平台"}


def cmd_customize(args):
    import user_channels
    try:
        if args.action == "list":
            cfg = user_channels.load()
            s = user_channels.summary()
            _log("== 用户渠道定制（v1.4）==")
            _log(f"配置文件：{user_channels.config_path()}")
            _log(f"当前有效渠道：媒体 {s['effective_media']} / 自媒体 {s['effective_social']} / "
                 f"AI 平台 {s['effective_ai']}（内置未停用 + 用户自定义）")
            for layer in ("media", "social", "ai"):
                if cfg[layer]:
                    _log(f"\n【自定义{_LAYER_CN[layer]}】{len(cfg[layer])} 个")
                    for e in cfg[layer]:
                        _log(f"  · {e['name']}（id={e['id']}）"
                             + (f" domains={','.join(e.get('domains') or [])}" if e.get('domains') else ""))
            dis_all = [(l, x) for l in ("media", "social", "ai") for x in cfg["disabled"].get(l, [])]
            if dis_all:
                _log(f"\n【已停用渠道】{len(dis_all)} 个")
                for l, cid in dis_all:
                    entry = next((e for e in user_channels._builtin(l) if e["id"] == cid), None)
                    _log(f"  · [{_LAYER_CN[l]}] {entry['name'] if entry else cid}（id={cid}）"
                         f"——恢复：customize enable --layer {l} --id {cid}")
            if not cfg["media"] and not cfg["social"] and not cfg["ai"] and not dis_all:
                _log("暂无定制（全部使用内置名单）。添加示例：")
                _log('  customize add-media --id mypaper --name 某某报 --domains mypaper.cn --group tier2')
                _log('  customize add-social --id myapp --name 某某APP --domains myapp.com --method baidu_site')
                _log('  customize add-ai --id myai --name 某某AI --entry https://ai.example.com')
        elif args.action == "add-media":
            entry = user_channels.add("media", {
                "id": args.id, "name": args.name, "domains": args.domains,
                "group": args.group, "region": args.region,
                "site_search": args.site_search, "note": args.note})
            _log(f"✅ 已添加媒体『{entry['name']}』（{entry['group']}，id={entry['id']}）；"
                 f"channels --detail 可查看，下次监控自动纳入")
        elif args.action == "add-social":
            entry = user_channels.add("social", {
                "id": args.id, "name": args.name, "domains": args.domains,
                "method": args.method, "fallback": args.fallback or None, "note": args.note})
            _log(f"✅ 已添加自媒体平台『{entry['name']}』（通道 {entry['method']}，id={entry['id']}）")
        elif args.action == "add-ai":
            entry = user_channels.add("ai", {
                "id": args.id, "name": args.name, "entry": args.entry, "region": args.region,
                "input_mode": args.input_mode, "input_selector": args.input_selector or None,
                "send_mode": args.send_mode, "login_required": args.login, "notes": args.notes})
            _log(f"✅ 已添加 AI 平台『{entry['name']}』（{entry['entry']}，id={entry['id']}）；"
                 "选择器为默认值，首次探测异常可参照 references/ai_platforms.md 调整")
        elif args.action == "remove":
            r = user_channels.remove(args.layer, args.id)
            _log("✅ " + (f"已删除自定义渠道 {args.id}" if r == "removed"
                          else f"已停用内置渠道 {args.id}（customize enable 可恢复）"))
        elif args.action in ("enable", "disable"):
            user_channels.set_enabled(args.layer, args.id, enabled=(args.action == "enable"))
            _log(f"✅ 渠道 {args.id} 已{'启用' if args.action == 'enable' else '停用'}")
        elif args.action == "reset":
            if user_channels.reset():
                _log("✅ 已清空全部用户定制，恢复出厂名单")
            else:
                _log("当前无用户定制（配置文件不存在）")
    except (ValueError, KeyError) as e:
        _log(f"⚠ 操作失败：{e}")
        sys.exit(1)


# ---------------- v1.4：定时任务库 ----------------
def _job_targets(spec):
    """从任务规格重建监控目标（优先级：input-file > target-id 查库 > 直接参数）。"""
    import input_loader
    if spec.get("input_file"):
        return input_loader.load_batch(spec["input_file"])
    tid = spec.get("target_id") or ""
    if tid:
        import storage
        conn = storage.connect()
        row = conn.execute("SELECT id,title,url,media,date,keywords FROM targets WHERE id=?",
                           (tid,)).fetchone()
        conn.close()
        if row:
            return [input_loader.build_target(url=row[2], title=row[1], keywords=row[5],
                                              media=row[3], date=row[4], target_id=row[0],
                                              enrich=False)]
        _log(f"⚠ 库中无目标 {tid}，回退任务内嵌参数")
    return [input_loader.build_target(url=spec.get("url"), title=spec.get("title"),
                                      content=spec.get("content"), keywords=spec.get("keywords"),
                                      media=spec.get("media"), date=spec.get("date"))]


def _run_job(job):
    """执行单个定时任务一轮完整监控（jobs run / jobs watch / schedule 共用）。"""
    opts = job.get("options") or {}
    platforms = (opts.get("platforms") or "").split(",") if opts.get("platforms") else None
    for target in _job_targets(job.get("target") or {}):
        _log(f"===== [定时任务 {job.get('name', '')}] 目标：{target.get('title') or target.get('url')} =====")
        channels, _wb = _collect(
            target, skip_ai=opts.get("skip_ai", False), only_ai=opts.get("only_ai", False),
            platforms=platforms, use_playwright=not opts.get("no_playwright", False),
            social_mode=opts.get("social_mode", "auto"),
            regions=_parse_regions(opts.get("regions", "")),
            refresh_ai=opts.get("refresh_ai", False))
        run_data = {"target": target, "channels": channels, "created_at": now_iso()}
        run_data = _finalize(run_data, None)
        _log("✅ 定时任务本轮完成（产物路径见上方导出日志）")


def cmd_jobs(args):
    import jobs as jobs_mod
    try:
        if args.action == "list":
            js = jobs_mod.load_jobs()
            _log(f"== 定时监控任务库（{jobs_mod.jobs_path()}）==")
            if not js:
                _log("暂无任务。添加示例：")
                _log('  jobs add --name 每日复测 --cron "每天9点" --target-id T20260825...')
                _log('  jobs add --name 快讯盯盘 --cron "每2小时" --url "https://..." --keywords "品牌词" --only-ai')
                return
            for j in js:
                t = j.get("target") or {}
                tdesc = t.get("target_id") or t.get("input_file") or t.get("url") or t.get("title") or "?"
                _log(f"  · {j['name']}  cron={j['cron']}  "
                     f"{'启用' if j.get('enabled', True) else '停用'}  "
                     f"上次：{j.get('last_run') or '未运行'} {j.get('last_status') or ''}  "
                     f"下次：{j.get('next_run') or '待计算'}")
                _log(f"      目标：{tdesc}")
            _log("常驻执行：jobs watch（到点自动跑；也可 jobs run --name X 手动单跑一次）")
        elif args.action == "decay":
            # v1.5：D+N 衰减复测计划（默认 D+1/D+7/D+30 三档一次性任务，跑完自动停用）
            target_spec = {k: getattr(args, k) for k in
                           ("url", "title", "content", "keywords", "media", "date",
                            "input_file", "target_id") if getattr(args, k, None)}
            if not target_spec:
                raise ValueError("需要监控目标：--target-id 或 --url/--title/--content 或 --input-file")
            options = {"skip_ai": args.skip_ai, "only_ai": args.only_ai,
                       "platforms": args.platforms, "no_playwright": args.no_playwright,
                       "social_mode": args.social_mode, "regions": args.regions,
                       "refresh_ai": args.refresh_ai}
            days = [int(x) for x in re.split(r"[,，\s]+", args.days) if x.strip()]
            created = jobs_mod.add_decay_plan(args.name, target_spec, options,
                                              days=days, at=args.at)
            _log(f"✅ 已创建衰减复测计划『{args.name}』：{len(created)} 个一次性任务（"
                 + "、".join(f"D+{j['name'].rsplit('_D', 1)[-1]}" for j in created)
                 + f"，每天 {args.at} 执行，跑完自动停用）")
            for j in created:
                _log(f"   · {j['name']}  cron={j['cron']}（once）")
            _log("   启动常驻巡检：jobs watch；同 URL 复测会自动串到同一目标的历史与衰减曲线")
        elif args.action == "add":
            target_spec = {k: getattr(args, k) for k in
                           ("url", "title", "content", "keywords", "media", "date",
                            "input_file", "target_id") if getattr(args, k, None)}
            if not target_spec:
                raise ValueError("需要监控目标：--target-id 或 --url/--title/--content 或 --input-file")
            options = {"skip_ai": args.skip_ai, "only_ai": args.only_ai,
                       "platforms": args.platforms, "no_playwright": args.no_playwright,
                       "social_mode": args.social_mode, "regions": args.regions,
                       "refresh_ai": args.refresh_ai}  # v1.8：--refresh-ai 已声明但此前没落进任务规格
            job = jobs_mod.add_job(args.name, args.cron, target_spec, options,
                                   enabled=not args.disabled)
            _log(f"✅ 已创建定时任务『{job['name']}』：{job['cron']}（由『{args.cron}』解析）")
            _log("   启动常驻巡检：jobs watch；或立即单跑一次：jobs run --name " + job["name"])
        elif args.action == "remove":
            jobs_mod.remove_job(args.name)
            _log(f"✅ 已删除任务『{args.name}』")
        elif args.action in ("enable", "disable"):
            jobs_mod.set_job_enabled(args.name, enabled=(args.action == "enable"))
            _log(f"✅ 任务『{args.name}』已{'启用' if args.action == 'enable' else '停用'}")
        elif args.action == "run":
            job = jobs_mod.get_job(args.name)
            if not job:
                raise KeyError(f"任务『{args.name}』不存在")
            _run_job(job)
        elif args.action == "watch":
            jobs_mod.run_watch(_run_job, check_seconds=args.check_seconds,
                               max_cycles=args.max_cycles, log=_log)
    except (ValueError, KeyError, RuntimeError) as e:
        _log(f"⚠ 操作失败：{e}")
        sys.exit(1)


def cmd_schedule(args):
    import jobs as jobs_mod
    try:
        cron = jobs_mod.to_cron(args.cron)  # v1.4：支持友好表达式（每天9点 / 每2小时…）
    except ValueError as e:
        _log(f"⚠ {e}")
        sys.exit(1)
    # v1.8：目标重建改走 _job_targets（input-file > target-id 查库 > 内联参数）。
    # 此前这里自己拼 build_target，只传 url/title/content/keywords：--input-file 被完全
    # 忽略（批量文件排定时等于只盯第一条），--media/--date 静默丢弃（而这两个参数
    # 的作用正是"提高 AI 探测问题锚点质量"，丢了就直接影响 GEO 结论）。
    targets = _job_targets({k: getattr(args, k) for k in
                            ("url", "title", "content", "keywords", "media", "date",
                             "input_file", "target_id") if getattr(args, k, None)})
    platforms = args.platforms.split(",") if getattr(args, "platforms", "") else None

    def job():
        # v1.2 修复：schedule 曾只调 _collect(target)，--skip-ai/--only-ai/
        # --platforms/--no-playwright/--social-mode 全部被静默丢弃；v1.3 追加 --regions 透传
        for target in targets:
            _log(f"===== 定时轮 · 目标：{target.get('title') or target.get('url')} =====")
            collect_kwargs = dict(
                skip_ai=getattr(args, "skip_ai", False),
                only_ai=getattr(args, "only_ai", False), platforms=platforms,
                use_playwright=not getattr(args, "no_playwright", False),
                social_mode=getattr(args, "social_mode", "auto"),
                regions=_parse_regions(getattr(args, "regions", "")))
            # 兼容旧式 Namespace / 测试替身：未提供该属性时不下发新参数
            if hasattr(args, "refresh_ai"):
                collect_kwargs["refresh_ai"] = args.refresh_ai
            channels, _wb = _collect(target, **collect_kwargs)
            run_data = {"target": target, "channels": channels, "created_at": now_iso()}
            _finalize(run_data, args)

    import scheduler
    _log(f"定时监控启动：cron={cron}" + (f"（由『{args.cron}』解析）" if cron != args.cron else "")
         + "，健康日志 data/scheduler_health.json（Ctrl+C 停止；多任务落盘定时请用 jobs 子命令）")
    scheduler.run_loop(job, cron_expr=cron, max_rounds=args.max_rounds, log=_log)


def main():
    ap = argparse.ArgumentParser(description="网络公关新闻稿与GEO监控")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check-env", help="环境自检").set_defaults(func=cmd_check_env)
    sub.add_parser("probe", help="渠道健康快测").set_defaults(func=cmd_probe)

    p = sub.add_parser("channels", help="查询可监控渠道数量与清单（离线）")
    p.add_argument("--layer", default="all",
                   choices=["all", "search", "tier1", "tier2", "regional", "social", "ai"],
                   help="仅显示指定层（默认 all）")
    p.add_argument("--region", default="", help="地区层按省/市过滤（如：北京），仅对 regional 层生效")
    p.add_argument("--detail", action="store_true", help="展示每家的通道/域名/备注明细")
    p.add_argument("--json", action="store_true", help="机器可读 JSON 输出")
    p.set_defaults(func=cmd_channels)

    # ---------------- v1.4：用户维护渠道名单 ----------------
    p = sub.add_parser("customize", help="用户维护监控渠道名单（新闻媒体/自媒体/AI平台）")
    csub = p.add_subparsers(dest="action", required=True)
    csub.add_parser("list", help="查看当前自定义与已停用渠道")
    pa = csub.add_parser("add-media", help="添加新闻媒体网站")
    pa.add_argument("--id", required=True, help="渠道标识（小写字母/数字/下划线）")
    pa.add_argument("--name", required=True, help="媒体名称（报告展示用）")
    pa.add_argument("--domains", default="", help="官网域名（逗号分隔，site: 检索用）")
    pa.add_argument("--group", default="tier2", choices=["tier1", "tier2", "tier3"],
                    help="渠道层：tier1=全国权威 / tier2=垂直财经 / tier3=地区主流（默认 tier2）")
    pa.add_argument("--region", default="", help="所属省/市（仅 tier3 必填，如 北京）")
    pa.add_argument("--site-search", default=None, help="站内搜索 URL 模板（需含 {q} 占位符；无则走 site: 检索）")
    pa.add_argument("--note", default="", help="渠道备注")
    pa = csub.add_parser("add-social", help="添加自媒体平台")
    pa.add_argument("--id", required=True)
    pa.add_argument("--name", required=True)
    pa.add_argument("--domains", default="", help="平台域名（逗号分隔；百度 site: 检索用）")
    pa.add_argument("--method", default="baidu_site",
                    choices=["baidu_site", "wb_insite", "none"],
                    help="检测主通道（默认 baidu_site；wb_insite 需 webbridge 且建议配站内搜索选择器）")
    pa.add_argument("--fallback", default="", choices=["", "baidu_site"], help="降级通道")
    pa.add_argument("--note", default="")
    pa = csub.add_parser("add-ai", help="添加 GEO 投放 AI 平台")
    pa.add_argument("--id", required=True)
    pa.add_argument("--name", required=True)
    pa.add_argument("--entry", required=True, help="平台入口 URL（https://）")
    pa.add_argument("--region", default="cn", choices=["cn", "intl"])
    pa.add_argument("--input-mode", default="textarea",
                    choices=["textarea", "contenteditable", "rich-textarea"])
    pa.add_argument("--input-selector", default="", help="输入框选择器（缺省按 input-mode 默认）")
    pa.add_argument("--send-mode", default="enter", choices=["enter", "button", "enter_then_button"])
    pa.add_argument("--login", action="store_true", help="需登录才能对话")
    pa.add_argument("--notes", default="", help="平台操作要点备注")
    for act in ("remove", "enable", "disable"):
        pr = csub.add_parser(act, help={"remove": "移除渠道（自定义删除；内置停用）",
                                         "enable": "启用渠道", "disable": "停用渠道"}[act])
        pr.add_argument("--layer", required=True, choices=["media", "social", "ai"])
        pr.add_argument("--id", required=True)
    csub.add_parser("reset", help="清空全部用户定制，恢复出厂名单")
    p.set_defaults(func=cmd_customize)

    # ---------------- v1.4：定时任务库 ----------------
    p = sub.add_parser("jobs", help="定时监控任务库（落盘保存，多任务各自定时）")
    jsub = p.add_subparsers(dest="action", required=True)
    jsub.add_parser("list", help="列出全部定时任务")
    ja = jsub.add_parser("add", help="新建定时任务")
    ja.add_argument("--name", required=True, help="任务名（唯一）")
    ja.add_argument("--cron", required=True,
                    help='cron 或友好表达式："0 9 * * *" / "每天9点" / "每天09:30" / "每2小时" / "每30分钟" / "工作日9点"')
    _add_input_args(ja)
    ja.add_argument("--target-id", default="", help="历史目标 id（优先；库中无则回退其他参数）")
    ja.add_argument("--skip-ai", action="store_true")
    ja.add_argument("--only-ai", action="store_true")
    ja.add_argument("--no-playwright", action="store_true")
    ja.add_argument("--platforms", default="")
    ja.add_argument("--social-mode", default="auto", choices=["auto", "webbridge", "baidu"])
    ja.add_argument("--regions", default="")
    ja.add_argument("--refresh-ai", action="store_true",
                    help="忽略 AI 层断点续跑缓存，强制全量重测")
    ja.add_argument("--disabled", action="store_true", help="创建为停用状态")
    jd = jsub.add_parser("decay", help="v1.5：创建 D+N 衰减复测计划（默认 D+1/D+7/D+30 三个一次性任务）")
    jd.add_argument("--name", required=True, help="计划名（生成 name_D1/name_D7/name_D30 子任务）")
    _add_input_args(jd)
    jd.add_argument("--target-id", default="", help="历史目标 id（优先；建议用 --url 让 ID 指纹串联历史）")
    jd.add_argument("--days", default="1,7,30", help="复测天数（逗号分隔，默认 1,7,30）")
    jd.add_argument("--at", default="09:00", help="每天执行时刻 HH:MM（默认 09:00）")
    jd.add_argument("--skip-ai", action="store_true")
    jd.add_argument("--only-ai", action="store_true")
    jd.add_argument("--no-playwright", action="store_true")
    jd.add_argument("--platforms", default="")
    jd.add_argument("--social-mode", default="auto", choices=["auto", "webbridge", "baidu"])
    jd.add_argument("--regions", default="")
    jd.add_argument("--refresh-ai", action="store_true",
                    help="忽略 AI 层断点续跑缓存（衰减复测默认应开启以观察真实变化）")
    jr = jsub.add_parser("remove", help="删除定时任务")
    jr.add_argument("--name", required=True)
    for act in ("enable", "disable", "run"):
        jx = jsub.add_parser(act, help={"enable": "启用任务", "disable": "停用任务",
                                         "run": "立即执行一次该任务"}[act])
        jx.add_argument("--name", required=True)
    jw = jsub.add_parser("watch", help="常驻巡检：按各任务 cron 到点自动执行（需 croniter）")
    jw.add_argument("--check-seconds", type=int, default=60, help="巡检间隔秒数（默认 60）")
    jw.add_argument("--max-cycles", type=int, default=None, help="最大巡检轮数（调试用；缺省常驻）")
    p.set_defaults(func=cmd_jobs)

    p = sub.add_parser("full", help="一键全量监控")
    _add_input_args(p)
    p.add_argument("--skip-ai", action="store_true", help="跳过 AI 平台 GEO 检测")
    p.add_argument("--only-ai", action="store_true", help="仅跑 AI 平台 GEO 检测")
    p.add_argument("--no-playwright", action="store_true", help="禁用 Playwright（搜狗微信降级）")
    p.add_argument("--platforms", default="", help="仅测指定 AI 平台（逗号分隔 id，如 kimi,doubao）")
    p.add_argument("--social-mode", default="auto", choices=["auto", "webbridge", "baidu"],
                    help="自媒体检测模式：auto=有webbridge则站内直搜 / webbridge=强推站内 / baidu=强制百度侧写")
    p.add_argument("--regions", default="",
                    help="地区媒体层（v1.3）：all=全部 27 家 / 逗号分隔省或市（如 北京,广东）；缺省不启用")
    p.add_argument("--refresh-ai", action="store_true",
                    help="v1.5：忽略 AI 层断点续跑缓存，强制全量重测（默认 12h 内同目标同平台复用缓存）")
    _add_export_args(p)
    p.set_defaults(func=cmd_full)

    p = sub.add_parser("ai", help="仅 GEO 检测")
    _add_input_args(p)
    p.add_argument("--platforms", default="")
    p.add_argument("--skip-ai", action="store_true", help=False)
    p.add_argument("--only-ai", action="store_true", default=True)
    p.add_argument("--no-playwright", action="store_true", default=True)
    p.add_argument("--social-mode", default="auto", choices=["auto", "webbridge", "baidu"])
    p.add_argument("--refresh-ai", action="store_true",
                   help="忽略 12h 断点续跑缓存，强制重测（复测/衰减场景建议开启）")
    _add_export_args(p)
    p.set_defaults(func=cmd_ai)

    p = sub.add_parser("media", help="仅媒体层检测")
    _add_input_args(p)
    p.add_argument("--skip-ai", action="store_true", default=True)
    p.add_argument("--only-ai", action="store_true", help=False)
    p.add_argument("--no-playwright", action="store_true")
    p.add_argument("--platforms", default="")
    p.add_argument("--social-mode", default="auto", choices=["auto", "webbridge", "baidu"])
    p.add_argument("--regions", default="", help="地区媒体层：all 或省/市列表（默认不启用）")
    _add_export_args(p)
    p.set_defaults(func=cmd_media)

    p = sub.add_parser("social", help="仅自媒体层检测（v1.1 站内直搜优先）")
    _add_input_args(p)
    p.add_argument("--no-playwright", action="store_true")
    p.add_argument("--social-mode", default="auto", choices=["auto", "webbridge", "baidu"])
    _add_export_args(p)
    p.set_defaults(func=cmd_social)

    p = sub.add_parser("history", help="查看目标历史")
    p.add_argument("--target-id", required=True)
    p.set_defaults(func=cmd_history)

    p = sub.add_parser("schedule", help="定时监控（前台单任务；多任务请用 jobs）")
    _add_input_args(p)
    p.add_argument("--target-id", default="")
    p.add_argument("--cron", default="0 9 * * *",
                   help="cron 或友好表达式（每天9点 / 每2小时 / 每30分钟 / 工作日9点）")
    p.add_argument("--max-rounds", type=int, default=None)
    p.add_argument("--skip-ai", action="store_true")
    p.add_argument("--only-ai", action="store_true")
    p.add_argument("--no-playwright", action="store_true")
    p.add_argument("--platforms", default="")
    p.add_argument("--social-mode", default="auto", choices=["auto", "webbridge", "baidu"])
    p.add_argument("--regions", default="", help="地区媒体层：all 或省/市列表（默认不启用）")
    p.add_argument("--refresh-ai", action="store_true", help="忽略 AI 缓存，强制重测")
    _add_export_args(p)
    p.set_defaults(func=cmd_schedule)

    args = ap.parse_args()
    args.func(args)


def _add_export_args(p):
    """v1.9：选择导出哪些分析文件（全量 JSON / 关键词 / 预警 / 趋势 / GEO衰减 / 覆盖）。"""
    p.add_argument("--analysis-formats", default="all",
                   help="分析文件导出范围：all（默认）/ none / 逗号组合 "
                        "json,keyword,alarm,trend,geo_decay,coverage")


def _add_input_args(p):
    p.add_argument("--url", default=None,
                   help="文章链接（自动抓标题/正文/发布时间）；逗号分隔可传多个链接多目标监控")
    p.add_argument("--title", default=None, help="文章标题")
    p.add_argument("--content", default=None, help="文章正文（或正文文本文件路径）")
    p.add_argument("--keywords", default=None, help="关键词（逗号/空格分隔）")
    p.add_argument("--media", default=None, help="来源媒体名（提高AI探测问题锚点质量）")
    p.add_argument("--date", default=None, help="发布日期 YYYY-MM-DD（同上）")
    p.add_argument("--input-file", default=None,
                   help="批量/多格式导入：JSON/CSV/Excel(.xlsx)/Word(.docx)/图片(.png/.jpg，按需 OCR)")


if __name__ == "__main__":
    main()
