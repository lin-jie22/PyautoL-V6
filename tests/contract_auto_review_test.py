#!/usr/bin/env python3
"""契约 · r282（B 候选池审阅自动化：确定性规则、零 LLM、别靠人）。

守住六条边界：
  1. 自动审阅纯确定性、零 LLM、复用 r246 verdict + r279 行为等价证据；
  2. 硬闸不健康或缺少独立等价证据 ⇒ fail-closed（不自动 approve）；
  3. 不采信非同源 verifier 产物（origin / verdict_is_judgment 闸）；
  4. 候选逐项与包级决定分离，suspects 非空必 reject；
  5. 自动 approve 仍只写独立账本，不升 origin / 不合入 / 不改判据 / 不接默认链与 CI；
  6. 生产默认启用自动审阅（非仅测试显式传参），CLI 有真实调用点。
"""
from __future__ import annotations

import ast
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aether.b_review import (  # noqa: E402
    AUTO_POLICY, AUTO_REVIEW_ORIGIN, BOUNDARY, EQUIVALENCE_ORIGIN,
    ReviewQueue, auto_review_packet, build_review_packet, sign_decision,
)

FAILS: list[str] = []
PY = sys.executable
rv_src = (ROOT / "aether" / "b_review.py").read_text(encoding="utf-8")
cli_src = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")


