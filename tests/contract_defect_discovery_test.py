"""契约：候选缺陷测试自动发现（r164，进 discover）。

反证纪律（skill eval-standard-anchoring 契约⑥）：
- 判据同源：import 生产 judge_candidate / extract_spec_fields / build_sideeffect_tasks/
  score_source，不在契约里另写 F2P 判定（否则差 3.8 个百分点的教训）；
- 事故版必须真转红：同版本自对拍（bug:=fix）必 no_f2p；非字面测试必 extract_fail；
- 断言行为与结构，不断言注释；缺失不读成否定（契约⑤）。

离线可回归：用真实 repo（本机有 /tmp/realrepo/boltons 时）跑端到端发现；
无 repo 时纯函数部分照跑（不因环境缺失假红）。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FAILS: list[str] = []


def ck(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"  ✓ {name}")
    else:
        print(f"  ✗ {name} {detail}")
        FAILS.append(name)


REPO = Path("/tmp/realrepo/boltons")


def main() -> None:
    from aether.defect_discovery import (
        FIX_WORDS, _blob_id, _test_names, discover_candidates,
        judge_candidate, select_candidate_commits)
    from aether.sideeffect_worldgen import SideEffectSpec, build_sideeffect_tasks
    from aether.synthesize import score_source

    print("A 组：同源口径 + commit 选择")
    ck("A1 FIX_WORDS 与 174 锚固定值逐字相同（放宽=覆盖率假涨）",
       FIX_WORDS == ("fix", "resolve", "handle", "correct", "bug", "repair",
                     "regression"), str(FIX_WORDS))
    if REPO.exists():
        cands = select_candidate_commits(REPO, "boltons/", 76)
        hit = [c for c in cands if c["sha"] == "f1034b0"]
        ck("A2 已知缺陷 commit 在候选中", bool(hit))
        if hit:
            ck("A3 候选结构完整（sha/src/test_files）",
               set(("sha", "src", "test_files", "subject")) <= set(hit[0]))
            ck("A4 src 恰一个 + test 非空（选取口径）",
               hit[0]["src"] == "boltons/jsonutils.py" and bool(hit[0]["test_files"]))
    else:
        print("  ⚠ 无 /tmp/realrepo/boltons，跳过 A2–A4（不假红）")

    print("B 组：纯函数反证（同版自对拍 / 非字面 fail-closed）")
    lit_test = ("def test_ok(tmp_path):\n"
                "    p = tmp_path / 'x'\n"
                "    p.write_text('{\"1\": 1}\\n{\"2\": 2}')\n"
                "    fo = Capped(open(str(p)))\n"
                "    it = JSONLIterator(fo, rel_seek=0.9)\n"
                "    assert list(it) == []\n")
    ck("B0 _test_names 只取顶层 test_*",
       _test_names(lit_test + "def helper(): pass\n") == ["test_ok"])
    ck("B0b _blob_id 内容寻址（同文同 id、异文异 id）",
       _blob_id("abc") == _blob_id("abc") and _blob_id("abc") != _blob_id("abd"))

    # 用真实 fix/bug 源码做纯函数判定（本机有 repo 时）
    if REPO.exists():
        def git(*a: str) -> str:
            p = subprocess.run(["git", "-C", str(REPO), *a],
                               capture_output=True, text=True)
            return p.stdout if p.returncode == 0 else ""

        fix = git("show", "f1034b0:boltons/jsonutils.py")
        bug = git("show", "f1034b0^:boltons/jsonutils.py")
        tsrc = git("show", "f1034b0:tests/test_jsonutils.py")
        ck("B1 fix/bug 源码可取（环境有效）", bool(fix) and bool(bug) and bool(tsrc))
        if fix and bug and tsrc:
            v = judge_candidate(fix, bug, tsrc,
                                "test_jsonl_iterator_mid_last_line_seek_terminates",
                                timeout=5)
            ck("B2 真缺陷判 f2p", v["verdict"] == "f2p", str(v.get("verdict")))
            ck("B3 gold 只两组且 reads 来自健康源实跑",
               isinstance(v.get("gold"), dict)
               and set(("expect", "reads", "n_tests")) <= set(v["gold"]))
            ck("B4 报告 n_tests=2（产出+有界观察）", v.get("n_tests") == 2)
            # 反证：同版本自对拍（bug:=fix）恒 0 f2p（契约⑥非死代码）
            same = judge_candidate(fix, fix, tsrc,
                                   "test_jsonl_iterator_mid_last_line_seek_terminates",
                                   timeout=5)
            ck("B5 ⛔ 反证：同版本自对拍不能 f2p（判据非恒真）",
               same["verdict"] == "no_f2p", str(same.get("verdict")))
            # 事故版：非字面测试必须 fail-closed，不猜测
            rel = ("def test_rel(tmp_path):\n"
                   "    p = tmp_path / 'x'\n"
                   "    p.write_text('{\"1\": 1}')\n"
                   "    fo = Capped(open(str(p)))\n"
                   "    tail = list(JSONLIterator(fo, rel_seek=-0.5))\n"
                   "    assert tail == ref[-len(tail):]\n")
            vr = judge_candidate(fix, bug, rel, "test_rel", timeout=5)
            ck("B6 ⛔ 反证：相对断言测试 extract_fail（不猜测）",
               vr["verdict"] == "extract_fail"
               and vr.get("reason") == "expect_relative_or_not_literal",
               str(vr))
            # 同源：判据只用生产函数（断言等价性，验证 import 真被用）
            fields = {"setup": v["setup"], "call": v["call"],
                      "expect": v["spec_expect"]}
            ck("B7 产出 spec 过生产白名单可建判据（同源）",
               bool(build_sideeffect_tasks(fix, SideEffectSpec(
                   **{**fields, "reads_limit": 100}), timeout=5).get("valid")))
    else:
        print("  ⚠ 无 repo，跳过 B1–B7（纯函数 B0 已跑）")

    print("C 组：端到端发现产物（搜索边界 + 剩余未知 + evidence）")
    if REPO.exists():
        rep = discover_candidates(REPO, subdir="boltons/", limit=76, timeout=5)
        ck("C1 产物三件套齐（candidates/scan/unknowns）",
           set(("candidates", "scan", "unknowns")) <= set(rep))
        ck("C2 搜索边界完整（n_candidates/n_tests_judged/n_f2p）",
           set(("n_candidates", "n_tests_judged", "n_f2p")) <= set(rep["scan"]))
        ck("C3 扫出已知缺陷（f1034b0）",
           any(c["sha"] == "f1034b0" for c in rep["candidates"]),
           str([(c["sha"], c["test"]) for c in rep["candidates"]]))
        ck("C4 evidence 四键齐（契约⑤可追溯）",
           bool(rep["candidates"]) and all(
               set(("fix_blob", "bug_blob", "test_blob", "evidence_id"))
               <= set(c["evidence"]) for c in rep["candidates"]))
        ck("C5 缺失不读成否定：unknowns 记录 extract_fail",
           isinstance(rep["unknowns"].get("extract_fail"), dict)
           and sum(rep["unknowns"]["extract_fail"].values()) > 0)
        ck("C6 候选 spec 三字段齐（可喂 r163 通道）",
           all(set(("setup", "call", "expect")) <= set(c["spec"])
               for c in rep["candidates"]))
    else:
        print("  ⚠ 无 repo，跳过 C1–C6")

    print("D 组：默认零漂移（cmd_evolve 零引用 + 老模块无 discover）")
    cli = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")
    import ast
    tree = ast.parse(cli)
    fn = next((n for n in tree.body
               if isinstance(n, ast.FunctionDef) and n.name == "cmd_evolve"), None)
    body = (ast.get_source_segment(cli, fn) or "") if fn else ""
    #: ⛔ 精确断新符号，不用 "discover" 子串——cmd_evolve 早有 discover_envs
    #:    （环境发现），子串断言会假红，违背「断言行为不断言字面」（契约⑥）。
    ck("D1 cmd_evolve 零引用本轮发现符号（默认路径零漂移）",
       not any(sym in body for sym in (
           "defect_discovery", "discover_candidates", "cmd_discover")),
       "命中=" + str([s for s in ("defect_discovery", "discover_candidates",
                                  "cmd_discover") if s in body]))
    ck("D2 discover 已接线（子命令 + dispatch）",
       '_sub("discover"' in cli and '"discover": cmd_discover' in cli)

    print("E 组：全链发现→搜修复（r165，同源对拍 + 反证）")
    from aether.defect_discovery import run_discover_and_repair
    from aether.sideeffect_cli import run_sideeffect

    #: 反证一：注入空发现器（0 候选）⇒ 不假报 found（缺失不读成否定）
    empty = {"candidates": [], "scan": {"n_candidates": 0, "n_f2p": 0,
             "n_tests_judged": 0}, "unknowns": {}}
    r0 = run_discover_and_repair(REPO if REPO.exists() else Path("."),
                                 discoverer=lambda *a, **k: empty)
    ck("E1 空候选不假报 found（n_found=0）",
       r0["n_found"] == 0 and r0["repairs"] == [] and r0["ok"] is True)

    #: 反证二：注入非字面 spec 的坏候选 ⇒ spec_extract_fail，不假 found
    bad_row = {"sha": "x", "src": "m.py", "test_file": "tests/t.py",
               "test": "test_x", "evidence": {}, "f2p": {},
               "spec": {"setup": "", "call": "", "expect": []}}
    bad_disc = {"candidates": [bad_row],
                "scan": {"n_candidates": 1, "n_f2p": 1, "n_tests_judged": 1},
                "unknowns": {}}
    #: repo 里无 x:m.py ⇒ git 源码取不到 ⇒ source_unavailable（非假 found）
    rb = run_discover_and_repair(REPO if REPO.exists() else Path("."),
                                 discoverer=lambda *a, **k: bad_disc)
    ck("E2 坏候选不假报 found（逐条留 reason）",
       rb["n_found"] == 0 and rb["n_failed"] == 1
       and rb["repairs"][0]["verdict"] in ("source_unavailable", "spec_extract_fail"),
       str(rb["repairs"][0].get("verdict")))

    if REPO.exists():
        full = run_discover_and_repair(REPO, subdir="boltons/", limit=76, timeout=5)
        ck("E3 全链对拍单环：n_found == scan.n_f2p",
           full["n_found"] == full["scan"]["n_f2p"] == 1 and full["n_failed"] == 0)
        hit = full["repairs"][0] if full["repairs"] else {}
        ck("E4 全链 found + desc 与单环一致（同源，非另写判据）",
           hit.get("verdict") == "found"
           and hit.get("desc") == "eof-guard@181"
           and hit.get("counts", {}).get("pass") == 2
           and hit.get("counts", {}).get("fail") == 0,
           str({k: hit.get(k) for k in ("verdict", "desc", "counts")}))
        ck("E5 全链保留 evidence（可追溯，契约⑤）",
           set(("fix_blob", "bug_blob", "test_blob", "evidence_id"))
           <= set(hit.get("evidence", {})))
        #: 与单环 run_sideeffect 逐字段对拍（两条路径同一函数）
        def git2(*a: str) -> str:
            p = subprocess.run(["git", "-C", str(REPO), *a],
                               capture_output=True, text=True)
            return p.stdout if p.returncode == 0 else ""
        import tempfile
        fix = git2("show", "f1034b0:boltons/jsonutils.py")
        bug = git2("show", "f1034b0^:boltons/jsonutils.py")
        tsrc = git2("show", "f1034b0:tests/test_jsonutils.py")
        from aether.spec_extract import extract_spec_fields
        f4 = extract_spec_fields(tsrc, "test_jsonl_iterator_mid_last_line_seek_terminates")
        ck("E6 重取 spec 四字段齐（无 gold/reads 注入）",
           set(f4) == {"setup", "call", "expect", "reads_limit"})
        with tempfile.TemporaryDirectory() as d:
            hp = Path(d) / "h.py"; bp = Path(d) / "b.py"
            hp.write_text(fix); bp.write_text(bug)
            solo = run_sideeffect(spec_payload=f4, healthy_path=str(hp),
                                  broken_path=str(bp), timeout=5)
        ck("E7 单环与全链 verdict/found/counts 逐字相同",
           all(solo.get(k) == hit.get(k) for k in ("verdict", "found", "counts")))
    else:
        print("  ⚠ 无 repo，跳过 E3–E7")

    ck("E8 --repair 默认 off（store_true）+ dispatch 接线",
       'dc.add_argument("--repair", action="store_true"' in cli
       and '"discover": cmd_discover' in cli)

    print("=" * 74)
    if FAILS:
        print(f"❌ {len(FAILS)} 项未通过：")
        for f in FAILS:
            print(f"  - {f}")
        raise SystemExit(1)
    print("✅ 全部通过")


if __name__ == "__main__":
    main()
