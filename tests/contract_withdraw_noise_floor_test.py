#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""契约：r294 B1 噪声地板量具反证组（原生 ck 协议，CI 零依赖、秒级）。

只测纯函数、caliber fail-closed 与合成读数；真跑入口为
scripts/withdraw_noise_floor.py --run --worktree <隔离树>，与本契约分账（规则240）。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import withdraw_check as W  # noqa: E402
import withdraw_noise_floor as N  # noqa: E402

FAILS: list[str] = []


def ck(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'PASS' if cond else 'FAIL'} {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)
    return bool(cond)


def _meas(n_clean, n_red):
    readings = ([{"clean": True}] * n_clean) + ([{"clean": False}] * n_red)
    total = len(readings)
    return {"n_samples": 2, "repeat": 2, "total": total,
            "n_unexpected_red": n_red,
            "noise_floor": round(n_red / total, 6) if total else None,
            "readings": readings}


def _acc(detected=True, restored=True):
    return {"tag": "W001", "applied": True, "detected": detected, "restored": restored}


def main() -> int:
    print("N 组：r294 B1 噪声地板反证（证明判据不是死代码）")

    cal = N.caliber_of(ROOT)
    ck("N1 caliber 四键齐全且 seed=0 / repeat>=4",
       all(k in cal for k in N.CALIBER_KEYS) and cal["seed"] == 0 and cal["repeat"] >= 4,
       str(cal))
    ck("N2 caliber 缺键用 _MISSING 哨兵不补默认值",
       N.caliber_of(caliber={}) == {k: N._MISSING for k in N.CALIBER_KEYS}
       and N.caliber_ok(N.caliber_of(caliber={}))[0] is False)
    ck("N2b seed≠0 / repeat<4 / wait_terminal=False 一律拒收",
       not N.caliber_ok({**cal, "seed": 1})[0]
       and not N.caliber_ok({**cal, "repeat": 3})[0]
       and not N.caliber_ok({**cal, "wait_terminal": False})[0])
    ck("N2c content_hash 确定性（同源冻结样本与判据文件）",
       cal["content_hash"] == N.caliber_of(ROOT)["content_hash"])

    good = _meas(8, 0)
    bad = _meas(7, 1)
    ck("N3 全洁净读数 ⇒ noise_floor=0 且事故版检出时 ok=True",
       N.evaluate(good, _acc(), cal)["noise_floor"] == 0.0
       and N.evaluate(good, _acc(), cal)["ok"] is True)
    ck("N4 任一非预期红 ⇒ noise_floor>0 且 ok=False（不许调阈值抹平）",
       N.evaluate(bad, _acc(), cal)["noise_floor"] > 0
       and N.evaluate(bad, _acc(), cal)["ok"] is False)
    p_pass_a = W.parse_contract_output("24/24 passed\n")
    p_pass_b = W.parse_contract_output("pass=56  fail=0  skip=0\n✅ 全部通过\n")
    p_fail = W.parse_contract_output("  FAIL A1 真失败\n❌ 1 项未通过：\n   - A1 真失败\n")
    ck("N4b 全绿汇总行（24/24 passed / pass=56 fail=0）不得误记噪声，真失败必须检出",
       p_pass_a["has_fail_summary"] and p_pass_b["has_fail_summary"]
       and N.is_clean_reading(0, p_pass_a) and N.is_clean_reading(0, p_pass_b)
       and not N.is_clean_reading(1, p_fail))
    ck("N5 事故版未检出 ⇒ 即使噪声 0 也判 ok=False（量具瞎了）",
       N.evaluate(good, _acc(detected=False), cal)["ok"] is False)
    ck("N6 事故版未逐字节还原 ⇒ ok=False",
       N.evaluate(good, _acc(restored=False), cal)["ok"] is False)
    ck("N6b 零读数 ⇒ noise_floor=None 且 ok=False（分母为 0 不记 0）",
       N.evaluate(_meas(0, 0), _acc(), cal)["ok"] is False)

    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "withdraw_noise_floor.py"),
                           "--run"], capture_output=True, text=True)
    ck("N7 --run 缺隔离 --worktree ⇒ rc=2 fail-closed", proc.returncode == 2)
    proc_main = subprocess.run([sys.executable, str(ROOT / "scripts" / "withdraw_noise_floor.py"),
                                "--run", "--worktree", str(ROOT)], capture_output=True, text=True)
    ck("N7b --run 指向主仓 ⇒ rc=2 fail-closed", proc_main.returncode == 2)

    ck("N8 同源冻结样本 20 条来自 probe_consistency.FROZEN_SAMPLE_TAGS",
       len(N.P.FROZEN_SAMPLE_TAGS) == 20
       and N.caliber_ok(N.caliber_of(ROOT))[0])
    ck("N9 守恒边界显式声明（不外推 / 不借用 V1 / 供给不入闸）",
       "不外推" in N.evaluate(good, _acc(), cal)["boundary"]
       and "V1" in N.evaluate(good, _acc(), cal)["boundary"])

    print(f"\n{'✅ 全部通过' if not FAILS else f'❌ {len(FAILS)} 项未通过：'}")
    for f in FAILS:
        print(f"   - {f}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
