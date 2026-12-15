#!/usr/bin/env python3
"""r233（③c）：对 r230 导出的候选补丁做**独立行为对拍验真**，落盘 verdict。

⛔ 定位（用户拍板③c「完整实行」，承 r177/r231 口径硬边界）：
  - 这是**脚本层独立工具**，不接 evolve 默认链、不宣称修好真实 bug。
  - 复用的判据是 `aether/synthetic_bug_pipeline._independent_behavior`
    （独立沙箱执行取每条 call 的 passed 序列，规则198）——不复制、不重写判据。
  - r230 导出的补丁来源是 TOY/synthetic：本工具 verdict 的 `origin` 恒
    "synthetic"，**无参数可改成 real**；`claim` 只声明"独立行为相等"，
    不声明"修好真实 bug"。
  - ⛔ 归属（闭环契约①）：每条 verdict 绑 `patch_sha256`（补丁本体身份），
    不是任务文本 sha256（幽灵对象）。
  - ⛔ 写成功≠可用（第75条）：patch 与健康基准行为不等 / 跑不通一律记
    not_equal / check_error，**绝不记通过**。

⛔ 健康基准两种来源（逐字标注在 item.baseline_kind，不许混）：
  - "healthy_source"：显式 `--healthy` 真实健康源，独立沙箱实跑取 passed 序列
    （等同 synthetic_bug_pipeline 契约 D 的 v_patch==v_healthy）。
  - "criterion_expectation"：默认 TOY 模式无独立健康源，用判据期望全绿
    `[True]*n` 作健康基准（等同契约 C「健康源实跑全绿」的前提，不注入具体源码）。
    ⛔ 这不是"真实健康源对拍"，只证明"补丁在另一套执行器下仍全绿"。

用法：
    python3 scripts/verify_candidate_patch.py
        # 默认：TOY 装置现搜一份补丁（等价 r230 产物）+ 判据期望基准对拍
    python3 scripts/verify_candidate_patch.py --patch <p.patch> \
        --healthy <healthy.py> --tests <tests.json> [--out <verdict.json>]
        # 显式：三方齐备才验；缺一 fail-closed rc=2，不合成健康源
    python3 scripts/verify_candidate_patch.py --manifest <r230 manifest.json> \
        --healthy <healthy.py> --tests <tests.json>
        # 批量：逐条 patch_path 验；无 healthy/tests 记 source_unavailable
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from aether.synthetic_bug_pipeline import _independent_behavior  # noqa: E402
from scripts.probe_synth_layer import TOY_BUGGY, TOY_TESTS  # noqa: E402
from aether.synthesize import synthesize_patch  # noqa: E402

#: ⛔ 来源恒 synthetic，无参数可改 real（闭环契约② / r177 E 组）。
ORIGIN = "synthetic"
CLAIM = "independent_behavior_equal_only"


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _verify_one(patch_src: str, tests: List[Dict[str, Any]], *,
                healthy_src: Optional[str] = None,
                prelude: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """对一份补丁做独立行为对拍。⛔ 只 import 现成判据，不重写。

    健康基准二选一：healthy_src 实跑（"healthy_source"）或缺省时判据期望全绿
    （"criterion_expectation"）。⛔ 基准来源逐字写进 item.baseline_kind。
    """
    baseline_kind = "healthy_source" if healthy_src is not None else "criterion_expectation"
    item: Dict[str, Any] = {
        "patch_sha256": _sha256_text(patch_src),
        "baseline_kind": baseline_kind,
        "verdict": "check_error",
        "v_patch": [], "v_healthy": [],
        "n_tests": len(tests), "independent_eq_healthy": None,
        "remaining_unknowns": [],
    }
    try:
        v_patch = _independent_behavior(patch_src, tests, prelude)
        if healthy_src is not None:
            v_healthy = _independent_behavior(healthy_src, tests, prelude)
        else:
            #: ⛔ 判据期望全绿作基准，不注入具体健康源码。
            v_healthy = [True] * len(tests)
    except Exception as exc:                                    # noqa: BLE001
        item["verdict"] = "check_error"
        item["independent_eq_healthy"] = "error:" + type(exc).__name__
        item["remaining_unknowns"].append("independent_check_error")
        return item
    eq = (v_patch == v_healthy)
    item["v_patch"] = [bool(x) for x in v_patch]
    item["v_healthy"] = [bool(x) for x in v_healthy]
    item["independent_eq_healthy"] = eq
    if eq is True:
        item["verdict"] = "verified"
    else:
        item["verdict"] = "not_equal"
        item["remaining_unknowns"].append("patch_not_behavior_equal")
    return item


def _toy_default() -> Dict[str, Any]:
    """默认模式：现搜一份 TOY 补丁（等价 r230 产物）+ 判据期望基准对拍。"""
    r = synthesize_patch(TOY_BUGGY, TOY_TESTS)
    if not (r.found and r.patch):
        return _verify_one("", TOY_TESTS)  # 搜不出 ⇒ 行为不等/错误，不假绿
    return _verify_one(r.patch, TOY_TESTS)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--patch", default="", help="补丁本体文件（r230 .patch）")
    ap.add_argument("--healthy", default="", help="健康源文件（对照基准）")
    ap.add_argument("--tests", default="", help="判据 JSON（list[dict]）")
    ap.add_argument("--manifest", default="", help="r230 manifest.json（批量逐条验）")
    ap.add_argument("--out", default="", help="verdict JSON 落盘路径（可选）")
    args = ap.parse_args()

    items: List[Dict[str, Any]] = []
    n_sink = 0
    if args.manifest:
        # 批量：健康源/判据为全局；缺则整批 source_unavailable（fail-closed）
        if not (args.healthy and args.tests):
            rep = _report([], 0)
            rep["unknowns"] = "healthy_or_tests_missing"
            _emit(rep, args.out)
            return 0
        healthy_src = Path(args.healthy).read_text(encoding="utf-8")
        tests = json.loads(Path(args.tests).read_text(encoding="utf-8"))
        man = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        for row in man.get("rows", []):
            pp = row.get("patch_path")
            if not pp or not Path(pp).is_file():
                items.append({"verdict": "source_unavailable", "patch_sha256": None,
                              "baseline_kind": None, "remaining_unknowns": ["patch_missing"]})
                continue
            items.append(_verify_one(Path(pp).read_text(encoding="utf-8"), tests,
                                     healthy_src=healthy_src))
            n_sink += 1
    elif args.patch or args.healthy or args.tests:
        # 显式：三方齐备才验，缺一 fail-closed rc=2
        if not (args.patch and args.healthy and args.tests):
            print("⛔ --patch/--healthy/--tests 必须同时提供（缺一 fail-closed）",
                  file=sys.stderr)
            return 2
        patch_src = Path(args.patch).read_text(encoding="utf-8")
        healthy_src = Path(args.healthy).read_text(encoding="utf-8")
        tests = json.loads(Path(args.tests).read_text(encoding="utf-8"))
        items.append(_verify_one(patch_src, tests, healthy_src=healthy_src))
        n_sink = 1
    else:
        # 默认：TOY 装置（判据期望基准）
        items.append(_toy_default())
        n_sink = 1

    _emit(_report(items, n_sink), args.out)
    return 0


def _report(items: List[Dict[str, Any]], n_sink: int) -> Dict[str, Any]:
    n_ver = sum(1 for i in items if i.get("verdict") == "verified")
    n_neq = sum(1 for i in items if i.get("verdict") == "not_equal")
    n_err = sum(1 for i in items if i.get("verdict") in ("check_error", "source_unavailable"))
    return {
        "ok": True, "tool": "verify_candidate_patch",
        "origin": ORIGIN, "claim": CLAIM,
        "n_items": len(items), "n_sink": n_sink,
        "n_verified": n_ver, "n_not_equal": n_neq, "n_error": n_err,
        "items": items,
    }


def _emit(rep: Dict[str, Any], out: str) -> None:
    text = json.dumps(rep, ensure_ascii=False, indent=2)
    print(text)
    if out:
        _atomic_write_text(Path(out), text)


if __name__ == "__main__":
    raise SystemExit(main())
