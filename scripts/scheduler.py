# -*- coding: utf-8 -*-
"""定时监控调度器：cron 表达式循环 + 指数退避 + 健康日志（照搬 app-home-monitor 模式，精简版）。

用法（skill 内由 run.py schedule 子命令调用）：
  python run.py schedule --target-id T... --cron "0 9 * * *" --max-rounds 30
"""
import os
import time
import traceback

HEALTH_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "data", "scheduler_health.json")


def _next_sleep_minutes(cron_expr):
    """计算距下一次触发的分钟数（croniter 缺失/表达式非法时按每小时兜底）。"""
    try:
        from croniter import croniter
        from datetime import datetime
        it = croniter(cron_expr, datetime.now())
        return max(1, int((it.get_next(datetime) - datetime.now()).total_seconds() // 60) + 1)
    except Exception:
        return 60


def run_loop(job, cron_expr="0 9 * * *", max_rounds=None, log=print):
    """job: 无参可调用（每轮执行的完整监控）。健康状态落盘 data/scheduler_health.json。"""
    rounds = 0
    backoff = 0
    while True:
        try:
            log(f"[schedule] 第 {rounds + 1} 轮开始")
            job()
            backoff = 0
            _write_health({"status": "ok", "rounds": rounds + 1, "last_at": _now(),
                           "cron": cron_expr, "error": ""})
        except KeyboardInterrupt:
            log("[schedule] 手动停止")
            _write_health({"status": "stopped", "rounds": rounds, "last_at": _now(),
                           "cron": cron_expr, "error": ""})
            break
        except Exception as e:
            backoff = min(backoff * 2 + 1, 8)
            _write_health({"status": "error", "rounds": rounds, "last_at": _now(),
                           "cron": cron_expr, "error": f"{e}\n{traceback.format_exc()[-400:]}"})
            log(f"[schedule] 本轮失败：{e}（退避 {backoff} 轮）")
        rounds += 1
        if max_rounds and rounds >= max_rounds:
            log(f"[schedule] 达到最大轮数 {max_rounds}，退出")
            break
        if backoff:
            time.sleep(backoff * 60)  # 连续失败指数退避（分钟级）
        else:
            time.sleep(_next_sleep_minutes(cron_expr) * 60)


def _now():
    from common import now_iso
    return now_iso()


def _write_health(d):
    # v1.8：走 common.write_json（临时文件 + os.replace）。调度器常驻运行、最常在这
    # 里被 Ctrl+C/断电打断，直接 open(...,"w") 会留下半个 JSON，check-env 读它时静默失败。
    from common import write_json
    write_json(HEALTH_PATH, d)
