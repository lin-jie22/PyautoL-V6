"""契约：r155 泛化闸可选判别轴（form）+ easy 形态非恒绿（默认零漂移）。

触发原因：r154 状态机题只有单层 hard ⇒ `discriminative=False` ⇒
即便 synth_operators 真修也永久 inconclusive（第 66 条判据自锁）。

本契约守四条（对应 §13.9 反证 1–4）：
  1. form 轴双层时放行，单层候选只涨一层 ⇒ partial/inconclusive（不许放行）；
  2. 轴/层标签封闭词表：候选自造标签 ⇒ 构造期拒绝（标准不可被改写）；
  3. 默认 difficulty 轴逐字同结论、零标签 ⇒ discriminative=None 照旧放行；
  4. easy 形态不含 gen-return 正解（新层不会恒绿，防第二次自锁）。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _ok(tid):
    from aether.verifier import Check, Verdict
    return Verdict(passed=True, checks=(Check(tid, True, "got=1 expect=1"),),
                   evidence={"env": tid})


def _bad(tid):
    from aether.verifier import Check, Verdict
    return Verdict(passed=False, checks=(Check(tid, False, "got=0 expect=1"),),
                   evidence={"env": tid})


def main():
    from aether.generalization import (AXES, FORM_LEVELS, GeneralizationGate,
                                       make_heldout)
    from aether.genome import Harness
    from aether.nongression import FrozenTask
    from aether.stateful_mutator import (STATEFUL_OP_KIND, mutate_stateful_op)
    from aether.synthesize import synth_candidates

    fails = []

    def ck(name, cond, extra=""):
        print(("  PASS " if cond else "  FAIL ") + name
              + (f" — {extra}" if extra and not cond else ""))
        if not cond:
            fails.append(name)

    # ── A：三态与默认轴 ─────────────────────────────────────────
    print("A 组：判别轴三态（无标签/单层/双层）")
    dev = [FrozenTask(task_id=f"dev{i}", spec={"env": "A"})
           for i in range(4)]
    ho = [FrozenTask(task_id=f"ho{i}", spec={"env": "B"})
          for i in range(4)]
    strata = {"ho0": "op_flip", "ho1": "op_flip",
              "ho2": "term_loss", "ho3": "term_loss"}
    dev_strata = {"dev0": "op_flip", "dev1": "op_flip",
                  "dev2": "term_loss", "dev3": "term_loss"}

    def gate(strata_=None, axis="difficulty", difficulty=None):
        return GeneralizationGate(
            make_heldout("B", ho, difficulty=difficulty,
                         axis=axis, strata=strata_),
            dev_task_ids=[t.task_id for t in dev])

    s2 = gate(strata, "form")
    ck("A1 form 双层 ⇒ discriminative=True",
       s2.suite.discriminative is True)
    s1 = gate({"ho0": "op_flip", "ho1": "op_flip",
               "ho2": "op_flip", "ho3": "op_flip"}, "form")
    ck("A2 form 单层 ⇒ discriminative=False（有证据的判别力不足）",
       s1.suite.discriminative is False)
    s0 = gate()
    ck("A3 无标签 ⇒ discriminative=None（未测，不拦）",
       s0.suite.discriminative is None)
    ck("A4 默认轴与词表封闭（不许自造轴）",
       AXES == ("difficulty", "form")
       and FORM_LEVELS == ("term_loss", "op_flip"))

    # ── B：裁决行为（双层放行 / 单层拦 / 旧轴同结论）──────────────
    print("B 组：裁决行为与反证 1")

    def runner2(h, spec):
        tid = spec.get("env", "")
        # runner 只收到 spec；用 name 字段传 task_id（下面重建 suite 时注入）。
        form = spec.get("form", "")
        if "gen" in h.skills:
            return _ok(tid)
        if "op_only" in h.skills and form == "op_flip":
            return _ok(tid)
        return _bad(tid)

    def mk_ho(with_form):
        out = []
        for t in ho:
            sp = dict(t.spec)
            if with_form:
                sp["form"] = strata[t.task_id]
            out.append(FrozenTask(t.task_id, sp))
        return out

    ho2 = mk_ho(True)
    g2 = GeneralizationGate(
        make_heldout("B", ho2, axis="form", strata=strata),
        dev_task_ids=[t.task_id for t in dev])
    base, full = Harness(), Harness(skills={"gen": "通用修法"})
    pr = g2.probe(base, full, runner2, dev_gain=1.0,
                  dev_by_difficulty={"op_flip": 1.0, "term_loss": 1.0})
    ck("B1 两层都涨 ⇒ generalize 放行且 axis=form",
       pr.verdict == "generalize" and pr.axis == "form"
       and pr.discriminative is True, str(pr.to_dict()))

    op_only = Harness(skills={"op_only": "只修一类"})
    pr2 = g2.probe(base, op_only, runner2, dev_gain=1.0,
                   dev_by_difficulty={"op_flip": 1.0, "term_loss": 1.0})
    #: ⛔ 单层样本不足时闸按 thin/inconclusive 拦（同样是 fail-closed），
    #:    这里守的是"不许放行"，不是逼它用某一个拦截名。
    ck("B2 ⛔ 反证：只在 op_flip 涨 ⇒ 拦截（partial/inconclusive，不放量）",
       pr2.verdict in ("partial", "inconclusive") and pr2.blocks,
       str(pr2.to_dict()))

    g1 = GeneralizationGate(
        make_heldout("B", ho2, axis="form",
                     strata={k: "op_flip" for k in strata}),
        dev_task_ids=[t.task_id for t in dev])
    pr3 = g1.probe(base, full, runner2, dev_gain=1.0,
                   dev_by_difficulty={"op_flip": 1.0, "term_loss": 1.0})
    ck("B3 ⛔ 反证：单层 held-out 即便全绿也拦（第 66 条自锁保留）",
       pr3.verdict == "inconclusive" and pr3.discriminative is False,
       str(pr3.to_dict()))

    g0 = GeneralizationGate(make_heldout("B", ho2),
                            dev_task_ids=[t.task_id for t in dev])
    pr4 = g0.probe(base, full, runner2, dev_gain=1.0,
                   dev_by_difficulty={"op_flip": 1.0, "term_loss": 1.0})
    ck("B4 默认无标签 ⇒ 旧行为逐字保留（放行、discriminative=None）",
       pr4.verdict == "generalize" and pr4.discriminative is None
       and pr4.axis == "difficulty", str(pr4.to_dict()))

    # ── C：标签不可写 + 跨 env H1 ────────────────────────────────
    print("C 组：封闭词表 + H1 不重叠")

    try:
        GeneralizationGate(
            make_heldout("B", ho2, axis="form",
                         strata={k: "candidate_written" for k in strata}),
            dev_task_ids=[t.task_id for t in dev])
        ck("C1 ⛔ 候选自造层标签 ⇒ 构造期拒绝", False, "竟然通过")
    except ValueError as e:
        ck("C1 ⛔ 候选自造层标签 ⇒ 构造期拒绝", "未知层标签" in str(e), str(e))

    ck("C2 form 轴 dev/ho 的层键相同（同层对照成立）",
       set(strata.values()) == set(dev_strata.values()))
    ck("C3 dev/ho 任务 id 零重叠（H2 结构闸）",
       not ({t.task_id for t in dev} & {t.task_id for t in ho}))

    # ── D：easy 层非恒绿（反证 4）────────────────────────────────
    print("D 组：easy 层不与 gen-return 正解重合")
    from aether.environment import Environment
    e = Environment.from_dir(ROOT / "tasks" / "ms_backoff_iter")
    bug, _desc = mutate_stateful_op(e.source, which=33)
    fns = [n.name for n in __import__("ast").parse(bug).body
           if isinstance(n, (__import__("ast").FunctionDef,
                             __import__("ast").AsyncFunctionDef))]
    cands = [c for c in synth_candidates(bug, fns)
             if c[0].startswith("gen-return@")]
    ck("D1 easy bug 上 gen-return 候选数=0（不会恒绿）",
       len(cands) == 0, f"n={len(cands)}")
    ck("D2 新形态独立 kind，不进老 kind 全集",
       STATEFUL_OP_KIND == "stateful_op")

    # ── E：CLI 默认零漂移 ───────────────────────────────────────
    print("E 组：CLI 默认口径零漂移")
    cli_src = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")
    ck("E1 --gate-axis 默认 difficulty",
       '"--gate-axis", default="difficulty"' in cli_src)
    ck("E2 dev/ho 池默认空且重叠 ⇒ SystemExit（不是静默换卷）",
       "set(_dev_pool) & set(_ho_pool)" in cli_src
       and "raise SystemExit" in cli_src)
    ck("E3 层标签来自 task.kind ⇒ form，而非 reward",
       '("stateful_op", "op_flip")' in cli_src
       and "t.form = label" in cli_src)

    print("=" * 62)
    if fails:
        print("❌ 失败 %d 项：%s" % (len(fails), "；".join(fails)))
        raise SystemExit(1)
    print("✅ r155 判别轴 + easy 层反证全通过（默认 difficulty 零漂移）")


if __name__ == "__main__":
    main()
