#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_submission.py —— 投稿状态核验器（把「已提交」变成文件级事实，不靠叙述）

为什么需要这个脚本（2026-12-05 建）：
    12/01 自设节点已过 4 天，稿子始终没投出去。但**没有任何一个文件能回答
    「到底投了没」** —— output/ 里只有稿子、没有回执。
    于是每一天的判断都退化成「用户说他投了吗」这种叙述，
    而叙述不可信（铁律：内部「已提交」不能靠叙述，要看文件级证据）。

    本脚本的判定链：
        1. 找最新的回执文件  02_旗舰项目/output/投稿回执_*.md
        2. 从里面抽取 5 个必填项：稿件编号 / 投稿日期 / APC 链接 /
           Collection / 通讯邮箱
        3. 稿件编号必须长得像 BMC 的投稿编号（见 MANUSCRIPT_ID_RE）
        4. 任一必填项为空 → 非 0 退出并明确指出缺哪一项

    退出码：
        0 = 投稿证据齐全（可以认为「已提交」）
        1 = 证据不全（打印缺哪几项）
        2 = 找不到回执文件（= 还没投，或投了但没写回执）

用法：
    E:/Python313/python.exe code/check_submission.py
    E:/Python313/python.exe code/check_submission.py --receipt <path>
    E:/Python313/python.exe code/check_submission.py --json
"""
import argparse
import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT = os.path.join(os.path.dirname(PROJ), "output")

# BMC / Springer Nature 投稿编号的实际形态：BMCD-26-xxxxx 或类似。
# 这里刻意放宽：只要求「有字母前缀 + 至少 2 段数字」，避免把任意文本误判成编号。
MANUSCRIPT_ID_RE = re.compile(r"^[A-Za-z]{2,}[-\s]?\d{2,}([-\s]?\d+)*$")

REQUIRED = [
    ("稿件编号", "Manuscript ID"),
    ("实际投稿日期", "投稿日期"),
    ("APC 减免流程结束页链接", "APC 链接"),
    ("Collection 是否已选", "Collection"),
    ("通讯邮箱", "通讯邮箱"),
]


def latest_receipt(explicit=None):
    if explicit:
        return explicit if os.path.isfile(explicit) else None
    hits = sorted(glob.glob(os.path.join(OUTPUT, "投稿回执_*.md")))
    if not hits:
        return None
    return hits[-1]


PLACEHOLDER_RE = re.compile(r"^[\s`*_—–\-\(（]*[\s]*$|^（.*）$|YYYY")


def extract(text):
    """从回执正文里抽 5 个必填项。回执里以 ____ 下划线形式留空。"""
    vals = {}
    for label, key in REQUIRED:
        m = re.search(re.escape(label) + r"[^\n]*?[:：]\s*(.+)", text)
        if m:
            v = m.group(1).strip()
            v = re.sub(r"^[\s`*_]+|[\s`*_]+$", "", v)
            # 纯下划线 / 占位提示语 = 未填
            if set(v) <= set("_—–- ") or PLACEHOLDER_RE.match(v):
                v = ""
            vals[key] = v
        else:
            vals[key] = ""
    return vals


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--receipt", help="指定回执文件路径")
    ap.add_argument("--json", action="store_true", help="只输出 JSON")
    args = ap.parse_args()

    path = latest_receipt(args.receipt)
    if not path:
        msg = {
            "submitted": False,
            "reason": "找不到回执文件（output/投稿回执_*.md）",
            "next": "投稿后创建回执文件并填入稿件编号；或先在 output/ 建投稿回执_YYYY-MM-DD.md",
        }
        if args.json:
            print(json.dumps(msg, ensure_ascii=False, indent=2))
        else:
            print("❌ 未找到回执文件")
            print(f"   查找位置：{OUTPUT}\\投稿回执_*.md")
            print("   含义：还没有投稿证据（或投了但没写回执）。")
        return 2

    with open(path, encoding="utf-8") as f:
        text = f.read()
    vals = extract(text)

    missing = [k for k, v in vals.items() if not v]
    bad_id = False
    mid = vals.get("Manuscript ID", "")
    if mid and not MANUSCRIPT_ID_RE.match(mid):
        bad_id = True

    submitted = (not missing) and not bad_id
    msg = {
        "submitted": submitted,
        "receipt": os.path.basename(path),
        "fields": vals,
        "missing": missing,
        "manuscript_id_format_ok": (not bad_id),
    }
    if bad_id:
        msg["reason"] = f"稿件编号 '{mid}' 不像投稿编号（应形如 BMCD-26-12345）"
    elif missing:
        msg["reason"] = "回执里有空项：" + "、".join(missing)

    if args.json:
        print(json.dumps(msg, ensure_ascii=False, indent=2))
    else:
        print(f"回执文件：{os.path.basename(path)}")
        for k, v in vals.items():
            mark = "✅" if v else "⬜"
            print(f"  {mark} {k}: {v if v else '（空）'}")
        print()
        if submitted:
            print("✅ 投稿证据齐全 —— 「已提交」有文件级依据")
            return 0
        print(f"❌ 证据不全：{msg['reason']}")
        print("   依据：https://www.nature.com — 投稿后系统会发确认邮件并给出稿件编号")
        return 1


if __name__ == "__main__":
    sys.exit(main())
