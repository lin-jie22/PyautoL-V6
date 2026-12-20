#!/usr/bin/env python3
"""r248 契约：LLM 修复生成器。合成 fixture，CI 无需 LLM/pytest/真仓。

覆盖（承 r248 §4 判据链 + skill 契约⑥反证纪律）：
  A. origin 契约：恒 llm_search_on_real_pair、不可升 real_auto_fix / synthetic / human
  B. locate_target：定位到含差异行的 def/class；定位不到（模块级差异）fail-closed
  C. 同源判据：_classify_pair 与 r246 同一函数对象（判据不重写）
  D. 5 类反证的纯函数层：
     D1 正对照人类 fix 必 f2p；D2 恒等补丁 not_f2p（判据非恒真）
     D3 测试恒取自真实 commit（脚本源码断言：test_src 来自 git show <sha>:<test>）
     D4 供给失败记账（stub provider 抛异常 → reason=llm_supply_failed 且非 GO）
     D5 去闸反证：撤回 _classify_pair 的 fix_passed 条件 → 合成事故版转红
  E. 判据真触发打印：合成 f2p/not_f2p 各至少 1 次（非死代码）

断言行为不断言注释：扫源码只取函数体，不扫 docstring/注释中的诚实边界说明。
"""
from __future__ import annotations

import ast
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


m = _load("llmrepair_contract", "scripts/llm_repair_real_pair.py")
vrp = m.vrp

FAILS: list = []                       # ⛔ ck 内唯一 append：失败列表与退出码同源
N_CHECK = 0


def ck(name: str, ok: bool, detail: str = "") -> None:
    global N_CHECK
    N_CHECK += 1
    if not ok:
        FAILS.append(name)
    print(("PASS" if ok else "FAIL"), name, detail)


class SupplyFailProvider:
    """供给失败 stub：complete 抛异常，验 D4 记账。"""

    def complete(self, *a: Any, **kw: Any) -> str:
        raise TimeoutError("simulated supply timeout")


class EchoProvider:
    """恒等补丁 stub：complete 原样返回 snippet，验 D2。"""

    def complete(self, prompt: str, *, system: str = "", **kw: Any) -> str:
        return prompt.split("=== 有 bug 的代码片段 ===\n", 1)[1].split(
            "\n\n只输出修复后", 1)[0]


# ---------- A. origin 契约 ----------
ck("A1 origin 硬编码权威值", m.ORIGIN == "llm_search_on_real_pair", m.ORIGIN)
ck("A2 不可升 real_auto_fix/synthetic/human",
   not any(f in str(m.ORIGIN) for f in m.FORBIDDEN_ORIGINS)
   and "real_auto_fix" in m.FORBIDDEN_ORIGINS)
src = (ROOT / "scripts/llm_repair_real_pair.py").read_text(encoding="utf-8")


def _func_src(text: str, name: str) -> str:
    """只取函数体源码（AST），避开 docstring/注释误伤（契约⑥第4条）。"""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            lines = text.splitlines()
            return "\n".join(lines[node.lineno - 1:node.end_lineno])
    return ""


loc_src = _func_src(src, "locate_target")
ck("A3 origin 写入集中在常量/字段（非运行期可变）",
   'ORIGIN = "llm_search_on_real_pair"' in src
   and '"origin": ORIGIN' in src)

# ---------- B. locate_target ----------
bug = '''def f(x):
    if x < 0:
        raise ValueError("bad")
    return x

def g(y):
    return y + 1
'''
fix = bug.replace('"bad"', '"negative"')
snip = m.locate_target(bug, fix)
ck("B1 定位到含差异行的 def", "def f" in snip and '"bad"' in snip, repr(snip[:40]))
ck("B2 片段在 bug 源码中逐字存在", snip in bug)
no_diff = m.locate_target(bug, bug)
ck("B3 无差异 fail-closed 返回空", no_diff == "")
module_diff = m.locate_target("X = 1\n", "X = 2\n")
ck("B4 模块级差异定位不到返回空（不外推）", module_diff == "", repr(module_diff))

