#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""契约：r272 多定位采样 × 差分验证探针反证组（原生 ck 协议，CI 零依赖、秒级）。

只测纯函数、StubProvider 全链路与只读/无 oracle 边界；不真调 LLM、不真跑 pytest。
真跑入口为 scripts/llm_multiloc_probe.py --static / 真仓单 bug，与本契约分账（规则240）。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import llm_multiloc_probe as M  # noqa: E402

FAILS: list[str] = []


def ck(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'PASS' if cond else 'FAIL'} {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)
    return bool(cond)


SRC = ("def f(x):\n    return x + 1\n\n"
       "def g(x):\n    return x * 2\n\n"
       "def h(x):\n    return x - 1\n")
B_FAIL = {"rc": 1, "n_pass": 1, "n_fail": 2, "n_error": 0, "collect_err": False}
F_OK = {"rc": 0, "n_pass": 3, "n_fail": 0, "n_error": 0, "collect_err": False}
F_BAD = {"rc": 1, "n_pass": 1, "n_fail": 2, "n_error": 0, "collect_err": False}
B_PASS = {"rc": 0, "n_pass": 3, "n_fail": 0, "n_error": 0, "collect_err": False}


def _main():
    print("Q 组：r272 多定位采样 × 差分验证探针反证（证明判据与排序非死代码）")

    # Q1 位置目录确定性 + 语法错 fail-closed
    cat = M.definition_catalog(SRC)
    ck("Q1 AST 位置目录确定性且覆盖三个定义",
       [x["qualname"] for x in cat] == ["f", "g", "h"]
       and [x["id"] for x in cat] == ["L00", "L01", "L02"],
       str([x["qualname"] for x in cat]))
    try:
        M.definition_catalog("def f(:\n")
        syn_ok = False
    except SyntaxError:
        syn_ok = True
    ck("Q1b 语法错误位置目录 fail-closed", syn_ok)

    # Q2 位置提示不含 oracle（无真修复 diff、无测试源码）且显式列禁选位置
    prompt = M.build_location_prompt("fix issue", cat, ["L00"])
    ck("Q2 位置提示显式禁已选且不泄漏 fix diff/测试源码",
       "已排除位置" in prompt and "L00" in prompt.split("=== issue")[0]
       and "L00" not in prompt.split("=== 候选位置清单 ===")[1]
       and "apparent_index" not in prompt and "pytest" not in prompt and "assert " not in prompt)

    # Q3 位置编号解析只认合法未禁 id
    ck("Q3 位置解析拒非法/已禁编号",
       M.parse_location_id("我认为是 L00", cat, ["L00"]) is None
       and M.parse_location_id("随便 L99", cat) is None
       and M.parse_location_id("先 L02 再 L01", cat, ["L02"]) == "L01")

    # Q4 多定位采样：显式禁已选 ⇒ N 个互异位置，重复输出记账
    prov = M.StubProvider(["L00", "L01", "L01", "L02"])
    loc = M.sample_locations(prov, "fix issue", cat, 3)
    ck("Q4 多定位采样得 3 个互异位置且记账重复拒绝",
       loc["locations"] == ["L00", "L01", "L02"]
       and loc["n_rejected"] == 1 and not loc["shortfall"], str(loc))

    # Q5 预算耗尽 shortfall=True，不伪造补齐
    short = M.sample_locations(M.StubProvider(["L00"]), "fix", cat, 3,
                               max_rounds_factor=2)
    ck("Q5 预算耗尽 shortfall=True 不伪造补齐",
       short["locations"] == ["L00"] and short["shortfall"] is True)

    # Q6 n_locations 超目录规模 fail-closed
    try:
        M.sample_locations(prov, "fix", cat, 99)
        over_ok = False
    except ValueError:
        over_ok = True
    ck("Q6 n_locations 超目录规模 fail-closed", over_ok)

    # Q7 形态校验：同签名、语法合法、非恒等
    snip = cat[0]["snippet"]
    ck("Q7 形态校验拒恒等/换签名/语法错/非定义",
       M.shape_ok(snip, snip)[0] is False
       and M.shape_ok("def other(x):\n    return x + 2\n", snip)[0] is False
       and M.shape_ok("def f(x):\n    return (\n", snip)[0] is False
       and M.shape_ok("not code", snip)[0] is False
       and M.shape_ok("def f(x):\n    return x + 2\n", snip)[0] is True)

    # Q8 differential_score 四象限：仅 reverted 红 ∧ patched 绿 有差分证据
    q_yes = M.differential_score(B_FAIL, F_OK)
    q_no1 = M.differential_score(B_FAIL, F_BAD)
    q_no2 = M.differential_score(B_PASS, F_OK)
    q_no3 = M.differential_score(B_PASS, F_BAD)
    q_err = M.differential_score({"collect_err": True}, F_OK)
    ck("Q8 差分验证四象限与 collect_error 归位",
       q_yes["differential_ok"] is True and q_yes["verdict"] == "fail_to_pass"
       and all(not x["differential_ok"] and x["verdict"] == "not_f2p"
               for x in (q_no1, q_no2, q_no3))
       and q_err["verdict"] == "collect_error" and not q_err["differential_ok"])

    # Q9 差分证据计撤回树独立失败条数（非 patched 通过总数）
    ck("Q9 差分证据=撤回树失败断言数而非 patched 通过总数",
       q_yes["differential_evidence"] == 2 and q_no1["differential_evidence"] == 0)

    # Q10 确定性排序：差分证据高者 top1 且 selected 唯一
    rows = M.score_and_rank([
        {"location": "L00", "sample": 0, "shape_ok": True, "cand_full": "weak"},
        {"location": "L01", "sample": 0, "shape_ok": True, "cand_full": "strong"},
        {"location": "L02", "sample": 0, "shape_ok": False, "shape_reason": "noop"},
    ], lambda c: (B_FAIL, F_OK if c == "strong" else F_BAD))
    ck("Q10 差分证据决定排序且 selected 唯一",
       rows[0]["location"] == "L01" and rows[0]["selected"] is True
       and sum(1 for r in rows if r["selected"]) == 1
       and rows[2]["verdict"] == "NO_GO", str([(r["location"], r["differential_evidence"]) for r in rows]))

    # Q11 恒真重排反证：恒真差分分把真修复挤到非首位 ⇒ 选择转红
    def _constant_diff(b, f):
        verdict, reason = M._classify_pair(b, f)      # 权威裁决保持同源不变
        return {"differential_ok": True,              # 仅排序信号被恒真污染
                "differential_evidence": 9 if f.get("rc") != 0 else 1,
                "verdict": verdict, "reason": reason}

    constant_rows = M.score_and_rank([
        {"location": "L00", "sample": 0, "shape_ok": True, "cand_full": "truefix"},
        {"location": "L01", "sample": 0, "shape_ok": True, "cand_full": "decoy"},
    ], lambda c: (B_FAIL, F_OK if c == "truefix" else F_BAD),
       diff_fn=_constant_diff)
    ck("Q11 恒真差分重排令 top1 非真修复 ⇒ 选择判据可证伪",
       constant_rows[0]["cand_full"] == "decoy"
       and not M.summarize(constant_rows, loc)["selected_true_fix"])

    # Q12 覆盖 × 选择分账：池内有真修复但 top1 非真修复 ⇒ coverage=True/selection=False
    mixed = M.score_and_rank([
        {"location": "L00", "sample": 0, "shape_ok": True, "cand_full": "true"},
        {"location": "L01", "sample": 0, "shape_ok": True, "cand_full": "decoy"},
    ], lambda c: (B_FAIL, F_OK if c == "true" else F_BAD),
       diff_fn=lambda b, f: {"differential_ok": True,
                             "differential_evidence": 9 if f.get("rc") != 0 else 1,
                             "verdict": "fail_to_pass" if f.get("rc") == 0 else "not_f2p",
                             "reason": "injected"})
    s_mix = M.summarize(mixed, loc)
    ck("Q12 覆盖与选择分账不被 coverage 冒充 selection",
       s_mix["coverage"] is True and s_mix["n_f2p"] == 1
       and s_mix["selected_true_fix"] is False)

    # Q13 空集 fail-closed（不伪造通过）
    s_empty = M.summarize([], {"locations": [], "shortfall": True})
    ck("Q13 空候选集 fail-closed",
       s_empty["n_candidates"] == 0 and s_empty["top1_verdict"] == "no_candidate"
       and s_empty["selected_true_fix"] is False)

    # Q14 全链路 StubProvider：生成 → 差分 → 排序，prompt 零 oracle
    stub = M.StubProvider(["L01", "def g(x):\n    return x + 3\n"])
    ll = M.sample_locations(stub, "fix g", cat, 1)
    gc = M.generate_candidates("fix g", SRC,
                               [cat[1]], stub, 1)
    ck("Q14 StubProvider 全链路生成合法候选且 prompt 无 oracle",
       ll["locations"] == ["L01"] and len(gc) == 1 and gc[0]["shape_ok"] is True
       and gc[0]["cand_min"] == SRC.replace(cat[1]["snippet"], "def g(x):\n    return x + 3")
       and all("apparent_index" not in p and "pytest" not in p and "assert " not in p
               for p in stub.prompts))

    # Q15 判据同源与 origin 锁定
    ck("Q15 判据同源 _classify_pair 且 origin 非生产 origin",
       M._classify_pair is M.lrp._classify_pair
       and M._run_pytest is M.lrp._run_pytest
       and M.lrp._run_pytest is M.lrp.vrp._run_pytest
       and M.ORIGIN == "llm_multiloc_probe"
       and M.ORIGIN not in M.lrp.FORBIDDEN_ORIGINS
       and M.ORIGIN != M.lrp.ORIGIN)

    # Q17 精确行切片映射：支持不等行数补丁、保留真仓原行、语法/前缀错 fail-closed
    full_fix = "def f(x):\n    return x + 1\n\ndef g(x):\n    return x * 2\n"
    broken_fix = "def f(x):\n    return x + 1\n"
    cand_lines = "def f(x):\n    if x > 0:\n        return x + 2\n    return x + 1\n"
    mapped = M.map_minimal_slice_to_full(broken_fix, cand_lines, full_fix)
    ck("Q17 行切片映射支持不等行数且保留真仓原行",
       mapped.startswith(cand_lines) and mapped.endswith("\ndef g(x):\n    return x * 2\n"),
       repr(mapped[-40:]))
    try:
        M.map_minimal_slice_to_full("def other():\n    pass\n", cand_lines, full_fix)
        prefix_ok = False
    except ValueError:
        prefix_ok = True
    ck("Q17b 非前缀切片 fail-closed", prefix_ok)

    # Q18 正对照注入评分层：真修复差分证据胜出（量具自证，不冒充候选覆盖）
    ctrl_rows = M.score_and_rank([
        {"location": "L00", "sample": 0, "shape_ok": True, "cand_full": "weak"},
        {"location": "CONTROL", "sample": -1, "shape_ok": True, "cand_full": "truefix"},
    ], lambda c: (B_FAIL, F_OK if c == "truefix" else F_BAD))
    ck("Q18 评分层注入真修复正对照胜出且 coverage 口径未混合",
       ctrl_rows[0]["selected"] and ctrl_rows[0]["qualname" if "qualname" in ctrl_rows[0] else "location"] == "CONTROL"
       and        ctrl_rows[0]["differential_evidence"] == 2
       and M.summarize([r for r in ctrl_rows if r["location"] != "CONTROL"],
                       loc)["coverage"] is False)

    # Q16 --static 子进程自检 rc=0（秒级、不真调 LLM/pytest）
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "llm_multiloc_probe.py"),
                           "--static"], capture_output=True, text=True)
    ck("Q16 --static 秒级自检 rc=0", proc.returncode == 0, proc.stdout[:120])

    print(f"\n{'✅ 全部通过' if not FAILS else f'❌ {len(FAILS)} 项未通过：'}")
    for f in FAILS:
        print(f"   - {f}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(_main())
