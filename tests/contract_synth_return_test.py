#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""契约：synth_candidates 的 gen-return 候选形态（r153 上生产）。

═══ 存在的理由 ═══

状态机 bug = 删掉健康函数末尾 `return` + 追加 `while True: yield <val>`
（r145 状态机变异算子）。r148 的 gen-unroll 把该块展开成**顺序 yield**
—— 仍多产一个值、不满足多步判据的 `*_stop` 条（要第二次 next 抛
StopIteration）。取证实测 8 个真 F2P env 全停 S3_no_gain。

r153 的新候选形态 gen-return：把该 while 块**替换成 `return`**（恢复终止）。
本契约钉死四件事（与取证四反证 A–D 同款）：

  A 健康源零误伤    —— 健康源码不产出 gen-return 候选
  B 坏源精确命中    —— 状态机 bug 产出 1 条 gen-return 且补丁含 return
  C 反证非死代码    —— 摘掉 gen-return 候选后 synthesize_patch 搜不出
  D 终裁真修        —— 生产 synthesize_patch 在这套判据上全绿
  E 静态结构        —— gen-return 段在 gen-unroll 之后追加（非替换老候选）

跑法（离线、秒级，3.9 起）：
    python tests/contract_synth_return_test.py
"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

#: ⛔ 声明支持的模式（`aether check` 静态读取，不 import）。
SUPPORTED_MODES = ("default",)
MIN_PYTHON = (3, 9)

import aether.synthesize as S  # noqa: E402
from aether.synthesize import synthesize_patch  # noqa: E402

FAILS = []

#: 自包含 toy：健康版 yield 一次后 return；bug 版 yield 一次后无限 yield。
#: ⛔ 带一个 Compare（n > 0）是为了让健康源有老候选 —— 否则 A2「装置没坏」
#:    反证会恒假（健康源本来就无变异点 ⇒ 老候选 0，与 gen-return 无关）。
GOOD = ("def once(n):\n"
        "    if n > 0:\n"
        "        yield n\n"
        "    return\n")
BUG = ("def once(n):\n"
       "    if n > 0:\n"
       "        yield n\n"
       "    while True:\n"
       "        yield n\n")
TESTS = [
    {"name": "once_step0", "call": "next(__g)", "expect": 7,
     "prelude": {"g": "__g = once(7)"}},
    {"name": "once_stop", "call": "next(__g)", "raises": "StopIteration",
     "prelude": {"g": "__g = once(7)"}},
]


def ck(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'} {name} {detail if not cond else ''}")
    if not cond:
        FAILS.append(name)


def _gr_names(cands):
    return [c[0] for c in cands if c[0].startswith("gen-return@")]


def main() -> int:
    print("=" * 74)
    print("契约：synth_candidates 的 gen-return 候选形态（r153 上生产）")
    print("=" * 74)

    print("\n== A 组：健康源零误伤 ==")
    good_gr = _gr_names(S.synth_candidates(GOOD, ["once"]))
    ck("A1 健康源码不产出 gen-return 候选", not good_gr, str(good_gr))
    ck("A2 反证不是空跑：健康源仍产出老候选（装置没坏）",
       len(S.synth_candidates(GOOD, ["once"])) > 0)

    print("\n== B 组：坏源精确命中 ==")
    bug_cands = S.synth_candidates(BUG, ["once"])
    gr = [c for c in bug_cands if c[0].startswith("gen-return@")]
    ck("B1 状态机 bug 产出 1 条 gen-return", len(gr) == 1,
       str([c[0] for c in bug_cands]))
    ck("B2 gen-return 补丁含 return 且不含无限 while",
       bool(gr) and "return" in gr[0][1] and "while True" not in gr[0][1],
       repr(gr[0][1][:80]) if gr else "")
    #: B3 老候选逐字保留：bug 源除 gen-return 外仍有其他候选
    ck("B3 老候选未被 gen-return 替换（非归零）",
       len([c for c in bug_cands if not c[0].startswith("gen-return@")]) > 0,
       str([c[0] for c in bug_cands]))

    print("\n== C 组：反证非死代码（摘掉 gen-return ⇒ 搜不出）==")
    orig = S.synth_candidates

    def _without_gr(source, focus, max_cands=400):
        return [c for c in orig(source, focus, max_cands=max_cands)
                if not c[0].startswith("gen-return@")]

    r_with = synthesize_patch(BUG, TESTS, timeout=10.0)
    ck("C0 装置自检：带 gen-return 时确实找得到（否则 C1 恒真）",
       r_with.found, f"gate={r_with.gate}")
    S.synth_candidates = _without_gr
    try:
        r_without = synthesize_patch(BUG, TESTS, timeout=10.0)
    finally:
        S.synth_candidates = orig
    ck("C1 摘掉 gen-return ⇒ found=False（新算子不是死代码）",
       not r_without.found, f"gate={r_without.gate} found={r_without.found}")
    ck("C2 替身退出后恢复原函数（不污染后续调用）",
       S.synth_candidates is orig)

    print("\n== D 组：终裁真修（非凑数解）==")
    ck("D1 生产 synthesize_patch 找到补丁", r_with.found,
       f"gate={r_with.gate} desc={r_with.desc}")
    ck("D2 补丁让全部判据通过（new_ok == n_tests）",
       r_with.found and r_with.new_ok == r_with.n_tests,
       f"{r_with.new_ok}/{r_with.n_tests}")
    ok, bad, blew = S.score_source(r_with.patch, TESTS, timeout=10.0) \
        if r_with.found else (-1, [], True)
    ck("D3 复跑判据全绿、无 blew", ok == len(TESTS) and not blew,
       f"{ok}/{len(TESTS)} bad={bad} blew={blew}")

    print("\n== E 组：静态结构（gen-return 段在 gen-unroll 之后追加）==")
    tree = ast.parse((ROOT / "aether" / "synthesize.py").read_text(
        encoding="utf-8"))
    fn = next(n for n in tree.body
              if isinstance(n, ast.FunctionDef) and n.name == "synth_candidates")
    src_txt = ast.get_source_segment(
        (ROOT / "aether" / "synthesize.py").read_text(encoding="utf-8"), fn) or ""
    i_unroll = src_txt.find("gen-unroll@")
    i_return = src_txt.find("gen-return@")
    ck("E1 两段都存在", i_unroll >= 0 and i_return >= 0)
    ck("E2 gen-return 追加在 gen-unroll 之后（非替换老候选）",
       i_return > i_unroll >= 0, f"unroll@{i_unroll} return@{i_return}")
    #: E3 新段不引入 `.source` 属性访问 / base 形参（契约 A1/A2 同源约束）
    argnames = {a.arg for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                for a in n.args.args}
    ck("E3 未引入 base/base_src 形参（守 contract_synthesize_test A2）",
       not (argnames & {"base", "base_src"}))
    ck("E4 未引入 `.source` 属性访问（守 contract_synthesize_test A1）",
       not any(isinstance(n, ast.Attribute) and n.attr == "source"
               for n in ast.walk(tree)))

    print("=" * 74)
    if FAILS:
        print(f"❌ {len(FAILS)} 项未通过：")
        for x in FAILS:
            print("  ✗", x)
        return 1
    print("✅ gen-return 候选形态确认：健康零误伤、坏源精确命中、"
          "摘除回落、终裁真修、老候选零替换")
    return 0


if __name__ == "__main__":
    sys.exit(main())