def ck(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'} {name} {detail if not ok else ''}")
    if not ok:
        FAILS.append(name)


PATCH_DIR = Path(tempfile.mkdtemp(prefix="v6_r282_patches_"))
for _f in ("r01_L40_s0_round0.py", "r02_L41_s0_round0.py",
           "HUMAN_FIX.py", "BUG_SRC.py"):
    (PATCH_DIR / _f).write_text("# evidence\n", encoding="utf-8")


def _rec(*, ruler_ok: bool = True, oracle: bool = False) -> dict:
    return {
        "tool": "aether.b_candidate", "origin": "r275_b_external_candidate",
        "sample": {"repo": "/tmp/repo", "sha": "67fcf64",
                   "src": "more_itertools/more.py", "test": "tests/test_more.py"},
        "judge": {"ruler": "r246 _classify_pair + 外部 pytest 真仓测试",
                  "runner": "/tmp/pytest", "ruler_ok": ruler_ok,
                  "oracle_fed_to_generator": oracle},
        "ranking": [
            {"rank": 1, "location": "L40", "sample": 0,
             "verdict": "fail_to_pass", "differential_evidence": 1},
            {"rank": 2, "location": "L41", "sample": 0,
             "verdict": "not_f2p", "differential_evidence": 0}],
        "summary": {"n_f2p": 1, "coverage": True},
        "refine": {"rounds": 0, "top_k": 2, "feedback_is_verdict": False},
        "provider": {"kind": "http_thinking", "model": "glm-4.5-flash",
                     "base_url": "https://open.bigmodel.cn/api/paas/v4"},
        "patches": {"dir": str(PATCH_DIR),
                    "files": [
                        {"file": "r01_L40_s0_round0.py", "rank": 1,
                         "location": "L40", "sample": 0, "round": 0,
                         "verdict": "fail_to_pass"},
                        {"file": "r02_L41_s0_round0.py", "rank": 2,
                         "location": "L41", "sample": 0, "round": 0,
                         "verdict": "not_f2p"}],
                    "ref": "HUMAN_FIX.py", "bug": "BUG_SRC.py"},
    }


def _eq(*, suspects=None, m1=True, ef2=9, collect=False,
        origin=EQUIVALENCE_ORIGIN, vij=False) -> dict:
    return {
        "tool": "verify_patch_equivalence", "origin": origin,
        "verdict_is_judgment": vij,
        "results": [
            {"rank": 1, "file": "r01_L40_s0_round0.py",
             "verdict": "fail_to_pass", "behavioral_match": m1,
             "extra_failures": 0, "collect_error": collect},
            {"rank": 2, "file": "r02_L41_s0_round0.py",
             "verdict": "not_f2p", "behavioral_match": False,
             "extra_failures": ef2, "collect_error": False}],
        "suspects": suspects if suspects is not None else [],
    }


def _packet(**kw) -> dict:
    p = build_review_packet(_rec(**kw))
    return p


print("=== A 确定性与零 LLM ===")
p = _packet()
eq = _eq()
d1 = auto_review_packet(p, equivalence=eq)
d2 = auto_review_packet(p, equivalence=eq)
ck("A1 同输入自动决定逐字段确定（除时间戳）",
   {k: v for k, v in d1.items() if k != "signed_at"}
   == {k: v for k, v in d2.items() if k != "signed_at"})
ck("A2 策略名与自动来源固定",
   d1["policy"] == AUTO_POLICY and d1["review_origin"] == AUTO_REVIEW_ORIGIN
   and d1["decided_by"] == "auto_rule" and d1["llm_used"] is False)
ck("A3 审阅模块零 LLM/HTTP 调用",
   all(tok not in rv_src for tok in
       ("requests.", "urllib.request", "provider.complete", "HttpThinkingProvider",
        "make_candidate_provider", "import aether.providers")))
ck("A4 复用 r246 verdict 与 r279 同源证据",
   EQUIVALENCE_ORIGIN == "r279_equivalence_rerank_only"
   and "verdict_is_judgment" in rv_src
   and "behavioral_match" in rv_src)

print("=== H 硬闸 fail-closed ===")
for label, kw in (("H1 ruler_ok=False 自动 reject", {"ruler_ok": False}),
                  ("H2 oracle 入生成自动 reject", {"oracle": True})):
    d = auto_review_packet(_packet(**kw), equivalence=eq)
    ck(label, d["decision"] == "reject"
       and d["reason"] == "RULER_OR_ANCHOR_UNHEALTHY"
       and d["n_auto_approved"] == 0,
       f"got {d['decision']}/{d['reason']}/{d['n_auto_approved']}")
bad_p = {**p, "reviewable": False}
ck("H3 不可审阅包自动 reject",
   auto_review_packet(bad_p, equivalence=eq)["reason"]
   == "RULER_OR_ANCHOR_UNHEALTHY")
bad_b = {**p, "boundary": {**p["boundary"], "r179_judge_anchor_preserved": False}}
ck("H4 判据锚不守恒自动 reject",
   auto_review_packet(bad_b, equivalence=eq)["reason"]
   == "RULER_OR_ANCHOR_UNHEALTHY")

print("=== E 证据门控 ===")
d_noeq = auto_review_packet(p)
ck("E1 无独立等价证据至多 defer（不自动放行）",
   d_noeq["decision"] == "defer"
   and d_noeq["reason"] == "EQUIVALENCE_EVIDENCE_MISSING"
   and d_noeq["equivalence_checked"] is False)
for label, kw in (("E2 非同源 verifier origin 拒采信", {"origin": "fake_origin"}),
                  ("E3 verifier 自称裁判拒采信", {"vij": True})):
    try:
        auto_review_packet(p, equivalence=_eq(**kw))
        ck(label, False)
    except ValueError as exc:
        ck(label, "EQUIVALENCE_UNTRUSTED" in str(exc))

print("=== C 候选逐项与包级决定 ===")
ck("C1 全门槛通过：4/6 型样例自动 approve 2 条",
   d1["decision"] == "approve"
   and d1["n_auto_approved"] == 1 and d1["n_auto_rejected"] == 1
   and d1["candidate_decisions"][0]["state"] == "auto_approved"
   and d1["candidate_decisions"][1]["state"] == "auto_rejected")
ck("C2 not_f2p 必 auto_rejected",
   "verdict_not_fail_to_pass" in d1["candidate_decisions"][1]["reason"])
d_m1 = auto_review_packet(p, equivalence=_eq(m1=False))
ck("C3 behavioral_match=False 不给 approve",
   d_m1["decision"] == "reject"
   and d_m1["reason"] == "NO_CANDIDATE_PASSED_ALL_GATES"
   and "behavior_not_equivalent" in d_m1["candidate_decisions"][0]["reason"])
d_ef = auto_review_packet(p, equivalence=_eq(ef2=3))
ck("C4 extra_failures 非零显式记账",
   "extra_failures" in d_ef["candidate_decisions"][1]["reason"])
d_ce = auto_review_packet(p, equivalence=_eq(collect=True))
ck("C5 collect_error=True 不给 approve",
   "collect_error" in d_ce["candidate_decisions"][0]["reason"])
d_s = auto_review_packet(p, equivalence=_eq(suspects=["r01_L40_s0_round0.py"]))
ck("C6 suspects 非空包级 reject",
   d_s["decision"] == "reject" and d_s["reason"].startswith("VERIFIER_SUSPECTS")
   and "verifier_suspect" in d_s["candidate_decisions"][0]["reason"])

print("=== B 边界守恒（零人工必需 ≠ 自动修复） ===")
ck("B1 生产默认启用自动审阅、人工非必需",
   BOUNDARY["human_in_the_loop_required"] is False
   and BOUNDARY["auto_review_enabled"] is True
   and BOUNDARY["auto_review_policy"] == AUTO_POLICY
   and "human_in_the_loop_required\": False" in rv_src)
ck("B2 自动 approve 不升 origin / 不合入 / 不改判据",
   d1["auto_merge"] is False and d1["origin_promoted"] is False
   and d1["judgment_changed"] is False and d1["human_required"] is False)
ck("B3 人工通道仍可用且两来源可分辨",
   sign_decision(p, decision="approve", reviewer="alice")["decided_by"] == "human"
   and sign_decision(p, decision="approve", reviewer="alice")["review_origin"]
   == "r281_b_human_review")
try:
    sign_decision(p, decision="approve", reviewer="x", decided_by="self_declared")
    ck("B4 篡改 decided_by 非法值 fail-closed", False)
except ValueError:
    ck("B4 篡改 decided_by 非法值 fail-closed", True)
wf_src = "\n".join(x.read_text(encoding="utf-8")
                   for x in (ROOT / ".github" / "workflows").glob("*.yml"))
ck("B5 不接 evolve/discover 默认链与 CI",
   "auto_decide" not in (ROOT / "aether" / "evolution.py").read_text(encoding="utf-8")
   and "auto_decide" not in (ROOT / "aether" / "discover.py").read_text(encoding="utf-8")
   and "b-review" not in wf_src)
ck("B6 agent.py 81dd4c40、packaging 零依赖、判据零写入",
   hashlib.sha256((ROOT / "aether" / "agent.py").read_bytes())
   .hexdigest().startswith("81dd4c40")
   and "dependencies = []" in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
   and all(tok not in rv_src for tok in
           ("from .caliber", "import caliber", '"ruler_ok": True',
            'judge["ruler_ok"] =', 'packet["verdict"] =')))

print("=== Q 队列与 CLI 调用点 ===")
qpath = Path(tempfile.mkdtemp(prefix="v6_r282_q_")) / "queue.json"
q = ReviewQueue(qpath)
q.add(p)
out = q.auto_decide(p["packet_id"], equivalence=eq)
ck("Q1 auto_decide 写 append-only 日志并更新 state",
   out["state"] == "approved_by_auto_rule" and out["n_decisions"] == 1
   and len(q.get(p["packet_id"])["decision_log"]) == 1)
st = q.stats()
ck("Q2 两本账分开、自动审阅计数可核",
   st["n_enqueued"] == 1 and st["n_decided"] == 1
   and st["n_auto_decided"] == 1 and st["n_human_decided"] == 0
   and st["n_auto_merged"] == 0 and st["n_origin_promoted"] == 0)
ck("Q3 重开队列自动决定可重放",
   ReviewQueue(qpath).get(p["packet_id"])["decision_log"][0]["decided_by"]
   == "auto_rule")
help_txt = subprocess.run([PY, "-m", "aether.cli", "b-review", "--help"],
                          cwd=str(ROOT), capture_output=True, text=True).stdout
ck("Q4 CLI 暴露 --auto-decide 与 --equivalence-from",
   "--auto-decide" in help_txt and "--equivalence-from" in help_txt
   and '"b-review": cmd_b_review' in cli_src)
tree = ast.parse(cli_src)
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
          and n.name == "cmd_b_review")
calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)
         and isinstance(n.func, ast.Attribute)
         and n.func.attr == "auto_decide"]
ck("Q5 CLI 调用点真调 q.auto_decide（非注释/死方法）",
   len(calls) >= 2)


print("=" * 66)
if FAILS:
    print(f"❌ {len(FAILS)} 项失败：{FAILS}")
    raise SystemExit(1)
print("✅ B 候选池自动审阅契约全部通过")
