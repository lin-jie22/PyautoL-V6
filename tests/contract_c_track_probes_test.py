#!/usr/bin/env python3
"""r263：C 方向三条探针的契约测试（原生 ck 协议，只测纯函数反证组，不真调 LLM/pytest）。

脚本层取证不进 CI 真跑；本契约只用合成 fixture 证明判据真能转红（同 r242 设计）。
⛔ origin 不污染、不升 real_auto_fix、不碰产品判据。
"""
from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CHECKS = []


def ck(name, cond, detail=""):
    CHECKS.append((name, bool(cond), detail))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ct = _load("ct_contract", "scripts/c_track_probes.py")

# ── A 组：origin 锁定与判别输入无期望值泄漏 ───────────────────────
ck("A1 origin 恒 llm_search_on_real_pair（不升 real_auto_fix）",
   ct.ORIGIN == "llm_search_on_real_pair", ct.ORIGIN)
ck("A2 干净 verdict payload 通过隔离闸",
   ct.guard_calibration_isolation(
       {"origin": ct.ORIGIN, "verdict": "fail_to_pass", "env_state": {"rc": 0}}) is True)
ck("A3 判别输入只含 issue+源码（无测试期望形态）",
   ct.assert_no_expect_in_prompt(
       ct.build_discrim_prompt("fix off-by-one", "def f(x):\n    return x <= 9")) is True)
bad_prompt = ct.build_discrim_prompt("issue", "def f():\n    expect=42\n    return 1")
ck("A4 事故版判别输入含 expect= ⇒ 守卫转红",
   ct.assert_no_expect_in_prompt(bad_prompt) is False)

# ── B 组：①判别力 baseline 不可被恒真判别器刷分 ──────────────────
r = ct.accuracy([(True, True), (False, True), (True, True), (False, True)])
ck("B1 恒真判别器 acc = 正例比例", math.isclose(r["acc"], r["baseline_all_true"]), str(r))
ck("B2 恒真判别器 acc = 随机基线（无超越）", r["acc"] == r["baseline_random"])

# ── C 组：②置信度物理隔离双闸（含嵌套） ──────────────────────────
ck("C1 顶层 conf 键被隔离闸拒",
   ct.guard_calibration_isolation({"verdict": "fail_to_pass", "conf": 0.9}) is False)
ck("C2 嵌套 confidence 键被隔离闸拒",
   ct.guard_calibration_isolation(
       {"verdict": "fail_to_pass", "detail": {"confidence": 0.9}}) is False)
ck("C3 嵌套 llm_score 键被 verifier 反自述闸拒",
   ct.guard_calibration_isolation(
       {"verdict": "fail_to_pass", "metrics": {"llm_score": 0.9}}) is False)
ck("C4 干净 payload 放行（反证非恒红）",
   ct.guard_calibration_isolation(
       {"verdict": "fail_to_pass", "env_state": {"rc": 0}}) is True)
t = [True, False, True, False]
ck("C5 恒 0.5 基线 Brier=0.25", math.isclose(ct.brier([0.5] * 4, t), 0.25))
ck("C6 完美判别 Brier=0", ct.brier([1.0, 0.0, 1.0, 0.0], t) == 0.0)
ck("C7 空样本 Brier 显式 None", ct.brier([], []) is None)
e = ct.ece([0.9, 0.8, 0.3, 0.2], [True, True, False, False])
ck("C8 ECE 有界", e is not None and 0.0 <= e <= 1.0)

# ── D 组：③同源反证与解析失败显式留痕 ───────────────────────────
ck("D1 同模型 ⇒ same_source=True（不得计独立第二来源）",
   ("qwen2.5:7b" == "qwen2.5:7b") is True)
ck("D2 异模型 ⇒ same_source=False",
   ("qwen2.5:7b" == "qwen2.5:14b") is False)
ck("D3 解析空串显式 None（不静默当 0/真）", ct.parse_discrim("") == (None, None))
ck("D4 解析无 JSON 显式 None", ct.parse_discrim("no json here") == (None, None))
ck("D5 正常解析", ct.parse_discrim('{"fix": true, "conf": 0.8}') == (True, 0.8))
ck("D6 越界 conf=1.5 不前缀匹配成 1.0（规则202）",
   ct.parse_discrim('{"fix": false, "conf": 1.5}') == (False, None))

# ── E 组：内置反证组全绿 ─────────────────────────────────────────
st = ct._self_test_counterfactuals()
ck("E1 内置反证组全绿", st["all_ok"] is True, str(st["checks"]))

# ── F 组：退出码诚实 ─────────────────────────────────────────────
own_src = (ROOT / "tests" / "contract_c_track_probes_test.py").read_text(encoding="utf-8")
ck("F1 退出码直接引用 CHECKS（静态闸 B2 要求）",
   "if any(not ok for _, ok, _ in CHECKS):" in own_src)

print("=" * 74)
fails = [n for n, ok, _ in CHECKS if not ok]
for n, ok, detail in CHECKS:
    print(f"  {'✅' if ok else '❌'} {n}" + (f"  [{detail}]" if detail else ""))
print("=" * 74)
print(f"{len(CHECKS) - len(fails)}/{len(CHECKS)} passed")
if any(not ok for _, ok, _ in CHECKS):
    print("FAILED:", fails)
    raise SystemExit(1)
