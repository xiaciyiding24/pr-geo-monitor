# -*- coding: utf-8 -*-
"""test_v18_release_gates.py — 发布闸门：文档里写出去的数字必须能从代码反查。

SKILL.md / references 里的家数与版本一旦和注册表脱钩就成了虚假宣传（上传审核会当面打回，
用户也会按文档去数渠道）。本文件把"文档 = 代码"钉成测试：改名单不改文档会直接变红。
另含两条交付守卫：cleanup_cache 的残留扫描覆盖面、clean.py 无参数不得动手删文件。
"""
import os
import re
import shutil
import subprocess
import sys

import _base  # noqa: F401  （scripts/ 路径注入 + 运行时状态隔离）
import pytest

ROOT = os.path.dirname(os.path.abspath(_base.__file__))
ROOT = os.path.dirname(ROOT)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)  # 根目录的 clean.py 也要能 import


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


SKILL = _read("SKILL.md")


def _frontmatter_version():
    m = re.search(r"^version:\s*([\d.]+)\s*$", SKILL, re.M)
    assert m, "SKILL.md frontmatter 缺 version 字段"
    return m.group(1)


def _norm_name(s):
    """平台/媒体名归一：去掉结尾括注（注册表写 纳米AI(360)，排障手册写 纳米AI）。"""
    return re.sub(r"[（(][^（）()]*[)）]\s*$", "", s or "").strip()


# ================ 一、版本链：frontmatter / 描述 / H1 / changelog 必须同源 ================
class TestVersionChain:
    def test_version_is_semver(self):
        assert re.fullmatch(r"\d+\.\d+\.\d+", _frontmatter_version())

    def test_h1_carries_frontmatter_version(self):
        m = re.search(r"^# (.+?)（v([\d.]+)）\s*$", SKILL, re.M)
        assert m, "H1 标题未带版本"
        assert m.group(2) == _frontmatter_version(), "H1 版本与 frontmatter 不一致"

    def test_description_block_carries_frontmatter_version(self):
        m = re.search(r"^description: >\n\s+(\S+?)（v([\d.]+)）", SKILL, re.M)
        assert m, "description 首行未带版本"
        assert m.group(2) == _frontmatter_version(), "description 版本与 frontmatter 不一致"

    def test_first_changelog_matches_frontmatter(self):
        heads = re.findall(r"^## 📝 v([\d.]+)", SKILL, re.M)
        assert heads, "SKILL.md 没有任何 changelog 小节"
        expect = ".".join(_frontmatter_version().split(".")[:2])
        assert heads[0] == expect, f"changelog 首节 v{heads[0]} 不是当前版本 {expect}（新改动必须登记）"

    def test_no_stale_version_in_body(self):
        """正文不得残留与 frontmatter 冲突的 vX.Y.Z 标注。"""
        for m in re.finditer(r"（v(\d+\.\d+\.\d+)）", SKILL):
            assert m.group(1) == _frontmatter_version(), f"正文残留旧版本标注 v{m.group(1)}"


# ================ 二、渠道家数：一律由 channel_inventory() 反查 ================
@pytest.fixture(scope="module")
def inventory():
    import run as run_mod
    return run_mod.channel_inventory()


