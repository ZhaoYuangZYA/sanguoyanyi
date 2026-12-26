# -*- coding: utf-8 -*-
"""生成最终方案（三种中心性 + 种子归类 + 多窗口）论文 DOCX。
基准：2026-12-22 交付包（50 人全部蜀/魏/吴：蜀 18、魏 19、吴 13；
PageRank 按无向图平稳分布 pi=d/vol；多窗口 + 种子归类）。"""
import os
import re

from docx import Document
from docx.shared import Cm, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement, parse_xml
from lxml import etree as _etree

# LaTeX → Word 原生公式（OMML）：latex2mathml 出 MathML，再用 Office 自带的 MML2OMML.XSL 转 OMML
try:
    from latex2mathml.converter import convert as _latex_to_mathml
except ImportError:  # 只在需要生成论文时用到
    _latex_to_mathml = None

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "paper", "三国人物关系矩阵分析_论文_种子归类版_50人三阵营.docx")
FIG1 = os.path.join(BASE, "paper", "figures", "fig1_ranks.png")
FIG2 = os.path.join(BASE, "paper", "figures", "fig2_windows.png")

doc = Document()
sec = doc.sections[0]
sec.page_width = Cm(21.0)
sec.page_height = Cm(29.7)
sec.top_margin = Cm(2.3)
sec.bottom_margin = Cm(2.2)
sec.left_margin = Cm(2.4)
sec.right_margin = Cm(2.4)

st = doc.styles["Normal"]
st.font.name = "Times New Roman"
st.font.size = Pt(12)
st.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
st.paragraph_format.line_spacing = 1.3
st.paragraph_format.space_after = Pt(0)
st.paragraph_format.space_before = Pt(0)


def set_run(run, size=12, bold=False, italic=False, cn="宋体", en="Times New Roman"):
    run.font.name = en
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), cn)


_MATH_SPLIT = re.compile(r"\$([^$]+)\$")


def _add_rich_runs(p, text, size=12, bold=False, cn="宋体"):
    """把 text 按 $...$ 切分：普通文字用 run，$...$ 里的 LaTeX 用行内 Word 公式（OMML）。"""
    pos = 0
    for m in _MATH_SPLIT.finditer(text):
        if m.start() > pos:
            r = p.add_run(text[pos:m.start()])
            set_run(r, size=size, bold=bold, cn=cn)
        p._p.append(latex_to_omml(m.group(1), display=False))
        pos = m.end()
    if pos < len(text):
        r = p.add_run(text[pos:])
        set_run(r, size=size, bold=bold, cn=cn)


def para(text, size=12, bold=False, indent=True, align=WD_ALIGN_PARAGRAPH.JUSTIFY,
         before=0, after=2, line=1.3, cn="宋体"):
    p = doc.add_paragraph()
    p.alignment = align
    pf = p.paragraph_format
    pf.line_spacing = line
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.first_line_indent = Pt(size * 2) if indent else Pt(0)
    _add_rich_runs(p, text, size=size, bold=bold, cn=cn)
    return p


def heading(text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(11)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.line_spacing = 1.2
    r = p.add_run(text)
    set_run(r, size=14.5, bold=True, cn="黑体")
    return p


def subheading(text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.line_spacing = 1.2
    r = p.add_run(text)
    set_run(r, size=12.5, bold=True, cn="黑体")
    return p


_M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_MML2OMML_PATHS = [
    os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                 "Microsoft Office", "root", "Office16", "MML2OMML.XSL"),
    os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 "Microsoft Office", "root", "Office16", "MML2OMML.XSL"),
]
_XSLT_CACHE = {}


def _mml2omml_xslt():
    if "t" not in _XSLT_CACHE:
        xslt = None
        for p in _MML2OMML_PATHS:
            if os.path.isfile(p):
                xslt = _etree.XSLT(_etree.parse(p))
                break
        if xslt is None:
            raise RuntimeError("找不到 MML2OMML.XSL：生成论文公式需要本机安装 Microsoft Office（Word）")
        _XSLT_CACHE["t"] = xslt
    return _XSLT_CACHE["t"]


def latex_to_omml(tex, display=True):
    """把一条 LaTeX 公式转成 Word 原生公式元素（m:oMath）。"""
    if _latex_to_mathml is None:
        raise RuntimeError("缺少 latex2mathml：请先执行 pip install latex2mathml")
    # MathML 的 <mspace>（LaTeX 的 \quad/\qquad）在 MML2OMML 里会被丢掉，
    # 先换成不断行空格（\ ），转成 OMML 后仍保留间距。
    tex = tex.replace(r"\qquad", r"\ \ \ \ \ ").replace(r"\quad", r"\ \ ")
    mathml = _latex_to_mathml(tex, display="block" if display else "inline")
    om = _mml2omml_xslt()(_etree.fromstring(mathml.encode("utf-8"))).getroot()
    # display 模式下把求和等大型运算符的上下限放到符号正上/正下方
    for nary in om.iter("{%s}nary" % _M_NS):
        lim = nary.find("{%s}naryPr/{%s}limLoc" % (_M_NS, _M_NS))
        if lim is not None:
            lim.set("{%s}val" % _M_NS, "undOvr")
    return parse_xml(_etree.tostring(om))


def formula(latex, size=11.5):
    """显示公式：参数直接写 LaTeX 源码（如 r"\\frac{a}{b}"），排成 Word 原生公式并居中。"""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.15
    p._p.append(latex_to_omml(latex, display=True))
    return p


def set_three_line_table(table):
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "bottom"):
        el = OxmlElement("w:" + edge)
        el.set(qn("w:val"), "single"); el.set(qn("w:sz"), "10")
        el.set(qn("w:space"), "0"); el.set(qn("w:color"), "000000")
        borders.append(el)
    for edge in ("left", "right", "insideH", "insideV"):
        el = OxmlElement("w:" + edge)
        el.set(qn("w:val"), "nil")
        borders.append(el)
    tblPr.append(borders)
    for cell in table.rows[0].cells:
        tcPr = cell._tc.get_or_add_tcPr()
        tcBorders = OxmlElement("w:tcBorders")
        b = OxmlElement("w:bottom")
        b.set(qn("w:val"), "single"); b.set(qn("w:sz"), "6")
        b.set(qn("w:space"), "0"); b.set(qn("w:color"), "000000")
        tcBorders.append(b)
        tcPr.append(tcBorders)


def add_table(headers, rows, caption, font=9.5, widths=None):
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_before = Pt(5)
    cap.paragraph_format.space_after = Pt(2)
    cap.paragraph_format.keep_with_next = True
    cr = cap.add_run(caption)
    set_run(cr, size=9.5, bold=True, cn="黑体")
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    hdr = table.rows[0].cells
    for j, h in enumerate(headers):
        hdr[j].text = ""
        p = hdr[j].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.05
        r = p.add_run(h)
        set_run(r, size=font, bold=True, cn="黑体")
    for row in rows:
        cells = table.add_row().cells
        for j, v in enumerate(row):
            cells[j].text = ""
            p = cells[j].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.05
            r = p.add_run(str(v))
            set_run(r, size=font, cn="宋体")
    set_three_line_table(table)
    if widths:
        table.autofit = False
        table.allow_autofit = False
        tblPr = table._tbl.tblPr
        layout = OxmlElement("w:tblLayout")
        layout.set(qn("w:type"), "fixed")
        tblPr.append(layout)
        for i, w in enumerate(widths):
            table.columns[i].width = Cm(w)
            for row in table.rows:
                row.cells[i].width = Cm(w)
    for ri, row in enumerate(table.rows):
        trPr = row._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:cantSplit"))
        for cell in row.cells:
            for p in cell.paragraphs:
                p.paragraph_format.keep_with_next = ri < len(table.rows) - 1
    return table


