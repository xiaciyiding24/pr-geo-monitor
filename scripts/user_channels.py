# -*- coding: utf-8 -*-
"""用户可维护渠道名单（v1.4）：新闻媒体网站 / 自媒体平台 / GEO AI 平台。

内置注册表（registry_*.py）保持不动；用户的增删启停落盘 data/user_channels.json：
  media     用户新增的媒体渠道（字段同 registry_media，需带 group：tier1/tier2/tier3）
  social    用户新增的自媒体平台（method 限 baidu_site/wb_insite/none）
  ai        用户新增的 AI 平台（字段同 registry_ai，缺省字段自动补齐）
  disabled  被用户停用的渠道（按层分组；内置与自定义均可停用）

配置入口：run.py customize 子命令（推荐），或直接编辑 JSON 文件。
测试隔离：环境变量 PR_GEO_USER_CHANNELS 可覆写配置文件路径。

无配置文件时全部 effective_*() 与内置注册表完全一致（默认行为零变化）。
"""
import os
import re

from common import read_json, write_json

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
LAYERS = ("media", "social", "ai")

_MEDIA_GROUPS = ("tier1", "tier2", "tier3")
_SOCIAL_METHODS = ("baidu_site", "wb_insite", "none")   # 用户可添加的通道（API 类通道为内置平台专属）
_SOCIAL_FALLBACKS = (None, "baidu_site")
_AI_INPUT_MODES = ("textarea", "contenteditable", "rich-textarea")
_AI_SEND_MODES = ("enter", "button", "enter_then_button")

_ID_RE = re.compile(r"^[a-z0-9_]{2,32}$")


def config_path():
    return os.environ.get("PR_GEO_USER_CHANNELS") or os.path.join(DATA_DIR, "user_channels.json")


def load():
    """读取并规范化配置（损坏/缺失返回干净默认值，绝不抛异常）。"""
    raw = read_json(config_path(), default=None)
    cfg = {"media": [], "social": [], "ai": [], "disabled": {"media": [], "social": [], "ai": []}}
    if not isinstance(raw, dict):
        return cfg
    for layer in LAYERS:
        items = raw.get(layer)
        if isinstance(items, list):
            cfg[layer] = [e for e in items if isinstance(e, dict) and e.get("id")]
    dis = raw.get("disabled")
    if isinstance(dis, list):  # 兼容扁平列表写法（id 跨层唯一）
        for layer in LAYERS:
            cfg["disabled"][layer] = [x for x in dis if isinstance(x, str)]
    elif isinstance(dis, dict):
        for layer in LAYERS:
            v = dis.get(layer)
            cfg["disabled"][layer] = [x for x in v if isinstance(x, str)] if isinstance(v, list) else []
    return cfg


def save(cfg):
    write_json(config_path(), cfg)


# ---------------- 内置名单访问 ----------------
def _builtin(layer):
    import registry_media
    import registry_social
    import registry_ai
    return {"media": registry_media.ALL_MEDIA,
            "social": registry_social.SOCIAL_PLATFORMS,
            "ai": registry_ai.AI_PLATFORMS}[layer]


def is_disabled(cfg, layer, cid):
    return cid in cfg["disabled"].get(layer, [])


def find(layer, cid):
    """在有效名单（内置未停用 + 自定义启用）中查渠道 → entry or None。"""
    for e in _effective(layer):
        if e["id"] == cid:
            return e
    return None


def _effective(layer):
    cfg = load()
    dis = set(cfg["disabled"].get(layer, []))
    out = [e for e in _builtin(layer) if e["id"] not in dis]
    for e in cfg[layer]:
        if e.get("enabled", True):
            e = dict(e)
            e.setdefault("custom", True)
            out.append(e)
    return out


# ---------------- 各层有效名单（采集管线消费入口） ----------------
def _group_of_media(m):
    g = m.get("group")
    if g in _MEDIA_GROUPS:
        return g
    import registry_media
    return registry_media.group_of(m)


def effective_media():
    """全部有效媒体（内置未停用 + 自定义启用，含地区层）。"""
    return _effective("media")


def effective_by_group(group):
    return [m for m in effective_media() if _group_of_media(m) == group]


def effective_tier1():
    return effective_by_group("tier1")


def effective_tier2():
    return effective_by_group("tier2")


def effective_tier3():
    return effective_by_group("tier3")


def effective_core():
    """默认采集口径的媒体池（全国权威 + 垂直财经 + 用户自定义核心层）。"""
    return effective_tier1() + effective_tier2()


def effective_social():
    return _effective("social")


def effective_ai():
    return _effective("ai")


def summary():
    """渠道定制概况（customize list / check-env 展示用）。"""
    cfg = load()
    return {"custom_media": len(cfg["media"]), "custom_social": len(cfg["social"]),
            "custom_ai": len(cfg["ai"]),
            "disabled": sum(len(v) for v in cfg["disabled"].values()),
            "effective_media": len(effective_media()),
            "effective_social": len(effective_social()),
            "effective_ai": len(effective_ai())}


# ---------------- 增删启停 ----------------
def _check_id(layer, cid, cfg=None):
    if not cid or not _ID_RE.match(cid):
        raise ValueError("id 仅限小写字母/数字/下划线（2~32 位），如 my_media_01")
    cfg = cfg or load()
    if any(e["id"] == cid for e in _builtin(layer)) or any(e["id"] == cid for e in cfg[layer]):
        raise ValueError(f"渠道 id『{cid}』在 {layer} 层已存在（自定义请用不同 id）")


