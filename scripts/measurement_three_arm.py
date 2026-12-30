#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r294 B2：三臂逐位可复现数值参照点（oracle / partial / null，脚本层独立通道）。

复用 r270 probe_consistency 的冻结 20 锚与 P1/P2/P3 反证组，不另写判据（契约⑥）：
  · oracle 臂：冻结 20 锚全部注入单条 if 退化 ⇒ 期望 1.0000（20/20 精确红）；
  · partial 臂：确定性取前 10 条，前 5 条注入 + 后 5 条洁净 ⇒ 期望 0.5000
    （按计划 §3.1 中间参照点要求细化：若 10 条全注入则仍得 1.0，失去中间值；
    按 §3.2 重选构造，不调阈值）；
  · null 臂：P3 纯注释安慰剂臂（落非钉死文件）全量绿 ⇒ 误报率 0.0000。

期望值硬编码（规则 68：不 import 生产常量作 oracle）；不接默认链/CI；不外推到其余锚。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import probe_consistency as P  # noqa: E402

EXPECTED_ORACLE = 1.0
EXPECTED_PARTIAL = 0.5
EXPECTED_NULL = 0.0
PARTIAL_TOTAL = 10
PARTIAL_INJECTED = 5
ARM_KEYS = ("oracle", "partial", "null")


def compute_three_arm(injected: Sequence[Dict[str, Any]], *,
                      placebo_fast_green: bool, placebo_full_green: bool,
                      partial_total: int = PARTIAL_TOTAL,
                      partial_injected: int = PARTIAL_INJECTED) -> Dict[str, Any]:
    """从同源注入结果计算三臂数值（纯函数，零写盘）。"""
    n_oracle = len(injected)
    oracle_red = sum(1 for r in injected if r.get("precise_red") is True)
    n_p = min(partial_total, n_oracle)
    n_inj = min(partial_injected, n_p)
    partial_red = sum(1 for r in injected[:n_inj] if r.get("precise_red") is True)
    # 后 n_p - n_inj 条保持洁净态（由 L2 probe_clean 保证全绿），故其误报数为 0
    placebo_clean = bool(placebo_fast_green and placebo_full_green)
    return {
        "n_oracle": n_oracle, "n_oracle_red": oracle_red,
        "oracle": round(oracle_red / n_oracle, 4) if n_oracle else None,
        "n_partial": n_p, "n_partial_injected": n_inj,
        "n_partial_red": partial_red,
        "partial": round(partial_red / n_p, 4) if n_p else None,
        "placebo_clean": placebo_clean,
        "null": 0.0 if placebo_clean else 1.0,
        "strict_order": None,
    }


def judge_three_arm(res: Dict[str, Any], *, l3_ok: bool, p2_disjoint: bool,
                    st_ok: bool) -> Dict[str, Any]:
    """三臂严格序 + 期望值硬编码对拍 + r270 P1/P2/P3 全立。"""
    o, p, n = res.get("oracle"), res.get("partial"), res.get("null")
    order = (o is not None and p is not None and n is not None and o > p > n)
    res["strict_order"] = order
    expected_ok = (o == EXPECTED_ORACLE and p == EXPECTED_PARTIAL and n == EXPECTED_NULL)
    ok = bool(st_ok and l3_ok and p2_disjoint and order and expected_ok)
    return {"ok": ok, "oracle": o, "partial": p, "null": n,
            "expected": {"oracle": EXPECTED_ORACLE, "partial": EXPECTED_PARTIAL,
                         "null": EXPECTED_NULL},
            "expected_ok": expected_ok, "strict_order": order,
            "l3_ok": bool(l3_ok), "p2_disjoint": bool(p2_disjoint),
            "static_ok": bool(st_ok),
            "boundary": ("仅 r270 冻结 20 锚与同源三臂；不照抄 V1 的 1.0000/0.0000/0.6194，"
                         "不外推 15 条已救回锚/33 条不可撤回/其余锚，不宣称生产端到端真修复")}


def compare_exact(cur: Dict[str, Any], prev: Dict[str, Any]) -> bool:
    """两次独立运行三臂数值逐位一致（规则：逐位可复现）。"""
    return all(cur.get(k) == prev.get(k) for k in ARM_KEYS)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--worktree", help="隔离 worktree 路径（--run 必填，fail-closed）")
    ap.add_argument("--authority", help="同 HEAD 权威全量读数 JSON（--run 必填，fail-closed）")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--with-placebo-full", action="store_true",
                    help="安慰剂臂跑全量真跑（默认 False=快检，--run 建议显式开启）")
    ap.add_argument("--compare", help="上一次读数 JSON，要求三臂逐位一致")
    a = ap.parse_args()
    if not a.run:
        ap.error("--run required (use --static via contract script)")
    if not a.worktree or not a.authority:
        print("MISSING_WORKTREE_OR_AUTHORITY rc=2", flush=True)
        return 2
    tree = Path(a.worktree).resolve()
    if tree == ROOT.resolve():
        print("MAIN_TREE_FORBIDDEN rc=2", flush=True)
        return 2
    cons = P.run_consistency(tree, Path(a.authority).resolve(),
                             timeout=a.timeout, with_placebo_full=a.with_placebo_full)
    if cons.get("fail_closed"):
        print(json.dumps({"ok": False, "fail_closed": True, "stage": cons.get("stage")},
                         ensure_ascii=False, indent=2))
        return 2
    arms = compute_three_arm(
        cons["injected"],
        placebo_fast_green=bool((cons.get("placebo") or {}).get("fast_green")),
        placebo_full_green=bool((cons.get("placebo") or {}).get("full_green")),
    )
    res = judge_three_arm(
        arms, l3_ok=(cons.get("l3_controls") or {}).get("ok"),
        p2_disjoint=cons.get("p2_target_disjoint"),
        st_ok=(cons.get("static") or {}).get("ok"),
    )
    res["consistency_ok"] = cons.get("ok")
    res["ok"] = res["ok"] and bool(cons.get("ok"))
    if a.compare:
        prev = json.loads(Path(a.compare).read_text(encoding="utf-8"))
        res["compare_identical"] = compare_exact(res, prev)
        res["ok"] = res["ok"] and res["compare_identical"]
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