def figure(path, caption, width_cm=14.6):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(1)
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(path, width=Cm(width_cm))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_after = Pt(4)
    cap.paragraph_format.line_spacing = 1.15
    r = cap.add_run(caption)
    set_run(r, size=10, cn="宋体")


# ================= 题目、摘要、关键词 =================
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(0); p.paragraph_format.space_after = Pt(3)
r = p.add_run("《三国演义》人物关系的矩阵分析——三种中心性与种子归类")
set_run(r, size=15.5, bold=True, cn="黑体")

p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(8)
r = p.add_run("学号：2026082001024 赵禹昂（50%），学号：2026082001022 余昊橙（50%）")
set_run(r, size=12, cn="宋体")

abstract = (
    "本文把《三国演义》中在同一窗口内共现的人物视为有联系，以 50 位核心人物构建加权共现矩阵，"
    "围绕两个问题展开：一是在同一张矩阵上比较度中心性、特征向量中心性与 PageRank 的排名是否一致、"
    "分歧从何而来；二是以刘备、曹操、孙权为蜀、魏、吴的种子，按其余人物与哪位种子同窗共现最多"
    "作种子归类。为避免单一分段方式的偶然性，主要实验在自然段、句子、固定字数和整回等多种窗口下重复，"
    "并扩展到更多窗口设置与分组模式作对照。结果表明：三种中心性给出的排名高度一致，"
    "而无向图上 PageRank 与度中心性排序相同，不能视为彼此独立的证据；种子归类规则简单、可复核，"
    "能给出与史实显著相关的粗分组，但受“共现不分敌友”影响存在系统错配，其结论应与窗口和参数口径一并报告。"
)
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
p.paragraph_format.line_spacing = 1.3; p.paragraph_format.space_after = Pt(4)
r = p.add_run("摘　要："); set_run(r, size=12, bold=True, cn="黑体")
r = p.add_run(abstract); set_run(r, size=12, cn="宋体")

p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
p.paragraph_format.line_spacing = 1.3; p.paragraph_format.space_after = Pt(4)
r = p.add_run("关键词："); set_run(r, size=12, bold=True, cn="黑体")
r = p.add_run("共现矩阵；中心性；PageRank；种子归类；《三国演义》")
set_run(r, size=12, cn="宋体")

# ================= 1 研究背景 =================
heading("1. 研究背景")

subheading("1.1 研究动机与人物关系研究的发展简史")
para("《三国演义》人物众多、线索交错。读的时候，谁最重要、谁和谁走得近，通常凭印象判断；换一个人可能给出不同答案。"
     "我们想找一种可重复的计算办法：把人物看成顶点，把“在同一个小段文字里一起出现”看成一条带权边，得到一张加权图，"
     "再把它写成矩阵。这样，度、特征值—特征向量、PageRank 都可以在同一张矩阵上计算，人物的“位置”也就可以比较和复核。")
para("人物关系研究大致有两条脉络。一条来自社会网络分析：20 世纪 30 年代社会计量学开始用图形记录群体关系，"
     "后来图论中的连通性、中心性等概念被系统引入社会网络研究[1]。另一条来自文本处理：文学研究中会先识别作品里的"
     "人物名、合并同一人物的不同称谓，再统计人物共现，进而计算网络指标[2]；自然语言处理中则把 PageRank 改造为 "
     "TextRank[3]，用于关键词和句子排序。1998 年 Brin 和 Page 提出 PageRank[4]；2000 年 Shi 和 Malik 提出"
     "归一化割与谱聚类[5]，为“图上分组”提供了线性代数方法。2017 年前后，中文信息处理领域开始系统地把这些工具用到"
     "《三国演义》这类古典小说上，用共现网络研究人物关系[2]。")
para("从这些工作可以看到，把人物关系变成共现矩阵、再计算中心性并做聚类，已经是一条成熟路线；但常见的报告往往只给"
     "一种分段方式下的排名或分组，很少说明换一种窗口是否还成立；也很少检查度、特征向量中心性和 PageRank 这三个"
     "指标是不是在说同一件事。这两点正是本文关心的。")

subheading("1.2 本文研究的问题")
para("本文在同一张 50 人共现矩阵 W 上回答两个问题。Q1（度量）：度中心性、特征向量中心性和 PageRank 给出的排名"
     "一致吗？如果不一致，差异来自哪里？Q2（划分）：以刘备、曹操、孙权为三个阵营的种子，按“其他人物与哪位种子"
     "同段共现最多”作种子归类，把 50 位人物分入蜀、魏、吴三类，有效果吗？窗口改变后结果是否稳定？")
para("人物表共 50 人，全部属于魏、蜀、吴三方：蜀 18、魏 19、吴 13。与上一版（含 13 位不属于三方的群雄人物）相比，"
     "本版移出这些非三方人物，按最新交付包补入 13 位三国阵营人物：蜀 5 位（马岱、关兴、王平、孙乾、张翼）、"
     "魏 5 位（张郃、庞德、曹真、司马昭、夏侯渊）、吴 3 位（程普、徐盛、韩当）；原 37 位三国人物的阵营与别名保持"
     "不变。全部 50 位人物都参与建网、排名与归类，命中率也在 50 人上核对。")

subheading("1.3 当前主流做法及存在的问题")
para("目前文学人物网络的常见做法是：先分词或按别名表识别人物，按段落或句子统计共现，构造共现矩阵，再报告度中心性、"
     "中介中心性、特征向量中心性或 PageRank 的前若干名；分组方面则常用层次聚类、模块度类方法（如 Louvain）或谱"
     "聚类[2,5]。更完整的文本分析还会借助词向量、命名实体识别或人工关系三元组。")
para("这些做法有三个问题。第一，分段力度不同，共现矩阵会明显变化：窗口越小，同窗出现越少，图越稀疏；窗口越大，"
     "越多人被算成同场，局部关系被稀释。只报一种窗口的数值，读者不知道结论有多稳。第二，多种中心性常被并排展示，"
     "好像彼此印证；但它们都是同一张 W 的函数，相关性往往很高，直接当作三份独立证据并不合适。第三，人物分组常带"
     "隐含的标签输入（例如人工标注的关系三元组、带阵营的种子），或者只报告一个“最好看”的参数；如果不说明用了多少"
     "先验信息、种子如何选定，“算法自动分出魏蜀吴”这句话就站不住。")

subheading("1.4 我们的做法与理由")
para("针对上述问题，本文的做法分三部分。第一，三种中心性全部在同一张 W 上计算，用秩相关（Spearman 与 Kendall）"
     "比较排名，并具体分解到人名，而不是只报一个总分。第二，划分阵营不用聚类，而用种子归类：指定刘备属蜀、曹操属魏、"
     "孙权属吴三位人物作种子，其余 47 人各自计算与三位种子的同段共现次数，取最大者作为归属；同时讨论一种度归一化的"
     "评分变体（见 2.3 节）。第三，全流程在六种窗口下重复：自然段、句子、固定 100/200/400 字、整回，并分别报告"
     "矩阵规模、三种中心性的一致性和种子归类的分组与命中率。扩展测试（3.7 节）再把窗口扩到 11 种设置、2 种分组模式"
     "（共 22 组），检验排序与分组结论对分段方式和模式的依赖。")
