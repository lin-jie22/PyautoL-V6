#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""契约：r154 状态机实验口径 `--stateful-eval`（默认 off，四处接线 + 反证）。

═══ 存在的理由 ═══

r153 把 gen-return 候选形态并进了生产 synth_candidates，但 §9 证默认生产链
触发面 = 0（生产 bug 全单步、pool 无提名）；§11 进一步挖出第四道门槛：
dev/heldout 的 broken_source 全由 synthesize_tasks 的老单步算子造，状态机算子
根本没接进生产。§12 隔离实验（/tmp 原型）证「四处打通 → 合成多步 bug 端到端
8/8 真修」，本契约把这四处接线钉进生产 CLI，且默认关闭保证历史零漂移。

四处接线（全部 default=off，显式 `--stateful-eval on` 才启用）：
  ① pool 首位注入 synth_operators（提名预算 group_size=3 内可上场）
  ② dev task 用状态机算子造 bug（终止丢失，只有多步判据能区分）
  ③ heldout task 同样用状态机题（泛化闸在同一种 bug 上裁）
  ④ dev-env / heldout-env 指向 ms_*（用已有的 --dev-env/--heldout-env 参数）

⛔ 默认 off ⇒ 71 次历史账本、129/1 全量基线、environment.py hash 全部零漂移
（不碰 DEFAULT_MUTATION_KINDS / _Mutator.which / environment.py）。

═══ 组 ══
  A 默认零漂移：parser 默认 stateful_eval=off；off 时 pool 无 synth、dev/heldout
     走老 synthesize_tasks（静态源码断言 default 值 + off 分支不被触发）
  B 参数存在：`--stateful-eval {on,off}` 在 evolve help 里可见且可解析
  C 接线结构（AST 静态断言，四处都接上）：
     C1 pool 首位注入 synth_operators 且在 original pool 构造之后
     C2 dev_src_tasks 有 stateful 替换分支
     C3 rep_ho 有 stateful 替换分支
     C4 _stateful_src_tasks 复用 synthesize_multistep_tasks（同源，非另写判据）
  D 功能证据（同源，直接调生产函数）：
     D1 状态机算子在 ms_split_iter 造出 F2P 且带终止丢失形态
     D2 老单步算子在同源造出的 bug 不含该形态（对照组，证明新考卷才有）
     D3 agent._apply_one('synth_operators') 真能修 D1 的 bug 并全判据绿
  E ⛔ 反证（证明判据不是死代码）：
     E1 摘掉 gen-return 候选 ⇒ D3 的修复 found 回落（非死代码 / 非巧合）
     E2 默认 off 的 pool 里 synth_operators 不在（否则默认链被污染）

跑法（离线、秒级；D 组含一次沙箱合成，约 2–4s）：
    python tests/contract_stateful_eval_test.py
