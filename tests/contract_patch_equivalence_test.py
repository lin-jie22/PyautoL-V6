#!/usr/bin/env python3
"""契约 · r279（② 独立差分 verifier：行为等价抽检，只产重排信号不做裁决）。

守住四条边界：
  1. 不做裁决：`verdict`/`differential_ok`/`differential_evidence`/`n_f2p`
     一格不让，输出 `verdict_is_judgment=False`、`rows_unchanged=True`；
  2. 不喂生成侧：`--save-patches` 默认 off，落盘只发生在裁决之后；
  3. 真区分力：合成全等价 vs 新增失败候选必须给出不同 adjustment 与 suspects；
  4. 不接默认链/CI，`81dd4c40` 与 packaging 零依赖不动。
"""
from __future__ import annotations

import hashlib
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SUPPORTED_MODES = ("default",)
FAILS: list[str] = []


def ck(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'} {name} {detail if not ok else ''}")
    if not ok:
        FAILS.append(name)


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


E = _load("eq_contract", "scripts/verify_patch_equivalence.py")
PY = sys.executable
eq_src = (ROOT / "scripts" / "verify_patch_equivalence.py").read_text(encoding="utf-8")
bc_src = (ROOT / "aether" / "b_candidate.py").read_text(encoding="utf-8")
cli_src = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")

REF = {"rc": 0, "n_pass": 100, "n_fail": 0, "n_error": 0, "collect_err": False}
GOOD = {"rc": 0, "n_pass": 100, "n_fail": 0, "n_error": 0, "collect_err": False}
BAD = {"rc": 1, "n_pass": 98, "n_fail": 2, "n_error": 0, "collect_err": False}
COLL = {"rc": -1, "n_pass": 0, "n_fail": 0, "n_error": 0, "collect_err": True}
ROWS = [{"rank": 1, "location": "L01", "verdict": "fail_to_pass"},
        {"rank": 2, "location": "L02", "verdict": "fail_to_pass"},
        {"rank": 3, "location": "L03", "verdict": "not_f2p"}]

print("=== E 纯函数区分力 ===")
c_good = E.compare_runs(REF, GOOD)
c_bad = E.compare_runs(REF, BAD)
c_coll = E.compare_runs(REF, COLL)
ck("E1 全等价判定 match=True/extra=0",
   c_good["behavioral_match"] and c_good["extra_failures"] == 0)
ck("E2 新增失败判定 match=False/extra=2",
   (not c_bad["behavioral_match"]) and c_bad["extra_failures"] == 2)
ck("E3 collect_error fail-closed",
   (not c_coll["behavioral_match"]) and c_coll["collect_error"]
   and c_coll["extra_failures"] == -1)
adj = E.equivalence_adjustment(ROWS, {1: c_good, 2: c_bad, 3: c_coll})
ck("E4 重排分有区分力（+1 / 负分 / 未验 0）",
   [a["rank_adjustment"] for a in adj["adjustments"]] == [1, -3, 0])
ck("E5 suspects 只列过闸却行为偏离的 rank", adj["suspects"] == [2])
ck("E6 裁决行零改动", adj["rows_unchanged"]
   and '"rows_unchanged": out_rows == list(rows)' in eq_src)
ck("E7 显式声明不做裁决", adj["judgment_fields_untouched"]
   and adj["verdict_is_judgment"] is False
   and E.ORIGIN == "r279_equivalence_rerank_only")
adj_all_good = E.equivalence_adjustment(ROWS, {1: c_good, 2: c_good})
ck("E8 反证：全等价时 suspects 清空（非恒真）", adj_all_good["suspects"] == [])

print("=== P r299 收集错假阳反证（量具侧，判据零改） ===")
# 真实 r298 attrs 全套输出形态：SKIPPED 行含 `No module named`，但用例已跑完。
REAL_SKIP = ("SKIPPED [1] tests/test_3rd_party.py:14: could not import "
             "'cloudpickle': No module named 'cloudpickle'\n"
             "5 failed, 1207 passed, 6 skipped, 1 xfailed, 60 errors in 5.39s\n")
p_skip = E.parse_equivalence_run(REAL_SKIP, 1)
ck("P1 SKIPPED/异常文本含 No module named 不误判收集错",
   (not p_skip["collect_err"]) and p_skip["n_pass"] == 1207
   and p_skip["n_fail"] == 5 and p_skip["n_error"] == 60)
p_good = E.compare_runs(p_skip, p_skip)
ck("P2 严格解析后跑完的等价候选能判 match（非恒 unverified）",
   p_good["behavioral_match"] and not p_good["collect_error"]
   and E.equivalence_adjustment(ROWS, {1: p_good})["adjustments"][0]["rank_adjustment"] == 1)
p_coll = E.parse_equivalence_run("ERROR collecting tests/test_x.py\n"
                                 "ImportError while importing test module\n", 2)
ck("P3 真 ERROR collecting 仍 fail-closed 判收集错",
   p_coll["collect_err"] and E.compare_runs(REF, p_coll)["collect_error"])
p_noline = E.parse_equivalence_run("usage: pytest: error: unrecognized arguments\n", 4)
ck("P4 无汇总行且 pytest 用法/收集错误码仍判收集错", p_noline["collect_err"])
ck("P5 本脚本仅收紧量具解析，判据脚本与三锁零改",
   "vrp._run_pytest" not in eq_src
   and "parse_equivalence_run" in eq_src
   and hashlib.sha256((ROOT / "aether" / "agent.py").read_bytes())
   .hexdigest().startswith("81dd4c40"))

print("=== S 落盘口与隔离 ===")
help_txt = subprocess.run([PY, "-m", "aether.cli", "b-repair", "--help"],
                          cwd=str(ROOT), capture_output=True, text=True).stdout
ck("S1 --save-patches 默认 off",
   "--save-patches" in help_txt
   and 'br.add_argument("--save-patches", default="",' in cli_src
   and 'save_patches: str = ""' in bc_src)
ck("S2 patches 字段仅在显式落盘时写入",
   "if save_patches:\n        pdir = Path(save_patches)" in bc_src
   and 'rec["patches"]' in bc_src)
ck("S3 候选与 human fix 独立落盘",
   '"HUMAN_FIX.py"' in bc_src and '"BUG_SRC.py"' in bc_src
   and '(pdir / fname).write_text(r["cand_full"]' in bc_src)
ck("S4 产物键不掺裁决字段",
   '"oracle_fed_to_generator": False,\n                          "note":'
   in bc_src and '"verdict_is_judgment": False' in eq_src)
wf_src = "\n".join(p.read_text(encoding="utf-8")
                   for p in (ROOT / ".github" / "workflows").glob("*.yml"))
ck("S5 不接 evolve/discover 默认链与 CI",
   "save_patches" not in (ROOT / "aether" / "evolution.py").read_text(encoding="utf-8")
   and "save_patches" not in (ROOT / "aether" / "discover.py").read_text(encoding="utf-8")
   and "verify_patch_equivalence" not in wf_src)
ck("S6 agent.py 81dd4c40 与 packaging 零依赖未动",
   hashlib.sha256((ROOT / "aether" / "agent.py").read_bytes())
   .hexdigest().startswith("81dd4c40")
   and "dependencies = []" in (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
r_static = subprocess.run([PY, "scripts/verify_patch_equivalence.py", "--static"],
                          cwd=str(ROOT), capture_output=True, text=True)
try:
    d_static = __import__("json").loads(r_static.stdout)
except Exception:
    d_static = {}
ck("S7 --static 自检真跑有牙",
   r_static.returncode == 0 and d_static.get("suspects") == [2]
   and d_static.get("verdict_is_judgment") is False)
r_fail = subprocess.run(
    [PY, "scripts/verify_patch_equivalence.py", "--repo", "/tmp/realrepo/boltons"],
    cwd=str(ROOT), capture_output=True, text=True)
ck("S8 缺必填参数 fail-closed", r_fail.returncode != 0)

print("=" * 66)
if FAILS:
    print(f"❌ {len(FAILS)} 项失败：{FAILS}")
    raise SystemExit(1)
print("✅ ② 独立差分 verifier 契约全部通过")
