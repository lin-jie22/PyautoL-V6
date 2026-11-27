"""从真实 repo 的 git 历史**自动发现候选缺陷测试**（r164，用户拍板落地）。

补上的一环
----------
此前链路：`给定 commit/测试（人工）→ spec 自动提取(r163) → 搜修复 → found`。
本模块自动产出那个「给定」：`repo → 扫 git 历史 → 候选缺陷测试清单`，
每条带 **spec 来源、F2P 证据、搜索边界、剩余未知**，可直接喂给 r163 的
`--test-file/--test-name` 通道。

判据纪律（skill eval-standard-anchoring）
----------------------------------------
1. **标准不可被被测者改写**（契约①）：expect 来自测试源码断言（外部权威），
   gold 由健康源（fix 版本）`build_sideeffect_tasks` 实跑取得；缺陷源（parent
   版本）拿不到 gold，无途径自证绿。
2. **同源**（契约⑥）：spec 用生产 `spec_extract.extract_spec_fields`，判据用
   生产 `sideeffect_worldgen.build_sideeffect_tasks` + `synthesize.score_source`，
   本模块不另写提取/判定逻辑；commit 选择词表 FIX_WORDS 与
   `probe_alias_demote.FIX_WORDS`（被 174 锚钉死）逐字同口径，由契约比对，
   不 import scripts（产品层零依赖探针层）。
3. **判定从严**（契约③）：不可提取 / 取金失败 / 非 F2P 一律不报候选，失败
   原因进 `unknowns`（缺失不读成否定，契约⑤）。
4. **反证非死代码**（契约⑥）：同版本自对拍（bug:=fix）恒 0 F2P——健康源在
   判据上全绿，不可能同时「缺陷源失败」；契约 injected 事故版验证。

能力边界（诚实，⛔ 不可越）
--------------------------
- 只覆盖「改一个源码文件 + 同 commit 动测试」的 fix commit（与锚同口径）；
- 只覆盖 r163 的字面形态 spec（相对断言/外部数据 fail-closed）；
- 76 候选 / 1 F2P（boltons f1034b0）的实测读数见报告 §29，不外推「任意
  repo 都能扫出缺陷」（规则 74）；
- 发现的是**候选**（测试在 fix 绿、parent 红），不是「系统自主理解缺陷」，
  也不是修复收益；后续仍需 spec→搜修复→行为对拍。
"""
from __future__ import annotations

import ast
import hashlib
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .sideeffect_worldgen import SideEffectSpec, build_sideeffect_tasks
from .synthesize import score_source
from .spec_extract import SpecExtractError, extract_spec_fields

#: 与 scripts/probe_alias_demote.FIX_WORDS 逐字同口径（契约比对，不 import）。
#: ⛔ 放宽词表 = 放松选取口径 = 跨仓库覆盖率读起来变好而实际没变，禁止。
FIX_WORDS = ("fix", "resolve", "handle", "correct", "bug", "repair",
             "regression")

#: 观察包装防挂死上限（与 spec_extract 默认一致），gold 搜索上界。
_OBS_MAX_READS = 100


def _git(repo: Path, *args: str) -> str:
    """只读 git 调用；失败返回空串（fail-closed，不抛给调用方当作证据）。"""
    p = subprocess.run(["git", "-C", str(repo), *args],
                       capture_output=True, text=True)
    return p.stdout if p.returncode == 0 else ""


def _blob_id(text: str) -> str:
    """源码身份：内容寻址 sha256（不依赖 git 命令，纯函数可测）。"""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def select_candidate_commits(repo: Path, subdir: str,
                             limit: int) -> List[Dict[str, Any]]:
    """挑「修 subdir 下恰好一个 .py、且同 commit 动了 tests/」的 commit。

    口径逐字对齐 probe_alias_demote.select_commits（174 锚的 extractor）：
    FIX_WORDS 命中 subject、srcs 恰 1、tests 非空。⛔ 换仓库只传 subdir。
    """
    if limit < 1:
        return []
    out: List[Dict[str, Any]] = []
    for sha in _git(repo, "log", "--format=%H").split():
        subj = _git(repo, "log", "-1", "--format=%s", sha).strip().lower()
        if not any(w in subj for w in FIX_WORDS):
            continue
        files = [l.strip() for l in
                 _git(repo, "show", "--name-only", "--format=", sha).splitlines()
                 if l.strip()]
        srcs = [f for f in files if f.startswith(subdir)
                and f.endswith(".py") and "__init__" not in f]
        tests = [f for f in files if f.startswith("tests/")
                 and f.endswith(".py")]
        if len(srcs) != 1 or not tests:
            continue
        out.append({"sha": sha[:7], "full_sha": sha, "src": srcs[0],
                    "test_files": tests, "subject": subj})
        if len(out) >= limit:
            break
    return out


def _test_names(test_source: str) -> List[str]:
    """测试函数清单（只取顶层 test_*，纯函数）。"""
    try:
        tree = ast.parse(test_source)
    except SyntaxError:
        return []
    return [n.name for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            and n.name.startswith("test_")]


