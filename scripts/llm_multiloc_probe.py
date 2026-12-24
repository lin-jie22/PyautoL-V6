#!/usr/bin/env python3
"""r272（用户拍板路线 A）：本地小模型「多定位采样 × 差分验证」最小前置探针。

前沿依据（r271 报告）：
  · arXiv:2610.03984：覆盖（候选池里有没有真修复）与选择质量互不补偿；
    「reverted-tree 差分验证」是 test-time 最大单项增益（47.4%→52.8%）；
    同位置重复采样不增覆盖（location diversity remains narrow）。
  · arXiv:2607.18859 PhoenixRepair：主增益来自多定位采样 + 迭代反思。

与 r248/r255/r256 的区别（关键）：
  · r248/r255/r256 用 `locate_target(bug_src, fix_src)` 取得**唯一 oracle 位置**，
    再在同一 prompt 上重复采样 ⇒ 同点重采，覆盖不可能增长。
  · 本探针**零接触 fix_src**：从缺陷源码 AST 建候选编辑位置目录，本地模型每轮
    显式禁掉已选位置、采样 N 个互异编辑位置；每位置 M 次独立补丁生成；
    以「补丁树绿 ∧ 撤回补丁树红」的差分证据计数排序；最终裁决交回外部 pytest
    同源 `_classify_pair`（LLM 永不碰测试源码、不碰 gold patch）。

⛔ 红线（全程）：
  · 脚本层并列通道；零改 `aether/`、既有判据/caliber/`81dd4c40`/r250 三锁；
    不接 evolve/discover 默认链、不进 CI 真跑、不改 origin、不报生产收益。
  · 判据同源：唯一裁决仍是 `scripts/verify_real_test_pair.py::_classify_pair`
    经 `_run_pytest`/`_export_tree`/`_env_extra_for`；本脚本只加「位置采样 +
    差分证据排序」，不另写判据、不放宽 f2p、不喂 oracle。
  · 单 bug/setup 结论不外推全称（规则199）；真跑退出码不参与判据（同 r248）。

用法（真跑，单进程串行）：
    python3 scripts/llm_multiloc_probe.py --out /tmp/v6_r272_probe.json
用法（秒级静态自检，StubProvider、不真调 LLM/pytest）：
    python3 scripts/llm_multiloc_probe.py --static
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import re
import shutil
import sys
import tempfile
import textwrap
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


lrp = _load("lrp_multiloc", "scripts/llm_repair_real_pair.py")
tp = _load("tp_multiloc", "scripts/synthesize_tie_pool.py")
vrp = _load("vrp_multiloc", "scripts/verify_real_test_pair.py")
_export_tree = lrp._export_tree
_run_pytest = lrp._run_pytest
_classify_pair = lrp._classify_pair
_env_extra_for = lrp._env_extra_for

ORIGIN = "llm_multiloc_probe"
DEFAULT_REPO = tp.DEFAULT_REPO
DEFAULT_SHA = tp.DEFAULT_SHA              # 64e6430（r185/r265 真仓对照）
DEFAULT_SRC = tp.DEFAULT_SRC              # boltons/setutils.py
DEFAULT_TEST = tp.DEFAULT_TEST            # tests/test_setutils.py
DEFAULT_RUNNER = tp.DEFAULT_RUNNER        # --noconftest 兼容绕行（不改判据）
SYSTEM = lrp.SYSTEM
N_LOCATIONS = 5                           # N 个互异编辑位置（PhoenixRepair 口径）
M_PER_LOCATION = 3                        # 每位置 M 次补丁采样
LOC_RE = re.compile(r"\bL(\d{2,3})\b")


# ──────────────────────────────────────────────────────────────
# 纯函数：位置目录 / 多定位采样 / 形态校验 / 差分评分 / 排序
# ──────────────────────────────────────────────────────────────

def definition_catalog(src: str) -> List[Dict[str, Any]]:
    """AST 建候选编辑位置目录；语法错误 fail-closed 抛异常。"""
    tree = ast.parse(src)
    lines = src.splitlines()
    parent: Dict[int, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[id(child)] = node
    items: List[Dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        start, end = node.lineno, node.end_lineno
        if not end or start < 1 or end > len(lines):
            continue
        snippet = "\n".join(lines[start - 1:end])
        if not snippet.strip():
            continue
        qual = node.name
        p = parent.get(id(node))
        if isinstance(p, ast.ClassDef):
            qual = f"{p.name}.{node.name}"
        items.append({"qualname": qual, "line_start": start, "line_end": end,
                      "snippet": snippet, "first_line": lines[start - 1].strip()})
    items.sort(key=lambda x: (x["line_start"], x["line_end"], x["qualname"]))
    for i, it in enumerate(items):
        it["id"] = f"L{i:02d}"
    return items


def build_location_prompt(issue: str, catalog: Sequence[Dict[str, Any]],
                          banned_ids: Sequence[str]) -> str:
    """只给 issue + 位置清单（无 fix diff、无测试源码），显式禁已选位置。"""
    rows = "\n".join(
        f"{it['id']}  {it['qualname']}  (lines {it['line_start']}-{it['line_end']})"
        for it in catalog if it["id"] not in set(banned_ids))
    ban = ", ".join(banned_ids) if banned_ids else "无"
    return f"""下面是一个 Python 文件里的候选编辑位置清单，以及一个待修 bug 的 issue 描述。