para("选种子归类的理由是：规则透明、没有随机初始化、没有需要调节的簇数，只要给定 3 个种子就可以复算，很适合作为"
     "“共现关系能把人物分对多少”的诚实基线；它也直接对应“和谁同场最多就归谁”的直觉。它的代价是只用了 3 位种子的"
     "阵营信息，属于半监督方法，而且只看人物与种子的直接共现，不使用邻居的邻居；因此我们把它当作带少量标签的对照，"
     "而不是“无监督发现”。为不让种子自己证明自己，我们既报 50 人的命中率，也报剔除 3 位种子后其余 47 人的命中率。")
para("全文安排如下：第 2 节给出共现模型、三种中心性、种子归类算法、秩相关指标和多窗口设计；第 3 节给出一个三人"
     "演示示例以及全部实验结果，并说明平台、数值核对与误差来源；第 4 节总结全文并讨论后续工作；最后附参考文献、"
     "文献引用说明和 AI 使用报告。")

# ================= 2 理论与算法 =================
heading("2. 理论与算法")

subheading("2.1 从文本到共现矩阵")
para("底本采用公开的《三国演义》电子文本[6]，共 120 回。清洗时，从第一个回目行起保留正文，删掉书名、作者、空行、"
     "网址与广告性行；回目行只用于分章，不计入统计。清洗后得到 1565 行，其中 120 行是回目，1445 个自然段是默认窗口。"
     "正文（含标点）约 59.2 万字。")
para("人物表由我们自己建，共 50 人：蜀 18、魏 19、吴 13，全部属于魏、蜀、吴三方（名单见 1.2 节）。表中包含姓名、"
     "别名与阵营三部分；别名合并了字、号和常见称呼，例如刘备（玄德、先主、刘皇叔、刘豫州）、曹操（孟德、曹公、阿瞒）、"
     "诸葛亮（孔明、卧龙、武侯）、孙权（仲谋），新增人物同样登记了别名（如张郃·儁乂、曹真·子丹、司马昭·子上、程普·德谋等）。"
     "这一步不能省：原著常用字、号称呼人物，不合并别名会把同一人拆成几个。")
para(r"设窗口集合为 $\{u\}$，人物 $i$ 的别名表为 $B_i$。构造布尔矩阵 $A$：若窗口 $u$ 中出现 $B_i$ 中任意一个名字，记 $A(u,i)=1$，"
     r"否则为 0。定义共现矩阵")
formula(r"W = A^{\top} A,\quad W(i,j) = \sum_{u} A(u,i) A(u,j),\quad W(i,i) = 0")
para(r"$W$ 的第 $i$ 行之和 $d_i=\sum_{j} W(i,j)$ 是人物 $i$ 与别人同段出现的总次数，称为度；所有元素之和记为 $vol=\mathbf{1}^{\top} W \mathbf{1}$。"
     r"直观上，$A^{\top} A$ 的第 $(i,j)$ 个元素是在数“有多少个窗口同时出现了 $i$ 和 $j$”。同一个窗口内同一个人被提到多次也只记 1 次，"
     r"避免长段落里高频人名主导。默认的自然段窗口下，50 人共现矩阵有 778 条非零边，权重合计（上三角）为 8258，"
     r"$vol=16516$，密度 $778/1225\approx 0.635$；例如 $W(\text{刘备},\text{曹操})=195$。")
para("这个模型有几个必须在结论中说明的假设：(1) 同窗口共现被当作人物有联系的代理，它不区分亲近、敌对、君臣或偶遇；"
     "(2) 同窗口出现记一次，不区分提到几次；(3) 关系视为无向、对称；(4) 人物表是人工选定的 50 人样本，换名单会改变结果；"
     "(5) 别名靠字符串包含来匹配，存在漏收与误匹配。")

subheading("2.2 三种中心性")
para(r"度中心性直接取行和 $d_i$：与别人同段出现的总次数。它不需要迭代，缺点是每个邻居一律算 1 分，不区分对方是谁。")
para(r"特征向量中心性把 $W$ 看成线性变换。若列向量 $x\neq 0$ 满足 $Wx=\lambda x$，称 $\lambda$ 为特征值、$x$ 为对应的特征向量[7]。"
     r"因为 $W$ 非负、对称，且本次数据中图连通，Perron–Frobenius 定理保证最大特征值 $\lambda_1$ 为正且单重，存在全正的特征向量。"
     r"我们把 $\lambda_1$ 对应的特征向量归一化到 $\sum_{i} x(i)=1$，作为人物的中心性分数。把 $Wx=\lambda_1 x$ 按分量展开：")
formula(r"x(i) = \frac{1}{\lambda_1} \sum_{j} W(i,j) x(j)")
para(r"也就是说，一个人的分数正比于所有邻居分数的共现加权和：邻居总体分量高，自己的分数也高。$\lambda_1$ 只是整体缩放常数，"
     r"本身不是分数。程序用 numpy.linalg.eigh 对对称矩阵 $W$ 做特征分解[8]，取最大特征值对应的特征向量，必要时整体取反使"
     r"分量之和为正，再除以 $\sum_{i} x(i)$。")
para(r"PageRank 原先描述在网页上随机点击：把 $W$ 的每一行除以度，得到行随机矩阵 $P$，$P(i,j)=W(i,j)/d_i$ 表示从 $i$ 沿共现"
     r"关系走到 $j$ 的概率（与两人的共现次数成正比），长期停留概率 $\pi$ 满足 $\pi=P^{\top}\pi$，即 $\pi(i)=\sum_{j} P(j,i)\pi(j)$。对本文这样的"
     r"无向连通图，不必引入阻尼系数或反复迭代：令 $\pi(i)=d_i/vol$，代入即可验证它满足平稳方程，而且平稳分布唯一。")
formula(r"\pi(i) = \frac{d_i}{vol},\qquad \sum_{i} \pi(i) = 1")
para(r"因此在本版口径下，PageRank 就是度除以常数 $vol$，它与度中心性只看同一次序（Spearman=1.000）。这是无向图上"
     "PageRank 的一个特殊性质：在有向图上（例如超链接）它会与度不同，但在无向共现图上没有独立增量。为了与特征向量"
     "中心性对照，仍把它列出来。")
para(r"特征向量与 PageRank 形式相近，但有一个关键差别：$P$ 先把邻居的度除掉，每个节点只是把“自己这一份”按边权分给"
     r"邻居，认识的人再多也只是摊薄；特征向量的贡献 $W(i,j)x(j)$ 则不除以 $d_j$。再加上上面 $\pi(i)=d_i/vol$，三种中心性实际"
     r"只提供两个独立视角：度的视角（等价于 PageRank），以及按邻居质量加权的特征向量视角。")

subheading("2.3 种子归类算法")
para(r"划分阵营采用种子归类（seed assignment）。给定三位种子：刘备属蜀、曹操属魏、孙权属吴。对每个非种子人物 $i$，"
     r"分别计算它与三位种子的共现次数作为三类得分：")
formula(r"s_i(\text{蜀}) = W(i,\text{刘备}),\quad s_i(\text{魏}) = W(i,\text{曹操}),\quad s_i(\text{吴}) = W(i,\text{孙权});\quad \operatorname{label}(i) = \operatorname{argmax}_{c} s_i(c)")
para(r"若得分并列，按蜀、魏、吴的固定顺序取前者；三位种子自身锁定为蜀、魏、吴。算法只有一次表格查询，时间复杂度"
     r" $O(n\cdot 3)$，不使用随机数。更一般地，若每个阵营有多个种子 $S_c$，可把得分改为 $\sum_{s\in S_c} W(i,s)$；本文主结果只用每方"
     r"一位种子。")