class TestChannelCounts:
    def test_total_line_matches_inventory(self, inventory):
        counts = {k: len(v) for k, v in inventory.items()}
        total = sum(counts.values())
        core = total - counts["regional"]
        assert f"监控渠道共 **{total} 个**" in SKILL, "总览里的渠道总数与注册表不一致"
        assert f"合计 {total} 个渠道（默认采集口径 {core} + 地区层 {counts['regional']}）" in SKILL, (
            "channels 示例注释里的总数/口径与注册表不一致")
        assert f"默认采集口径 {core} 个（不含地区层）" in SKILL

    def test_layer_counts_in_summary_line(self, inventory):
        c = {k: len(v) for k, v in inventory.items()}
        line = next(ln for ln in SKILL.splitlines() if ln.startswith("监控渠道共"))
        for label, key in (("搜索引擎", "search"), ("全国权威媒体", "tier1"), ("垂直财经媒体", "tier2"),
                           ("地区主流媒体", "regional"), ("自媒体平台", "social"), ("AI 平台", "ai")):
            assert f"{label} {c[key]}" in line, f"总览行里 {label} 的家数与注册表不一致：{line}"

    def test_media_layer_site_check_line(self, inventory):
        n = len(inventory["tier1"]) + len(inventory["tier2"])
        assert f"{n} 家核心媒体" in SKILL

    def test_ai_home_and_abroad_split(self, inventory):
        ai = inventory["ai"]
        cn = [p for p in ai if p.get("region") == "cn"]
        intl = [p for p in ai if p.get("region") != "cn"]
        assert len(cn) + len(intl) == len(ai)
        doc = _read("references", "ai_platforms.md")
        assert f"（{len(ai)} 家：国内 {len(cn)} + 国际 {len(intl)}）" in doc.splitlines()[0]
        assert f"AI平台GEO检测{len(ai)}家" in SKILL
        assert f"**{len(ai)} 家 AI 平台 GEO 检测**" in SKILL

    def test_platforms_flag_lists_every_id(self, inventory):
        row = re.search(r"^\| --platforms \|.*$", SKILL, re.M).group(0)
        ids = [p["id"] for p in inventory["ai"]]
        assert f"全部 {len(ids)} 家" in row
        listed = row.split("id：")[-1].strip().rstrip("|").strip()
        assert listed.split(",") == ids, "--platforms 文档 id 清单与注册表不一致"

    def test_media_doc_lists_match_registry(self, inventory):
        """references/media_registry.md 的 Tier1/Tier2 名单必须与注册表逐家一致。"""
        import registry_media as rm
        doc = _read("references", "media_registry.md")
        for title, pool, layer in (("### Tier1 全国权威媒体", rm.TIER1_NATIONAL, "tier1"),
                                   ("### Tier2 垂直财经媒体", rm.TIER2_FINANCE, "tier2")):
            assert len(pool) == len(inventory[layer])
            head = re.search(re.escape(title) + r"（(\d+) 家", doc)
            assert head and int(head.group(1)) == len(pool), f"{title} 标题家数与注册表不一致"
            block = doc.split(title)[1].split("\n")[1].strip()
            assert [n for n in block.split("、") if n] == [m["name"] for m in pool], (
                f"{layer} 文档名单与注册表不一致")
        first = doc.splitlines()[0]
        assert f"核心 {len(rm.CORE_MEDIA)} 家 + 地区 {len(rm.TIER3_REGIONAL)} 家" in first
        assert (f"（Tier1 {len(rm.TIER1_NATIONAL)} + Tier2 {len(rm.TIER2_FINANCE)} "
                f"= {len(rm.CORE_MEDIA)} 家）") in doc

    def test_ai_doc_rows_match_registry(self, inventory):
        doc = _read("references", "ai_platforms.md")
        rows = [[c.strip() for c in ln.strip().strip("|").split("|")]
                for ln in doc.splitlines() if ln.strip().startswith("|")]
        names = [r[0] for r in rows if len(r) == 6 and r[0] not in ("平台", "") and not set(r[0]) <= set("-: ")]
        assert len(names) == len(inventory["ai"]), "ai_platforms.md 平台行数与注册表不一致"
        assert sorted(map(_norm_name, names)) == sorted(_norm_name(p["name"]) for p in inventory["ai"])

    def test_skill_line_budget(self):
        n = len(SKILL.splitlines())
        assert n <= 450, f"SKILL.md {n} 行，超过上传硬上限 450 行"


# ================ 三、评分公式：文档权重 = 代码权重 ================
class TestFormulaReconciliation:
    def test_geo_score_card_weights_match_doc(self):
        """小白词典里"当前口径"的评分公式必须与 metrics.geo_score_card 的实现一致。
        （v1.7 改过权重，词典却还留着 v1.3 的 ×30/×20——用户按文档核对会认定工具算错。）"""
        import inspect

        import metrics
        src = inspect.getsource(metrics.geo_score_card)
        m = re.search(r"base \+ facts_rate \* (\d+) \+ accuracy \* (\d+) \+ depth_score \* (\d+)", src)
        assert m, "geo_score_card 评分式结构变化，请同步更新本对账测试的正则"
        row = next(ln for ln in SKILL.splitlines() if ln.startswith("| GEO 评分卡 |"))
        for w in m.groups():
            assert f"×{w}" in row, f"评分权重 ×{w} 未出现在词典行：{row}"
        bonuses = re.search(r"\{\"direct\": (\d+), \"mention\": (\d+)\}", src)
        assert bonuses and f"direct+{bonuses.group(1)}" in row and f"mention+{bonuses.group(2)}" in row
        base = re.search(r"\{\"hit\": (\d+), \"partial\": (\d+), \"miss\": (\d+)\}", src)
        assert base and f"hit {base.group(1)}/partial {base.group(2)}/miss {base.group(3)}" in row


