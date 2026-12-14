# -*- coding: utf-8 -*-
"""清理缓存与运行产物。

用法：
  python cleanup_cache.py              # 缓存与 scratch：__pycache__/.pyc/.pytest_cache/.tmp/.log
                                       # + AI 断点缓存与百度熔断状态文件（交付红线）
  python cleanup_cache.py --check      # 只检查不清理：无交付残留退出码 0，有则退出码 1 并分类列出
  python cleanup_cache.py --shots      # 追加清理 data/shots（AI 问答/站内直搜截图，目录一并移除）
  python cleanup_cache.py --output     # 追加清理 data/output（图表 charts_*；Word/Excel 报告保留）
  python cleanup_cache.py --all        # 缓存 + 图表 + 截图 + 报告/Excel（monitor.db 历史不动）
  python cleanup_cache.py --include-db # 在 --all 基础上连 monitor.db 一并删除（历史归零，慎用）

背景：上传/分发 skill 包的平台禁止的是"二进制文件"这一整类（真实退回案例：
`不支持的文件类型: mcp_server.cpython-314.pyc（禁止上传二进制文件）`），而 .db/.log 之类
运行态文件还额外携带用户历史与登录痕迹。运行产物（图表 PNG/截图/docx/xlsx）均为可再生工件。
monitor.db 是用户历史：本脚本**默认绝不删除**，只在 --check 里提示它不能进包，删除需显式 --include-db。
"""
import argparse
import os
import shutil
import sys

sys.dont_write_bytecode = True  # CLI 直跑也不得生成 __pycache__（交付红线）

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

CACHE_DIR_NAMES = ("__pycache__", ".pytest_cache")
CODE_EXTS = (".pyc", ".pyo")
# clean() 负责的"可随时再生成的 scratch"（不含报告/截图/db，那些归 purge_artifacts 与显式开关）
SCRATCH_EXTS = CODE_EXTS + (".tmp", ".log", ".bak", ".swp")
# AI 断点续跑缓存与百度熔断冷却状态：运行痕迹，不属于交付内容
RUNTIME_DIRS = ("data/cache",)
RUNTIME_FILES = ("data/baidu_state.json",)
# 运行产物目录：由 makedirs 按需重建，删除安全；但**含用户报告**，只在显式 --shots/--output/--all 时清，
# clean() 不擅动。空目录同样算残留——否则本守卫说"可交付"而 clean.py 报"违规嵌套目录"，两个闸门口径打架。
RUNTIME_OUTPUT_DIRS = ("data/shots", "data/output")
# —— 以下扩展名只用于 --check 判定"包里有交付禁用物"，clean() 不擅自删 ——
DELIVERY_EXTS = CODE_EXTS + (
    ".db", ".sqlite", ".sqlite3", ".log", ".tmp", ".bak", ".swp", ".zip",
    ".docx", ".xlsx", ".png", ".jpg", ".jpeg", ".bmp", ".webp", ".pdf")
USER_DB_FILES = ("data/monitor.db",)  # 用户历史：只报不删
DOC_ASSET = "assets/cover.png"  # README 功能配图：唯一豁免的文档资产

CMD_CLEAN = "python scripts/cleanup_cache.py"
CMD_ALL = "python scripts/cleanup_cache.py --all"
CMD_MOVE_OUT = "上传前把该文件移出包外（它存的是你的复测历史）；确要清空历史：python scripts/cleanup_cache.py --include-db"


def _dirs():
    """从 ROOT 调用时派生路径（兼容测试 monkeypatch ROOT）。→ (data, output, shots)"""
    data = os.path.join(ROOT, "data")
    return data, os.path.join(data, "output"), os.path.join(data, "shots")


def _rel(path):
    return os.path.relpath(path, ROOT).replace("\\", "/")


def clean():
    """缓存与 scratch 清理。→ 清理项数"""
    removed = 0
    for base, dirs, files in os.walk(ROOT):
        for d in list(dirs):
            if d in CACHE_DIR_NAMES:
                shutil.rmtree(os.path.join(base, d), ignore_errors=True)
                removed += 1
        for f in files:
            if f.endswith(SCRATCH_EXTS):
                try:
                    os.remove(os.path.join(base, f))
                    removed += 1
                except OSError:
                    pass
    for rel in RUNTIME_DIRS:  # ROOT 相对路径
        p = os.path.join(ROOT, rel)
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
            removed += 1
    for rel in RUNTIME_FILES:
        p = os.path.join(ROOT, rel)
        if os.path.isfile(p):
            try:
                os.remove(p)
                removed += 1
            except OSError:
                pass
    return removed



