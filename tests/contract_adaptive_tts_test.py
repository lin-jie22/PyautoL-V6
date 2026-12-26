#!/usr/bin/env python3
"""契约 · r280（③ 自适应 TTS：按定位不确定性追加互异位置，默认 off）。

守住四条边界：
  1. 只扩互异位置 N，绝不扩同点 M（r256 同点重采样不增覆盖）；
  2. 默认 fixed 与 r275–r279 逐字段同口径；
  3. 追加位置受目录剩余与候选总预算双重约束，fail-closed；
  4. 判据/caliber/`81dd4c40`/r250 三锁零改，不接 evolve/discover 默认链与 CI。
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aether.b_candidate import (  # noqa: E402
    adaptive_extra_locations, sample_more_locations,
)

SUPPORTED_MODES = ("default",)
FAILS: list[str] = []
PY = sys.executable
bc_src = (ROOT / "aether" / "b_candidate.py").read_text(encoding="utf-8")
cli_src = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")


def ck(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'} {name} {detail if not ok else ''}")
    if not ok:
        FAILS.append(name)


CAT = [{"id": f"L{i:02d}", "qualname": f"f{i}", "line_start": i,
        "line_end": i + 1, "snippet": f"def f{i}():\n    pass",
        "first_line": f"def f{i}():"} for i in range(1, 13)]
CHOSEN = ["L01", "L02", "L03", "L04", "L05"]


class _Provider:
    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def complete(self, prompt: str, *, system: str = "", **kw):
        self.prompts.append(prompt)
        return self.replies.pop(0) if self.replies else "L99"


print("=== T 预算决策纯函数 ===")
low = {"n_rejected": 0, "n_rounds": 5, "n_target": 5, "shortfall": False}
mid = {"n_rejected": 1, "n_rounds": 6, "n_target": 5, "shortfall": False}
high = {"n_rejected": 3, "n_rounds": 9, "n_target": 5, "shortfall": False}
ck("T1 低不确定性不扩展", adaptive_extra_locations(low, 12, 5) == 0)
ck("T2 中不确定性追加 1 个互异位置", adaptive_extra_locations(mid, 12, 5) == 1)
ck("T3 高不确定性追加 2 个互异位置", adaptive_extra_locations(high, 12, 5) == 2)
ck("T4 目录剩余不足自动收缩", adaptive_extra_locations(high, 6, 5) == 1)
ck("T5 候选总预算上限约束", adaptive_extra_locations(high, 12, 5,
                                                 max_candidates=15) == 0)
ck("T6 目录耗尽 fail-closed", adaptive_extra_locations(high, 5, 5) == 0)
ck("T7 只扩 N 不扩 M（同点重采样禁令）",
   "same_location_resampling\": False" in bc_src
   and "m_per_location=m_per_location" in bc_src
   and "adaptive_extra_locations(" in bc_src)

print("=== S 续采互异位置 ===")
prov = _Provider(["L06", "L01", "L07"])
tr = sample_more_locations(prov, "issue", CAT, CHOSEN, 2)
ck("S1 只产出互异新位置且禁已选",
   tr["new_locations"] == ["L06", "L07"]
   and all("已排除位置" in p for p in prov.prompts)
   and all(f not in tr["new_locations"] for f in CHOSEN))
ck("S2 非法/已选输出记账 n_rejected", tr["n_rejected"] == 1 and tr["n_rounds"] == 3)
prov2 = _Provider(["L01", "L02"])
tr2 = sample_more_locations(prov2, "issue", CAT, CHOSEN, 2)
ck("S3 预算耗尽 shortfall=True", tr2["shortfall"] and tr2["new_locations"] == [])
ck("S4 复用 r272 同源位置 prompt 与解析",
   "M.build_location_prompt(issue, catalog, taken)" in bc_src
   and "M.parse_location_id(out, catalog, taken)" in bc_src)

print("=== D 默认 off 与红线 ===")
help_txt = subprocess.run([PY, "-m", "aether.cli", "b-repair", "--help"],
                          cwd=str(ROOT), capture_output=True, text=True).stdout
ck("D1 CLI --tts-mode 默认 fixed",
   "--tts-mode" in help_txt
   and 'default="fixed"' in cli_src
   and 'tts_mode: str = "fixed"' in bc_src)
ck("D2 固定模式不写 tts 段（与 r279 逐字段一致）",
   'if tts_mode == "adaptive":\n        rec["tts"]' in bc_src)
ck("D3 追加位置进入同一 _generate_candidates 与裁决",
   "locations = [catalog[next(i for i, x in enumerate(catalog)" in bc_src
   and "cands = _generate_candidates(issue, bug_full, locations, provider," in bc_src)
wf_src = "\n".join(p.read_text(encoding="utf-8")
                   for p in (ROOT / ".github" / "workflows").glob("*.yml"))
ck("D4 不接 evolve/discover 默认链与 CI",
   "tts_mode" not in (ROOT / "aether" / "evolution.py").read_text(encoding="utf-8")
   and "tts_mode" not in (ROOT / "aether" / "discover.py").read_text(encoding="utf-8")
   and "tts_mode" not in wf_src)
ck("D5 agent.py 81dd4c40 与 packaging 零依赖未动",
   hashlib.sha256((ROOT / "aether" / "agent.py").read_bytes())
   .hexdigest().startswith("81dd4c40")
   and "dependencies = []" in (ROOT / "pyproject.toml").read_text(encoding="utf-8"))

print("=" * 66)
if FAILS:
    print(f"❌ {len(FAILS)} 项失败：{FAILS}")
    raise SystemExit(1)
print("✅ ③ 自适应 TTS 契约全部通过")