# ================ 四、cleanup_cache 残留扫描覆盖面 ================
class TestDeliveryScan:
    @pytest.fixture()
    def sandbox(self, tmp_path, monkeypatch):
        import cleanup_cache
        root = tmp_path / "pkg"
        (root / "scripts").mkdir(parents=True)
        (root / "data").mkdir(parents=True)
        monkeypatch.setattr(cleanup_cache, "ROOT", str(root))
        return root, cleanup_cache

    @staticmethod
    def _touch(root, rel, content=b"x"):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        return p

    def test_scan_covers_runtime_binaries(self, sandbox):
        root, cc = sandbox
        for rel in ("data/monitor.db", "data/run.log", "data/baidu_state.json",
                    "pkg.zip", "data/output/报告.docx", "data/shots/kimi.png",
                    "scripts/stale.tmp", "data/cache/ai/T1_kimi.json"):
            self._touch(root, rel)
        cats = {rel: cat for _p, rel, cat, _h in cc.scan()}
        for rel in ("data/monitor.db", "data/run.log", "data/baidu_state.json", "pkg.zip",
                    "data/output/报告.docx", "data/shots/kimi.png", "scripts/stale.tmp"):
            assert rel in cats, f"{rel} 未被交付扫描覆盖"
        assert cats["data/cache/"] == "运行缓存"
        assert "data/cache" not in cats and "data/cache/ai" not in cats  # 整目录上报，不重复计

    def test_monitor_db_is_reported_but_never_deleted(self, sandbox):
        """用户历史：check 必须点名（禁入包），clean 绝不能顺手删掉它。"""
        root, cc = sandbox
        db = self._touch(root, "data/monitor.db")
        hint = [h for _p, rel, _c, h in cc.scan() if rel == "data/monitor.db"][0]
        assert "移出包外" in hint and "--include-db" in hint
        assert cc.clean() >= 0
        assert db.exists()

    def test_clean_removes_scratch_and_runtime_cache(self, sandbox):
        root, cc = sandbox
        pyc = root / "scripts" / "__pycache__"
        pyc.mkdir()
        for rel in ("scripts/__pycache__/m.cpython-314.pyc", "data/run.log",
                    "data/baidu_state.json", "data/cache/ai/T1.json"):
            self._touch(root, rel)
        removed = cc.clean()
        assert removed >= 4
        assert not pyc.exists()
        assert not (root / "data" / "cache").exists()
        assert not (root / "data" / "run.log").exists()
        assert not (root / "data" / "baidu_state.json").exists()
        assert cc.scan() == []

    def test_clean_tree_scans_empty(self, sandbox):
        root, cc = sandbox
        assert cc.check() == []
        self._touch(root, "data/monitor.db")
        assert cc.check() == [str(root / "data" / "monitor.db")]

    def test_repo_itself_is_clean(self):
        """真实包树必须零残留——上传被拒时的第一道保险。"""
        import cleanup_cache
        leftovers = cleanup_cache.scan()
        assert leftovers == [], f"包内有交付禁用残留：{[(r, c) for _p, r, c, _h in leftovers]}"

    def test_empty_runtime_dirs_are_residue(self, sandbox):
        """旧实现只报文件不报目录：clean.py 喊"违规嵌套目录会被拒"而 cleanup_cache --check
        说"可交付"，两个闸门对同一棵树给出相反结论。目录存在即残留（写入方 makedirs 会重建）。"""
        root, cc = sandbox
        (root / "data" / "shots" / "social").mkdir(parents=True)
        cats = {rel: cat for _p, rel, cat, _h in cc.scan()}
        assert cats.get("data/shots/") == "运行产物目录"
        assert "data/shots/social" not in cats  # 上层整目录上报，不再逐个空目录刷屏

    def test_purge_shots_leaves_no_dir_behind(self, sandbox):
        """清理必须做到幂等：--shots/--all 之后 scan() 要真的空，不能剩个空目录继续红。"""
        root, cc = sandbox
        self._touch(root, "data/shots/social/zhihu_1.png")
        assert cc.purge_artifacts(shots=True) >= 2
        assert not (root / "data" / "shots").exists()
        assert cc.scan() == []


