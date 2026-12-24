"""r275 · 生产端 B 候选生成通道（显式开启、默认 off、零新判据）。

用户拍板「接 B，正式把 glm-4.5-flash 纳入生产端」。落点严格按 r179/r271/r273
对 B 的原定义：
  · 外部模型**只进候选生成侧**，判据真伪裁定权一格不让；
  · 默认 off，**不进 evolve / discover 默认链、不进 CI 真跑**；
  · 不喂 oracle（issue 仅取真实 commit message，不含 fix diff/测试源码）、
    不改判据/caliber/`81dd4c40`/r250 三锁、不升 origin、不报生产收益。

判据同源（⛔ 不在本模块另写任何裁判）：
  · `_pair_verdict` / `_classify_pair` / `_run_pytest` / `_export_tree`
    复用 `scripts/verify_real_test_pair.py` 与 `scripts/llm_repair_real_pair.py`；
  · 多定位采样 / 形态校验 / 差分评分 / 排序 / 分账
    复用 `scripts/llm_multiloc_probe.py`（r272）；
  · 通用行区间精确映射与 r274 补跑口径一致（human fix 经映射与真实 commit
    逐字互证），不引入等价判据的第二份实现。

射程：单 bug/setup 不外推全称（规则199）；`origin` 恒
`r275_b_external_candidate`，无任何参数可升 `real_auto_fix` / `v6_repaired`。
"""
from __future__ import annotations

import ast
import importlib.util
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ORIGIN = "r275_b_external_candidate"
CLAIM = ("B 路线生产端显式候选生成通道；模型只进候选生成、默认 off、不进默认链/CI；"
         "判据同源 r246/r272；不喂 oracle、不报生产收益；单 bug 不外推全称")


