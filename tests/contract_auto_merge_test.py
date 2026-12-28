#!/usr/bin/env python3
"""r283 · B 候选池自动合入 + origin 升级契约（promote-after-proof）。

只测行为与边界：真跑 r246 同源 `_classify_pair` + 外部 runner，验真失败自动
回滚，判据/caliber/`81dd4c40`/默认链/CI 零触碰。
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PY = sys.executable

from aether.b_review import (  # noqa: E402
    AUTO_MERGE_POLICY, B_ORIGIN, EQUIVALENCE_ORIGIN, MERGED_ORIGIN,
    MERGE_BOUNDARY, MERGE_ORIGIN, ReviewQueue, auto_review_packet,
    build_review_packet, merge_approved_packet, packet_id, sign_decision,
)

FAILS: list[str] = []


def ck(name: str, ok: bool) -> None:
    if not ok:
        FAILS.append(name)
        print(f"  ❌ {name}")
    else:
        print(f"  ✅ {name}")


def _expect(exc_type, fn) -> bool:
    try:
        fn()
    except exc_type:
        return True
    return False


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


BUG_SRC = b"def bucket(it):\n    return list(it)  # BUG\n"
CAND_OK = b"def bucket(it):\n    return sorted(list(it))  # FIXED\n"
CAND_BAD = b"def bucket(it):\n    return list(it) + [None]  # BROKEN\n"


def _fake_runner(path: Path, *, always_fail: bool = False) -> str:
    code = f"""#!{PY}
import pathlib, re, sys
args = sys.argv[1:]
test_rel = args[0] if args else "tests/test_more.py"
always_fail = {always_fail!r}
src = pathlib.Path.cwd() / "more_itertools" / "more.py"
text = src.read_text(encoding="utf-8") if src.is_file() else ""
ok = (not always_fail) and ("FIXED" in text)
if ok:
    print("1 passed in 0.01s")
    sys.exit(0)
