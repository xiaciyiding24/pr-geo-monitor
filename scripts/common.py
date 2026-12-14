# -*- coding: utf-8 -*-
"""共享工具：HTTP 抓取（gzip/ssl/UA 池轮换/瞬态重试）、文本清洗、XML 安全、URL 域名、JSON 文件读写。"""
import gzip
import json
import os
import random
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime


def _env_on(name):
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "yes", "on")


# TLS 校验：v1.8 默认开启。此前全局 CERT_NONE + 关主机名校验，等于本工具所有
# 抓取（文章正文/媒体页/微博/B站接口）都可被中间人替换——而替换内容直接决定
# "是否收录/是否负面"的结论，属于把安全假设写进产品输出。
# 个别老站点证书链不完整时会在渠道结果里报 error（不是 miss，结论不受污染），
# 确需放行再显式设 PR_GEO_INSECURE_TLS=1，不要写回默认值。
INSECURE_TLS = _env_on("PR_GEO_INSECURE_TLS")


def build_context(verify=True):
    ctx = ssl.create_default_context()
    if not verify:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


CTX = build_context(verify=not INSECURE_TLS)
CTX_UNVERIFIED = build_context(verify=False)

# UA 池：桌面 + 移动，按调用轮换降低指纹识别
UA_POOL_DESKTOP = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv/127.0) Gecko/20100101 Firefox/127.0",
]
UA_POOL_MOBILE = [
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36",
]

# XML 非法控制字符（docx 保存报错的元凶，来自 pdftotext/网页正文）
CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


# ---------------- HTTP 瞬态重试参数 ----------------
# 只重试"同一次请求重发可能有不同结果"的失败：连接超时/连接重置/DNS 抖动、
# 429 与 5xx。证书错误、404/403 等确定性失败绝不重试（重试只会拖慢整轮并放大风控压力）。
TRANSIENT_HTTP = (429, 500, 502, 503, 504)
RETRY_ATTEMPTS = 3
RETRY_BASE_WAIT = 1.2
RETRY_MAX_WAIT = 8.0
RETRY_AFTER_CAP = 30.0

# 测试隔离开关：PR_GEO_OFFLINE=1 时禁止任何真实出网（防止"离线套件"里混进真实请求，
# 既拖慢测试也消耗真实 IP 信誉——v1.7 前测试里有活体百度检索即此因）
OFFLINE = _env_on("PR_GEO_OFFLINE")
NO_SLEEP = _env_on("PR_GEO_NO_SLEEP")


def _sleep(seconds):
    if not NO_SLEEP and seconds > 0:
        time.sleep(seconds)


def assert_online_allowed():
    if OFFLINE:
        raise RuntimeError("PR_GEO_OFFLINE=1：测试/离线模式下禁止真实网络请求")


def xml_safe(s):
    """过滤 XML 非法控制字符 + 零宽字符规范化。所有进 Word 的文本必须过这一层。"""
    if not isinstance(s, str):
        s = str(s)
    s = CTRL_RE.sub("", s)
    return s.replace("\u200b", "").replace("\ufeff", "").replace("\u00a0", " ")


def ua(mobile=False):
    return random.choice(UA_POOL_MOBILE if mobile else UA_POOL_DESKTOP)


def _retry_after_seconds(err):
    """Retry-After → 等待秒（支持秒数与 HTTP-date 两种写法，上限 RETRY_AFTER_CAP）；无/异常返回 None。"""
    raw = ""
    try:
        raw = (err.headers.get("Retry-After") or "") if getattr(err, "headers", None) else ""
    except Exception:
        return None
    raw = (raw or "").strip()
    if not raw:
        return None
    if raw.isdigit():
        return min(float(raw), RETRY_AFTER_CAP)
    try:
        from email.utils import parsedate_to_datetime
        delta = (parsedate_to_datetime(raw) - datetime.now(parsedate_to_datetime(raw).tzinfo)).total_seconds()
        return min(max(delta, 0.0), RETRY_AFTER_CAP)
    except Exception:
        return None