# ================ 五、clean.py：无参数不得动手 ================
class TestCleanScript:
    def test_dry_run_only_lists(self, tmp_path, monkeypatch):
        import clean
        monkeypatch.setattr(clean, "SKILL_DIR", tmp_path)
        victim = tmp_path / "data" / "output" / "报告.docx"
        victim.parent.mkdir(parents=True)
        victim.write_bytes(b"x")
        clean.dry_run()
        assert victim.exists()

    def test_user_data_never_in_deletion_list(self, tmp_path, monkeypatch):
        """误执行 `python clean.py`（旧实现直接跑 full()）曾连用户复测历史一起删。"""
        import clean
        monkeypatch.setattr(clean, "SKILL_DIR", tmp_path)
        db = tmp_path / "data" / "monitor.db"
        db.parent.mkdir(parents=True)
        db.write_bytes(b"x")
        assert [f.name for f in clean._scan_user_data()] == ["monitor.db"]
        assert db not in clean._scan_binary()
        clean.full()
        assert db.exists()

    def test_binary_exts_cover_db_and_log(self):
        import clean
        assert {".db", ".log", ".sqlite", ".zip", ".bak"} <= clean.BINARY_EXTS

    def test_cli_no_arg_is_dry_run_end_to_end(self):
        """子进程真跑一次无参数调用：只允许打印，不许删任何东西。
        哨兵放在 data/shots 下——它是 clean.py RUNTIME_DIRS 的成员，--full 会整目录删掉，
        所以"哨兵还在"才真的证明无参数路径没动手。"""
        marker = os.path.join(ROOT, "data", "shots", "sentinel_probe.png")
        os.makedirs(os.path.dirname(marker), exist_ok=True)
        with open(marker, "wb") as f:
            f.write(b"x")
        try:
            r = subprocess.run([sys.executable, "-B", os.path.join(ROOT, "clean.py")],
                               capture_output=True, text=True, timeout=180, cwd=ROOT)
            assert r.returncode == 0, r.stderr[-400:]
            assert "默认只检查不删除" in r.stdout
            assert os.path.isfile(marker), "无参数调用竟然删掉了 data/shots"
        finally:
            shutil.rmtree(os.path.join(ROOT, "data", "shots"), ignore_errors=True)

    def test_social_shots_dir_honors_pr_geo_shots_dir(self):
        """social_insite 曾硬编码包内路径：PR_GEO_SHOTS_DIR 只对 AI 层生效，
        社媒直搜截图照常写进包内 → 交付残留 + 覆盖用户截图。改在导入期取值，只能子进程验。"""
        out = os.path.join(os.environ["PR_GEO_SHOTS_DIR"], "social")
        r = subprocess.run(
            [sys.executable, "-B", "-c",
             "import sys; sys.path.insert(0, 'scripts');"
             "import social_insite; print(social_insite.SHOTS_SOCIAL_DIR)"],
            capture_output=True, text=True, timeout=180, cwd=ROOT)
        assert r.returncode == 0, r.stderr[-400:]
        got = os.path.abspath(r.stdout.strip())
        assert got == os.path.abspath(out), f"社媒截图目录未跟随环境变量：{got}"
        assert not got.startswith(ROOT + os.sep), "默认路径又落回源码树"


# ================ 六、离线闸：测试套件不得发出真实请求、不得写包内 ================
class TestOfflineGate:
    def test_offline_flag_is_on(self):
        import common
        assert common.OFFLINE, "conftest 应默认打开 PR_GEO_OFFLINE（离线套件）"

    def test_http_get_blocked(self):
        import common
        with pytest.raises(RuntimeError, match="PR_GEO_OFFLINE"):
            common.http_get("https://www.baidu.com/")

    def test_sleep_is_neutralized(self):
        import time
        start = time.time()
        time.sleep(5)
        assert time.time() - start < 0.5, "conftest 未屏蔽真实 sleep"

    def test_runtime_paths_live_outside_the_package(self):
        import ai_prober
        import engine_search
        import run as run_mod
        import social_insite
        import storage
        for label, p in (("db", storage.DB_PATH), ("out", run_mod.OUT_DIR),
                         ("shots", ai_prober.SHOTS_DIR), ("ai_cache", ai_prober.CACHE_DIR),
                         ("shots_social", social_insite.SHOTS_SOCIAL_DIR),
                         ("baidu_state", engine_search.BAIDU_STATE_PATH)):
            ap = os.path.abspath(p)
            assert not ap.startswith(ROOT + os.sep), f"{label} 仍落在源码树内：{ap}"

    def test_no_bytecode_written_during_suite(self):
        import cleanup_cache
        assert not any(p.endswith((".pyc", ".pyo")) or p.endswith("__pycache__")
                       for p in cleanup_cache.check())
