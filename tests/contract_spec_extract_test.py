"""契约：从测试源码自动提取 spec（r163，进 discover）。

反证纪律（skill eval-standard-anchoring 契约⑥）：
- 提取结果断言用**生产提取器本身**（同源），不在契约里另写一份提取逻辑；
- 事故版（相对断言 / 外部数据 / 合成字面前缀）必须真转红，确认反证非死代码；
- 断言行为与结构（字段值/reason/白名单），不断言注释。
"""
from __future__ import annotations

import sys
import tempfile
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


# 自包含测试源码（字面形态，两条不同数据/参数 ⇒ 非硬编码反证）
LIT_TEST = '''\
def test_a(tmp_path):
    path = tmp_path / 'x.jsonl'
    path.write_text('{"1": 1}\\n{"2": 2}')
    fo = Capped(open(str(path)))
    it = JSONLIterator(fo, rel_seek=0.9)
    assert list(it) == []

def test_b(tmp_path):
    path = tmp_path / 'y.jsonl'
    path.write_text('{"k": 1}\\n{"k": 2}\\n{"k": 3}')
    fo = Capped(open(str(path)))
    it = JSONLIterator(fo, rel_seek=-0.5)
    assert list(it) == [{'k': 3}]
'''

# 事故源：相对断言（不能纯 AST 提取）
REL_TEST = '''\
def test_rel(tmp_path):
    path = tmp_path / 'x.jsonl'
    path.write_text('{"1": 1}')
    fo = Capped(open(str(path)))
    tail = list(JSONLIterator(fo, rel_seek=-0.5))
    assert tail == ref[-len(tail):]
'''
# 事故源：外部数据文件（write_text 无字面量）
EXT_TEST = '''\
def test_ext(tmp_path):
    fo = Capped(open(JSONL_DATA_PATH))
    it = JSONLIterator(fo, rel_seek=0.9)
    assert list(it) == []
'''


