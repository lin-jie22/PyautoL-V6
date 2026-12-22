#!/usr/bin/env python3
"""r264（用户拍板 A 执行）：候选④新形态——同分池输出 + 异源裁决（脚本层并列通道）。

旧形态「在同分组内挑一个」已被两轮独立取证封死：
  · r185：S1/S4/S5/S6 四种纯结构无答案 tie-break 全败；
  · r263：本地 LLM 判别器 label/conf 同样无区分力（acc=0.5=随机、Brier=0.3495>0.25）。
本形态改变框架而不是换信号：不挑，把整个同分池交给外部 pytest 异源裁决。

⛔ 红线（全程）：
  · `aether/synthesize.py` 的 `synthesize_patch` 老路径一字不改（`ok > best[0]` 保留）；
    本脚本只是并列通道，不接 evolve/discover 默认链，不碰 `agent.py` `81dd4c4`、
    r250 三锁、caliber、CI 真跑依赖铁律。
  · 判据同源：`synth_candidates` / `score_source` / `locate_focus` 直接 import 自
    `aether.synthesize`；下游裁决复用 `scripts/llm_repair_real_pair.py::_pair_verdict`
    （r246 同源 `_classify_pair` + 外部 pytest 真仓测试），不另写判据。
  · origin 恒 `real_test_pair`，不升 `real_auto_fix`、不报生产收益。
  · 射程诚实：仅对「真修复已在候选池」样本有效；不解决 r203/r243 算子射程缺口。
"""
from __future__ import annotations

import argparse
import difflib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aether.synthesize import (locate_focus, score_source,  # noqa: E402
                               synth_candidates)

ORIGIN = "real_test_pair"
DEFAULT_REPO = "/tmp/realrepo/boltons"
DEFAULT_SHA = "64e6430"
DEFAULT_SRC = "boltons/setutils.py"
DEFAULT_TEST = "tests/test_setutils.py"
#: ⛔ boltons 64e6430 的旧 `tests/conftest.py` 用 `pytest_ignore_collect(path, config)`，
#:    与 runner venv 的 pytest 9.2.0 hookspec 不兼容（双版 PluginValidationError ⇒
#:    连人类修复都判 fix_also_fail）。`--noconftest` 是 runner 参数兼容绕行，不改判据；
#:    下方 compare_64e6430 内置 human-fix / noop 双对照量具自证。
DEFAULT_RUNNER = "/tmp/v6_r255_runner_venv/bin/python -m pytest --noconftest"
#: r185 同源 A 组判据（V6 内部沙箱跑分，只定同分组，不作最终真值）
TESTS_A = [{"name": "index_after_discard", "call": "s.index(5)",
            "expect": 4,
            "prelude": {"setup_0": "s = IndexedSet(range(10))",
                        "setup_1": "s.discard(1)"}}]
#: 真仓 64e6430 人类修复的逐字 diff 行（r185 REAL_DIFF 同源）
REAL_DIFF = frozenset(["+apparent_index -= d_stop - d_start",
                       "-apparent_index -= d_stop + d_start"])


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def _deps():
    lrp = _load("lrp_tiepool", "scripts/llm_repair_real_pair.py")
    vrp = _load("vrp_tiepool", "scripts/verify_real_test_pair.py")
    return lrp, vrp


# ──────────────────────────────────────────────────────────────
# 纯函数：并列通道 + 老路径对照（契约可直接测，不真调 pytest）
# ──────────────────────────────────────────────────────────────

