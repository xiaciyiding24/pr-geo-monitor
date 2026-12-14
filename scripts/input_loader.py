# -*- coding: utf-8 -*-
"""输入解析：文章链接/标题/正文/关键词（任意组合）→ 统一 MonitorTarget。

批量/多格式导入（v1.3）：
  JSON  {"targets":[{url,title,content,keywords,...}]}
  CSV   列含 url|title|content|keywords|media|date（中英列名均可）
  Excel .xlsx 每行一个目标（同 CSV 列名映射，另支持 region 列）
  Word  .docx 单篇稿件：首个标题样式/首段 → title，其余段落 → content
  图片  .png/.jpg/.jpeg/.bmp/.webp 按需 OCR（pytesseract/rapidocr）→ content

MonitorTarget 字段：
  id / url / title / media / date / content / keywords
  key_facts / fingerprints / probe_q / knowledge_probe（由 fingerprint 模块补充）
"""
import csv
import hashlib
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import http_get, clean_space, domain_of, now_iso          # noqa: E402
from errors import (FriendlyError, E_NO_INPUT, E_FETCH_FAILED,        # noqa: E402
                    E_BAD_INPUT_FILE, E_NO_OCR)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fingerprint  # noqa: E402

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def fetch_article(url, timeout=25):
    """抓取文章页 → (title, content, media_hint)。移动 UA 提高兼容性，提取失败不抛异常只返回空。"""
    try:
        html, final_url = http_get(url, timeout=timeout, mobile=True)
    except Exception as e:
        raise FriendlyError(E_FETCH_FAILED, f"抓取文章链接失败：{e}",
                            "检查链接是否可公开访问；也可改用 --title/--content 手工提供内容")
    title = ""
    for pat in (r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"',
                r'<meta[^>]+name="title"[^>]+content="([^"]+)"',
                r"<title[^>]*>(.*?)</title>",
                r'id="activity-name"[^>]*>(.*?)</h1>'):  # 微信公众号
        m = re.search(pat, html, re.S)
        if m:
            title = clean_space(re.sub(r"<[^>]+>", "", m.group(1)))
            if title:
                break
    # 正文：优先 article/正文容器，退化到 body 去标签
    content = ""
    for pat in (r'<div[^>]*id="js_content"[^>]*>(.*?)</div>\s*<script',  # 微信
                r"<article[^>]*>(.*?)</article>",
                r'<div[^>]+class="[^"]*(?:article-content|article_content|content|main-text|TRS_Editor)[^"]*"[^>]*>(.*?)</div>'):
        m = re.search(pat, html, re.S)
        if m:
            content = clean_space(re.sub(r"<(script|style)[^>]*>.*?</\1>", "", m.group(1), flags=re.S))
            content = clean_space(re.sub(r"<[^>]+>", "", content))
            if len(content) > 200:
                break
    if len(content) < 200:
        body = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.S)
        content = clean_space(re.sub(r"<[^>]+>", " ", body))[:8000]
    media_hint = domain_of(final_url)
    return title, content, media_hint


# v1.5：URL 跟踪参数（同一篇文章带不同分享参数时指纹仍一致，历史才能串起来）
_TRACKING_PARAMS_PREFIX = ("utm_", "spm", "from", "ref", "share_", "ch", "src", "sid")


def canonical_url(url):
    """URL 规范化（去跟踪参数/锚点/尾斜杠，host 小写，去 www/m 前缀）→ 指纹基准。"""
    u = (url or "").strip()
    if not u:
        return ""
    p = urllib.parse.urlsplit(u if "://" in u else "http://" + u)
    host = (p.hostname or "").lower()
    for prefix in ("www.", "m.", "mobile."):
        if host.startswith(prefix):
            host = host[len(prefix):]
            break
    path = (p.path or "/").rstrip("/")
    kept = [(k, v) for k, v in urllib.parse.parse_qsl(p.query or "", keep_blank_values=False)
            if not any(k.lower().startswith(t) for t in _TRACKING_PARAMS_PREFIX)]
    query = urllib.parse.urlencode(kept) if kept else ""
    return urllib.parse.urlunsplit(("http", host, path, query, ""))


def url_fingerprint_id(url):
    """URL 指纹 → 稳定目标 ID（T+md5 前 10 位）。同一文章复跑 ID 不变 → 历史自动串联，
    7/30 天衰减对比依赖此设计（v1.4.1 的时间戳 ID 每次复跑都是新目标，历史会断链）。"""
    c = canonical_url(url)
    if not c:
        return ""
    return "T" + hashlib.md5(c.encode("utf-8")).hexdigest()[:10]