def _load(name: str, rel: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


M = _load("b_candidate_multiloc", "scripts/llm_multiloc_probe.py")
lrp = _load("b_candidate_repair", "scripts/llm_repair_real_pair.py")
vrp = _load("b_candidate_verify", "scripts/verify_real_test_pair.py")


def _replace_span(full: str, start: int, end: int, new_snippet: str) -> str:
    """按 AST 定义行区间精确替换回全源码；语法 fail-closed。"""
    lines = full.splitlines(keepends=True)
    if start < 1 or end > len(lines) or start > end:
        raise ValueError("替换行区间越界")
    tail_nl = "\n" if lines[end - 1].endswith("\n") else ""
    mapped = "".join(lines[:start - 1]) + new_snippet + tail_nl + "".join(lines[end:])
    ast.parse(mapped)
    return mapped


def _generate_candidates(issue: str, bug_full: str, locations: list,
                         provider: Any, m_per_location: int,
                         *, temperature: float = 0.7) -> list:
    """逐互异位置调 r248 同源 build_prompt，按 AST 行区间映射回全源码。"""
    if m_per_location < 1:
        raise ValueError("m_per_location 必须 >= 1")
    rows = []
    for loc in locations:
        prompt = lrp.build_prompt(issue, loc["snippet"])
        for j in range(m_per_location):
            out = provider.complete(prompt, system=lrp.SYSTEM, max_tokens=1200,
                                    temperature=temperature)
            if isinstance(out, str):
                out = out.rstrip("\r\n")
            ok, why = M.shape_ok(out, loc["snippet"])
            cand_full = ""
            if ok:
                try:
                    cand_full = _replace_span(bug_full, loc["line_start"],
                                              loc["line_end"], out)
                except (ValueError, SyntaxError):
                    ok, why = False, "map_syntax_error"
            rows.append({"location": loc["id"], "qualname": loc["qualname"],
                         "sample": j, "shape_ok": ok, "shape_reason": why,
                         "cand_full": cand_full})
    return rows


def run_b_candidate(repo: Path, sha: str, src: str, test: str, runner: str,
                    provider: Any, *, n_locations: int = 5,
                    m_per_location: int = 3,
                    temperature: float = 0.7) -> Dict[str, Any]:
    """单真 bug 的 B 候选生成 + 差分排序；量具自证 fail-closed。"""
    if lrp.is_merge(repo, sha):
        raise ValueError("merge commit 无 issue 描述，拒绝真跑")
    bug_full = lrp.git(repo, "show", f"{sha}^:{src}")
    fix_full = lrp.git(repo, "show", f"{sha}:{src}")
    test_src = lrp.git(repo, "show", f"{sha}:{test}")
    issue = lrp.issue_of(repo, sha)
    if not issue:
        raise ValueError("无 issue 描述，拒绝真跑")

    # 量具自证：人类 fix 必 f2p、noop 必非 f2p；尺子不健康不冒充结论。
    v_human, r_human = lrp._pair_verdict(repo, sha, src, test,
                                         bug_full, fix_full, test_src, runner)
    v_noop, r_noop = lrp._pair_verdict(repo, sha, src, test,
                                       bug_full, bug_full, test_src, runner)
    ruler_ok = (v_human == "fail_to_pass" and v_noop != "fail_to_pass")
    if not ruler_ok:
        raise ValueError(f"外部 pytest 量具自证失败 human={v_human} noop={v_noop}")

    catalog = M.definition_catalog(bug_full)
    loc_trace = M.sample_locations(provider, issue, catalog, n_locations,
                                   temperature=temperature)
    locations = [catalog[next(i for i, x in enumerate(catalog)
                              if x["id"] == tid)] for tid in loc_trace["locations"]]
    cands = _generate_candidates(issue, bug_full, locations, provider,
                                 m_per_location, temperature=temperature)

    with tempfile.TemporaryDirectory(prefix="v6_b_candidate_") as td:
        work = Path(td)
        base = work / "base"
        if not vrp._export_tree(repo, f"{sha}^", base):
            raise ValueError("bug tree 导出失败")
        (base / src).write_text(bug_full, encoding="utf-8")
        (base / test).write_text(test_src, encoding="utf-8")
        subdir = src if src.startswith("src/") else ""
        eb = vrp._env_extra_for(subdir, base)
        b_run = vrp._run_pytest(runner, base, test, env_extra=eb)

        def _runner(cand_full: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
            patched = work / "patched"
            if patched.exists():
                shutil.rmtree(patched)
            shutil.copytree(base, patched)
            (patched / src).write_text(cand_full, encoding="utf-8")
            ef = vrp._env_extra_for(subdir, patched)
            return b_run, vrp._run_pytest(runner, patched, test, env_extra=ef)

        ranked = M.score_and_rank(cands, _runner)
        b_ctrl, f_ctrl = _runner(fix_full)
        ctrl = M.score_and_rank([{
            "location": "CONTROL", "qualname": "human_fix", "sample": -1,
            "shape_ok": True, "cand_full": fix_full,
        }], lambda _c: (b_ctrl, f_ctrl))
        ranking_control = {
            "differential_ok": bool(ctrl[0]["differential_ok"]),
            "differential_evidence": int(ctrl[0]["differential_evidence"] or 0),
            "verdict": ctrl[0]["verdict"],
            "beats_generated_top1": bool(not ranked or
                                         ctrl[0]["differential_evidence"] >
                                         int(ranked[0]["differential_evidence"] or 0)),
            "note": "正对照仅在评分/排序层注入，绝不进生成器 prompt；不冒充候选覆盖",
        }
        ranking_control["control_valid"] = bool(
            ranking_control["differential_ok"]
            and ranking_control["verdict"] == "fail_to_pass")
        ranking_control["ok"] = bool(ranking_control["control_valid"]
                                     and ranking_control["beats_generated_top1"])

    return {
        "tool": "aether.b_candidate", "origin": ORIGIN, "claim": CLAIM,
        "sample": {"repo": str(repo), "sha": sha, "src": src, "test": test},
        "judge": {"ruler": "r246 _classify_pair + 外部 pytest 真仓测试",
                  "runner": runner, "ruler_ok": ruler_ok,
                  "self_check": {"human_fix": f"{v_human}:{r_human}",
                                 "noop": f"{v_noop}:{r_noop}"},
                  "oracle_fed_to_generator": False},
        "locations": loc_trace,
        "ranking_control": ranking_control,
        "ranking": [{k: v for k, v in r.items()
                     if k not in ("cand_full", "cand_min")} for r in ranked],
        "summary": M.summarize(ranked, loc_trace),
        "provider": {"kind": "http_thinking",
                     "model": getattr(provider, "model", ""),
                     "base_url": getattr(provider, "base_url", ""),
                     "stats": getattr(provider, "stats", {})},
    }


def to_json(rec: Dict[str, Any]) -> str:
    return json.dumps(rec, ensure_ascii=False, indent=2, default=str)
