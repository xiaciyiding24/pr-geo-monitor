# -*- coding: utf-8 -*-
"""Word 样式库：中文字体 / 表格 / 图片 / 超链接 / TOC / 页码 全套防错写法。

防错要点（全部为项目已验证方案）：
- 中文必须写 rFonts 的 w:eastAsia（get_or_add 保证节点存在，不报 AttributeError）
- 表格只用内置 "Table Grid" + 手工底色（不依赖模板主题样式）
- 图片只给 width（高度按比例），缺图降级灰字提示不中断
- 所有进 XML 文本过 xml_safe() 控制字符清洗
- 超链接直接调 part.relate_to：python-docx 的 get_or_add_ext_rel 已按
  (reltype, target) 在本文档内去重，relationship 不会膨胀
"""
import os

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.opc.constants import RELATIONSHIP_TYPE as RT

from common import xml_safe

BLUE = RGBColor(0x1F, 0x4E, 0x79)
GRAY = RGBColor(0x80, 0x80, 0x80)
RED = RGBColor(0xC0, 0x39, 0x2B)
LINK_BLUE = "0563C1"


# ---------------- 字体 ----------------
def set_run_font(run, cn="宋体", en="Times New Roman", size=12, bold=False,
                 italic=False, color=None):
    run.font.name = en
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    if color is not None:
        run.font.color.rgb = color
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.get_or_add_rFonts()
    rFonts.set(qn("w:eastAsia"), cn)


def setup_styles(doc):
    """style 级一次性设置（大文档提速 + 全文兜底）。幂等。"""
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    normal.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "宋体")
    for level, (size, cn_font) in {1: (16, "黑体"), 2: (14, "黑体"), 3: (13, "黑体")}.items():
        hs = doc.styles[f"Heading {level}"]
        hs.font.name = "Times New Roman"
        hs.font.size = Pt(size)
        hs.font.bold = True
        hs.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), cn_font)
        hs.font.color.rgb = BLUE


# ---------------- 段落 ----------------
def add_para(doc, text, size=12, bold=False, cn="宋体", color=None, align=None,
             indent=True, space_after=6, line_spacing=1.4):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_after = Pt(space_after)
    pf.line_spacing = line_spacing
    if indent:
        pf.first_line_indent = Pt(size * 2)
    if align is not None:
        pf.alignment = align
    run = p.add_run(xml_safe(text))
    set_run_font(run, cn=cn, size=size, bold=bold, color=color)
    return p


def add_bullets(doc, lines, size=11):
    for line in lines:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.line_spacing = 1.3
        run = p.add_run(xml_safe(line))
        set_run_font(run, size=size)
    return doc


def add_heading(doc, text, level=1, page_break=False):
    h = doc.add_heading("", level=level)
    if page_break:
        h.paragraph_format.page_break_before = True
    h.paragraph_format.space_before = Pt(16 if level == 1 else 10)
    h.paragraph_format.space_after = Pt(8 if level == 1 else 6)
    run = h.add_run(xml_safe(text))
    set_run_font(run, cn="黑体", size={1: 16, 2: 14, 3: 12.5}.get(level, 12), bold=True, color=BLUE)
    return h


