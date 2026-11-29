"""契约：合成 bug 闭环 pipeline（r173，synthetic 口径）。

自包含（内存 toy），不依赖真实 repo，离线可回归。
反证组证明断言不是死代码、判据不自证、synthetic 不冒充 real。
"""
import ast
import sys
from pathlib import Path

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

    print("--- F 默认零漂移（不进 CLI/老 producer）---")
    cli_src = (Path(__file__).resolve().parent.parent / "aether" / "cli.py").read_text()
    ck("F1 cli.py 零引用 synthetic_bug_pipeline",
       "synthetic_bug_pipeline" not in cli_src)
    evo_src = (Path(__file__).resolve().parent.parent / "aether" / "synthesize.py").read_text()
    ck("F2 synthesize.py 零引用 synthetic_bug_pipeline",
       "synthetic_bug_pipeline" not in evo_src)

    print("--- G 无生成器 fail-closed ---")
    g_rep = P.synthesize_and_repair(NO_GEN)
    ck("G1 无生成器零检查不假报", g_rep["n_checked"] == 0 and g_rep["n_found"] == 0,
       str(g_rep["unknowns"]))

    print("\n结果：%d 项失败" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    if FAILS:
        sys.exit(1)
    print("契约全绿")


if __name__ == "__main__":
    main()
