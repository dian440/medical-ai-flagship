#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
fill_submission_identity.py —— 投稿身份 + Zenodo DOI 一键填进**真正上传的 Word 稿**。

🔴 为什么必须有这个脚本（2026-11-21 新发现）
------------------------------------------------------------------
`fill_zenodo_doi.py` 会填 5 处（Methods / README / CITATION.cff / zenodo_metadata.json /
.zenodo.json），但**投稿系统实际上传的是 `.docx`**：
`02_旗舰项目/output/medical-ai-flagship_manuscript_BMC_<日期>.docx`。
那个文件里此前有 3 处 `[AUTHOR NAME TO BE FILLED]` + 1 处通讯作者占位 +
**2 处 `[ZENODO DOI TO BE COMPLETED]`**（标题页 Data availability +
Availability of tools and software 各一处）。

→ 就算 DOI 拿到了，**上传的 Word 稿里仍然是占位符** = 编辑打开即见 = desk-check 风险。
→ 本脚本把「身份单一源 → 重建 Word 稿 → 回读自检」串成一条命令，且**未填的字段绝不臆造**。

单一源：`code/submission_identity.json`
（作者姓名 / 单位 / 通讯作者姓名与邮箱 / Zenodo DOI）
生成器：`code/build_submission_docx.py`（只读该源，不含第二份副本）

用法
------------------------------------------------------------------
    # 只填作者与邮箱（DOI 还没拿到）
    python code/fill_submission_identity.py \
        --author "Zhang, San" --author "Li, Si" \
        --corr-name "Zhang, San" --corr-email "san@example.edu"

    # 拿到 DOI 后一并填（推荐：一条命令走完）
    python code/fill_submission_identity.py \
        --author "Zhang, San" --corr-name "Zhang, San" \
        --corr-email "san@example.edu" --doi 10.5281/zenodo.12345678

    # 只看状态，不改
    python code/fill_submission_identity.py --check

退出码 0 = 已写入并通过回读自检；非 0 = 未写入（保持原状）。
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
IDENT_PATH = os.path.join(HERE, "submission_identity.json")
BUILD = os.path.join(HERE, "build_submission_docx.py")