"""
import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
sys.path.insert(0, str(ROOT))

SUPPORTED_MODES = ("default",)
FAILS = []


def ck(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'} {name} {detail if not cond else ''}")
    if not cond:
        FAILS.append(name)


def _src(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def main():
    print("=" * 64)
    print("== A 组：默认零漂移 ==")
    cli_src = _src("aether/cli.py")
    ck("A1 --stateful-eval 默认值 off（历史账本零漂移）",
       '"--stateful-eval", default="off"' in cli_src)
    ck("A2 _stateful 由 stateful_eval==on 决定（默认 False）",
       'getattr(args, "stateful_eval", "off") or "off") == "on"' in cli_src)

    print("== B 组：参数可解析（真实 --help，不靠静态猜）==")
    p = subprocess.run([PY, "-m", "aether.cli", "evolve", "--help"],
                       cwd=str(ROOT), capture_output=True, text=True,
                       timeout=60)
    help_txt = (p.stdout or "") + (p.stderr or "")
    ck("B1 --help rc=0 且列 --stateful-eval {on,off}",
       p.returncode == 0 and "--stateful-eval" in help_txt
       and "{on,off}" in help_txt)

    print("== C 组：四处接线结构（AST 静态断言）==")
    tree = ast.parse(cli_src)
    fn = next((n for n in tree.body
               if isinstance(n, ast.FunctionDef) and n.name == "cmd_evolve"),
              None)
    ck("C0 找到 cmd_evolve", fn is not None)
    body_src = ast.get_source_segment(cli_src, fn) or ""
    ck("C1 pool 首位注入 synth_operators（dict 解包前插）",
       'pool = {"synth_operators":' in body_src and '**pool}' in body_src)
    ck("C2 dev_src_tasks 有 stateful 替换分支",
       "dev_src_tasks = _stateful_src_tasks(" in body_src)
    ck("C3 heldout 有 stateful 替换分支",
       "_ho_stateful = _stateful_src_tasks(" in body_src)
    ck("C4 _stateful_src_tasks 复用 synthesize_multistep_tasks（同源）",
       "synthesize_multistep_tasks(env, max_n=max_n" in body_src)
    ck("C5 grow_for_difficulty 在 stateful 时跳过（dev 不混单步题）",
       "if ho_levels and not _stateful:" in body_src)

    print("== D 组：功能证据（同源调生产函数）==")
    from pathlib import Path as _P
    from aether.environment import (Environment, synthesize_tasks,
                                    DEFAULT_MUTATION_KINDS)
    from aether.multistep_consumer import synthesize_multistep_tasks
    from aether.agent import HarnessAgent
    import aether.synthesize as S

    env = Environment.from_dir(_P(ROOT) / "tasks" / "ms_split_iter")
    ms = synthesize_multistep_tasks(env, max_n=8, timeout=20.0)
    ck("D1 状态机算子造出真 F2P（valid>0）", ms["valid"] > 0,
       f"valid={ms['valid']}")
    if not ms["tasks"]:
        print("  (D2/D3 跳过：状态机算子没造出题)")
    else:
        bug = ms["tasks"][0]["broken_source"]
        import ast as _ast
        fnames = [n.name for n in _ast.parse(bug).body
                  if isinstance(n, _ast.FunctionDef)]
        orig = S.synth_candidates
        gr = [c for c in orig(bug, fnames)
              if c[0].startswith("gen-return@")]
        ck("D1b 状态机 bug 含 gen-return 触发形态", len(gr) >= 1,
           f"gr={[c[0] for c in gr]}")

        # 对照组：老单步算子造的 bug 不含该形态
        rep = synthesize_tasks(env, max_n=20, depth=1,
                               kinds=DEFAULT_MUTATION_KINDS)
        old_gr = sum(1 for t in rep.tasks
                     if any(c[0].startswith("gen-return@")
                            for c in orig(t.broken_source, fnames)))
        ck("D2 对照组：老单步 bug 不含 gen-return 触发形态（新考卷才有）",
           old_gr == 0, f"old_gr={old_gr} n_old={len(rep.tasks)}")

        # 真修：agent 真实分派 + 全判据终裁
        agent = HarnessAgent(envs={env.env_id: env})
        from aether.environment import verify_source
        fixed, applicable = agent._apply_one(
            "synth_operators", bug, env,
            {"env_id": env.env_id, "topic": env.env_id}, [])
        v = verify_source(env, source=fixed, timeout=20.0)
        ck("D3 agent 真修 + 全判据终裁绿（非死代码）",
           applicable and bool(getattr(v, "passed", False)))

        print("== E 组：反证（摘除后回落）==")
        def without_gr(src, focus, max_cands=400):
            return [c for c in orig(src, focus, max_cands)
                    if not c[0].startswith("gen-return@")]
        S.synth_candidates = without_gr
        try:
            r_nogr = S.synthesize_patch(bug, list(env.tests), timeout=20.0)
        finally:
            S.synth_candidates = orig
        r_with = S.synthesize_patch(bug, list(env.tests), timeout=20.0)
        ck("E1 摘 gen-return ⇒ found 回落 False，装回 ⇒ True（非巧合）",
           (not r_nogr.found) and r_with.found,
           f"nogr={r_nogr.found}({r_nogr.gate}) with={r_with.found}({r_with.gate})")
        #: AST 精确定位默认 pool 字典字面量：keys 里不许有 synth_operators
        #: （它只在 `if _stateful:` 的前插分支里，默认 off 时 pool 是老 6 个）。
        pool_keys = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
                if any(isinstance(t, ast.Name) and t.id == "pool"
                       for t in node.targets):
                    keys = [k.value for k in node.value.keys
                            if isinstance(k, ast.Constant)
                            and isinstance(k.value, str)]
                    if "fix_control_flow" in keys:   # 默认 pool 那个 Dict
                        pool_keys = keys
                        break
        ck("E2 默认 pool 字典不含 synth_operators（只在 on 分支前插）",
           "fix_control_flow" in pool_keys
           and "synth_operators" not in pool_keys,
           f"pool_keys={pool_keys}")

    print("=" * 64)
    if FAILS:
        print(f"❌ {len(FAILS)} 项未通过：")
        for f in FAILS:
            print("  ✗", f)
        return 1
    print("✅ r154 四处接线结构 + 同源功能证据 + 反证全通过（默认 off 零漂移）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
