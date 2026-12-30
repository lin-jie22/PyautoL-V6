#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r294 B1：撤回态噪声地板读数（T=0 跨请求独立确认，脚本层独立通道）。

命题：同一 caliber 下，洁净 tree 上对冻结样本做 repeat 次独立跨请求读数，
噪声地板（非预期红 / 总读数）应为 0；并注入 1 条真实事故版确认判据不是死代码。

纪律：
  · caliber 四键 content_hash / seed / repeat / wait_terminal；供给侧状态不入闸；
    缺失键用 _MISSING 哨兵，不用默认值（eval-standard-anchoring 契约①）。
  · 判据同源：复用 withdraw_check.parse_contract_output / run_one_contract / Mutator
    与 probe_consistency.FROZEN_SAMPLE_TAGS，不另写判据（契约⑥）。
  · 不接默认链、不进 CI；--run 必须显式给隔离 --worktree（fail-closed，rc=2）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import withdraw_check as W  # noqa: E402
import withdraw_cases as C  # noqa: E402
import probe_consistency as P  # noqa: E402

_MISSING = "__MISSING__"
CALIBER_KEYS = ("content_hash", "seed", "repeat", "wait_terminal")
DEFAULT_SEED = 0
DEFAULT_REPEAT = 4
DEFAULT_TIMEOUT = 600