print("1 failed in 0.01s")
print("FAILED tests/test_more.py::test_bucket")
sys.exit(1)
"""
    path.write_text(code, encoding="utf-8")
    os.chmod(path, 0o755)
    return f"{PY} {path}"


def _setup(tmp: Path, *, cand: bytes = CAND_OK, always_fail: bool = False):
    repo = tmp / "realrepo"
    (repo / "more_itertools").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / ".git").mkdir()
    (repo / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (repo / ".git" / "config").write_text("[core]\n", encoding="utf-8")
    src = repo / "more_itertools" / "more.py"
    src.write_bytes(BUG_SRC)
    (repo / "tests" / "test_more.py").write_text("def test_bucket(): pass\n",
                                                 encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True,
                   env={"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": "/tmp"})
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True,
                   env={"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": "/tmp"})
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t",
                    "commit", "-q", "-m", "bug"], cwd=str(repo), check=True,
                   env={"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": "/tmp"})
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo),
                         capture_output=True, text=True, check=True).stdout.strip()[:7]
    pdir = tmp / "patches"
    pdir.mkdir()
    (pdir / "BUG_SRC.py").write_bytes(BUG_SRC)
    (pdir / "HUMAN_FIX.py").write_bytes(CAND_OK)
    (pdir / "r01_L40_s0_round0.py").write_bytes(cand)
    runner = _fake_runner(tmp / "fake_pytest.py", always_fail=always_fail)
    rec = {
        "tool": "aether.b_candidate", "origin": B_ORIGIN,
        "sample": {"repo": str(repo), "sha": sha, "src": "more_itertools/more.py",
                   "test": "tests/test_more.py"},
        "judge": {"ruler": "r246 _classify_pair + 外部 pytest 真仓测试",
                  "runner": runner, "ruler_ok": True,
                  "oracle_fed_to_generator": False},
        "ranking": [{"rank": 1, "location": "L40", "sample": 0, "round": 0,
                     "verdict": "fail_to_pass"}],
        "summary": {"coverage": 1.0, "n_f2p": 1},
        "refine": {"rounds": 0, "top_k": 2, "feedback_is_verdict": False},
        "provider": {"kind": "http_thinking", "model": "glm-4.5-flash",
                     "base_url": "https://open.bigmodel.cn/api/paas/v4"},
        "patches": {"dir": str(pdir), "bug": "BUG_SRC.py", "ref": "HUMAN_FIX.py",
                    "files": [{"file": "r01_L40_s0_round0.py", "rank": 1,
                               "location": "L40", "sample": 0, "round": 0,
                               "verdict": "fail_to_pass"}]},
    }
    packet = build_review_packet(rec)
    eq = {"origin": EQUIVALENCE_ORIGIN, "verdict_is_judgment": False,
          "ref_run": {"rc": 0, "n_pass": 1, "n_fail": 0, "n_error": 0,
                      "collect_err": False},
          "results": [{"file": "r01_L40_s0_round0.py",
                       "behavioral_match": True, "extra_failures": 0,
                       "collect_error": False}],
          "suspects": []}
    decision = auto_review_packet(packet, equivalence=eq)
    return {"repo": repo, "src": src, "pdir": pdir, "sha": sha,
            "packet": packet, "eq": eq, "decision": decision,
            "backup": tmp / "backups"}


print("=" * 66)
print("=== A 真跑验真通过后自动合入 + 升 origin ===")
s = _setup(Path(tempfile.mkdtemp(prefix="v6_r283_ok_")))
p, d, eq, bdir = s["packet"], s["decision"], s["eq"], s["backup"]
ck("A1 自动审阅先放行", d["decision"] == "approve"
   and d["decided_by"] == "auto_rule" and d["n_auto_approved"] == 1)
q = ReviewQueue(Path(tempfile.mkdtemp(prefix="v6_r283_q_")) / "queue.json")
q.add(p)
q.auto_decide(p["packet_id"], equivalence=eq)
res = q.auto_merge(p["packet_id"], patches_dir=str(s["pdir"]),
                   backup_dir=str(bdir), equivalence=eq)
m = res["merge"]
ck("A2 真跑验真通过、自动合入、origin 升级",
   res["duplicate"] is False and m["meaning"] == "AUTO_MERGE_PROVEN"
   and m["auto_merge"] is True and m["origin_promoted"] is True
   and m["before_origin"] == B_ORIGIN and m["origin"] == MERGED_ORIGIN
   and m["promoted_origin"] == MERGED_ORIGIN
   and m["proof"]["verdict"] == "fail_to_pass"
   and m["proof"]["after"]["n_fail"] == 0)
ck("A3 目标源逐字节等于候选、备份留存原字节",
   s["src"].read_bytes() == CAND_OK
   and (bdir / p["packet_id"] / "SRC_BEFORE_MERGE.py").read_bytes() == BUG_SRC)
ck("A4 边界：判据零改、默认链/CI 零接、origin 明标范围",
   m["judgment_changed"] is False and m["default_chain_connected"] is False
   and m["ci_connected"] is False and m["llm_used"] is False
   and MERGE_BOUNDARY["scope"].startswith("仅显式"))
st = q.stats()
ck("A5 两本账可核：入队/审阅/合入/升 origin 分账",
   st["n_enqueued"] == 1 and st["n_auto_decided"] == 1
   and st["n_auto_merged"] == 1 and st["n_origin_promoted"] == 1
   and st["n_merge_proof_failed"] == 0
   and len(q.get(p["packet_id"])["merge_log"]) == 1)
ck("A6 幂等重复合入不重复备份/不重复写日志",
   q.auto_merge(p["packet_id"], patches_dir=str(s["pdir"]),
                backup_dir=str(bdir), equivalence=eq)["duplicate"] is True
   and len(q.get(p["packet_id"])["merge_log"]) == 1)

print("=== B fail-closed 与自动回滚 ===")
b = _setup(Path(tempfile.mkdtemp(prefix="v6_r283_neg_")))
bp, bd, beq, bb = b["packet"], b["decision"], b["eq"], b["backup"]
ck("B1 人工 approve 不得触发自动合入",
   _expect(ValueError, lambda: merge_approved_packet(
       bp, decision=sign_decision(bp, decision="approve", reviewer="alice"),
       patches_dir=str(b["pdir"]), backup_dir=str(bb), equivalence=beq)))
ck("B2 packet_id 篡改拒合",
   _expect(ValueError, lambda: merge_approved_packet(
       {**bp, "packet_id": "0" * 64}, decision=bd,
       patches_dir=str(b["pdir"]), backup_dir=str(bb), equivalence=beq)))
bad_judge = dict(bp)
bad_judge["judge"] = {**bp["judge"], "ruler_ok": False}
bad_judge["packet_id"] = packet_id(
    bad_judge, [c for c in bp["candidates"] if c.get("sha256")])
ck("B3 尺子不健康拒合（重算 ID 后仍拒）",
   _expect(ValueError, lambda: merge_approved_packet(
       bad_judge, decision={**bd, "packet_id": bad_judge["packet_id"]},
       patches_dir=str(b["pdir"]), backup_dir=str(bb), equivalence=beq)))
bad_sample = dict(bp)
bad_sample["sample"] = {**bp["sample"], "sha": "0000000"}
bad_sample["packet_id"] = packet_id(
    bad_sample, [c for c in bp["candidates"] if c.get("sha256")])
ck("B4 目标仓库 HEAD 错配拒合",
   _expect(ValueError, lambda: merge_approved_packet(
       bad_sample, decision={**bd, "packet_id": bad_sample["packet_id"]},
       patches_dir=str(b["pdir"]), backup_dir=str(bb), equivalence=beq)))
b["src"].write_bytes(b"unrelated content\n")
ck("B5 目标源既非 BUG_SRC 亦非已合入候选拒合",
   _expect(ValueError, lambda: merge_approved_packet(
       bp, decision=bd, patches_dir=str(b["pdir"]),
       backup_dir=str(bb), equivalence=beq)))
b["src"].write_bytes(BUG_SRC)
ck("B6 备份目录缺失拒合",
   _expect(ValueError, lambda: merge_approved_packet(
       bp, decision=bd, patches_dir=str(b["pdir"]),
       backup_dir="", equivalence=beq)))
(b["pdir"] / "r01_L40_s0_round0.py").write_bytes(CAND_BAD)
ck("B7 候选补丁哈希篡改拒合",
   _expect(ValueError, lambda: merge_approved_packet(
       bp, decision=bd, patches_dir=str(b["pdir"]),
       backup_dir=str(bb), equivalence=beq)))
(b["pdir"] / "r01_L40_s0_round0.py").write_bytes(CAND_OK)

f = _setup(Path(tempfile.mkdtemp(prefix="v6_r283_fail_")),
           cand=CAND_BAD, always_fail=False)
fm = merge_approved_packet(f["packet"], decision=f["decision"],
                           patches_dir=str(f["pdir"]),
                           backup_dir=str(f["backup"]), equivalence=f["eq"])
ck("B8 合入后真跑未通过⇒自动回滚、不升 origin、原字节逐字相同",
   fm["meaning"] == "MERGE_PROOF_FAILED" and fm["rollback_ok"] is True
   and fm["auto_merge"] is False and fm["origin_promoted"] is False
   and fm["proof"]["proof_ok"] is False and f["src"].read_bytes() == BUG_SRC)
qf = ReviewQueue(Path(tempfile.mkdtemp(prefix="v6_r283_qf_")) / "queue.json")
qf.add(f["packet"])
qf.auto_decide(f["packet"]["packet_id"], equivalence=f["eq"])
ck("B9 失败合入写入 append-only merge_log 且计数诚实",
   qf.auto_merge(f["packet"]["packet_id"], patches_dir=str(f["pdir"]),
                 backup_dir=str(f["backup"]), equivalence=f["eq"])
   ["merge"]["meaning"] == "MERGE_PROOF_FAILED"
   and qf.stats()["n_auto_merged"] == 0
   and qf.stats()["n_merge_proof_failed"] == 1)

print("=== C 边界守恒与 CLI 调用点 ===")
rv_src = (ROOT / "aether" / "b_review.py").read_text(encoding="utf-8")
cli_src = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")
ck("C1 r282 不合入守恒作为墓碑保留 + r283 单独推翻",
   MERGE_BOUNDARY["r282_no_merge_no_promote_overturned"] is True
   and MERGE_BOUNDARY["auto_merge_enabled"] is True
   and MERGE_BOUNDARY["origin_promoted"] is True
   and MERGE_BOUNDARY["promoted_origin"] == MERGED_ORIGIN
   and MERGE_ORIGIN == "r283_auto_merge_b_review"
   and AUTO_MERGE_POLICY == "auto_merge_after_proof_v1")
ck("C2 判据/caliber 零导入零写入（只断言行为不断言注释）",
   all(tok not in rv_src for tok in
       ("from .caliber", "import caliber", "from .check",
        'verdict = "fail_to_pass"', 'judge["ruler_ok"] =',
        'packet["verdict"] =', '"ruler_ok": True', '"ruler_ok": False',
        "write_text")))
ck("C3 验真复用 r246 同源 _classify_pair，不另写裁判",
   "verify_real_test_pair.py" in rv_src
   and "_classify_pair" in rv_src and "_run_pytest" in rv_src)
wf_src = "\n".join(x.read_text(encoding="utf-8")
                   for x in (ROOT / ".github" / "workflows").glob("*.yml"))
ck("C4 不接 evolve/discover 默认链与 CI、agent.py 81dd4c40 守恒",
   "auto_merge" not in (ROOT / "aether" / "evolution.py").read_text(encoding="utf-8")
   and "auto_merge" not in (ROOT / "aether" / "discover.py").read_text(encoding="utf-8")
   and "b-review" not in wf_src
   and hashlib.sha256((ROOT / "aether" / "agent.py").read_bytes())
   .hexdigest().startswith("81dd4c40")
   and "dependencies = []" in (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
help_txt = subprocess.run([PY, "-m", "aether.cli", "b-review", "--help"],
                          cwd=str(ROOT), capture_output=True, text=True).stdout
ck("C5 CLI 暴露 --auto-merge / --backup-dir",
   "--auto-merge" in help_txt and "--backup-dir" in help_txt
   and '"b-review": cmd_b_review' in cli_src)
tree = ast.parse(cli_src)
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
          and n.name == "cmd_b_review")
calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)
         and isinstance(n.func, ast.Attribute) and n.func.attr == "auto_merge"]
ck("C6 CLI 调用点真调 q.auto_merge（AST 非注释）", len(calls) >= 1)

print("=" * 66)
if FAILS:
    print(f"❌ {len(FAILS)} 项失败：{FAILS}")
    raise SystemExit(1)
print("✅ B 候选池自动合入 + origin 升级契约全部通过")
