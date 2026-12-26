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
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Sequence, Tuple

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


#: r278（① 执行反馈迭代）：只把同源 pytest 的**失败信号文本**回灌生成器做
#: 1–2 轮反思。⛔ 反馈文本绝不参与裁决：verdict 仍 100% 由
#: `vrp._run_pytest` + `M.differential_score`（底层 `lrp._classify_pair`）裁定；
#: 不喂 gold、不喂测试源码、不喂 fix diff、不改任何判据与阈值。
REFINE_SYSTEM = ("你是资深 Python 工程师。只输出修复后的 Python 代码，"
                 "不输出解释、markdown 或代码块标记。")
_FEEDBACK_LINE_RE = re.compile(
    r"(?:^FAILED\b|^\s*E\s|AssertionError|Error:|Exception:)", re.M)


def sanitize_feedback(raw: str, *, trees: Sequence[Path] = ()) -> str:
    """只保留 pytest 失败信号行，并抹掉机器路径/家目录（可移植性 fail-closed）。"""
    text = str(raw or "")
    for t in trees:
        text = text.replace(str(t), "<tree>")
    text = re.sub(r"/(?:Users|home)/[^\s:'\"]+", "<path>", text)
    home = str(Path.home())
    if home:
        text = text.replace(home, "<home>")
    lines = [ln.rstrip() for ln in text.splitlines()
             if _FEEDBACK_LINE_RE.search(ln)]
    out = "\n".join(lines[:12]) if lines else "\n".join(text.splitlines()[-8:])
    return out[:1200]


def run_pytest_feedback(runner: str, tree: Path, test_rel: str, *,
                        env_extra: Dict[str, str] | None = None,
                        trees: Sequence[Path] = ()) -> str:
    """只读执行与 `vrp._run_pytest` 同命令同 env 的 pytest，仅提取反馈文本。

    ⛔ 本函数**不返回任何计数/判定**，绝不参与裁决；它的输出唯一去向是
      反思 prompt。判据同源由 `run_b_candidate` 中的 `_runner` 保证。
    """
    import shlex
    import subprocess
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin", "PYTHONPATH": "",
           "HOME": "/tmp", "LANG": "en_US.UTF-8"}
    if env_extra:
        env.update(env_extra)
    cmd = shlex.split(runner) + [test_rel, "-q"]
    try:
        p = subprocess.run(cmd, cwd=str(tree), capture_output=True, text=True,
                           env=env, timeout=180)
        raw = p.stdout + p.stderr
    except Exception as exc:                                     # noqa: BLE001
        raw = f"{type(exc).__name__}: {exc}"
    return sanitize_feedback(raw, trees=(tree, *trees))


def build_refine_prompt(issue: str, snippet: str, prev_snippet: str,
                        feedback: str) -> str:
    """把 issue + 上轮自己的片段 + pytest 失败信号交给生成器反思（无 gold）。"""
    return f"""下面是一个 Python 函数/类定义，存在一个 bug。你上一轮尝试修复但未通过外部测试。
请结合测试失败信号重新修复它。

=== issue 描述 ===
{issue}

=== 原始有 bug 的代码片段 ===
{snippet}

=== 你上一轮输出的片段（未通过）===
{prev_snippet}

=== 外部测试失败信号（仅失败输出，不含测试源码）===
{feedback}

只输出修复后的完整代码片段（从 def/class 行到该定义末尾），函数签名与其余部分逐字保持不变。
不要输出解释、markdown 或代码块标记。"""


def _refine_one(issue: str, loc: Dict[str, Any], prev_snippet: str,
                feedback: str, provider: Any, bug_full: str,
                *, round_idx: int, parent_rank: int,
                temperature: float) -> Dict[str, Any]:
    """单条反思候选：prompt → 形态校验 → AST 行区间精确映射（裁决交还主循环）。"""
    prompt = build_refine_prompt(issue, loc["snippet"], prev_snippet, feedback)
    out = provider.complete(prompt, system=REFINE_SYSTEM, max_tokens=1200,
                            temperature=temperature)
    out_len = len(out or "")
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
    return {"location": loc["id"], "qualname": loc["qualname"],
            "sample": round_idx, "shape_ok": ok, "shape_reason": why,
            "cand_full": cand_full, "round": round_idx,
            "parent_rank": parent_rank,
            "prompt_len": len(prompt), "out_len": out_len}


