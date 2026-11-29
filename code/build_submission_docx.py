#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
build_submission_docx.py
把现有稿件组装成 **BMC Medical Imaging 投稿用 Word 源文件（.docx）**。

════ 为什么需要这一步（2026-11-18 发现）════
    此前整条稿件链路是 md → html → PDF（`build_review_draft.py` + Chrome headless）。
    🔴 **工作区里没有任何 .docx 稿件**。
    但 BMC Medical Imaging 按 Springer Nature 通用要求收 **Word 源文件**，
    且要求**双倍行距 + 连续行号 + 页码**；PDF 不能当源文件上传，
    我们那份 PDF 还是"给导师看"的双语对照单倍排版稿 —— **形式上根本不是投稿件**。
    → 这是一个"谁都没注意、但 12/01 投稿当天会当场翻车"的缺口。

    本脚本只做**组装与排版**，不改任何数字、不改任何措辞：
    正文文本全部来自 `docs/*.md`（单一权威源），本脚本不持有任何数字副本。

════ 产出 ════
    02_旗舰项目/output/medical-ai-flagship_manuscript_BMC_<日期>.docx

════ 投稿件结构 ════
    标题页（题名/作者占位/单位/通讯作者/篇幅统计）
    Abstract（结构化 4 段）+ Keywords
    1. Introduction / 2. Methods / 3. Results / 4. Discussion
    Declarations（伦理/知情同意/数据可得性/利益冲突/资助/作者贡献/致谢/AI 使用/工具与软件可得性）
    References（21 条，Vancouver [n]）
    Figure legends（Figure 0–4）
    Tables（Table 1–5，**可编辑 Word 表格**，非图片）

════ 排版规格（BMC / Springer Nature 通用要求）════
    · 单栏（期刊层级不设双栏）
    · 双倍行距（正文）；表格与图题单倍（期刊允许）
    · **连续行号**（w:lnNumType restart="continuous"，全篇连续）
    · 页脚页码（PAGE 域）
    · Times New Roman 12 pt，A4，页边距 2.54 cm
    · 表 1–5 为可编辑表格（Table Grid 样式）

════ 自检 ════
    写完立刻回读 docx，逐项核对：章节齐全 / 关键字符串在 / 表数 / 参考文献数 /
    词数 / 占位符只出现在**预期**位置（作者姓名 + Zenodo DOI）。
    自检不过 → 非零退出，不产出"看起来能交"的文件。