para(r"一个自然的疑问是：刘备、曹操的度（1478、1407）远大于孙权（683），直接用 $W(i,s)$ 打分会不会让“大枢纽种子”"
     r"占便宜？为此我们另算一种度归一化变体：令 $C(i,j)=W(i,j)/\sqrt{d_i d_j}$，再用 $s_i(c)=C(i,s_c)$ 归类。对固定的 $i$ "
     r"比较三个种子时，分母中的 $\sqrt{d_i}$ 对三类相同，可以约掉，所以真正起作用的是除以种子度 $\sqrt{d_{s_c}}$：")
formula(r"s_i(c) \propto \frac{W(i,s_c)}{\sqrt{d_{s_c}}}")
para("这样度较小的种子（孙权）不再因为自己在每处出现次数偏少而吃亏。本文把该变体作为改进对照，与直接得分的种子"
     "归类分开报告。")
para("评价口径：人物表 50 人全部有明确史实归属（蜀 18、魏 19、吴 13），命中率在 50 人上核对，同时给出 3×3 混淆"
     "矩阵。因为 3 位种子被人工锁定、必定算对，我们另外报告剔除种子后其余 47 人的命中率 hits/47，避免高估。")
para(r"方法的局限也先说明：三位种子的身份本身是外部标签，方法是半监督而非无监督；每个人只看与三位种子的直接共现，"
     r"信息仅来自 $W$ 的三列；$W(i,s)$ 是共现次数，不区分与种子是盟友还是交战，同段很多的对手也会被划入。这些局限将在"
     r" 3.4 与 3.6 节用具体错分人物说明。")

subheading("2.4 排序一致性度量与多窗口设计")
para(r"三种中心性的量纲不同（度为计数，特征向量与 PageRank 是份额），不能直接比较原始数值。我们先各自排成 1~50 的"
     r"名次，再用两种秩相关度量比较。设 $n=50$，$d_i$ 为同一个人在两个排行榜中的名次差，Spearman 系数为")
formula(r"\rho_s = 1 - \frac{6\sum_{i} d_i^2}{n(n^2-1)}")
para(r"当两组名次完全一致时 $\rho_s=1$，完全相反时为 $-1$；若出现并列，先取平均名次再算 Pearson 相关，与上式等价。")
para(r"Kendall $\tau_b$ 逐对检查 $50\times 49/2=1225$ 对人物：两榜中先后次序一致的对数记为 $C$，相反的对数记为 $D$，$T_a$、$T_b$ "
     r"为两榜中并列的对数，则")
formula(r"\tau_b = \frac{C-D}{\sqrt{(C+D+T_a)(C+D+T_b)}}")
para(r"完全同序时 $\tau_b=1$，一半对一半时约为 0。Spearman 对名次差的平方敏感，Kendall 只看“谁前谁后”；两者一起报告，"
     "可以避免挑一个数值好看的相关系数。")
para("多窗口设计方面，分段方式是建模选择，本文共使用 6 种窗口：自然段；句子（按“。！？；”切分，丢弃少于 4 字的"
     "片段）；固定 100、200、400 字（每回正文拼接后按字数切块）；整回（每回为一个窗口）。窗口越小，同一窗口内同时出现"
     "的人越少，共现矩阵越稀疏；窗口越大，矩阵越稠密。下节对每种窗口都报告矩阵规模、三种中心性一致性和种子归类结果。")

# ================= 3 演示示例与实验结果 =================
heading("3. 演示示例与实验结果")

subheading("3.1 实验平台与复现设置")
para("实验平台为 Python 3.12.10 + NumPy 2.5.3，运行于普通 Windows 个人计算机。共现矩阵、度、特征分解"
     "（numpy.linalg.eigh）、Spearman 与 Kendall 计算全部由自写程序完成，未调用现成的网络分析库。")
para(r"数值口径与核对：PageRank 按 2.2 节直接取无向图平稳分布 $\pi(i)=d_i/vol$，与度同序（逐位核对 Spearman=1.000），"
     r"不需要迭代或阻尼系数。特征向量由 eigh 给出，归一化到和为 1 后，自然段窗口的特征方程残差 $\|Wx-\lambda_1 x\|\approx 1.4\times 10^{-13}$。"
     r"默认窗口下 $\lambda_1=659.1150$，第二大特征值 205.0464，最小特征值 $-236.5888$；手写幂迭代求主特征向量的理论收敛比"
     r"为 $236.5888/659.1150\approx 0.3589$，实测误差比中值约 0.3548，与理论一致。种子归类不含随机步骤，结果完全确定。")
add_table(
    ["窗口", "窗口单元数", "非零边", "权重合计", "密度", "λ₁(W)"],
    [
        ["自然段", "1445", "778", "8258", "0.635", "659.12"],
        ["句子", "32531", "377", "3080", "0.308", "350.18"],
        ["固定 100 字", "5979", "555", "6831", "0.453", "715.08"],
        ["固定 200 字", "3015", "644", "8059", "0.526", "744.52"],
        ["固定 400 字", "1539", "745", "8634", "0.608", "715.70"],
        ["整回", "120", "1028", "7822", "0.839", "442.10"],
    ],
    "表 1  六种窗口下的矩阵规模与计算设置（权重合计为上三角之和；密度 = 边数 / 1225）",
    font=9.4, widths=[2.5, 2.3, 1.7, 2.1, 1.7, 2.2])

subheading("3.2 演示示例：三人小网络")
para(r"为便于核对公式，先看一个 3 节点玩具矩阵（不来自原著）：$W_3$ 取 $[[0,2,1],[2,0,1],[1,1,0]]$，三人的度分别为 3、3、2。")
para(r"（1）度中心性直接给出 $(3,3,2)$。（2）$W_3$ 的特征值为 $2.7321$、$-0.7321$、$-2$；最大特征值对应的归一化特征向量"
     r"（分量和为 1）为 $(0.366,0.366,0.268)$。验证第一行：$2\times 0.366+1\times 0.268=1.000$，而 $\lambda_1\times 0.366=1.000$，"
     r"满足 $Wx=\lambda_1 x$（残差 $1.4\times 10^{-15}$）。（3）PageRank 的转移矩阵 $P$ 由每行除以度得到：第一行 $(0,2/3,1/3)$，"
     r"第二行 $(2/3,0,1/3)$，第三行 $(1/2,1/2,0)$。无向图上的平稳分布就是 $\pi=d/vol=(3,3,2)/8=(0.375,0.375,0.250)$。"
     r"验证平稳方程 $\pi(i)=\sum_{j} P(j,i)\pi(j)$：以第三人为例，$(1/3)\times 0.375+(1/3)\times 0.375+0\times 0.250=0.250$ ✓；"
     r"以第一人为例，$(2/3)\times 0.375+(1/2)\times 0.250=0.375$ ✓。")
para("这个例子展示了三点：三种中心性都是同一矩阵的不同函数；结构对称的两人分数相同，度最低的第三人几种分数都最低；"
     "在无向图上 PageRank 与度同序、没有额外信息。种子归类可以用真实数据上的周瑜演示：他与刘备、曹操、孙权同段次数"
     "分别为 39、53、29，最大者是曹操，因此被判为魏（史实为吴）——这也是方法局限的直观例子。")

subheading("3.3 三种中心性的比较（Q1）")
para(r"自然段窗口下，三种中心性的前 10 名及数值见表 2，名次变化见图 1。度中心性与 PageRank 完全同序（$\pi=d/vol$）："
     "前四名为诸葛亮（1510）、刘备（1478）、曹操（1407）、关羽（816）；特征向量中心性的前四名仍是这四人，但刘备以"
     " 0.0934 排第一，诸葛亮 0.0810 第二，曹操 0.0801 第三。从第五名起出现差异：度/PageRank 的第 5 名是赵云（698），"
     "特征向量中心性的第 5 名是张飞（0.0487），赵云 0.0486 紧随其后（只差 0.0001），孙权排第 7。张飞度 599 排第 7 "
     "却进入前五，原因是他的高分邻居多：刘备 122 次、关羽 80 次、诸葛亮 59 次、赵云 56 次、曹操 52 次。")