def caliber_of(root: Path = ROOT, *, seed: int = DEFAULT_SEED,
               repeat: int = DEFAULT_REPEAT, wait_terminal: bool = True,
               caliber: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """生成/核验 caliber；显式传入时缺键用 _MISSING 哨兵，不静默补默认值。"""
    if caliber is not None:
        return {k: caliber.get(k, _MISSING) for k in CALIBER_KEYS}
    parts = [P.__file__, W.__file__, C.__file__]
    for tag in P.FROZEN_SAMPLE_TAGS:
        row = next(c for c in C.CASES if c[0] == tag)
        parts.append(str(root / "tests" / row[4]))
    h = hashlib.sha256()
    for p in sorted(set(str(x) for x in parts)):
        f = Path(p)
        h.update(p.encode("utf-8"))
        h.update(f.read_bytes() if f.is_file() else b"__MISSING_FILE__")
    return {"content_hash": h.hexdigest()[:16], "seed": seed,
            "repeat": repeat, "wait_terminal": wait_terminal}


def caliber_ok(cal: Dict[str, Any]) -> Tuple[bool, List[str]]:
    bad = [k for k in CALIBER_KEYS if cal.get(k, _MISSING) == _MISSING]
    if cal.get("seed") not in (None, _MISSING) and cal["seed"] != DEFAULT_SEED:
        bad.append("seed != 0 (T=0 口径)")
    if cal.get("repeat") not in (None, _MISSING) and (not isinstance(cal["repeat"], int) or cal["repeat"] < 4):
        bad.append("repeat < 4")
    if cal.get("wait_terminal") is False:
        bad.append("wait_terminal=False")
    return not bad, bad


def is_clean_reading(rc: int, out: Dict[str, Any]) -> bool:
    """洁净态由退出码、逐条失败数与崩溃栈判定，不看 has_fail_summary。

    ⛔ 同源 `parse_contract_output` 的 `has_fail_summary` 语义是「存在汇总行」，
    包含 `24/24 passed` / `pass=56 fail=0` 等全绿汇总，不能当作失败信号；
    以它判洁净会把 3 条全绿契约误记成噪声 0.15（r294 B1 真跑实测）。
    """
    return rc == 0 and out["n_fail"] == 0 and out["tracebacks"] == 0


def one_reading(tree: Path, target: str, timeout: int = DEFAULT_TIMEOUT) -> Dict[str, Any]:
    """单次独立跨请求读数；只读执行，不写盘。"""
    rc, out = W.run_one_contract(tree, "tests/" + target, timeout=timeout)
    clean = is_clean_reading(rc, out)
    return {"rc": rc, "clean": clean, "n_fail": out["n_fail"],
            "has_fail_summary": out["has_fail_summary"],
            "tracebacks": out["tracebacks"], "ok_line": out["ok_line"],
            "fail_names": out["fail_names"][:5]}


def measure(tree: Path, cases: Sequence[tuple], *, repeat: int = DEFAULT_REPEAT,
            timeout: int = DEFAULT_TIMEOUT) -> Dict[str, Any]:
    """洁净 tree 上按 repeat 次独立跨请求测量；返回噪声地板与逐次证据。"""
    readings: List[Dict[str, Any]] = []
    for case in cases:
        tag, _rel, _old, _new, target, _kw, _cp = case
        for k in range(repeat):
            r = one_reading(tree, target, timeout=timeout)
            r["tag"] = tag
            r["repeat_index"] = k
            readings.append(r)
    n_unexpected_red = sum(1 for r in readings if not r["clean"])
    total = len(readings)
    return {"n_samples": len(cases), "repeat": repeat, "total": total,
            "n_unexpected_red": n_unexpected_red,
            "noise_floor": round(n_unexpected_red / total, 6) if total else None,
            "readings": readings}


def accident_detection(tree: Path, bak: Path, case: tuple,
                       timeout: int = DEFAULT_TIMEOUT) -> Dict[str, Any]:
    """注入 1 条真实事故版，确认同口径判据能精确检红并逐字节还原。"""
    tag, _rel, _old, _new, target, expect_kw, coupled = case
    mut = W.Mutator(tree, bak)
    try:
        ok, why = mut.apply(case[1], case[2], case[3])
        if not ok:
            return {"tag": tag, "applied": False, "why": why, "detected": False, "restored": True}
        try:
            rc, out = W.run_one_contract(tree, "tests/" + target, timeout=timeout)
        except Exception as exc:  # noqa: BLE001
            return {"tag": tag, "applied": True, "detected": False,
                    "why": f"runner error: {type(exc).__name__}", "restored": mut.restore()}
        precise, reason = W.judge_precise_red(out, expect_kw, coupled)
        return {"tag": tag, "applied": True, "rc": rc, "detected": precise,
                "reason": reason, "n_fail": out["n_fail"], "restored": mut.restore()}
    finally:
        mut.restore_all()


def evaluate(meas: Dict[str, Any], acc: Dict[str, Any], cal: Dict[str, Any]) -> Dict[str, Any]:
    cal_ok, cal_bad = caliber_ok(cal)
    ok = (cal_ok and meas["total"] > 0 and meas["noise_floor"] == 0.0
          and acc.get("detected") is True and acc.get("restored") is True)
    return {"ok": ok, "caliber": cal, "caliber_ok": cal_ok, "caliber_bad": cal_bad,
            "n_samples": meas["n_samples"], "repeat": meas["repeat"],
            "total": meas["total"], "n_unexpected_red": meas["n_unexpected_red"],
            "noise_floor": meas["noise_floor"],
            "accident_detection": acc,
            "boundary": ("仅本 caliber 与所选冻结样本；不外推全 147 份契约或生产链，"
                         "不借用 V1 噪声地板读数；供给状态不入 caliber")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--worktree", help="隔离 worktree 路径（--run 必填，fail-closed）")
    ap.add_argument("--bak", default="/tmp/v6_b1_noise_bak")
    ap.add_argument("--repeat", type=int, default=DEFAULT_REPEAT)
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    ap.add_argument("--compare", help="上一次读数 JSON，若给则要求两次逐位一致")
    a = ap.parse_args()
    if not a.run:
        ap.error("--run required (use --static via contract script)")
    if not a.worktree:
        print("NOT_GIVEN_ISOLATED_WORKTREE rc=2", flush=True)
        return 2
    tree = Path(a.worktree).resolve()
    if tree == ROOT.resolve():
        print("MAIN_TREE_FORBIDDEN rc=2", flush=True)
        return 2
    by_tag = {c[0]: c for c in C.CASES}
    cases = [by_tag[t] for t in P.FROZEN_SAMPLE_TAGS]
    cal = caliber_of(ROOT, repeat=a.repeat)
    meas = measure(tree, cases, repeat=a.repeat, timeout=a.timeout)
    acc = accident_detection(tree, Path(a.bak), cases[0], timeout=a.timeout)
    res = evaluate(meas, acc, cal)
    if a.compare:
        prev = json.loads(Path(a.compare).read_text(encoding="utf-8"))
        res["compare_identical"] = (
            prev.get("noise_floor") == res["noise_floor"]
            and prev.get("total") == res["total"]
            and prev.get("caliber", {}).get("content_hash") == res["caliber"]["content_hash"])
        res["ok"] = res["ok"] and res["compare_identical"]
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
