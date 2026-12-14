# -*- coding: utf-8 -*-
"""SQLite 存储：targets / runs / channel_hits 三表 + 历史 diff + 趋势数据。"""
import json
import os
import sqlite3
import uuid

from common import now_iso

# PR_GEO_DB：测试/多实例隔离用（默认仍落在包内 data/monitor.db）。指到包外，
# 跑测试才不会在源码树里造出一个 .db 二进制——上传平台同样拒收它。
DB_PATH = os.environ.get("PR_GEO_DB") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "monitor.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS targets (
    id TEXT PRIMARY KEY,
    title TEXT, url TEXT, media TEXT, date TEXT,
    keywords TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    target_id TEXT,
    created_at TEXT,
    cov_rate REAL, geo_rate REAL, mentions INTEGER,
    neg_count INTEGER,
    metrics_json TEXT
);
CREATE TABLE IF NOT EXISTS channel_hits (
    run_id TEXT, channel_id TEXT, channel_name TEXT, grp TEXT,
    status TEXT, items_n INTEGER, note TEXT,
    PRIMARY KEY (run_id, channel_id)
);
CREATE INDEX IF NOT EXISTS idx_runs_target ON runs(target_id, created_at);
"""


def connect(db_path=None):
    os.makedirs(os.path.dirname(os.path.abspath(db_path or DB_PATH)) or ".", exist_ok=True)
    conn = sqlite3.connect(db_path or DB_PATH)
    conn.executescript(SCHEMA)
    return conn


def save_run(run_data, db_path=None):
    """保存一轮监控。→ run_id"""
    conn = connect(db_path)
    try:
        t = run_data["target"]
        m = run_data.get("metrics", {})
        # v1.8：run_id 追加 4 位随机后缀。旧格式只到"秒"，批量/定时任务在同一秒内
        # 跑两个目标会撞出同一个 run_id，runs 表 INSERT OR REPLACE 直接吃掉一轮，
        # channel_hits 的主键 (run_id, channel_id) 还会把两个目标的渠道结果互相覆盖。
        run_id = run_data.get("run_id") or (
            "R" + now_iso().replace("-", "").replace(":", "").replace("T", "")[:14]
            + uuid.uuid4().hex[:4])
        groups = m.get("groups", {})
        # v1.9：口径对齐 metrics.spread_score()——收录率只看非 AI 层。
        # 旧实现把 AI 层算进分母，趋势图里的"收录率"和报告正文永远对不上。
        eff = sum(d.get("effective", 0) for g, d in groups.items() if g != "ai")
        hitp = sum(d.get("hit", 0) + d.get("partial", 0)
                   for g, d in groups.items() if g != "ai")
        cov_rate = round(hitp / eff, 3) if eff else 0.0
        geo = m.get("geo", {}).get("cn", {})
        geo_rate = geo.get("hit_rate", 0.0)
        mentions = m.get("spread", {}).get("total_mentions", 0)
        neg = m.get("sentiment", {}).get("distribution", {}).get("negative", 0)
        conn.execute("INSERT OR REPLACE INTO targets VALUES (?,?,?,?,?,?,?)",
                     (t["id"], t.get("title", ""), t.get("url", ""), t.get("media", ""),
                      t.get("date", ""), json.dumps(t.get("keywords", []), ensure_ascii=False),
                      now_iso()))
        conn.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?,?)",
                     (run_id, t["id"], now_iso(), cov_rate, geo_rate, mentions, neg,
                      json.dumps(m, ensure_ascii=False)))
        for c in run_data.get("channels", []):
            conn.execute("INSERT OR REPLACE INTO channel_hits VALUES (?,?,?,?,?,?,?)",
                         (run_id, c.get("channel_id", ""), c.get("channel_name", ""),
                          c.get("group", ""), c.get("status", ""), len(c.get("items", [])),
                          (c.get("note", "") or "")[:200]))
        conn.commit()
        return run_id
    finally:
        conn.close()


def history(target_id, db_path=None, limit=20):
    """某目标的历史轮次 → [{date, cov_rate, geo_rate, mentions, neg}]（时间升序）。

    v1.8 修正：旧写法 `ORDER BY created_at ASC LIMIT n` 取的是"最早 n 轮"，
    跑得越久、最新几轮越是被丢掉——趋势图与报告里的曲线会永久停在历史早期，
    看起来"收录率一直不变"。现取最近 n 轮后再按时间升序返回。"""
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT created_at, cov_rate, geo_rate, mentions, neg_count FROM runs "
            "WHERE target_id=? ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (target_id, limit)).fetchall()
    finally:
        conn.close()
    rows.reverse()
    return [{"date": r[0][:10], "cov_rate": r[1], "geo_rate": r[2],
             "mentions": r[3], "neg": r[4]} for r in rows]


def geo_history(target_id, db_path=None, limit=12):
    """某目标的历史轮次 AI 平台判定矩阵（v1.5 衰减观测）。

    → [{date, platforms: {平台名: status}}]（时间升序；status 为 hit/partial/miss/error/skipped
    原值，缺测平台不在 dict 中）。依赖 channel_hits 表按轮次落库的既有结构，无 schema 变更。
    v1.8：同 history，取最近 limit 轮而非最早 limit 轮（衰减曲线要看的是最新走势）。"""
    conn = connect(db_path)
    try:
        runs = conn.execute(
            "SELECT run_id, created_at FROM runs WHERE target_id=? "
            "ORDER BY created_at DESC, rowid DESC LIMIT ?", (target_id, limit)).fetchall()
        out = []
        for run_id, created in runs:
            plats = {name: status for name, status in conn.execute(
                "SELECT channel_name, status FROM channel_hits WHERE run_id=? AND channel_id LIKE 'ai:%'",
                (run_id,)).fetchall()}
            out.append({"date": (created or "")[:10], "platforms": plats})
    finally:
        conn.close()
    out.reverse()
    return out


def diff_last(target_id, run_id, db_path=None):
    """与上一轮对比 → {field: (old, new)}；首轮返回 {}。"""
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT run_id, cov_rate, geo_rate, mentions, neg_count FROM runs "
            "WHERE target_id=? ORDER BY created_at DESC, rowid DESC LIMIT 5", (target_id,)).fetchall()
    finally:
        conn.close()
    cur = next((r for r in rows if r[0] == run_id), None)
    prev = next((r for r in rows if r[0] != run_id), None)
    if not cur or not prev:
        return {}
    keys = ("cov_rate", "geo_rate", "mentions", "neg")
    return {k: (prev[i + 1], cur[i + 1]) for i, k in enumerate(keys)}


def new_channel_diff(target_id, db_path=None, limit=2):
    """最近 limit 轮对比：新增命中的渠道 → [channel_name]。

    v1.8 修正：旧实现用 `channel_id` 建"上轮已命中"集合、却拿 `channel_name` 去比对，
    两个不同字段永不相等 → 每轮都把全部命中渠道报成"新增"，新功能等于没做。
    现统一按 channel_id 比对（AI/媒体/自媒体层 id 带前缀，跨层也不会误配）。"""
    conn = connect(db_path)
    try:
        runs = conn.execute(
            "SELECT run_id FROM runs WHERE target_id=? ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (target_id, limit)).fetchall()
        if len(runs) < 2:
            return []
        new_r, old_r = runs[0][0], runs[1][0]
        old_hit = {r[0] for r in conn.execute(
            "SELECT channel_id FROM channel_hits WHERE run_id=? AND status IN ('hit','partial')",
            (old_r,)).fetchall()}
        added = conn.execute(
            "SELECT channel_id, channel_name FROM channel_hits WHERE run_id=? AND status IN ('hit','partial')",
            (new_r,)).fetchall()
        return [name for (cid, name) in added if cid not in old_hit and name]
    finally:
        conn.close()