add_table(
    ["名次", "度中心性（人物 / 值）", "特征向量中心性（人物 / 值）", "PageRank（人物 / 值）"],
    [
        ["1", "诸葛亮 / 1510", "刘备 / 0.0934", "诸葛亮 / 0.0914"],
        ["2", "刘备 / 1478", "诸葛亮 / 0.0810", "刘备 / 0.0895"],
        ["3", "曹操 / 1407", "曹操 / 0.0801", "曹操 / 0.0852"],
        ["4", "关羽 / 816", "关羽 / 0.0605", "关羽 / 0.0494"],
        ["5", "赵云 / 698", "张飞 / 0.0487", "赵云 / 0.0423"],
        ["6", "孙权 / 683", "赵云 / 0.0486", "孙权 / 0.0414"],
        ["7", "张飞 / 599", "孙权 / 0.0417", "张飞 / 0.0363"],
        ["8", "魏延 / 512", "魏延 / 0.0310", "魏延 / 0.0310"],
        ["9", "周瑜 / 414", "周瑜 / 0.0271", "周瑜 / 0.0251"],
        ["10", "司马懿 / 380", "鲁肃 / 0.0243", "司马懿 / 0.0230"],
    ],
    "表 2  自然段窗口下三种中心性的前 10 名（特征向量与 PageRank 均为份额，和为 1）",
    font=9.5, widths=[1.2, 4.4, 4.8, 4.4])
figure(FIG1, "图 1  自然段窗口下三种中心性的名次对比（展示度中心性前 10 位；PageRank 与度同序，故重合）", 14.2)
para(r"整体一致性仍然很高：Spearman 秩相关为 $\rho(\text{度},\text{特征})=0.964$、$\rho(\text{度},\text{PR})=1.000$、$\rho(\text{特征},\text{PR})=0.964$；Kendall $\tau_b$ 分别为"
     r" 0.864、1.000、0.864（表 3）。这些数字可以分三点解释。第一，度与 PageRank 完全重合（1.000）：按定义 $\pi(i)=d_i/vol$，"
     r"二者只差一个常数倍。第二，度与特征向量中心性的相关为 0.964，但前两名互换：度第一是诸葛亮，特征向量第一是刘备；"
     "原因是本版补入的五位蜀汉人物（马岱 48、关兴 36、王平 46、孙乾 14、张翼 46 次与诸葛亮同段）抬高了诸葛亮的度，"
     "但特征向量按“邻居分数加权和”计分，刘备（与曹操 195 次、与诸葛亮 157 次、与关羽 142 次）邻居基数大，仍以 0.0934 "
     "排第一。第三，第五名同样源于计分方式：孙权度 683 排第 6，张飞度 599 排第 7；换成特征向量，张飞 0.0487 排第 5、"
     "孙权 0.0417 排第 7（赵云 0.0486，与张飞只差 0.0001）。孙权共现总次数多 84，但分布更散（与刘备 78 次、曹操 70 次，"
     "随后张昭 34 次、鲁肃 32 次），加权后落在后面。")
para("因此，把三种中心性都列出来并不能算三份独立证据：它们来自同一张 W；而且在无向图上 PageRank 就是度除以 vol，"
     "两者排序完全一样；真正有信息量的比较是“数人头”（度/PageRank）与“看邻居质量”（特征向量）之间的差别。")
para(r"多窗口的一致性见表 3：所有窗口里 $\rho(\text{度},\text{特征})$ 在 $0.888\sim 0.988$ 之间，Kendall $\tau_b$ 在 $0.744\sim 0.922$ 之间；"
     r"$\rho(\text{度},\text{PR})=1.000$ 在每一种窗口下都成立。最低值出现在句子窗口（$\rho=0.888$、$\tau_b=0.744$），因为句子窗口矩阵最稀疏"
     r"（377 条边）；整回窗口系数反而最高（$\rho=0.988$、$\tau_b=0.922$），因为整回使矩阵稠密、排序更接近由度决定。")
add_table(
    ["窗口", "ρ(度,特征)", "ρ(度,PR)", "ρ(特征,PR)", "τ(度,特征)", "τ(度,PR)", "τ(特征,PR)"],
    [
        ["自然段", "0.964", "1.000", "0.964", "0.864", "1.000", "0.864"],
        ["句子", "0.888", "1.000", "0.888", "0.744", "1.000", "0.744"],
        ["固定 100 字", "0.939", "1.000", "0.939", "0.811", "1.000", "0.811"],
        ["固定 200 字", "0.955", "1.000", "0.955", "0.842", "1.000", "0.842"],
        ["固定 400 字", "0.964", "1.000", "0.964", "0.860", "1.000", "0.860"],
        ["整回", "0.988", "1.000", "0.988", "0.922", "1.000", "0.922"],
    ],
    "表 3  六种窗口下三种中心性排名的秩相关（n=50；ρ 为 Spearman，τ 为 Kendall τ_b）",
    font=9.5, widths=[2.7, 2.2, 2.0, 2.2, 2.2, 2.0, 2.2])
para("前四名在 18 个（6 种窗口 × 3 种指标）组合中全部是同一组四人 {刘备, 曹操, 诸葛亮, 关羽}，只是顺序随窗口和"
     "指标变化：自然段度与 PageRank 为诸葛亮、刘备、曹操、关羽，特征向量为刘备、诸葛亮、曹操、关羽；句子窗口的度与"
     " PageRank 为刘备、诸葛亮、曹操、关羽，特征向量为刘备、诸葛亮、关羽、曹操；固定 100/200 字三种指标都是刘备、"
     "诸葛亮、曹操、关羽；固定 400 字度与 PageRank 为刘备、诸葛亮、曹操、关羽，特征向量为刘备、曹操、诸葛亮、关羽；"
     "整回窗口的度与特征向量均为曹操、刘备、诸葛亮、关羽。第五名在张飞、赵云、孙权之间移动。这说明核心人物仍是"
     "刘备、曹操、诸葛亮、关羽这一组，但“谁排第一、谁排第五”对指标和窗口都敏感，不能只报一个总榜。")
add_table(
    ["窗口", "度中心性前四", "特征向量中心性前四", "PageRank 前四"],
    [
        ["自然段", "诸葛亮、刘备、曹操、关羽", "刘备、诸葛亮、曹操、关羽", "诸葛亮、刘备、曹操、关羽"],
        ["句子", "刘备、诸葛亮、曹操、关羽", "刘备、诸葛亮、关羽、曹操", "刘备、诸葛亮、曹操、关羽"],
        ["固定 100 字", "刘备、诸葛亮、曹操、关羽", "刘备、诸葛亮、曹操、关羽", "刘备、诸葛亮、曹操、关羽"],
        ["固定 200 字", "刘备、诸葛亮、曹操、关羽", "刘备、诸葛亮、曹操、关羽", "刘备、诸葛亮、曹操、关羽"],
        ["固定 400 字", "刘备、诸葛亮、曹操、关羽", "刘备、曹操、诸葛亮、关羽", "刘备、诸葛亮、曹操、关羽"],
        ["整回", "曹操、刘备、诸葛亮、关羽", "曹操、刘备、诸葛亮、关羽", "曹操、刘备、诸葛亮、关羽"],
    ],
    "表 4  六种窗口下三种中心性的前四名对照",
    font=8.0, widths=[2.0, 4.8, 4.9, 4.3])

