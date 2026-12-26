#!/usr/bin/env python3
"""契约 · r278（① 执行反馈迭代：pytest 失败信号回灌生成器，默认 off）。

守住四条不可漂的边界：
  1. 默认 off：`refine_rounds=0` 与 r275 逐行同口径，不改任何既有读数；
  2. 判据零改：反馈文本只进生成 prompt，verdict 100% 由 `M.score_and_rank`
     → `M.differential_score` → r246 `_classify_pair` 裁定；
  3. 不喂 oracle：prompt 只含 issue + 原始片段 + 上轮自己的片段 + pytest 失败信号，
     不含 fix diff / 测试源码 / 正对照；
  4. 可移植与 fail-closed：反馈抹掉机器路径并截断，无反馈不重走同路径。

反证（落盘篡改后恢复，见 r278 报告）：改动默认开关 / 反馈进裁决 /
喂 gold / 默认链接线 ⇒ 对应 ck 真转红。
"""
from __future__ import annotations

import hashlib
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aether import cli  # noqa: E402
from aether.b_candidate import (  # noqa: E402
    ORIGIN, REFINE_SYSTEM, _refine_one, build_refine_prompt, refine_ranked,
    run_pytest_feedback, sanitize_feedback,
)

SPEC = importlib.util.spec_from_file_location(
    "b_refine_multiloc", ROOT / "scripts" / "llm_multiloc_probe.py")
M = importlib.util.module_from_spec(SPEC)  # type: ignore[arg-type]
SPEC.loader.exec_module(M)  # type: ignore[union-attr]

SUPPORTED_MODES = ("default",)
FAILS: list[str] = []
PY = sys.executable


