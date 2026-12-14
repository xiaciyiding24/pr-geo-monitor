# -*- coding: utf-8 -*-
"""指纹提取：从正文提取 key_facts（可验证数字事实）与 fingerprints（独特指纹句），
并生成联网探测问题 probe_q 与纯知识对照题 knowledge_probe。

方法学来自 llm_crawl_survey（2026-08-20 实战验证）：
- 指纹句 = 长度适中、含独特实体/数字、与品牌强相关的句子，用于向 AI 提问验证
- key_facts = 含数字的短事实，命中判定必须比对数字（防同源通稿数据幻觉）
"""
import re

from common import clean_space  # noqa: F401  (复用清洗)


def _sentences(text):
    text = re.sub(r"\s+", "", text or "")
    parts = re.split(r"[。！？!?；;\n]+", text)
    return [p for p in parts if 18 <= len(p) <= 120]


def extract_key_facts(content, topn=6):
    """提取含数字的关键事实句（优先含 %/亿元/万元/亿/万/倍 的句子）。"""
    sents = _sentences(content)
    scored = []
    for s in sents:
        score = 0
        if re.search(r"\d+(?:\.\d+)?\s*[%％]", s):
            score += 3
        if re.search(r"\d+(?:\.\d+)?\s*(?:亿元|万元|亿|万|倍|年|户|只|家|人)", s):
            score += 2
        if re.search(r"截至|同比|环比|累计|成立以来|近三年|规模|净值增长|评级", s):
            score += 2
        if score > 0:
            scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    out, seen = [], set()
    for _, s in scored:
        if s not in seen:
            seen.add(s)
            out.append(s)
        if len(out) >= topn:
            break
    return out


def extract_fingerprints(content, keywords=None, topn=5):
    """提取独特指纹句：长度适中 + 含关键词/数字/专业词 + 去常见套话。"""
    BOILERPLATE = ("免责声明", "风险提示", "点击阅读", "扫码关注", "转发朋友圈", "仅供参考",
                   "不构成投资建议", "过往业绩不代表", "市场有风险", "投资须谨慎",
                   "编辑：", "来源：", "转载请注明", "实习编辑")
    sents = _sentences(content)
    kw = keywords or []
    scored = []
    for s in sents:
        if any(b in s for b in BOILERPLATE):
            continue
        score = 1
        if any(k in s for k in kw):
            score += 3
        if re.search(r"\d", s):
            score += 2
        if re.search(r"策略|框架|理念|方法|体系|架构|原则|路径|逻辑", s):
            score += 1
        if re.search(r"[“”\"‘’]", s):
            score -= 1  # 引用句独特性略降
        scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    out, seen = [], set()
    for _, s in scored:
        if s not in seen:
            seen.add(s)
            out.append(s)
        if len(out) >= topn:
            break
    return out


def build_probe_q(target):
    """联网探测问题：给出可验证锚点（日期/媒体/标题/主题），要求回答标题+关键数字。"""
    title = target.get("title") or "（标题未知）"
    media = target.get("media") or ""
    date = target.get("date") or ""
    topic = target.get("keywords") or []
    q = "请联网搜索："
    if date:
        q += f"{date}"
    if media:
        q += f"《{media}》"
    q += f"刊登/发布了一篇标题为“{title}”的文章"
    if topic:
        q += f"（主题涉及{'、'.join(topic[:3])}）"
    q += "。请回答：1) 这篇文章确实存在吗？发布媒体和日期是什么？"
    facts = target.get("key_facts") or []
    if len(facts) >= 1:
        q += " 2) 文中提到的关键数据，如：" + facts[0][:60] + "…，数字是多少？"
    if len(facts) >= 2:
        q += " 3) 另一关键数据：" + facts[1][:60] + "…，数字是多少？"
    q += " 请逐条回答，检索不到请直接说明。"
    return q


def build_knowledge_probe(target):
    """纯知识对照题：不联网凭训练语料回答——用于区分『训练语料收录』vs『联网检索可达』。"""
    title = target.get("title") or ""
    facts = target.get("key_facts") or []
    q = "不要联网搜索，直接凭你已有的知识回答："
    if title:
        q += f"你是否知道一篇题为“{title}”的文章？"
    if facts:
        q += "其中提到的关键数据（如" + facts[0][:50] + "…）分别是多少？"
    q += "如果完全不知道，请直接回答『不知道』，不要编造。"
    return q


def enrich(target):
    """就地补充 key_facts/fingerprints/probe_q/knowledge_probe。"""
    content = target.get("content") or ""
    target["key_facts"] = extract_key_facts(content)
    target["fingerprints"] = extract_fingerprints(content, target.get("keywords"))
    target["probe_q"] = build_probe_q(target)
    target["knowledge_probe"] = build_knowledge_probe(target)
    return target