def _as_keywords(keywords):
    """关键词入参归一 → [str]。三种真实来源必须都吃下：
    CLI/CSV 的 "品牌词,产品词"、JSON 批量文件里已经是 list 的 ["品牌词","产品词"]、
    以及从 SQLite targets.keywords 读回来的 JSON 数组字符串（schedule/jobs --target-id 路径）。
    v1.8 前一律 re.split，list 直接 TypeError，JSON 字符串则被切出带引号括号的脏词。"""
    if not keywords:
        return []
    if isinstance(keywords, (list, tuple, set)):
        parts = [str(k) for k in keywords]
    else:
        s = str(keywords).strip()
        if s.startswith("["):
            try:
                parsed = json.loads(s)
            except Exception:
                parsed = None
            parts = [str(k) for k in parsed] if isinstance(parsed, list) else [s]
        else:
            parts = re.split(r"[,，;；\s]+", s)
    return [k.strip() for k in parts if k and k.strip()]


def build_target(url=None, title=None, content=None, keywords=None,
                 media=None, date=None, target_id=None, enrich=True):
    """构造 MonitorTarget。四种输入至少其一；有 url 且缺正文时自动抓取。
    v1.5：未显式给 target_id 且有 url 时，目标 ID = URL 指纹（复跑同链接触发同一 ID，
    历史与衰减曲线自动串联）；无 url 时保持时间戳 ID。"""
    if not any([url, title, content, keywords]):
        raise FriendlyError(E_NO_INPUT, "未提供任何监控输入（链接/标题/正文/关键词至少其一）",
                            "例如：run.py full --url https://... --keywords \"品牌词,产品词\"")
    if url and not content:
        t, c, hint = fetch_article(url)
        title = title or t
        content = content or c
        media = media or hint
    keywords = _as_keywords(keywords)
    target = {
        "id": target_id or (url_fingerprint_id(url) if url
                             else "T" + now_iso().replace("-", "").replace(":", "").replace("T", "")[:12]),
        "url": url or "",
        "title": title or "",
        "media": media or "",
        "date": date or "",
        "content": (content or "")[:20000],
        "keywords": keywords,
        "key_facts": [], "fingerprints": [], "probe_q": "", "knowledge_probe": "",
    }
    if enrich:
        fingerprint.enrich(target)
    return target


def load_batch(path):
    """批量任务文件（JSON/CSV/Excel 每行一个目标；Word/图片为单目标导入）→ [target]。"""
    if not os.path.exists(path):
        raise FriendlyError(E_BAD_INPUT_FILE, f"批量任务文件不存在：{path}", "检查 --input-file 路径")
    ext = os.path.splitext(path)[1].lower()
    if ext in IMAGE_EXTS:
        return [load_image(path)]
    if ext == ".docx":
        return [load_docx(path)]
    if ext in (".xlsx", ".xlsm"):
        rows = load_rows_xlsx(path)
    elif ext == ".csv":
        rows = load_rows_csv(path)
    else:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        rows = data["targets"] if isinstance(data, dict) and "targets" in data else data
        rows = [{k: (v or "") if isinstance(v, str) else v for k, v in r.items()} for r in rows]
    targets = []
    for i, r in enumerate(rows, 1):
        # v1.5：批量行未显式给 id 且有 url 时用 URL 指纹（复跑同文件历史不断链）
        rid = r.get("id") or (url_fingerprint_id(r.get("url")) if r.get("url") else f"T{i}")
        targets.append(build_target(
            url=r.get("url"), title=r.get("title"), content=r.get("content"),
            keywords=r.get("keywords"), media=r.get("media"), date=r.get("date"),
            target_id=rid))
    if not targets:
        raise FriendlyError(E_BAD_INPUT_FILE, "批量任务文件解析后为空", "检查文件结构（参考 SKILL.md 示例）")
    return targets


# ---------------- v1.3：多格式导入 ----------------
_COL_ALIASES = {
    "url": {"url", "链接", "文章链接", "原文链接", "link"},
    "title": {"title", "标题", "文章标题", "新闻标题"},
    "content": {"content", "正文", "内容", "文本", "稿件正文"},
    "keywords": {"keywords", "关键词", "品牌词"},
    "media": {"media", "媒体", "来源", "来源媒体"},
    "date": {"date", "日期", "发布时间", "投放时间", "发布日期"},
    "region": {"region", "地区", "区域"},
}


def _map_columns(header):
    """表头 → 标准字段映射（中英别名、大小写/首尾空格容错）。→ {列索引: 字段名}"""
    mapping = {}
    for i, h in enumerate(header):
        hn = str(h or "").strip().lower()
        for field, aliases in _COL_ALIASES.items():
            if hn in {a.lower() for a in aliases}:
                mapping[i] = field
                break
    return mapping


