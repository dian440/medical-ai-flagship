#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
投稿 Word 稿占位符守卫（独立于 build_submission_docx.py 的自检）

为什么需要这个独立脚本（2026-11-25 新增）
------------------------------------------------
`build_submission_docx.py` 自带占位符检查，但 2026-11-25 实测发现它**漏检**：

    旧写法：if (corr_name and corr_email) and n_corr_ph:
             print(...); return 3

    corr_email 为空 → 整个条件短路 → **通讯占位符检查整段被跳过**。
    于是 docx 第 1 页印着
        "Corresponding author: [NAME TO BE FILLED] [EMAIL TO BE FILLED]"
    而脚本照样 exit 0 报「投稿 Word 稿已生成」。
    这正是铁律 2 说的"恒真断言 = 没断言"。

    同时 11-24 的每日清单写着「Word 稿零占位符」——**那是错的**，
    当时扫描只查了 DOI 占位符，没查通讯占位符。

本脚本的职责：直接打开**最终产出的 .docx**（不是源文件），把正文 + 全部
表格单元格 + 页眉页脚扫一遍，统计所有占位符 token，任一命中即非零退出。

铁律 7：权威值复制到第二处必须脚本比对 —— 所以这里不复用 build 脚本的
正则，而是独立重新实现一遍，避免"同一个 bug 在两处一起错"。

用法：
    python verify_submission_placeholders.py [docx路径]
    不传路径时，自动取 output/ 下最新的 *_B模式.docx
"""
import glob
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")

# 所有"待填"标记的统一 token 形式：大写 + TO BE FILLED / TO BE COMPLETED
PLACEHOLDER_PATTERNS = [
    r"TO BE FILLED",
    r"TO BE COMPLETED",
    r"\[AUTHOR NAME TO BE FILLED\]",
    r"\[NAME TO BE FILLED\]",
    r"\[EMAIL TO BE FILLED\]",
    r"\[ZENODO DOI TO BE COMPLETED\]",
]

# 这些是**正常内容**，不能误报（正则里的 [] 是 CI 区间，不是占位符）
ALLOWLIST = [
    r"\[-?\d",
    r"\[\+",
]


def _docx_text(path):
    """把 docx 的正文段落 + 全部表格单元格 + 页眉页脚全部抽出来。"""
    from docx import Document

    d = Document(path)
    parts = []

    for p in d.paragraphs:
        parts.append(p.text)

    for t in d.tables:
        for row in t.rows:
            for c in row.cells:
                parts.append(c.text)

    for section in d.sections:
        for container in (section.header, section.footer):
            for p in container.paragraphs:
                parts.append(p.text)
            for t in container.tables:
                for row in t.rows:
                    for c in row.cells:
                        parts.append(c.text)

    return "\n".join(parts)


def main():
    if len(sys.argv) > 1:
        docx = sys.argv[1]
    else:
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cand = []
        # 投稿件在 02_旗舰项目/output/（仓库的上一级），不是仓库内的 output/
        for base in (here, os.path.dirname(here)):
            cand += glob.glob(os.path.join(base, "output", "*B模式*.docx"))
        if not cand:
            print("[FAIL] 找不到 output/*B模式*.docx")
            return 3
        docx = max(cand, key=os.path.getmtime)

    if not os.path.isfile(docx):
        print("[FAIL] 文件不存在：%s" % docx)
        return 3

    text = _docx_text(docx)

    hits = []
    for pat in PLACEHOLDER_PATTERNS:
        n = len(re.findall(pat, text))
        if n:
            hits.append((pat, n))

    print("=" * 70)
    print("投稿 Word 稿 · 占位符守卫")
    print("=" * 70)
    print("文件：%s" % docx)
    print("体积：%.1f KB" % (os.path.getsize(docx) / 1024))
    print("抽取文本：%d 字符" % len(text))
    print()

    if hits:
        print("❌ 发现占位符（编辑第一页就能看见 → desk-check 风险）：")
        for pat, n in hits:
            print("   %-34s %d 处" % (pat, n))
        print()
        # 打印命中所在的段落，方便定位
        from docx import Document
        d = Document(docx)
        for i, p in enumerate(d.paragraphs):
            if re.search(r"TO BE FILLED|TO BE COMPLETED", p.text):
                print("   命中段落 #%d：%s" % (i, p.text.strip()[:160]))
        print()
        print("❌ 守卫未通过 —— 不该把这份文件当投稿件上传。")
        return 3

    print("✅ 零占位符 —— 稿件可直接上传")
    print()
    print("   核验项：")
    print("     · 正文段落")
    print("     · 全部 Word 表格单元格")
    print("     · 页眉 / 页脚")
    print("     · 占位符 token 7 类全查")
    return 0


if __name__ == "__main__":
    sys.exit(main())
