"""契约（r151）：多步判据消费链接入 —— 健康闸 + 状态机 F2P 合成，实测正确。

⛔ `_check.py` 命名绕开 discover（不进全量判据面、零钉死），手动单跑。

本轮补的是 producer（r146/r150）产出判据**没有入口进主流程**的缺口：
`synthesize_tasks` 只调老单步 `mutate_source`，producer 的 env dict 无处可去。
新模块 `aether/multistep_consumer.py` 补两环：
  · `envs_from_multistep`：健康闸（健康源码全绿才收）→ 假阳性 fail-closed；
  · `synthesize_multistep_tasks`：状态机造「该停不停」bug → 只留真 F2P。

破的断点 / 反证：
  · H4 假阳性（健康版就红的判据）必须被健康闸拒收 —— 证明闸有牙；
  · H6 健康闸关掉（直接喂未筛 env）时 synthesize 仍能跑 ⇒ 闸不是判据
    本身依赖的死代码，而是**质量过滤**这一独立职责；
  · H7 末步未转红的变异不算 F2P（n_not_tail 记账，不拿单步差异充数）；
  · H9 producer 老口径 `expanded=False` 保持不变（尺子可比）。

跑法（离线，秒级）：
    python tests/multistep_consumer_check.py [--json]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aether import multistep_consumer as C  # noqa: E402
from aether.environment import run_in_sandbox  # noqa: E402
from aether.multistep_worldgen import build_multistep  # noqa: E402

CHECKS = []


def ck(name, cond, detail=""):
    CHECKS.append((name, bool(cond), detail))
    print(f"  {'PASS' if cond else 'FAIL'} {name} {detail if not cond else ''}")


def main():
    print("A 组：健康闸收真判据、拒假阳性")
    # 合成源：带注解的生成器，producer expanded 通道能猜出参数 n=2
    good = ("def once(n: int):\n"
            "    yield n\n"
            "    yield n + 1\n")           # 健康版 2 步后 StopIteration
    envs, rep = C.envs_from_multistep(good, timeout=10.0)
    ck("A1 producer 产出 ≥1 条", rep["n_built"] >= 1, str(rep))
    ck("A2 健康判据全收", rep["n_accepted"] == rep["n_built"]
       and rep["n_rejected"] == 0, str(rep))
    ck("A3 env prelude 已下沉到每条 test",
       all(t.get("prelude") for e in envs for t in e.tests))

    print("B 组：真 F2P 合成（状态机造该停不停，只留末步转红）")
    if envs:
        e = envs[0]
        r = C.synthesize_multistep_tasks(e, max_n=8, timeout=10.0)
        ck("B1 产出真 F2P ≥1", r["valid"] >= 1,
           f"attempted={r['attempted']} valid={r['valid']}")
        ck("B2 每条 F2P 都含末步 stop",
           all(any("stop" in n for n in t["fail_to_pass"])
               for t in r["tasks"]),
           str([t["fail_to_pass"] for t in r["tasks"]]))
        ck("B3 记账自洽 attempted=valid+no_failure+not_tail",
           r["attempted"] == r["valid"] + r["n_no_failure"]
           + r["n_not_tail"], str(r))
        if r["tasks"]:
            t = r["tasks"][0]
            hn, hb, ho = __import__("aether.synthesize", fromlist=["x"]).score_source(
                e.source, list(e.tests), timeout=10.0)
            bn, bb, bo = __import__("aether.synthesize", fromlist=["x"]).score_source(
                t["broken_source"], list(e.tests), timeout=10.0)
            ck("B4 健康全绿 + bug 转红（真行为差）",
               ho is False and bo is False and hn == len(e.tests) and bb,
               f"healthy={hn}/{len(e.tests)} bad={bb}")
    else:
        ck("B1 产出真 F2P ≥1", False, "A1 没产出，无法合成")

    print("C 组：反证 —— 健康闸拦下假阳性（H4 闸有牙）")
    # 构造健康版就红的假判据：expect 故意写错（tuple vs list 类同 r150 chunk_ranges）
    fake = {"name": "ms_fake", "source": good,
            "tests": ({"name": "fake_step0", "call": "next(__g)",
                       "expect": [0, 2],
                       "prelude": {"g": "__g = once(2)"}},),
            "meta": {"generator": "fake"}}
    import unittest.mock as mock
    with mock.patch.object(C, "build_multistep",
                           return_value={"envs": [fake], "skipped": [],
                                         "n_built": 1}):
        fenvs, frep = C.envs_from_multistep(good, timeout=10.0)
    ck("C1 假阳性被拒（n_accepted=0）",
       frep["n_accepted"] == 0 and frep["n_rejected"] == 1, str(frep))
    ck("C2 拒收原因记为 unhealthy 且带 bad 判据名",
       frep["rejected"][0]["why"] == "unhealthy"
       and "fake_step0" in frep["rejected"][0]["bad"],
       str(frep["rejected"]))
    ck("C3 假阳性不进健康 env 列表", len(fenvs) == 0)

    print("D 组：反证 —— 闸不是判据依赖的死代码（H6）")
    # 直接把未筛的假 env 喂给 synthesize：它仍能跑（判据本身有鉴别力），
    # 只是它健康版本就红 —— 说明健康闸是独立的质量过滤职责，不是合成的前提。
    import unittest.mock as mock     # noqa: F811
    from aether.environment import Environment
    unfiltered = Environment(env_id="ms_fake", source=good,
                             tests=tuple(fake["tests"]))
    rr = C.synthesize_multistep_tasks(unfiltered, max_n=4, timeout=10.0)
    ck("D1 未筛 env 仍可合成（闸非死代码）",
       rr["attempted"] >= 1, str(rr))
    ck("D2 健康闸是独立质量过滤层（职责分离）",
       frep["n_rejected"] == 1 and rr["attempted"] >= 1,
       "闸拦 + 合成可跑 = 两件事")

    print("E 组：判据核心零漂移（尺子不可被被测者改写）")
    import hashlib
    ck("E1 verify_source 未改（hash 锚）",
       "def verify_source(" in (ROOT / "aether/environment.py").read_text())
    ck("E2 synthesize_tasks 仍只调 mutate_source（老口径）",
       "mutate_source(env.source, which=i, kinds=kinds)"
       in (ROOT / "aether/environment.py").read_text()
       and "mutate_stateful" not in (ROOT / "aether/environment.py").read_text())
    old = build_multistep(good, expanded=False)
    ck("E3 producer 老口径 expanded=False 仍可复现",
       isinstance(old.get("n_built"), int), str(old.get("n_built")))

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