def _is_transient(exc):
    """是否值得重发本次请求（详见 TRANSIENT_HTTP 注释）。"""
    if isinstance(exc, (socket.timeout, TimeoutError, ConnectionResetError, BrokenPipeError)):
        return True
    if isinstance(exc, ssl.SSLCertVerificationError):
        return False  # 证书问题是确定性的，重发只浪费时间
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in TRANSIENT_HTTP
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        if isinstance(reason, ssl.SSLCertVerificationError):
            return False
        return isinstance(reason, (socket.timeout, TimeoutError, OSError))
    return False


def _decode_body(raw, content_type=""):
    """字节 → 文本：charset 优先，其次 utf-8/gbk 回退，最后 replace 兜底。
    v1.8 修正两处：
    - 旧链尾的 latin-1 对任意字节都能 strict 成功，等于让未声明编码的 GBK 页面
      以乱码"解析成功"并写进报告——现移出严格链，兜底改 utf-8 replace；
    - gb2312 是 gbk 子集且排在其后，永远不会命中——现按 gbk→gb18030 归一处理。"""
    m = re.search(r"charset=([\w.-]+)", content_type or "", re.I)
    declared = (m.group(1).strip().strip('"\'') if m else "").lower()
    if declared in ("gb2312", "gb_2312", "gb-2312"):
        declared = "gbk"
    cands = []
    for enc in (declared, "utf-8", "gbk", "gb18030"):
        if enc and enc not in cands:
            cands.append(enc)
    for enc in cands:
        try:
            return raw.decode(enc, "strict")
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def _decompress(raw, content_encoding, content_type=""):
    enc = (content_encoding or "").lower().strip()
    if enc == "gzip" or (not enc and raw[:2] == b"\x1f\x8b"):
        # 部分站点声明 identity/不声明却仍发 gzip 体
        try:
            return gzip.decompress(raw)
        except Exception:
            return raw
    if enc == "deflate":
        for wbits in (-zlib.MAX_WBITS, zlib.MAX_WBITS):
            # HTTP 的 deflate 实践上既有 raw 也有 zlib 包装，两种都试（旧实现只认 raw）
            try:
                return zlib.decompress(raw, wbits)
            except zlib.error:
                continue
    return raw


def http_get(url, headers=None, timeout=25, mobile=False, max_attempts=None, verify=None):
    """GET → (text, final_url)。gzip/deflate 解压 + 编码探测 + 瞬态失败有界退避重试。

    v1.8：TLS 默认真实校验（证书失败报 error 而非静默放行，见 INSECURE_TLS）；
    超时/连接抖动/429/5xx 最多重试 max_attempts 次（指数退避 + 抖动，尊重 Retry-After）；
    PR_GEO_OFFLINE=1 时直接抛错（测试零网络）。
    """
    assert_online_allowed()
    h = {"User-Agent": ua(mobile), "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
         "Accept": "text/html,application/xhtml+xml,application/json,*/*",
         "Accept-Encoding": "gzip, deflate"}
    if headers:
        h.update(headers)
    ctx = CTX if verify is None else build_context(verify=verify)
    attempts = max(1, int(RETRY_ATTEMPTS if max_attempts is None else max_attempts))
    err = None
    for i in range(attempts):
        req = urllib.request.Request(url, headers=dict(h))
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                raw = _decompress(r.read(), r.headers.get("Content-Encoding"),
                                  r.headers.get("Content-Type", ""))
                return _decode_body(raw, r.headers.get("Content-Type", "")), r.geturl()
        except Exception as e:
            err = e
            if isinstance(e, urllib.error.HTTPError) and e.code in (403, 404, 410):
                break  # 明确的"取不到"，不重发
            if i + 1 < attempts and _is_transient(e):
                wait = _retry_after_seconds(e)
                if wait is None:
                    wait = min(RETRY_BASE_WAIT * (2 ** i), RETRY_MAX_WAIT) + random.uniform(0, 0.5)
                _sleep(wait)
                continue
            break
    if isinstance(err, (socket.timeout, TimeoutError)) or "timeout" in str(err).lower():
        raise TimeoutError(f"请求超时（{timeout}秒）: {url[:100]}") from err
    if isinstance(err, ssl.SSLCertVerificationError):
        raise RuntimeError(
            f"站点证书校验未通过（{url[:80]}）：{err}. 本渠道会被标为 error 而非『未收录』，"
            f"结论不受影响；确认可信任该站点时设 PR_GEO_INSECURE_TLS=1 放行。") from err
    raise err


