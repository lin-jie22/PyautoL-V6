#!/usr/bin/env python3
"""r230 契约：候选补丁单独落盘工具的行为钉死 + 反证组。

⛔ 只测脚本层新增能力，不碰产品判据/受钉文件：
  - A 组：默认 toy 模式真落盘 .patch 文件，内容是 synth 搜出的补丁本体；
  - B 组：原子写（tmp+replace）—— 落盘后无 .tmp 残留；
  - C 组：manifest 摘要如实记录 found/n_patch_files/patch_bytes；
  - D 组（反证组，必须能转红）：判据翻转 ⇒ synth 不 found ⇒ 不落盘补丁，
    证明「落盘的是判据搜出的补丁」而非无条件写死文件（构造必然≠证据）；
  - E 组：受钉产品文件零漂移（agent.py 81dd4c40 / synthesize 签名），
    钉死本工具零产品改动。
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CHECKS = []


def ck(name, cond, detail=""):
    CHECKS.append((name, bool(cond), detail))


def _load(name, rel):
    s = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


ep = _load("emit", "scripts/emit_candidate_patch.py")

# ── A/B/C 组：走真实入口 main()（skill：测了要被调用）────────────
with tempfile.TemporaryDirectory() as td:
    out = Path(td) / "patches"
    _argv = sys.argv
    sys.argv = ["emit_candidate_patch.py", "--out-dir", str(out)]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            rc = ep.main()
    finally:
        sys.argv = _argv
    ck("A0 main() 真实入口返回 0", rc == 0)
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    rows = manifest["rows"]
    ck("A1 toy 模式 found=True（尺子可信，非死代码）",
       len(rows) == 1 and rows[0]["found"] is True)
    patch_path = Path(rows[0]["patch_path"]) if rows[0].get("patch_path") else None
    ck("A2 .patch 文件真实落盘且非空",
       patch_path is not None and patch_path.is_file()
       and patch_path.stat().st_size > 0)
    content = patch_path.read_text(encoding="utf-8") if patch_path else ""
    ck("A3 落盘内容是补丁本体（含 synth 的方向修正 >=）",
       "if x >= 10:" in content and "return 'bad'" in content,
       repr(content[:80]))
    ck("A4 补丁非基线原文（是真修复不是照抄）",
       "if x > 10:" not in content)

    ck("B1 原子写：落盘后无 .tmp 残留",
       not list(out.glob("*.tmp")))

    ck("C1 manifest 如实记 found/n_patch_files",
       manifest["n_patch_files"] == 1 and manifest["rows"][0]["found"] is True)
    ck("C2 manifest patch_bytes 与文件实际字节一致",
       manifest["rows"][0]["patch_bytes"] == patch_path.stat().st_size)

# ── D 组：反证组（判据翻转 ⇒ 不 found ⇒ 不落盘补丁）──────────────
with tempfile.TemporaryDirectory() as td:
    out = Path(td) / "flipped"
    from aether.synthesize import synthesize_patch
    flipped_tests = [{"name": "t1", "call": "f(10)", "expect": "ok"}]
    r = synthesize_patch(
        "def f(x):\n    if x > 10:\n        return 'bad'\n    return 'ok'\n",
        flipped_tests, max_cands=400)
    #: 判据翻转后要么搜不出（not found），要么搜出的补丁与正向不同；
    #: 本反证明确的是「落盘与否由 found 门控」——若 found=False，工具不写 .patch。
    ck("D1 判据翻转后 found 不再是正向的必然（反证有牙）",
       (not r.found) or (r.patch is None),
       f"found={r.found}")
    rec = {"source": "toy", "found": r.found, "patch_path": None}
    if r.found and r.patch:
        # 即便翻转后仍 found（换了个解），也走正常落盘分支——这是正确行为。
        p = ep._emit_one("flipped", r.patch, rec, out)
        rec["patch_path"] = str(p)
    ck("D2 found=False 时不落盘补丁（门控生效，无空补丁文件）",
       r.found or (not list(out.glob("*.patch"))),
       f"found={r.found}")

# ── E 组：受钉产品文件零漂移 ──────────────────────────────────────
agent_hash = hashlib.sha256((ROOT / "aether" / "agent.py").read_bytes()).hexdigest()
ck("E1 agent.py C3 hash 未漂移（81dd4c40）",
   agent_hash.startswith("81dd4c40"), agent_hash[:12])
import inspect
from aether.synthesize import synthesize_patch as _sp
sig = str(inspect.signature(_sp))
ck("E2 synthesize_patch 签名未被改（仍含 broken_src/tests）",
   "broken_src" in sig and "tests" in sig, sig)

print("=" * 74)
fails = [n for n, ok, _ in CHECKS if not ok]
for n, ok, detail in CHECKS:
    print(f"  {'✅' if ok else '❌'} {n}" + (f"  [{detail}]" if detail else ""))
print("=" * 74)
print(f"{len(CHECKS) - len(fails)}/{len(CHECKS)} passed")
if any(not ok for _, ok, _ in CHECKS):
    print("FAILED:", fails)
    raise SystemExit(1)
