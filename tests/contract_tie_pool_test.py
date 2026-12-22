#!/usr/bin/env python3
"""r264：同分池输出 + 异源裁决并列通道的契约测试（原生 ck 协议，纯函数反证组）。

只测纯函数与反证，不真调 pytest/LLM（脚本层取证不进 CI 真跑）。
⛔ 老 synthesize_patch 零改动、origin 恒 real_test_pair、不升 real_auto_fix。
"""
from __future__ import annotations

import importlib.util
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


tp = _load("tp_contract", "scripts/synthesize_tie_pool.py")
vrp = _load("vrp_tp_contract", "scripts/verify_real_test_pair.py")

SRC_A = "def f(x):\n    return x + 1\n"
SRC_B = "def f(x):\n    return x - 1\n"
TESTS = [{"name": "t", "call": "f(1)", "expect": 0}]


def _scorer_gain(cand, _tests, **_kw):
    return (1, [], False) if cand == SRC_B else (0, ["t"], False)


# ── A 组：origin 与同分池定义、恒真 scorer 反证 ────────────────────
ck("A1 origin 恒 real_test_pair（不升 real_auto_fix）",
   tp.ORIGIN == "real_test_pair", tp.ORIGIN)
p_gain = tp.synthesize_tie_pool(SRC_A, TESTS, scorer=_scorer_gain, focus=["f"])
ck("A2 同分池只收满足 min_gain 的候选",
   len(p_gain["pool"]) == 1 and p_gain["pool"][0]["cand"] == SRC_B
   and p_gain["pool"][0]["ok"] == 1)
legacy = tp.legacy_first_winner(SRC_A, TESTS, scorer=_scorer_gain, focus=["f"])
ck("A3 老路径在同一候选集上选中同一赢家（对照公平）",
   legacy is not None and legacy["cand"] == SRC_B)
from aether.synthesize import synth_candidates
src_multi = "def f(x):\n    if x > 3:\n        return x + 1\n    return x - 1\n"
p_all = tp.synthesize_tie_pool(src_multi, TESTS,
                               scorer=lambda *_a, **_k: (1, [], False), focus=["f"])
ck("A4 反证A1: 恒真 scorer 使 base=best ⇒ 空池 fail-closed（实测订正r264§4.4-A）",
   p_all["base_ok"] == 1 and p_all["best_ok"] is None and len(p_all["pool"]) == 0)
polluted = {c for _d, c, _m in synth_candidates(SRC_A, ["f"])[:5]}
p_poll = tp.synthesize_tie_pool(
    SRC_A, TESTS,
    scorer=lambda c, *_a, **_k: (1, [], False)
    if (c == SRC_B or c in polluted) else (0, ["t"], False), focus=["f"])
ck("A5 反证A2: 非增益候选被虚高打分污染 ⇒ 同分池扩大",
   len(p_poll["pool"]) > len(p_gain["pool"]) > 0)
p_blew = tp.synthesize_tie_pool(SRC_A, TESTS,
                                scorer=lambda *_a, **_k: (-1, ["runner error"], True),
                                focus=["f"])
ck("A6 量具炸裂显式记账 n_blew=1 且不出池",
   p_blew["n_blew"] == 1 and p_blew["pool"] == [] and p_blew["base_ok"] == -1)
p_cap = tp.synthesize_tie_pool(SRC_A, TESTS, pool_cap=0,
                               scorer=_scorer_gain, focus=["f"])
ck("A7 pool_cap 上限生效（确定性截断）", p_cap["pool"] == [])

# ── B 组：下游异源裁决反证 ─────────────────────────────────────────
pool_stub = [{"desc": "noop", "cand": SRC_A}, {"desc": "real", "cand": SRC_B}]
ck("B1 反证B: 恒真下游裁决器必把凑数解误判为真修复",
   tp.adjudicate_pool(pool_stub, lambda _x: "fail_to_pass")["n_f2p"] == 2)
adj_real = tp.adjudicate_pool(
    pool_stub, lambda x: "fail_to_pass" if x["cand"] == SRC_B else "same")