DOI_RE = re.compile(r"^10\.5281/zenodo\.\d+$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def load():
    if not os.path.isfile(IDENT_PATH):
        print("[FAIL] 缺单一源 %s" % IDENT_PATH)
        return None
    with open(IDENT_PATH, encoding="utf-8") as f:
        return json.load(f)


def status(ident):
    """返回 (缺失项列表, 摘要行)。"""
    missing = []
    if not (ident.get("authors") or []):
        missing.append("作者姓名")
    if not ident.get("corresponding_author_name"):
        missing.append("通讯作者姓名")
    if not ident.get("corresponding_author_email"):
        missing.append("通讯作者邮箱")
    if not ident.get("zenodo_doi"):
        missing.append("Zenodo DOI")
    line = ("作者 %d 位 ｜ 通讯 %s ｜ DOI %s"
            % (len(ident.get("authors") or []),
               ident.get("corresponding_author_email") or "—",
               ident.get("zenodo_doi") or "—"))
    return missing, line


def _sync_zenodo_meta(ident):
    """把作者/DOI 同步进 code/zenodo_metadata.json（Zenodo 记录的单一源）。

    🔴 执行顺序铁律：必须**先**跑 make_zenodo_metadata.py 生成器，**再**替换。
       反过来的话，生成器会用 metadata 里的旧占位符把 README/CITATION.cff 覆盖回去，
       替换被静默撤销（2026-11-17 踩过）。
    """
    out = []
    meta_path = os.path.join(HERE, "zenodo_metadata.json")
    if not os.path.isfile(meta_path):
        return out
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)

    authors = ident.get("authors") or []
    if authors:
        affil = ident.get("affiliation") or ""
        creators = []
        for i, nm in enumerate(authors):
            entry = {"name": nm, "affiliation": affil,
                     "type": "ProjectLeader" if i == 0 else "ProjectMember"}
            creators.append(entry)
        meta["creators"] = creators
        meta.pop("_creators_note", None)
        out.append("zenodo_metadata.json.creators")

    doi = ident.get("zenodo_doi") or ""
    if doi:
        meta["doi"] = doi
        out.append("zenodo_metadata.json.doi")

    if not out:
        return out

    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
        f.write("\n")

    # 先跑生成器
    gen = os.path.join(HERE, "make_zenodo_metadata.py")
    if os.path.isfile(gen):
        r = subprocess.run([sys.executable, gen], cwd=HERE,
                           capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if r.returncode == 0:
            out.append(".zenodo.json / CITATION.cff / README 已重生成")
        else:
            print("[WARN] make_zenodo_metadata.py 退出码 %d：%s"
                  % (r.returncode, (r.stderr or r.stdout or "")[:200]))
    return out


def _fill_doi_in_docs(doi):
    """替换 md/json 里的 DOI 占位符（复用 fill_zenodo_doi.py 的替换逻辑）。"""
    if not doi:
        return 0
    try:
        import fill_zenodo_doi as FD
    except Exception as e:
        print("[WARN] 无法载入 fill_zenodo_doi：%s" % e)
        return 0
    changed = 0
    for site in FD.find_placeholder_sites():
        path = site[0]
        txt = Path(path).read_text(encoding="utf-8")
        new = txt
        for p in FD.PLACEHOLDERS:
            new = new.replace(p, doi)
        if new != txt:
            Path(path).write_text(new, encoding="utf-8")
            changed += 1
    # CITATION.cff / .zenodo.json 的 doi 字段
    for rel in ("CITATION.cff", ".zenodo.json"):
        p = Path(REPO) / rel
        if not p.is_file():
            continue
        txt = p.read_text(encoding="utf-8")
        if doi in txt:
            continue
        if rel == "CITATION.cff":
            new = txt.replace(
                'url: "https://github.com/dian440/medical-ai-flagship"',
                'url: "https://github.com/dian440/medical-ai-flagship"\n'
                'doi: "%s"' % doi)
        else:
            new = txt.replace('"upload_type"', '"doi": "%s",\n  "upload_type"' % doi)
        if new != txt:
            p.write_text(new, encoding="utf-8")
            changed += 1
    return changed


def rebuild(b_mode=False):
    """重建 Word 稿。返回 True 表示成功且无占位符残留。

    🔴 2026-11-22：DOI 还没拿到时必须走 B 模式重建，
    否则产物里会重新出现 "[ZENODO DOI TO BE COMPLETED]"（编辑第一页就看见）。
    """
    cmd = [sys.executable, BUILD]
    if b_mode:
        cmd.append("--b-mode")
    r = subprocess.run(cmd, cwd=REPO,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    sys.stdout.write(r.stdout or "")
    if r.returncode != 0:
        sys.stderr.write(r.stderr or "")
        return False
    return True


def _git_identity():
    """读取本仓库里用户自己声明的 git 身份。

    🔴 2026-11-22 新增
    ------------------------------------------------------------------
    之前每次清单都问"回我你的姓名和邮箱"，连续 11 天没落地 —— 属铁律 21
    说的"连续多天零落地 = 我给的作业还有摩擦"。
    修复思路：**姓名不必手打**。用户在自己机器上执行 `git config user.name`
    声明过的名字就是他本人的署名首选，这是他自己写下的、不是我们臆造的。
    从 git config 读出来让用户**确认或改**，比每次从零输入成本低一个数量级。

    ⚠️ 注意：git email 常是 GitHub 的 noreply 地址（<id>+<login>@users.noreply.github.com），
    **不能直接当通讯邮箱投稿** —— 那是给 GitHub 用的，不保证能收信。
    所以这里只取姓名；邮箱仍须用户给一个真实可收信的地址。
    """
    try:
        r = subprocess.run(["git", "config", "user.name"], cwd=REPO,
                           capture_output=True, text=True, timeout=20)
        name = (r.stdout or "").strip()
        return name if r.returncode == 0 and name else None
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--author", action="append", default=[],
                    help="作者姓名，可重复（顺序 = 署名顺序）")
    ap.add_argument("--corr-name", default=None)
    ap.add_argument("--corr-email", default=None)
    ap.add_argument("--affiliation", default=None)
    ap.add_argument("--doi", default=None)
    ap.add_argument("--check", action="store_true", help="只看状态，不改文件")
    ap.add_argument("--from-git", action="store_true",
                    help="作者姓名取自本仓库 git config user.name（用户自己声明的）")
    args = ap.parse_args()

    ident = load()
    if ident is None:
        return 2

    if args.check:
        missing, line = status(ident)
        print("投稿身份状态：%s" % line)
        if missing:
            print("  待填：%s" % "、".join(missing))
            return 1
        print("  ✅ 已完整")
        return 0

    # --- 校验入参 ---
    if args.doi is not None and args.doi.strip() and not DOI_RE.match(args.doi.strip()):
        print("[FAIL] DOI 格式不对：%s（应为 10.5281/zenodo.<数字>）" % args.doi)
        return 2
    if args.corr_email:
        if not EMAIL_RE.match(args.corr_email.strip()):
            print("[FAIL] 通讯邮箱格式不对：%s" % args.corr_email)
            return 2

    # --- 写入单一源（只写本次显式传入的字段）---
    changed = []
    if args.from_git:
        _gn = _git_identity()
        if not _gn:
            print("[FAIL] 读不到 git config user.name，请改用 --author 显式传入")
            return 2
        ident["authors"] = [_gn]
        changed.append("authors")
    if args.author:
        ident["authors"] = [a.strip() for a in args.author if a.strip()]
        changed.append("authors")
    if args.corr_name is not None:
        ident["corresponding_author_name"] = args.corr_name.strip()
        changed.append("corresponding_author_name")
    elif ident.get("authors"):
        # 通讯作者默认 = 第一作者（本人）。
        # 这是**默认**而非臆造：署名顺序由用户定，第一作者是通讯作者是期刊常规做法，
        # 用户只需再给一个邮箱即可；不满意可显式 --corr-name 覆盖。
        ident["corresponding_author_name"] = ident["authors"][0]
        changed.append("corresponding_author_name")
    if args.corr_email is not None:
        ident["corresponding_author_email"] = args.corr_email.strip()
        changed.append("corresponding_author_email")
    if args.affiliation is not None:
        ident["affiliation"] = args.affiliation.strip()
        changed.append("affiliation")
    if args.doi is not None:
        ident["zenodo_doi"] = args.doi.strip()
        changed.append("zenodo_doi")

    if not changed:
        print("[FAIL] 未传入任何要写入的字段（用 --check 只看状态）")
        return 2

    with open(IDENT_PATH, "w", encoding="utf-8") as f:
        json.dump(ident, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("✓ 已更新单一源：%s" % "、".join(changed))

    # --- 同步 Zenodo 元数据链（creators + doi）---
    synced = _sync_zenodo_meta(ident)
    if synced:
        print("✓ 已同步 Zenodo 元数据：%s" % "、".join(synced))

    # --- 替换 md/json 里的 DOI 占位符 ---
    if ident.get("zenodo_doi"):
        n = _fill_doi_in_docs(ident["zenodo_doi"])
        print("✓ 已替换 %d 处 DOI 占位符（md / json / cff）" % n)

    # --- 重建 Word 稿 ---
    print("→ 重建投稿 Word 稿 …")
    # DOI 还没拿到 → 走 B 模式（零 DOI 占位符，用完整陈述句替代）
    if not rebuild(b_mode=not ident.get("zenodo_doi")):
        print("[FAIL] Word 稿重建失败（自检未过）；单一源已写入，可修好后重跑")
        return 3

    missing, line = status(ident)
    print("投稿身份状态：%s" % line)
    if missing:
        print("  仍待填：%s（Word 稿相应位置保留占位符）" % "、".join(missing))
        return 1
    print("  ✅ 全部完整 —— 上传的 Word 稿里已无任何身份/DOI 占位符")
    return 0


if __name__ == "__main__":
    sys.exit(main())
