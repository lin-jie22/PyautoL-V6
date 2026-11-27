"""sideeffect 判据的轻量 CLI 接线（r161，用户拍板「轻量接线+契约+全量」）。

把 r156 建立的副作用观察形态接成**独立子命令**，不进 `cmd_evolve` 默认
路径、不进 discover、不动老 producer ⇒ 历史账本逐字可比。

边界（诚实，⛔ 不可越）
----------------------
1. spec 由调用方**手写**（setup/call/expect/reads_limit）——系统没有自动
   生成 spec 的能力（r156 边界 3）；本模块只解析与校验，不猜测。
2. gold **只从健康源实跑**取得（`build_sideeffect_tasks` 内部用
   `probe_bounded`）；spec 文件与 CLI 参数都无途径提供/改写 gold（契约①）。
   `SPEC_FIELDS` 白名单把任何额外字段（尤其 `gold` / `reads`）拒之门外。
3. 退出码只表示命令执行成败，**不作修复判据**（第 102 条）——修复与否
   看产物 JSON 的 `found` / `verdict` / `counts` / `n_bad`。
4. 单一条目形态取证，不做全称外推（第 74 条）；`found=True` 不等于修好
   （第 161 条），调用方若需行为等价须自行做独立对拍（报告 §22.4）。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

from .sideeffect_worldgen import SideEffectSpec, build_sideeffect_tasks
from .synthesize import score_source, synthesize_patch

#: spec 文件唯一合法字段。⛔ 白名单而非黑名单：新增字段必须显式登记，
#: 任何试图注入 gold/reads 的键都会被拒（标准不可被被测者改写，契约①）。
SPEC_FIELDS = ("setup", "call", "expect", "reads_limit")


def load_spec(path: str | os.PathLike[str]) -> SideEffectSpec:
    """读手写 spec 文件，fail-closed。⛔ 不接受 gold 字段。"""
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"spec 文件不存在：{p}")
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"spec 不是合法 UTF-8 JSON：{p}（{exc}）") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"spec 必须是 JSON object，实得 {type(payload).__name__}")
    unknown = sorted(set(payload) - set(SPEC_FIELDS))
    if unknown:
        raise ValueError(f"spec 含未知字段 {unknown}；合法字段仅 {list(SPEC_FIELDS)}"
                         "（gold/reads 只能由健康源实跑取得，不可注入）")
    missing = sorted(set(SPEC_FIELDS) - set(payload))
    if missing:
        raise ValueError(f"spec 缺字段 {missing}")
    return SideEffectSpec(**payload)


def _read_source(path: str | os.PathLike[str], label: str) -> str:
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"{label}源码文件不存在：{p}")
    return p.read_text(encoding="utf-8")


def _write_out(out_path: str | os.PathLike[str] | None, report: Dict[str, Any]) -> None:
    """原子写产物 JSON（半截文件不能变成说不清的判据，契约①）。"""
    if not out_path:
        return
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    os.replace(tmp, p)


def run_sideeffect(*, spec_path: str, healthy_path: str, broken_path: str,
                   out_path: str = "", timeout: float = 8.0,
                   max_cands: int = 400, max_runs: int = 200) -> Dict[str, Any]:
    """端到端：手写 spec + 健康源 + 缺陷源 ⇒ 判据 + 补丁 + 四元组产物。

    返回可直接 `json.dumps` 的 dict。⛔ `ok` = 命令执行成功（有有效判据、
    跑完搜索），不是「修好了」；后者看 `found` / `verdict`。
    """
    spec = load_spec(spec_path)
    healthy = _read_source(healthy_path, "健康源")
    broken = _read_source(broken_path, "缺陷源")

    built = build_sideeffect_tasks(healthy, spec, timeout=timeout)
    tasks = built["tasks"]
    counts = {"pass": 0, "fail": 0, "skip": 0, "timeout": 0, "error": 0}
    report: Dict[str, Any] = {
        "ok": False, "verdict": "probe_failed", "counts": counts, "n_bad": 0,
        "gold": built.get("gold"), "reason": built.get("reason"),
        "n_tasks": len(tasks), "base": None, "synth": None, "patch": None,
        "found": False, "desc": "", "patch_source": "",
    }
    if not built["valid"]:
        report["n_bad"] = 1  # probe 失败不能被读成「没有缺陷」（缺失≠否定）
        _write_out(out_path, report)
        return report

    # 基线读数（真实 score_source，不手写结论 —— 契约④计数打在跑完上）
    b_ok, b_bad, b_bl = score_source(broken, tasks, timeout=timeout)
    report["base"] = {"ok": b_ok, "n": len(tasks),
                      "bad_len": len(b_bad), "blown": b_bl}

    # 端到端搜索（gold 已在健康源固定，候选无途径重算）
    r = synthesize_patch(broken, tasks, timeout=timeout,
                         max_cands=max_cands, max_runs=max_runs)
    report["synth"] = {
        "base_ok": r.base_ok, "n_blew": r.n_blew, "focus": list(r.focus),
        "n_cands": r.n_cands, "n_ran": r.n_ran, "gate": r.gate,
        "found": bool(r.found), "desc": r.desc,
    }
    report["found"] = bool(r.found)
    report["desc"] = r.desc

    if r.found:
        p_ok, p_bad, p_bl = score_source(r.patch, tasks, timeout=timeout)
        report["patch"] = {"ok": p_ok, "n": len(tasks),
                           "bad_len": len(p_bad), "blown": p_bl}
        report["patch_source"] = r.patch
        counts["pass"] = p_ok
        counts["fail"] = len(tasks) - p_ok
        report["n_bad"] = int(bool(p_bl))
        report["ok"] = p_ok == len(tasks) and not p_bl
        report["verdict"] = "found" if report["ok"] else "patch_failed"
    else:
        counts["pass"] = b_ok
        counts["fail"] = len(tasks) - b_ok
        report["n_bad"] = int(bool(b_bl))
        report["ok"] = True  # 命令跑完了；没找到补丁不是执行失败
        report["verdict"] = "no_fix"

    _write_out(out_path, report)
    return report
