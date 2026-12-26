# -*- coding: utf-8 -*-
"""从 26 页答辩 PPT 的逐页演讲备注（notes）提取讲稿，生成 Markdown 与 DOCX。
用法：python slides/build_speech_26.py
"""
import os
from pptx import Presentation
from docx import Document
from docx.shared import Cm, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

BASE = os.path.dirname(os.path.abspath(__file__))
PPTX = os.path.join(BASE, "三国人物关系矩阵分析_答辩PPT_26页.pptx")
OUT_MD = os.path.join(BASE, "答辩讲稿_26页版.md")
OUT_DOCX = os.path.join(BASE, "答辩讲稿_26页版.docx")

THEMES = [
    "封面 · 题目与报告人",
    "第 1 部分 · 研究背景与问题",
    "研究背景",
    "研究缺口",
    "研究问题",
    "研究设计",
    "第 2 部分 · 三种并列的排序指标",
    "数据与共现矩阵",
    "并列排序指标 ① · 度中心性",
    "并列排序指标 ② · 特征向量中心性",
    "并列排序指标 ③ · PageRank",
    "并列比较 · 五人物子矩阵 W5",
    "全量结果 · 50 人",
    "第 3 部分 · 种子模式的三阵营实验",
    "分组实验：种子模式",
    "种子模式：六人算例",
    "种子模式：总体结果 74.0%",
    "种子模式：13 个误判",
    "补充 · 无标签谱聚类 76.0%",
    "补充 · 谱聚类的局限",
    "第 4 部分 · 界面调参的多次运行测试",
    "调参操作",
    "多组测试 · 排序指标",
    "多组测试 · 分段与模式",
    "第 5 部分 · 排序与分组的结论边界",
    "结论 · 排序与分组的边界",
]

prs = Presentation(PPTX)
notes = []
for i, s in enumerate(prs.slides):
    t = s.notes_slide.notes_text_frame.text.strip() if s.has_notes_slide else ""
    notes.append(t)
    assert t, "slide %d has no notes" % (i + 1)

total = sum(len(x) for x in notes)

# ---------------- Markdown ----------------
md = []
md.append("# 答辩讲稿（26 页版）")
md.append("")
md.append("> 对应 `三国人物关系矩阵分析_答辩PPT_26页.pptx` 的逐页演讲备注，由 `build_speech_26.py` 自动提取。")
md.append("> 全文 %d 字（按 200 字/分钟约 %.1f 分钟，不含指图与停顿）。" % (total, total / 200))
md.append("")
for i, t in enumerate(notes):
    theme = THEMES[i] if i < len(THEMES) else "第 %d 页" % (i + 1)
    md.append("## 第 %d 页　%s" % (i + 1, theme))
    md.append("")
    md.append(t)
    md.append("")
open(OUT_MD, "w", encoding="utf-8").write("\n".join(md).rstrip() + "\n")

# ---------------- DOCX ----------------
doc = Document()
sec = doc.sections[0]
sec.page_width = Cm(21.0); sec.page_height = Cm(29.7)
sec.top_margin = Cm(2.2); sec.bottom_margin = Cm(2.2)
sec.left_margin = Cm(2.4); sec.right_margin = Cm(2.4)
st = doc.styles["Normal"]
st.font.name = "Times New Roman"; st.font.size = Pt(12)
st.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
st.paragraph_format.line_spacing = 1.3
st.paragraph_format.space_after = Pt(0)


def run_font(r, size=12, bold=False, cn="宋体", color=None):
    r.font.name = "Times New Roman"; r.font.size = Pt(size); r.bold = bold
    r._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), cn)
    if color:
        from docx.shared import RGBColor
        r.font.color.rgb = RGBColor.from_string(color)


p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(4)
run_font(p.add_run("答辩讲稿（26 页版）"), 18, True, "黑体")

p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(2)
run_font(p.add_run("对应《三国人物关系矩阵分析_答辩PPT_26页.pptx》的逐页演讲备注"), 10.5, False, "宋体", "555555")

p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(2)
run_font(p.add_run("赵禹昂　余昊橙　·　2026 年 12 月"), 10.5, False, "宋体", "555555")

p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(12)
run_font(p.add_run("全文 %d 字 ≈ %.1f 分钟（200 字/分钟）；按 8 分钟要求需压缩或跳过部分补充页"
                   % (total, total / 200)), 10, False, "宋体", "8a6a4a")

for i, t in enumerate(notes):
    theme = THEMES[i] if i < len(THEMES) else "第 %d 页" % (i + 1)
    h = doc.add_paragraph()
    h.paragraph_format.space_before = Pt(9)
    h.paragraph_format.space_after = Pt(3)
    h.paragraph_format.keep_with_next = True
    h.paragraph_format.line_spacing = 1.2
    run_font(h.add_run("第 %d 页　%s" % (i + 1, theme)), 12.5, True, "黑体", "9E3226")
    b = doc.add_paragraph()
    b.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    b.paragraph_format.first_line_indent = Pt(24)
    b.paragraph_format.line_spacing = 1.3
    b.paragraph_format.space_after = Pt(3)
    run_font(b.add_run(t), 12, False, "宋体")

# 页脚页码
from docx.oxml import OxmlElement
footer = sec.footer
fp = footer.paragraphs[0]; fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = fp.add_run("第 "); run_font(r, 9, False, "宋体")
f1 = OxmlElement("w:fldChar"); f1.set(qn("w:fldCharType"), "begin")
it = OxmlElement("w:instrText"); it.text = "PAGE"
f2 = OxmlElement("w:fldChar"); f2.set(qn("w:fldCharType"), "end")
r2 = fp.add_run(); r2._r.append(f1); r2._r.append(it); r2._r.append(f2)
run_font(r2, 9, False, "宋体")
run_font(fp.add_run(" 页"), 9, False, "宋体")

doc.save(OUT_DOCX)
print("notes:", len(notes), "chars:", total, "≈ %.1f min" % (total / 200))
print("saved", OUT_MD, os.path.getsize(OUT_MD))
print("saved", OUT_DOCX, os.path.getsize(OUT_DOCX))
