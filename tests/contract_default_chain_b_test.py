#!/usr/bin/env python3
"""r286 · 默认真仓链 B 接线契约（接线不追认，判据锚守恒）。

只测行为与边界：默认链 discover --repair 真调用 B 生成 → r279 等价
verifier → r282 自动审阅 → r283 自动合入 + 同源真跑验真；r281–r284 的
4 例既有 proven 不追认；r250 三锁、判据/caliber/`81dd4c40`、evolve
合成账与 CI 零触碰。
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
    BOUNDARY, MERGE_BOUNDARY, MERGED_ORIGIN,
)
from aether.default_chain_repair import (  # noqa: E402
    DEFAULT_CHAIN_BOUNDARY, DEFAULT_CHAIN_ORIGIN,
    run_default_chain_repair, run_discover_b_repair,
)

FAILS: list[str] = []


def ck(name: str, ok: bool) -> None:
    if not ok:
        FAILS.append(name)
        print(f"  ❌ {name}")
    else:
        print(f"  ✅ {name}")


BUG_SRC = "def bucket(it):\n    return list(it)  # BUG\n"
CAND_OK = "def bucket(it):\n    return sorted(list(it))  # FIXED\n"
TEST_SRC = ("import pkg.mod as m\n"
            "def test_bucket():\n"
            "    assert m.bucket([3, 1, 2]) == [1, 2, 3]\n")
GIT_ENV = {"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": "/tmp"}


class FakeProvider:
    """离线确定性候选生成器：只答复位置编号与候选片段，无网络、无 oracle。"""

    def __init__(self, snippet: str = CAND_OK):
        self.snippet = snippet
        self.stats = {"calls": 0, "ok": 0, "429_hits": 0}

    def complete(self, prompt: str, *, system: str = "",
                 max_tokens: int = 1024, temperature: float = 0.0) -> str:
        self.stats["calls"] += 1
        self.stats["ok"] += 1
        if "=== 候选位置清单 ===" in (prompt or ""):
            return "L00"
        return self.snippet


def _fake_runner(path: Path, *, always_fail: bool = False) -> str:
    code = f"""#!{PY}
import pathlib, sys
args = sys.argv[1:]
always_fail = {always_fail!r}
src = pathlib.Path.cwd() / "pkg" / "mod.py"
text = src.read_text(encoding="utf-8") if src.is_file() else ""
if (not always_fail) and ("FIXED" in text):
    print("1 passed in 0.01s")
    sys.exit(0)