def synthesize_tie_pool(broken_src: str,
                        tests: List[Dict[str, Any]],
                        *,
                        max_cands: int = 400,
                        max_runs: int = 200,
                        timeout: float = 20.0,
                        min_gain: int = 1,
                        pool_cap: int = 20,
                        pkg: Optional[Dict[str, Any]] = None,
                        focus: Optional[Sequence[str]] = None,
                        scorer: Optional[Callable[..., Tuple[int, List[str], bool]]] = None,
                        ) -> Dict[str, Any]:
    """同分池输出：收集所有 `ok - base_ok >= min_gain 且 ok == best_ok` 的候选。

    · 跑分顺序与老 `synthesize_patch` 逐字一致（`cands[:max_runs]`，AST 序），
      故对照时两者测的是**同一个候选集合**，差别只在「挑一个 vs 全输出」。
    · 池按 `desc` 字典序确定性输出（与答案无关），上限 `pool_cap`。
    · `scorer` 可注入仅供反证（恒真 ⇒ 池扩大、裁决必须转红）；默认 `aether.score_source`。
    """
    score = scorer or score_source
    base_ok, bad, blew = score(broken_src, tests, timeout=timeout, pkg=pkg)
    res: Dict[str, Any] = {"base_ok": -1 if blew else base_ok, "n_blew": 0,
                           "n_cands": 0, "n_ran": 0, "best_ok": None,
                           "focus": [], "pool": [], "pool_cap": pool_cap}
    if blew:
        res["n_blew"] = 1
        return res

    if focus is None:
        texts = [f"{t.get('name', '')} {t.get('call', '')} "
                 f"{' '.join(str(v) for v in (t.get('prelude') or {}).values())}"
                 for t in tests]
        focus = locate_focus(broken_src, texts)
    res["focus"] = list(focus)
    if not focus:
        return res

    cands = synth_candidates(broken_src, focus, max_cands=max_cands)
    res["n_cands"] = len(cands)
    best_ok: Optional[int] = None
    hits: List[Dict[str, Any]] = []
    for desc, cand, mode in cands[:max_runs]:
        ok, _bad, blew2 = score(cand, tests, timeout=timeout, pkg=pkg)
        if blew2:
            res["n_blew"] += 1
            continue
        res["n_ran"] += 1
        if ok - base_ok < min_gain:
            continue
        item = {"desc": desc, "cand": cand, "mode": mode, "ok": ok}
        if best_ok is None or ok > best_ok:
            best_ok = ok
            hits = [item]
        elif ok == best_ok:
            hits.append(item)

    res["best_ok"] = best_ok
    res["pool"] = sorted(hits, key=lambda x: x["desc"])[:pool_cap]
    return res


def legacy_first_winner(broken_src: str,
                        tests: List[Dict[str, Any]],
                        *,
                        max_cands: int = 400,
                        max_runs: int = 200,
                        timeout: float = 20.0,
                        min_gain: int = 1,
                        pkg: Optional[Dict[str, Any]] = None,
                        focus: Optional[Sequence[str]] = None,
                        scorer: Optional[Callable[..., Tuple[int, List[str], bool]]] = None,
                        ) -> Optional[Dict[str, Any]]:
    """复现老 `synthesize_patch` 的 `ok > best[0]` 严格大于先到先得（供逐 run 对照）。"""
    score = scorer or score_source
    base_ok, _bad, blew = score(broken_src, tests, timeout=timeout, pkg=pkg)
    if blew:
        return None
    if focus is None:
        texts = [f"{t.get('name', '')} {t.get('call', '')} "
                 f"{' '.join(str(v) for v in (t.get('prelude') or {}).values())}"
                 for t in tests]
        focus = locate_focus(broken_src, texts)
    if not focus:
        return None
    best: Optional[Tuple[int, str, str]] = None
    for desc, cand, _mode in synth_candidates(broken_src, focus,
                                              max_cands=max_cands)[:max_runs]:
        ok, _b, blew2 = score(cand, tests, timeout=timeout, pkg=pkg)
        if blew2:
            continue
        if ok - base_ok >= min_gain and (best is None or ok > best[0]):
            best = (ok, desc, cand)
    if best is None:
        return None
    return {"ok": best[0], "desc": best[1], "cand": best[2]}


def adjudicate_pool(pool: Sequence[Dict[str, Any]],
                    verdict_of: Callable[[Dict[str, Any]], str],
                    *,
                    pass_verdict: str = "fail_to_pass") -> Dict[str, Any]:
    """下游异源裁决：对同分池每个成员调外部真值裁决器，筛出 `fail_to_pass`。

    `verdict_of` 默认由真实比较流程注入 r246 同源 `_pair_verdict`；契约反证用
    注入函数证明「恒真裁决器必把凑数解误判为真修复」（反证 B）。
    """
    hits: List[Dict[str, Any]] = []
    verdicts: List[Dict[str, Any]] = []
    for item in pool:
        v = verdict_of(item)
        verdicts.append({"desc": item["desc"], "verdict": v})
        if v == pass_verdict:
            hits.append({"desc": item["desc"], "cand": item["cand"]})
    return {"n_pool": len(pool), "n_f2p": len(hits), "f2p": hits,
            "verdicts": verdicts}


