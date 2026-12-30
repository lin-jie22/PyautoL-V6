#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""契约：r294 B2 三臂逐位数值参照点反证组（原生 ck 协议，CI 零依赖、秒级）。

只测纯函数、硬编码期望值与 fail-closed；真跑入口为
scripts/measurement_three_arm.py --run --worktree <隔离树> --authority <权威读数>，分账（规则240）。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import measurement_three_arm as M  # noqa: E402
import probe_consistency as P  # noqa: E402

FAILS: list[str] = []


def ck(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'PASS' if cond else 'FAIL'} {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)
    return bool(cond)


def _injected(n=20, red=20):
    return [{"tag": f"W{i:03d}", "precise_red": i < red} for i in range(n)]


def _good():
    arms = M.compute_three_arm(_injected(20, 20), placebo_fast_green=True,
                               placebo_full_green=True)
    return arms, M.judge_three_arm(arms, l3_ok=True, p2_disjoint=True, st_ok=True)


def main() -> int:
    print("M 组：r294 B2 三臂逐位数值参照点反证（证明判据不是死代码）")

    arms, res = _good()
    ck("M1 三臂 1.0000 > 0.5000 > 0.0000 且严格序成立",
       arms["oracle"] == 1.0 and arms["partial"] == 0.5 and arms["null"] == 0.0
       and res["strict_order"] and res["ok"], str(arms))
    ck("M1b 期望值硬编码且 partial ≠ V1 的 0.6194（不照抄）",
       M.EXPECTED_ORACLE == 1.0 and M.EXPECTED_PARTIAL == 0.5 and M.EXPECTED_NULL == 0.0
       and M.EXPECTED_PARTIAL != 0.6194)

    leak = M.compute_three_arm(_injected(20, 19), placebo_fast_green=True,
                               placebo_full_green=True)
    ck("M2 oracle 漏检 1 条 ⇒ ok=False",
       M.judge_three_arm(leak, l3_ok=True, p2_disjoint=True, st_ok=True)["ok"] is False)
    allinj = M.compute_three_arm(_injected(20, 20), placebo_fast_green=True,
                                 placebo_full_green=True, partial_injected=10)
    ck("M3 partial 全注入落端点 1.0 ⇒ 严格序失败（中间值构造有牙）",
       allinj["partial"] == 1.0
       and M.judge_three_arm(allinj, l3_ok=True, p2_disjoint=True, st_ok=True)["ok"] is False)
    fp = M.compute_three_arm(_injected(20, 20), placebo_fast_green=False,
                             placebo_full_green=True)
    ck("M4 安慰剂臂误报 ⇒ null=1.0、严格序失败、ok=False",
       fp["null"] == 1.0
       and M.judge_three_arm(fp, l3_ok=True, p2_disjoint=True, st_ok=True)["ok"] is False)
    ck("M5 L3 / P2 零交集 / 静态任一失败 ⇒ ok=False",
       all(M.judge_three_arm(arms, l3_ok=l3, p2_disjoint=p2, st_ok=st)["ok"] is False
           for l3, p2, st in [(False, True, True), (True, False, True), (True, True, False)]))
    ck("M6 两次逐位一致比较：任一位漂移即 False",
       M.compare_exact(res, res) is True
       and M.compare_exact(res, {**res, "partial": 0.5001}) is False
       and M.compare_exact(res, {**res, "null": 0.0001}) is False)

    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "measurement_three_arm.py"),
                           "--run"], capture_output=True, text=True)
    ck("M7 --run 缺 worktree/authority ⇒ rc=2 fail-closed", proc.returncode == 2)
    proc_main = subprocess.run([sys.executable, str(ROOT / "scripts" / "measurement_three_arm.py"),
                                "--run", "--worktree", str(ROOT), "--authority", "x.json"],
                               capture_output=True, text=True)
    ck("M7b --run 指向主仓 ⇒ rc=2 fail-closed", proc_main.returncode == 2)
    ck("M8 同源 r270 冻结 20 锚 + P2 零交集",
       len(P.FROZEN_SAMPLE_TAGS) == 20
       and not (set(P.FROZEN_SAMPLE_TAGS) & set(P.derived_random_controls()))
       and "不照抄" in res["boundary"])

    print(f"\n{'✅ 全部通过' if not FAILS else f'❌ {len(FAILS)} 项未通过：'}")
    for f in FAILS:
        print(f"   - {f}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
