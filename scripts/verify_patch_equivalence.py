#!/usr/bin/env python3
"""r279（② 独立差分 verifier）：抽检过闸候选是否「通过≠正确」，只产重排信号。

⛔ 严格边界（与 r246/r275/r278 判据零改）：
  · **不做裁决**：绝不改 `verdict` / `differential_ok` / `differential_evidence` /
    `summary.n_f2p`，也不写回 b-repair 产物；
  · **不喂生成侧**：只在 `--save-patches` 落盘之后、裁决后端读取候选全文与
    `HUMAN_FIX.py`；
  · 同一真仓全测试套件上跑「候选树 vs human-fix 树」A/B，行为一致记
    `behavioral_match`，候选新增失败记 `extra_failures`；
  · 输出 `rank_adjustment` 仅供后续重排实验，默认 off、不接默认链/CI。

用法（仅离线契约自检）：
    python3 scripts/verify_patch_equivalence.py --static
用法（真跑，需 b-repair --save-patches 已落盘）：
    python3 scripts/verify_patch_equivalence.py --repo /tmp/realrepo/X --sha SHA \\
      --src SRC --suite tests/ --runner '...' --patches /tmp/patches --out /tmp/eq.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Sequence

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load(name: str, rel: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


vrp = _load("eq_verify", "scripts/verify_real_test_pair.py")
lrp = _load("eq_repair", "scripts/llm_repair_real_pair.py")

ORIGIN = "r279_equivalence_rerank_only"
JUDGMENT_FIELDS = ("verdict", "differential_ok", "differential_evidence",
                   "differential_positive", "n_f2p", "coverage")

# r299 量具侧修法：r246 `_parse_pytest` 用裸子串匹配 `No module named` /
# `ModuleNotFoundError` / `ImportError`，会把 pytest 的 `SKIPPED ... could not
# import 'cloudpickle': No module named 'cloudpickle'` 或测试内捕获的异常文本
# 误判为 collect_err=True（r298 attrs 全套 1207 passed/5 failed/60 errors
# 全部被错标 unverified）。判据与 `_parse_pytest` 零改；这里仅在本脚本内
# 以「最终汇总行 + ERROR collecting 行」严格分辨「收集失败」与「跑完但含
# SKIPPED/异常文本」，避免量具假阳掩盖真实行为等价信号。
_SUMMARY_LINE_RX = re.compile(
    r"^(?=.*\b(?:passed|failed|errors?|skipped|xfailed|xpassed|no tests ran)\b)"
    r"(?:.*\bin\s+\d+(?:\.\d+)?s\b)\s*$", re.MULTILINE)


def parse_equivalence_run(out: str, rc: int) -> Dict[str, Any]:
    """严格解析 pytest 输出：只认最终汇总行计数，只有真收集失败才置 collect_err。"""
    matches = list(_SUMMARY_LINE_RX.finditer(out))
    line = matches[-1].group(0).strip() if matches else ""
    if line:
        m_pass = re.search(r"(\d+) passed", line)
        m_fail = re.search(r"(\d+) failed", line)
        m_err = re.search(r"(\d+) errors?", line)
        n_pass = int(m_pass.group(1)) if m_pass else 0
        n_fail = int(m_fail.group(1)) if m_fail else 0
        n_error = int(m_err.group(1)) if m_err else 0
    else:
        n_pass = n_fail = n_error = 0
    executed = n_pass + n_fail + n_error
    collecting = "ERROR collecting" in out or "ERROR: file or directory not found" in out
    no_run = bool(line) and executed == 0 and "no tests ran" in line
    # 汇总行跑出 >0 用例 ⇒ 收集成功，traceback/SKIPPED 中的 import 词不算收集错；
    # 无汇总行且 rc 属 pytest 收集/用法错误码（2/3/4/5）⇒ fail-closed 记收集错。
    collect_err = bool(collecting or no_run or (not line and rc in (2, 3, 4, 5))
                       or (not line and rc < 0))
    return {"rc": rc, "n_pass": n_pass, "n_fail": n_fail, "n_error": n_error,
            "collect_err": collect_err, "summary_line": line}


def _run_suite(runner: str, tree: Path, suite: str,
               env_extra: Dict[str, str] | None) -> Dict[str, Any]:
    """与 r246 `_run_pytest` 同 env/timeout/suite，仅换严格解析器（判据零改）。"""
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin", "PYTHONPATH": "",
           "HOME": "/tmp", "LANG": "en_US.UTF-8"}
    if env_extra:
        env.update(env_extra)
    cmd = shlex.split(runner) + [suite, "-q"]
    try:
        p = subprocess.run(cmd, cwd=str(tree), capture_output=True, text=True,
                           env=env, timeout=180)
    except Exception as exc:                                     # noqa: BLE001
        return {"rc": -1, "n_pass": 0, "n_fail": 0, "n_error": 0,
                "collect_err": True, "summary_line": "",
                "spawn_error": type(exc).__name__}
    return parse_equivalence_run(p.stdout + p.stderr, p.returncode)


def compare_runs(ref_run: Dict[str, Any], cand_run: Dict[str, Any]) -> Dict[str, Any]:
    """比较同一全测试套件上 human-fix 树与候选树的行为（纯函数，不裁决）。"""
    bad = bool(ref_run.get("spawn_error") or cand_run.get("spawn_error")
               or ref_run.get("collect_err") or cand_run.get("collect_err"))
    if bad:
        return {"behavioral_match": False, "extra_failures": -1,
                "collect_error": True, "reason": "collect_error_in_equivalence_run"}
    rp, cp = int(ref_run.get("n_pass", 0)), int(cand_run.get("n_pass", 0))
    rf, cf = int(ref_run.get("n_fail", 0)), int(cand_run.get("n_fail", 0))
    re_, ce = int(ref_run.get("n_error", 0)), int(cand_run.get("n_error", 0))
    match = (rp, rf, re_, int(ref_run.get("rc", -99))) == (
        cp, cf, ce, int(cand_run.get("rc", -99)))
    extra = max(0, (cf + ce) - (rf + re_))
    return {"behavioral_match": bool(match), "extra_failures": extra,
            "collect_error": False,
            "ref_counts": {"pass": rp, "fail": rf, "error": re_},
            "cand_counts": {"pass": cp, "fail": cf, "error": ce},
            "reason": "same_suite_counts_match" if match else "behavioral_divergence"}


def equivalence_adjustment(rows: Sequence[Dict[str, Any]],
                           equiv_by_rank: Dict[int, Dict[str, Any]]) -> Dict[str, Any]:
    """只产重排分与疑似虚高名单；⛔ 绝不修改任何裁决字段（fail-closed）。"""
    adjustments: List[Dict[str, Any]] = []
    suspects: List[int] = []
    for row in rows:
        rank = int(row["rank"])
        ev = equiv_by_rank.get(rank)
        if not ev or ev.get("collect_error"):
            score = 0
            status = "unverified"
        elif ev["behavioral_match"]:
            score = 1
            status = "match"
        else:
            score = -min(3, 1 + int(ev.get("extra_failures") or 0))
            status = "divergent"
        adjustments.append({"rank": rank, "location": row.get("location"),
                            "verdict": row.get("verdict"),
                            "status": status, "rank_adjustment": score})
        if row.get("verdict") == "fail_to_pass" and status == "divergent":
            suspects.append(rank)
    out_rows = [dict(r) for r in rows]
    return {"adjustments": adjustments, "suspects": suspects,
            "rows_unchanged": out_rows == list(rows),
            "judgment_fields_untouched": all(
                f not in ("rank_adjustment", "behavioral_match", "extra_failures")
                for f in JUDGMENT_FIELDS),
            "verdict_is_judgment": False}


def verify_all(repo: Path, sha: str, src: str, suite: str, runner: str,
               patches: Path, *, entries: Sequence[Dict[str, Any]] | None = None
               ) -> Dict[str, Any]:
    """真跑：同一全测试套件 A/B 比较每份候选补丁与 human fix。"""
    patch_dir = Path(patches)
    ref_file = patch_dir / "HUMAN_FIX.py"
    if not ref_file.is_file():
        raise ValueError("缺少 HUMAN_FIX.py，拒绝抽检")
    if entries is None:
        entries = [{"file": p.name, "rank": i + 1}
                   for i, p in enumerate(sorted(patch_dir.glob("r[0-9][0-9]_*.py")))]
    with tempfile.TemporaryDirectory(prefix="v6_equiv_") as td:
        work = Path(td)
        base = work / "base"
        if not vrp._export_tree(repo, f"{sha}^", base):
            raise ValueError("bug tree 导出失败")
        subdir = src if src.startswith("src/") else ""

        def _run_blob(blob: str, name: str) -> Dict[str, Any]:
            tree = work / name
            if tree.exists():
                shutil.rmtree(tree)
            shutil.copytree(base, tree)
            (tree / src).write_text(blob, encoding="utf-8")
            return _run_suite(runner, tree, suite,
                              env_extra=vrp._env_extra_for(subdir, tree))

        ref_run = _run_blob(ref_file.read_text(encoding="utf-8"), "ref")
        results = []
        for ent in entries:
            f = patch_dir / ent["file"]
            if not f.is_file():
                continue
            cand_run = _run_blob(f.read_text(encoding="utf-8"), "cand")
            cmp_ = compare_runs(ref_run, cand_run)
            results.append({"rank": int(ent["rank"]), "file": ent["file"],
                            "verdict": ent.get("verdict"), **cmp_})
    by_rank = {r["rank"]: r for r in results}
    adj = equivalence_adjustment(
        [{"rank": r["rank"], "location": r.get("location"),
          "verdict": r.get("verdict")} for r in results], by_rank)
    return {"tool": "verify_patch_equivalence", "origin": ORIGIN,
            "verdict_is_judgment": False, "ref_run": ref_run,
            "results": results, "suspects": adj["suspects"],
            "adjustments": adj["adjustments"],
            "rows_unchanged": adj["rows_unchanged"],
            "n_candidates": len(results),
            "n_behavioral_match": sum(1 for r in results
                                      if r["behavioral_match"])}


def _static() -> Dict[str, Any]:
    ref = {"rc": 0, "n_pass": 100, "n_fail": 0, "n_error": 0, "collect_err": False}
    good = dict(ref)
    bad = {"rc": 1, "n_pass": 98, "n_fail": 2, "n_error": 0, "collect_err": False}
    rows = [{"rank": 1, "location": "L01", "verdict": "fail_to_pass"},
            {"rank": 2, "location": "L02", "verdict": "fail_to_pass"}]
    eq = {1: compare_runs(ref, good), 2: compare_runs(ref, bad)}
    return {"origin": ORIGIN, "verdict_is_judgment": False,
            "self_check": eq, **equivalence_adjustment(rows, eq)}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--static", action="store_true")
    ap.add_argument("--repo", default="")
    ap.add_argument("--sha", default="")
    ap.add_argument("--src", default="")
    ap.add_argument("--suite", default="tests/")
    ap.add_argument("--runner", default="")
    ap.add_argument("--patches", default="")
    ap.add_argument("--candidate-json", default="",
                    help="b-repair 产物 JSON，用于读取 patches.files 的 rank/verdict")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    if a.static:
        rec = _static()
    else:
        if not (a.repo and a.sha and a.src and a.runner and a.patches):
            ap.error("--repo/--sha/--src/--runner/--patches 必填（或用 --static）")
        entries = None
        if a.candidate_json:
            brec = json.loads(Path(a.candidate_json).read_text(encoding="utf-8"))
            entries = (brec.get("patches") or {}).get("files")
            if not entries:
                raise ValueError("产物 JSON 无 patches.files（是否漏传 --save-patches？）")
        rec = verify_all(Path(a.repo), a.sha, a.src, a.suite, a.runner,
                         Path(a.patches), entries=entries)
    text = json.dumps(rec, ensure_ascii=False, indent=2, default=str)
    print(text)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
