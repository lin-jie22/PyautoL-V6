#!/usr/bin/env python3
"""r242（用户拍板「实施 r242」）：面向真实 unittest/pytest 的**独立判据通道**。

⛔ 定位（承 r241 三仓 24/28 原料充足；逐字方案见 V6-r242-…md）：
  - 这是**脚本层独立取证工具**，对称 r230 emit_candidate_patch / r233
    verify_candidate_patch；不接 evolve 默认链、不自动发现 bug、不自动搜补丁、
    不宣称修好真实 bug、不报生产端到端收益（真修复仍 0）。
  - 复用的判据语义是「fail→pass 双版对拍」：bug 版（fix commit 第一 parent）FAIL
    且 fix 版（fix commit）PASS 才判 fail_to_pass。尺子是**外部真实 pytest 的
    退出码/计数**（权威测试框架，非被测源码 ⇒ 契约①「标准不可被被测者改写」）。
  - ⛔ 不复用 `_independent_behavior`（那是合成 call/expect 题判据，形态不同），
    不放宽 `spec_extract` 形态门（r237 设计边界，碰即 no-go）。
  - ⛔ verdict 的 `origin` 恒 "real_test_pair"，**无任何参数可升 real_auto_fix /
    v6_repaired**；`claim` 只声明「真实测试 fail→pass 判据验证」，不声明「V6 修好」。
  - ⛔ 归属（契约①/⑤）：每条 item 绑双版源码 sha256（bug_src_sha256 /
    fix_src_sha256），不是任务文本 sha（幽灵对象）。
  - ⛔ 判据从严、归位从宽（契约③）：f2p 必须 bug 失败且 fix rc=0；subdir / 依赖 /
    src-layout 等环境错配走探测式容错，落 collect_error / source_unavailable 并留
    remaining_unknowns，绝不静默吞、绝不返回「通过」。

判据核心 `_classify_pair` 是**纯函数**（只吃两版 run 摘要 dict，不碰 pytest），
供契约用合成 fixture 测「判据真能转红」（反证组），从而 CI 无需 pytest/hypothesis。

用法：
    python3 scripts/verify_real_test_pair.py --repo <真仓> --subdir <包目录> \
        [--limit N] [--runner <pytest 可执行>] [--out <verdict.json>]
    python3 scripts/verify_real_test_pair.py        # 默认：内置三仓口径 smoke（只证工具链通）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

#: ⛔ 来源恒 real_test_pair，无参数可改 real_auto_fix（闭环契约② / r242 C 组）。
ORIGIN = "real_test_pair"
CLAIM = "真实测试 fail→pass 判据验证；非 V6 自动修复；不报生产端到端收益"

#: 内置三仓口径（smoke 只证工具链通，不报收益）。
BUILTIN_REPOS = (
    {"name": "boltons", "subdir": "boltons/"},
    {"name": "attrs", "subdir": "src/attr/"},
    {"name": "more-itertools", "subdir": "more_itertools/"},
)
REPO_ROOT = Path("/tmp/realrepo")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _git(repo: Path, *args: str) -> Tuple[int, str]:
    p = subprocess.run(["git", "-C", str(repo), *args],
                       capture_output=True, text=True)
    return p.returncode, p.stdout


def _export_tree(repo: Path, commit: str, dest: Path) -> bool:
    """git archive <commit> 解到 dest。失败返回 False（fail-closed，不造假证据）。"""
    p = subprocess.run(["git", "-C", str(repo), "archive", commit],
                       capture_output=True)
    if p.returncode != 0:
        return False
    dest.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(fileobj=__import__("io").BytesIO(p.stdout), mode="r:") as tf:
            tf.extractall(str(dest))
    except Exception:                                            # noqa: BLE001
        return False
    return True


def _parse_pytest(out: str, rc: int) -> Dict[str, Any]:
    """从 pytest 输出提取权威计数（外部 runner 退出码/计数为尺子）。"""
    m = re.search(r"(\d+) failed", out)
    e = re.search(r"(\d+) error", out)
    ps = re.search(r"(\d+) passed", out)
    return {
        "rc": rc,
        "n_pass": int(ps.group(1)) if ps else 0,
        "n_fail": int(m.group(1)) if m else 0,
        "n_error": int(e.group(1)) if e else 0,
        "collect_err": ("ERROR collecting" in out or "ModuleNotFoundError" in out
                        or "ImportError" in out or "No module named" in out),
    }


def _run_pytest(runner: str, tree: Path, test_rel: str, *,
                env_extra: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """用外部 pytest runner 跑一份测试；返回权威计数。"""
    import shlex
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin", "PYTHONPATH": "",
           "HOME": "/tmp", "LANG": "en_US.UTF-8"}
    if env_extra:
        env.update(env_extra)
    cmd = shlex.split(runner) + [test_rel, "-q"]
    try:
        p = subprocess.run(cmd, cwd=str(tree), capture_output=True, text=True,
                           env=env, timeout=180)
    except Exception as exc:                                     # noqa: BLE001
        return {"rc": -1, "n_pass": 0, "n_fail": 0, "n_error": 0,
                "collect_err": True, "spawn_error": type(exc).__name__}
    return _parse_pytest(p.stdout + p.stderr, p.returncode)


def _classify_pair(bug: Dict[str, Any], fix: Dict[str, Any], *,
                   bug_src_ok: bool = True, fix_src_ok: bool = True) -> Tuple[str, str]:
    """⛔ 纯函数判据：给定双版 run 摘要，裁定 verdict + reason。

    判据从严：f2p 必须 bug 失败（rc≠0 或 fail>0 或 error>0）且 fix rc=0 且 fix 有通过
    且两版都无 collect_err。
    归位从宽：源码缺失 / collect_err / runner 不可用 ⇒ 明确归类，不静默吞、不假绿。
    合成 fixture 可直接测本函数（契约反证组），无需真 pytest。
    """
    if not bug_src_ok:
        return "source_unavailable", "bug_source_missing"
    if not fix_src_ok:
        return "source_unavailable", "fix_source_missing"
    if bug.get("spawn_error") or fix.get("spawn_error"):
        return "collect_error", "runner_spawn_error:" + str(
            bug.get("spawn_error") or fix.get("spawn_error"))
    if bug.get("collect_err") or fix.get("collect_err"):
        return "collect_error", "collect_error_in_bug_or_fix"
    bug_failed = (bug.get("rc", 0) != 0 or bug.get("n_fail", 0) > 0
                  or bug.get("n_error", 0) > 0)
    fix_passed = (fix.get("rc", 0) == 0 and fix.get("n_pass", 0) > 0)
    if bug_failed and fix_passed:
        return "fail_to_pass", "bug_fail_and_fix_pass"
    if not bug_failed and fix_passed:
        return "not_f2p", "bug_also_pass_test_widened_or_unrelated"
    if bug_failed and not fix_passed:
        return "not_f2p", "fix_also_fail"
    return "not_f2p", "no_pass_signal_in_either_version"


def _env_extra_for(subdir: str, tree: Path) -> Dict[str, str]:
    """各仓量具坑前置排除（实测口径，归位从宽）：attrs src-layout 需 PYTHONPATH。"""
    extra: Dict[str, str] = {}
    if subdir.startswith("src/"):
        extra["PYTHONPATH"] = str(tree / "src")
    return extra


def verify_repo(repo: Path, subdir: str, limit: int, runner: str) -> Dict[str, Any]:
    """对单个真仓逐候选做 bug/fix 双版对拍，落 verdict。"""
    rc_ok, head = _git(repo, "rev-parse", "HEAD")
    repo_head = head.strip() if rc_ok == 0 else ""
    sys.path.insert(0, str(_ROOT))
    from aether.defect_discovery import select_candidate_commits  # noqa: E402
    cands = select_candidate_commits(repo, subdir=subdir, limit=limit)
    items: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="v6_r242_") as td:
        work = Path(td)
        for i, c in enumerate(cands):
            full = c["full_sha"]
            rc_p, parent_out = _git(repo, "rev-parse", full + "^1")
            parent = parent_out.strip() if rc_p == 0 else ""
            short = full[:10]
            item: Dict[str, Any] = {
                "sha": c.get("sha", short), "parent_sha": parent[:10],
                "src": c.get("src"), "test": (c.get("test_files") or [None])[0],
                "subdir": subdir, "subject": c.get("subject", "")[:80],
                "bug_src_sha256": None, "fix_src_sha256": None,
                "bug": {}, "fix": {}, "verdict": "source_unavailable",
                "reason": "", "remaining_unknowns": [],
            }
            if not parent:
                item["reason"] = "parent_unavailable"
                item["remaining_unknowns"].append("first_parent_missing")
                items.append(item)
                continue
            bug_tree = work / f"bug_{i}_{short}"
            fix_tree = work / f"fix_{i}_{short}"
            if not (_export_tree(repo, parent, bug_tree)
                    and _export_tree(repo, full, fix_tree)):
                item["reason"] = "git_archive_failed"
                item["remaining_unknowns"].append("tree_export_failed")
                items.append(item)
                continue
            tf = item["test"]
            bug_test = bug_tree / str(tf) if tf else None
            fix_test = fix_tree / str(tf) if tf else None
            if not (tf and fix_test and fix_test.is_file()):
                item["reason"] = "test_file_missing"
                item["remaining_unknowns"].append("test_file_missing")
                items.append(item)
                continue
            # 同一把尺子：fix 版测试覆盖 bug 版（bug 版源码 + fix 版测试）。
            bug_test.parent.mkdir(parents=True, exist_ok=True)
            bug_test.write_bytes(fix_test.read_bytes())
            bug_src = (bug_tree / str(c["src"])).read_bytes()
            fix_src = fix_test.read_bytes()  # 占位；下面用真实 src 覆盖
            fix_src_path = fix_tree / str(c["src"])
            if fix_src_path.is_file():
                fix_src = fix_src_path.read_bytes()
            item["bug_src_sha256"] = _sha256_text(bug_src.decode("utf-8", "replace"))
            item["fix_src_sha256"] = _sha256_text(fix_src.decode("utf-8", "replace"))
            # ⛔ 两版各自算 env（src-layout 的 PYTHONPATH 必须指向各自 tree 的 src）：
            # 共用一份会让 fix 版 import 到 bug 版源码 ⇒ fix 假红（r242 实测抓到）。
            extra_bug = _env_extra_for(subdir, bug_tree)
            extra_fix = _env_extra_for(subdir, fix_tree)
            bug_run = _run_pytest(runner, bug_tree, str(tf), env_extra=extra_bug)
            fix_run = _run_pytest(runner, fix_tree, str(tf), env_extra=extra_fix)
            item["bug"] = bug_run
            item["fix"] = fix_run
            verdict, reason = _classify_pair(bug_run, fix_run)
            item["verdict"] = verdict
            item["reason"] = reason
            if verdict in ("collect_error", "source_unavailable"):
                item["remaining_unknowns"].append(reason)
            items.append(item)
    n_f2p = sum(1 for i in items if i["verdict"] == "fail_to_pass")
    n_non = sum(1 for i in items if i["verdict"] == "not_f2p")
    n_err = sum(1 for i in items if i["verdict"] in ("collect_error", "source_unavailable"))
    return {
        "ok": True, "tool": "verify_real_test_pair",
        "origin": ORIGIN, "claim": CLAIM,
        "runner": runner, "repo": str(repo), "repo_head": repo_head,
        "n_candidates": len(items), "n_f2p": n_f2p,
        "n_non_f2p": n_non, "n_error": n_err,
        "items": items,
    }


def _smoke(runner: str) -> Dict[str, Any]:
    """默认：只检查三仓工具链是否可达（仓存在 + runner 可执行），不报任何收益。"""
    rows = []
    for r in BUILTIN_REPOS:
        present = (REPO_ROOT / r["name"]).is_dir()
        runner_ok = subprocess.run(["sh", "-c", "command -v " + runner.split()[0]],
                                   capture_output=True).returncode == 0
        rows.append({"repo": r["name"], "subdir": r["subdir"],
                     "repo_present": present, "runner_resolvable": runner_ok,
                     "verdict": "toolchain_ok" if (present and runner_ok) else "unavailable"})
    return {"ok": True, "tool": "verify_real_test_pair", "origin": ORIGIN,
            "claim": CLAIM, "mode": "smoke",
            "note": "仅证工具链可达；不跑候选、不报 f2p、不报生产收益",
            "rows": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="", help="真仓路径")
    ap.add_argument("--subdir", default="", help="包目录（subdir），如 boltons/")
    ap.add_argument("--limit", type=int, default=0, help="候选上限（0=产品默认 6）")
    ap.add_argument("--runner", default="python3 -m pytest",
                    help="外部 pytest runner（取证环境隔离用；不进产品判据）")
    ap.add_argument("--out", default="", help="verdict JSON 落盘路径（可选）")
    args = ap.parse_args()
    if args.repo:
        rep = verify_repo(Path(args.repo), args.subdir or "",
                          args.limit or 6, args.runner)
    else:
        rep = _smoke(args.runner)
    text = json.dumps(rep, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        _atomic_write_text(Path(args.out), text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
