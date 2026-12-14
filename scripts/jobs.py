# -*- coding: utf-8 -*-
"""定时监控任务库（v1.4）：持久化任务 data/monitor_jobs.json + 友好调度表达式 + 常驻巡检。

与 v1.3 `schedule` 子命令（前台阻塞单任务）互补：
  - jobs 落盘保存，关机重启不丢；watch 常驻循环按各自 cron 到点触发
  - 调度表达式支持标准 5 段 cron 与中文友好写法（每天9点 / 每2小时 / 每30分钟 / 工作日9点）

测试隔离：环境变量 PR_GEO_JOBS 可覆写任务文件路径。
"""
import os
import re
import time
from datetime import datetime

from common import now_iso, read_json, write_json

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def jobs_path():
    return os.environ.get("PR_GEO_JOBS") or os.path.join(DATA_DIR, "monitor_jobs.json")


def load_jobs():
    raw = read_json(jobs_path(), default=None)
    if isinstance(raw, dict) and isinstance(raw.get("jobs"), list):
        return [j for j in raw["jobs"] if isinstance(j, dict) and j.get("name")]
    return []


def save_jobs(jobs):
    write_json(jobs_path(), {"jobs": jobs, "updated_at": now_iso()})


def get_job(name):
    for j in load_jobs():
        if j["name"] == name:
            return j
    return None


# ---------------- 调度表达式 ----------------
def is_cron(expr):
    """是否标准 5 段 cron（宽松校验：段数与字符集；深度校验交给 croniter）。"""
    parts = (expr or "").split()
    if len(parts) != 5:
        return False
    return all(re.fullmatch(r"[\d*,/\-]+", p) for p in parts)


def to_cron(expr):
    """友好调度表达式 → 标准 5 段 cron。非法时抛 ValueError 附示例。"""
    s = (expr or "").strip()
    if not s:
        raise ValueError("调度表达式为空")
    if is_cron(s):
        return s
    hint = ("示例：'0 9 * * *'（每天9点）/ '*/30 * * * *'（每30分钟）/ "
            "'每天9点' / '每天09:30' / '每2小时' / '每30分钟' / '工作日9点'")
    m = re.fullmatch(r"每\s*(\d{1,3})\s*分钟|every\s+(\d{1,3})m(in)?", s, re.I)
    if m:
        n = int(m.group(1) or m.group(2))
        if not 1 <= n <= 59:
            raise ValueError("分钟间隔需在 1~59 之间。" + hint)
        return f"*/{n} * * * *"
    m = re.fullmatch(r"每\s*(\d{1,2})\s*(?:个)?小时|every\s+(\d{1,2})h(ours?)?", s, re.I)
    if m:
        n = int(m.group(1) or m.group(2))
        if not 1 <= n <= 23:
            raise ValueError("小时间隔需在 1~23 之间。" + hint)
        return f"0 */{n} * * *"
    m = re.fullmatch(r"(每天|工作日)?\s*(\d{1,2})\s*[点时:：]\s*(\d{1,2})?\s*分?", s)
    if m:
        h, mi = int(m.group(2)), int(m.group(3) or 0)
        if not (0 <= h <= 23 and 0 <= mi <= 59):
            raise ValueError("时间点超出范围。" + hint)
        dow = "1-5" if m.group(1) == "工作日" else "*"
        return f"{mi} {h} * * {dow}"
    m = re.fullmatch(r"daily@(\d{1,2}):(\d{2})", s, re.I)
    if m:
        return f"{int(m.group(2))} {int(m.group(1))} * * *"
    raise ValueError(f"无法识别的调度表达式『{s}』。" + hint)


def _next_fire(cron_expr, now=None):
    """下一次触发时间（datetime）。croniter 缺失或表达式非法 → None（调用方降级提示）。"""
    try:
        from croniter import croniter
        return croniter(cron_expr, now or datetime.now()).get_next(datetime)
    except Exception:
        return None


def _parse_dt(s):
    try:
        return datetime.fromisoformat(s)
    except Exception:
        return None


# ---------------- 增删启停 ----------------
def add_job(name, cron_expr, target_spec, options=None, enabled=True, once=False):
    """新增定时任务（重名报错；表达式经 to_cron 规范化）。→ job
    v1.5：once=True 为一次性任务——run_watch 执行成功后自动停用（衰减复测计划用）。"""
    name = (name or "").strip()
    if not name:
        raise ValueError("任务名称不能为空")
    if get_job(name):
        raise ValueError(f"任务『{name}』已存在（先 jobs remove --name {name}）")
    cron = to_cron(cron_expr)
    job = {"name": name, "cron": cron, "enabled": bool(enabled), "once": bool(once),
           "created_at": now_iso(), "last_run": "", "last_status": "",
           "target": target_spec or {}, "options": options or {}}
    jobs = load_jobs()
    jobs.append(job)
    save_jobs(jobs)
    return job