def ck(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'} {name} {detail if not ok else ''}")
    if not ok:
        FAILS.append(name)


class _Provider:
    def __init__(self, out: str):
        self.out = out
        self.prompts: list[str] = []
        self.systems: list[str] = []

    def complete(self, prompt: str, *, system: str = "", **kw):
        self.prompts.append(prompt)
        self.systems.append(system)
        return self.out


SNIP = "def f(x):\n    return x\n"
BUG_FULL = "def f(x):\n    return x\n\n\ndef g():\n    return 1\n"
LOC = {"id": "L01", "qualname": "f", "line_start": 1, "line_end": 2,
       "snippet": SNIP, "first_line": "def f(x):"}
ISSUE = "f should return x + 1 when x is positive"
FAIL_OUT = ("FAILED tests/test_x.py::test_f - AssertionError\n"
            "E   AssertionError: assert 1 == 2\n"
            f"E   at {Path.home()}/proj/tests/test_x.py:12\n")

B_OK = {"rc": 1, "n_pass": 9, "n_fail": 1, "n_error": 0, "collect_err": False}
F_OK = {"rc": 0, "n_pass": 10, "n_fail": 0, "n_error": 0, "collect_err": False}
F_BAD = {"rc": 1, "n_pass": 9, "n_fail": 1, "n_error": 0, "collect_err": False}


def _runner_for(fix_blob: str):
    def _run(cand_full: str):
        return (B_OK, F_OK if fix_blob in cand_full else F_BAD)
    return _run


def _seed_cand(blob: str, rank: int = 1) -> dict:
    return {"location": "L01", "qualname": "f", "sample": 0, "shape_ok": True,
            "shape_reason": "ok", "cand_full": "def f(x):\n    return x - 1\n",
            "round": 0, "parent_rank": 0, "rank": rank, "selected": rank == 1,
            "verdict": "not_f2p", "reason": "fix_also_fail",
            "differential_ok": False, "differential_evidence": 0}


GOOD_FIX = "def f(x):\n    return x + 1\n"

print("=== A 反馈文本：只提失败信号、抹路径、不产判定 ===")
san = sanitize_feedback(FAIL_OUT, trees=(Path("/tmp/v6_tree_probe"),))
ck("A1 抹掉家目录与机器路径", "<home>" not in san and "/Users/" not in san
   and "<path>" in san, san)
ck("A2 只保留失败信号行", "FAILED" in san and "AssertionError" in san
   and "at <path>:12" in san)
ck("A3 有界截断 <=1200", len(sanitize_feedback("E boom\n" * 500)) <= 1200)
tail = sanitize_feedback(f"line\n{Path.home()}/x.py tail", trees=())
ck("A4 无失败信号时取尾部且仍抹路径",
   "/Users/" not in tail and "<path>" in tail, tail)
fb_src = (ROOT / "aether" / "b_candidate.py").read_text(encoding="utf-8")
ck("A5 run_pytest_feedback 不返回判定字段",
   "return sanitize_feedback(" in fb_src
   and "def run_pytest_feedback" in fb_src
   and "verdict" not in fb_src.split("def run_pytest_feedback", 1)[1]
                              .split("def build_refine_prompt", 1)[0])

print("=== B prompt 安全：只喂失败信号，不喂 gold/测试源码 ===")
p = build_refine_prompt(ISSUE, SNIP, "def f(x):\n    return x - 1\n", "E assert 1 == 2")
ck("B1 含 issue / 原始片段 / 上轮片段 / 失败信号",
   all(x in p for x in (ISSUE, SNIP, "return x - 1", "E assert 1 == 2")))
ck("B2 不含 gold / 测试源码 / 正对照",
   not any(x in p for x in ("CONTROL", "human_fix", "GOLD_SENTINEL",
                            "def test_", "=== 测试源码 ===")))
ck("B3 反思系统提示禁止解释与 markdown",
   "只输出修复后的 Python 代码" in REFINE_SYSTEM
   and "markdown" in REFINE_SYSTEM)

prov = _Provider(GOOD_FIX)
row = _refine_one(ISSUE, LOC, "def f(x):\n    return x - 1\n", "E assert 1 == 2",
                  prov, BUG_FULL, round_idx=1, parent_rank=1, temperature=0.7)
ck("B4 真修复输出映射回全源码且带轮次溯源",
   row["shape_ok"] and row["cand_full"] == BUG_FULL.replace(SNIP, GOOD_FIX)
   and row["round"] == 1 and row["parent_rank"] == 1)
ck("B7 反思行带 prompt_len/out_len 取证（空输出可归因）",
   row["prompt_len"] == len(prov.prompts[0]) and row["out_len"] == len(GOOD_FIX))
ck("B5 上轮片段与失败信号确已进 prompt",
   "E assert 1 == 2" in prov.prompts[0]
   and "return x - 1" in prov.prompts[0])
prov_bad = _Provider("def f(x):\n    return @@@\n")
row_bad = _refine_one(ISSUE, LOC, SNIP, "E assert", prov_bad, BUG_FULL,
                      round_idx=1, parent_rank=1, temperature=0.7)
ck("B6 语法错误 fail-closed 标 syntax_error",
   (not row_bad["shape_ok"]) and row_bad["shape_reason"] == "syntax_error")

print("=== C 编排有牙 + 裁决分离 ===")
c0 = [_seed_cand("never")]
r0 = M.score_and_rank(c0, _runner_for("return x + 1"))
r_off, c_off, t_off = refine_ranked(
    r0, c0, runner_fn=_runner_for("return x + 1"),
    feedback_fn=lambda s: "E fail", make_row_fn=lambda s, fb, rd: None,
    rounds=0, top_k=2)
ck("C1 rounds=0 逐行不变、trace 空",
   r_off == r0 and c_off == c0 and t_off == [])
# 合成有牙臂：make_row_fn 在见到失败信号后产出真修复候选
def _make_good(seed, fb, rd):
    assert "E fail" in fb
    return {"location": "L01", "qualname": "f", "sample": rd,
            "shape_ok": True, "cand_full": GOOD_FIX + "\n\ndef g():\n    return 1\n",
            "round": rd, "parent_rank": seed["rank"]}

r1, c1, t1 = refine_ranked(
    r0, c0, runner_fn=_runner_for("return x + 1"),
    feedback_fn=lambda s: "E fail", make_row_fn=_make_good,
    rounds=1, top_k=2)
ck("C3 有牙：首轮 0 f2p → 反思后 1 f2p 且 top1=fail_to_pass",
   sum(1 for x in r1 if x["verdict"] == "fail_to_pass") == 1
   and r1[0]["verdict"] == "fail_to_pass"
   and t1[0]["n_f2p_total"] == 1)
ck("C4 trace 字段齐全",
   all(k in t1[0] for k in ("round", "n_seeds", "n_feedback_nonempty",
                            "n_generated", "n_shape_ok", "n_f2p_total",
                            "top1_verdict")))
r_poison, _, _ = refine_ranked(
    r0, c0, runner_fn=_runner_for("return x + 1"),
    feedback_fn=lambda s: "E fail\nGOLD_SENTINEL=def f(x): return x + 1",
    make_row_fn=_make_good, rounds=1, top_k=2)
ck("C5 反馈文本污染不改裁决（反馈只进 prompt 不进判据）",
   [(x["verdict"], x["differential_ok"]) for x in r_poison]
   == [(x["verdict"], x["differential_ok"]) for x in r1])
r_nofb, c_nofb, t_nofb = refine_ranked(
    r0, c0, runner_fn=_runner_for("return x + 1"),
    feedback_fn=lambda s: "", make_row_fn=_make_good, rounds=2, top_k=2)
ck("C6 无反馈不产新候选、逐行不变（fail-closed、不重走同路径）",
   r_nofb == r0 and len(c_nofb) == len(c0)
   and all(x["n_generated"] == 0 for x in t_nofb))
r_badrow, _, t_badrow = refine_ranked(
    r0, c0, runner_fn=_runner_for("return x + 1"),
    feedback_fn=lambda s: "E fail",
    make_row_fn=lambda s, fb, rd: {"location": "L01", "qualname": "f",
                                   "sample": rd, "shape_ok": False,
                                   "shape_reason": "syntax_error",
                                   "cand_full": "", "round": rd},
    rounds=1, top_k=2)
ck("C7 形状非法反思候选不增加 f2p",
   sum(1 for x in r_badrow if x["verdict"] == "fail_to_pass") == 0
   and t_badrow[0]["n_shape_ok"] == 0)
try:
    refine_ranked(r0, c0, runner_fn=_runner_for("x"), feedback_fn=lambda s: "",
                  make_row_fn=lambda s, fb, rd: None, rounds=3, top_k=1)
    ck("C8 轮次越界 fail-closed", False)
except ValueError:
    ck("C8 轮次越界 fail-closed", True)
ck("C9 每轮合并仍走 M.score_and_rank 唯一裁决",
   "M.score_and_rank(rows, runner_fn)" in fb_src)

print("=== D 生产接线与红线 ===")
help_txt = subprocess.run([PY, "-m", "aether.cli", "b-repair", "--help"],
                          cwd=str(ROOT), capture_output=True, text=True).stdout
cli_src = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")
ck("D1 --refine-rounds 默认 0、--refine-top-k 默认 2",
   "--refine-rounds" in help_txt and "--refine-top-k" in help_txt
   and 'br.add_argument("--refine-rounds", default="0",' in cli_src
   and 'br.add_argument("--refine-top-k", default="2",' in cli_src
   and "refine_rounds: int = 0" in fb_src)
ck("D2 cmd_b_repair 显式传 refine 参数（默认 off）",
   'refine_rounds=int(getattr(args, "refine_rounds", 0) or 0)' in cli_src
   and 'refine_top_k=int(getattr(args, "refine_top_k", 2) or 2)' in cli_src)
ck("D3 产物 origin 恒定、反馈不参与裁决显式声明",
   ORIGIN == "r275_b_external_candidate"
   and '"feedback_is_verdict": False' in fb_src
   and '"oracle_fed_to_generator": False' in fb_src)
ck("D4 默认链/CI 零接线（仅 b-repair 段出现）",
   "refine_rounds" in cli_src
   and "refine_rounds" not in cli_src.split("def cmd_evolve", 1)[-1]
   and "refine_rounds" not in (ROOT / "aether" / "evolution.py")
                              .read_text(encoding="utf-8"))
ck("D5 agent.py 81dd4c40 钉死未动",
   hashlib.sha256((ROOT / "aether" / "agent.py").read_bytes())
   .hexdigest().startswith("81dd4c40"))
ck("D6 packaging 零依赖未动",
   "dependencies = []" in (ROOT / "pyproject.toml").read_text(encoding="utf-8"))

print("=" * 66)
if FAILS:
    print(f"❌ {len(FAILS)} 项失败：{FAILS}")
    raise SystemExit(1)
print("✅ ① 执行反馈迭代契约全部通过")