def _previous_snippet(cand_full: str, qualname: str) -> str:
    """从上一轮的完整源码中定位同名定义片段（行号可能已变化）。"""
    try:
        for it in M.definition_catalog(cand_full):
            if it["qualname"] == qualname:
                return it["snippet"]
    except (SyntaxError, ValueError):
        pass
    return ""


def refine_ranked(ranked: Sequence[Dict[str, Any]],
                  cands: Sequence[Dict[str, Any]], *,
                  runner_fn: Any, feedback_fn: Any, make_row_fn: Any,
                  rounds: int, top_k: int) -> Tuple[list, list, list]:
    """① 执行反馈迭代纯编排（真跑与契约同源，无第二实现）。

    ⛔ 三件事严格分离：
      · `feedback_fn(seed)` 只产**给模型看的失败信号文本**，绝不返回判定；
      · `make_row_fn(seed, feedback, round)` 只产**新候选源码行**；
      · 每轮合并后仍交 `M.score_and_rank(..., runner_fn)` 统一裁决与排序，
        判据一格不让，反馈文本不改变任何 verdict。
    """
    if rounds < 0 or rounds > 2 or top_k < 1:
        raise ValueError("refine_rounds 限 0..2，refine_top_k 必须 >= 1")
    rows = list(cands)
    order = list(ranked)
    trace: list = []
    for rd in range(1, rounds + 1):
        seeds = [x for x in order if x.get("shape_ok")
                 and x.get("verdict") not in ("fail_to_pass",
                                              "collect_error")][:top_k]
        new_rows: list = []
        n_feedback = 0
        for seed in seeds:
            fb = feedback_fn(seed)
            if not fb:
                continue
            n_feedback += 1
            row = make_row_fn(seed, fb, rd)
            if row is not None:
                new_rows.append(row)
        rows = rows + new_rows
        order = M.score_and_rank(rows, runner_fn)
        trace.append({
            "round": rd, "n_seeds": len(seeds),
            "n_feedback_nonempty": n_feedback,
            "n_generated": len(new_rows),
            "n_shape_ok": sum(1 for x in new_rows if x.get("shape_ok")),
            "n_empty_out": sum(1 for x in new_rows if x.get("out_len") == 0),
            "prompt_lens": [int(x.get("prompt_len") or 0) for x in new_rows],
            "n_f2p_total": sum(1 for x in order
                               if x.get("verdict") == "fail_to_pass"),
            "top1_verdict": order[0]["verdict"] if order else "no_candidate",
        })
    return order, rows, trace