def add_decay_plan(name, target_spec, options=None, days=(1, 7, 30), at="09:00", base_date=None):
    """v1.5 D+N 衰减复测计划：为同一目标创建 N 个一次性任务（once=True，跑完自动停用）。

    用于观测 GEO 曝光衰减（D+1/D+7/D+30 三档默认）；目标需带稳定 ID（URL 指纹），
    复测结果才会与首测串在同一 target 上出衰减曲线。→ [job]"""
    from datetime import datetime, timedelta
    base = base_date or datetime.now()
    m = re.fullmatch(r"(\d{1,2})[:：](\d{2})", (at or "09:00").strip())
    hh, mi = (int(m.group(1)), int(m.group(2))) if m else (9, 0)
    created = []
    for d in days:
        dt = base + timedelta(days=int(d))
        # 一次性日期 cron（分钟 小时 日 月 *）；once=True 保证跑完即停，不会次年重跑
        cron = f"{mi} {hh} {dt.day} {dt.month} *"
        created.append(add_job(f"{name}_D{int(d)}", cron, target_spec, options,
                               enabled=True, once=True))
    return created


def remove_job(name):
    jobs = load_jobs()
    kept = [j for j in jobs if j["name"] != name]
    if len(kept) == len(jobs):
        raise KeyError(f"任务『{name}』不存在")
    save_jobs(kept)


def set_job_enabled(name, enabled=True):
    jobs = load_jobs()
    for j in jobs:
        if j["name"] == name:
            j["enabled"] = bool(enabled)
            save_jobs(jobs)
            return
    raise KeyError(f"任务『{name}』不存在")


def _update_job(name, **fields):
    jobs = load_jobs()
    for j in jobs:
        if j["name"] == name:
            j.update(fields)
            save_jobs(jobs)
            return


# ---------------- 常驻巡检 ----------------
def run_watch(runner, check_seconds=60, max_cycles=None, log=print):
    """常驻循环：每分钟巡检一次，到点任务依次执行。

    runner(job)：执行单个任务的回调（run.py 注入真实采集管线）。
    croniter 缺失时拒绝启动（定时语义无法保证，如实报错不降级乱跑）。
    """
    try:
        import croniter  # noqa: F401
    except ImportError:
        raise RuntimeError("jobs watch 需要 croniter（pip install croniter）；"
                           "或用 run.py schedule 前台定时（缺失时按小时兜底）")
    cycles = 0
    log(f"[jobs] 常驻巡检启动（每 {check_seconds}s 检查一次；Ctrl+C 停止）")
    while True:
        try:
            now = datetime.now()
            for job in load_jobs():
                if not job.get("enabled", True):
                    continue
                nf = _parse_dt(job.get("next_run", ""))
                if nf is None:
                    nf = _next_fire(job["cron"], now)
                    if nf is None:
                        _update_job(job["name"], last_status="cron 表达式无效",
                                    next_run="", enabled=False)
                        log(f"[jobs] 任务『{job['name']}』cron 无效，已自动停用")
                        continue
                    _update_job(job["name"], next_run=nf.isoformat(timespec="seconds"))
                if now >= nf:
                    log(f"[jobs] 任务『{job['name']}』到点（{job['cron']}），开始执行…")
                    try:
                        runner(job)
                        _update_job(job["name"], last_run=now_iso(), last_status="ok")
                        log(f"[jobs] 任务『{job['name']}』完成")
                        if job.get("once"):
                            _update_job(job["name"], enabled=False, last_status="ok（一次性任务已自动停用）")
                            log(f"[jobs] 一次性任务『{job['name']}』已自动停用")
                    except KeyboardInterrupt:
                        raise
                    except Exception as e:
                        _update_job(job["name"], last_run=now_iso(), last_status=f"error: {e}")
                        log(f"[jobs] 任务『{job['name']}』失败：{e}")
                    nf2 = _next_fire(job["cron"], datetime.now())
                    if nf2:
                        _update_job(job["name"],
                                    next_run=nf2.isoformat(timespec="seconds"))
            _write_watch_health(load_jobs())
        except KeyboardInterrupt:
            log("[jobs] 手动停止")
            break
        cycles += 1
        if max_cycles and cycles >= max_cycles:
            break
        time.sleep(check_seconds)


def _write_watch_health(jobs):
    import scheduler
    try:
        scheduler._write_health({
            "status": "watching", "mode": "jobs-watch", "last_at": now_iso(),
            "jobs": [{"name": j["name"], "cron": j["cron"], "enabled": j.get("enabled", True),
                      "last_run": j.get("last_run", ""), "last_status": j.get("last_status", ""),
                      "next_run": j.get("next_run", "")} for j in jobs]})
    except Exception:
        pass
