"""合成 bug 闭环 pipeline（r173，用户拍板「按 synthetic 口径落地」）。

把 r172 的可行性探针产品化：真实源码 → 建多步判据 → 现有合成算子造 bug →
F2P 校验 → synthesize_patch 自动搜回修复 → 独立沙箱行为对拍。
产出带 evidence 的 (bug, fix, 判据) 三元组，每条标注 `bug_origin="synthetic"`。

⛔⛔ 口径边界（诚实，不可越；与 r167 夸大修正同源）
--------------------------------------------------
1. bug 是**合成算子造的**，不是真实历史 commit（真实 bug→fix 对稀缺，r171
   已证：扫 300×3 commit，99.4% 是 fn_eq）。⇒ 本模块证明的是「端到端修复
   机制可用」，**不宣称**「自动修复了真实世界的 bug」。`bug_origin` 恒为
   `"synthetic"`，任何调用方不得改写为 real（契约 E 组）。
2. 源码与判据来自**真实 repo 的健康源**；gold 只从健康源实跑取得
   （build_multistep 的 probe_steps，契约①），本模块不注入 gold。
3. F2P 与「修好」分两级：F2P 只看判据翻转；`repaired=True` 还要求
   synthesize_patch 找到补丁 **且独立沙箱行为对拍 patch==healthy**
   （绕过判据，规则 198 排除判据自证）。两级分别记账，不合并成单一布尔。
4. 默认 off、不进 CLI/老 producer/evolve 默认路径 ⇒ 历史账本逐字可比
   （沿用 r156 sideeffect / r167 combo 的零漂移纪律）。
5. 单条目形态取证，不做全称外推（第 74 条）；内建反证组确保每条结论
   有 evidence_id + 搜索边界 + 剩余未知（skill 契约⑤）。
"""
from __future__ import annotations

import ast
import hashlib
from typing import Any, Dict, List, Optional, Tuple

from .environment import run_in_sandbox
from .multistep_worldgen import build_multistep
from .stateful_mutator import mutate_stateful, mutate_stateful_op
from .synthesize import score_source, synthesize_patch

__all__ = ["synthesize_and_repair", "SYNTHETIC_KINDS", "BUG_ORIGIN"]

#: bug 来源恒为 synthetic，不可被任何入口改写（契约 E 组）。
BUG_ORIGIN = "synthetic"

#: 两类合成算子（r145 终止丢失 hard / r155 算子翻转 easy）。
SYNTHETIC_KINDS = ("stateful", "stateful_op")