def adaptive_extra_locations(loc_trace: Dict[str, Any], catalog_size: int,
                             chosen: int, *, m_per_location: int = 3,
                             max_candidates: int = 21) -> int:
    """③ 自适应 TTS：按定位不确定性决定追加几个**互异位置**。

    ⛔ 只扩位置 N，绝不扩同点 M（r256 实测同点重采样不增覆盖）；信号仅取
    定位阶段的 `n_rejected` / `n_rounds` 超额（非熵门控的粗粒度代理，如实标注）。
    结果受目录剩余规模与候选总预算上限双重约束。
    """
    n_rejected = int(loc_trace.get("n_rejected") or 0)
    n_rounds = int(loc_trace.get("n_rounds") or 0)
    n_target = int(loc_trace.get("n_target") or chosen)
    uncertainty = n_rejected + max(0, n_rounds - n_target)
    want = 2 if uncertainty >= 3 else (1 if uncertainty >= 1 else 0)
    room = max(0, catalog_size - chosen)
    budget = max(0, max_candidates // max(1, m_per_location) - chosen)
    return max(0, min(want, room, budget))


def sample_more_locations(provider: Any, issue: str,
                          catalog: Sequence[Dict[str, Any]],
                          chosen: Sequence[str], extra: int,
                          *, temperature: float = 0.7) -> Dict[str, Any]:
    """续采 `extra` 个互异位置（复用 r272 同源位置 prompt/解析，禁已选）。"""
    taken = list(chosen)
    rounds = 0
    rejected = 0
    target = len(taken) + extra
    max_rounds = max(4 * extra, 4)
    while len(taken) < target and rounds < max_rounds:
        rounds += 1
        out = provider.complete(M.build_location_prompt(issue, catalog, taken),
                                system=lrp.SYSTEM, max_tokens=48,
                                temperature=temperature)
        got = M.parse_location_id(out, catalog, taken)
        if got is None:
            rejected += 1
        else:
            taken.append(got)
    return {"new_locations": taken[len(chosen):], "n_rounds": rounds,
            "n_rejected": rejected,
            "shortfall": len(taken) < target}


def run_b_candidate(repo: Path, sha: str, src: str, test: str, runner: str,
                    provider: Any, *, n_locations: int = 5,
                    m_per_location: int = 3,
                    temperature: float = 0.7,
                    refine_rounds: int = 0,
                    refine_top_k: int = 2,
                    save_patches: str = "",
                    tts_mode: str = "fixed") -> Dict[str, Any]:
    """单真 bug 的 B 候选生成 + 差分排序；量具自证 fail-closed。

    `refine_rounds=0`（默认）与 r275 逐字段同口径；>0 才启用 ① 执行反馈迭代：
    每轮取前 `refine_top_k` 个形状合法但未过闸的候选，把同源 pytest 失败信号
    回灌生成器再产 1 条候选，合并后仍走同一 `_runner` + `M.score_and_rank`。
    `save_patches` 默认 "" 不落盘；显式给目录时把形状合法候选全文与 human fix
    独立落盘供 ② 独立 verifier 抽检（只产重排信号、绝不进生成器 prompt）。
    """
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

    if tts_mode not in ("fixed", "adaptive"):
        raise ValueError("tts_mode 只能是 fixed 或 adaptive")
    catalog = M.definition_catalog(bug_full)
    loc_trace = M.sample_locations(provider, issue, catalog, n_locations,
                                   temperature=temperature)
    extra_trace = None
    if tts_mode == "adaptive":
        extra = adaptive_extra_locations(
            loc_trace, len(catalog), len(loc_trace["locations"]),
            m_per_location=m_per_location)
        if extra > 0:
            extra_trace = sample_more_locations(
                provider, issue, catalog, loc_trace["locations"], extra,
                temperature=temperature)
            loc_trace = {
                **loc_trace,
                "locations": loc_trace["locations"] + extra_trace["new_locations"],
                "n_rounds": loc_trace["n_rounds"] + extra_trace["n_rounds"],
                "n_rejected": loc_trace["n_rejected"] + extra_trace["n_rejected"],
                "n_target": len(loc_trace["locations"]) + len(extra_trace["new_locations"]),
                "shortfall": bool(loc_trace["shortfall"] or extra_trace["shortfall"]),
                "adaptive_extra": len(extra_trace["new_locations"]),
            }
        else:
            loc_trace = {**loc_trace, "adaptive_extra": 0}
    locations = [catalog[next(i for i, x in enumerate(catalog)
                              if x["id"] == tid)] for tid in loc_trace["locations"]]
    if refine_rounds < 0 or refine_rounds > 2 or refine_top_k < 1:
        raise ValueError("refine_rounds 限 0..2，refine_top_k 必须 >= 1")
    cands = _generate_candidates(issue, bug_full, locations, provider,
                                 m_per_location, temperature=temperature)
    for c in cands:
        c["round"] = 0
        c["parent_rank"] = 0
    by_id = {loc["id"]: loc for loc in locations}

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

        def _fb_of(seed: Dict[str, Any]) -> str:
            fb_tree = work / "feedback"
            if fb_tree.exists():
                shutil.rmtree(fb_tree)
            shutil.copytree(base, fb_tree)
            (fb_tree / src).write_text(seed["cand_full"], encoding="utf-8")
            ef = vrp._env_extra_for(subdir, fb_tree)
            return run_pytest_feedback(runner, fb_tree, test, env_extra=ef,
                                       trees=(base, work))

        def _make_row(seed: Dict[str, Any], fb: str, rd: int) -> Dict[str, Any]:
            loc = by_id[seed["location"]]
            prev = _previous_snippet(seed["cand_full"], seed["qualname"])
            return _refine_one(issue, loc, prev, fb, provider, bug_full,
                               round_idx=rd, parent_rank=int(seed["rank"]),
                               temperature=temperature)

        ranked, cands, refine_trace = refine_ranked(
            ranked, cands, runner_fn=_runner, feedback_fn=_fb_of,
            make_row_fn=_make_row, rounds=refine_rounds, top_k=refine_top_k)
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

    rec: Dict[str, Any] = {
        "tool": "aether.b_candidate", "origin": ORIGIN, "claim": CLAIM,
        "sample": {"repo": str(repo), "sha": sha, "src": src, "test": test},
        "judge": {"ruler": "r246 _classify_pair + 外部 pytest 真仓测试",
                  "runner": runner, "ruler_ok": ruler_ok,
                  "self_check": {"human_fix": f"{v_human}:{r_human}",
                                 "noop": f"{v_noop}:{r_noop}"},
                  "oracle_fed_to_generator": False},
        "locations": loc_trace,
        "refine": {"rounds": refine_rounds, "top_k": refine_top_k,
                   "oracle_fed_to_generator": False, "feedback_is_verdict": False,
                   "trace": refine_trace},
        "ranking_control": ranking_control,
        "ranking": [{k: v for k, v in r.items()
                     if k not in ("cand_full", "cand_min")} for r in ranked],
        "summary": M.summarize(ranked, loc_trace),
        "provider": {"kind": "http_thinking",
                     "model": getattr(provider, "model", ""),
                     "base_url": getattr(provider, "base_url", ""),
                     "stats": getattr(provider, "stats", {})},
    }
    if tts_mode == "adaptive":
        rec["tts"] = {"mode": "adaptive",
                      "extra_locations": int(loc_trace.get("adaptive_extra") or 0),
                      "uncertainty_signal": "n_rejected + max(0, n_rounds - n_target)",
                      "same_location_resampling": False,
                      "extra_trace": extra_trace}
    if save_patches:
        pdir = Path(save_patches)
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "HUMAN_FIX.py").write_text(fix_full, encoding="utf-8")
        (pdir / "BUG_SRC.py").write_text(bug_full, encoding="utf-8")
        files = []
        for r in ranked:
            if not r.get("shape_ok"):
                continue
            fname = (f"r{r['rank']:02d}_{r['location']}_s{r['sample']}"
                     f"_round{int(r.get('round', 0))}.py")
            (pdir / fname).write_text(r["cand_full"], encoding="utf-8")
            files.append({"file": fname, "rank": int(r["rank"]),
                          "location": r["location"], "sample": r["sample"],
                          "round": int(r.get("round", 0)),
                          "verdict": r.get("verdict")})
        rec["patches"] = {"dir": str(pdir), "files": files,
                          "ref": "HUMAN_FIX.py", "bug": "BUG_SRC.py",
                          "oracle_fed_to_generator": False,
                          "note": "仅供独立 verifier 事后重排抽检，绝不进生成 prompt"}
    return rec


def to_json(rec: Dict[str, Any]) -> str:
    return json.dumps(rec, ensure_ascii=False, indent=2, default=str)