def scan():
    """交付残留扫描（不清理）→ [(绝对路径, 相对路径, 类别, 处理建议)]。空列表即交付达标。"""
    out = []
    for rel in RUNTIME_OUTPUT_DIRS:  # 目录存在即残留（写入方 makedirs 会按需重建），内部文件另行点名
        p = os.path.join(ROOT, rel)
        if os.path.isdir(p):
            out.append((p, rel + "/", "运行产物目录", CMD_ALL))
    for base, dirs, files in os.walk(ROOT):
        keep = []
        for d in dirs:
            p = os.path.join(base, d)
            rel = _rel(p)
            if d in CACHE_DIR_NAMES:
                out.append((p, rel + "/", "字节码缓存", CMD_CLEAN))
                keep.append(d)  # 不剪枝：内部 .pyc 同样计入（与既有交付守卫口径一致）
            elif rel in RUNTIME_DIRS:
                out.append((p, rel + "/", "运行缓存", CMD_CLEAN))  # 整目录上报，不再下钻
            else:
                keep.append(d)
        dirs[:] = keep
        for f in files:
            p = os.path.join(base, f)
            rel = _rel(p)
            if rel == DOC_ASSET:
                continue
            if rel in USER_DB_FILES:
                out.append((p, rel, "用户历史（禁入包）", CMD_MOVE_OUT))
            elif f.endswith(CODE_EXTS) or rel in RUNTIME_FILES:
                out.append((p, rel, "字节码/运行痕迹", CMD_CLEAN))
            elif f.endswith(DELIVERY_EXTS):
                out.append((p, rel, "二进制产物（上传平台拒收）", CMD_ALL))
    return out


def check():
    """扫描交付残留（不清理）→ [路径]。空列表即交付达标。"""
    return [item[0] for item in scan()]




def _purge_subdirs(parent, prefix=None):
    """删除 parent 下全部（或前缀匹配的）子目录，保留 parent 本身。→ 删除数"""
    removed = 0
    if not os.path.isdir(parent):
        return removed
    for name in os.listdir(parent):
        p = os.path.join(parent, name)
        if os.path.isdir(p) and (prefix is None or name.startswith(prefix)):
            shutil.rmtree(p, ignore_errors=True)
            removed += 1
    return removed


def _purge_files(parent, exts):
    """删除 parent 下指定扩展名的文件（不递归）。→ 删除数"""
    removed = 0
    if not os.path.isdir(parent):
        return removed
    for f in os.listdir(parent):
        p = os.path.join(parent, f)
        if os.path.isfile(p) and any(f.endswith(e) for e in exts):
            try:
                os.remove(p)
                removed += 1
            except OSError:
                pass
    return removed


def _rmdir_if_empty(path):
    """目录清空后把目录本身也删掉 → 1/0。
    这些目录由写入方 makedirs 按需重建；留着就是交付残留（zip 会带目录项）。"""
    try:
        if os.path.isdir(path) and not os.listdir(path):
            os.rmdir(path)
            return 1
    except OSError:
        pass
    return 0


def purge_artifacts(shots=False, output_charts=False, reports=False, include_db=False):
    """运行产物清理（全部可再生；monitor.db 默认保留）。→ 清理项数"""
    removed = 0
    data_dir, output_dir, shots_dir = _dirs()
    if shots:
        removed += _purge_subdirs(shots_dir)          # social/ 等子目录
        removed += _purge_files(shots_dir, (".png", ".jpg"))
        removed += _rmdir_if_empty(shots_dir)
    if output_charts or reports:
        removed += _purge_subdirs(output_dir, prefix="charts_")
    if reports:
        removed += _purge_files(output_dir, (".docx", ".xlsx"))
    if output_charts or reports:
        removed += _rmdir_if_empty(output_dir)
    if include_db:
        db = os.path.join(data_dir, "monitor.db")
        if os.path.isfile(db):
            try:
                os.remove(db)
                removed += 1
            except OSError as e:
                print(f"⚠ monitor.db 删除失败（可能被占用）：{e}")
    return removed


def main():
    ap = argparse.ArgumentParser(description="清理缓存与运行产物")
    ap.add_argument("--check", action="store_true",
                    help="只检查不清理：无缓存残留退出码 0，有则退出码 1 并列出（交付前验证）")
    ap.add_argument("--shots", action="store_true", help="清理 data/shots 截图")
    ap.add_argument("--output", action="store_true", help="清理 data/output 图表（报告保留）")
    ap.add_argument("--all", action="store_true", help="清理全部产物（图表+截图+报告；数据库保留）")
    ap.add_argument("--include-db", action="store_true", help="连 monitor.db 一并删除（慎用）")
    args = ap.parse_args()

    if args.check:
        residues = scan()
        if residues:
            print(f"❌ 发现 {len(residues)} 项交付残留（上传平台禁二进制/运行态文件）：")
            by_cat = {}
            for _p, rel, cat, hint in residues:
                by_cat.setdefault(cat, []).append((rel, hint))
            for cat, items in by_cat.items():
                print(f"  【{cat}】")
                for rel, hint in items[:20]:
                    print(f"    {rel}   → {hint}")
                if len(items) > 20:
                    print(f"    …另 {len(items) - 20} 项同类")
            sys.exit(1)
        print("✅ 无交付残留（字节码/二进制/运行态/用户库），可交付")
        return

    removed = clean()
    print(f"已清理 {removed} 个缓存项")
    if args.shots or args.output or args.all or args.include_db:
        n = purge_artifacts(shots=args.shots or args.all,
                            output_charts=args.output or args.all,
                            reports=args.all,
                            include_db=args.include_db)
        print(f"已清理 {n} 个运行产物（图表/截图{'/报告' if args.all else ''}；"
              f"monitor.db {'已删除' if args.include_db else '保留'}）")


if __name__ == "__main__":
    main()