subheading("3.4 种子归类的结果（Q2）")
para("先看自然段窗口。50 人被分为三组：蜀组 19 人、魏组 21 人、吴组 10 人。对照 50 位有史实归属的人物，命中 37 人，"
     "命中率 37/50=74.0%；剔除 3 位被固定的种子后，47 人中命中 34 人（72.3%）。混淆矩阵见表 5：蜀 15/18（83.3%）、"
     "魏 15/19（78.9%）、吴 7/13（53.8%）。")
add_table(
    ["真实阵营", "判蜀", "判魏", "判吴", "合计", "判对 / 召回"],
    [
        ["蜀", "15", "3", "0", "18", "15/18（83.3%）"],
        ["魏", "1", "15", "3", "19", "15/19（78.9%）"],
        ["吴", "3", "3", "7", "13", "7/13（53.8%）"],
        ["合计", "19", "21", "10", "50", "37/50（74.0%）"],
    ],
    "表 5  自然段窗口下种子归类的混淆矩阵（50 位人物；行=真实，列=判定）",
    font=9.5, widths=[2.4, 1.8, 1.8, 1.8, 1.8, 4.6])
para("三组人数不均衡（19/21/10）与准确率的短板仍集中在吴组。原因可以从种子得分看出：刘备、曹操的度分别为 1478 和"
     r" 1407，孙权只有 683；直接得分 $s=W(i,\text{种子})$ 天然偏向与高枢纽共现更多的一方。许多吴国人物与曹操、刘备在赤壁、"
     "荆州等段落大量同场，因此被判为蜀或魏：周瑜与曹操 53 次（与孙权仅 29 次）、黄盖 17 次（与孙权 8 次）、"
     "孙策 19 次（与孙权 13 次），三人都被判魏；鲁肃 41 次、太史慈 5 次、韩当 17 次则被判蜀。")
para("错分的 13 位人物及其三项得分列于表 6。几个典型：周瑜与刘备、曹操、孙权同段 39、53、29 次，最大是曹操，故判魏；"
     "鲁肃 41、39、32，判蜀；黄盖 10、17、8，判魏；孙策 11、19、13，判魏；韩当 17、13、10，判蜀；太史慈 5、5、5 "
     "三者并列，按固定顺序判为蜀。蜀汉方面，马超 22、37、6 判魏（潼关、渭南与曹操同段多）；姜维 2、3、2 判魏；"
     "马岱 12、16、5 判魏。曹魏方面，曹丕 14、12、17 判吴；司马懿 9、10、18 判吴；钟会 2、1、1 判蜀；曹真 4、1、12 判吴。"
     "共有 3 人出现最高分并列（王平 3、3、2；司马昭 1、3、3；太史慈 5、5、5），程序按蜀、魏、吴固定顺序取前者。")
add_table(
    ["人物", "真实", "判定", "W(·,刘备)", "W(·,曹操)", "W(·,孙权)"],
    [
        ["马超", "蜀", "魏", "22", "37", "6"],
        ["姜维", "蜀", "魏", "2", "3", "2"],
        ["马岱", "蜀", "魏", "12", "16", "5"],
        ["曹丕", "魏", "吴", "14", "12", "17"],
        ["司马懿", "魏", "吴", "9", "10", "18"],
        ["钟会", "魏", "蜀", "2", "1", "1"],
        ["曹真", "魏", "吴", "4", "1", "12"],
        ["周瑜", "吴", "魏", "39", "53", "29"],
        ["鲁肃", "吴", "蜀", "41", "39", "32"],
        ["黄盖", "吴", "魏", "10", "17", "8"],
        ["太史慈", "吴", "蜀", "5", "5", "5"],
        ["孙策", "吴", "魏", "11", "19", "13"],
        ["韩当", "吴", "蜀", "17", "13", "10"],
    ],
    "表 6  自然段窗口下被错分的 13 位人物及其三项种子得分（同段共现次数）",
    font=9.2, widths=[2.2, 1.5, 1.5, 2.6, 2.6, 2.6])
para("这些错分不是程序错误，而是“共现”作为关系代理的必然结果：同段出现不分敌友、亲疏与上下级；周瑜与曹操是赤壁"
     "对手，共现次数高于与孙权的君臣同场；马超与曹操是战场对手，司马懿与诸葛亮是北伐对手，等等。其次，种子归队"
     "只用 W 的三列，完全不看“他的邻居属于哪边”，因此后期人物只要与三个种子的得分都接近 0~3，就基本由噪声决定"
     "（如姜维、钟会）。")
para(r"度归一化变体把得分换成 $C(i,s_c)$，相当于把种子分除以 $\sqrt{d_s}$，削弱刘备、曹操的枢纽优势。自然段窗口下命中"
     " 36/50=72.0%（比直接版低 2.0 个百分点），三组人数变为 15/21/14；吴组召回从 7/13 提高到 9/13、蜀组从 15/18"
     " 降到 13/18、魏组从 15/19 降到 14/19。仍有 14 人错分：马超、姜维、刘禅、马岱、王平、曹丕、司马懿、钟会、曹真、"
     "司马昭、周瑜、黄盖、孙策、韩当。可见归一化使组规模更均衡（15/21/14），但自然段窗口整体命中率反而略降：它修正了"
     "种子度偏置，却改不了“共现不分敌友”这一根本局限，还额外把刘禅、王平（蜀）和司马昭（魏）推向错误方向。")

subheading("3.5 多窗口稳健性")
para("六种窗口下直接种子归类的命中率为 52.0%~74.0%（自然段 74.0%、句子 68.0%、100 字 72.0%、200 字 70.0%、"
     "400 字 72.0%、整回 52.0%）；剔除三位种子后的 47 人命中率为 48.9%~72.3%，整回同样最低（23/47=48.9%）。"
     "度归一化变体在五种窗口下高于直接版、自然段例外：62.0%~82.0%（自然段 72.0%、句子 80.0%、100 字 82.0%、"
     "200 字 72.0%、400 字 76.0%、整回 62.0%）。具体数值与分组规模见表 7，图 2 给出变化趋势。")
add_table(
    ["窗口", "直接组规模", "直接命中", "度归一化命中", "归一化组规模"],
    [
        ["自然段", "19 / 21 / 10", "37/50（74.0%）", "36/50（72.0%）", "15 / 21 / 14"],
        ["句子", "27 / 17 / 6", "34/50（68.0%）", "40/50（80.0%）", "20 / 17 / 13"],
        ["固定 100 字", "25 / 18 / 7", "36/50（72.0%）", "41/50（82.0%）", "20 / 18 / 12"],
        ["固定 200 字", "22 / 19 / 9", "35/50（70.0%）", "36/50（72.0%）", "17 / 19 / 14"],
        ["固定 400 字", "20 / 20 / 10", "36/50（72.0%）", "38/50（76.0%）", "15 / 20 / 15"],
        ["整回", "18 / 20 / 12", "26/50（52.0%）", "31/50（62.0%）", "14 / 13 / 23"],
    ],
    "表 7  六种窗口下种子归类的分组规模（蜀/魏/吴）与命中率（50 位人物）",
    font=9.2, widths=[2.6, 3.2, 2.9, 3.0, 3.2])
figure(FIG2, "图 2  多窗口稳健性：（a）三种中心性排名的 Spearman 相关；（b）种子归类命中率", 14.6)
para(r"整回窗口最差：矩阵密度升到 0.839（1028 条边），每一回被当成一个整体，同一回里几十个人都算同场，距离较远的共现"
     r"把局部关系稀释；同时中心性排序也被改写：曹操升到第一，度与特征向量前四均为曹操、刘备、诸葛亮、关羽。"
     r"句子窗口方向相反：矩阵很稀（377 条边，密度 0.308，最小度只有 7），两种中心性排序的相关性明显下降（$\rho=0.888$、"
     r"$\tau_b=0.744$），直接种子命中率 68.0%，但度归一化后达 80.0%。固定 100 字窗口对归一化种子归类最有利：直接 72.0%，"
     r"归一化 82.0%。")
