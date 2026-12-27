"""r281/r282 · B 候选池审阅通道：r281 推翻 r179 审阅封存红线，r282 审阅决策自动化（别靠人）。

精确划界：
  · **推翻**：r179/r275/r277 派生出的「B 候选产物只许停在取证侧、不得进入
    审阅/签核消费链」封存红线（r281），以及「审阅决定必须由人给出」这一
    临时兜底（r282）；B 候选池现由确定性规则自动审阅，零 LLM、零人工必需。
  · **守恒**：判据裁定权仍归 r246 `_classify_pair` + 外部 pytest 同源沙箱，
    行为等价证据复用 r279 `verify_patch_equivalence`（`verdict_is_judgment=False`），
    LLM 不进判据、供给失败显式记账、不喂 oracle、`origin` 恒
    `r275_b_external_candidate` 不升 `real_auto_fix`、不自动合入、
    不接 evolve/discover 默认链与 CI、不改判据/caliber/`81dd4c40`/r250 三锁。

术语纪律（eval-standard-anchoring / closed-loop-feedback-attribution）：
  · 目标态是「标准 = 外部权威知识 + 真实世界结果」，不是人工审批；
    自动 `approve` 只是审阅账本放行，不等于自动修复，更不等于已合并。
  · 审阅项按内容寻址：ID 只由身份字段决定，时间戳/审阅者/决定绝不进 ID；
    签核可绑定 `expected_packet_id`，防「审的是 A、签的是 B」。
  · 尺子不健康（`ruler_ok != True`）、声明的补丁物证缺失、或缺少独立行为
    等价证据 ⇒ fail-closed（拒入队 / 不自动 approve）。
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

B_ORIGIN = "r275_b_external_candidate"
REVIEW_ORIGIN = "r281_b_human_review"
AUTO_REVIEW_ORIGIN = "r282_auto_review"
AUTO_POLICY = "auto_review_policy_v1"
EQUIVALENCE_ORIGIN = "r279_equivalence_rerank_only"
PACKET_VERSION = "b_review_packet_v1"
QUEUE_VERSION = "b_review_queue_v1"
DECISIONS = ("approve", "reject", "defer")
STATE_OF = {"approve": "approved_by_human",
            "reject": "rejected_by_human",
            "defer": "deferred_by_human"}
AUTO_STATE_OF = {"approve": "approved_by_auto_rule",
                 "reject": "rejected_by_auto_rule",
                 "defer": "deferred_by_auto_rule"}

BOUNDARY: Dict[str, Any] = {
    "r179_review_freeze_overturned": True,
    "r179_overturned_scope": "B 候选池不得进入人工审阅/签核消费链的封存红线",
    "r179_judge_anchor_preserved": True,
    "human_in_the_loop_required": False,
    "auto_review_enabled": True,
    "auto_review_policy": AUTO_POLICY,
    "verdict_is_judgment": False,
    "decision_is_auto_fix": False,
    "origin_promoted": False,
    "auto_merge": False,
    "default_chain_connected": False,
    "ci_connected": False,
    "judge": "r246 _classify_pair + 外部 pytest 真仓测试（同源、零改）",
    "equivalence": "r279 verify_patch_equivalence（verdict_is_judgment=False）",
    "note": "自动审阅纯规则零 LLM；只写独立账本，不升 origin、不自动合入、不改判据",
}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))


def _identity(rec: Dict[str, Any], files: List[Dict[str, Any]]) -> Dict[str, Any]:
    """只取身份字段；时间戳、审阅者、签核决定、队列路径一律不入 ID。"""
    judge = rec.get("judge") or {}
    provider = rec.get("provider") or {}
    refine = rec.get("refine") or {}
    return {
        "packet_version": PACKET_VERSION,
        "origin": rec.get("origin"),
        "sample": rec.get("sample") or {},
        "judge": {
            "ruler": judge.get("ruler"), "runner": judge.get("runner"),
            "ruler_ok": judge.get("ruler_ok"),
            "oracle_fed_to_generator": judge.get("oracle_fed_to_generator"),
        },
        "ranking": rec.get("ranking") or [],
        "summary": rec.get("summary") or {},
        "refine": {"rounds": refine.get("rounds"),
                   "top_k": refine.get("top_k"),
                   "feedback_is_verdict": refine.get("feedback_is_verdict")},
        "tts": rec.get("tts"),
        "provider": {"kind": provider.get("kind"),
                     "model": provider.get("model"),
                     "base_url": provider.get("base_url")},
        "patch_evidence": [{k: f.get(k) for k in
                            ("file", "rank", "location", "sample", "round",
                             "verdict", "sha256")} for f in files],
    }


def packet_id(rec: Dict[str, Any],
              files: List[Dict[str, Any]] | None = None) -> str:
    """内容寻址 ID：只由身份字段决定，与审阅/签核状态无关。"""
    return _sha256_bytes(_canon(_identity(rec, files or [])).encode("utf-8"))


def _patch_files(rec: Dict[str, Any], patches_dir: str) -> tuple[List[Dict[str, Any]], str]:
    """核对候选补丁物证；声明的文件读不到即 fail-closed（写成功 ≠ 可用）。"""
    patches = rec.get("patches") or {}
    declared = patches.get("files") or []
    base = Path(patches.get("dir") or patches_dir or "")
    rows: List[Dict[str, Any]] = []
    missing: List[str] = []
    for item in declared:
        fname = str(item.get("file") or "")
        p = base / fname
        if not fname or not p.is_file():
            missing.append(fname or "<empty>")
            continue
        rows.append({
            "file": fname, "rank": item.get("rank"),
            "location": item.get("location"), "sample": item.get("sample"),
            "round": item.get("round", 0), "verdict": item.get("verdict"),
            "sha256": _sha256_bytes(p.read_bytes()),
        })
    if patches.get("bug") or patches.get("ref"):
        for key, tag in (("bug", "BUG_SRC.py"), ("ref", "HUMAN_FIX.py")):
            name = patches.get(key) or tag
            p = base / name
            if not p.is_file():
                missing.append(name)
    return rows, ";".join(missing)


def build_review_packet(rec: Dict[str, Any], *, patches_dir: str = "") -> Dict[str, Any]:
    """把 b-repair 产物转为可签核审阅包；尺子不健康/物证缺失一律 fail-closed。"""
    if not isinstance(rec, dict):
        raise ValueError("REC_INVALID: 产物必须是 JSON 对象")
    if rec.get("origin") != B_ORIGIN:
        raise ValueError(f"ORIGIN_MISMATCH: 仅接受 {B_ORIGIN} 产物")
    judge = rec.get("judge") or {}
    ranking = rec.get("ranking") or []
    refine = rec.get("refine") or {}
    files, missing = _patch_files(rec, patches_dir)
    pid = packet_id(rec, files)
    packet: Dict[str, Any] = {
        "packet_id": pid, "packet_version": PACKET_VERSION,
        "review_origin": REVIEW_ORIGIN, "origin": B_ORIGIN,
        "reviewable": True, "not_reviewable_reason": "",
        "sample": rec.get("sample") or {},
        "judge": judge,
        "ranking": ranking, "refine": refine,
        "candidates": files if files else [
            {"file": "", "rank": r.get("rank"), "location": r.get("location"),
             "sample": r.get("sample"), "round": r.get("round", 0),
             "verdict": r.get("verdict"), "sha256": "",
             "artifact": "ranking_only"}
            for r in ranking],
        "summary": rec.get("summary") or {},
        "provider": {"kind": (rec.get("provider") or {}).get("kind"),
                     "model": (rec.get("provider") or {}).get("model"),
                     "base_url": (rec.get("provider") or {}).get("base_url")},
        "boundary": dict(BOUNDARY),
    }
    if judge.get("ruler_ok") is not True:
        packet["reviewable"] = False
        packet["not_reviewable_reason"] = "RULER_UNHEALTHY"
    elif missing:
        packet["reviewable"] = False
        packet["not_reviewable_reason"] = "PATCH_EVIDENCE_MISSING:" + missing
    return packet


def sign_decision(packet: Dict[str, Any], *, decision: str, reviewer: str,
                  reason: str = "", expected_packet_id: str = "",
                  decided_by: str = "human",
                  extra: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """签核纯函数（human / auto_rule）：绑定 packet_id、只产独立账本，绝不改判据/origin。"""
    if decision not in DECISIONS:
        raise ValueError(f"DECISION_INVALID: 仅接受 {'/'.join(DECISIONS)}")
    if decided_by not in ("human", "auto_rule"):
        raise ValueError("DECIDED_BY_INVALID")
    who = str(reviewer or "").strip()
    if not who:
        raise ValueError("REVIEWER_MISSING: 签核人不能为空")
    pid = str(packet.get("packet_id") or "")
    if not pid:
        raise ValueError("PACKET_ID_MISSING")
    if expected_packet_id and expected_packet_id != pid:
        raise ValueError("PACKET_MISMATCH: 签核目标与审阅包不一致")
    state_map = STATE_OF if decided_by == "human" else AUTO_STATE_OF
    rec: Dict[str, Any] = {
        "packet_id": pid, "decision": decision,
        "state": state_map[decision], "reviewer": who,
        "decided_by": decided_by, "llm_used": False,
        "reason": str(reason or "")[:1000],
        "signed_at": datetime.now(timezone.utc).isoformat(),
        "review_origin": REVIEW_ORIGIN if decided_by == "human" else AUTO_REVIEW_ORIGIN,
        "auto_merge": False, "origin_promoted": False,
        "judgment_changed": False,
        "note": ("人工签核仅独立记账，不自动升 origin / 不合入 / 不改判据"
                 if decided_by == "human" else
                 "自动审阅仅独立记账，不自动升 origin / 不合入 / 不改判据"),
    }
    if extra:
        rec.update({k: v for k, v in extra.items()
                    if k not in ("auto_merge", "origin_promoted",
                                 "judgment_changed", "packet_id")})
    return rec


def auto_review_packet(packet: Dict[str, Any], *,
                       equivalence: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """r282 确定性自动审阅（别靠人、零 LLM、零新判据、fail-closed）。

    只读两类**真实世界结果**：
      1. r246 `_classify_pair` + 外部 pytest 的 `verdict`（审阅包内）；
      2. r279 `verify_patch_equivalence` 全测试套件行为等价结果（可选但自动
         approve 的必要条件；`verdict_is_judgment=False`，只作证据不作裁判）。

    任一硬闸不健康 ⇒ 自动 reject；无独立等价证据 ⇒ 至多 defer（不自动放行）。
    """
    judge = packet.get("judge") or {}
    boundary = packet.get("boundary") or {}
    healthy = (packet.get("reviewable") is True
               and judge.get("ruler_ok") is True
               and judge.get("oracle_fed_to_generator") is False
               and boundary.get("r179_judge_anchor_preserved") is True)
    if equivalence is not None:
        if (not isinstance(equivalence, dict)
                or equivalence.get("origin") != EQUIVALENCE_ORIGIN
                or equivalence.get("verdict_is_judgment") is not False):
            raise ValueError("EQUIVALENCE_UNTRUSTED: 仅接受同源 r279 证据")
        eq_rows = equivalence.get("results") or []
        raw_suspects = equivalence.get("suspects") or []
        suspects = {str(s.get("file") or s.get("rank") or "")
                    if isinstance(s, dict) else str(s) for s in raw_suspects}
        by_file = {str(r.get("file") or ""): r for r in eq_rows}
    else:
        suspects, by_file = set(), {}
    cand_rows: List[Dict[str, Any]] = []
    for c in packet.get("candidates") or []:
        fname = str(c.get("file") or "")
        eq = by_file.get(fname)
        verdict = c.get("verdict")
        reasons: List[str] = []
        if not healthy:
            reasons.append("ruler_or_anchor_unhealthy")
        if verdict != "fail_to_pass":
            reasons.append("verdict_not_fail_to_pass")
        if eq is None:
            reasons.append("equivalence_evidence_missing")
        else:
            if eq.get("behavioral_match") is not True:
                reasons.append("behavior_not_equivalent")
            if int(eq.get("extra_failures") or 0) != 0:
                reasons.append("extra_failures")
            if eq.get("collect_error") is not False:
                reasons.append("collect_error")
        if fname in suspects:
            reasons.append("verifier_suspect")
        cand_rows.append({
            "file": fname, "rank": c.get("rank"),
            "verdict": verdict,
            "behavioral_match": eq.get("behavioral_match") if eq else None,
            "extra_failures": eq.get("extra_failures") if eq else None,
            "state": "auto_approved" if not reasons else "auto_rejected",
            "reason": ",".join(reasons) or "all_gates_passed",
        })
    n_ok = sum(1 for r in cand_rows if r["state"] == "auto_approved")
    n_bad = len(cand_rows) - n_ok
    if not healthy:
        decision, reason = "reject", "RULER_OR_ANCHOR_UNHEALTHY"
    elif suspects:
        decision, reason = "reject", f"VERIFIER_SUSPECTS:{len(suspects)}"
    elif equivalence is None:
        decision, reason = "defer", "EQUIVALENCE_EVIDENCE_MISSING"
    elif n_ok > 0:
        decision = "approve"
        reason = f"AUTO_POLICY_PASS:n_approved={n_ok}/n_rejected={n_bad}"
    else:
        decision, reason = "reject", "NO_CANDIDATE_PASSED_ALL_GATES"
    return sign_decision(
        packet, decision=decision,
        reviewer=f"{AUTO_POLICY}:deterministic", reason=reason,
        decided_by="auto_rule",
        extra={"policy": AUTO_POLICY, "human_required": False,
               "equivalence_checked": equivalence is not None,
               "n_auto_approved": n_ok, "n_auto_rejected": n_bad,
               "suspects_count": len(suspects),
               "candidate_decisions": cand_rows})


class ReviewQueue:
    """落盘审阅队列（append-only 签核日志 + 原子写）。"""

    def __init__(self, path: Path | str):
        p = Path(str(path or ""))
        if not str(path or "").strip():
            raise ValueError("QUEUE_PATH_MISSING: 必须显式给 --queue 路径")
        self.path = p
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ValueError(f"QUEUE_FORMAT_INVALID: {exc}") from exc
            if (not isinstance(data, dict)
                    or data.get("version") != QUEUE_VERSION
                    or not isinstance(data.get("items"), dict)):
                raise ValueError("QUEUE_FORMAT_INVALID")
            self.items: Dict[str, Any] = data["items"]
        else:
            self.items = {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": QUEUE_VERSION, "items": self.items}
        payload = json.dumps(data, ensure_ascii=False, indent=2, default=str)
        fd, tmp = tempfile.mkstemp(prefix=".b_review_", suffix=".json",
                                   dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def add(self, packet: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(packet, dict) or packet.get("reviewable") is not True:
            raise ValueError("PACKET_NOT_REVIEWABLE: 尺子不健康或物证缺失，拒入队")
        pid = str(packet.get("packet_id") or "")
        expected = packet_id(packet, [c for c in packet.get("candidates", [])
                                      if c.get("sha256")])
        if not pid or pid != expected:
            raise ValueError("PACKET_ID_MISMATCH: 审阅包身份字段被篡改")
        if pid in self.items:
            return {"packet_id": pid, "duplicate": True,
                    "state": self.items[pid]["state"], "packet": packet}
        self.items[pid] = {"packet": packet, "state": "pending",
                           "decision_log": []}
        self._save()
        return {"packet_id": pid, "duplicate": False,
                "state": "pending", "packet": packet}

    def get(self, pid: str) -> Dict[str, Any]:
        if pid not in self.items:
            raise ValueError(f"PACKET_NOT_FOUND: {pid}")
        return self.items[pid]

    def decide(self, pid: str, *, decision: str, reviewer: str,
               reason: str = "", expected_packet_id: str = "") -> Dict[str, Any]:
        entry = self.get(pid)
        rec = sign_decision(entry["packet"], decision=decision,
                            reviewer=reviewer, reason=reason,
                            expected_packet_id=expected_packet_id)
        entry["decision_log"].append(rec)
        entry["state"] = rec["state"]
        self._save()
        return {"packet_id": pid, "decision": rec,
                "state": entry["state"],
                "n_decisions": len(entry["decision_log"])}

    def auto_decide(self, pid: str, *,
                    equivalence: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """r282 自动审阅已入队包：调用纯函数 auto_review_packet，append-only 落账。"""
        entry = self.get(pid)
        rec = auto_review_packet(entry["packet"], equivalence=equivalence)
        entry["decision_log"].append(rec)
        entry["state"] = rec["state"]
        self._save()
        return {"packet_id": pid, "decision": rec,
                "state": entry["state"],
                "n_decisions": len(entry["decision_log"])}

    def stats(self) -> Dict[str, Any]:
        states = [e["state"] for e in self.items.values()]
        logs = [d for e in self.items.values() for d in e["decision_log"]]
        return {
            "queue_version": QUEUE_VERSION,
            "n_enqueued": len(states),
            "n_decided": len(logs),
            "n_pending": states.count("pending"),
            "n_approved": states.count("approved_by_human")
                          + states.count("approved_by_auto_rule"),
            "n_rejected": states.count("rejected_by_human")
                          + states.count("rejected_by_auto_rule"),
            "n_deferred": states.count("deferred_by_human")
                          + states.count("deferred_by_auto_rule"),
            "n_auto_decided": sum(1 for d in logs if d.get("decided_by") == "auto_rule"),
            "n_human_decided": sum(1 for d in logs if d.get("decided_by") == "human"),
            "n_auto_merged": 0, "n_origin_promoted": 0,
            "accounts_separate": True,
            "auto_review_policy": AUTO_POLICY,
            "note": "入队≠审阅；自动 approve≠自动修复或已合并",
        }