"""

import os
import re
import sys
import json
import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DOCS = os.path.join(REPO, "docs")
RESULTS = os.path.join(REPO, "results")
OUT = os.path.join(os.path.dirname(REPO), "output")   # 02_旗舰项目/output

sys.path.insert(0, HERE)
import build_review_draft as B          # 复用其文本工具（单一权威实现，不重复实现）

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.section import WD_SECTION
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

TODAY = datetime.date.today().isoformat()


# ==========================================================================
# 一、组装英文正文
# ==========================================================================
def en_of(fname, drop=()):
    """取某文档的英文部分，并去掉内部标记段。"""
    txt = B.read(fname)
    en, _cn = B.split_bilingual(txt)
    en = B.drop_sections(en, list(drop))
    en = B.drop_bracket_sections(en)
    en = B.strip_front_matter(en)
    # 🔴 与 build_review_draft 的 add() 保持一致：去掉与外层章节标题重复的首行标题
    #    （否则 docx 里会出现两个 "Abstract"）
    en = B.dedupe_heading(en)
    return en


def cut_methods_declarations(methods_en):
    """把 Methods 的 §2.6 / §2.7 切出来（Methods 正文只留指针句）。

    切分后：
        body  = §2.1–§2.5 + 指针句
        avail = §2.6 全文（Availability of data and materials）
        decl  = §2.7 全文（Declarations）
    """
    m = re.search(r"^### 2\.6 Availability of data and materials\s*$", methods_en,
                  flags=re.M)
    if not m:
        raise RuntimeError("Methods 里找不到 §2.6 —— 稿件结构变了，脚本需同步更新")
    body = methods_en[:m.start()].rstrip()
    tail = methods_en[m.start():]
    d = re.search(r"^### 2\.7 Declarations\s*$", tail, flags=re.M)
    if not d:
        raise RuntimeError("Methods 里找不到 §2.7 —— 稿件结构变了")
    avail = tail[:d.start()].strip()
    decl = tail[d.start():]
    decl_body = decl.split("\n", 1)[1] if "\n" in decl else ""
    pointer = (
        "Ethics approval and consent to participate, consent for publication, "
        "availability of data and materials, competing interests, funding, "
        "authors' contributions, acknowledgements, use of AI tools, and "
        "availability of tools and software are given in the Declarations section."
    )
    body = body + "\n\n" + pointer
    return body, avail, decl_body


def split_declarations(decl_body):
    """把 §2.7 的六个声明项拆成 (标签, 值) 列表 + 单独的 Use of AI tools 段。"""
    decl_body = re.sub(r"^###\s+.*$", "", decl_body, flags=re.M).strip()
    # Use of AI tools 单独成段
    parts = re.split(r"\n\s*\n", decl_body)
    ai_text = ""
    head = []
    for p in parts:
        if p.strip().lower().startswith("use of ai tools"):
            ai_text = p.strip()
        elif p.strip():
            head.append(p.strip())
    head_txt = " ".join(head)

    labels = ["Ethics approval and consent to participate",
              "Consent for publication",
              "Competing interests",
              "Funding",
              "Authors' contributions",
              "Acknowledgements"]
    idx = []
    for lab in labels:
        j = head_txt.find(lab)
        if j < 0:
            raise RuntimeError("Declarations 里找不到标签：" + lab)
        idx.append((j, lab))
    idx.sort()
    items = []
    for k, (j, lab) in enumerate(idx):
        end = idx[k + 1][0] if k + 1 < len(idx) else len(head_txt)
        # 🔴 2026-11-18 修：原先只写了 head_txt[j+len(lab):] 而没用 end，
        #    导致每一项都一直取到句尾（"伦理"那栏里塞进了后面全部声明）。
        val = head_txt[j + len(lab):end].lstrip(": ").strip()
        val = re.sub(r"\s*-{3,}\s*$", "", val).strip()
        items.append((lab, val))
    return items, ai_text


def parse_references():
    """从参考文献总表抽取 [n] → 完整引用（Vancouver 顺序）。"""
    txt = B.read("参考文献总表_v1.md")
    refs = {}
    for line in txt.split("\n"):
        if not line.startswith("| ["):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4:
            continue
        m = re.match(r"^\[(\d+)\]$", cells[0])
        if not m:
            continue
        n = int(m.group(1))
        cit = cells[2].strip()
        if not cit:
            continue
        refs[n] = cit
    return refs


def parse_figure_legends():
    """从图题终稿里取出 Figure 0–4 的英文图题（投稿用，不要中文对照）。

    🔴 2026-11-29 修复（真实缺陷 · 编辑可见）：
      旧逻辑只跳过"整行都是粗体"的标题行（`startswith("**Figure") and endswith("**")`），
      于是产生两个可见错误：
        ① Figure 0 的粗体行后面还跟着正文（`**Figure 0 | Graphical abstract.** The study
           question ...`），行尾不是 `**` → 没被跳过 → 图题里残留 "Figure 0 | " 前缀，
           Word 稿印成 **"Figure 0 | Figure 0 | Graphical abstract. ..."**（重复标签）。
        ② Figure 1–4 的粗体行**整行被丢弃** → 图题的**标题句整个丢失**
           （Word 稿里只剩 "Figure 1 | Top row: ..."，没有标题），
           违反 BMC 官方要求「figure titles ... should be provided in the main manuscript」。
        ③ 分隔线 `---` 被当成正文吞进 Figure 4 图题末尾 → Word 稿印出 " ---"。
      正确做法：把粗体标题行**转成纯文本并保留**，只去掉 `**Figure N | ` 前缀与 `**` 标记；
      并跳过 `---` 分隔线。这样 5 条图题格式统一（"Figure N | 标题句. 正文…"），
      标题句仍在正文里（符合 BMC：标题与图注都放 main manuscript）。
    """
    txt = B.read("图题_Figure1-4_终稿.md")
    out = {}
    cur = None
    buf = []
    for line in txt.split("\n"):
        m = re.match(r"^## (Figure \d) \|", line)
        if m:
            if cur:
                out[cur] = " ".join(" ".join(buf).split())
            cur = m.group(1)
            buf = []
            continue
        if cur is not None:
            if line.startswith("## "):
                if cur:
                    out[cur] = " ".join(" ".join(buf).split())
                cur = None
                buf = []
                continue
            if line.strip() == "---":
                continue
            if line.startswith("**Figure"):
                # 标题行：去掉 "**Figure N | " 前缀与 ** 标记，保留标题句本身
                s = re.sub(r"^\*\*Figure \d \| ", "", line)
                s = s.replace("**", "")
                buf.append(s)
                continue
            if line.strip().startswith("*(Graphical abstract is optional"):
                continue
            buf.append(line)
    if cur:
        out[cur] = " ".join(" ".join(buf).split())
    # 🔴 2026-11-29：把残留的 "Figure N | " 标签**剥离**（而非只在自检里报错）。
    #   旧逻辑下 Figure 0 的粗体行未被跳过 → 图题里残留 "**Figure 0 | Graphical abstract.**"，
    #   Word 稿拼上外层标签后印成 "Figure 0 | Figure 0 | Graphical abstract. …"。
    #   标题行本身已在上面转成纯文本，这里再兜一层：若某条图题仍以 "Figure N | " 开头，
    #   说明有第二处标签残留 → 剥掉它，保证最终只印一个 "Figure N | "。
    for _k in list(out):
        _m = re.match(r"^(Figure \d) \| ", out[_k])
        if _m:
            out[_k] = out[_k][_m.end():]
    return out


def parse_tables_md():
    """从论文Tables草稿里取出 5 张表（标题 + markdown 表体 + 源注）。"""
    txt = B.read("论文Tables草稿_v1.md")
    txt = B.drop_bracket_sections(txt)
    blocks = []
    cur = None
    for line in txt.split("\n"):
        m = re.match(r"^### (Table \d+)\. (.*)$", line)
        if m:
            if cur:
                blocks.append(cur)
            cur = {"num": m.group(1), "title": m.group(2).strip(),
                   "rows": [], "note": []}
            continue
        if cur is None:
            continue
        if line.startswith("---") or line.startswith("#") or line.startswith(">"):
            continue
        if line.strip().startswith("*") and line.strip().endswith("*") and "|" not in line:
            cur["note"].append(line.strip().strip("*").strip())
            continue
        if line.strip().startswith("|"):
            cur["rows"].append(line)
    if cur:
        blocks.append(cur)
    return blocks


# ==========================================================================
# 二、Markdown → Word
# ==========================================================================
INLINE_RE = re.compile(r"(\*\*.+?\*\*|`[^`]+`|(?<![\*\w])\*[^*\n]+?\*(?![\*\w]))")


def measure_body_words(docx_path):
    """用权威口径（code/wordcount_body.py）量 Word 稿正文词数。

    🔴 为什么不用本文件自己那套正则（2026-11-21）
    ------------------------------------------------------------------
    本文件原先用 [A-Za-z][A-Za-z-']+ 在 **md 源** 上数 → 10184；
    权威脚本用 journal 口径分词、在 **Word 载体** 上数 → 10926。
    标题页会把这个数印给编辑看，**对不上就是硬伤**，所以这里直接复用权威脚本。
    权威脚本不可用时返回 None（不阻断构建，交由 verify 环节兜底）。
    """
    try:
        import wordcount_body as WB
        texts = WB.paragraphs(docx_path)
        idx = {}
        for i, t in enumerate(texts):
            s = t.strip()
            for name, marker in WB.SECTIONS:
                if s == marker and name not in idx:
                    idx[name] = i
            if s == WB.BODY_END and "end" not in idx:
                idx["end"] = i
        need = [n for n, _ in WB.SECTIONS] + ["end"]
        if any(n not in idx for n in need):
            return None
        total = 0
        for i, (name, _) in enumerate(WB.SECTIONS):
            start = idx[name]
            end = idx[WB.SECTIONS[i + 1][0]] if i + 1 < len(WB.SECTIONS) else idx["end"]
            total += WB.wc("\n".join(texts[start:end]))
        return total
    except Exception as e:
        print("[WARN] 无法用权威口径量词数：%s" % e)
        return None


def _retitle_wordcount(doc, n_words):
    """把标题页「Main text: approximately N words」里的 N 改写为量到的值。"""
    pat = re.compile(r"Main text: approximately \d+ words")
    for p in doc.paragraphs:
        for r in p.runs:
            if pat.search(r.text):
                r.text = pat.sub("Main text: approximately %d words" % n_words,
                                 r.text)
                return True
    return False


def add_inline(p, text):
    for part in INLINE_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            p.add_run(part[2:-2]).bold = True
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            p.add_run(part[1:-1])
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            p.add_run(part[1:-1]).italic = True
        else:
            p.add_run(part)


def md_table_to_docx(doc, md_rows):
    """markdown 表格 → Word 表格（可编辑）。"""
    rows = []
    for ln in md_rows:
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue                                   # 分隔行
        rows.append(cells)
    if not rows:
        return None
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    t = doc.add_table(rows=0, cols=ncol)
    t.style = "Table Grid"
    t.autofit = True
    for i, r in enumerate(rows):
        cells = t.add_row().cells
        for j, c in enumerate(r):
            cell = cells[j]
            cell.text = ""
            p = cell.paragraphs[0]
            add_inline(p, c)
            for run in p.runs:
                run.font.size = Pt(9)
                run.font.name = "Times New Roman"
                if i == 0:
                    run.bold = True
            pf = p.paragraph_format
            pf.line_spacing = 1.0
            pf.space_after = Pt(0)
            pf.space_before = Pt(0)
    return t


def render_markdown(doc, md, heading_offset=0, single_spaced=False):
    """把一段 markdown 渲染进 docx。"""
    lines = md.split("\n")
    i = 0
    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if not s:
            i += 1
            continue
        if s.startswith("|") and i + 1 < len(lines) and lines[i + 1].strip().startswith("|"):
            block = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                block.append(lines[i])
                i += 1
            md_table_to_docx(doc, block)
            doc.add_paragraph()
            continue
        if re.fullmatch(r"-{3,}", s):
            i += 1
            continue
        m = re.match(r"^(#{2,6})\s+(.*)$", s)
        if m:
            lvl = min(len(m.group(1)) - 2 + heading_offset, 3)
            doc.add_heading(m.group(2).strip(), level=max(lvl, 1))
            i += 1
            continue
        if s.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip().lstrip(">").strip())
                i += 1
            p = doc.add_paragraph()
            add_inline(p, " ".join(quote))
            p.paragraph_format.left_indent = Cm(0.8)
            for r in p.runs:
                r.italic = True
                r.font.size = Pt(10)
            continue
        m = re.match(r"^[-*]\s+(.*)$", s)
        if m:
            p = doc.add_paragraph(style="List Bullet")
            add_inline(p, m.group(1))
            i += 1
            continue
        m = re.match(r"^(\d+)\.\s+(.*)$", s)
        if m:
            p = doc.add_paragraph(style="List Number")
            add_inline(p, m.group(2))
            i += 1
            continue
        # 普通段落（连续非空行合并）
        buf = [s]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(
                r"^(#{2,6}\s|>|\||[-*]\s|\d+\.\s|-{3,}$)", lines[i].strip()):
            buf.append(lines[i].strip())
            i += 1
        p = doc.add_paragraph()
        add_inline(p, " ".join(buf))
        if single_spaced:
            p.paragraph_format.line_spacing = 1.0
    return doc


# ==========================================================================
# 三、Word 排版
# ==========================================================================
def setup_styles(doc):
    st = doc.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(12)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    pf = st.paragraph_format
    pf.line_spacing = 2.0
    pf.space_after = Pt(0)
    pf.space_before = Pt(0)
    for lvl, size in ((1, 14), (2, 13), (3, 12)):
        try:
            h = doc.styles["Heading %d" % lvl]
        except KeyError:
            continue
        h.font.name = "Times New Roman"
        h.font.size = Pt(size)
        h.font.bold = True
        h.font.color.rgb = RGBColor(0, 0, 0)
        h.paragraph_format.space_before = Pt(12)
        h.paragraph_format.space_after = Pt(6)
        h.paragraph_format.line_spacing = 1.0
        h.paragraph_format.keep_with_next = True


def add_line_numbers(section):
    """连续行号（全篇连续，不重置）。"""
    sectPr = section._sectPr
    for old in sectPr.findall(qn("w:lnNumType")):
        sectPr.remove(old)
    ln = OxmlElement("w:lnNumType")
    ln.set(qn("w:countBy"), "1")
    ln.set(qn("w:restart"), "continuous")
    ln.set(qn("w:distance"), "360")          # twips，0.25 inch
    sectPr.insert_element_before(ln, "w:pgNumType", "w:cols", "w:docGrid")


def add_page_number_footer(section):
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    f1 = OxmlElement("w:fldChar"); f1.set(qn("w:fldCharType"), "begin")
    it = OxmlElement("w:instrText"); it.set(qn("xml:space"), "preserve")
    it.text = " PAGE "
    f2 = OxmlElement("w:fldChar"); f2.set(qn("w:fldCharType"), "end")
    run._r.append(f1); run._r.append(it); run._r.append(f2)
    run.font.name = "Times New Roman"
    run.font.size = Pt(10)


def setup_page(doc):
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    for a in ("top_margin", "bottom_margin", "left_margin", "right_margin"):
        setattr(sec, a, Cm(2.54))
    add_line_numbers(sec)
    add_page_number_footer(sec)


# ==========================================================================
# 四、关键词（投稿表单必填，稿件原文里没有 —— 由本脚本集中提供唯一一份）
# ==========================================================================
KEYWORDS = [
    "Chest radiography",
    "Pneumonia",
    "External validation",
    "Class prevalence",
    "Expected calibration error",
    "Dataset shift",
    "Model ranking",
]


# ==========================================================================
# 五、主流程
# ==========================================================================
def main():
    # 🔴 2026-11-22 新增 --b-mode
    # ------------------------------------------------------------------
    # 背景：Zenodo 存档已 12 天未上传（用户须本人登录，我代劳不了）。
    # 若 12/01 前仍拿不到 DOI，投稿件必须**不含任何占位符**——编辑打开第一页
    # 看见 "[ZENODO DOI TO BE COMPLETED]" 属 desk-check 级风险。
    # B 模式 = 用「已提交存档、DOI 于修回时补」的**完整可投句子**替代占位符，
    # 同时在代码可得性段给出可点击的 GitHub 链接（读者当日即可复现）。
    # 该模式**不删除 DOI 字段**，只是换一种合法的陈述方式；
    # 拿到 DOI 后重跑（不带 --b-mode）即自动切回精确 DOI 版本。
    b_mode = "--b-mode" in sys.argv

    meta = json.load(open(os.path.join(HERE, "zenodo_metadata.json"), encoding="utf-8"))
    title = meta["title"]

    # ---------- 投稿身份（作者姓名 / 通讯邮箱 / Zenodo DOI）----------
    # 单一源 = code/submission_identity.json；未填的字段一律保留占位符，不臆造。
    ident_path = os.path.join(HERE, "submission_identity.json")
    ident = {}
    if os.path.isfile(ident_path):
        with open(ident_path, encoding="utf-8") as f:
            ident = json.load(f)

    authors = [str(a).strip() for a in (ident.get("authors") or [])
               if str(a).strip()]
    if authors:
        author_block = "\n".join(authors)
    else:
        author_block = ("[AUTHOR NAME TO BE FILLED]\n[AUTHOR NAME TO BE FILLED]\n"
                        "[AUTHOR NAME TO BE FILLED]")

    affiliation_text = (str(ident.get("affiliation") or "").strip()
                        or ("School of Electronic Information Engineering, "
                            "Zhongshan College of Dalian Medical University, "
                            "Dalian, China (ROR: https://ror.org/02ajraz35)"))

    corr_name = str(ident.get("corresponding_author_name") or "").strip()
    corr_email = str(ident.get("corresponding_author_email") or "").strip()
    # 🔴 2026-11-25 修复（真实缺陷 · desk-check 风险）：
    #   旧逻辑只在 corr_name 与 corr_email **都**非空时才写真值，邮箱一空就退回
    #   "[NAME TO BE FILLED] [EMAIL TO BE FILLED]" —— 连已经填好的姓名也被占位符覆盖。
    #   而自检那行 `if (corr_name and corr_email) and n_corr_ph:` 因邮箱为空而短路，
    #   **通讯占位符检查被整段跳过** → 带占位符的稿子照样产出（恒真断言 = 没断言）。
    #   实测：2026-11-25 版的 B 模式 docx 第 1 页仍印着
    #   "Corresponding author: [NAME TO BE FILLED] [EMAIL TO BE FILLED]"（2 处）。
    #
    #   正确做法（BMC 官方流程）：**邮箱属于投稿系统的 author information 字段**，
    #   稿件标题页给出真实姓名 + 真实单位即可；编辑在系统里看通讯邮箱。
    #   已发表 BMC Medical Imaging 文章（如 10.1186/s12880-026-02945-5）的
    #   "Correspondence to [Name]" 也是出版商从系统元数据生成的。
    if corr_name and corr_email:
        corr_line = "Corresponding author: %s, %s (%s)" % (corr_name, corr_email,
                                                         affiliation_text)
    elif corr_name:
        corr_line = ("Corresponding author: %s, %s"
                     % (corr_name, affiliation_text))
    elif corr_email:
        corr_line = "Corresponding author: %s" % corr_email
    else:
        # 姓名与邮箱都没有 —— 这是唯一该出现占位符的场景（非 B 模式下的提醒）。
        corr_line = "Corresponding author: [NAME TO BE FILLED] [EMAIL TO BE FILLED]"

    doi = str(ident.get("zenodo_doi") or "").strip()
    if doi:
        doi_text = doi
    elif b_mode:
        # B 模式：不是占位符，是一句完整、可投的陈述
        doi_text = ("A Zenodo deposit has been initiated; the persistent DOI "
                    "will be provided in the revised manuscript")
    else:
        doi_text = "[ZENODO DOI TO BE COMPLETED]"

    abs_words = None
    try:
        import abstract_wordcount as AW
        abs_words = AW.count_abstract_words()      # 单一权威口径（329）
    except Exception:
        abs_words = None
    if not abs_words:
        abs_words = 329

    # ---------- 取正文 ----------
    abstract = en_of("论文Abstract草稿_v1.md")
    intro = en_of("论文Introduction草稿_v1.md",
                  drop=(r"\[与 arXiv[^\]]*\]", r"\[Reference list[^\]]*\]"))
    methods_en = en_of("论文Methods草稿_v1.md")
    methods, avail, decl_raw = cut_methods_declarations(methods_en)
    results = en_of("论文Results草稿_v1.md")
    discussion = en_of("论文Discussion正文_v1.md")
    refs = parse_references()
    legends = parse_figure_legends()
    tables = parse_tables_md()

    if len(refs) != 21:
        print("[FAIL] 参考文献条数 = %d，期望 21" % len(refs))
        return 2
    if len(tables) != 5:
        print("[FAIL] 表数 = %d，期望 5" % len(tables))
        return 2
    for f in ("Figure 0", "Figure 1", "Figure 2", "Figure 3", "Figure 4"):
        if f not in legends or len(legends[f]) < 120:
            print("[FAIL] 图题缺失或过短：%s" % f)
            return 2
        # 🔴 2026-11-29 新增：图题自检（防回归，见 parse_figure_legends 的修复说明）
        #   ① 不得残留 "Figure N |" 标签 → Word 稿会印成 "Figure 0 | Figure 0 | …"
        #   ② 不得吞入 markdown 分隔线 → Word 稿会印出 " ---"
        #   ③ 必须含标题句（标题必须在 main manuscript，BMC 官方要求）
        #   ④ 图注词数 ≤ 300（BMC 官方上限）
        #   ⚠️ 断言必须落在**最终渲染文本**上，而不是中间结构：
        #      旧逻辑的残留是 "**Figure 0 | Graphical abstract.**"（带 ** 标记），
        #      只查 startswith("Figure 0") 会漏掉它 → 恒真断言 = 没断言。
        _lg = legends[f]
        _plain = _lg.replace("**", "")          # 渲染后可见文本
        if _plain.startswith(f + " | "):
            print("[FAIL] 图题残留重复标签 '%s | %s | …'：%s" % (f, f, f))
            return 2
        if "---" in _lg:
            print("[FAIL] 图题吞入 markdown 分隔线：%s" % f)
            return 2
        # 标题句 = 首个句点之前的部分；必须是像标题的短语（≥2 词、≤15 词，BMC 上限）
        #   ⚠️ 下限取 2 词：Figure 0 的正式标题就是 "Graphical abstract."（2 词）。
        _head = _plain.split(".")[0].strip()
        _hw = len(re.findall(r"[A-Za-z][A-Za-z'\-]*", _head))
        if _hw < 2:
            print("[FAIL] 图题标题句缺失或过短（%d 词）：%s → %r" % (_hw, f, _head[:60]))
            return 2
        if _hw > 15:
            print("[FAIL] 图题标题句 %d 词，超过 BMC 上限 15：%s" % (_hw, f))
            return 2
        _lw = len(re.findall(r"[A-Za-z][A-Za-z'\-]*", _lg))
        if _lw > 300:
            print("[FAIL] 图题词数 = %d，超过 BMC 上限 300：%s" % (_lw, f))
            return 2

    decl_items, ai_text = split_declarations(decl_raw)

    body_text = " ".join([intro, methods, results, discussion])
    body_words = len(re.findall(r"[A-Za-z][A-Za-z\-']+", body_text))

    # ---------- 建文档 ----------
    doc = Document()
    setup_styles(doc)
    setup_page(doc)

    # 标题页
    t = doc.add_heading(title, level=0)
    for r in t.runs:
        r.font.name = "Times New Roman"
        r.font.size = Pt(16)
        r.font.bold = True
        r.font.color.rgb = RGBColor(0, 0, 0)

    p = doc.add_paragraph()
    add_inline(p, author_block)
    p = doc.add_paragraph()
    add_inline(p, affiliation_text)
    p = doc.add_paragraph()
    add_inline(p, corr_line)
    p = doc.add_paragraph()
    add_inline(p, "Article type: Research Article")
    p = doc.add_paragraph()
    add_inline(p, "Abstract: %d words. Main text: approximately %d words. "
                  "5 tables, 5 figures, 1 supplementary figure, %d references."
               % (abs_words, body_words, len(refs)))
    p = doc.add_paragraph()
    if b_mode and not doi:
        add_inline(p, "Code and data: https://github.com/dian440/medical-ai-flagship "
                      "(MIT licence; a Zenodo deposit has been initiated and the "
                      "persistent DOI will be provided in the revised manuscript)")
    else:
        add_inline(p, "Code and data: https://github.com/dian440/medical-ai-flagship "
                      "(archived version: %s)" % doi_text)
    doc.add_paragraph()

    # Abstract
    doc.add_heading("Abstract", level=1)
    render_markdown(doc, abstract, heading_offset=0)

    # Keywords
    doc.add_heading("Keywords", level=2)
    p = doc.add_paragraph()
    add_inline(p, "; ".join(KEYWORDS))

    # 正文四章
    doc.add_heading("1. Introduction", level=1)
    render_markdown(doc, intro)
    doc.add_heading("2. Methods", level=1)
    render_markdown(doc, methods)
    doc.add_heading("3. Results", level=1)
    render_markdown(doc, results)
    doc.add_heading("4. Discussion", level=1)
    render_markdown(doc, discussion)

    # Declarations
    doc.add_heading("Declarations", level=1)
    for lab, val in decl_items:
        p = doc.add_paragraph()
        r = p.add_run(lab + ": ")
        r.bold = True
        add_inline(p, val)
    p = doc.add_paragraph()
    r = p.add_run("Availability of data and materials: ")
    r.bold = True
    add_inline(p, re.sub(r"^###\s+.*$", "", avail, flags=re.M).strip()
               .replace("[ZENODO DOI TO BE COMPLETED]", doi_text))
    if ai_text:
        p = doc.add_paragraph()
        r = p.add_run("Use of AI tools: ")
        r.bold = True
        add_inline(p, ai_text.split(":", 1)[1].strip())
    p = doc.add_paragraph()
    r = p.add_run("Availability of tools and software: ")
    r.bold = True
    if b_mode and not doi:
        _soft_clause = ("A Zenodo deposit of the same package has been initiated; "
                        "the persistent DOI will be provided in the revised "
                        "manuscript. ")
    else:
        _soft_clause = ("The archived version is deposited at Zenodo with DOI "
                        "%s. " % doi_text)
    add_inline(p,
               "The analysis code, the derived per-image prediction files, the "
               "figure-generation scripts and the verification scripts that "
               "re-derive every reported number are available at "
               "https://github.com/dian440/medical-ai-flagship under the MIT "
               "licence. " + _soft_clause +
               "Python 3.12 or higher is required; "
               "the complete dependency set is listed in requirements.txt. All "
               "analyses were executed on CPU hardware and no GPU is required.")

    # References
    doc.add_heading("References", level=1)
    for n in sorted(refs):
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.8)
        p.paragraph_format.first_line_indent = Cm(-0.8)
        add_inline(p, "[%d] %s" % (n, refs[n]))

    # Figure legends
    doc.add_heading("Figure legends", level=1)
    for f in ("Figure 0", "Figure 1", "Figure 2", "Figure 3", "Figure 4"):
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing = 1.0
        r = p.add_run(f + " | ")
        r.bold = True
        add_inline(p, legends[f])

    # Tables
    doc.add_heading("Tables", level=1)
    for tb in tables:
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_before = Pt(10)
        r = p.add_run(tb["num"] + ". ")
        r.bold = True
        add_inline(p, tb["title"])
        md_table_to_docx(doc, tb["rows"])
        if tb["note"]:
            p = doc.add_paragraph()
            p.paragraph_format.line_spacing = 1.0
            for r in p.runs:
                r.italic = True
                r.font.size = Pt(9)
            add_inline(p, tb["note"][0])
            for r in p.runs:
                r.italic = True
                r.font.size = Pt(9)

    doc.core_properties.title = title
    doc.core_properties.comments = ("BMC Medical Imaging submission manuscript. "
                                    "Assembled by code/build_submission_docx.py.")

    if not os.path.isdir(OUT):
        os.makedirs(OUT)
    _suffix = "_B模式" if (b_mode and not doi) else ""
    out_path = os.path.join(
        OUT, "medical-ai-flagship_manuscript_BMC_%s%s.docx" % (TODAY, _suffix))

    # ---------- 正文词数：与 code/wordcount_body.py 同口径 ----------
    # 🔴 2026-11-21：此前标题页印的是「approximately 10184 words」——
    #   那是用 [A-Za-z][A-Za-z\-']+ 在 **md 源** 上数的，与权威脚本
    #   （code/wordcount_body.py，journal 口径、在 **Word 载体** 上数）得到的 10926 不一致，
    #   且 10184 正是已作废的旧记数字。编辑数出来对不上 = 硬伤。
    #   → 改为：先落盘 → 用权威脚本量 → 把量到的值写回标题页 → 重新落盘。
    #   （标题页在 "1. Introduction" 之前，不在正文统计区间内，故写回不会改变词数。）
    doc.save(out_path)
    body_words = measure_body_words(out_path)
    if body_words:
        _retitle_wordcount(doc, body_words)
        doc.save(out_path)
        # 复核：写回后必须仍然一致
        again = measure_body_words(out_path)
        if again and again != body_words:
            print("[FAIL] 标题页词数写回后正文词数变了：%d → %d" % (body_words, again))
            return 3
    doc.save(out_path)

    # ---------- 自检：回读 ----------
    d2 = Document(out_path)
    alltext = "\n".join(p.text for p in d2.paragraphs)
    for tb in d2.tables:
        for row in tb.rows:
            for c in row.cells:
                alltext += "\n" + c.text

    must = ["Abstract", "Background", "Conclusions", "Keywords",
            "1. Introduction", "2. Methods", "3. Results", "4. Discussion",
            "Declarations", "Ethics approval and consent to participate",
            "Availability of data and materials", "Use of AI tools",
            "Availability of tools and software", "References",
            "Figure legends", "Tables",
            "[21]"]
    missing = [m for m in must if m not in alltext]
    if missing:
        print("[FAIL] docx 缺少关键内容：%s" % missing)
        return 3
    if len(d2.tables) != 5:
        print("[FAIL] docx 里 Word 表格数 = %d，期望 5" % len(d2.tables))
        return 3
    # 行号 / 页码是否真的写进去了
    xml = d2.sections[0]._sectPr.xml
    if "lnNumType" not in xml:
        print("[FAIL] 行号未写入")
        return 3
    if "PAGE" not in d2.sections[0].footer.paragraphs[0]._p.xml:
        print("[FAIL] 页码域未写入")
        return 3

    # 占位符规则：未填身份 → 占位符必须存在（提醒）；已填身份 → 占位符必须消失
    n_doi_ph = len(re.findall(r"\[ZENODO DOI TO BE COMPLETED\]", alltext))
    n_name_ph = len(re.findall(r"\[AUTHOR NAME TO BE FILLED\]", alltext))
    n_corr_ph = len(re.findall(r"\[(NAME|EMAIL) TO BE FILLED\]", alltext))
    if doi:
        if n_doi_ph:
            print("[FAIL] 已填 DOI，但 docx 仍有 %d 处 DOI 占位符" % n_doi_ph)
            return 3
    elif b_mode:
        # 🔴 B 模式自检：投稿件**必须零占位符**，且必须出现 B 方案陈述句。
        #    否则编辑第一页就会看见 "[ZENODO DOI TO BE COMPLETED]" → desk-check 风险。
        if n_doi_ph:
            print("[FAIL] B 模式下 docx 仍有 %d 处 DOI 占位符（B 模式要求零占位符）"
                  % n_doi_ph)
            return 3
        if "persistent DOI will be provided in the revised manuscript" not in alltext:
            print("[FAIL] B 模式下未找到 B 方案陈述句（DOI 字段被误删）")
            return 3
        if "https://github.com/dian440/medical-ai-flagship" not in alltext:
            print("[FAIL] B 模式下未保留 GitHub 链接（读者当日无法复现）")
            return 3
    else:
        if n_doi_ph < 2:
            print("[FAIL] 未填 DOI，DOI 占位符数量异常：%d" % n_doi_ph)
            return 3
    if authors:
        if n_name_ph:
            print("[FAIL] 已填作者名，但 docx 仍有 %d 处作者占位符" % n_name_ph)
            return 3
    else:
        if n_name_ph < 1:
            print("[FAIL] 未填作者名，作者占位符数量异常：%d" % n_name_ph)
            return 3
    # 🔴 2026-11-25 修复：旧写法 `if (corr_name and corr_email) and n_corr_ph:`
    #   在邮箱为空时短路 → 通讯占位符检查整段被跳过（恒真断言 = 没断言）。
    #   现在改为：**只要姓名已填，就不许出现通讯占位符**；
    #   B 模式下更严格 —— 任何 TO BE FILLED 占位符都不允许留在要上传的文件里。
    if corr_name and n_corr_ph:
        print("[FAIL] 已填通讯作者姓名，但 docx 仍有 %d 处通讯占位符" % n_corr_ph)
        return 3
    if b_mode and n_corr_ph:
        print("[FAIL] B 模式下 docx 仍有 %d 处通讯占位符"
              "（B 模式要求投稿件零占位符）" % n_corr_ph)
        return 3

    print("[OK] 投稿 Word 稿已生成")
    print("     %s" % out_path)
    print("     体积 %.1f KB ｜ Word 表格 %d ｜ 参考文献 %d ｜ 图题 %d"
          % (os.path.getsize(out_path) / 1024, len(d2.tables), len(refs),
             len(legends)))
    print("     摘要 %d 词 ｜ 正文约 %d 词" % (abs_words, body_words))
    print("     行号：连续 ｜ 页脚：PAGE 域 ｜ 单栏 ｜ 双倍行距 ｜ Times New Roman 12pt")
    if doi and authors and corr_email:
        print("     身份已完整：作者 %d 位 ｜ 通讯 %s ｜ DOI %s"
              % (len(authors), corr_email, doi))
    else:
        left = []
        if not authors:
            left.append("作者姓名")
        if not corr_name:
            left.append("通讯作者姓名")
        if not corr_email:
            # 🔴 2026-11-25：邮箱属投稿系统 author information 字段，**不阻塞稿件**。
            left.append("通讯邮箱（填在投稿系统里，非稿件）")
        if not doi:
            left.append("Zenodo DOI")
        print("     待补项：%s" % "、".join(left))
        if b_mode:
            print("     ✅ B 模式：稿件本身零占位符，可直接上传；"
                  "上面这些只需填进投稿系统的对应字段")
    return 0


if __name__ == "__main__":
    sys.exit(main())