def judge_candidate(fix_source: str, bug_source: str, test_source: str,
                    test_name: str, *, timeout: float = 8.0) -> Dict[str, Any]:
    """纯函数：判定单条 (fix源, 缺陷源, 测试, 测试名) 是否 F2P。

    verdict ∈ {f2p, no_f2p, extract_fail, probe_fail}。⛔ gold 只从 fix 源取。
    """
    try:
        fields = extract_spec_fields(test_source, test_name,
                                     obs_max_reads=_OBS_MAX_READS)
    except SpecExtractError as exc:
        return {"verdict": "extract_fail", "reason": exc.reason}
    spec = SideEffectSpec(**fields)
    built = build_sideeffect_tasks(fix_source, spec, timeout=timeout)
    if not built.get("valid"):
        return {"verdict": "probe_fail", "reason": built.get("reason")}
    tasks = built["tasks"]
    ok_fix, bad_fix, blown_fix = score_source(fix_source, tasks, timeout=timeout)
    ok_bug, bad_bug, blown_bug = score_source(bug_source, tasks, timeout=timeout)
    detail: Dict[str, Any] = {
        "gold": built.get("gold"),
        "fix": {"ok": ok_fix, "bad": len(bad_fix or []), "blown": bool(blown_fix)},
        "bug": {"ok": ok_bug, "bad": len(bad_bug or []), "blown": bool(blown_bug)},
        "n_tests": len(tasks),
        "spec_expect": spec.expect,
        "call": spec.call,
        "setup": spec.setup,
    }
    f2p = (ok_fix == len(tasks) and not bad_fix and not blown_fix
           and (ok_bug < len(tasks) or bool(bad_bug) or bool(blown_bug)))
    detail["verdict"] = "f2p" if f2p else "no_f2p"
    return detail


def _inc(d: Dict[str, int], key: str) -> None:
    d[key] = d.get(key, 0) + 1


def discover_candidates(repo: Path, *, subdir: str = "boltons/",
                        limit: int = 200, timeout: float = 8.0) -> Dict[str, Any]:
    """扫 repo → 候选缺陷测试清单 + 搜索边界 + 剩余未知。

    产物可直接 json.dumps；`candidates` 为空**不表示**无缺陷（skill 契约⑤：
    缺失不读成否定），须连 `scan` / `unknowns` 一起读。
    """
    cands = select_candidate_commits(repo, subdir, limit)
    scan: Dict[str, Any] = {
        "n_candidates": len(cands), "n_fix_src_ok": 0,
        "n_tests_read": 0, "n_tests_judged": 0, "n_f2p": 0,
    }
    unknowns: Dict[str, Any] = {
        "extract_fail": {}, "probe_fail": {},
        "no_fix_src": 0, "no_test_src": 0,
        "note": "未覆盖的 commit/测试形态不是『无缺陷』；相对断言与外部数据"
                "形态 fail-closed，需求解后另立通道。",
    }
    found: List[Dict[str, Any]] = []
    for c in cands:
        fix_src = _git(repo, "show", "%s:%s" % (c["sha"], c["src"]))
        bug_src = _git(repo, "show", "%s^:%s" % (c["sha"], c["src"]))
        if not fix_src or not bug_src:
            _inc(unknowns, "no_fix_src")  # type: ignore[arg-type]
            continue
        scan["n_fix_src_ok"] += 1
        for tf in c["test_files"]:
            tsrc = _git(repo, "show", "%s:%s" % (c["sha"], tf))
            if not tsrc:
                unknowns["no_test_src"] += 1
                continue
            scan["n_tests_read"] += 1
            for tname in _test_names(tsrc):
                scan["n_tests_judged"] += 1
                v = judge_candidate(fix_src, bug_src, tsrc, tname,
                                    timeout=timeout)
                verdict = v["verdict"]
                if verdict == "extract_fail":
                    _inc(unknowns["extract_fail"], v.get("reason", "unknown"))
                    continue
                if verdict == "probe_fail":
                    _inc(unknowns["probe_fail"], v.get("reason", "unknown"))
                    continue
                if verdict != "f2p":
                    continue
                scan["n_f2p"] += 1
                found.append({
                    "sha": c["sha"], "src": c["src"], "test_file": tf,
                    "test": tname, "subject": c["subject"],
                    "spec": {"setup": v["setup"], "call": v["call"],
                             "expect": v["spec_expect"]},
                    "gold": v["gold"],
                    "f2p": {"fix": v["fix"], "bug": v["bug"],
                            "n_tests": v["n_tests"]},
                    # 契约⑤：证据 ID + 搜索边界 + 剩余未知，逐条可追溯
                    "evidence": {
                        "fix_blob": _blob_id(fix_src),
                        "bug_blob": _blob_id(bug_src),
                        "test_blob": _blob_id(tsrc),
                        "evidence_id": _blob_id(fix_src + bug_src + tsrc + tname),
                    },
                })
    return {"candidates": found, "scan": scan, "unknowns": unknowns}


__all__ = ["FIX_WORDS", "select_candidate_commits", "judge_candidate",
           "discover_candidates", "_test_names", "_blob_id"]