def main() -> None:
    from aether.spec_extract import extract_spec_fields, SpecExtractError
    from aether.sideeffect_cli import validate_spec_payload, SPEC_FIELDS
    from aether.sideeffect_worldgen import SideEffectSpec

    print("A 组：字面形态提取 + 非硬编码反证（同源：生产提取器）")
    a = extract_spec_fields(LIT_TEST, "test_a")
    b = extract_spec_fields(LIT_TEST, "test_b")
    ck("A1 提取四字段齐", set(a) == set(SPEC_FIELDS), str(set(a)))
    ck("A2 test_a 提取值正确", a["expect"] == [] and "rel_seek=0.9" in a["setup"],
       str(a))
    ck("A3 test_b 提取值正确", a["expect"] != b["expect"]
       and b["expect"] == [{"k": 3}] and "rel_seek=-0.5" in b["setup"], str(b))
    ck("A4 非硬编码：两条提取不同", a != b)
    ck("A5 call 固定 list(__it)", a["call"] == "list(__it)")
    ck("A6 无 gold 字段注入", "gold" not in a and "reads" not in a)

    print("B 组：fail-closed 反证（事故版必须真转红）")
    for label, src, name, want in (
            ("B1 相对断言", REL_TEST, "test_rel", "expect_relative_or_not_literal"),
            ("B2 外部数据", EXT_TEST, "test_ext", "data_not_literal"),
            ("B3 测试不存在", LIT_TEST, "no_such", "test_not_found"),
            ("B4 空源码", "", "test_a", "empty_test_source")):
        try:
            extract_spec_fields(src, name)
            ck(label + " 应 fail-closed", False, "未抛异常")
        except SpecExtractError as exc:
            ck(label + " reason=" + want, exc.reason == want, "实得 " + exc.reason)

    print("C 组：提取 spec 过同一白名单闸（标准不可旁路）")
    ck("C1 合法 payload 通过", isinstance(validate_spec_payload(a), SideEffectSpec))
    inj = dict(a, gold={"reads": 0})
    try:
        validate_spec_payload(inj)
        ck("C2 注入 gold 被拒", False, "未抛")
    except ValueError as exc:
        ck("C2 注入 gold 被拒", "gold" in str(exc))
    inj2 = dict(a, reads=0)
    try:
        validate_spec_payload(inj2)
        ck("C3 注入 reads 被拒", False, "未抛")
    except ValueError as exc:
        ck("C3 注入 reads 被拒", "reads" in str(exc))

    print("D 组：端到端（提取通道从测试源码到 found，独立账本）")
    import subprocess
    import aether.spec_extract as se_mod
    # 用真实 commit 测试源码做端到端取证（若仓库在；否则跳过但记录）。
    # ⛔ 健康源/事故源从 bootstrap 锚 repo 的同一 commit 对现场提取，不依赖
    #    人工留在 /tmp 的临时文件（CI 干净环境没有 ⇒ r174 曾假红）。
    repo = "/tmp/realrepo/boltons"
    real = Path(repo) / ".git"
    fix_src_text = ""
    if real.exists():
        def git_show(rev: str) -> str:
            cp = subprocess.run(
                ["git", "-C", repo, "show", rev], capture_output=True, text=True)
            if cp.returncode != 0 or not cp.stdout:
                raise RuntimeError(f"git show {rev} 失败：{cp.stderr[:200]}")
            return cp.stdout

        tsrc = git_show("f1034b0:tests/test_jsonutils.py")
        got = extract_spec_fields(
            tsrc, "test_jsonl_iterator_mid_last_line_seek_terminates")
        ck("D1 真实测试提取零手写", got["expect"] == [] and "rel_seek=0.9" in got["setup"],
           str(got))
        fix_src_text = git_show("f1034b0:boltons/jsonutils.py")
        bug_src_text = git_show("f1034b0^:boltons/jsonutils.py")
        from aether.sideeffect_cli import run_sideeffect
        with tempfile.TemporaryDirectory(prefix="r163_se_") as td:
            fix_path = Path(td) / "fix_src.txt"
            bug_path = Path(td) / "bug_src.txt"
            fix_path.write_text(fix_src_text, encoding="utf-8")
            bug_path.write_text(bug_src_text, encoding="utf-8")
            rep = run_sideeffect(
                spec_payload=got,
                healthy_path=str(fix_path), broken_path=str(bug_path),
                timeout=8.0)
        ck("D2 端到端 found", rep["verdict"] == "found" and rep["n_bad"] == 0,
           str({k: rep.get(k) for k in ("verdict", "n_bad", "desc")}))
        ck("D3 补丁判据全绿", rep.get("patch", {}).get("ok") == 2)
    else:
        print("  - D 组跳过：真实 repo 不在本机（契约本体仍离线可回归 A–C/G/H）")

    print("E 组：默认零漂移（cmd_evolve / 老 producer 零引用）")
    import ast
    import inspect
    import aether.multistep_worldgen as old
    cli_src = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")
    tree = ast.parse(cli_src)
    fn = next((n for n in tree.body
               if isinstance(n, ast.FunctionDef) and n.name == "cmd_evolve"), None)
    evolve_seg = ast.get_source_segment(cli_src, fn) or "" if fn else ""
    ck("E1 cmd_evolve 函数体零 spec_extract",
       "spec_extract" not in evolve_seg and "test-file" not in evolve_seg)
    ck("E2 老 producer 零 sideeffect/spec_extract",
       "spec_extract" not in inspect.getsource(old.build_multistep))

    print("F 组：退出码不作判据（第 102 条）")
    from aether.cli import cmd_sideeffect
    from types import SimpleNamespace
    # 老 args（无 test_file/test_name 字段）必须仍可跑（零漂移）
    args = SimpleNamespace(spec="/tmp/r161_spec.json" if Path("/tmp/r161_spec.json").exists()
                           else "", healthy="", broken="", out="", timeout="6",
                           max_cands="400", max_runs="200")
    if args.spec:
        # ⛔ 同上：健康源现场取自锚 repo（D 组已取到 fix_src_text）；
        #    绝不假设人工曾在 /tmp 留过 fixture。
        with tempfile.TemporaryDirectory(prefix="r163_f1_") as td:
            p = Path(td) / "fix_src.txt"
            p.write_text(fix_src_text or "# fixture unavailable\n", encoding="utf-8")
            args.healthy = str(p)
            args.broken = str(p)
            rc = cmd_sideeffect(args)
        ck("F1 老 args 无新字段仍 rc=0", rc == 0, str(rc))
    else:
        print("  - F1 跳过：手写 spec 文件不在本机")

    print("=" * 74)
    if FAILS:
        print(f"❌ 失败 {len(FAILS)} 项：{'；'.join(FAILS)}")
        raise SystemExit(1)
    print("✅ r163 spec 自动提取契约全通过")


if __name__ == "__main__":
    main()