def load_rows_csv(path):
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        rows_raw = [r for r in reader if any((c or "").strip() for c in r)]
    if not rows_raw:
        return []
    mapping = _map_columns(rows_raw[0])
    out = []
    for raw in rows_raw[1:]:
        row = {}
        for i, field in mapping.items():
            if i < len(raw):
                row[field] = (raw[i] or "").strip()
        out.append(row)
    return out


def load_rows_xlsx(path):
    """Excel 批量任务 → [行 dict]。首行为表头（中英列名均可），每行一个目标。"""
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise FriendlyError(E_BAD_INPUT_FILE, "Excel 导入需要 openpyxl（未安装）",
                            "pip install openpyxl，或改存 CSV/JSON 后导入")
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows_raw = [[c.value for c in row] for row in ws.iter_rows() if any(c.value is not None for c in row)]
    wb.close()
    if not rows_raw:
        return []
    mapping = _map_columns(rows_raw[0])
    if not mapping:
        raise FriendlyError(E_BAD_INPUT_FILE, "Excel 表头无法识别（需含 url/标题/正文/关键词 等列）",
                            "首行请填列名，如：url | title | keywords | media | date")
    out = []
    for raw in rows_raw[1:]:
        row = {}
        for i, field in mapping.items():
            if i < len(raw) and raw[i] is not None:
                row[field] = str(raw[i]).strip()
        if any(row.get(k) for k in ("url", "title", "content", "keywords")):
            out.append(row)
    return out


def load_docx(path, keywords=None):
    """Word 稿件导入 → MonitorTarget。首个标题样式/首段为标题，其余段落为正文。"""
    try:
        from docx import Document
    except ImportError:
        raise FriendlyError(E_BAD_INPUT_FILE, "Word 导入需要 python-docx（未安装）",
                            "pip install python-docx")
    try:
        doc = Document(path)
    except Exception as e:
        raise FriendlyError(E_BAD_INPUT_FILE, f"Word 文件解析失败：{e}",
                            "确认文件为 .docx 格式且未损坏")
    paras = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    if not paras:
        raise FriendlyError(E_BAD_INPUT_FILE, "Word 文件中未读到非空文本",
                            "检查文档内容；也可直接用 --title/--content 提供")
    title, body = paras[0], paras[1:]
    for p in doc.paragraphs:  # 优先取标题样式段落作为 title
        if p.text.strip() and (p.style.name or "").lower().startswith(("heading", "标题")):
            title = p.text.strip()
            body = [x for x in paras if x != title]
            break
    return build_target(title=title, content="\n".join(body), keywords=keywords,
                        media="Word导入")


def ocr_image(path):
    """图片文字识别（按需）：优先 pytesseract（中文），其次 rapidocr。→ 文本。
    无可用 OCR 库时抛 FriendlyError（附安装指引），识别结果过短同样报错。"""
    text = ""
    try:
        import pytesseract
        from PIL import Image
        try:
            text = pytesseract.image_to_string(Image.open(path), lang="chi_sim+eng")
        except Exception:
            text = pytesseract.image_to_string(Image.open(path))
    except ImportError:
        try:
            from rapidocr_onnxruntime import RapidOCR
            ocr = RapidOCR()
            result, _ = ocr(path)[:2]
            text = "\n".join(line[1] for line in (result or []))
        except ImportError:
            raise FriendlyError(E_NO_OCR, "图片导入需要 OCR 能力，但本机未安装可用 OCR 库",
                                "二选一安装：pip install pytesseract pillow（需 Tesseract 引擎）或 "
                                "pip install rapidocr_onnxruntime；或改用 --title/--content 手工提供文字")
    text = clean_space(text)
    if len(text) < 20:
        raise FriendlyError(E_NO_OCR, f"图片识别文字过短（{len(text)} 字），无法作为监控正文",
                            "换更清晰的截图/扫描件，或改用 --title/--content/--keywords 手工提供")
    return text


def load_image(path, keywords=None):
    """图片导入（新闻截图/海报等）→ MonitorTarget：OCR 文本作为正文。"""
    text = ocr_image(path)
    return build_target(title=text[:60], content=text, keywords=keywords,
                        media="图片导入(OCR)")


def split_urls(url_str):
    """--url 多链接拆分（逗号/分号/空白分隔）→ [url]。"""
    return [u.strip() for u in re.split(r"[,，;；\s]+", url_str or "") if u.strip()]