def strip_tags(html):
    import html as hh
    if not html:
        return ""
    return hh.unescape(re.sub(r"<[^>]+>", "", html)).strip()


def clean_space(s):
    return re.sub(r"\s+", " ", s or "").strip()


def domain_of(url):
    """提取 URL 主域名（去 www/m/mobile 等常见前缀）。"""
    try:
        host = urllib.parse.urlparse(url if "://" in url else "http://" + url).hostname or ""
    except Exception:
        return ""
    host = host.lower()
    for prefix in ("www.", "m.", "mobile."):
        if host.startswith(prefix):
            host = host[len(prefix):]
            break
    return host


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def today_str():
    return datetime.now().strftime("%Y-%m-%d")


def read_json(path, default=None):
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default
    return default


def write_json(path, data):
    """原子写：先写同目录临时文件再 os.replace。

    直接 `open(path, "w")` 会先截断原文件——进程在 json.dump 中途被杀（Ctrl+C 停
    watch/调度循环、机器休眠）就留下半个 JSON，下次 read_json 静默返回 default，
    用户定制名单/定时任务/熔断状态整份归零。"""
    d = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(d, exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def polite_sleep(a=1.0, b=2.5):
    """渠道间礼貌休眠，降低触发反爬概率。"""
    _sleep(random.uniform(a, b))


def title_similarity(a, b):
    """标题 2-gram 相似度（0~1），用于转载变体检测。v1.7 起字符级 + 词级 n-gram 混合。

    口径：max(Jaccard*0.4 + 包含度*0.6, 包含度*0.8)。第二项是"包含度地板"——
    转载稿常只加个前缀（如《XX公司》A股涨停！+ 原标题），此时 Jaccard 被长度稀释到
    0.3 以下、包含度接近 1；地板项保证这类改写仍能被 0.60 强命中线接住。
    判定阈值（0.60 命中 / 0.35 疑似）在 media_searcher._classify 等处，调这里等于调全局。"""
    if not a or not b:
        return 0.0
    a, b = clean_space(a), clean_space(b)
    if a == b:
        return 1.0
    # 中文使用字符级 n-gram，英文使用词级 n-gram
    def _get_ngrams(text):
        ngrams = set()
        # 字符级 2-gram
        for i in range(len(text) - 1):
            ngrams.add(text[i:i + 2])
        # 词级 2-gram（对中文分词）
        words = re.findall(r'[\u4e00-\u9fa5]+|[a-zA-Z0-9]+', text)
        for i in range(len(words) - 1):
            ngrams.add(words[i] + words[i + 1])
        return ngrams
    ga = _get_ngrams(a)
    gb = _get_ngrams(b)
    if not ga or not gb:
        return 0.0
    # 使用 Jaccard 系数与包含度的加权平均
    intersection = len(ga & gb)
    jaccard = intersection / len(ga | gb) if ga | gb else 0.0
    containment = intersection / min(len(ga), len(gb)) if min(len(ga), len(gb)) else 0.0
    return round(max(jaccard * 0.4 + containment * 0.6, containment * 0.8), 3)


def extract_numbers(text):
    """提取文本中的关键数字（百分比/倍数/金额/整数），用于命中判定比对。"""
    if not text:
        return set()
    nums = set()
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:%|％)", text):
        nums.add(m.group(1))
    for m in re.finditer(r"(\d+\.\d+)", text):
        nums.add(m.group(1))
    for m in re.finditer(r"(?<!\d)(\d{2,6})(?!\d)", text):
        nums.add(m.group(1))
    return nums
