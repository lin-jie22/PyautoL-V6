#!/usr/bin/env python3
"""r233（③c）契约：独立对拍验真工具的归属/来源/反证/门控钉死。

⛔ 只测脚本层新增能力，不碰产品判据/受钉文件：
  - A 组：默认 TOY 模式走真实入口 main()，产出 verified、来源/claim 逐字；
  - B 组：来源恒 synthetic，无参数可改 real（argv 注入 --origin 必被拒）；
  - C 组：归属——item.patch_sha256 = 补丁本体 sha256，非任务文本 sha（避幽灵对象）；
  - D 组：行为相等判定——显式 patch/healthy 相同 ⇒ verified；
  - ⛔ E 组（反证组，必须能转红）：patch 行为与 healthy 不同 ⇒ not_equal、verified=0，
    证明 verdict 由行为对拍得出而非无条件写死；
  - F 组：fail-closed——三方缺一 rc=2、无假绿 verdict；
  - G 组：受钉产品文件零漂移（agent.py 81dd4c40 / synthesize 签名），钉死零产品改动。
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import inspect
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


vc = _load("verify_cp", "scripts/verify_candidate_patch.py")

HEALTHY = "def f(x):\n    if x >= 10:\n        return 'bad'\n    return 'ok'\n"
BUGGY = "def f(x):\n    if x > 10:\n        return 'bad'\n    return 'ok'\n"
TESTS = [{"name": "t1", "call": "f(10)", "expect": "bad"}]

# ── A 组：默认走真实入口 main() ────────────────────────────────────
with tempfile.TemporaryDirectory() as td:
    out = Path(td) / "verdict.json"
    _argv = sys.argv
    sys.argv = ["verify_candidate_patch.py", "--out", str(out)]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            rc = vc.main()
    finally:
        sys.argv = _argv
    ck("A0 main() 真实入口返回 0", rc == 0)
    rep = json.loads(out.read_text(encoding="utf-8"))
    ck("A1 默认模式产出 verified（判据期望基准，尺子可信）",
       rep["n_items"] == 1 and rep["n_verified"] == 1 and rep["items"][0]["verdict"] == "verified",
       f"verified={rep['n_verified']}")
    ck("A2 默认基准标注 criterion_expectation（不冒充健康源）",
       rep["items"][0]["baseline_kind"] == "criterion_expectation")
    ck("A3 来源恒 synthetic + claim 逐字",
       rep["origin"] == "synthetic" and rep["claim"] == "independent_behavior_equal_only")

# ── B 组：来源不可升 real ──────────────────────────────────────────
ck("B0 ORIGIN 常量恒 synthetic", vc.ORIGIN == "synthetic")
with tempfile.TemporaryDirectory() as td:
    h = Path(td) / "h.py"; h.write_text(HEALTHY, encoding="utf-8")
    p = Path(td) / "p.py"; p.write_text(HEALTHY, encoding="utf-8")
    t = Path(td) / "t.json"; t.write_text(json.dumps(TESTS), encoding="utf-8")
    _argv = sys.argv
    sys.argv = ["verify_candidate_patch.py", "--patch", str(p), "--healthy", str(h),
                "--tests", str(t), "--out", str(Path(td) / "v.json"), "--origin", "real"]
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                rc_bad = vc.main()
            except SystemExit as exc:
                rc_bad = int(exc.code)
    finally:
        sys.argv = _argv
    ck("B1 --origin real 被 argparse 拒绝 rc=2（无法升 real）", rc_bad == 2, str(rc_bad))

# ── C/D 组：归属 + 行为相等 ────────────────────────────────────────
with tempfile.TemporaryDirectory() as td:
    h = Path(td) / "healthy.py"; h.write_text(HEALTHY, encoding="utf-8")
    p = Path(td) / "patch.py"; p.write_text(HEALTHY, encoding="utf-8")
    t = Path(td) / "tests.json"; t.write_text(json.dumps(TESTS), encoding="utf-8")
    out = Path(td) / "v.json"
    _argv = sys.argv
    sys.argv = ["verify_candidate_patch.py", "--patch", str(p), "--healthy", str(h),
                "--tests", str(t), "--out", str(out)]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            rc = vc.main()
    finally:
        sys.argv = _argv
    rep = json.loads(out.read_text(encoding="utf-8"))
    item = rep["items"][0]
    ck("D1 相同行为 ⇒ verified（healthy_source 基准）",
       item["verdict"] == "verified" and item["baseline_kind"] == "healthy_source"
       and item["independent_eq_healthy"] is True)
    ck("C1 patch_sha256 = 补丁本体 sha256（归属绑补丁非任务文本）",
       item["patch_sha256"] == hashlib.sha256(HEALTHY.encode("utf-8")).hexdigest(),
       item["patch_sha256"][:12])

# ── E 组：反证组（patch 行为不等 ⇒ not_equal，verified 掉 0）───────
with tempfile.TemporaryDirectory() as td:
    h = Path(td) / "healthy.py"; h.write_text(HEALTHY, encoding="utf-8")
    p = Path(td) / "bugpatch.py"; p.write_text(BUGGY, encoding="utf-8")  # f(10) 行为不同
    t = Path(td) / "tests.json"; t.write_text(json.dumps(TESTS), encoding="utf-8")
    out = Path(td) / "v.json"
    _argv = sys.argv
    sys.argv = ["verify_candidate_patch.py", "--patch", str(p), "--healthy", str(h),
                "--tests", str(t), "--out", str(out)]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            rc = vc.main()
    finally:
        sys.argv = _argv
    rep = json.loads(out.read_text(encoding="utf-8"))
    item = rep["items"][0]
    ck("E1 行为不等 ⇒ not_equal（反证非死代码）",
       item["verdict"] == "not_equal" and item["independent_eq_healthy"] is False
       and item["v_patch"] == [False] and item["v_healthy"] == [True],
       f"vp={item['v_patch']} vh={item['v_healthy']}")
    ck("E2 反证下 n_verified=0（verdict 由行为得出非写死）",
       rep["n_verified"] == 0 and rep["n_not_equal"] == 1)
    ck("E3 不等时记 remaining_unknowns（不静默假绿）",
       "patch_not_behavior_equal" in item["remaining_unknowns"])

# ── F 组：fail-closed ──────────────────────────────────────────────
with tempfile.TemporaryDirectory() as td:
    p = Path(td) / "p.py"; p.write_text(HEALTHY, encoding="utf-8")
    t = Path(td) / "t.json"; t.write_text(json.dumps(TESTS), encoding="utf-8")
    _argv = sys.argv
    sys.argv = ["verify_candidate_patch.py", "--patch", str(p), "--tests", str(t)]
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                rc_fc = vc.main()
            except SystemExit as exc:
                rc_fc = int(exc.code)
    finally:
        sys.argv = _argv
    ck("F1 缺 --healthy ⇒ rc=2 fail-closed", rc_fc == 2, str(rc_fc))

# ── G 组：受钉产品文件零漂移 ──────────────────────────────────────
agent_hash = hashlib.sha256((ROOT / "aether" / "agent.py").read_bytes()).hexdigest()
ck("G1 agent.py C3 hash 未漂移（81dd4c40）",
   agent_hash.startswith("81dd4c40"), agent_hash[:12])
from aether.synthesize import synthesize_patch as _sp
sig = str(inspect.signature(_sp))
ck("G2 synthesize_patch 签名未被改（仍含 broken_src/tests）",
   "broken_src" in sig and "tests" in sig, sig)
ck("G3 复用现成判据（源码 import _independent_behavior 不重写）",
   "from aether.synthetic_bug_pipeline import _independent_behavior"
   in (ROOT / "scripts" / "verify_candidate_patch.py").read_text(encoding="utf-8"))

print("=" * 74)
fails = [n for n, ok, _ in CHECKS if not ok]
for n, ok, detail in CHECKS:
    print(f"  {'✅' if ok else '❌'} {n}" + (f"  [{detail}]" if detail else ""))
print("=" * 74)
print(f"{len(CHECKS) - len(fails)}/{len(CHECKS)} passed")
if any(not ok for _, ok, _ in CHECKS):
    print("FAILED:", fails)
    raise SystemExit(1)