def map_minimal_diff_to_full(broken_minimal: str, cand_minimal: str,
                             full_src: str) -> Tuple[str, int]:
    """把最小源码的候选逐行改动精确映射回真仓完整源文件。

    ⛔ 只接受「完整源文件里唯一匹配」的精确行替换；任何歧义/块长不等都显式
    抛 ValueError，不猜、不模糊匹配（防把凑数解映射成另一个补丁）。
    """
    a = broken_minimal.splitlines()
    b = cand_minimal.splitlines()
    full_lines = full_src.splitlines()
    replacements: List[Tuple[str, str]] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b).get_opcodes():
        if tag == "equal":
            continue
        if tag == "replace" and (i2 - i1) == (j2 - j1):
            replacements.extend((a[i].strip(), b[j].strip())
                                for i, j in zip(range(i1, i2), range(j1, j2)))
        elif tag == "insert" and i1 == i2:
            raise ValueError("候选含插入行，拒绝映射到完整源文件")
        elif tag == "delete" and j1 == j2:
            raise ValueError("候选含删除行，拒绝映射到完整源文件")
        else:
            raise ValueError(f"不支持的 diff 形态: {tag} {i1}:{i2}->{j1}:{j2}")

    out = list(full_lines)
    for old, new in replacements:
        if not old:
            raise ValueError("候选含空行替换，拒绝")
        idx = [k for k, line in enumerate(out) if line.strip() == old]
        if len(idx) != 1:
            raise ValueError(f"完整源文件匹配数 {len(idx)} != 1: {old!r}")
        #: ⛔ 必须保留真仓原行的前导缩进（r265 实测：.strip() 替换吃掉 12 空格
        #    缩进 ⇒ 真修复候选在真仓 pytest 里语法/语义损坏，误判 not_f2p）。
        line = out[idx[0]]
        indent = line[:len(line) - len(line.lstrip())]
        out[idx[0]] = indent + new
    return "\n".join(out) + "\n", len(replacements)


def changed_diffset(broken: str, cand: str) -> frozenset:
    """候选相对 broken 的逐行 diff 集合（r185 REAL_DIFF 同口径）。"""
    out: List[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
            None, broken.splitlines(), cand.splitlines()).get_opcodes():
        if tag == "equal":
            continue
        if tag in ("replace", "delete"):
            out.extend("-" + broken.splitlines()[i].strip() for i in range(i1, i2))
        if tag in ("replace", "insert"):
            out.extend("+" + cand.splitlines()[j].strip() for j in range(j1, j2))
    return frozenset(out)


def _rebuild_64e6430_minimal(repo: Path) -> Tuple[str, str, str, str]:
    """从真仓 boltons 64e6430 重建 r185 最小源码（不依赖已消失的 /tmp/v6-r179-realbug）。"""
    import subprocess
    def git(*args: str) -> str:
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True)
    full = git("show", f"{DEFAULT_SHA}^:{DEFAULT_SRC}")
    test_src = git("show", f"{DEFAULT_SHA}:{DEFAULT_TEST}")
    lines = full.splitlines(keepends=True)
    start = next(i for i, l in enumerate(lines) if l.startswith("class IndexedSet("))
    end = next(i for i in range(start + 1, len(lines))
               if lines[i].startswith("def ") or lines[i].startswith("class "))
    broken_minimal = "".join(lines[:start] + lines[start:end])
    fixed_minimal = broken_minimal.replace(
        "apparent_index -= d_stop + d_start",
        "apparent_index -= d_stop - d_start")
    return broken_minimal, fixed_minimal, full, test_src


