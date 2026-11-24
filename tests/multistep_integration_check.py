"""契约（r152）：默认并入建卷 —— verify_source 吃 prelude + 物化 env + 开关。

⛔ `_check.py` 命名绕开 discover（不进全量判据面、零钉死），手动单跑。

r151 消费链绕开 verify_source 自建 score_source 通道，能造真 F2P，但
**进化终裁 runner（agent.py:455）写死调 verify_source** ⇒ 多步题在终裁点
健康源/bug 源都判 import 红 = 双向红废题。r152 让 verify_source 像
score_source 一样汇总 test 级 prelude，使整条建卷链 + 终裁自动吃多步判据。

破的断点 / 反证：
  · A 组：verify_source 对多步 env 健康绿 + bug 红（终裁点真立体）；
  · B 组：老 14 env / 159 判据零漂移（spec 字节不变，尺子没被动）；
  · C 组：物化 10 个 ms_* env 健康全绿、能被 from_dir/discover 加载；
  · D 组：--multistep on/off 的 env 集（14/4），off 逐字复现老口径；
  · E 组反证：把 verify_source 的 prelude 汇总去掉（内存事故版）后，
    多步 env 终裁退回双向红 ⇒ 证明这段汇总不是死代码。

跑法（离线，秒级）：
    python tests/multistep_integration_check.py [--json]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aether.environment import (Environment, verify_source,  # noqa: E402
                                run_in_sandbox)
from aether.cli import DEFAULT_ENVS, discover_envs, env_roles  # noqa: E402

CHECKS = []


def ck(name, cond, detail=""):
    CHECKS.append((name, bool(cond), detail))
    print(f"  {'PASS' if cond else 'FAIL'} {name} {detail if not cond else ''}")


TASKS = ROOT / "tasks"


def _ms_env(env_id):
    return Environment.from_dir(TASKS / env_id)


def main():
    print("A 组：verify_source 终裁点能判多步题（健康绿 + bug 红）")
    env = _ms_env("ms_split_iter")
    hv = verify_source(env, source=env.source, timeout=15.0)
    ck("A1 多步 env 健康源 verify_source 全绿",
       hv.passed and hv.n_passed == len(hv.checks),
       f"passed={hv.passed} {hv.n_passed}/{len(hv.checks)}")
    # 用 r145 状态机算子造真「该停不停」bug（不手工拼源码，避免恒真反证）
    from aether.multistep_consumer import synthesize_multistep_tasks
    synth = synthesize_multistep_tasks(env, max_n=8, timeout=15.0)
    ck("A2a 消费链能对该 env 造出真 F2P", synth["valid"] > 0,
       f"valid={synth['valid']} attempted={synth['attempted']}")
    if synth["tasks"]:
        bug_src = synth["tasks"][0]["broken_source"]
        bv = verify_source(env, source=bug_src, timeout=15.0)
        ck("A2b 该停不停 bug 经终裁 verify_source 判红",
           not bv.passed,
           f"passed={bv.passed} {bv.n_passed}/{len(bv.checks)}")

    print("B 组：老 14 env 零漂移（尺子没被改写）")
    old_envs = [d for d in TASKS.iterdir()
                if (d / "tests.json").is_file()]
    n_with_prelude = 0
    n_tests = 0
    for d in old_envs:
        e = Environment.from_dir(d)
        for t in e.tests:
            n_tests += 1
            if t.get("prelude"):
                n_with_prelude += 1
    ck("B1 老 env 恰好 14 个", len(old_envs) == 14, str(len(old_envs)))
    ck("B2 老 159 判据零 prelude ⇒ spec 字节不变",
       n_tests == 159 and n_with_prelude == 0,
       f"tests={n_tests} with_prelude={n_with_prelude}")
    # 无 prelude 时 verify_source 传 None ⇒ spec 不含 prelude 键
    e0 = Environment.from_dir(TASKS / "stateflow")
    v0 = verify_source(e0, timeout=15.0)
    ck("B3 老 env 判定仍正常（非全红）",
       v0.n_passed > 0, f"{v0.n_passed}/{len(v0.checks)}")

    print("C 组：物化 ms_* env 健康全绿、可加载")
    ms_ids = [n for n in discover_envs(TASKS) if n.startswith("ms_")]
    ck("C1 物化 10 个 ms_* env", len(ms_ids) == 10, str(len(ms_ids)))
    all_green = True
    for n in ms_ids:
        v = verify_source(_ms_env(n), timeout=15.0)
        if not (v.passed and v.n_passed == len(v.checks)):
            all_green = False
            print(f"     BAD {n}: {v.n_passed}/{len(v.checks)} {(v.error or '')[:50]}")
    ck("C2 全部 ms_* env 健康源 verify_source 全绿", all_green)

    print("D 组：--multistep on/off 的 env 集")
    on_envs = DEFAULT_ENVS + tuple(n for n in discover_envs(TASKS)
                                   if n.startswith("ms_"))
    off_envs = DEFAULT_ENVS
    ck("D1 on=14 env（4 老 + 10 多步）", len(on_envs) == 14, str(len(on_envs)))
    ck("D2 off=4 env（老口径）", len(off_envs) == 4, str(len(off_envs)))
    roles = env_roles(on_envs, "textscore", "eventflow")
    ck("D3 ms_* 全是 frozen_only（进非回归闸，不改选择面）",
       all(n in roles["frozen_only"] for n in ms_ids)
       and roles["dev"] == "textscore" and roles["heldout"] == "eventflow")

    print("E 组反证：去掉 verify_source 的 prelude 汇总 → 多步题退回双向红")
    src_text = (ROOT / "aether" / "environment.py").read_text(encoding="utf-8")
    ck("E1 verify_source 含 prelude 汇总代码",
       "_prelude: Dict[str, str] = {}" in src_text
       and "prelude=_prelude or None" in src_text)
    # 内存事故版：直接调 run_in_sandbox 不带 prelude（模拟汇总被删）
    acc = run_in_sandbox(env.source, list(env.tests), timeout=15.0)
    n_acc = sum(1 for r in acc.results if r.get("passed"))
    ck("E2 不带 prelude 时健康源判不全绿（汇总非死代码）",
       n_acc < len(env.tests),
       f"无 prelude 时 {n_acc}/{len(env.tests)} 绿")

    print("=" * 74)
    fails = [n for n, ok_, _ in CHECKS if not ok_]
    if fails:
        print(f"❌ {len(fails)} 项未通过：{fails}")
    else:
        print(f"✅ 全部通过 共 {len(CHECKS)} 项，FAILS=[]")
    return 1 if fails else 0


if __name__ == "__main__":
    rc = main()
    if "--json" in sys.argv:
        print("JSON:" + json.dumps(
            {"n": len(CHECKS), "pass": sum(1 for _, p, _ in CHECKS if p),
             "fails": [n for n, p, _ in CHECKS if not p]}, ensure_ascii=False))
    raise SystemExit(rc)