ck("B2 真裁决器拒绝 noop 且只放行真修复",
   adj_real["n_f2p"] == 1 and adj_real["f2p"][0]["desc"] == "real"
   and adj_real["verdicts"][0]["verdict"] == "same")
ck("B3 空池裁决 n_f2p=0（不静默报命中）",
   tp.adjudicate_pool([], lambda _x: "fail_to_pass")["n_f2p"] == 0)

# ── C 组：篡改测试与 diff 映射反证（复用 r248 D3/D3b 判据纯函数） ──
bug_run = {"rc": 1, "n_pass": 0, "n_fail": 1, "n_error": 0, "collect_err": False}
fix_run = {"rc": 0, "n_pass": 1, "n_fail": 0, "n_error": 0, "collect_err": False}
ck("C1 正对照 human fix 判 fail_to_pass（r246 同源 _classify_pair）",
   vrp._classify_pair(bug_run, fix_run) == ("fail_to_pass", "bug_fail_and_fix_pass"))
ck("C2 noop 双版同失败 ⇒ not_f2p",
   vrp._classify_pair(bug_run, bug_run)[0] == "not_f2p")
ck("C3 篡改测试致 collect_err ⇒ collect_error 被拒",
   vrp._classify_pair(bug_run, {**fix_run, "collect_err": True})[0] == "collect_error")
ck("C4 篡改测试致双版同绿 ⇒ not_f2p（测试放宽被拒）",
   vrp._classify_pair(fix_run, fix_run)[0] == "not_f2p")
try:
    tp.map_minimal_diff_to_full("a = 1\n", "a = 1\nb = 2\n", "a = 1\n")
    ck("C5 插入行 diff 拒绝映射（不猜）", False)
except ValueError:
    ck("C5 插入行 diff 拒绝映射（不猜）", True)
try:
    tp.map_minimal_diff_to_full("a = 1\n", "a = 2\n", "a = 1\na = 1\n")
    ck("C6 歧义 diff 拒绝映射（完整源匹配数!=1）", False)
except ValueError:
    ck("C6 歧义 diff 拒绝映射（完整源匹配数!=1）", True)
mapped, n_ap = tp.map_minimal_diff_to_full("a = 1\n", "a = 2\n", "x = 0\na = 1\n")
ck("C7 唯一精确行替换映射正确", n_ap == 1 and mapped == "x = 0\na = 2\n")
mapped_ind, n_ind = tp.map_minimal_diff_to_full(
    "def f():\n    return 1 + 2\n", "def f():\n    return 1 - 2\n",
    "x = 0\ndef f():\n    return 1 + 2\n")
ck("C8 映射保留真仓原行缩进（r265 实测缩进被吃导致真修复假not_f2p）",
   n_ind == 1 and mapped_ind == "x = 0\ndef f():\n    return 1 - 2\n")

# ── D 组：射程诚实与人类修复 diff 口径 ─────────────────────────────
ck("D1 r185 REAL_DIFF 口径钉死",
   tp.REAL_DIFF == frozenset(["+apparent_index -= d_stop - d_start",
                              "-apparent_index -= d_stop + d_start"]))
ck("D2 changed_diffset 与 REAL_DIFF 同口径",
   tp.changed_diffset("x -= d_stop + d_start\n", "x -= d_stop - d_start\n")
   == frozenset(["-x -= d_stop + d_start", "+x -= d_stop - d_start"]))

# ── E 组：老路径零改动、内置反证组全绿 ─────────────────────────────
synth_src = (ROOT / "aether" / "synthesize.py").read_text(encoding="utf-8")
ck("E1 老 synthesize_patch 严格大于逐字保留（零回归）",
   "best is None or ok > best[0]" in synth_src)
ck("E2 并列通道不修改 aether/（本脚本独立存在）",
   tp.__file__.endswith("scripts/synthesize_tie_pool.py"))
st = tp._self_test_counterfactuals()
ck("E3 内置反证组全绿", st["all_ok"] is True, str(st["checks"]))

# ── F 组：退出码诚实 ───────────────────────────────────────────────
own_src = (ROOT / "tests" / "contract_tie_pool_test.py").read_text(encoding="utf-8")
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
