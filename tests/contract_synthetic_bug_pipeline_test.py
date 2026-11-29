"""契约：合成 bug 闭环 pipeline（r173，synthetic 口径）。

自包含（内存 toy），不依赖真实 repo，离线可回归。
反证组证明断言不是死代码、判据不自证、synthetic 不冒充 real。
"""
import ast
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import aether.synthetic_bug_pipeline as P

FAILS = []


def ck(name, cond, detail=""):
    if not cond:
        FAILS.append(f"{name}: {detail}")
        print(f"  FAIL {name}: {detail}")
    else:
        print(f"  PASS {name}")


# 自包含 toy：能建 3 步判据、两类算子都能变异
TOY = '''
def tail(items, n):
    seen = 0
    for x in items:
        seen += 1
        if seen > n:
            return
        yield x
'''

# 无法建判据的 toy（无生成器）
NO_GEN = '''
def add(a, b):
    return a + b
'''


def main():
    print("契约：合成 bug 闭环 pipeline（r173）")

    rep = P.synthesize_and_repair(TOY)
    print("--- A 真实闭环 ---")
    ck("A1 两条合成路径都检查", rep["n_checked"] == 2, str(rep["n_checked"]))
    ck("A2 都 F2P", rep["n_f2p"] == 2, str(rep["n_f2p"]))
    ck("A3 都 found", rep["n_found"] == 2, str(rep["n_found"]))
    ck("A4 都独立对拍修复", rep["n_repaired"] == 2, str(rep["n_repaired"]))
    ck("A5 两类 kind 齐", {i["synthetic_kind"] for i in rep["items"]} ==
       set(P.SYNTHETIC_KINDS), str([i["synthetic_kind"] for i in rep["items"]]))

    print("--- B fn_eq 拒收（反证：合成没真改动不算缺陷）---")
    # 反证组：把 mutate 换成恒等（body 不动），pipeline 应拒收、n_checked 不进 F2P
    orig = P._mutate
    P._mutate = lambda src, kind, which: (src, "identity-noop")
    try:
        eq_rep = P.synthesize_and_repair(TOY)
        ck("B1 fn_eq 被拒收", eq_rep["unknowns"].get("fn_eq_rejected", 0) == 2,
           str(eq_rep["unknowns"]))
        ck("B2 fn_eq 不产生 F2P", eq_rep["n_f2p"] == 0, str(eq_rep["n_f2p"]))
    finally:
        P._mutate = orig

    print("--- C 健康源非全绿拒收（反证：判据无效不算缺陷）---")
    orig_score = P.score_source
    P.score_source = lambda src, tests, timeout=10, pkg=None: (0, ["forced"], False)
    try:
        c_rep = P.synthesize_and_repair(TOY)
        ck("C1 健康源非全绿被拒", c_rep["unknowns"].get("healthy_not_green", 0) == 1,
           str(c_rep["unknowns"]))
        ck("C2 无效判据不进搜索", c_rep["n_checked"] == 0, str(c_rep["n_checked"]))
    finally:
        P.score_source = orig_score

    print("--- D found → 独立对拍 == healthy（排除判据自证）---")
    for it in rep["items"]:
        ck(f"D-{it['synthetic_kind']} found 必带独立对拍",
           it.get("found") and it.get("independent_eq_healthy") is True,
           str({k: it.get(k) for k in ("found", "independent_eq_healthy")}))
    # 反证组：让补丁与健康源行为不同，n_repaired 必须掉到 0。
    # ⛔ 不能两侧都返回同一个恒值——那样 [False]==[False] 仍为真，反证失效。
    # 按调用次序：pipeline 先对拍 patch、再对拍 healthy ⇒ 交替返回 False/True。
    orig_beh = P._independent_behavior
    _flip = [False]

    def _beh_mismatch(src, tests, prelude):
        cur = _flip[0]
        _flip[0] = not _flip[0]
        return [cur]

    P._independent_behavior = _beh_mismatch
    try:
        d_rep = P.synthesize_and_repair(TOY)
        ck("D3 对拍恒不等 ⇒ n_repaired=0（反证非死代码）",
           d_rep["n_found"] == 2 and d_rep["n_repaired"] == 0,
           f"found={d_rep['n_found']} repaired={d_rep['n_repaired']}")
    finally:
        P._independent_behavior = orig_beh

    print("--- E synthetic 标注不可冒充 real ---")
    ck("E1 顶层 bug_origin=synthetic", rep["bug_origin"] == "synthetic",
       str(rep["bug_origin"]))
    ck("E2 每条 item 都标注 synthetic",
       all(i["bug_origin"] == "synthetic" for i in rep["items"]),
       str([i.get("bug_origin") for i in rep["items"]]))
    ck("E3 每条都带 evidence_id",
       all(i.get("evidence_id") for i in rep["items"]))
    ck("E4 每条都带搜索边界+未知",
       all(i.get("search_boundary") and "remaining_unknowns" in i
           for i in rep["items"]))

    print("--- F 默认零漂移（r177 接线后：仅显式子命令，evolve/老 producer 仍零引用）---")
    cli_src = (Path(__file__).resolve().parent.parent / "aether" / "cli.py").read_text()
    evo_src = (Path(__file__).resolve().parent.parent / "aether" / "synthesize.py").read_text()
    #: ⛔ r177：F1 从「零引用」升级为「只被显式 cmd_repair_synthetic 引用」。
    #:    绝不删断言降强度——把「模块名出现在哪个函数里」用 AST 钉死：
    #:    除 cmd_repair_synthetic 外，cli.py 其余部分不得引用该模块。
    cli_tree = ast.parse(cli_src)
    ref_funcs = []
    for node in ast.walk(cli_tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            hit = any(
                (isinstance(x, ast.ImportFrom) and (x.module or "") == "synthetic_bug_pipeline")
                or (isinstance(x, ast.Call) and isinstance(x.func, ast.Name)
                    and x.func.id == "synthesize_and_repair")
                for x in ast.walk(node))
            if hit:
                ref_funcs.append(node.name)
    ck("F1 cli.py 仅 cmd_repair_synthetic 引用合成闭环（他处零引用）",
       ref_funcs == ["cmd_repair_synthetic"], str(ref_funcs))
    ck("F2 synthesize.py 零引用 synthetic_bug_pipeline",
       "synthetic_bug_pipeline" not in evo_src)

    print("--- G 无生成器 fail-closed ---")
    g_rep = P.synthesize_and_repair(NO_GEN)
    ck("G1 无生成器零检查不假报", g_rep["n_checked"] == 0 and g_rep["n_found"] == 0,
       str(g_rep["unknowns"]))

    print("--- H r177 CLI 接线（调用点 + 真跑，不是只注册了子命令）---")
    import aether.cli as cli_mod
    # H0 分派表有这个子命令，且指向 cmd_repair_synthetic（行为面之外先钉静态接线）
    ck("H0 CLI 分派表注册 repair-synthetic → cmd_repair_synthetic",
       "repair-synthetic" in cli_src and "cmd_repair_synthetic" in cli_src)
    # H1 真跑 CLI：从健康源命令行跑到闭环产出（skill：测了能跑 != 测了被调用）
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "healthy.py"
        src.write_text(TOY, encoding="utf-8")
        out = Path(td) / "out.json"
        args = SimpleNamespace(source=str(src), generator="", kinds="stateful,stateful_op",
                               which=0, max_steps=8, max_runs=200, timeout=10.0,
                               out=str(out))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli_mod.cmd_repair_synthetic(args)
        cli_rep = json.loads(buf.getvalue())
    ck("H1 cmd_repair_synthetic 真跑 rc=0 且闭环有产出",
       rc == 0 and cli_rep["n_checked"] > 0 and cli_rep["n_repaired"] > 0,
       f"rc={rc} n_checked={cli_rep.get('n_checked')} n_repaired={cli_rep.get('n_repaired')}")
    # H2 口径不可伪造：CLI 入口跑出来的 bug_origin 仍恒 synthetic
    ck("H2 CLI 产物 bug_origin 仍 synthetic（无参数可改 real）",
       cli_rep["bug_origin"] == "synthetic"
       and all(i["bug_origin"] == "synthetic" for i in cli_rep["items"]))
    # H3 fail-closed：--source 不是文件 → rc=2，不静默成功
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc_bad = cli_mod.cmd_repair_synthetic(SimpleNamespace(source="/nonexistent/xx.py"))
    ck("H3 --source 非文件 fail-closed rc=2", rc_bad == 2, str(rc_bad))

    print("\n结果：%d 项失败" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    if FAILS:
        sys.exit(1)
    print("契约全绿")


if __name__ == "__main__":
    main()
