#!/usr/bin/env python3
"""V6 撤回态逐条自证驱动器（r267）。

对 147 份契约逐条撤掉被测实现的一个条件（只换 `if <cond>:` -> `if False:`/`if True:`，
保留 body 与缩进），验证目标契约精确转红（不崩溃、汇总行在、额外失败 ⊆ coupled、
跨组哨兵不误伤），再逐字节还原。全部变异在独立临时 worktree 中进行，主仓零写字节。

协议：D1 隔离 / D2 MANIFEST 幂等还原 / D3 基线闸 / D4 写后登记 sha /
      D5 运行期 sha 守卫 / D6 兼容两套输出 / D7 判红五条件 /
      D8 两哨兵 + 分区末全量补强 / D9 逐条 flush / D10 --static。

用法：
    python3 scripts/withdraw_check.py --static
    python3 scripts/withdraw_check.py --tags W001,W002
    python3 scripts/withdraw_check.py                # 4 分区独立 worktree 全量重放
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from withdraw_cases import CASES, DURATIONS, NON_WITHDRAWABLE, UNVERIFIED_REPLAY  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TRACEBACK = "Traceback (most recent call last)"
SENTINELS = ("contract_assert_wiring_test.py", "contract_check_test.py")
#: r294 B3-3：W126 撤回 aether/check.py 目录检查时 contract_check_test.py 同源转红，
#: 不能充当跨组哨兵；替换为基线全绿且在 W126 注入下全绿的 contract_caliber_test.py。
SENTINEL_OVERRIDES: Dict[str, Tuple[str, ...]] = {
    "W126": ("contract_assert_wiring_test.py", "contract_caliber_test.py"),
}


def sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def parse_contract_output(txt: str) -> Dict[str, Any]:
    """D6：兼容 `PASS `/`FAIL ` 与 `✅ `/`❌ ` 两套输出风格，汇总行不计入逐条。"""
    lines = [ln.strip() for ln in txt.splitlines()]
    fails = [ln for ln in lines if ln.startswith("FAIL ")
             or (ln.startswith("❌ ") and "项未通过" not in ln
                 and not re.match(r"^❌\s+[1-9]\d*\s*项失败\s*[:：]", ln))]
    passes = [ln for ln in lines if ln.startswith("PASS ")
              or (ln.startswith("✅ ") and "全部通过" not in ln)]
    fail_names = [ln[5:].strip() if ln.startswith("FAIL ") else ln[2:].strip()
                  for ln in fails]
    summary_fails: List[str] = []
    in_summary = False
    for ln in lines:
        if "项未通过" in ln or re.match(r"^结果[:：]\s*FAIL\s+[1-9]\d*", ln):
            in_summary = True
            continue
        if in_summary and ln.startswith("- "):
            summary_fails.append(ln[2:].strip())
    if summary_fails:
        fail_names = summary_fails
    #: r294 B3-1：以 10 条实测真实汇总句式扩展识别，仍要求显式失败汇总标记
    #: （不放宽为「无 ok_line 即视为有汇总」；FAILS= 必须非空、未通过必须带列表）。
    summary_rx = re.compile(
        r"(?:共\s*)?[1-9]\d*\s*(?:项|条)\s*(?:失败|未通过|未过)"
        r"|(?:契约失败|失败)\s*[1-9]\d*\s*(?:项|条)"
        r"|FAILED:|\d+/\d+\s+passed|\b\d+\s+FAILED\b"
        r"|\bpass\s*=\s*\d+\s+fail\s*=\s*\d+"
        r"|\bFAILS=(?!\[\])[^\s]"
        r"|有失败\s+[^\[\n]*[1-9]\d*\s*项"
        r"|未通过\s+\[\s*['\"]"
        r"|结果[:：]\s*FAIL\s+[1-9]\d*")
    return {
        "ok_line": "✅ 全部通过" in txt or "✅ 全过" in txt or "契约全部通过" in txt,
        "has_fail_summary": bool(summary_rx.search(txt)),
        "tracebacks": txt.count(TRACEBACK),
        "n_pass": len(passes),
        "n_fail": len(fail_names),
        "fail_names": fail_names,
    }


def check_anchor_unique(text: str, old_text: str) -> bool:
    """D10 / X2：前导换行锚定行首，原文恰好出现 1 次。"""
    return bool(old_text) and text.count(old_text) == 1


def judge_precise_red(out: Dict[str, Any], expect_kw: Sequence[str],
                      coupled: Sequence[str]) -> Tuple[bool, str]:
    """D7 / X3–X5：判红五条件；预期关键词双边小写；额外失败须在 coupled 白名单。"""
    if out["tracebacks"] > 0:
        return False, "崩溃冒充判红"
    if out["ok_line"]:
        return False, "汇总行报全部通过"
    if not out["has_fail_summary"]:
        return False, "汇总行缺失（验证无效）"
    if out["n_fail"] <= 0:
        return False, "未精确转红（无失败断言）"
    exp = {str(k).lower() for k in expect_kw}
    cp = {str(k).lower() for k in coupled}
    fnames = [str(f).lower() for f in out["fail_names"]]
    if not any(any(k in f for k in exp) for f in fnames):
        return False, "预期断言名未命中"
    extra = [f for f in fnames if not any(k in f for k in exp)
             and not any(k in f for k in cp)]
    if extra:
        return False, "跨组误伤：" + ",".join(extra[:5])
    return True, "精确转红"


def restore_allowed(cur_sha: Optional[str], mutated_sha: Optional[str]) -> bool:
    """D2 / X7：只还原当前内容 == 我当初写进去的变异，否则显式拒绝覆盖。"""
    if not mutated_sha:
        return cur_sha is None or cur_sha == mutated_sha
    return cur_sha == mutated_sha


def verify_static(root: Path = ROOT) -> Dict[str, Any]:
    """D10：秒级只校验锚点唯一、目标契约存在、tag 不重复、份数对称。"""
    bad: List[str] = []
    tags = [c[0] for c in CASES] + list(NON_WITHDRAWABLE)
    if len(tags) != len(set(tags)):
        bad.append("tag 重复")
    if len(CASES) + len(NON_WITHDRAWABLE) != 147:
        bad.append(f"总数 {len(CASES)}+{len(NON_WITHDRAWABLE)} != 147")
    uv = set(UNVERIFIED_REPLAY)
    if not uv.issubset({c[0] for c in CASES}):
        bad.append("UNVERIFIED_REPLAY 含非 CASES tag")
    if uv & set(NON_WITHDRAWABLE):
        bad.append("UNVERIFIED_REPLAY 与 NON_WITHDRAWABLE 重叠")
    replay_tags = {c[0] for c in CASES} - uv
    if len(replay_tags) != 114 or len(uv) != 0 or len(NON_WITHDRAWABLE) != 33:
        bad.append(f"四类分账失衡 {len(replay_tags)}/{len(uv)}/{len(NON_WITHDRAWABLE)}")
    cache: Dict[str, str] = {}
    for case in CASES:
        tag, rel, old, new, target, _kw, _cp = case
        if not (rel.startswith("aether/") or rel.startswith("scripts/")):
            bad.append(f"{tag} rel_path 越界 {rel}")
            continue
        if old == new or "if False:" not in new and "if True:" not in new:
            bad.append(f"{tag} new_text 非法")
            continue
        if not (root / "tests" / target).is_file():
            bad.append(f"{tag} 目标契约不存在 {target}")
        if rel not in cache:
            p = root / rel
            cache[rel] = p.read_text(encoding="utf-8") if p.is_file() else ""
        if not check_anchor_unique(cache[rel], old):
            bad.append(f"{tag} 锚点不唯一 {rel} {old.strip()[:60]}")
    return {"ok": not bad, "n_cases": len(CASES),
            "n_replay": len(replay_tags), "n_unverified_replay": len(uv),
            "n_non_withdrawable": len(NON_WITHDRAWABLE), "bad": bad}


def active_cases() -> List[tuple]:
    """仅重放通过独立严口径验证的精确撤回锚（D7 拒绝者入 UNVERIFIED_REPLAY 显式分账）。"""
    return [c for c in CASES if c[0] not in UNVERIFIED_REPLAY]


class Mutator:
    """D1/D2/D4：每分区独立备份 + MANIFEST 幂等还原 + 写后立刻登记 sha。"""

    def __init__(self, wt: Path, bak: Path):
        self.wt = wt.resolve()
        self.bak = bak
        self.manifest = bak / "MANIFEST.json"
        self.bak.mkdir(parents=True, exist_ok=True)
        self.restore_all()

    def restore_all(self) -> None:
        if not self.manifest.exists():
            return
        man = json.loads(self.manifest.read_text(encoding="utf-8"))
        problems = []
        for rel, rec in man.items():
            dst = self.wt / rel
            bfile = self.bak / rec["bak"]
            if not bfile.exists():
                problems.append(f"{rel}: 备份缺失")
                continue
            cur = sha12(dst) if dst.is_file() else None
            if rec.get("mutated") and not restore_allowed(cur, rec["mutated"]):
                problems.append(f"{rel}: 备份已过期 cur={cur} expect={rec['mutated']}")
                continue
            dst.write_bytes(bfile.read_bytes())
        if problems:
            print("RESTORE_PROBLEMS " + json.dumps(problems, ensure_ascii=False), flush=True)
        self.manifest.unlink()

    def apply(self, rel: str, old: str, new: str) -> Tuple[bool, str]:
        p = self.wt / rel
        if not p.is_file():
            return False, "实现文件不存在"
        text = p.read_text(encoding="utf-8")
        if not check_anchor_unique(text, old):
            return False, "锚点不唯一"
        name = rel.replace("/", "__") + ".bak"
        (self.bak / name).write_bytes(p.read_bytes())
        man = json.loads(self.manifest.read_text(encoding="utf-8")) if self.manifest.exists() else {}
        man[rel] = {"bak": name, "sha": sha12(p), "mutated": None}
        self.manifest.write_text(json.dumps(man, indent=2), encoding="utf-8")
        p.write_text(text.replace(old, new, 1), encoding="utf-8")
        man[rel]["mutated"] = sha12(p)
        self.manifest.write_text(json.dumps(man, indent=2), encoding="utf-8")
        return True, "written"

    def restore(self) -> bool:
        if not self.manifest.exists():
            return True
        man = json.loads(self.manifest.read_text(encoding="utf-8"))
        for rel, rec in man.items():
            p = self.wt / rel
            cur = sha12(p) if p.is_file() else None
            if rec.get("mutated") and not restore_allowed(cur, rec["mutated"]):
                return False
        self.restore_all()
        return all(sha12(self.wt / rel) == rec["sha"] for rel, rec in man.items())


def sentinels_for(target: str, tag: str = "") -> Tuple[str, ...]:
    """D8：哨兵排除目标契约自身；r294 支持逐 case 显式替代哨兵（不放宽判据）。"""
    pool = SENTINEL_OVERRIDES.get(tag, SENTINELS)
    return tuple(s for s in pool if s != target)


def run_one_contract(wt: Path, rel: str, timeout: int = 600) -> Tuple[int, Dict[str, Any]]:
    env = dict(os.environ)
    env["PYTHONPATH"] = ""
    p = subprocess.run([sys.executable, rel], cwd=str(wt), env=env,
                       capture_output=True, text=True, timeout=timeout)
    return p.returncode, parse_contract_output(p.stdout + p.stderr)


def replay_one(mut: Mutator, case: tuple, timeout: int = 600) -> Dict[str, Any]:
    tag, rel, old, new, target, expect_kw, coupled = case
    ok, why = mut.apply(rel, old, new)
    if not ok:
        return {"tag": tag, "precise_red": False, "reason": why}
    try:
        try:
            rc, out = run_one_contract(mut.wt, "tests/" + target, timeout)
        except subprocess.TimeoutExpired as exc:
            return {"tag": tag, "target": target, "precise_red": False,
                    "reason": "环境超时（非判据红）", "timeout": timeout,
                    "error": str(exc)[:160]}
        judge, reason = judge_precise_red(out, expect_kw, coupled)
        sentinels = {}
        if judge:
            for s in sentinels_for(target, tag):
                try:
                    s_rc, _ = run_one_contract(mut.wt, "tests/" + s, timeout)
                except subprocess.TimeoutExpired as exc:
                    return {"tag": tag, "target": target, "precise_red": False,
                            "reason": "哨兵环境超时（非判据红）", "sentinel": s,
                            "error": str(exc)[:160]}
                sentinels[s] = s_rc
            if any(v != 0 for v in sentinels.values()):
                judge, reason = False, "跨组哨兵误伤"
        return {"tag": tag, "target": target, "rc": rc, "precise_red": judge,
                "reason": reason, "sentinels": sentinels, "n_fail": out["n_fail"],
                "n_pass": out["n_pass"], "fail_names": out["fail_names"]}
    finally:
        if not mut.restore():
            raise RuntimeError(f"{tag} 还原失败：备份已过期，拒绝覆盖")


def full_check(wt: Path, timeout: int = 3600) -> Dict[str, Any]:
    """D8：分区末全量补强（`python3 -m aether.check --json` 顶层 counts + ok）。"""
    env = dict(os.environ)
    env["PYTHONPATH"] = ""
    p = subprocess.run([sys.executable, "-m", "aether.check", "--json"],
                       cwd=str(wt), env=env, capture_output=True, text=True,
                       timeout=timeout)
    try:
        d = json.loads(p.stdout)
        return {"rc": p.returncode, "ok": d.get("ok"), "counts": d.get("counts")}
    except Exception:
        return {"rc": p.returncode, "ok": False, "counts": None,
                "stderr": p.stderr[-300:]}


def baseline_from_manifest(wt: Path, manifest: Path, timeout: int) -> bool:
    """D3 快捷基线闸：绑定同 HEAD 权威全量读数 + 活体哨兵，避免重复 117 份基线执行。"""
    if not manifest.is_file():
        print(f"BASELINE_MANIFEST_MISSING {manifest}", flush=True)
        return False
    raw = manifest.read_bytes()
    d = json.loads(raw)
    if not (d.get("ok") is True and (d.get("counts") or {}).get("fail") == 0):
        print("BASELINE_MANIFEST_NOT_GREEN", flush=True)
        return False
    head = subprocess.run(["git", "-C", str(wt), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    status = subprocess.run(["git", "-C", str(wt), "status", "--porcelain"],
                            capture_output=True, text=True).stdout.splitlines()
    dirty = [ln for ln in status if ".aether" not in ln]
    if dirty:
        print("BASELINE_DIRTY " + str(dirty[:3]), flush=True)
        return False
    for s in SENTINELS:
        try:
            rc, _ = run_one_contract(wt, "tests/" + s, timeout)
        except subprocess.TimeoutExpired:
            print(f"BASELINE_SENTINEL_TIMEOUT {s}", flush=True)
            return False
        if rc != 0:
            print(f"BASELINE_SENTINEL_RED {s} rc={rc}", flush=True)
            return False
    print("BASELINE_MANIFEST_OK=" + json.dumps({
        "sha256": hashlib.sha256(raw).hexdigest()[:16], "head": head,
        "counts": d["counts"], "sentinels": list(SENTINELS)}, ensure_ascii=False), flush=True)
    return True


def replay_partition(wt: Path, bak: Path, cases: Sequence[tuple], timeout: int = 600,
                     reinforce: bool = True, baseline_manifest: Optional[Path] = None) -> int:
    """D3 基线闸 + D5 sha 守卫 + D8 分区末全量补强 + D9 逐条 flush。"""
    mut = Mutator(wt, bak)
    guard_files = ["aether/check.py", "tests/contract_assert_wiring_test.py"] + [
        "tests/" + c[4] for c in cases]
    guard_before = {f: sha12(wt / f) for f in guard_files if (wt / f).is_file()}
    if baseline_manifest is not None:
        if not baseline_from_manifest(wt, baseline_manifest, timeout):
            return 2
    else:
        targets = sorted({c[4] for c in cases} | set(SENTINELS))
        for t in targets:
            try:
                rc, _ = run_one_contract(wt, "tests/" + t, timeout)
            except subprocess.TimeoutExpired as exc:
                print(f"BASELINE_TIMEOUT {t} timeout={timeout} {str(exc)[:120]}", flush=True)
                return 3
            if rc != 0:
                print(f"BASELINE_NOT_GREEN {t} rc={rc}", flush=True)
                return 2
    n_red = 0
    for case in cases:
        res = replay_one(mut, case, timeout)
        n_red += int(res["precise_red"])
        print(json.dumps(res, ensure_ascii=False), flush=True)
    guard_after = {f: sha12(wt / f) for f in guard_files if (wt / f).is_file()}
    guard_ok = guard_before == guard_after
    fc = full_check(wt) if reinforce else {"rc": 0, "ok": True, "counts": "skipped_pilot"}
    print("FULL_REINFORCE=" + json.dumps(fc, ensure_ascii=False), flush=True)
    print(f"GUARD_OK={guard_ok} RED={n_red}/{len(cases)}", flush=True)
    return 0 if guard_ok and n_red == len(cases) and fc["ok"] is True else 1


def balanced_parts(cases: Sequence[tuple], n: int) -> List[List[tuple]]:
    parts: List[List[tuple]] = [[] for _ in range(n)]
    loads = [0.0] * n
    for c in sorted(cases, key=lambda x: -DURATIONS.get(x[0], 1.0)):
        k = min(range(n), key=lambda i: loads[i])
        parts[k].append(c)
        loads[k] += DURATIONS.get(c[0], 1.0)
    return parts


def orchestrate(n_parts: int, cases: Sequence[tuple], timeout: int,
                baseline_manifest: Optional[Path] = None) -> int:
    """D1：每分区独立临时 worktree，结束后 worktree remove --force。"""
    stamp = f"r267_{os.getpid()}"
    roots: List[Tuple[Path, Path]] = []
    try:
        for i in range(n_parts):
            wt = Path(tempfile.gettempdir()) / f"v6_withdraw_{stamp}_{i}"
            bak = Path(tempfile.gettempdir()) / f"v6_withdraw_bak_{stamp}_{i}"
            r = subprocess.run(["git", "-C", str(ROOT), "worktree", "add", "--detach",
                                str(wt), "HEAD"], capture_output=True, text=True)
            if r.returncode != 0:
                print("WORKTREE_ADD_FAIL " + r.stderr, flush=True)
                return 2
            roots.append((wt, bak))
        parts = balanced_parts(cases, n_parts)
        # D1 串行分区：MEMORY §1 全量期间仓库并发会触发 timeout=2 环境假失败
        rcs = []
        for i, (wt, bak) in enumerate(roots):
            cmd = [sys.executable, str(Path(__file__).resolve()), "--worktree", str(wt),
                   "--bak", str(bak), "--replay-tags", ",".join(c[0] for c in parts[i]),
                   "--timeout", str(timeout)]
            if baseline_manifest is not None:
                cmd += ["--baseline-manifest", str(baseline_manifest)]
            rcs.append(subprocess.run(cmd, cwd=str(ROOT)).returncode)
        return max(rcs)
    finally:
        for wt, _ in roots:
            subprocess.run(["git", "-C", str(ROOT), "worktree", "remove", "--force",
                            str(wt)], capture_output=True, text=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--static", action="store_true")
    ap.add_argument("--tags", help="仅重放指定 tag 逗号分隔")
    ap.add_argument("--worktree", help="分区 worktree 路径（内部使用）")
    ap.add_argument("--bak", help="分区备份目录（内部使用）")
    ap.add_argument("--replay-tags", help="分区 tag 列表（内部使用）")
    ap.add_argument("--partitions", type=int, default=1)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--no-full-reinforce", action="store_true")
    ap.add_argument("--baseline-manifest", help="同 HEAD 权威全量读数 JSON，绑定 D3 基线闸")
    a = ap.parse_args()

    if a.static:
        res = verify_static()
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1
    cases = active_cases()
    if a.tags or a.replay_tags:
        want = set((a.tags or a.replay_tags).split(","))
        bad_uv = want & set(UNVERIFIED_REPLAY)
        if bad_uv:
            print("TAG_UNVERIFIED_REPLAY " + ",".join(sorted(bad_uv)), flush=True)
            return 2
        cases = [c for c in cases if c[0] in want]
        if not cases:
            print("TAG_EMPTY_OR_NON_REPLAY " + ",".join(sorted(want)), flush=True)
            return 2
    if a.worktree and a.bak:
        return replay_partition(Path(a.worktree), Path(a.bak), cases, a.timeout,
                                reinforce=not a.no_full_reinforce,
                                baseline_manifest=Path(a.baseline_manifest) if a.baseline_manifest else None)
    return orchestrate(a.partitions, cases, a.timeout,
                       baseline_manifest=Path(a.baseline_manifest) if a.baseline_manifest else None)


if __name__ == "__main__":
    sys.exit(main())
