# Word 报告防错规范（零字体/零图表报错）

本 skill 的报告质量红线：**打开不弹任何错误、无乱码、无缺字、无表格炸版**。实现全部在 `scripts/doc_style.py`。

## 字体（最常见报错源）

1. **中文必须写 `w:eastAsia`**：`run.font.name` 只写西文字体，中文字体必须额外：
   ```python
   rPr = run._element.get_or_add_rPr()      # get_or_add 防节点不存在
   rFonts = rPr.get_or_add_rFonts()
   rFonts.set(qn("w:eastAsia"), "宋体")       # 关键一行
   ```
2. style 级兜底：`setup_styles()` 对 Normal/Heading 1-3 一次性设置（宋体/黑体 + Times New Roman）
3. 只用 Windows 必装字体：宋体、黑体、微软雅黑、Times New Roman、Calibri——禁用小众字体
4. 打开报「字体不存在」的根因 = 用了 eastAsia 没写或写了不存在的中文名（如「思源黑体」）

## 表格

- 样式只用内置 **`Table Grid`**（所有环境必有）+ 手工底色 `w:shd`，**禁用** `Light Grid Accent 1` 等主题样式（依赖模板主题，个别环境缺样式报错）
- 表头跨页重复：`w:tblHeader`；行不拆分：`w:cantSplit`
- 列宽每行每列显式设置（cm），表头深蓝底白字，斑马纹 F4F6FA

## 图片与图表

- 插图只给 `width=Cm(14.5~15.5)`（A4 版心内），高度自动按比例
- **缺图降级**：`add_figure` 文件不存在→灰字提示，**绝不中断**
- matplotlib：`Agg` 后端 + 本机字体自动探测（YaHei→SimHei→SimSun→DejaVu）+ `axes.unicode_minus=False`（负号方块修复）；`dpi=200, bbox_inches='tight', facecolor='white'`
- matplotlib 缺失时 `charts.generate_all` 返回 {}，报告自动降级纯表格

## XML 与超链接

- **所有进 XML 的文本必须过 `xml_safe()`**（`common.py`）：过滤 `\x00-\x08\x0b\x0c\x0e-\x1f\x7f` 控制字符 + 零宽字符——否则 doc.save() 直接抛 lxml invalid character
- 超链接：一律用 `paragraph.part.relate_to(url, HYPERLINK, is_external=True)` 取 rId——python-docx 在**同一 part 内**按 target 自动去重，无需自建缓存。**禁止进程级 URL→rId 缓存**：rId 是 part 作用域的编号，跨文档复用会让第二份报告的链接指向不存在的 relationship（v1.8 删掉了旧的 `LINK_CACHE`，原因即此）
- TOC 与页码用域代码（打开后 Ctrl+A → F9 更新）

## 已知历史坑（本 skill 已全部规避）

| 坑 | 规避方式 |
|---|---|
| PDF 复制正文带 `\x0c` 导致保存报错 | xml_safe 统一过滤 |
| 图片路径含不存在文件抛异常 | add_figure 存在性检查+降级 |
| matplotlib 找不到 SimHei 告警+方块 | 字体探测链 |
| 大量重复超链接拖慢保存 | `part.relate_to` 在同 part 内按 target 去重（勿自建跨文档缓存） |
| 主题表格样式缺失报错 | 只用 Table Grid |

## 新增板块时 checklist

1. 文本 → `xml_safe()`；2. run → `set_run_font()`；3. 表 → `add_table()`；4. 图 → `add_figure()`；5. 链接 → `add_hyperlink()`。永远不要直接操作裸 oxml。
