#!/usr/bin/env python3
"""契约 · r281（B 候选池人工审阅：推翻 r179 审阅封存红线，判据锚守恒）。

守住六条边界：
  1. 内容寻址 ID 只由身份字段决定，时间戳/审阅者/签核决定不进 ID；
  2. 尺子不健康或声明的补丁物证缺失 ⇒ fail-closed 拒入队（写成功 ≠ 可用）；
  3. 签核绑定 expected_packet_id，防「审的是 A、签的是 B」；
  4. 入队数 ≠ 签核数，`approve` 不等于自动修复或已合并，两本账分开；
  5. 推翻的是「B 候选不得进人工审阅/签核」封存红线，判据裁定权/origin/
     默认链/CI 全部守恒；
  6. 判据/caliber/`81dd4c40`/r250 三锁与 packaging 零改，不接默认链与 CI。
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aether.b_review import (  # noqa: E402
    BOUNDARY, B_ORIGIN, REVIEW_ORIGIN, ReviewQueue,
    build_review_packet, packet_id, sign_decision,
)

FAILS: list[str] = []
PY = sys.executable
rv_src = (ROOT / "aether" / "b_review.py").read_text(encoding="utf-8")
cli_src = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")


def ck(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'} {name} {detail if not ok else ''}")
    if not ok:
        FAILS.append(name)


def _rec(*, ruler_ok: bool = True, verdict: str = "fail_to_pass",
         patches: dict | None = None) -> dict:
    return {
        "tool": "aether.b_candidate", "origin": B_ORIGIN,
        "sample": {"repo": "/tmp/repo", "sha": "abc123",
                   "src": "mod.py", "test": "test_mod.py"},
        "judge": {"ruler": "r246 _classify_pair + 外部 pytest 真仓测试",
                  "runner": "/tmp/pytest", "ruler_ok": ruler_ok,
                  "oracle_fed_to_generator": False},
        "ranking": [{"rank": 1, "location": "L01", "sample": 0,
                     "verdict": verdict, "differential_evidence": 3}],
        "summary": {"coverage": 1.0 / 15, "n_f2p": 1 if verdict == "fail_to_pass" else 0},
        "refine": {"rounds": 0, "top_k": 2, "feedback_is_verdict": False},
        "provider": {"kind": "http_thinking", "model": "glm-4.5-flash",
                     "base_url": "https://open.bigmodel.cn/api/paas/v4",
                     "stats": {"calls": 15, "ok": 15, "api_key": "SHOULD_NOT_LEAK"}},
        **({"patches": patches} if patches is not None else {}),
    }


def _patch_dir() -> tuple[str, dict]:
    d = Path(tempfile.mkdtemp(prefix="v6_r281_patches_"))
    files = []
    for i in range(2):
        name = f"r{i + 1:02d}_L0{i + 1}_s0_round0.py"
        (d / name).write_text(f"def f{i + 1}():\n    return {i + 1}\n", encoding="utf-8")
        files.append({"file": name, "rank": i + 1,
                      "location": f"L0{i + 1}", "sample": 0, "round": 0,
                      "verdict": "fail_to_pass"})
    (d / "HUMAN_FIX.py").write_text("# human fix\n", encoding="utf-8")
    (d / "BUG_SRC.py").write_text("# bug src\n", encoding="utf-8")
    return str(d), {"dir": str(d), "files": files,
                    "ref": "HUMAN_FIX.py", "bug": "BUG_SRC.py",
                    "oracle_fed_to_generator": False}


print("=== I 内容寻址 ID ===")
r0 = _rec()
p0 = build_review_packet(r0)
ck("I1 同一产物生成同一 ID", packet_id(r0) == p0["packet_id"])
ck("I2 身份字段变更则 ID 变更",
   packet_id(_rec(verdict="not_f2p")) != p0["packet_id"])
s1 = sign_decision(p0, decision="approve", reviewer="alice")
s2 = sign_decision(p0, decision="reject", reviewer="bob", reason="no")
ck("I3 签核人/决定/理由不进 ID",
   s1["packet_id"] == s2["packet_id"] == p0["packet_id"])
ident_body = rv_src.split("def _identity", 1)[1].split("def packet_id", 1)[0]
ck("I4 ID 不含时间戳/审阅者/决定字段",
   "signed_at" not in p0 and all(k not in ident_body
                                 for k in ("signed_at", "reviewer", "decision")))
pdir, patches = _patch_dir()
r1 = _rec(patches=patches)
p1 = build_review_packet(r1)
ck("I5 补丁字节变更则 ID 变更",
   packet_id(r1, [
       {**f, "sha256": hashlib.sha256(b"other").hexdigest()}
       for f in p1["candidates"]]) != p1["packet_id"])
ck("I6 审阅包自含身份字段、下游可独立重算 ID",
   packet_id(p0, []) == p0["packet_id"]
   and packet_id(p1, [c for c in p1["candidates"] if c.get("sha256")])
   == p1["packet_id"])

print("=== B 审阅包与 fail-closed ===")
ck("B1 审阅包只接受 B 通道 origin",
   build_review_packet(r0)["origin"] == B_ORIGIN)
try:
    build_review_packet({**r0, "origin": "real_auto_fix"})
    ck("B2 非 B origin 拒构建", False)
except ValueError as exc:
    ck("B2 非 B origin 拒构建", "ORIGIN_MISMATCH" in str(exc))
bad = build_review_packet(_rec(ruler_ok=False))
ck("B3 尺子不健康 fail-closed",
   bad["reviewable"] is False and bad["not_reviewable_reason"] == "RULER_UNHEALTHY")
bad2 = build_review_packet(_rec(patches={
    **patches, "files": patches["files"] + [
        {"file": "MISSING.py", "rank": 9, "location": "L09", "sample": 0,
         "round": 0, "verdict": "not_f2p"}]}))
ck("B4 声明的补丁物证缺失 fail-closed",
   bad2["reviewable"] is False
   and bad2["not_reviewable_reason"].startswith("PATCH_EVIDENCE_MISSING"))
ck("B5 审阅包不泄漏 provider 密钥",
   "api_key" not in json.dumps(p0, ensure_ascii=False))
ck("B6 审阅包带内容寻址候选清单",
   all(c["artifact"] == "ranking_only" for c in p0["candidates"])
   and len(p1["candidates"]) == 2
   and all(len(c["sha256"]) == 64 for c in p1["candidates"]))

print("=== S 人工签核 ===")
ck("S1 三种合法决定均产回执",
   all(sign_decision(p0, decision=d, reviewer="alice")["decision"] == d
       for d in ("approve", "reject", "defer")))
for label, kw in (("S2 非法决定 fail-closed",
                   {"decision": "merge", "reviewer": "alice"}),
                  ("S3 空签核人 fail-closed",
                   {"decision": "approve", "reviewer": " "})):
    try:
        sign_decision(p0, **kw)
        ck(label, False)
    except ValueError:
        ck(label, True)
try:
    sign_decision(p0, decision="approve", reviewer="alice",
                  expected_packet_id="deadbeef")
    ck("S4 expected_packet_id 不匹配拒签", False)
except ValueError as exc:
    ck("S4 expected_packet_id 不匹配拒签", "PACKET_MISMATCH" in str(exc))
ck("S5 approve 只记账不合入、不升 origin、不改判据",
   s1["auto_merge"] is False and s1["origin_promoted"] is False
   and s1["judgment_changed"] is False and s1["review_origin"] == REVIEW_ORIGIN)
ck("S6 签核不改审阅包 verdict",
   p0["candidates"][0]["verdict"] == "fail_to_pass")

print("=== Q 队列两本账（append-only） ===")
try:
    ReviewQueue("")
    ck("Q1 队列路径必填", False)
except ValueError as exc:
    ck("Q1 队列路径必填", "QUEUE_PATH_MISSING" in str(exc))
qpath = Path(tempfile.mkdtemp(prefix="v6_r281_q_")) / "queue.json"
q = ReviewQueue(qpath)
a = q.add(p0)
ck("Q2 健康包入队 pending", a["duplicate"] is False and a["state"] == "pending")
ck("Q3 重复入队幂等", q.add(p0)["duplicate"] is True)
try:
    q.add(bad)
    ck("Q4 不健康包拒入队", False)
except ValueError:
    ck("Q4 不健康包拒入队", True)
d1 = q.decide(p0["packet_id"], decision="approve", reviewer="alice",
              expected_packet_id=p0["packet_id"])
ck("Q5 签核写 append-only 日志",
   d1["state"] == "approved_by_human" and d1["n_decisions"] == 1
   and len(q.get(p0["packet_id"])["decision_log"]) == 1)
q.decide(p0["packet_id"], decision="defer", reviewer="bob")
st = q.stats()
ck("Q6 入队≠签核、两本账分开（以末次签核为当前态）",
   st["n_enqueued"] == 1 and st["n_decided"] == 2
   and st["n_pending"] == 0 and st["n_deferred"] == 1
   and st["n_approved"] == 0 and st["accounts_separate"] is True)
ck("Q7 自动合入与 origin 晋升恒 0",
   st["n_auto_merged"] == 0 and st["n_origin_promoted"] == 0)
q2 = ReviewQueue(qpath)
ck("Q8 重开队列日志可重放",
   len(q2.get(p0["packet_id"])["decision_log"]) == 2)
try:
    q.decide("nonexistent", decision="approve", reviewer="alice")
    ck("Q9 未入队 packet_id 拒签", False)
except ValueError:
    ck("Q9 未入队 packet_id 拒签", True)

print("=== D r179 推翻射程与守恒 ===")
ck("D1 明确推翻 r179 审阅封存红线",
   BOUNDARY["r179_review_freeze_overturned"] is True
   and "人工审阅" in BOUNDARY["r179_overturned_scope"]
   and '"r179_review_freeze_overturned": True' in rv_src)
ck("D2 判据锚、origin、默认链/CI 守恒",
   BOUNDARY["r179_judge_anchor_preserved"] is True
   and BOUNDARY["verdict_is_judgment"] is False
   and BOUNDARY["decision_is_auto_fix"] is False
   and BOUNDARY["origin_promoted"] is False
   and BOUNDARY["default_chain_connected"] is False
   and BOUNDARY["ci_connected"] is False)
help_txt = subprocess.run([PY, "-m", "aether.cli", "b-review", "--help"],
                          cwd=str(ROOT), capture_output=True, text=True).stdout
ck("D3 b-review 显式子命令、队列路径无默认落盘",
   "--queue" in help_txt and 'bv.add_argument("--queue", required=True' in cli_src
   and '"b-review": cmd_b_review' in cli_src)
wf_src = "\n".join(p.read_text(encoding="utf-8")
                   for p in (ROOT / ".github" / "workflows").glob("*.yml"))
ck("D4 不接 evolve/discover 默认链与 CI",
   "b_review" not in (ROOT / "aether" / "evolution.py").read_text(encoding="utf-8")
   and "b_review" not in (ROOT / "aether" / "discover.py").read_text(encoding="utf-8")
   and "b-review" not in wf_src)
ck("D5 agent.py 81dd4c40 与 packaging 零依赖未动",
   hashlib.sha256((ROOT / "aether" / "agent.py").read_bytes())
   .hexdigest().startswith("81dd4c40")
   and "dependencies = []" in (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
ck("D6 判据/caliber 零导入零写入（只断言行为不断言注释）",
   all(tok not in rv_src for tok in
       ("from .caliber", "import caliber", "from .check",
        'verdict = "fail_to_pass"', 'judge["ruler_ok"] =',
        'packet["verdict"] =', '"ruler_ok": True', '"ruler_ok": False',
        "write_text")))


print("=" * 66)
if FAILS:
    print(f"❌ {len(FAILS)} 项失败：{FAILS}")
    raise SystemExit(1)
print("✅ B 候选池人工审阅契约全部通过")