# ---------------- 表格 ----------------
def _shade(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def _cell_text(cell, text, size=9.5, bold=False, center=True, cn="宋体", color=None):
    cell.text = ""
    p = cell.paragraphs[0]
    if center:
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    else:
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.line_spacing = 1.15
    run = p.add_run(xml_safe(text))
    set_run_font(run, cn=cn, size=size, bold=bold, color=color)
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def _repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    tblHeader = OxmlElement("w:tblHeader")
    tblHeader.set(qn("w:val"), "true")
    trPr.append(tblHeader)


def _no_split(row):
    trPr = row._tr.get_or_add_trPr()
    cant = OxmlElement("w:cantSplit")
    trPr.append(cant)


def add_table(doc, headers, rows, col_widths=None, header_fill="1F4E79",
              zebra=True, size=9.5, link_cols=None):
    """表格：Table Grid + 表头底色白字 + 斑马纹 + 跨页重复表头 + 行不拆分。

    link_cols: 哪几列（索引）的文本其实是 URL，渲染为超链接（同单元格需传 (text,url) 元组时用 hyperlink_cell）。
    """
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for j, htext in enumerate(headers):
        c = t.cell(0, j)
        _cell_text(c, htext, size=size, bold=True, cn="黑体", color=RGBColor(255, 255, 255))
        _shade(c, header_fill)
    _repeat_header(t.rows[0])
    for i, row in enumerate(rows):
        tr = t.add_row()
        _no_split(tr)
        for j, val in enumerate(row):
            c = tr.cells[j]
            _cell_text(c, val, size=size, center=(j != len(row) - 1))
            if zebra and i % 2 == 1:
                _shade(c, "F4F6FA")
    if col_widths:
        for j, w in enumerate(col_widths):
            for r in t.rows:
                if j < len(r.cells):
                    r.cells[j].width = Cm(w)
    return t


def hyperlink_cell(cell, text, url, size=9.5):
    """单元格内放超链接。"""
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_hyperlink(p, text, url, size=size)


# ---------------- 超链接 ----------------
def add_hyperlink(paragraph, text, url, size=None):
    """段落内超链接。

    v1.8：去掉进程级 LINK_CACHE。旧缓存只按 URL 建键、把 r_id 跨文档复用，而
    rId 是"本文档 part 内"的编号：同一进程里生成第二份 Word 时，第一份的 rId
    在第二份的 rels 里不存在或指向别处 → 链接点不开或跳错文章（批量监控每目标
    一份报告，正好命中）。python-docx 的 relate_to 已在单个 part 内去重。"""
    text, url = xml_safe(text), xml_safe(url)
    r_id = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
    hl = OxmlElement("w:hyperlink")
    hl.set(qn("r:id"), r_id)
    r = OxmlElement("w:r")
    rPr = OxmlElement("w:rPr")
    rFonts = OxmlElement("w:rFonts")
    rFonts.set(qn("w:ascii"), "Calibri")
    rFonts.set(qn("w:eastAsia"), "宋体")
    rPr.append(rFonts)
    if size:
        sz = OxmlElement("w:sz")
        sz.set(qn("w:val"), str(int(size * 2)))
        rPr.append(sz)
    c = OxmlElement("w:color")
    c.set(qn("w:val"), LINK_BLUE)
    rPr.append(c)
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    rPr.append(u)
    r.append(rPr)
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    hl.append(r)
    paragraph._p.append(hl)
    return hl


# ---------------- 图片 ----------------
def add_figure(doc, path, caption=None, width_cm=15.0):
    """居中插图 + 题注。缺图降级为灰字提示，绝不中断。"""
    if not path or not os.path.exists(str(path)):
        if caption:
            add_para(doc, f"［图表缺失：{os.path.basename(str(path))}］", size=9, color=GRAY,
                     align=WD_ALIGN_PARAGRAPH.CENTER, indent=False)
        return None
    try:
        p = doc.add_paragraph()
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        run = p.add_run()
        run.add_picture(str(path), width=Cm(width_cm))
        if caption:
            add_caption(doc, caption)
        return p
    except Exception as e:
        add_para(doc, f"［图表插入失败：{e}］", size=9, color=GRAY,
                 align=WD_ALIGN_PARAGRAPH.CENTER, indent=False)
        return None


def add_caption(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(8)
    run = p.add_run(xml_safe(text))
    set_run_font(run, cn="黑体", size=9.5, bold=True, color=GRAY)
    return p


# ---------------- TOC / 页码 / 页面 ----------------
def add_toc(doc, levels="1-2"):
    """TOC 域（Word 打开后 Ctrl+A → F9 更新，或首次打开提示更新时点『是』）。"""
    p = doc.add_paragraph()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f'TOC \\o "{levels}" \\h \\z \\u'
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    placeholder = OxmlElement("w:r")
    placeholder.text = "（目录将在 Word 打开后更新：Ctrl+A → F9）"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r = p.add_run()
    r._r.append(fld_begin)
    r._r.append(instr)
    r._r.append(fld_sep)
    r2 = p.add_run()
    r2._r.append(placeholder)
    r3 = p.add_run()
    r3._r.append(fld_end)
    return p


def add_page_number_footer(doc):
    """页脚居中页码域。"""
    for section in doc.sections:
        p = section.footer.paragraphs[0] if section.footer.paragraphs else section.footer.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run()
        f1 = OxmlElement("w:fldChar")
        f1.set(qn("w:fldCharType"), "begin")
        it = OxmlElement("w:instrText")
        it.set(qn("xml:space"), "preserve")
        it.text = "PAGE"
        f2 = OxmlElement("w:fldChar")
        f2.set(qn("w:fldCharType"), "end")
        run._r.append(f1)
        run._r.append(it)
        run._r.append(f2)
        set_run_font(run, size=9, color=GRAY)


def setup_page(doc):
    """A4 纵向 + 2cm 页边距。"""
    for section in doc.sections:
        section.page_width = Cm(21.0)
        section.page_height = Cm(29.7)
        section.left_margin = Cm(2.0)
        section.right_margin = Cm(2.0)
        section.top_margin = Cm(2.2)
        section.bottom_margin = Cm(2.0)


def new_doc():
    doc = Document()
    setup_page(doc)
    setup_styles(doc)
    add_page_number_footer(doc)
    return doc