para("整体看，“三种中心性整体高度一致、核心人物为刘备、曹操、诸葛亮、关羽这一组”在六种窗口下都成立；但具体名次和"
     "小群体精度随窗口明显浮动，必须与窗口设置一起报告。种子归类直接版在所有窗口的吴组规模都偏小（6~12 人，真实 13 人），"
     "句子和整回窗口更严重；度归一化后吴组规模为 12~23 人，组规模更均衡，除自然段外命中率也都高于直接版；但归一化"
     "在自然段窗口的吴组召回也只有 9/13，离精确划分仍有距离。")

subheading("3.6 讨论")
para("把结果放回两个问题：Q1 的答案是“整体高度一致，差异集中在少数名次”。自然段窗口 Spearman(度,特征)=0.964；"
     "PageRank 与度完全同序（1.000）。前四名是同一组四人（刘备、曹操、诸葛亮、关羽），但度/PageRank 把诸葛亮排第一，"
     "特征向量把刘备排第一；第五名的差异可以逐人解释：赵云与张飞谁第 5，取决于比较的是“共现总量”还是“邻居的分数”。"
     "由于无向图 PageRank 就是度除以 vol，三种中心性实际上只有两个独立维度；把它们当作三份互相独立的证据会高估结论的"
     "稳健性。")
para("Q2 的答案是“能分出与史实明显相关的粗分组，但离精确阵营划分有距离”。种子归类只有 3 个种子、只查 3 列，"
     "自然段窗口命中 37/50（74.0%）；其中吴组召回最低（7/13），错分集中在与多个种子共现都很多的对手或后期人物。"
     "度归一化把吴组召回提高到 9/13，但自然段整体命中降到 36/50（72.0%）；周瑜、黄盖、马超等仍错，说明“同段共现"
     "不分敌友”是更根本的限制，仅靠打分公式无法修复。")
para("从方法定位上说，种子归类是半监督的：它用到了刘备、曹操、孙权三人的阵营身份，因此不应被表述为“算法无标签"
     "自动发现阵营”；它的价值在于简单、确定、可复核，并能量化“仅靠直接共现能对多少”。如果关心“完全不用标签能把"
     "图切得多好”，那是另一类问题，需要谱聚类或模块度方法，并单独设定评价口径。作为参照，同一份 50 人矩阵、自然段"
     "窗口下用归一化拉普拉斯做无标签谱聚类（k=3）并按最优一一匹配核对三阵营，命中 38/50=76.0%（蜀 12/18、魏 13/19、"
     "吴 13/13）。另外要强调，本文的 50 人名单全部由魏、蜀、吴三方人物组成（蜀 18、魏 19、吴 13）；名单一换，"
     "具体名次与命中率都会变化——本版补入的蜀汉人物（马岱、关兴、王平、孙乾、张翼）使诸葛亮的度升至第一。所有数值"
     "都只对应本文这一版人物表，不能脱离名单单独引用。")

subheading("3.7 扩展测试：11 种窗口 × 2 种模式")
para("为检验结论对分段方式与分组模式的依赖，我们把窗口从 3.1 节的六种扩展到 11 种设置：自然段、句子、整回，"
     "以及固定 50、100、150、200、300、500、800、1000 字；每种窗口分别运行种子归类与谱聚类，共 22 组测试，"
     "人物表、最短句长（4 字）与簇数（k=3）保持不变。完整明细见仓库 experiments/window_11x2_results.csv、"
     "window_11_ranking.csv 与 window_11x2_summary.json。")
para("排序方面，以自然段窗口为基线，11 种窗口下度/PageRank 排序与基线排序的 Spearman 平均 0.962、最低 0.868，"
     "前 10 名平均重合 9.45 人，刘备居首 6/11 次；特征向量中心性对应为平均 0.957、最低 0.852、前 10 名平均重合"
     " 9.73 人、刘备居首 10/11 次（表 8）。两种口径在 11 种窗口下前四名始终是同一组四人（刘备、曹操、诸葛亮、关羽），"
     "但首位与内部次序随窗口改变：整回窗口两种口径第一都是曹操；固定 500/800/1000 字时度/PageRank 第一是诸葛亮，"
     "特征向量第一是刘备。可见“核心四人是谁”很稳，而“谁排第一”同时取决于指标和窗口。")
add_table(
    ["指标", "平均 ρ", "最低 ρ", "刘备居首", "Top10 重合均值"],
    [
        ["度 / PageRank", "0.962", "0.868", "6 / 11", "9.45 人"],
        ["特征向量", "0.957", "0.852", "10 / 11", "9.73 人"],
    ],
    "表 8  11 种窗口下的排序稳定性（相对自然段基线的 Spearman 相关；Top10 重合为前 10 名平均交集人数）",
    font=9.3, widths=[3.0, 2.1, 2.1, 2.4, 3.0])
para("分组方面，11 种窗口 × 2 种模式共得到 22 个三阵营准确率（表 9）。谱聚类平均 75.5%，在 8/11 组高于种子模式；"
     "种子模式平均 70.0%。两者峰值窗口不同：谱聚类最高在句子窗口（88.0%），种子模式最高在固定 500 字（78.0%）；"
     "整回窗口两者都最低（70.0% 与 52.0%）。谱聚类在 11 种窗口间从 70.0% 到 88.0%，种子模式从 52.0% 到 78.0%。"
     "两种模式的信息条件并不对等（谱聚类不使用任何标签，种子模式使用刘备、曹操、孙权 3 个已知标签），因此不能仅凭"
     "均值高低判断谁更优；它说明的是分段方式与分组模式存在交互，任何分组数字都必须连同窗口与模式报告。")
add_table(
    ["窗口", "种子模式", "谱聚类", "窗口", "种子模式", "谱聚类"],
    [
        ["自然段", "74.0%", "76.0%", "固定 200 字", "70.0%", "74.0%"],
        ["句子", "68.0%", "88.0%", "固定 300 字", "74.0%", "70.0%"],
        ["整回", "52.0%", "70.0%", "固定 500 字", "78.0%", "70.0%"],
        ["固定 50 字", "72.0%", "84.0%", "固定 800 字", "68.0%", "72.0%"],
        ["固定 100 字", "72.0%", "80.0%", "固定 1000 字", "74.0%", "72.0%"],
        ["固定 150 字", "68.0%", "74.0%", "均值", "70.0%", "75.5%"],
    ],
    "表 9  11 种窗口 × 2 种分组模式的三阵营准确率（50 位人物；数值为最优匹配 / 逐人核对命中率）",
    font=9.3, widths=[2.6, 2.3, 2.2, 3.0, 2.3, 2.2])
para("把扩展结果放回 3.5 节：六种主窗口下“前四名同组”的结论在 11 种窗口下依然成立，但排序稳定性只是中等偏高"
     "（平均 $\\rho$ 约 0.96，最低 0.85），并非不可动摇；分组准确率随窗口与模式明显变动（52.0%~88.0%），且两种模式的"
     "高低没有统一方向（谱聚类在 8/11 组更高，但峰值窗口不同）。这与“共现只记录同段出现、窗口决定图有多稠密”"
     "的解释一致，也说明补充多组测试是必要的：不能只挑一个最好看的窗口或模式来报告。")