def add(layer, entry):
    """新增自定义渠道 → 落盘后的 entry。非法字段抛 ValueError（CLI 友好提示）。"""
    if layer not in LAYERS:
        raise ValueError(f"未知层 {layer}（可选：{'/'.join(LAYERS)}）")
    entry = dict(entry)
    entry["id"] = (entry.get("id") or "").strip().lower()
    entry["name"] = (entry.get("name") or "").strip()
    if not entry["name"]:
        raise ValueError("缺少渠道名称 name")
    cfg = load()
    _check_id(layer, entry["id"], cfg)

    if layer == "media":
        group = entry.get("group") or "tier2"
        if group not in _MEDIA_GROUPS:
            raise ValueError("媒体 group 仅限 tier1(全国权威)/tier2(垂直财经)/tier3(地区主流)")
        entry["group"] = group
        if group == "tier3" and not (entry.get("region") or "").strip():
            raise ValueError("地区媒体（tier3）必须提供 region（省/市，如 北京）")
        domains = entry.get("domains") or []
        if isinstance(domains, str):
            domains = [d.strip() for d in re.split(r"[,，;；\s]+", domains)]
        entry["domains"] = [d for d in domains if d]
        if not entry["domains"] and not entry.get("note"):
            raise ValueError("媒体至少提供域名 domains（或 note 说明为何无公开网页通道）")
        ss = entry.get("site_search")
        if ss and "{q}" not in ss:
            raise ValueError("site_search 模板必须包含 {q} 关键词占位符")
        entry["region"] = (entry.get("region") or "").strip()
        entry["site_search"] = ss or None
        entry["note"] = (entry.get("note") or "").strip() or "用户自定义媒体（v1.4）"
    elif layer == "social":
        method = entry.get("method") or "baidu_site"
        if method not in _SOCIAL_METHODS:
            raise ValueError("自定义自媒体 method 仅限 " + "/".join(_SOCIAL_METHODS)
                             + "（weibo_api 等为内置平台专属通道）")
        entry["method"] = method
        fb = entry.get("fallback")
        if fb not in _SOCIAL_FALLBACKS:
            raise ValueError("fallback 仅限 baidu_site 或留空")
        entry["fallback"] = fb
        domains = entry.get("domains") or []
        if isinstance(domains, str):
            domains = [d.strip() for d in re.split(r"[,，;；\s]+", domains)]
        entry["domains"] = [d for d in domains if d]
        if method != "none" and not entry["domains"]:
            raise ValueError("该通道需要提供域名 domains（百度 site: 检索用）")
        entry["note"] = (entry.get("note") or "").strip() or "用户自定义自媒体平台（v1.4）"
    else:  # ai
        entry_url = (entry.get("entry") or "").strip()
        if not entry_url.startswith("https://"):
            raise ValueError("AI 平台 entry 必须是 https:// 入口地址")
        entry["entry"] = entry_url
        entry["region"] = entry.get("region") or "cn"
        if entry["region"] not in ("cn", "intl"):
            raise ValueError("region 仅限 cn/intl")
        entry.setdefault("input_mode", "textarea")
        if entry["input_mode"] not in _AI_INPUT_MODES:
            raise ValueError("input_mode 仅限 " + "/".join(_AI_INPUT_MODES))
        entry.setdefault("input_selector", "textarea" if entry["input_mode"] == "textarea"
                         else '[contenteditable="true"]')
        entry.setdefault("send_mode", "enter")
        if entry["send_mode"] not in _AI_SEND_MODES:
            raise ValueError("send_mode 仅限 " + "/".join(_AI_SEND_MODES))
        entry.setdefault("web_search", "auto")
        entry.setdefault("login_required", False)
        entry.setdefault("stability", "ok")
        entry["notes"] = (entry.get("notes") or entry.get("note") or "").strip() \
            or "用户自定义 AI 平台（v1.4，GEO 检测配置为默认值，异常如实标注）"

    entry["custom"] = True
    entry["enabled"] = True
    cfg[layer].append(entry)
    save(cfg)
    return entry


def remove(layer, cid):
    """移除渠道：自定义渠道 → 删除；内置渠道 → 停用（可用 enable 恢复）。→ 'removed'/'disabled'"""
    cfg = load()
    for i, e in enumerate(cfg[layer]):
        if e["id"] == cid:
            cfg[layer].pop(i)
            if cid in cfg["disabled"].get(layer, []):
                cfg["disabled"][layer].remove(cid)
            save(cfg)
            return "removed"
    if any(e["id"] == cid for e in _builtin(layer)):
        if cid not in cfg["disabled"][layer]:
            cfg["disabled"][layer].append(cid)
            save(cfg)
        return "disabled"
    raise KeyError(f"{layer} 层不存在渠道 {cid}")


def set_enabled(layer, cid, enabled=True):
    """启用/停用渠道（内置与自定义均可；停用不删除配置）。→ 是否生效变更"""
    cfg = load()
    exists = any(e["id"] == cid for e in _builtin(layer)) or \
        any(e["id"] == cid for e in cfg[layer])
    if not exists:
        raise KeyError(f"{layer} 层不存在渠道 {cid}")
    dis = cfg["disabled"][layer]
    if enabled:
        changed = cid in dis
        cfg["disabled"][layer] = [x for x in dis if x != cid]
    else:
        changed = cid not in dis
        if changed:
            dis.append(cid)
    if changed:
        save(cfg)
    return changed


def reset():
    """清空全部用户定制（恢复出厂名单）。→ 是否存在配置文件"""
    p = config_path()
    if os.path.exists(p):
        os.remove(p)
        return True
    return False