def _source_id(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _fn_source(source: str, name: str) -> Optional[str]:
    """只取顶层函数、ast.unparse 归一（与 r155/r172 探针同源）。"""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name:
            return ast.unparse(n)
    return None


def _sink_down_prelude(env: Dict[str, Any], tests: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """把 env 顶层 prelude 下沉到每条 test（Environment.from_dir 既有约定）。

    ⛔ r170 探针口径错配教训：不下沉时健康源 0/N、下沉后 N/N。
    """
    pre = env.get("prelude") or {}
    return [dict(t, prelude=pre) for t in tests]


def _mutate(bug_src: str, kind: str, which: int) -> Tuple[str, str]:
    if kind == "stateful":
        return mutate_stateful(bug_src, which)
    if kind == "stateful_op":
        return mutate_stateful_op(bug_src, which)
    raise ValueError(f"未知 synthetic kind: {kind!r}")


def _independent_behavior(source: str, tests: List[Dict[str, Any]],
                          prelude: Dict[str, str]) -> List[bool]:
    """绕过判据、独立沙箱执行，取每条 call 的 passed 序列（规则198）。"""
    v = run_in_sandbox(source, tests, timeout=10.0, prelude=prelude or None)
    return [bool(r.get("passed")) for r in v.results]


def synthesize_and_repair(source: str, *, generator: Optional[str] = None,
                          kinds: Tuple[str, ...] = SYNTHETIC_KINDS,
                          which: int = 0, max_steps: int = 8,
                          max_runs: int = 200, timeout: float = 10.0,
                          ) -> Dict[str, Any]:
    """对单个真实源码跑合成 bug 闭环，返回带 evidence 的结构化报告。

    流程与 fail-closed 闸：
      1. 从 source 建 multistep 判据（健康源实跑取金），无 env ⇒ empty 返回；
      2. 定位目标生成器：显式 generator 优先，否则取全部能建判据的；
      3. 每个 (生成器, kind) 合成 bug：
         - fn 逐字相同（fn_eq）⇒ 拒收（合成机制没真正改动，契约 B）
         - 健康源非全绿 / blew ⇒ 拒收（判据无效，契约 C）
         - bug 未 F2P（未失败或 blew）⇒ 记为 not_f2p，不进搜索
      4. F2P 条目跑 synthesize_patch；found 的补丁再做独立行为对拍；
         只有 patch==healthy 才 `repaired=True`（契约 D）。
      5. 每条带 bug_origin="synthetic" + evidence_id + 搜索边界 + unknowns。

    ⛔ 返回 `repaired=True` 不等于「修真实 bug」——bug 是合成的（口径1）。
    """
    report: Dict[str, Any] = {
        "bug_origin": BUG_ORIGIN,          # 恒 synthetic，调用方不可改写
        "source_id": _source_id(source),
        "n_checked": 0, "n_f2p": 0, "n_found": 0, "n_repaired": 0,
        "items": [], "unknowns": {},
    }
    try:
        built = build_multistep(source, max_steps=max_steps, expanded=True)
    except Exception as exc:                                    # noqa: BLE001
        report["unknowns"]["build_error"] = type(exc).__name__
        return report
    envs = built.get("envs") or []
    if generator is not None:
        envs = [e for e in envs if e["meta"]["generator"] == generator]
    if not envs:
        report["unknowns"]["no_env"] = len(built.get("envs") or [])
        return report

    for env in envs:
        gen = env["meta"]["generator"]
        fsrc = _fn_source(source, gen)
        if not fsrc:
            report["unknowns"]["fn_missing"] = report["unknowns"].get("fn_missing", 0) + 1
            continue
        tests = _sink_down_prelude(env, env.get("tests") or [])
        prelude = dict(env.get("prelude") or {})
        # 健康源必须全绿（判据有效性的前置校验）
        ok_h, bad_h, blew_h = score_source(fsrc, tests, timeout=timeout)
        if ok_h != len(tests) or blew_h:
            report["unknowns"]["healthy_not_green"] = report["unknowns"].get(
                "healthy_not_green", 0) + 1
            continue

        for kind in kinds:
            if kind not in SYNTHETIC_KINDS:
                raise ValueError(f"未知 synthetic kind: {kind!r}")
            report["n_checked"] += 1
            try:
                bug_src, mut_desc = _mutate(fsrc, kind, which)
            except ValueError as exc:
                report["unknowns"]["mutate_fail"] = str(exc)[:80]
                continue
            # 契约 B：合成必须真改动（拒绝 fn_eq 假题）
            if bug_src == fsrc:
                report["unknowns"]["fn_eq_rejected"] = report["unknowns"].get(
                    "fn_eq_rejected", 0) + 1
                continue
            ok_bug, bad_bug, blew_bug = score_source(bug_src, tests, timeout=timeout)
            f2p = (ok_bug < len(tests)) and not blew_bug
            item: Dict[str, Any] = {
                "generator": gen, "synthetic_kind": kind,
                "bug_origin": BUG_ORIGIN,          # 每条都标注，不可冒充 real
                "mutator_desc": mut_desc[:120],
                "n_steps": len(tests), "ok_bug": ok_bug,
                "blew_bug": blew_bug, "f2p": f2p,
                "evidence_id": _source_id(fsrc + kind + str(which)),
                "search_boundary": {"kinds": list(SYNTHETIC_KINDS),
                                    "which": which, "max_runs": max_runs},
                "remaining_unknowns": [],
            }
            if not f2p:
                item["remaining_unknowns"].append(
                    "bug_not_f2p" if not blew_bug else "bug_blew_not_measured")
                report["items"].append(item)
                continue
            report["n_f2p"] += 1
            r = synthesize_patch(bug_src, tests, timeout=timeout, max_runs=max_runs)
            item["found"] = r.found
            item["gate"] = r.gate
            item["repair_desc"] = r.desc
            item["n_cands"] = r.n_cands
            item["n_ran"] = r.n_ran
            if r.found and r.patch:
                report["n_found"] += 1
                # 契约 D：独立行为对拍，排除判据自证
                try:
                    v_patch = _independent_behavior(r.patch, tests, prelude)
                    v_healthy = _independent_behavior(fsrc, tests, prelude)
                    eq = (v_patch == v_healthy)
                    item["independent_eq_healthy"] = eq
                    if eq:
                        report["n_repaired"] += 1
                    else:
                        item["remaining_unknowns"].append("patch_not_behavior_equal")
                except Exception as exc:                        # noqa: BLE001
                    item["independent_eq_healthy"] = "error:" + type(exc).__name__
                    item["remaining_unknowns"].append("independent_check_error")
            else:
                item["remaining_unknowns"].append("no_repair_found")
            report["items"].append(item)
    return report
