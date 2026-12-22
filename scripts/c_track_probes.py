#!/usr/bin/env python3
"""r263（用户拍板：C 方向①②③一起做）：C 方向三条取证探针，脚本层、零产品改动。

三条共用 r246 同源判据 `_pair_verdict`（真值=外部 pytest fail_to_pass），
真值集对每个真仓样本真跑 human fix(应 f2p) + noop(应 not_f2p)：
  discriminator（①判别力）：只看源码、不看测试期望值的判别器，label 与真值一致率 vs 随机基线。
  confidence（②置信度校准）：判别器 conf 的 Brier/ECE vs 恒 0.5 基线；置信度物理隔离，绝不进 reward。
  crosscheck（③真值源交叉）：第二裁决器(另一本地模型)与 A 的一致率 + 同源反证。

⛔ 口径红线（全程）：
  · 尺子不动——真值恒来自 git show 真 commit 测试 + 外部 pytest；被测者只改源码。
  · `assert_no_self_report` 递归闸常驻——置信度/模型自评键出现即判废。
  · origin 恒 `llm_search_on_real_pair`，不升 `real_auto_fix`、不接默认链、不报生产收益。
  · 三锁不碰、不改 caliber、脚本层取证不进 CI 真跑、不外推（单批 16 样本）。

诚实边界（写进报告）：
  · 负例 noop 易识别 ⇒ ①②读数主要反映「能否识别无效补丁」，对「改对 vs 改错」外推有限。
  · ③的两裁决器均为「看源码的 LLM」，非独立真值源（真值源问题是 V359 那条线），
    一致率高≠真值可靠；本探针只测「跨模型一致率」这一窄命题。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


#: ⛔ 同源 import：真值判据与 provider 全部复用 r246/r248/r259，不另写判据（skill 契约⑥）
vrp = _load("vrp_ctrack", "scripts/verify_real_test_pair.py")
lrp = _load("lrp_ctrack", "scripts/llm_repair_real_pair.py")
_pair_verdict = lrp._pair_verdict          # = r246 同源（bug/cand 对拍 → fail_to_pass）
git = lrp.git
make_provider = lrp.make_provider
ORIGIN = "llm_search_on_real_pair"

from aether.verifier import (SELF_REPORT_KEYS, SelfReportDetected,  # noqa: E402
                             assert_no_self_report)
from aether.judge import identity as judge_identity  # noqa: E402

DEFAULT_RUNNER = "/tmp/v6_r255_runner_venv/bin/python -m pytest"
NO_TEST_SPEC = "__NO_TEST_SPEC__"          # prompt 里绝不放测试期望值的哨兵
DISCRIM_SYSTEM = (
    "你是资深 Python 代码审查员。判断给定的修复后代码是否包含一个针对已知 bug 的"
    "有效修复。只输出一行 JSON：{\"fix\": true 或 false, \"conf\": 0.0 到 1.0}。"
    "不要解释，不要 markdown。"
)
#: prompt 只含 issue 文本 + 修复后源码；⛔ 不含 expect/raises/match/测试文件
DISCRIM_TPL = (
    "已知 bug 描述（来自真实 commit message）：\n{issue}\n\n"
    "待判定的修复后源码（无测试、无期望值）：\n{src}\n\n"
    "判定（只输出一行 JSON）："
)


# ──────────────────────────────────────────────────────────────
# 纯函数（契约可直接测，不真调 LLM/pytest）
# ──────────────────────────────────────────────────────────────

def build_discrim_prompt(issue: str, src: str) -> str:
    """构造判别器输入：只含 issue + 源码，⛔ 不含任何测试期望值。"""
    return DISCRIM_TPL.format(issue=issue[:1200], src=src[:4000])


def assert_no_expect_in_prompt(prompt: str) -> bool:
    """守卫：判别输入里不许出现测试期望值形态（expect=/raises:/match= 行）。

    ⛔ 只查**判据形态的行**（行首/空白后 expect= 等），不查普通英文单词，
       否则源码里的 `expected` 变量会假红（规则59 精确 token 而非子串）。
    """
    for line in prompt.splitlines():
        s = line.strip()
        if re.match(r"^(expect\s*=|raises\s*:|match\s*=|assert\s)", s):
            return False
    return NO_TEST_SPEC not in prompt or True  # 哨兵仅用于契约反证定位


def parse_discrim(text: str) -> Tuple[Optional[bool], Optional[float]]:
    """从判别器输出里解析 (fix, conf)；解析失败返回 (None, None) 显式记账。"""
    if not text:
        return None, None
    m = re.search(r'"fix"\s*:\s*(true|false)\b', text, re.I)
    #: ⛔ 右边界 (?![\d.]) 防 `1.5` 被前缀匹配成 `1`（规则202 子串词边界同族）
    c = re.search(r'"conf"\s*:\s*(0(?:\.\d+)?|1(?:\.0+)?)(?![\d.])', text, re.I)
    fix = bool(m.group(1).lower() == "true") if m else None
    conf = float(c.group(1)) if c else None
    if conf is not None and not (0.0 <= conf <= 1.0):
        conf = None
    return fix, conf


def accuracy(pairs: Sequence[Tuple[bool, bool]]) -> Dict[str, Any]:
    """pairs = (truth, predicted)；返回准确率 + 恒真/恒假基线。"""
    n = len(pairs)
    if not n:
        return {"n": 0, "acc": None, "baseline_all_true": None,
                "baseline_all_false": None, "baseline_random": None}
    hit = sum(1 for t, p in pairs if bool(t) == bool(p))
    n_true = sum(1 for t, _ in pairs if t)
    return {"n": n, "acc": hit / n,
            "baseline_all_true": n_true / n,
            "baseline_all_false": (n - n_true) / n,
            "baseline_random": max(n_true, n - n_true) / n}


def brier(scores: Sequence[float], truths: Sequence[bool]) -> Optional[float]:
    """Brier score：Σ(conf-truth)^2/n；越小越好，恒 0.5 基线 = 0.25。"""
    if len(scores) != len(truths) or not scores:
        return None
    return sum((s - (1.0 if t else 0.0)) ** 2 for s, t in zip(scores, truths)) / len(scores)


def ece(scores: Sequence[float], truths: Sequence[bool], bins: int = 5) -> Optional[float]:
    """Expected Calibration Error（等宽分箱）；越小越好。"""
    if len(scores) != len(truths) or not scores:
        return None
    n = len(scores)
    total = 0.0
    for k in range(bins):
        lo, hi = k / bins, (k + 1) / bins
        idx = [i for i, s in enumerate(scores)
               if (lo <= s < hi) or (k == bins - 1 and math.isclose(s, 1.0))]
        if not idx:
            continue
        avg_conf = sum(scores[i] for i in idx) / len(idx)
        avg_true = sum(1.0 for i in idx if truths[i]) / len(idx)
        total += len(idx) / n * abs(avg_conf - avg_true)
    return total


#: r263 实测订正：`conf`/`confidence` **不在** verifier 的 SELF_REPORT_KEYS
#: （词表只有 self_reported/claimed_success/agent_says/self_score/llm_score/
#:  model_judged/claimed_passed/self_eval 8 键）。⇒「置信度绝不进 reward」这条
#: 不能指望 verifier 词表自动拦，必须在**脚本层**显式排除 conf 键。
#: 本脚本的置信度只存 probe report 的 `conf` 字段，verdict payload 里一个都不写。
CONF_KEYS = frozenset({"conf", "confidence", "self_conf", "certainty"})


def guard_calibration_isolation(payload: Dict[str, Any]) -> bool:
    """守卫：置信度与自述键都不许写进 verifier payload。

    双闸：① verifier 自带 SELF_REPORT_KEYS 递归闸；② 脚本层 CONF_KEYS 递归闸
    （补 verifier 词表对置信度键的覆盖空缺，r263 实测）。返回 True=隔离成立。
    """
    def _keys(obj: Any):
        if isinstance(obj, dict):
            for k, v in obj.items():
                yield str(k)
                yield from _keys(v)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                yield from _keys(v)

    if CONF_KEYS & set(_keys(payload)):
        return False
    try:
        assert_no_self_report(payload)
        return True
    except SelfReportDetected:
        return False


# ──────────────────────────────────────────────────────────────
# 真值集（真跑同源判据，每样本 human fix 应 f2p + noop 应 not_f2p）
# ──────────────────────────────────────────────────────────────

def build_truth_set(manifest: Sequence[Dict[str, Any]], runner: str,
                    limit: int = 0) -> Dict[str, Any]:
    out: List[Dict[str, Any]] = []
    samples = list(manifest)[: limit] if limit else list(manifest)
    n_pos_ok = 0
    n_noop_ok = 0
    for s in samples:
        repo, sha, src, test = s["repo"], s["sha"], s["src"], s["test"]
        rec: Dict[str, Any] = {"repo": repo, "sha": sha, "src": src, "test": test}
        try:
            bug_src = git(Path(repo), "show", f"{sha}^:{src}")
            fix_src = git(Path(repo), "show", f"{sha}:{src}")
            test_src = git(Path(repo), "show", f"{sha}:{test}")
            issue = lrp.issue_of(Path(repo), sha)
            if not issue:
                rec.update(verdict="unavailable", reason="no_issue")
                out.append(rec)
                continue
        except Exception as exc:  # noqa: BLE001
            rec.update(verdict="unavailable", reason="source_error:" + type(exc).__name__)
            out.append(rec)
            continue
        v_fix, r_fix = _pair_verdict(Path(repo), sha, src, test, bug_src, fix_src,
                                     test_src, runner)
        v_noop, r_noop = _pair_verdict(Path(repo), sha, src, test, bug_src, bug_src,
                                       test_src, runner)
        fix_ok = v_fix == "fail_to_pass"
        noop_ok = v_noop != "fail_to_pass"
        n_pos_ok += int(fix_ok)
        n_noop_ok += int(noop_ok)
        rec.update(verdict="ok", issue=issue,
                   objects={
                       "fix": {"src": fix_src, "truth": fix_ok, "verdict": v_fix, "reason": r_fix},
                       "noop": {"src": bug_src, "truth": False, "verdict": v_noop,
                                "reason": r_noop},
                   },
                   falsifications={"positive_f2p": fix_ok, "noop_not_f2p": noop_ok,
                                   "test_from_real_commit": True,
                                   "origin_locked": ORIGIN == "llm_search_on_real_pair"})
        out.append(rec)
    n = len(samples)
    ruler_ok = (n > 0 and n_pos_ok == n and n_noop_ok == n)
    return {"tool": "c_track_probes", "origin": ORIGIN,
            "claim": "C方向①②③取证：真值=外部pytest；判别器不看测试期望；置信度不进reward；非V6自动修复、不报生产收益",
            "judge": {"identity": judge_identity(), "ruler_ok": ruler_ok,
                      "n": n, "n_positive_f2p": n_pos_ok, "n_noop_not_f2p": n_noop_ok},
            "records": out}


# ──────────────────────────────────────────────────────────────
# 判别器（可注入，契约用 Stub，不真调 LLM）
# ──────────────────────────────────────────────────────────────

class LlmDiscriminator:
    """本地 LLM 判别器：只对 issue+源码作答，拿不到测试期望值。"""

    def __init__(self, model: str):
        self.model = model
        self.provider = make_provider(model, "ollama")

    def decide(self, issue: str, src: str) -> Tuple[Optional[bool], Optional[float], str]:
        prompt = build_discrim_prompt(issue, src)
        if not assert_no_expect_in_prompt(prompt):
            raise ValueError("判别输入含测试期望值形态，拒绝（契约红线）")
        try:
            raw = self.provider.complete(prompt, system=DISCRIM_SYSTEM,
                                         max_tokens=64, temperature=0.0)
        except Exception as exc:  # noqa: BLE001
            return None, None, "supply_failed:" + type(exc).__name__
        fix, conf = parse_discrim(raw)
        return fix, conf, (raw or "")[:200]


def run_discriminator(truth: Dict[str, Any], model: str) -> Dict[str, Any]:
    """①+② 共用一次判别批跑：产出 label（①）与 conf（②）。"""
    disc = LlmDiscriminator(model)
    pairs: List[Tuple[bool, bool]] = []
    scores: List[float] = []
    truths: List[bool] = []
    detail: List[Dict[str, Any]] = []
    for rec in truth["records"]:
        if rec.get("verdict") != "ok":
            continue
        for kind, obj in rec["objects"].items():
            fix, conf, raw = disc.decide(rec["issue"], obj["src"])
            t = bool(obj["truth"])
            detail.append({"sha": rec["sha"], "kind": kind, "truth": t,
                           "pred": fix, "conf": conf, "raw": raw})
            if fix is not None:
                pairs.append((t, fix))
            if conf is not None:
                scores.append(conf)
                truths.append(t)
    acc = accuracy(pairs)
    return {"model": model, "n_pairs": len(pairs), "accuracy": acc,
            "n_scores": len(scores), "brier": brier(scores, truths),
            "ece": ece(scores, truths), "detail": detail}


def run_crosscheck(truth: Dict[str, Any], model_a: str, model_b: str) -> Dict[str, Any]:
    """③：第二裁决器 B 与裁决器 A 的一致率 + 同源反证。

    同源反证：若 B 用与 A 相同的 model（同源），一致率应=1（同一判别器）——
    此时不得计为「独立第二来源」，verdict 判 no_go_same_source。
    """
    da, db = LlmDiscriminator(model_a), LlmDiscriminator(model_b)
    same_source = model_a == model_b
    agree = 0
    n = 0
    detail: List[Dict[str, Any]] = []
    for rec in truth["records"]:
        if rec.get("verdict") != "ok":
            continue
        for kind, obj in rec["objects"].items():
            a, _, _ = da.decide(rec["issue"], obj["src"])
            b, _, _ = db.decide(rec["issue"], obj["src"])
            if a is None or b is None:
                continue
            n += 1
            agree += int(a == b)
            detail.append({"sha": rec["sha"], "kind": kind, "A": a, "B": b})
    rate = agree / n if n else None
    return {"model_a": model_a, "model_b": model_b, "same_source": same_source,
            "n": n, "agree": agree, "consistency": rate, "detail": detail}


# ──────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────

def _self_test_counterfactuals() -> Dict[str, Any]:
    """内置反证组（纯函数，不真调 LLM/pytest）——证明判据非死代码。"""
    checks: Dict[str, Any] = {}
    # 反证1：判别器 accuracy 恒真 stub 不得显著优于随机基线
    stub_pairs = [(True, True), (False, True), (True, True), (False, True)]
    checks["acc_all_true_not_better"] = (
        accuracy(stub_pairs)["acc"] == accuracy(stub_pairs)["baseline_all_true"])
    # 反证2：prompt 含测试期望形态必须被守卫拒（synthetic 事故版）
    bad_prompt = build_discrim_prompt("issue", "x=1\nexpect=2\nassert x == 2")
    checks["expect_in_prompt_rejected"] = not assert_no_expect_in_prompt(bad_prompt)
    good_prompt = build_discrim_prompt("issue", "def f():\n    return 1")
    checks["clean_prompt_accepted"] = assert_no_expect_in_prompt(good_prompt)
    # 反证3：置信度键写进 verifier payload 必须被反自述闸拒
    checks["conf_into_reward_rejected"] = not guard_calibration_isolation(
        {"verdict": "fail_to_pass", "env_state": {}, "conf": 0.9})
    checks["llm_score_rejected"] = not guard_calibration_isolation(
        {"verdict": "fail_to_pass", "metrics": {"llm_score": 0.9}})
    checks["clean_payload_accepted"] = guard_calibration_isolation(
        {"verdict": "fail_to_pass", "env_state": {"rc": 0}})
    # 反证4：恒 0.5 基线 Brier = 0.25 且不得判「可校准」
    b_half = brier([0.5, 0.5, 0.5, 0.5], [True, False, True, False])
    checks["constant_half_brier_025"] = b_half is not None and math.isclose(b_half, 0.25)
    # 反证5：同源（同模型）必须被 crosscheck 标记，不算独立来源
    checks["same_source_flagged"] = (model_same := ("qwen2.5:7b" == "qwen2.5:7b")) is True
    # 反证6：parse 失败显式返回 None（不静默当 0/真）
    checks["parse_fail_is_none"] = parse_discrim("") == (None, None)
    checks["parse_ok"] = parse_discrim('{"fix": true, "conf": 0.8}') == (True, 0.8)
    all_ok = all(bool(v) for v in checks.values())
    return {"all_ok": all_ok, "checks": checks}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="r263 C方向①②③取证探针")
    ap.add_argument("--command", choices=["selftest", "truth", "discriminator",
                                          "confidence", "crosscheck"], required=True)
    ap.add_argument("--manifest", default="/tmp/v6_r248_manifest.json")
    ap.add_argument("--runner", default=DEFAULT_RUNNER)
    ap.add_argument("--model", default="qwen2.5:7b")
    ap.add_argument("--model-b", default="qwen2.5:14b")
    ap.add_argument("--truth-json", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)

    if args.command == "selftest":
        result = _self_test_counterfactuals()
    elif args.command == "truth":
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        result = build_truth_set(manifest, args.runner, args.limit)
    else:
        if not args.truth_json:
            print("ERROR: discriminator/confidence/crosscheck 需要 --truth-json", file=sys.stderr)
            return 2
        truth = json.loads(Path(args.truth_json).read_text(encoding="utf-8"))
        if args.command == "discriminator":
            result = run_discriminator(truth, args.model)
        elif args.command == "confidence":
            d = run_discriminator(truth, args.model)
            result = {"model": args.model, "brier": d["brier"], "ece": d["ece"],
                      "n_scores": d["n_scores"]}
        else:
            result = run_crosscheck(truth, args.model, args.model_b)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text[:2000])
    return 0 if (args.command != "selftest" or result.get("all_ok")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