def compare_64e6430(repo: Path = Path(DEFAULT_REPO), runner: str = DEFAULT_RUNNER,
                    *, pool_cap: int = 20) -> Dict[str, Any]:
    """真仓对照：老先到先得 vs 同分池 + 外部 pytest 异源裁决（64e6430）。"""
    lrp, _vrp = _deps()
    broken_min, fixed_min, full_bug, test_src = _rebuild_64e6430_minimal(repo)
    human_diff = changed_diffset(broken_min, fixed_min)
    if human_diff != REAL_DIFF:
        raise ValueError(f"真仓重建的人类 diff 与 r185 不符: {human_diff!r}")
    real_fix_full = lrp.git(repo, "show", f"{DEFAULT_SHA}:{DEFAULT_SRC}")
    mapped_real, _ = map_minimal_diff_to_full(broken_min, fixed_min, full_bug)
    if mapped_real != real_fix_full:
        raise ValueError("真修复映射与 64e6430 真实修复源码不逐字一致，拒绝对照")
    #: 量具自证（规则24）：正对照 human fix 必须 f2p，负对照 noop 必须 not_f2p
    v_human, r_human = lrp._pair_verdict(repo, DEFAULT_SHA, DEFAULT_SRC, DEFAULT_TEST,
                                         full_bug, real_fix_full, test_src, runner)
    v_noop, r_noop = lrp._pair_verdict(repo, DEFAULT_SHA, DEFAULT_SRC, DEFAULT_TEST,
                                       full_bug, full_bug, test_src, runner)
    if v_human != "fail_to_pass" or v_noop == "fail_to_pass":
        raise ValueError(f"量具自证失败 human={v_human}:{r_human} noop={v_noop}:{r_noop}")

    pool_res = synthesize_tie_pool(broken_min, TESTS_A, focus=["IndexedSet"],
                                   timeout=30.0, pool_cap=pool_cap)
    legacy = legacy_first_winner(broken_min, TESTS_A, focus=["IndexedSet"],
                                 timeout=30.0)
    verdict_reasons: Dict[str, List[str]] = {}

    def _verdict(item: Dict[str, Any]) -> str:
        mapped, _n = map_minimal_diff_to_full(broken_min, item["cand"], full_bug)
        v, reason = lrp._pair_verdict(repo, DEFAULT_SHA, DEFAULT_SRC, DEFAULT_TEST,
                                      full_bug, mapped, test_src, runner)
        verdict_reasons.setdefault(item["desc"], []).append(f"{v}:{reason}")
        return v

    adj = adjudicate_pool(pool_res["pool"], _verdict)
    legacy_verdict = (_verdict(legacy) if legacy else "no_candidate")
    real_desc = [x["desc"] for x in pool_res["pool"]
                 if changed_diffset(broken_min, x["cand"]) == human_diff]
    return {
        "tool": "synthesize_tie_pool", "origin": ORIGIN,
        "sample": {"repo": str(repo), "sha": DEFAULT_SHA, "src": DEFAULT_SRC,
                   "test": DEFAULT_TEST, "human_diff": sorted(human_diff),
                   "mapped_human_fix_matches_real_commit": mapped_real == real_fix_full},
        "judge": {"internal_ruler": "aether.score_source(TESTS_A)",
                  "external_ruler": "r246 _pair_verdict + 外部 pytest 真仓测试",
                  "runner": runner,
                  "ruler_ok": (v_human == "fail_to_pass"
                               and v_noop != "fail_to_pass"),
                  "self_check": {"human_fix": f"{v_human}:{r_human}",
                                 "noop": f"{v_noop}:{r_noop}"}},
        "pool": {"base_ok": pool_res["base_ok"], "best_ok": pool_res["best_ok"],
                 "n_cands": pool_res["n_cands"], "n_ran": pool_res["n_ran"],
                 "n_pool": len(pool_res["pool"]),
                 "descs": [x["desc"] for x in pool_res["pool"]],
                 "real_fix_descs": real_desc},
        "legacy": {"winner": legacy["desc"] if legacy else None,
                   "external_verdict": legacy_verdict,
                   "reason": verdict_reasons.get(legacy["desc"], [])[-1] if legacy else "",
                   "selected_true_fix": legacy_verdict == "fail_to_pass"},
        "tie_pool": {"n_f2p": adj["n_f2p"],
                     "f2p_descs": [x["desc"] for x in adj["f2p"]],
                     "verdicts": adj["verdicts"],
                     "verdict_reasons": verdict_reasons,
                     "selected_true_fix": bool(adj["n_f2p"] > 0)},
    }