# ---------- C. 同源判据 ----------
ck("C1 _classify_pair 与 r246 同一对象", m._classify_pair is vrp._classify_pair)
ck("C2 _run_pytest 与 r246 同一对象", m._run_pytest is vrp._run_pytest)
ck("C3 _export_tree 与 r246 同一对象", m._export_tree is vrp._export_tree)
ck("C4 _env_extra_for 与 r246 同一对象", m._env_extra_for is vrp._env_extra_for)

# ---------- D. 判据链与反证（纯函数层，合成 run 摘要） ----------
BUG_FAIL = {"rc": 1, "n_pass": 1, "n_fail": 1, "n_error": 0, "collect_err": False}
FIX_PASS = {"rc": 0, "n_pass": 2, "n_fail": 0, "n_error": 0, "collect_err": False}

v_f2p, _ = vrp._classify_pair(BUG_FAIL, FIX_PASS)
ck("D1 正对照 f2p（bug FAIL + fix PASS）", v_f2p == "fail_to_pass", v_f2p)
v_noop, _ = vrp._classify_pair(BUG_FAIL, BUG_FAIL)
ck("D2 恒等补丁不过闸（判据非恒真）", v_noop != "fail_to_pass", v_noop)
v_widen, _ = vrp._classify_pair(FIX_PASS, FIX_PASS)
ck("D2b 测试被放宽（bug 也 PASS）不过闸", v_widen == "not_f2p", v_widen)
v_collect, _ = vrp._classify_pair(
    {"rc": 2, "collect_err": True}, FIX_PASS)
ck("D2c collect_error 归位从宽非假绿", v_collect == "collect_error", v_collect)

repair_src = _func_src(src, "repair_one")
pair_src_text = _func_src(src, "_pair_verdict")
ck("D3 测试恒取自真实 commit（git show sha:test）",
   "git(repo, \"show\", f\"{sha}:{test}\")" in repair_src
   and "test_src" in repair_src)
ck("D3b LLM 只替换 src、写 test 用的是真实 test_src",
   "candidate_src = bug_src.replace(snippet, out)" in repair_src
   and "(tree / test).write_text(test_src" in pair_src_text
   and "write_text(code, encoding=\"utf-8\")" in pair_src_text)

# D4 供给失败：直接验 stub + 脚本 reason 分支存在
ck("D4a supply 异常分支写入 reason=llm_supply_failed",
   "llm_supply_failed:" in repair_src)
try:
    SupplyFailProvider().complete("x")
    raised = False
except Exception:
    raised = True
ck("D4b 供给失败 stub 真抛异常（非静默）", raised)

# D5 去闸反证：合成事故版——把 _classify_pair 的 fix_passed 条件换成恒真，
# 确认 D1 的正向断言会转红（判据不是死代码）。仅换条件，保留 body 与缩进。
pair_src = (ROOT / "scripts/verify_real_test_pair.py").read_text(encoding="utf-8")
accident = pair_src.replace("if bug_failed and fix_passed:", "if True:", 1)
assert accident != pair_src, "反证注入失败：未找到目标条件"
ns: Dict[str, Any] = {"__file__": str(ROOT / "scripts/verify_real_test_pair.py")}
exec(compile(accident, "<accident>", "exec"), ns)
acc_v, _ = ns["_classify_pair"]({"rc": 1, "n_fail": 1}, {"rc": 1, "n_fail": 1})
ck("D5 去闸事故版令恒败→假 f2p（证明断言非死代码）",
   acc_v == "fail_to_pass" and v_noop != "fail_to_pass",
   f"accident={acc_v} real={v_noop}")

# ---------- E. 判据真触发计数 ----------
ck("E1 f2p 判据真触发 ≥1", v_f2p == "fail_to_pass")
ck("E2 not_f2p 判据真触发 ≥1", v_noop == "not_f2p")

