#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""契约：synth_candidates 的 eof-guard 候选形态（r159 上生产）。

═══ 存在的理由 ═══
boltons f1034b0「JSONLIterator EOF 无换行无限 read」是**真实 commit 缺陷**：
`while '\\n' not in cur: cur = fo.read(bsize)` 在读到 EOF（空串）后条件恒真
⇒ 无限 read。真 fix 的 F2P 点就是在 read 后插入 `if not cur: return`
（§18 决定性对拍：点1 单点 ok=2/2，点2 binop-flip 无效）。

老 synth_candidates 三类变异点（cmp / int±1 / binop-flip）全是「改已有
节点属性」，**无一类能插入语句** ⇒ 修复点结构性射程外。r159 新增
eof-guard：仅当 (a) read 结果的变量名参与 while test、(b) 体内尚无该
变量的 `not`-guard 时，在 read 后插入 `if not var: return`。

守七条：
  A 健康源零误伤    —— 健康源码不产出 eof-guard 候选（已有 guard）
  B 坏源精确命中    —— bug 产出 1 条 eof-guard 且补丁含 `if not cur: return`
  C 唯一修复        —— bug 全部候选里只有 eof-guard 能过精确判据
  D 反证非死代码    —— 摘掉 eof-guard ⇒ 无候选过判据（不是巧合/恒绿）
  E 精确性反证      —— 粗糙版（所有 while-read 都插）会误伤健康源，
                        生产版的「变量名参与 test」判据不会
  F 形态尺子登记    —— eof-guard 类别已登记进 probe_shape_ruler
  G 静态结构        —— eof-guard 段追加在 gen-return 之后、不改老候选
  H 构造期失败窄豁免 —— r160：sideeffect 构造期炸降级为行为失败后能搜出真修，
                        但 score_source 语义不变、非 sideeffect 的 prelude 失败仍 S0

⛔ 本契约自包含（内存 toy，构造期无限 read 由 BoundedIO 兜底），不依赖
   真实 repo；真实 repo 读数写在报告 §18。离线可回归，3.9 起。
"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SUPPORTED_MODES = ("default",)
MIN_PYTHON = (3, 9)

import aether.synthesize as S  # noqa: E402
from aether.synthesize import synthesize_patch  # noqa: E402

#: 健康源：构造期 read-while，读空（EOF）时 return（真实修复形态）。
#: cur 参与 while test；read 结果是 Assign 目标 ⇒ eof-guard 判据的精确
#: 触发条件（变量名参与 test + 无 not-guard）。健康源已有 guard ⇒ 零命中。
HEALTHY = """class Tail:
    def __init__(self, reader):
        self.items = []
        cur = reader(1)
        while '\\n' not in cur:
            cur = reader(1)
            if not cur:
                return
            self.items.append(cur)
"""
#: bug：删掉 EOF guard ⇒ 读空后 while 条件恒真 ⇒ 无限 read。
BUG = HEALTHY.replace("            if not cur:\n                return\n", "")

FAILS = []