请只输出你认为最可能包含该 bug 的一个位置编号（格式如 L03），不要输出解释或其它文字。

=== 已排除位置（不得再选）===
{ban}

=== issue 描述 ===
{issue}

=== 候选位置清单 ===
{rows}

只输出一个位置编号："""


def parse_location_id(text: str, catalog: Sequence[Dict[str, Any]],
                      banned_ids: Sequence[str] = ()) -> Optional[str]:
    """从输出中提取首个合法且未禁用的位置编号；不匹配 fail-closed 返回 None。"""
    valid = {it["id"] for it in catalog} - set(banned_ids)
    for m in LOC_RE.finditer(text or ""):
        cand = f"L{int(m.group(1)):02d}"
        if cand in valid:
            return cand
    return None


def sample_locations(provider: Any, issue: str,
                     catalog: Sequence[Dict[str, Any]], n_locations: int,
                     *, max_rounds_factor: int = 4,
                     temperature: float = 0.7) -> Dict[str, Any]:
    """多定位采样：每轮把已选位置加入禁选列表，直至 N 个互异位置或预算耗尽。"""
    if n_locations < 1 or n_locations > len(catalog):
        raise ValueError(f"n_locations={n_locations} 超出目录规模 {len(catalog)}")
    chosen: List[str] = []
    rejected = 0
    rounds = 0
    max_rounds = max_rounds_factor * n_locations
    while len(chosen) < n_locations and rounds < max_rounds:
        rounds += 1
        out = provider.complete(build_location_prompt(issue, catalog, chosen),
                                system=SYSTEM, max_tokens=48,
                                temperature=temperature)
        got = parse_location_id(out, catalog, chosen)
        if got is None:
            rejected += 1
        else:
            chosen.append(got)
    return {"locations": chosen, "n_rounds": rounds, "n_rejected": rejected,
            "shortfall": len(chosen) < n_locations,
            "n_catalog": len(catalog), "n_target": n_locations}


def shape_ok(out: str, snippet: str) -> Tuple[bool, str]:
    """补丁形态校验：同定义首行、语法合法、非恒等；与 r248 同源从严。"""
    if not isinstance(out, str) or not out.strip():
        return False, "empty"
    out_first = out.strip().splitlines()[0].strip()
    snip_first = snippet.strip().splitlines()[0].strip()
    if not (out_first.startswith("def ") or out_first.startswith("class ")
            or out_first.startswith("async def ")):
        return False, "not_def"
    if out_first != snip_first:
        return False, "signature_changed"
    try:
        ast.parse(textwrap.dedent(out))
    except SyntaxError:
        return False, "syntax_error"
    if out.strip() == snippet.strip():
        return False, "noop"
    return True, "ok"


def generate_candidates(issue: str, broken_min: str,
                        locations: Sequence[Dict[str, Any]], provider: Any,
                        m_per_location: int, *, temperature: float = 0.7
                        ) -> List[Dict[str, Any]]:
    """对每个互异位置调 r248 同源 build_prompt，生成 M 个候选最小源码。"""
    if m_per_location < 1:
        raise ValueError("m_per_location 必须 >= 1")
    rows: List[Dict[str, Any]] = []
    for loc in locations:
        snippet = loc["snippet"]
        if broken_min.count(snippet) != 1:
            raise ValueError(f"位置 {loc['id']} 片段不唯一，拒绝替换")
        prompt = lrp.build_prompt(issue, snippet)
        for j in range(m_per_location):
            out = provider.complete(prompt, system=SYSTEM, max_tokens=1200,
                                    temperature=temperature)
            # 去掉模型输出末尾换行：snippet 是 join 的无尾换行切片，保留它才能
            # 与 broken_min 精确替换、避免多出空行导致 map_minimal_diff_to_full
            # 判为多 hunk（r265 映射口径）。
            if isinstance(out, str):
                out = out.rstrip("\r\n")
            ok, why = shape_ok(out, snippet)
            cand_min = broken_min.replace(snippet, out) if ok else ""
            rows.append({"location": loc["id"], "qualname": loc["qualname"],
                         "sample": j, "shape_ok": ok, "shape_reason": why,
                         "cand_min": cand_min})
    return rows


def map_minimal_slice_to_full(broken_min: str, cand_min: str,
                              full_bug: str) -> str:
    """r272 精确行切片映射：broken_min 恒为 full_bug 的前 N 行（r185 重建口径）。

    r265 的 `map_minimal_diff_to_full` 只支持等行数 1:1 替换（多/少一行即抛
    ValueError）；本探针为不静默丢弃 LLM 的合法不等行数补丁，改用按行切片
    精确拼接：`cand_min 行 + full_bug[N:]`。无 .strip()、无 difflib 歧义、
    保留真仓缩进；对 human fix 必须与真实 commit 逐字一致（量具自证）。
    """
    full_lines = full_bug.splitlines(keepends=True)
    n_min = len(broken_min.splitlines())
    if full_lines[:n_min] != broken_min.splitlines(keepends=True):
        raise ValueError("broken_min 不是 full_bug 的前 N 行，拒绝切片映射")
    cand_lines = cand_min.splitlines(keepends=True)
    if not cand_lines:
        raise ValueError("空候选，拒绝切片映射")
    mapped = "".join(cand_lines + full_lines[n_min:])
    ast.parse(mapped)               # 语法 fail-closed
    return mapped


def differential_score(b_run: Dict[str, Any], f_run: Dict[str, Any]) -> Dict[str, Any]:
    """差分验证纯函数：reverted 树红 ∧ patched 树绿 ⇒ 有差分证据。

    `b_run` = 撤回候选补丁（即原缺陷树）跑复现测试；`f_run` = 应用候选补丁跑同一测试。
    裁决仍同源 `_classify_pair`；`differential_evidence` 是撤回树上独立的失败
    断言/错误条数（有差分证据才计数），只用于确定性排序，绝不喂回生成器。
    """
    bad = bool(b_run.get("spawn_error") or f_run.get("spawn_error")
               or b_run.get("collect_err") or f_run.get("collect_err"))
    if bad:
        return {"differential_ok": False, "differential_evidence": 0,
                "verdict": "collect_error", "reason": "collect_error_in_reverted_or_patched_tree",
                "b_fail": False, "f_pass": False}
    b_fail = bool(b_run.get("rc", 0) != 0 or b_run.get("n_fail", 0) > 0
                  or b_run.get("n_error", 0) > 0)
    f_pass = bool(f_run.get("rc", 0) == 0 and f_run.get("n_pass", 0) > 0)
    ok = bool(b_fail and f_pass)
    verdict, reason = _classify_pair(b_run, f_run)
    n_killed = max(0, int(b_run.get("n_fail", 0)) + int(b_run.get("n_error", 0)))
    return {"differential_ok": ok, "differential_evidence": n_killed if ok else 0,
            "verdict": verdict, "reason": reason, "b_fail": b_fail, "f_pass": f_pass}


def score_and_rank(candidates: Sequence[Dict[str, Any]],
                   runner_fn: Callable[[str], Tuple[Dict[str, Any], Dict[str, Any]]],
                   *, diff_fn: Callable[..., Dict[str, Any]] = differential_score
                   ) -> List[Dict[str, Any]]:
    """逐候选取 (reverted_run, patched_run) → 差分评分 → 确定性排序。

    `runner_fn(cand_full)` 返回 `(b_run, f_run)`；真跑复用同一棵导出树上的
    「撤回补丁」与「应用补丁」两次 pytest，契约可注入合成 runner 测四象限。
    """
    rows: List[Dict[str, Any]] = []
    for c in candidates:
        row = dict(c)
        if not c.get("shape_ok"):
            row.update(differential_ok=False, differential_evidence=0,
                       verdict="NO_GO", reason=c.get("shape_reason", "shape_failed"),
                       b_run=None, f_run=None)
            rows.append(row)
            continue
        b_run, f_run = runner_fn(c["cand_full"])
        row["b_run"], row["f_run"] = b_run, f_run
        row.update(diff_fn(b_run, f_run))
        rows.append(row)
    rows.sort(key=lambda r: (-int(bool(r.get("differential_ok"))),
                             -int(r.get("differential_evidence") or 0),
                             str(r.get("location", "")), int(r.get("sample", 0))))
    for i, r in enumerate(rows):
        r["rank"] = i + 1
        r["selected"] = (i == 0)
    return rows


def summarize(ranked: Sequence[Dict[str, Any]],
              loc_trace: Dict[str, Any]) -> Dict[str, Any]:
    """覆盖 × 选择分账：coverage 看池内是否出现 f2p，selection 看 top1 是否选中。"""
    f2p = [i for i, r in enumerate(ranked) if r.get("verdict") == "fail_to_pass"]
    top = ranked[0] if ranked else None
    diff_pos = sum(1 for r in ranked if r.get("differential_ok"))
    return {
        "n_locations_sampled": len(loc_trace.get("locations", [])),
        "n_shape_ok": sum(1 for r in ranked if r.get("shape_ok")),
        "n_candidates": len(ranked),
        "n_differential_positive": diff_pos,
        "coverage": bool(f2p),
        "n_f2p": len(f2p),
        "f2p_indices": f2p,
        "top1_verdict": top.get("verdict") if top else "no_candidate",
        "top1_location": top.get("location") if top else None,
        "top1_differential_evidence": top.get("differential_evidence") if top else 0,
        "selected_true_fix": bool(top and top.get("verdict") == "fail_to_pass"),
        "location_shortfall": bool(loc_trace.get("shortfall")),
        "consistent_diff_and_verdict": all(
            bool(r.get("differential_ok")) == (r.get("verdict") == "fail_to_pass")
            for r in ranked if not r.get("collect_error")),
    }


# ──────────────────────────────────────────────────────────────
# 真跑编排：boltons 64e6430（r185/r265 真仓对照）
# ──────────────────────────────────────────────────────────────

def probe_64e6430(repo: Path, runner: str, provider: Any, *,
                  n_locations: int = N_LOCATIONS,
                  m_per_location: int = M_PER_LOCATION,
                  temperature: float = 0.7) -> Dict[str, Any]:
    """单 bug/setup 真跑；零 oracle、单进程串行、量具自证 fail-closed。"""
    broken_min, fixed_min, full_bug, test_src = tp._rebuild_64e6430_minimal(repo)
    if tp.changed_diffset(broken_min, fixed_min) != tp.REAL_DIFF:
        raise ValueError("真仓重建的人类 diff 与 r185 不符，拒绝真跑")
    real_fix_full = lrp.git(repo, "show", f"{DEFAULT_SHA}:{DEFAULT_SRC}")
    mapped_human = map_minimal_slice_to_full(broken_min, fixed_min, full_bug)
    if mapped_human != real_fix_full or mapped_human != tp.map_minimal_diff_to_full(
            broken_min, fixed_min, full_bug)[0]:
        raise ValueError("真修复映射与真实 commit 不逐字一致，拒绝真跑")
    # 量具自证：正对照必须 f2p、noop 必须 not_f2p（尺子不健康不冒充结论）
    v_human, r_human = lrp._pair_verdict(repo, DEFAULT_SHA, DEFAULT_SRC,
                                         DEFAULT_TEST, full_bug, real_fix_full,
                                         test_src, runner)
    v_noop, r_noop = lrp._pair_verdict(repo, DEFAULT_SHA, DEFAULT_SRC,
                                       DEFAULT_TEST, full_bug, full_bug,
                                       test_src, runner)
    ruler_ok = (v_human == "fail_to_pass" and v_noop != "fail_to_pass")
    if not ruler_ok:
        raise ValueError(f"外部 pytest 量具自证失败 human={v_human} noop={v_noop}")

    issue = lrp.issue_of(repo, DEFAULT_SHA)          # commit message，不含 fix diff
    catalog = definition_catalog(broken_min)
    loc_trace = sample_locations(provider, issue, catalog, n_locations,
                                 temperature=temperature)
    locations = [catalog[next(i for i, x in enumerate(catalog)
                              if x["id"] == tid)] for tid in loc_trace["locations"]]
    cands = generate_candidates(issue, broken_min, locations, provider,
                                m_per_location, temperature=temperature)

    with tempfile.TemporaryDirectory(prefix="v6_multiloc_") as td:
        work = Path(td)
        base = work / "base"
        if not _export_tree(repo, f"{DEFAULT_SHA}^", base):
            raise ValueError("bug tree 导出失败")
        (base / DEFAULT_SRC).write_text(full_bug, encoding="utf-8")
        (base / DEFAULT_TEST).write_text(test_src, encoding="utf-8")
        subdir = DEFAULT_SRC if DEFAULT_SRC.startswith("src/") else ""
        eb = _env_extra_for(subdir, base)
        b_run = _run_pytest(runner, base, DEFAULT_TEST, env_extra=eb)

        def _runner(cand_full: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
            patched = work / "patched"
            if patched.exists():
                shutil.rmtree(patched)
            shutil.copytree(base, patched)
            (patched / DEFAULT_SRC).write_text(cand_full, encoding="utf-8")
            ef = _env_extra_for(subdir, patched)
            f_run = _run_pytest(runner, patched, DEFAULT_TEST, env_extra=ef)
            return b_run, f_run

        for c in cands:
            if not c["shape_ok"]:
                c["cand_full"] = ""
                continue
            try:
                c["cand_full"] = map_minimal_slice_to_full(broken_min, c["cand_min"],
                                                           full_bug)
            except (ValueError, SyntaxError) as exc:
                c["shape_ok"] = False
                c["shape_reason"] = f"map_failed:{type(exc).__name__}"
                c["cand_full"] = ""
        ranked = score_and_rank(cands, _runner)
        # 正对照（量具自证，不进生成器 prompt）：把真修复注入**评分/排序层**
        # 验证差分排序对真修复有牙；不冒充候选覆盖（coverage 仍看 15 条生成候选）。
        b_ctrl, f_ctrl = _runner(mapped_human)
        ctrl = score_and_rank([
            {"location": "CONTROL", "qualname": "human_fix", "sample": -1,
             "shape_ok": True, "cand_full": mapped_human},
        ], lambda _c: (b_ctrl, f_ctrl))
        ranking_control = {
            "differential_ok": bool(ctrl[0]["differential_ok"]),
            "differential_evidence": int(ctrl[0]["differential_evidence"] or 0),
            "verdict": ctrl[0]["verdict"],
            "beats_generated_top1": bool(not ranked or
                                         ctrl[0]["differential_evidence"] >
                                         int(ranked[0]["differential_evidence"] or 0)),
            "note": "正对照仅在评分/排序层注入，绝不进生成器 prompt；不冒充候选覆盖",
        }
        ranking_control["ok"] = bool(ranking_control["differential_ok"]
                                     and ranking_control["verdict"] == "fail_to_pass"
                                     and ranking_control["beats_generated_top1"])
    summary = summarize(ranked, loc_trace)
    return {
        "tool": "llm_multiloc_probe", "origin": ORIGIN,
        "claim": ("多定位采样×差分验证最小前置探针；脚本层并列通道，非 V6 自动修复；"
                  "不接默认链/CI、不报生产收益；单 bug 不外推全称"),
        "sample": {"repo": str(repo), "sha": DEFAULT_SHA, "src": DEFAULT_SRC,
                   "test": DEFAULT_TEST, "human_diff": sorted(tp.REAL_DIFF),
                   "mapped_human_fix_matches_real_commit": True},
        "judge": {"ruler": "r246 _classify_pair + 外部 pytest 真仓测试",
                  "runner": runner, "ruler_ok": ruler_ok,
                  "self_check": {"human_fix": f"{v_human}:{r_human}",
                                 "noop": f"{v_noop}:{r_noop}"},
                  "oracle_fed_to_generator": False},
        "locations": loc_trace,
        "location_ids": [x["id"] for x in locations],
        "ranking_control": ranking_control,
        "ranking": [{k: v for k, v in r.items()
                     if k not in ("cand_min", "cand_full")} for r in ranked],
        "summary": summary,
    }


class StubProvider:
    """契约用离线 provider：按预设文本序列返回，不真调模型。"""

    def __init__(self, outputs: Sequence[str]):
        self.outputs = list(outputs)
        self.prompts: List[str] = []

    def complete(self, prompt: str, **_kw) -> str:
        self.prompts.append(prompt)
        return self.outputs[min(len(self.prompts) - 1, len(self.outputs) - 1)]


def static_self_check() -> Dict[str, Any]:
    """秒级静态自检：纯函数 + StubProvider 全链路（不真调 LLM/pytest）。"""
    src = ("def f(x):\n    return x + 1\n\n"
           "def g(x):\n    return x * 2\n\n"
           "def h(x):\n    return x - 1\n")
    cat = definition_catalog(src)
    prov = StubProvider(["L00", "L01", "L01", "L02"])
    loc = sample_locations(prov, "fix f", cat, 3, max_rounds_factor=4)
    b = {"rc": 1, "n_pass": 1, "n_fail": 2, "n_error": 0, "collect_err": False}
    f_ok = {"rc": 0, "n_pass": 3, "n_fail": 0, "n_error": 0, "collect_err": False}
    f_bad = {"rc": 1, "n_pass": 1, "n_fail": 2, "n_error": 0, "collect_err": False}
    rows = score_and_rank([
        {"location": "L00", "sample": 0, "shape_ok": True, "cand_full": "a"},
        {"location": "L01", "sample": 0, "shape_ok": True, "cand_full": "b"},
    ], lambda _c: (b, f_ok if _c == "a" else f_bad))
    return {"ok": bool(loc["locations"] == ["L00", "L01", "L02"]
                       and rows[0]["selected"] and rows[0]["verdict"] == "fail_to_pass"
                       and summarize(rows, loc)["selected_true_fix"]),
            "n_locations": len(cat), "sampled": loc["locations"],
            "top1_verdict": rows[0]["verdict"]}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--static", action="store_true", help="秒级静态自检（不真调 LLM/pytest）")
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--runner", default=DEFAULT_RUNNER)
    ap.add_argument("--model", default="qwen2.5:14b")
    ap.add_argument("--provider", choices=["ollama", "http"], default="ollama")
    ap.add_argument("--n-locations", type=int, default=N_LOCATIONS)
    ap.add_argument("--m-per-location", type=int, default=M_PER_LOCATION)
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)

    if args.static:
        st = static_self_check()
        print(json.dumps(st, ensure_ascii=False, indent=2))
        return 0 if st["ok"] else 2        # fail-closed

    provider = lrp.make_provider(args.model, args.provider)
    res = probe_64e6430(Path(args.repo), args.runner, provider,
                        n_locations=args.n_locations,
                        m_per_location=args.m_per_location,
                        temperature=args.temperature)
    text = json.dumps(res, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        print(text)
    s = res["summary"]
    print(f"\n=== {ORIGIN}: coverage={s['coverage']} ({s['n_f2p']}/{s['n_candidates']}) "
          f"top1={s['top1_verdict']} locations={s['n_locations_sampled']} ===", flush=True)
    return 0            # ⛔ 取证工具：退出码不参与判据（同 r242/r248）


if __name__ == "__main__":
    raise SystemExit(main())