# ================= 4 结论与展望 =================
heading("4. 结论与展望")
subheading("4.1 主要结论")
para("本文围绕 50 位《三国演义》人物的共现矩阵做了两项分析。第一，度、特征向量与 PageRank 三种中心性中，度与"
     " PageRank 在无向图上完全同序（Spearman=1.000），度与特征向量中心性高度一致但不相同：自然段窗口的 Spearman 为"
     r" 0.964（Kendall $\tau_b$ 为 0.864）；前四名是同一组四人（刘备、曹操、诸葛亮、关羽），度与 PageRank 把诸葛亮排第一，"
     "特征向量把刘备排第一；第五名度/PageRank 为赵云、特征向量为张飞（二者仅差 0.0001）。六种窗口与三种指标共 18 个"
     "组合中前四均为此四人；顺序与第五名随窗口变化明显。在 11 种窗口（相对自然段基线）下，度/PageRank 与特征向量"
     "排序的平均 $\\rho$ 分别为 0.962 与 0.957（最低 0.868、0.852），两种口径的前四名仍始终为这组四人。")
para("第二，以刘备、曹操、孙权为种子的种子归类，在自然段窗口把 50 人分为 19/21/10 三组，命中 37/50（74.0%；"
     "剔除三位种子后 34/47=72.3%）。吴组召回最低（7/13=53.8%），错分集中于与多个种子共现都很多的对手或后期人物"
     "（周瑜、马超、司马懿等）。六种窗口下直接命中率为 52.0%~74.0%，整回最低；度归一化变体六种窗口为 62.0%~82.0%，"
     "自然段 72.0%。扩展到 11 种窗口 × 2 种模式的 22 组测试后，种子模式为 52.0%~78.0%（均值 70.0%），谱聚类为"
     " 70.0%~88.0%（均值 75.5%），两者峰值窗口不同（固定 500 字 / 句子），整回窗口两者均最低。")
para("总的来说，共现矩阵能稳定给出少数核心人物（刘备、曹操、诸葛亮、关羽），但无论是中心性排序还是种子归类都不能"
     "代替对文本关系的语义判断：共现只说明“同段出现”，不区分敌友。所有数值都必须连同窗口、种子和修正方式一起报告。")

subheading("4.2 局限与未来工作")
para("本文有若干明确局限。人物表只有 50 人且由我们人工选定，换一份名单或漏掉一个别名，数值都会变；别名只做了字符串"
     "包含匹配，没有做实体消歧与共指消解；同段共现不区分亲近、敌对、君臣关系，也不含方向；种子只有 3 个且固定，"
     "种子归类属于半监督；命中率在 50 人上计算（剔除种子后 47 人），样本仍然不大，也没有做置换检验或置信区间；此外，"
     "本文没有系统比较多种子、标签传播、模块度等其他分组方法，只把种子归类与谱聚类当作两种对照口径。")
para("后续可以从四方面推进：其一，把人物表扩展到 80~90 位并细化别名与实体对齐，减少“名单决定结论”的风险；其二，在"
     "共现之外加入关系类型、方向、时间（按回或按阶段建动态网络），区分联盟、敌对、君臣、亲属等不同关系；其三，改进"
     "种子方法，例如使用多粒种子、迭代传播或吸收马尔可夫链，并与谱聚类、模块度社区发现做同口径比较；其四，加入随机"
     "标签置换检验、Bootstrap 置信区间以及外部史料核对，把“在这个窗口、这个名单、这个口径下成立”的边界说得更清楚。")

# ================= 参考文献 =================
heading("参考文献")
refs = [
    "[1] Newman M E J. Networks[M]. 2nd ed. Oxford: Oxford University Press, 2018.",
    "[2] 赵京胜, 张丽, 朱巧明, 周国栋. 中文文学作品中的社会网络抽取与分析[J]. 中文信息学报, 2017, 31(2): 99–106.",
    "[3] Mihalcea R, Tarau P. TextRank: Bringing order into texts[C]//Proceedings of the 2004 Conference on Empirical Methods in Natural Language Processing. 2004: 404–411.",
    "[4] Brin S, Page L. The anatomy of a large-scale hypertextual web search engine[J]. Computer Networks, 1998, 30(1–7): 107–117.",
    "[5] Shi J, Malik J. Normalized cuts and image segmentation[J]. IEEE Transactions on Pattern Analysis and Machine Intelligence, 2000, 22(8): 888–905.",
    "[6] 罗贯中. 三国演义[EB/OL]. https://github.com/tennessine/corpus, 2026-12-17.",
    "[7] 同济大学数学系. 工程数学 线性代数[M]. 6 版. 北京: 高等教育出版社, 2014.",
    "[8] Golub G H, Van Loan C F. Matrix Computations[M]. 4th ed. Baltimore: Johns Hopkins University Press, 2013.",
]
for ref in refs:
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.left_indent = Cm(0.75)
    pf.first_line_indent = Cm(-0.75)
    pf.line_spacing = 1.08
    pf.space_after = Pt(0.5)
    r = p.add_run(ref)
    set_run(r, size=9.5, cn="宋体")

# ================= 文献引用说明 =================
heading("文献引用说明")
para("正文按出现顺序用方括号编号 [1]–[8]，与上列参考文献一一对应，未引用未列出的文献。来源分四类：领域期刊[2]、"
     "方法原始论文[3,4,5]、教材与专著[1,7,8]、公开文本数据[6]。[1] 用于社会网络与中心性的背景；[2] 说明中文文学"
     "作品共现网络的已有做法；[3] 是 TextRank；[4] 是 PageRank 原始出处；[5] 是谱聚类与归一化割；[6] 是本文语料"
     "来源；[7][8] 用于特征值定义与数值计算的基础表述。", after=2)
para("书目信息（作者、题名、刊名/出版社、年、卷期、页码）按公开信息逐条核对；正文没有使用维基百科作引用来源，"
     "网络博客和技术文章只用于查重线索。数据和结果均由本文程序完成，参考文献只提供方法来源与背景。", after=2)

# ================= AI 使用报告 =================
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.page_break_before = True
p.paragraph_format.space_after = Pt(10)
r = p.add_run("AI 使用报告"); set_run(r, size=16, bold=True, cn="黑体")
para("本项目在以下环节使用了 AI 工具辅助：查阅资料时的线索整理、文本清洗、Python 脚本的编写与调试、图表绘制、文字表达润色以及"
     "若干概念表述的核对。研究问题、人物表与别名字典、分段窗口的设置、种子人物（刘备、曹操、孙权）的选择、评价口径"
     "以及全部结论由作者讨论决定；文中所有数字均由程序在本地数据上实际运行得到，并与运行输出逐项核对。AI 生成的内容"
     "可能有错，凡有疑义以程序输出、原文和教材为准，文责由作者承担。")
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
p.paragraph_format.space_before = Pt(18)
r = p.add_run("报告人：赵禹昂、余昊橙　　2026 年 12 月 26 日"); set_run(r, size=12, cn="宋体")

# 页脚页码
footer = sec.footer
fp = footer.paragraphs[0]
fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = fp.add_run("第 "); set_run(run, size=9, cn="宋体")
f1 = OxmlElement("w:fldChar"); f1.set(qn("w:fldCharType"), "begin")
it = OxmlElement("w:instrText"); it.text = "PAGE"
f2 = OxmlElement("w:fldChar"); f2.set(qn("w:fldCharType"), "end")
r2 = fp.add_run(); r2._r.append(f1); r2._r.append(it); r2._r.append(f2)
run = fp.add_run(" 页"); set_run(run, size=9, cn="宋体")

doc.save(OUT)
print("saved", OUT, os.path.getsize(OUT))