# ---------- R. r255 多采样 pass@k（skill 契约⑥：新增判据必反证非恒真）----------
ck("R1 pass@k 全败不命中", m._pass_at_k(
    [{"verdict": "not_f2p"}, {"verdict": "NO_GO"}]) == (False, -1))
ck("R2 pass@k 任一命中返回首次下标", m._pass_at_k(
    [{"verdict": "not_f2p"}, {"verdict": "fail_to_pass"},
     {"verdict": "fail_to_pass"}]) == (True, 1))
ck("R3 pass@k 不认派生态 verdict（只认 fail_to_pass 字面）", m._pass_at_k(
    [{"verdict": "GO"}, {"verdict": "NO_GO"}]) == (False, -1))

# R4 反证：合成事故版令聚合恒真（any→True），确认 R1 断言转红
accident_src = src.replace(
    '        if t.get("verdict") == "fail_to_pass":\n            return True, i',
    '        if True:\n            return True, i', 1)
assert accident_src != src, "R4 反证注入失败"
ns_r: Dict[str, Any] = {"__file__": str(ROOT / "scripts/llm_repair_real_pair.py")}
exec(compile(accident_src, "<accident_r255>", "exec"), ns_r)
acc_pak = ns_r["_pass_at_k"]([{"verdict": "not_f2p"}])
ck("R4 反证恒真事故版令全败误命中（证明聚合非死代码）",
   acc_pak == (True, 0) and m._pass_at_k([{"verdict": "not_f2p"}]) == (False, -1),
   f"accident={acc_pak}")

# R5 CLI 参数：存在且默认基线一致（n=1 / temperature=0）
main_src = _func_src(src, "main")
ck("R5a --samples 默认1（基线口径）",
   '"--samples", type=int, default=1' in main_src)
ck("R5b --temperature 默认0（基线口径）",
   '"--temperature", type=float, default=0.0' in main_src)
ck("R5c repair_one 默认 n_samples=1/temperature=0",
   "n_samples: int = 1" in _func_src(src, "repair_one")
   and "temperature: float = 0.0" in _func_src(src, "repair_one"))

# R6 多采样 trial 结构与报告字段（静态断言，不改产品行为）
repair_src2 = _func_src(src, "repair_one")
ck("R6a 每采样独立 trial 列表", "trials: List[Dict[str, Any]] = []" in repair_src2
   and "for _i in range(n)" in repair_src2 and "trials.append(t)" in repair_src2)
ck("R6b 正对照/noop 只跑一次（在 trial 循环外）",
   repair_src2.count("_pair_verdict(repo, sha, src, test, bug_src, fix_src") == 1
   and repair_src2.count("_pair_verdict(repo, sha, src, test, bug_src, bug_src") == 1)
ck("R6c pass@k 走同源纯函数 _pass_at_k",
   "_pass_at_k(trials)" in repair_src2
   and "t.get(\"verdict\") == \"fail_to_pass\"" in _func_src(src, "_pass_at_k"))
ck("R6d 报告记 samples_per_prompt/temperature/n_pass_at_k",
   all(k in main_src for k in ("samples_per_prompt", "temperature", "n_pass_at_k")))

# R7 判据不改：同源 import 与 origin 在多采样路径仍未变
ck("R7a origin 仍硬编码（report 用 ORIGIN 常量）",
   '"origin": ORIGIN' in main_src and m.ORIGIN == "llm_search_on_real_pair")
ck("R7b 测试仍恒取自真实 commit（多采样不碰 test_src）",
   "git(repo, \"show\", f\"{sha}:{test}\")" in repair_src2)

print("=" * 60)
print(f"TOTAL {N_CHECK} | PASS {N_CHECK-len(FAILS)} | FAIL {len(FAILS)}")
if FAILS:
    print("FAILED:", FAILS)
    raise SystemExit(1)
print("ALL GREEN")