def ck(name, cond, detail=""):
    print(("  PASS " if cond else "  FAIL ") + name
          + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def _eg(cands):
    return [c for c in cands if c[0].startswith("eof-guard@")]


def main():
    from aether.sideeffect_worldgen import (
        SIDEEFFECT_KIND, SideEffectSpec, build_sideeffect_tasks)

    print("=" * 74)
    print("契约：synth_candidates 的 eof-guard 候选形态（r159）")
    print("=" * 74)

    # 判据由健康源实跑生成（gold 不可由候选提供，skill 契约①）
    spec = SideEffectSpec(
        setup="__fo = BoundedIO('abc')\n__it = Tail(__fo.read)",
        call="len(__it.items)", expect=2, reads_limit=50)
    built = build_sideeffect_tasks(HEALTHY, spec, timeout=6)
    tasks = built["tasks"]

    print("\n== A 组：健康源零误伤 ==")
    h_all = S.synth_candidates(HEALTHY, ["Tail"])
    ck("A1 健康源 gold 实跑真值 reads=4",
       built["valid"] and built["gold"]["reads"] == 4, str(built["gold"]))
    ck("A2 精确判据是产出+精确读数两条",
       len(tasks) == 2 and tasks[1]["call"] == "__fo.reads == 4"
       and tasks[0]["name"] == "side_output",
       str([t["call"] for t in tasks]))
    ck("A3 健康源不产出 eof-guard 候选（已有 guard）",
       not _eg(h_all), str([c[0] for c in _eg(h_all)]))
    ck("A4 装置自检：健康源有其他老候选（非因无变异点恒真）",
       len(h_all) > 0, f"n={len(h_all)}")

    print("\n== B 组：坏源精确命中 ==")
    b_all = S.synth_candidates(BUG, ["Tail"])
    eg = _eg(b_all)
    ck("B1 bug 产出恰好 1 条 eof-guard", len(eg) == 1,
       str([c[0] for c in eg]))
    ck("B2 eof-guard 补丁含 `if not cur:` + `return`",
       bool(eg) and "if not cur:" in eg[0][1] and "return" in eg[0][1])
    ck("B3 老候选未被替换（bug 除 eof-guard 外仍有候选）",
       len([c for c in b_all if not c[0].startswith("eof-guard@")]) > 0)

    print("\n== C 组：唯一修复（不是恒绿假象）==")
    ok_bug, _bad, bl_bug = S.score_source(BUG, tasks, timeout=6)
    ck("C1 bug 在精确判据下 fail-closed（构造期炸算红）",
       ok_bug <= 0 and bl_bug, f"ok={ok_bug} blown={bl_bug}")
    passing = [c[0] for c in b_all
               if (lambda o: o[0] == len(tasks) and not o[2])(
                   S.score_source(c[1], tasks, timeout=6))]
    ck("C2 bug 全部候选里只有 eof-guard 过判据",
       passing == ["eof-guard@5"] or (len(passing) == 1
                                      and passing[0].startswith("eof-guard@")),
       str(passing))
    ok_eg, bad_eg, bl_eg = S.score_source(eg[0][1], tasks, timeout=6) if eg else (-1, [], True)
    ck("C3 eof-guard 候选复跑全绿、无 blew",
       ok_eg == len(tasks) and not bl_eg and not bad_eg,
       f"{ok_eg}/{len(tasks)} bad={bad_eg}")

    print("\n== D 组：反证非死代码（摘掉 eof-guard ⇒ 无候选能修）==")
    orig = S.synth_candidates

    def _without_eg(source, focus, max_cands=400):
        return [c for c in orig(source, focus, max_cands=max_cands)
                if not c[0].startswith("eof-guard@")]

    S.synth_candidates = _without_eg
    try:
        passing_wo = [c[0] for c in _without_eg(BUG, ["Tail"])
                      if (lambda o: o[0] == len(tasks) and not o[2])(
                          S.score_source(c[1], tasks, timeout=6))]
    finally:
        S.synth_candidates = orig
    ck("D1 摘掉 eof-guard ⇒ 无候选过判据（新算子不是死代码）",
       not passing_wo, str(passing_wo))
    ck("D2 替身退出后恢复原函数（不污染后续调用）",
       S.synth_candidates is orig)

    print("\n== E 组：精确性反证（粗糙版误伤 vs 生产版零误伤）==")
    def _rough(t, _g=None):
        changed = False
        for fn in ast.walk(t):
            for n in ast.walk(fn):
                if not isinstance(n, ast.While):
                    continue
                for s in n.body:
                    if not (isinstance(s, ast.Assign)
                            and isinstance(s.value, ast.Call)):
                        continue
                    v = next((x.id for x in s.targets
                              if isinstance(x, ast.Name)), None)
                    if not v:
                        continue
                    guard = ast.If(
                        test=ast.UnaryOp(op=ast.Not(), operand=ast.Name(
                            id=v, ctx=ast.Load())),
                        body=[ast.Return()], orelse=[])
                    ast.copy_location(guard, s)
                    n.body.insert(n.body.index(s) + 1, guard)
                    changed = True
                    break
        return t if changed else None

    rough_src, _m = S.render_patch(HEALTHY, HEALTHY, _rough)
    ck("E1 粗糙版会误伤健康源（证明精确判据非多余）",
       bool(rough_src and rough_src != HEALTHY))
    ck("E2 生产版对健康源零误伤（精确判据生效）",
       not _eg(h_all), str([c[0] for c in _eg(h_all)]))

    print("\n== F 组：形态尺子登记 ==")
    import importlib.util
    sp = importlib.util.spec_from_file_location(
        "probe_shape_ruler", ROOT / "scripts" / "probe_shape_ruler.py")
    ruler = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(ruler)
    m = getattr(ruler, "_SYNTH_DESC_MAP", {})
    ck("F1 eof-guard 类别已在尺子登记（否则 L3 静默低估射程）",
       "eof-guard" in m, f"map keys={sorted(m)}")
    ck("F2 bug 的 eof-guard 类别尺子认识",
       not ({c[0].split("@")[0] for c in eg} - set(m)),
       str({c[0].split("@")[0] for c in eg} - set(m)))

    print("\n== G 组：静态结构（追加在 gen-return 之后）==")
    txt = (ROOT / "aether" / "synthesize.py").read_text(encoding="utf-8")
    i_ret = txt.find("gen-return@")
    i_eof = txt.find("eof-guard@")
    ck("G1 eof-guard 段在 gen-return 之后（非替换老候选）",
       i_eof > i_ret >= 0, f"return@{i_ret} eof@{i_eof}")
    tree = ast.parse(txt)
    argnames = {a.arg for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                for a in n.args.args}
    ck("G2 未引入 base/base_src 形参（守 contract_synthesize_test A2）",
       not (argnames & {"base", "base_src"}))
    ck("G3 未引入 `.source` 属性访问（守 contract_synthesize_test A1）",
       not any(isinstance(n, ast.Attribute) and n.attr == "source"
               for n in ast.walk(tree)))

    print("\n== H 组：构造期失败窄豁免（r160，synthesize_patch 基线分支）==")
    #: H 组钉死缺口③的破法边界：sideeffect 判据的构造期失败被记成 import
    #: error 时，本层降级为行为失败、继续搜；但 score_source 公开语义不变、
    #: 非 sideeffect 判据的 prelude 失败仍 S0 停机（S0 格不破）。
    ck("H1 bug 基线 score_source 语义不变（仍 blew=True，契约 C1 同源）",
       S.score_source(BUG, tasks, timeout=6)[2] is True)
    ck("H2 _is_sideeffect_tests 身份判据精确（sideeffect 真、普通判据假）",
       S._is_sideeffect_tests(tasks) is True
       and S._is_sideeffect_tests(
           [{"name": "x", "call": "f()", "prelude": {}}]) is False)
    r_end = synthesize_patch(BUG, tasks, timeout=6)
    ck("H3 端到端：构造期失败降级后搜出真修复（found + eof-guard）",
       r_end.found and r_end.desc.startswith("eof-guard@")
       and r_end.base_ok == 0 and r_end.focus == ("Tail",),
       f"base={r_end.base_ok} focus={r_end.focus} desc={r_end.desc}")
    ok_patch, _bad_patch, blew_patch = S.score_source(
        r_end.patch, tasks, timeout=6) if r_end.found else (-1, [], True)
    ck("H4 搜出的补丁复跑全绿、无 blew",
       ok_patch == len(tasks) and not blew_patch,
       f"{ok_patch}/{len(tasks)} blew={blew_patch}")
    #: 反证：非 sideeffect 的多步判据 setup 失败（未定义名）仍 S0 停机。
    ms_tests = [{"name": "ms_step", "call": "next(__g)", "expect": 1,
                 "prelude": {"g": "__g = broken_generator()"}}]
    r_ms = synthesize_patch("def ok_fn(): return 1\n", ms_tests, timeout=6)
    ck("H5 ⛔ 非 sideeffect 的 prelude 失败仍 S0_blew 停机（豁免不越界）",
       r_ms.base_ok == -1 and r_ms.n_blew >= 1 and not r_ms.found
       and r_ms.gate == "S0_blew",
       f"base={r_ms.base_ok} gate={r_ms.gate} found={r_ms.found}")

    print("\n== I 组：r162 单次插入（去重复 guard，行为等价）==")
    def _count_guards(src, var="cur"):
        """AST 精确数 `if not <var>:` guard，不依赖行号（fallback 会重排行）。"""
        return sum(
            1 for x in ast.walk(ast.parse(src))
            if isinstance(x, ast.If)
            and isinstance(x.test, ast.UnaryOp)
            and isinstance(x.test.op, ast.Not)
            and isinstance(x.test.operand, ast.Name)
            and x.test.operand.id == var)

    # 坏源产出的 eof-guard 候选：目标 While 只应插 1 个 guard。
    ck("I1 bug 候选恰好 1 个 not-cur guard（非重复 4 个）",
       len(eg) == 1 and _count_guards(eg[0][1]) == 1,
       f"guard={_count_guards(eg[0][1]) if eg else 'N/A'}")
    # 端到端补丁同样只 1 个 guard（真实 repo 曾为 4，见报告 §24）。
    ck("I2 端到端补丁恰好 1 个 not-cur guard",
       r_end.found and _count_guards(r_end.patch) == 1,
       f"guard={_count_guards(r_end.patch) if r_end.found else 'N/A'}")
    # 反证非死代码：单次版仍过判据（H4 已证复跑绿），且 bug 仍红（C1）。
    ck("I3 单次 guard 仍唯一命中（判据没被重复 guard 撑绿）",
       ok_eg == len(tasks) and not bl_eg and ok_bug <= 0 and bl_bug,
       f"eg={ok_eg} bug={ok_bug}")

    print("=" * 74)
    if FAILS:
        print(f"❌ {len(FAILS)} 项未通过：")
        for x in FAILS:
            print("  ✗", x)
        return 1
    print("✅ eof-guard 候选形态确认：健康零误伤、坏源唯一命中、"
          "非死代码、精确性有牙、尺子已登记")
    return 0


if __name__ == "__main__":
    sys.exit(main())