def _self_test_counterfactuals() -> Dict[str, Any]:
    """内置反证组（纯函数，不真调 pytest）——证明判据非死代码。"""
    checks: Dict[str, Any] = {}
    src_a = "def f(x):\n    return x + 1\n"
    src_b = "def f(x):\n    return x - 1\n"
    tests = [{"name": "t", "call": "f(1)", "expect": 0}]

    def _scorer(cand, _tests, **_kw):
        return (1, [], False) if cand == src_b else (0, ["t"], False)

    p = synthesize_tie_pool(src_a, tests, scorer=_scorer, focus=["f"])
    checks["pool_selects_only_gain"] = (len(p["pool"]) == 1
                                        and p["pool"][0]["cand"] == src_b)
    legacy = legacy_first_winner(src_a, tests, scorer=_scorer, focus=["f"])
    checks["legacy_same_candidate"] = legacy is not None and legacy["cand"] == src_b

    # 反证 A1：scorer 恒真 ⇒ base_ok=best_ok=1，min_gain=1 下增量为 0 ⇒
    # 空池 fail-closed（r264 §4.4-A 预估「池包含全部候选」经实测订正为此形态）
    src_multi = ("def f(x):\n    if x > 3:\n        return x + 1\n"
                 "    return x - 1\n")
    p_all = synthesize_tie_pool(src_multi, tests,
                                scorer=lambda *_a, **_k: (1, [], False), focus=["f"])
    checks["A1_always_true_scorer_fails_closed"] = (
        p_all["base_ok"] == 1 and p_all["best_ok"] is None and len(p_all["pool"]) == 0)
    # 反证 A2：部分非增益候选被虚高打分污染同分池 ⇒ 池扩大，下游裁决须转红
    from aether.synthesize import synth_candidates
    polluted = {c for _d, c, _m in synth_candidates(src_a, ["f"])[:5]}
    p_real = synthesize_tie_pool(src_a, tests,
                                 scorer=lambda c, *_a, **_k: (1, [], False)
                                 if c == src_b else (0, ["t"], False), focus=["f"])
    p_poll = synthesize_tie_pool(
        src_a, tests,
        scorer=lambda c, *_a, **_k: (1, [], False)
        if (c == src_b or c in polluted) else (0, ["t"], False), focus=["f"])
    checks["A2_polluted_scorer_enlarges_pool"] = (
        len(p_poll["pool"]) > len(p_real["pool"]) > 0)

    # 反证 B：下游恒真裁决器必把凑数解误判为真修复
    pool_stub = [{"desc": "noop", "cand": src_a}, {"desc": "real", "cand": src_b}]
    adj_all_true = adjudicate_pool(pool_stub, lambda _x: "fail_to_pass")
    checks["B_always_true_verdict_false_positive"] = adj_all_true["n_f2p"] == 2
    adj_real = adjudicate_pool(pool_stub, lambda x: "fail_to_pass"
                               if x["cand"] == src_b else "same")
    checks["B_real_verdict_rejects_noop"] = adj_real["n_f2p"] == 1
    checks["B_real_verdict_picks_real"] = adj_real["f2p"][0]["desc"] == "real"

    # 反证 C：diff 映射歧义/插入必须显式拒绝，不猜
    try:
        map_minimal_diff_to_full("a = 1\n", "a = 1\nb = 2\n", "a = 1\n")
        checks["C_insert_rejected"] = False
    except ValueError:
        checks["C_insert_rejected"] = True
    try:
        map_minimal_diff_to_full("a = 1\n", "a = 2\n", "a = 1\na = 1\n")
        checks["C_ambiguous_rejected"] = False
    except ValueError:
        checks["C_ambiguous_rejected"] = True
    mapped, n_ap = map_minimal_diff_to_full("a = 1\n", "a = 2\n", "x = 0\na = 1\n")
    checks["C_unique_mapping_ok"] = (n_ap == 1 and mapped == "x = 0\na = 2\n")

    # 反证 E：老 synthesize_patch 源码逐字保留 ok > best[0]（零回归）
    synth_src = (ROOT / "aether" / "synthesize.py").read_text(encoding="utf-8")
    checks["E_legacy_strict_greater_intact"] = (
        "best is None or ok > best[0]" in synth_src)
    checks["ORIGIN_locked"] = ORIGIN == "real_test_pair"

    all_ok = all(bool(v) for v in checks.values())
    return {"all_ok": all_ok, "checks": checks}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="r264 同分池输出 + 异源裁决并列通道")
    ap.add_argument("--command", choices=["selftest", "compare"], required=True)
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--runner", default=DEFAULT_RUNNER)
    ap.add_argument("--pool-cap", type=int, default=20)
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)

    if args.command == "selftest":
        result = _self_test_counterfactuals()
    else:
        result = compare_64e6430(Path(args.repo), args.runner, pool_cap=args.pool_cap)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text[:3000])
    return 0 if (args.command != "selftest" or result.get("all_ok")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