print("1 failed in 0.01s")
print("FAILED tests/test_mod.py::test_bucket")
sys.exit(1)
"""
    path.write_text(code, encoding="utf-8")
    os.chmod(path, 0o755)
    return f"{PY} {path}"


def _setup(tmp: Path, *, always_fail: bool = False):
    repo = tmp / "realrepo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    src = repo / "pkg" / "mod.py"
    src.write_text(BUG_SRC, encoding="utf-8")
    (repo / "tests" / "test_mod.py").write_text(TEST_SRC, encoding="utf-8")
    for args in (["init", "-q"], ["add", "."],
                 ["-c", "user.name=t", "-c", "user.email=t@t",
                  "commit", "-q", "-m", "bug: bucket returns unsorted"]):
        subprocess.run(["git"] + args, cwd=str(repo), check=True, env=GIT_ENV)
    src.write_text(CAND_OK, encoding="utf-8")
    for args in (["add", "."],
                 ["-c", "user.name=t", "-c", "user.email=t@t",
                  "commit", "-q", "-m", "fix: sort bucket output"]):
        subprocess.run(["git"] + args, cwd=str(repo), check=True, env=GIT_ENV)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo),
                         capture_output=True, text=True, check=True,
                         env=GIT_ENV).stdout.strip()
    # 工作树回到 bug 态，使合入真发生、备份留存原字节（r283 同口径）
    src.write_text(BUG_SRC, encoding="utf-8")
    return {"repo": repo, "src": src, "sha": sha,
            "runner": _fake_runner(tmp / "fake_pytest.py",
                                   always_fail=always_fail),
            "queue": tmp / "queue.json", "backup": tmp / "backups",
            "patches": tmp / "patches"}


def _discover_stub(shas):
    def _fn(repo, *, subdir="boltons/", limit=200, timeout=8.0):
        cands = [{"sha": s, "src": "pkg/mod.py",
                  "test_file": "tests/test_mod.py", "test": "test_bucket",
                  "gold": "NEVER_FEED_TO_GENERATOR"}
                 for s in shas]
        return {"candidates": cands, "scan": {"n_f2p": len(cands)},
                "unknowns": {}}
    return _fn


print("=" * 66)
print("=== A 默认真仓链接线边界 ===")
dc_src = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")
dcr_src = (ROOT / "aether" / "default_chain_repair.py").read_text(encoding="utf-8")
ck("A1 精确登记 r234 ③a 与默认链断开推翻射程",
   DEFAULT_CHAIN_BOUNDARY["r234_3a_nogo_overturned"] is True
   and DEFAULT_CHAIN_BOUNDARY["r281_to_r284_default_chain_disconnected_overturned"] is True
   and "discover --repair" in DEFAULT_CHAIN_BOUNDARY["r234_overturned_scope"]
   and DEFAULT_CHAIN_BOUNDARY["default_chain_connected"] is True)
ck("A2 4 例 B 显式 proven 不追认 + 判据锚/CI/evolve 守恒",
   DEFAULT_CHAIN_BOUNDARY["four_b_explicit_proven_not_reclassified"] is True
   and DEFAULT_CHAIN_BOUNDARY["r250_three_locks_preserved"] is True
   and DEFAULT_CHAIN_BOUNDARY["judgment_changed"] is False
   and DEFAULT_CHAIN_BOUNDARY["ci_connected"] is False
   and DEFAULT_CHAIN_BOUNDARY["evolve_synthetic_chain_connected"] is False
   and DEFAULT_CHAIN_BOUNDARY["oracle_fed_to_generator"] is False
   and DEFAULT_CHAIN_BOUNDARY["llm_in_judge"] is False)
ck("A3 r281–r283 历史墓碑逐字守恒",
   BOUNDARY["default_chain_connected"] is False
   and MERGE_BOUNDARY["default_chain_connected"] is False
   and MERGE_BOUNDARY["ci_connected"] is False
   and MERGE_BOUNDARY["scope"].startswith("仅显式"))
ck("A4 CLI 真调用点（AST）与默认 on 参数",
   any(isinstance(n, ast.Call) and (
       getattr(n.func, "attr", "") == "run_discover_b_repair"
       or getattr(n.func, "id", "") == "run_discover_b_repair")
       for n in ast.walk(ast.parse(dc_src)))
   and '"--b-repair-mode", choices=("on", "off"), default="on"' in dc_src)
evo_body = dc_src[dc_src.index("def cmd_evolve("):] if "def cmd_evolve(" in dc_src else ""
ck("A5 不接 evolve 合成链",
   "default_chain_repair" not in (ROOT / "aether" / "evolution.py").read_text(encoding="utf-8")
   and "default_chain_repair" not in evo_body)
wf_src = "\n".join(p.read_text(encoding="utf-8")
                   for p in (ROOT / ".github" / "workflows").glob("*.yml"))
ck("A6 CI workflow 零接触",
   "default_chain_repair" not in wf_src and "b_default_chain" not in wf_src)
ck("A7 供给/量具失败显式非覆盖 0 分类",
   '"SUPPLY_UNAVAILABLE_NOT_COVERAGE_ZERO"' in dcr_src
   and '"EXPLICIT_PATHS_REQUIRED_NOT_COVERAGE_ZERO"' in dcr_src
   and '"EQUIVALENCE_UNHEALTHY_NOT_COVERAGE_ZERO"' in dcr_src)

print("=== B 单 bug 默认链真跑验真闭环 ===")
s = _setup(Path(tempfile.mkdtemp(prefix="v6_r286_ok_")))
prov = FakeProvider()
rec = run_default_chain_repair(
    s["repo"], s["sha"], "pkg/mod.py", "tests/test_mod.py", s["runner"],
    queue_path=str(s["queue"]), backup_dir=str(s["backup"]),
    patches_dir=str(s["patches"]), provider=prov,
    n_locations=1, m_per_location=1)
ck("B1 B 生成 → 审阅 → 合入，默认链真跑验真通过",
   rec["meaning"] == "DEFAULT_CHAIN_AUTO_MERGE_PROVEN"
   and rec["default_chain_proven"] is True
   and rec["origin"] == DEFAULT_CHAIN_ORIGIN
   and rec["merge"].get("meaning") == "AUTO_MERGE_PROVEN"
   and rec["merge"].get("origin") == MERGED_ORIGIN
   and rec["merge"].get("proof", {}).get("verdict") == "fail_to_pass")
ck("B2 归属隔离：默认链 True / CI False / 4 例不追认 / 判据零改",
   rec["default_chain_connected"] is True
   and rec["ci_connected"] is False
   and rec["four_b_explicit_proven_not_reclassified"] is True
   and rec["judgment_changed"] is False
   and rec["oracle_fed_to_generator"] is False
   and rec["llm_in_judge"] is False)
ck("B3 目标源逐字节等于候选、备份留存 bug 态原字节",
   s["src"].read_text(encoding="utf-8") == CAND_OK
   and (s["backup"] / str(rec["review"]["packet_id"]) / "SRC_BEFORE_MERGE.py").read_text(
       encoding="utf-8") == BUG_SRC)
ck("B4 审阅/等价证据同源且不做裁判",
   rec["review"]["decided_by"] == "auto_rule"
   and rec["review"]["decision"] == "approve"
   and rec["equivalence"]["verdict_is_judgment"] is False
   and rec["equivalence"]["suspects"] == []
   and rec["equivalence"]["n_behavioral_match"] >= 1
   and prov.stats["calls"] > 0)
qdata = json.loads(s["queue"].read_text(encoding="utf-8"))
ck("B5 队列 append-only 日志落盘可核",
   len(qdata["items"]) == 1
   and len(next(iter(qdata["items"].values()))["merge_log"]) == 1)
ck("B6 幂等重放不重复写盘/重复记账",
   run_default_chain_repair(
       s["repo"], s["sha"], "pkg/mod.py", "tests/test_mod.py", s["runner"],
       queue_path=str(s["queue"]), backup_dir=str(s["backup"]),
       patches_dir=str(s["patches"]), provider=prov,
    n_locations=1, m_per_location=1)["merge"].get("already_merged") is True
   and len(next(iter(json.loads(s["queue"].read_text(encoding="utf-8"))["items"].values()))["merge_log"]) == 1)

print("=== C fail-closed 与 assign 归属 ===")
sf = _setup(Path(tempfile.mkdtemp(prefix="v6_r286_fail_")))
ck("C1 量具自证不健康 → RULER_UNHEALTHY，fail-closed 零写盘",
   (lambda r: (r["meaning"] == "RULER_UNHEALTHY_NOT_COVERAGE"
               and r["default_chain_proven"] is False
               and r["merge"] == {}
               and sf["src"].read_text(encoding="utf-8") == BUG_SRC))(
       run_default_chain_repair(
           sf["repo"], sf["sha"], "pkg/mod.py", "tests/test_mod.py",
           _fake_runner(sf["repo"].parent / "always_fail.py", always_fail=True),
           queue_path=str(sf["queue"]), backup_dir=str(sf["backup"]),
           patches_dir=str(sf["patches"]), provider=FakeProvider(),
           n_locations=1, m_per_location=1)))
sp = _setup(Path(tempfile.mkdtemp(prefix="v6_r286_path_")))
ck("C2 缺显式路径 → EXPLICIT_PATHS_REQUIRED，不冒充覆盖 0",
   run_default_chain_repair(sp["repo"], sp["sha"], "pkg/mod.py",
                            "tests/test_mod.py", sp["runner"],
                            provider=FakeProvider())["meaning"]
   == "EXPLICIT_PATHS_REQUIRED_NOT_COVERAGE_ZERO")
os.environ.pop("V6_LLM_API_KEY", None)
c3_meaning = run_default_chain_repair(
    sp["repo"], sp["sha"], "pkg/mod.py", "tests/test_mod.py",
    sp["runner"], queue_path=str(sp["queue"]),
    backup_dir=str(sp["backup"]), patches_dir=str(sp["patches"]))["meaning"]
ck("C3 缺供给密钥 → SUPPLY_UNAVAILABLE_NOT_COVERAGE_ZERO",
   c3_meaning == "SUPPLY_UNAVAILABLE_NOT_COVERAGE_ZERO")
ck("C4 坏候选（非 f2p）→ 审阅 reject，不合入不升 origin",
   (lambda r: (r["default_chain_proven"] is False
               and r["review"]["decision"] == "reject"
               and sp["src"].read_text(encoding="utf-8") == BUG_SRC))(
       run_default_chain_repair(
           sp["repo"], sp["sha"], "pkg/mod.py", "tests/test_mod.py",
           sp["runner"], queue_path=str(sp["queue"]),
           backup_dir=str(sp["backup"]), patches_dir=str(sp["patches"]),
           provider=FakeProvider("def bucket(it):\n    return list(it)  # BROKEN\n"),
           n_locations=1, m_per_location=1)))

print("=== D 发现 → 默认链批量闭环 ===")
sd = _setup(Path(tempfile.mkdtemp(prefix="v6_r286_disc_")))
bulk = run_discover_b_repair(
    sd["repo"], discoverer=_discover_stub([sd["sha"], sd["sha"]]),
    runner=sd["runner"], queue_path=str(sd["queue"]),
    backup_dir=str(sd["backup"]), patches_dir=str(sd["patches"]),
    provider=FakeProvider(), n_locations=1, m_per_location=1)
ck("D1 去重互异 bug、不读 gold、自己真跑 proven",
   bulk["n_candidates"] == 2 and bulk["n_unique_bugs"] == 1
   and bulk["n_proven"] == 1
   and bulk["default_chain_connected"] is True
   and bulk["ci_connected"] is False
   and bulk["four_b_explicit_proven_not_reclassified"] is True
   and "NEVER_FEED_TO_GENERATOR" not in json.dumps(bulk, ensure_ascii=False))
ck("D2 CLI --b-repair-mode off 显式关闭且原字段不变",
   '"enabled": False, "default_chain_connected": False' in dc_src)

print("=" * 66)
if FAILS:
    print(f"FAIL {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("PASS all contract_default_chain_b checks")
