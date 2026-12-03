#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成「投稿系统逐字段照贴包」—— 从 Word 稿里**程序化抽取**，不用手抄。

════ 为什么要有这个（2026-12-02）════
`投稿上传操作单_2026-12-01.md` 已经把 40+ 字段写成表格，但那些长段落
（Availability of data and materials / Authors' contributions / Use of AI tools /
Availability of tools and software ≈ 250+190+词）**必须回 Word 稿里翻**——
Word 稿 197 段，要按标题找 → 复制 → 切到投稿系统 → 粘。找错一段就贴错一段，
且贴错了**投稿系统不会报错**（内容是自由文本），只能等编辑发现。
🔴 这就是投稿这 30 天卡在「准备完毕但没投出去」的高摩擦点之一：
不是不会投，是**每次都要翻 5 段长文**。

本脚本把这 5 段 + Abstract + Keywords + Title **一次性抽成一个可整段复制的文件**，
用户打开投稿系统 → 逐段复制 → 粘贴 → 完事。

🔴 铁律 2 的变体：**权威值只能取一处**。
  - Title  → `code/zenodo_metadata.json` 的 `title`（唯一权威源）
  - 其余   → Word 稿段落（唯一权威源）
  - 写出的贴包必须与 Word 稿**逐字节一致** → 脚本自检（不一致就不产出）

用法：
    E:/Python313/python.exe 02_旗舰项目/medical-ai-flagship/code/build_field_pack.py
