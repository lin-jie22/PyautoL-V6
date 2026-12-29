"""r286 · 默认真仓链的 B 通道接线层（promote-after-proof，判据锚守恒）。

用户拍板「把 B 那 4 例 AUTO_MERGE_PROVEN 合并进默认链」的精确落点：

  · **接线，不追认**：r281–r284 已 proven 的 4 例始终归属 B 显式通道，
    不重标、不追认进默认链账本；本模块让默认真仓链 `discover --repair`
    真正调用 B 生成 → r279 独立行为等价 → r282 自动审阅 → r283 自动合入
    + 同源真跑验真，默认链自己真跑出多少算多少。
  · **推翻精确射程**：r234 ③a「接 evolve 默认链 no-go」与 r281–r284
    回执的 `default_chain_connected=False`（仅限本真仓默认链）；r250 三锁、
    判据/caliber/`81dd4c40`、evolve 合成 harness 账、CI 真跑闸、
    `BOUNDARY` / `MERGE_BOUNDARY` 历史墓碑全部逐字守恒。
  · **r250 §5 唯一合法路径**：不偷看答案（不依赖 base/base_src/env）、
    不喂 oracle、LLM 只进候选生成侧；判据裁定权仍 100% 属于
    r246 `_classify_pair` + 外部 pytest 真仓测试。

⛔ 供给失败/路径缺失一律显式记账为 *_NOT_COVERAGE_ZERO，绝不冒充覆盖 0；
   路由/账本归属逐条留痕，写成功 ≠ 可用，单次读数 ≠ 结构必然。
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_CHAIN_ORIGIN = "r286_default_chain_b_repair"
DEFAULT_CHAIN_POLICY = "default_chain_b_after_proof_v1"

#: r286 墓碑：独立登记「推翻什么 / 守恒什么」，r281/r282/r283 的 BOUNDARY 与
#: MERGE_BOUNDARY 一字不改（历史时点读数不追改）。
DEFAULT_CHAIN_BOUNDARY: Dict[str, Any] = {
    "r234_3a_nogo_overturned": True,
    "r234_overturned_scope": (
        "r234 ③a 接默认链 no-go；本轮仅接真仓默认链 discover --repair，"
        "不接 evolve 合成 harness、不接 CI 真跑闸"),
    "r281_to_r284_default_chain_disconnected_overturned": True,
    "overturned_scope": (
        "B 显式通道 default_chain_connected=False；仅本模块产生的默认真仓链回执置 True"),
    "four_b_explicit_proven_not_reclassified": True,
    "default_chain_connected": True,
    "ci_connected": False,
    "evolve_synthetic_chain_connected": False,
    "r250_three_locks_preserved": True,
    "judgment_changed": False,
    "oracle_fed_to_generator": False,
    "llm_in_judge": False,
    "judge": "r246 _classify_pair + 外部 pytest 真仓测试（同源、零改）",
    "equivalence": "r279 verify_patch_equivalence（verdict_is_judgment=False）",
    "policy": DEFAULT_CHAIN_POLICY,
    "note": "接线不追认；4 例既有 proven 仍归属 B 显式通道，默认链读数由自己真跑产生",
}


def _load(name: str, rel: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


V = _load("default_chain_equivalence", "scripts/verify_patch_equivalence.py")


def _failure_meaning(msg: str) -> str:
    if "量具自证失败" in msg or "量具" in msg:
        return "RULER_UNHEALTHY_NOT_COVERAGE"
    if "BUDGET_EXHAUSTED" in msg:
        return "BUDGET_STOP_NOT_COVERAGE_ZERO"
    if any(k in msg for k in ("n_locations=", "m_per_location",
                              "merge commit", "issue 描述")):
        return "SETUP_INVALID_NOT_COVERAGE_ZERO"
    return "SUPPLY_FAILURE_NOT_COVERAGE_ZERO"


def _base_receipt(**extra: Any) -> Dict[str, Any]:
    rec: Dict[str, Any] = {
        "tool": "aether.default_chain_repair",
        "origin": DEFAULT_CHAIN_ORIGIN,
        "policy": DEFAULT_CHAIN_POLICY,
        "default_chain_connected": True,
        "ci_connected": False,
        "evolve_synthetic_chain_connected": False,
        "four_b_explicit_proven_not_reclassified": True,
        "judgment_changed": False,
        "oracle_fed_to_generator": False,
        "llm_in_judge": False,
        "boundary": dict(DEFAULT_CHAIN_BOUNDARY),
        "review": {}, "merge": {}, "equivalence": {},
    }
    rec.update(extra)
    return rec


def run_default_chain_repair(
    repo: Path, sha: str, src: str, test: str, runner: str, *,
    queue_path: str = "", backup_dir: str = "", patches_dir: str = "",
    suite: str = "tests/", provider: Any = None, model: str = "",
    n_locations: int = 5, m_per_location: int = 3,
    temperature: float = 0.7,
) -> Dict[str, Any]:
    """默认真仓链单 bug：B 生成 → 等价 verifier → 自动审阅 → 自动合入 + 真跑验真。

    全部复用既有同源实现，绝不另写生成器或裁判；`provider` 可注入供契约
    离线复现，生产默认从 `V6_LLM_API_KEY` 内存读。显式路径必填，无默认
    落盘位置；任何供给/量具失败显式记账为 *_NOT_COVERAGE_ZERO。
    """
    from .b_candidate import run_b_candidate
    from .b_review import ReviewQueue, build_review_packet
    from .providers import make_candidate_provider

    sample = {"repo": str(repo), "sha": str(sha), "src": str(src),
              "test": str(test)}
    missing = [n for n, v in (("runner", runner), ("queue_path", queue_path),
                              ("backup_dir", backup_dir),
                              ("patches_dir", patches_dir)) if not str(v or "").strip()]
    if missing:
        return _base_receipt(
            sample=sample, meaning="EXPLICIT_PATHS_REQUIRED_NOT_COVERAGE_ZERO",
            default_chain_proven=False, missing=missing,
            note="默认链真跑需显式 runner/queue/backup/patches 路径，无默认落盘位置")
    if not Path(str(repo)).is_dir():
        return _base_receipt(sample=sample,
                             meaning="REPO_UNAVAILABLE_NOT_COVERAGE_ZERO",
                             default_chain_proven=False)
    if provider is None:
        if not os.environ.get("V6_LLM_API_KEY", ""):
            return _base_receipt(
                sample=sample,
                meaning="SUPPLY_UNAVAILABLE_NOT_COVERAGE_ZERO",
                default_chain_proven=False,
                note="V6_LLM_API_KEY 未注入；供给缺失不冒充覆盖 0")
        try:
            provider = make_candidate_provider("http", model)
        except (ValueError, OSError, RuntimeError) as exc:
            return _base_receipt(sample=sample,
                                 meaning=_failure_meaning(str(exc)),
                                 default_chain_proven=False,
                                 error=str(exc)[:400])

    try:
        cand = run_b_candidate(
            Path(str(repo)), str(sha), str(src), str(test), str(runner),
            provider, n_locations=int(n_locations),
            m_per_location=int(m_per_location), temperature=float(temperature),
            save_patches=str(patches_dir))
    except (ValueError, OSError, RuntimeError) as exc:
        return _base_receipt(sample=sample, meaning=_failure_meaning(str(exc)),
                             default_chain_proven=False, error=str(exc)[:400],
                             provider_stats=getattr(provider, "stats", {}))

    entries = list((cand.get("patches") or {}).get("files") or [])
    if not entries:
        return _base_receipt(
            sample=sample, meaning="NO_PATCH_EVIDENCE_NOT_COVERAGE_ZERO",
            default_chain_proven=False,
            b_candidate_summary=cand.get("summary"),
            provider_stats=getattr(provider, "stats", {}))
    try:
        eq = V.verify_all(Path(str(repo)), str(sha), str(src), str(suite),
                          str(runner), Path(str(patches_dir)), entries=entries)
    except (ValueError, OSError, RuntimeError) as exc:
        return _base_receipt(
            sample=sample, meaning="EQUIVALENCE_UNHEALTHY_NOT_COVERAGE_ZERO",
            default_chain_proven=False, error=str(exc)[:400],
            b_candidate_summary=cand.get("summary"),
            provider_stats=getattr(provider, "stats", {}))

    q = ReviewQueue(queue_path)
    packet = build_review_packet(cand, patches_dir=str(patches_dir))
    if packet["reviewable"] is not True:
        return _base_receipt(
            sample=sample, meaning="PACKET_NOT_REVIEWABLE_FAIL_CLOSED",
            default_chain_proven=False,
            reason=packet.get("not_reviewable_reason", ""),
            b_candidate_summary=cand.get("summary"),
            equivalence={"origin": eq.get("origin"),
                         "verdict_is_judgment": eq.get("verdict_is_judgment"),
                         "n_behavioral_match": eq.get("n_behavioral_match"),
                         "suspects": eq.get("suspects")})
    enq = q.add(packet)
    pid = str(enq["packet_id"])
    decision = q.auto_decide(pid, equivalence=eq)
    d_inner = dict(decision.get("decision") or {})
    review = {"packet_id": pid, "decision": d_inner.get("decision"),
              "decided_by": d_inner.get("decided_by"),
              "n_auto_approved": d_inner.get("n_auto_approved"),
              "n_auto_rejected": d_inner.get("n_auto_rejected")}
    eq_rec = {"origin": eq.get("origin"),
              "verdict_is_judgment": eq.get("verdict_is_judgment"),
              "n_behavioral_match": eq.get("n_behavioral_match"),
              "suspects": eq.get("suspects")}
    common = {"sample": sample, "review": review, "equivalence": eq_rec,
              "b_candidate_summary": cand.get("summary"),
              "provider_stats": getattr(provider, "stats", {})}
    #: 自动审阅未放行时绝不调 auto_merge（r283 auto_merge 会抛
    #: MERGE_NO_AUTO_APPROVE）⇒ 接线层 fail-closed，不合入不升 origin。
    if not (review["decision"] == "approve"
            and review["decided_by"] == "auto_rule"):
        return _base_receipt(
            **common, meaning="DEFAULT_CHAIN_REJECTED_NO_MERGE",
            default_chain_proven=False,
            note="自动审阅未放行，fail-closed 不合入不升 origin")
    merge = q.auto_merge(pid, patches_dir=str(patches_dir),
                         backup_dir=str(backup_dir), equivalence=eq)
    m = dict(merge.get("merge") or {})
    proven = str(m.get("meaning") or "") == "AUTO_MERGE_PROVEN"
    return _base_receipt(
        **common,
        meaning="DEFAULT_CHAIN_AUTO_MERGE_PROVEN" if proven
        else "DEFAULT_CHAIN_NO_PROOF",
        default_chain_proven=proven,
        idempotent_replay=bool(m.get("already_merged")),
        merge=m,
        note="默认链回执；4 例 B 显式通道既有 proven 不追认，按自己真跑结果记账")


def run_discover_b_repair(
    repo: Path, *, subdir: str = "boltons/", limit: int = 200,
    timeout: float = 8.0, runner: str = "", discoverer: Any = None,
    queue_path: str = "", backup_dir: str = "", patches_dir: str = "",
    suite: str = "tests/", provider: Any = None, model: str = "",
    n_locations: int = 5, m_per_location: int = 3,
    max_bugs: int = 0,
) -> Dict[str, Any]:
    """默认真仓链：发现 F2P 候选 → 逐条走 B 生成 + 自动审阅 + 自动合入验真。

    只读取 `candidates` 的 `sha`/`src`/`test_file`，绝不读 `gold`/`spec`
    进生成器 prompt；一条失败不影响其余（契约⑤：缺失不读成否定）。
    """
    from .defect_discovery import discover_candidates

    disc = (discoverer or discover_candidates)(
        Path(repo), subdir=subdir, limit=int(limit), timeout=float(timeout))
    cands = list(disc.get("candidates") or [])
    seen = set()
    todo = []
    for c in cands:
        key = (str(c.get("sha") or ""), str(c.get("src") or ""),
               str(c.get("test_file") or ""))
        if not all(key) or key in seen:
            continue
        seen.add(key)
        todo.append(c)
    if int(max_bugs) > 0:
        todo = todo[:int(max_bugs)]
    results: list[Dict[str, Any]] = []
    for c in todo:
        tag = str(c["sha"])[:7]
        pdir = str(Path(patches_dir) / tag) if patches_dir else ""
        bdir = str(Path(backup_dir) / tag) if backup_dir else ""
        try:
            row = run_default_chain_repair(
                Path(repo), str(c["sha"]), str(c["src"]),
                str(c["test_file"]), runner,
                queue_path=queue_path, backup_dir=bdir, patches_dir=pdir,
                suite=suite, provider=provider, model=model,
                n_locations=n_locations, m_per_location=m_per_location)
        except (ValueError, OSError, RuntimeError) as exc:
            row = _base_receipt(
                sample={"repo": str(repo), "sha": str(c["sha"]),
                        "src": str(c["src"]), "test": str(c["test_file"])},
                meaning="DEFAULT_CHAIN_ITEM_ERROR_NOT_COVERAGE_ZERO",
                default_chain_proven=False, error=str(exc)[:400])
        results.append(row)
    n_proven = sum(1 for r in results if r.get("default_chain_proven") is True)
    return _base_receipt(
        scan=disc.get("scan"), unknowns=disc.get("unknowns"),
        n_candidates=len(cands), n_unique_bugs=len(todo),
        n_proven=n_proven, n_not_proven=len(results) - n_proven,
        results=results,
        note="默认真仓链 B 接线；只按自己真跑 proven 记账，不追认 r281–r284 的 4 例")


__all__ = ["DEFAULT_CHAIN_ORIGIN", "DEFAULT_CHAIN_POLICY",
           "DEFAULT_CHAIN_BOUNDARY", "run_default_chain_repair",
           "run_discover_b_repair"]
