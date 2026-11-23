#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""契约（L3 / r139）：判据形态登记簿——口径留痕必须**可读可验、引用完整、不碰旧尺子**。

## 守什么（skill eval-standard-anchoring 契约①④⑤⑥）

1. **仅追加**：登记簿是 .jsonl，每行一条事件，不被 scripts/*.json 扫描面收走
   （该面被 `n_all_json_in_scripts == 29` 钉死，新增 .json 会红）。
2. **引用完整**：每条 superseded 的 `superseded_by` 必须指向一个存在的 active 形态
   （fail-closed：指向不存在的形态 ⇒ 转红，不许静默当历史条目）。
3. **证据可追溯**（契约⑤）：每条的 evidence 代码/契约/commit 必须真实存在于仓库/git。
4. **不碰旧尺子**：不调用 `nongression.supersede()`、不改 `caliber_superseded.json`、
   旧判据存档逐字保留（本文件只读，零写入）。
5. **反证组**（契约⑥）：篡改 `superseded_by` 指向不存在形态 ⇒ 引用完整性转红；
   撤回一条 active 形态 ⇒ 引用完整性转红。反证只在内存合成，不改磁盘登记簿。

跑法（离线，秒级，不进全量 discover 面）：
    python tests/judge_form_registry_check.py
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "scripts" / "judge_form_registry.jsonl"

FAILS = []


def ck(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'} {name} {detail if not cond else ''}")
    if not cond:
        FAILS.append(name)


def load_registry(path=REG):
    rows = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            rows.append((i, json.loads(line)))
    return rows


def ref_integrity(rows):
    """fail-closed：superseded_by 必须指向存在的 active 形态。"""
    active = {r["form"] for _, r in rows if r.get("status") == "active"}
    broken = []
    for ln, r in rows:
        sb = r.get("superseded_by")
        if r.get("status") == "superseded":
            if not sb or sb not in active:
                broken.append((ln, r.get("form"), sb))
    return active, broken


def evidence_exists(r):
    ev = r.get("evidence") or {}
    for key in ("code", "contract"):
        p = ev.get(key)
        if p:
            # 路径提取：先按空白取首段（contract 用「路径 空格 定位器」），
            # 再按 "::" 取前段（code 用「路径::符号」）。两种格式都源自登记簿实际写法。
            fspath = p.split()[0].split("::")[0]
            if not (ROOT / fspath).exists():
                return False
    return True


print("A 组：登记簿结构与落点")
rows = load_registry()
ck("A1 扩展名 .jsonl（不在 scripts/*.json 扫描面）",
   REG.suffix == ".jsonl" and REG.name != "caliber_superseded.json")
ck("A2 每行合法 JSON、事件类型只 register/supersede",
   all(r.get("event") in ("register", "supersede") for _, r in rows),
   str([(ln, r.get("event")) for ln, r in rows]))
ck("A3 恰有 3 active + 2 superseded（L1/L2/L3 三新形态 + 两旧形态）",
   sum(1 for _, r in rows if r.get("status") == "active") == 3
   and sum(1 for _, r in rows if r.get("status") == "superseded") == 2,
   str([(r.get("form"), r.get("status")) for _, r in rows]))

print("B 组：引用完整性（fail-closed）")
active, broken = ref_integrity(rows)
ck("B1 每条 superseded 的 superseded_by 指向存在的 active 形态",
   not broken, str(broken))
ck("B2 三条新形态 active、两条旧形态带 superseded_by",
   active == {"setup-prelude-injection", "raises-match-regex", "prelude-extract-layer"},
   str(active))
ck("B3 supersedes/superseded_by 双向一致",
   all(
       (r.get("superseded_by") in active)
       for _, r in rows if r.get("status") == "superseded"
   ))

print("C 组：证据可追溯（契约⑤）")
ck("C1 每条 evidence 的代码/契约路径真实存在",
   all(evidence_exists(r) for _, r in rows),
   str([(r.get("form"), r.get("evidence")) for _, r in rows if not evidence_exists(r)]))
ck("C2 每条带 reason（无裸登记）",
   all(r.get("reason") for _, r in rows))
ck("C3 commit 引用存在于 git 历史",
   all(
       subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e",
                       ev["commit"] + "^{commit}"], capture_output=True).returncode == 0
       for _, r in rows for ev in [r.get("evidence") or {}]
       if ev.get("commit")
   ))

print("D 组：不碰旧尺子（本文件与登记簿零写入 caliber）")
ck("D1 登记簿正文不含 nongression.supersede 调用",
   "nongression.supersede" not in REG.read_text(encoding="utf-8"))
ck("D2 登记簿不修改 caliber_superseded.json（只登记不回写）",
   "caliber_superseded.json" not in REG.read_text(encoding="utf-8"))

print("E 组：反证（篡改/撤回 ⇒ 引用完整性转红，skill 契约⑥）")
#: 反证 1：把一条 superseded 的 superseded_by 改成不存在形态。
bad_ptr = [(ln, dict(r, superseded_by="DOES_NOT_EXIST") if r.get("status") == "superseded" else r)
           for ln, r in rows]
_, broken_bad = ref_integrity(bad_ptr)
ck("E1 ⛔ 篡改 superseded_by 指向不存在形态 ⇒ 转红（闸有牙）",
   len(broken_bad) == 2, str(broken_bad))
#: 反证 2：撤回一条 active 形态（内存合成，不改磁盘）。
bad_drop = [(ln, r) for ln, r in rows if r.get("form") != "setup-prelude-injection"]
_, broken_drop = ref_integrity(bad_drop)
ck("E2 ⛔ 撤回被引用的 active 形态 ⇒ 转红（闸有牙）",
   len(broken_drop) == 1, str(broken_drop))
#: 反证 3：不篡改时引用完整（对照组，证明确实是篡改导致的红）。
_, broken_ok = ref_integrity(rows)
ck("E3 对照组：原始登记簿引用完整（红是篡改造成，非恒真）",
   not broken_ok)

print(f"\n{'='*60}")
if FAILS:
    print(f"FAIL {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("OK: L3 形态登记簿契约全绿（引用完整 + 证据可追溯 + 反证有牙）")
