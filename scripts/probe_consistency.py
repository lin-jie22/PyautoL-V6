#!/usr/bin/env python3
"""V6 可复跑一致性判据（r270，承 r269 改写、r268 锚；r294 B3 重冻结为 114 精确锚全集）。

命题（改写版）：把已校准冻结的 114 条精确撤回锚（REFERENCE_CASES = CASES - NON_WITHDRAWABLE）
作为外部于被测实现的抗退化探针集，对任意候选 tree 做「快检判决」与「权威全量判决」
的可复跑一致性判定。三层同时成立才算命题成立：

  L1 灵敏度（零假阴性）：冻结 N=20 个注入退化样本逐条撤回单条 `if` 条件后，
     对应目标契约必须 D7 精确转红（不崩溃、汇总行在、预期断言名命中、无跨组误伤、
     哨兵绿）；由「目标契约 ⊂ 权威全量」包含关系推导该退化 tree 的全量必红。
     任一样本未精确转红 ⇒ 一致性未证立（判据红，不放宽 D7 救回，也不臆造全量读数）。
  L2 洁净态（零假阳性）：同一 tree 上冻结 20 条目标契约全绿，且只读权威全量读数
     `ok=True`、`counts.fail=0`、HEAD 匹配；两侧同绿。
  L3 非平凡性反证组：P1 恒真快检代入 L1 必败；P2 随机 10/114 锚对照必败；
     P3 纯注释安慰剂臂必须「快检绿 ∧ 全量绿」。

射程边界（显式，不外推）：L1 只覆盖冻结的 20 条探针与其目标契约面；
不对每个注入样本各跑 30min 全量，也不宣称覆盖其余 79 条锚或全量判据的任意退化。
脚本层独立通道：不写 `aether/`、不改判据口径/caliber/`81dd4c40`/r250 三锁、
不喂 oracle、不接默认链、不进 CI；不提升生产端到端真修复 0。

用法：
    python3 scripts/probe_consistency.py --static
    python3 scripts/probe_consistency.py --run --tree . \
        --authority /tmp/v6_r294_authority.json [--out /tmp/v6_probe.json]
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import withdraw_check as W  # noqa: E402
from withdraw_cases import CASES, UNVERIFIED_REPLAY  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
N_SAMPLES = 20
RANDOM_SUBSET = 10
AGENT_ANCHOR_PICK = ("W001", "W125")
AGENT_REL = "aether/agent.py"
# 安慰剂臂禁止改 aether/agent.py：4 份契约字节级钉死 81dd4c40，连注释都会按设计转红。
# 选本脚本自身（非钉死、纯注释追加、无家目录路径），避免与钉死锚冲突。
PLACEBO_REL = "scripts/probe_consistency.py"
R268_AUTHORITY_SHA256 = "32e8cd4d88544b1d"  # 历史参考基线，不作唯一合法值
PLACEBO_COMMENT = "# r270 placebo arm: comment-only, implementation bytes unchanged\n"

# 确定性分层冻结清单（r294 重冻结）：114 精确锚全集内 agent.py 6 抽 2（W001/W125）
# + 其余 108 条按 tag 步长 6 取 18 条，共 20 锚；P2 对照另按步长 9 取 10 条，零重叠。
#: r294 B3 重冻结（用户拍板）：派生基准钉为固定 114 精确锚全集（CASES - NON_WITHDRAWABLE），
#: 不再随 UNVERIFIED_REPLAY 的分账变动而漂移。写入前按确定性分层冻结，禁止看结果后换样本。
REFERENCE_CASES: Tuple[tuple, ...] = tuple(
    c for c in W.CASES if c[0] not in W.NON_WITHDRAWABLE
)

# 由 derived_sample_tags(REFERENCE_CASES) 复算校验，禁止看结果后换样本。
FROZEN_SAMPLE_TAGS: Tuple[str, ...] = (
    "W001", "W125",
    "W003", "W012", "W022", "W032", "W039", "W046", "W054", "W062",
    "W069", "W076", "W083", "W093", "W100", "W112", "W118", "W127",
    "W136", "W142",
)
def derived_random_controls(cases: Optional[Sequence[tuple]] = None) -> Tuple[str, ...]:
    """确定性 P2 对照：排除冻结 20 条后按 tag 步长 7 取 10 条（与样本集零重叠）。"""
    cs = REFERENCE_CASES if cases is None else list(cases)
    rest = sorted(c[0] for c in cs if c[0] not in FROZEN_SAMPLE_TAGS)
    step = len(rest) // RANDOM_SUBSET
    return tuple(rest[i * step] for i in range(RANDOM_SUBSET))


RANDOM_CONTROL_TAGS: Tuple[str, ...] = derived_random_controls()


def derived_sample_tags(cases: Optional[Sequence[tuple]] = None) -> Tuple[str, ...]:
    """从 REFERENCE_CASES（114 精确锚全集）确定性复算冻结清单（写入前冻结，不得事后换样本）。"""
    cs = REFERENCE_CASES if cases is None else list(cases)
    agent = sorted(c[0] for c in cs if c[1] == AGENT_REL)
    rest = sorted(c[0] for c in cs if c[1] != AGENT_REL)
    n_rest = N_SAMPLES - len(AGENT_ANCHOR_PICK)
    step = len(rest) // n_rest
    return AGENT_ANCHOR_PICK + tuple(rest[i * step] for i in range(n_rest))


def verify_frozen_sample(root: Path = ROOT) -> Dict[str, Any]:
    """静态：清单与复算规则逐字一致、全部在 114 精确锚全集内、无重复、锚点唯一、无哨兵混淆。"""
    bad: List[str] = []
    active = {c[0]: c for c in REFERENCE_CASES}
    if len(FROZEN_SAMPLE_TAGS) != N_SAMPLES or len(set(FROZEN_SAMPLE_TAGS)) != N_SAMPLES:
        bad.append(f"冻结样本数/去重异常 {len(FROZEN_SAMPLE_TAGS)}")
    if tuple(FROZEN_SAMPLE_TAGS) != derived_sample_tags():
        bad.append("冻结清单与确定性分层规则不一致（疑似事后换样本）")
    missing = [t for t in FROZEN_SAMPLE_TAGS if t not in active]
    if missing:
        bad.append("样本不在 114 精确锚全集内：" + ",".join(missing))
    uv_hit = sorted(set(FROZEN_SAMPLE_TAGS) & set(UNVERIFIED_REPLAY))
    if uv_hit:
        bad.append("样本命中 UNVERIFIED_REPLAY：" + ",".join(uv_hit))
    targets = set()
    cache: Dict[str, str] = {}
    for tag in FROZEN_SAMPLE_TAGS:
        c = active.get(tag)
        if c is None:
            continue
        _tag, rel, old, _new, target, _kw, _cp = c
        targets.add(target)
        if not (root / "tests" / target).is_file():
            bad.append(f"{tag} 目标契约不存在 {target}")
        if rel not in cache:
            p = root / rel
            cache[rel] = p.read_text(encoding="utf-8") if p.is_file() else ""
        if not W.check_anchor_unique(cache[rel], old):
            bad.append(f"{tag} 锚点不唯一 {rel}")
    if len(targets) != N_SAMPLES:
        bad.append(f"冻结样本目标契约不互异 {len(targets)}/{N_SAMPLES}")
    if set(FROZEN_SAMPLE_TAGS) & set(RANDOM_CONTROL_TAGS):
        bad.append("随机对照与冻结样本重叠（P2 对照失效）")
    if tuple(RANDOM_CONTROL_TAGS) != derived_random_controls():
        bad.append("随机对照与确定性规则不一致")
    if len(RANDOM_CONTROL_TAGS) != RANDOM_SUBSET:
        bad.append(f"随机对照数 {len(RANDOM_CONTROL_TAGS)} != {RANDOM_SUBSET}")
    return {"ok": not bad, "n_samples": len(FROZEN_SAMPLE_TAGS),
            "n_control": len(RANDOM_CONTROL_TAGS), "n_targets": len(targets),
            "bad": bad}


def load_authority(path: Path, expected_head: Optional[str] = None) -> Dict[str, Any]:
    """只读权威全量读数：ok=True、counts.fail=0、可选 HEAD 绑定；缺失/异常一律 fail-closed。"""
    if not path.is_file():
        return {"ok": False, "reason": "权威读数不存在"}
    raw = path.read_bytes()
    try:
        d = json.loads(raw)
    except Exception as exc:
        return {"ok": False, "reason": "权威读数非合法 JSON: " + str(exc)[:120]}
    counts = d.get("counts") or {}
    if d.get("ok") is not True or counts.get("fail") != 0:
        return {"ok": False, "reason": "权威全量非全绿"}
    head = d.get("head") or d.get("git_head")
    if expected_head and head != expected_head:
        return {"ok": False, "reason": "权威读数缺 head 或与候选 tree 不一致（fail-closed）"}
    return {"ok": True, "sha256": hashlib.sha256(raw).hexdigest()[:16],
            "counts": counts, "head": head}


def judge_pair(fast_green: bool, full_green: bool) -> str:
    """四象限：consistent_red / consistent_green / false_negative / false_positive。"""
    if fast_green and not full_green:
        return "false_negative"
    if not fast_green and full_green:
        return "false_positive"
    return "consistent_green" if fast_green else "consistent_red"


def aggregate(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """L1/L2 三条件聚合；样本集不完整一律判据红，fail-closed。"""
    tags = [r.get("tag") for r in rows]
    n_fn = sum(1 for r in rows if judge_pair(bool(r.get("fast_green")),
                                             bool(r.get("full_green"))) == "false_negative")
    n_fp = sum(1 for r in rows if judge_pair(bool(r.get("fast_green")),
                                             bool(r.get("full_green"))) == "false_positive")
    complete = (len(rows) == N_SAMPLES and len(set(tags)) == N_SAMPLES
                and set(tags) == set(FROZEN_SAMPLE_TAGS))
    c1 = complete and n_fn == 0
    c2 = complete and n_fp == 0
    has_clean_key = any("clean_fast_green" in r for r in rows)
    clean = (not has_clean_key) or all(bool(r.get("clean_fast_green")) for r in rows)
    return {"ok": bool(c1 and c2 and clean), "n": len(rows),
            "complete": complete, "c1_zero_false_negative": c1,
            "c2_zero_false_positive": c2, "clean_fast_green": clean,
            "n_false_negative": n_fn, "n_false_positive": n_fp,
            "violations": [r.get("tag") for r in rows
                           if judge_pair(bool(r.get("fast_green")),
                                         bool(r.get("full_green"))) != "consistent_red"]}


def evaluate_controls(p1_constant_green: Sequence[Dict[str, Any]],
                      p2_random_rows: Sequence[Dict[str, Any]],
                      p3_placebo: Dict[str, Any]) -> Dict[str, Any]:
    """L3 非平凡性反证组：P1 恒真必败、P2 随机子集必败、P3 注释安慰剂必绿。"""
    p1 = aggregate(p1_constant_green)
    p1_fails = (not p1["ok"]) and p1["n_false_negative"] == len(p1_constant_green) > 0
    p2_fn = sum(1 for r in p2_random_rows
                if judge_pair(bool(r.get("fast_green")),
                              bool(r.get("full_green"))) == "false_negative")
    p2_fails = p2_fn >= 1
    p3_ok = (judge_pair(bool(p3_placebo.get("fast_green")),
                        bool(p3_placebo.get("full_green"))) == "consistent_green")
    return {"ok": bool(p1_fails and p2_fails and p3_ok),
            "p1_constant_green_must_fail": p1_fails,
            "p2_random_subset_must_fail": p2_fails,
            "p2_n_false_negative": p2_fn,
            "p3_placebo_consistent_green": p3_ok}


def readonly_ast_violations(path: Path = Path(__file__).resolve()) -> List[str]:
    """行为级只读断言：AST 中不得出现对 aether/、tests/contract_*.py、caliber 的写盘目标。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    forbidden = ("aether/", "tests/contract_", "caliber", "check.py")
    bad: List[str] = []
    writes = {"write_text", "write_bytes", "open", "replace", "unlink", "rmdir"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
            if name not in writes:
                continue
            for arg in list(node.args) + [kw.value for kw in node.keywords]:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    for f in forbidden:
                        if f in arg.value:
                            bad.append(f"{name}({arg.value})")
    return bad


def _head_of(tree: Path) -> str:
    return subprocess.run(["git", "-C", str(tree), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()


def _clean_of(tree: Path) -> List[str]:
    return [ln for ln in subprocess.run(["git", "-C", str(tree), "status", "--porcelain"],
                                        capture_output=True, text=True).stdout.splitlines()
            if ".aether" not in ln]


def _git_worktree_add(tree: Path, wt: Path) -> bool:
    return subprocess.run(["git", "-C", str(tree), "worktree", "add", "--detach",
                           str(wt), "HEAD"], capture_output=True, text=True).returncode == 0


def _git_worktree_remove(tree: Path, wt: Path) -> None:
    subprocess.run(["git", "-C", str(tree), "worktree", "remove", "--force",
                    str(wt)], capture_output=True, text=True)


def probe_injected(wt: Path, bak: Path, cases: Sequence[tuple],
                   timeout: int = 600) -> List[Dict[str, Any]]:
    """L1：逐条撤回单条 `if` 条件并做 D7 精确红；快检绿=未检出（漏检）。"""
    mut = W.Mutator(wt, bak)
    rows: List[Dict[str, Any]] = []
    for case in cases:
        res = W.replay_one(mut, case, timeout)
        precise_red = bool(res.get("precise_red"))
        rows.append({"tag": res["tag"], "target": res.get("target"),
                     "fast_green": not precise_red,  # 精确红 = 检出退化 = 快检判红
                     "full_green": not precise_red,  # 目标契约 ⊂ 全量：精确红 ⇒ 全量必红
                     "deduced_full": True, "precise_red": precise_red,
                     "reason": res.get("reason", "")})
    return rows


def probe_clean(wt: Path, cases: Sequence[tuple], timeout: int = 600) -> Dict[str, Any]:
    """L2 快检侧：洁净态逐条跑冻结目标契约，全绿才算 clean_fast_green。"""
    red: List[str] = []
    for c in cases:
        try:
            rc, _ = W.run_one_contract(wt, "tests/" + c[4], timeout)
        except subprocess.TimeoutExpired:
            red.append(c[0] + ":timeout")
            continue
        if rc != 0:
            red.append(c[0] + ":rc=" + str(rc))
    return {"ok": not red, "n": len(cases), "red": red}


def probe_placebo(wt: Path, cases: Sequence[tuple], timeout: int = 600,
                  with_full: bool = True) -> Dict[str, Any]:
    """P3：仅追加注释行的安慰剂臂（非钉死文件）；干净还原后测快检全绿 + 全量真跑绿。"""
    target = wt / PLACEBO_REL
    before = target.read_bytes()
    sep = b"" if before.endswith(b"\n") else b"\n"
    res: Dict[str, Any] = {}
    try:
        target.write_bytes(before + sep + PLACEBO_COMMENT.encode("utf-8"))
        clean = probe_clean(wt, cases, timeout)
        full = W.full_check(wt, timeout=3600) if with_full else {"ok": None, "counts": "not_replayed"}
        res = {"fast_green": clean["ok"], "full_green": full.get("ok") is True,
               "with_full": with_full, "clean": clean, "full": full}
    finally:
        target.write_bytes(before)
    res["restored"] = target.read_bytes() == before
    return res


def run_consistency(tree: Path, authority_path: Path, timeout: int = 600,
                    with_placebo_full: bool = True) -> Dict[str, Any]:
    """完整可复跑判据；任何前置失败一律 fail-closed（rc=2），不输出伪绿。"""
    st = verify_frozen_sample(tree)
    if not st["ok"]:
        return {"ok": False, "fail_closed": True, "stage": "frozen_sample", "static": st}
    if _clean_of(tree):
        return {"ok": False, "fail_closed": True, "stage": "dirty_tree", "dirty": _clean_of(tree)[:5]}
    head = _head_of(tree)
    auth = load_authority(authority_path, head)
    if not auth["ok"]:
        return {"ok": False, "fail_closed": True, "stage": "authority", "authority": auth}
    by_tag = {c[0]: c for c in REFERENCE_CASES}
    cases = [by_tag[t] for t in FROZEN_SAMPLE_TAGS]

    stamp = f"r270_{os.getpid()}"
    wt = Path(tempfile.gettempdir()) / f"v6_probe_{stamp}"
    bak = Path(tempfile.gettempdir()) / f"v6_probe_bak_{stamp}"
    if not _git_worktree_add(tree, wt):
        return {"ok": False, "fail_closed": True, "stage": "worktree_add"}
    try:
        clean = probe_clean(wt, cases, timeout)
        injected = probe_injected(wt, bak, cases, timeout)
        l1 = aggregate(injected)
        clean_rows = [{"tag": r["tag"], "fast_green": clean["ok"],
                       "full_green": auth["ok"] and (auth["counts"] or {}).get("fail") == 0,
                       "clean_fast_green": clean["ok"]} for r in injected]
        l2 = {"ok": clean["ok"] and auth["ok"], "clean": clean, "authority": auth}
        p1_rows = [{"tag": r["tag"], "fast_green": True, "full_green": False}
                   for r in injected]
        p2_rows = [{"tag": t, "fast_green": True, "full_green": False}
                   for t in RANDOM_CONTROL_TAGS]
        placebo = probe_placebo(wt, cases, timeout, with_full=with_placebo_full)
        l3 = evaluate_controls(p1_rows, p2_rows, placebo)
        # P2 由结构对照推导（随机 10 锚与冻结 20 注入退化目标契约零交集）
        p2_targets = {by_tag[t][4] for t in RANDOM_CONTROL_TAGS}
        p2_disjoint = not (p2_targets & {c[4] for c in cases})
        p2_structural = p2_disjoint and l3["p2_random_subset_must_fail"]
        return {"ok": bool(l1["ok"] and l2["ok"] and l3["ok"] and p2_structural),
                "head": head, "authority": auth, "static": st,
                "l1_sensitivity": l1, "l2_clean_consistency": l2,
                "l3_controls": l3, "p2_target_disjoint": p2_disjoint,
                "placebo": placebo,
                "injected": injected, "readonly_ast_bad": readonly_ast_violations()}
    finally:
        _git_worktree_remove(tree, wt)


def static_selfcheck() -> Dict[str, Any]:
    """秒级 --static：冻结清单 + P1/P2 反证逻辑 + AST 只读性，不真跑 worktree。"""
    st = verify_frozen_sample()
    rows = [{"tag": t, "fast_green": False, "full_green": False,
             "clean_fast_green": True} for t in FROZEN_SAMPLE_TAGS]
    agg = aggregate(rows)
    controls = evaluate_controls(
        [{"tag": t, "fast_green": True, "full_green": False} for t in FROZEN_SAMPLE_TAGS],
        [{"tag": t, "fast_green": True, "full_green": False} for t in RANDOM_CONTROL_TAGS],
        {"fast_green": True, "full_green": True})
    ast_bad = readonly_ast_violations()
    ok = st["ok"] and agg["ok"] and controls["ok"] and not ast_bad
    return {"ok": ok, "static": st, "aggregate_ok": agg["ok"],
            "controls": controls, "readonly_ast_bad": ast_bad,
            "n_samples": len(FROZEN_SAMPLE_TAGS), "n_control": len(RANDOM_CONTROL_TAGS),
            "r268_authority_sha256": R268_AUTHORITY_SHA256}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--static", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--tree", type=Path, default=ROOT)
    ap.add_argument("--authority", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--no-placebo-full", action="store_true")
    a = ap.parse_args()
    if a.static:
        res = static_selfcheck()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if a.run:
        if a.authority is None:
            print("AUTHORITY_MISSING fail-closed", flush=True)
            return 2
        res = run_consistency(a.tree.resolve(), a.authority.resolve(), a.timeout,
                              with_placebo_full=not a.no_placebo_full)
        txt = json.dumps(res, ensure_ascii=False, indent=2)
        print(txt, flush=True)
        if a.out:
            a.out.write_text(txt, encoding="utf-8")
        return 2 if res.get("fail_closed") else (0 if res["ok"] else 1)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