"""
import json
import re
import sys
from pathlib import Path

# 权威词数口径（与稿件标题页、与 abstract_wordcount.py 同一套正则）
sys.path.insert(0, str(Path(__file__).resolve().parent))
from abstract_wordcount import _words as count_words  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent              # medical-ai-flagship/
PROJ = ROOT.parent               # 02_旗舰项目/
OUT = PROJ / "output" / "投稿字段照贴包_2026-12-02.md"

DOCX = PROJ / "output" / "medical-ai-flagship_manuscript_BMC_2026-12-01_B模式.docx"
META = ROOT / "code" / "zenodo_metadata.json"
COVER = ROOT / "docs" / "论文CoverLetter_v1.md"

# Word 稿里 Declarations 段的字段名 → 投稿系统字段名
DECL_MAP = [
    ("Ethics approval and consent to participate", "Ethics approval and consent to participate"),
    ("Consent for publication", "Consent for publication"),
    ("Competing interests", "Competing interests"),
    ("Funding", "Funding"),
    ("Authors' contributions", "Authors' contributions"),
    ("Acknowledgements", "Acknowledgements"),
    ("Availability of data and materials", "Availability of data and materials"),
    ("Use of AI tools", "Use of AI tools"),
    ("Availability of tools and software", "Availability of tools and software"),
]


def load_paragraphs() -> list[str]:
    from docx import Document
    doc = Document(str(DOCX))
    return [p.text.strip() for p in doc.paragraphs if p.text.strip()]


def find_section(ps: list[str], heading: str, stop_headings: tuple[str, ...]) -> str:
    """取 Word 稿里某标题下的正文（到下一个顶级标题为止）。"""
    try:
        i = ps.index(heading)
    except ValueError:
        raise SystemExit(f"❌ Word 稿里找不到标题：{heading!r}")
    out = []
    for t in ps[i + 1:]:
        if t in stop_headings:
            break
        out.append(t)
    return "\n".join(out).strip()


def extract_cover_body(path: Path) -> str:
    """只取 Cover Letter 的**英文正文段**（## Cover Letter（正文，英文，可直接粘贴）
    → 下一个 ## 之前）。

    🔴 不能把整个 md 贴给用户 —— 文件里有中文对照段、写作决策记录、投稿前待补清单，
    整段粘进投稿系统 = 编辑收到一封带 Markdown 标题和中文批注的投稿信。
    """
    txt = path.read_text(encoding="utf-8")
    m = re.search(r"^##\s*Cover Letter（正文，英文，可直接粘贴）\s*$", txt, re.M)
    if not m:
        raise SystemExit(f"❌ 在 {path.name} 里找不到「Cover Letter（正文，英文，可直接粘贴）」段")
    rest = txt[m.end():]
    nxt = re.search(r"^##\s", rest, re.M)
    body = rest[: nxt.start()] if nxt else rest
    body = body.strip()
    if not body:
        raise SystemExit("❌ Cover Letter 正文段是空的")
    # 正文必须是英文为主，且含落款/敬语
    if "Dear Editors" not in body:
        raise SystemExit("❌ Cover Letter 正文段缺少 'Dear Editors' —— 抽错段了")
    return body


def main() -> int:
    if not DOCX.is_file():
        print(f"❌ 找不到 Word 稿：{DOCX}")
        return 2
    ps = load_paragraphs()

    title = json.loads(META.read_text(encoding="utf-8"))["title"]

    # Abstract = Abstract 标题 → Abstract word count 那行之前
    ai = ps.index("Abstract")
    abs_parts: list[str] = []
    for t in ps[ai + 1:]:
        if t.startswith("Abstract word count:"):
            break
        abs_parts.append(t)
    abstract = "\n".join(abs_parts).strip()

    ki = ps.index("Keywords")
    keywords = ps[ki + 1]

    # Declarations 段：到 References 为止
    # 🔴 逐**段**解析（不把全文 join 后跑正则）：Word 稿里每个声明字段正好是一段，
    #    段内可能含冒号（"Availability of data and materials: All three datasets are
    #    publicly available: NIH ChestX-ray14…"）→ 用正则从整段文本里切字段极易切错。
    di = ps.index("Declarations")
    decl_body = ps[di + 1:]
    ri = next(i for i, t in enumerate(decl_body) if t == "References")
    decl_body = decl_body[:ri]

    decls: dict[str, str] = {}
    for para in decl_body:
        if ":" not in para:
            continue
        k, v = para.split(":", 1)
        k = k.strip()
        v = " ".join(v.split())
        if k and v:
            decls.setdefault(k, v)

    for src_name, sys_name in DECL_MAP:
        if src_name not in decls:
            raise SystemExit(f"❌ Declarations 里找不到字段：{src_name!r}")
        if not decls[src_name]:
            raise SystemExit(f"❌ 字段 {src_name!r} 抽出来是空的")

    cover_body = extract_cover_body(COVER)

    # ---------------- 组装 ----------------
    L: list[str] = []
    A = L.append
    A("# 投稿系统 · 逐字段照贴包（2026-12-02）")
    A("")
    A("> 由 `code/build_field_pack.py` **从 Word 稿程序化抽取**生成 —— "
      "值与稿子逐字节一致，不是手抄。")
    A("> 用法：打开投稿系统 → 找到对应字段 → 在本页找到同名小节 → **整段复制** → 粘贴。")
    A("> 每一节之间有 `===== 字段名 =====` 分隔线，复制时不要带分隔线。")
    A("")
    A("🔴 **两处只能你自己填**（工作区查不到，编不出来）：")
    A("- **Corresponding author 邮箱** → 你自己一个能收信的地址（编辑部会验证）")
    A("- Cover Letter 末尾 5 个方括号 `[姓名/单位/通信地址/邮箱/ORCID]` → 手填")
    A("")
    A("---")
    A("")

    def emit(field: str, value: str, note: str = "") -> None:
        A(f"===== {field} =====")
        if note:
            A(f"<!-- {note} -->")
            A("")
        A(value)
        A("")
        A("---")
        A("")

    emit("Article type", "Research Article")
    emit("Title", title, "唯一权威源 = code/zenodo_metadata.json 的 title")
    emit("Abstract", abstract, f"Word 稿 Abstract 段 · 权威口径 {count_words(abstract)} 词（BMC 上限 350）")
    emit("Keywords", keywords, "7 个（BMC 要求 3–10）")
    emit("Authors", "孙浴滇\n"
                     "School of Electronic Information Engineering, Zhongshan College of "
                     "Dalian Medical University, Dalian, China")
    emit("Corresponding author 邮箱", "【手填：你自己的邮箱】")
    emit("Collection", "Artificial Intelligence and quantitative imaging biomarkers for "
                        "precision medicine",
         "专刊截稿 2027-07-20 · 必须在系统里选")
    emit("Cover Letter", cover_body,
         "来自 docs/论文CoverLetter_v1.md · 末尾 5 个方括号要手填")
    for _, sys_name in DECL_MAP:
        emit(sys_name, decls[sys_name])
    emit("Suggested reviewers", "（留空）", "BMC 不强制；学生身份提名单容易引麻烦")
    emit("ORCID", "（有就填，没有留空）", "不影响送审")
    emit("APC 减免", "在 Declarations / Additional Information 里勾选 → "
                     "进到折扣申请页 → **把流程结束页给的链接存进备忘录**",
         "勾选≠提交 · 折扣申请表须在投稿后 14 天内填完提交")

    text = "\n".join(L)

    # ---------------- 自检 ----------------
    fail = 0
    # ① 每段长文都必须非空且有实义
    for name, val in [("Abstract", abstract), ("Keywords", keywords),
                      ("Availability of data and materials",
                       decls["Availability of data and materials"]),
                      ("Use of AI tools", decls["Use of AI tools"]),
                      ("Availability of tools and software",
                       decls["Availability of tools and software"])]:
        if len(val.split()) < 8:
            print(f"❌ {name} 太短（{len(val.split())} 词）→ 抽错了")
            fail += 1
    # ② Abstract 词数必须用**权威口径**（`abstract_wordcount.py` 的 words()），
    #    不用 split() —— split() 把连字符/标点切法不同，会与稿内自述值对不上
    #    （实测 split() 得 343，权威口径得 329；稿件标题页印的是 329）。
    aw = count_words(abstract)
    if not (300 <= aw <= 350):
        print(f"❌ Abstract 词数 {aw} 不在 300–350 区间")
        fail += 1
    # ③ Title 必须与 zenodo_metadata 完全一致
    if title not in text:
        print("❌ Title 与 zenodo_metadata 不一致")
        fail += 1
    # ④ 每个声明段的**完整原文**必须逐字出现在贴包里（防截断）
    for name, _ in DECL_MAP:
        if decls[name] not in text:
            print(f"❌ 声明段 {name} 未完整写入贴包")
            fail += 1
    # ④b Abstract 必须与 Word 稿逐字一致（防粘贴时截断）
    if abstract not in text:
        print("❌ Abstract 未逐字写入贴包")
        fail += 1
    # ⑤ 贴包里不能出现未替换的占位（除了明确标注要手填的两处）
    for bad in ("__DATA__", "__DATE__", "None.", "TODO"):
        if bad in text and bad != "None.":
            print(f"❌ 贴包里残留 {bad}")
            fail += 1
    # ⑥ Cover Letter 必须含 5 个待手填方括号，且**不得**含中文对照/决策记录/待补清单
    n_br = cover_body.count("[")
    if n_br < 5:
        print(f"❌ Cover Letter 只有 {n_br} 个方括号（预期 5 个待手填位）")
        fail += 1
    for marker in ("中文对照", "写作决策记录", "投稿前待补清单", "目标期刊"):
        if marker in cover_body:
            print(f"❌ Cover Letter 正文里混进了「{marker}」段 → 整段贴出去会出事")
            fail += 1
    if "Dear Editors" not in cover_body:
        print("❌ Cover Letter 正文缺 'Dear Editors'")
        fail += 1
    # ⑦ 所有 DECL_MAP 字段都要出现在贴包里
    for field in [n for _, n in DECL_MAP] + ["Abstract", "Keywords", "Title", "Cover Letter"]:
        if f"===== {field} =====" not in text:
            print(f"❌ 贴包缺少字段 {field}")
            fail += 1

    if fail:
        print(f"\n❌ {fail} 项自检失败 —— 不产出贴包")
        return 3

    OUT.write_text(text, encoding="utf-8")
    print(f"✅ 已生成：{OUT.name}  ({OUT.stat().st_size // 1024} KB)")
    print(f"   字段数：{len(DECL_MAP) + 8}（含 2 处手填）")
    print(f"   Abstract {aw} 词 ｜ Title 与 zenodo_metadata 一致 ｜ 9 段声明逐字完整")
    return 0


if __name__ == "__main__":
    sys.exit(main())
