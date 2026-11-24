"""契约（r146）：多步判据生产路径 multistep_worldgen 必须实测正确。

⛔ `_check.py` 命名绕开 discover（不进全量判据面、零钉死），手动单跑。
覆盖：producer 产出形态 + 健康/bug 鉴别力 + 单步零鉴别力 + 反证组 +
      真实 repo 覆盖率（诚实读数）+ 老单步路径零漂移。

跑法（离线，秒级）：
    python tests/multistep_worldgen_check.py [--json]
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aether.environment import run_in_sandbox  # noqa: E402
from aether.multistep_worldgen import (  # noqa: E402
    build_multistep, probe_steps, _constant_args, _generator_functions,
)

HEALTHY = "def once(n: int):\n    yield n\n"
BUGGY = "def once(n: int):\n    while True:\n        yield n\n"

CHECKS = []


def ck(name, cond, detail=""):
    CHECKS.append((name, bool(cond), detail))
    print(f"  {'PASS' if cond else 'FAIL'} {name} {detail if not cond else ''}")


def main():
    print("A 组：producer 产出形态")
    r = build_multistep(HEALTHY)
    ck("A1 产出 1 个多步 env", r["n_built"] == 1 and len(r["envs"]) == 1,
       str(r["n_built"]))
    env = r["envs"][0]
    ck("A2 prelude 建生成器对象（保留引用）",
       env["prelude"].get("g") == "__g = once(2)", str(env["prelude"]))
    ck("A3 前 n 步 expect + 末步 raises=StopIteration",
       len(env["tests"]) == 2
       and env["tests"][0]["expect"] == 2
       and env["tests"][1].get("raises") == "StopIteration",
       str(env["tests"]))
    ck("A4 call 是 next 表达式（runner eval 路径）",
       all(t["call"] == "next(__g)" for t in env["tests"]))

    print("B 组：鉴别力（健康全绿 / bug 末步转红）")
    tests, prelude = env["tests"], env["prelude"]
    hv = run_in_sandbox(HEALTHY, tests, prelude=prelude)
    bv = run_in_sandbox(BUGGY, tests, prelude=prelude)
    ck("B1 健康源 2/2 全绿", all(x["passed"] for x in hv.results),
       str([(x["passed"], x["why"]) for x in hv.results]))
    ck("B2 bug 源末步转红且 why=mismatch（强题）",
       bv.results[0]["passed"] and not bv.results[1]["passed"]
       and bv.results[1]["why"] == "mismatch",
       str([(x["passed"], x["why"]) for x in bv.results]))

    print("C 组：单步对照零鉴别力（证明多步必要）")
    single = [{"name": "s0", "call": "next(once(2))", "expect": 2},
              {"name": "s1", "call": "next(once(2))", "expect": 2}]
    sh = run_in_sandbox(HEALTHY, single)
    sb = run_in_sandbox(BUGGY, single)
    ck("C1 单步健康全绿", all(x["passed"] for x in sh.results))
    ck("C2 单步 bug 也全绿 ⇒ 零鉴别力", all(x["passed"] for x in sb.results),
       str([x["passed"] for x in sb.results]))

    print("D 组：反证组（fail-closed + 有牙）")
    d1 = run_in_sandbox(HEALTHY, [{"name": "x", "call": "next(__g)", "expect": 2}])
    ck("D1 撤 prelude ⇒ raise（NameError，prelude 是唯一成因）",
       (not d1.results[0]["passed"]) and d1.results[0]["why"] == "raise",
       str(d1.results[0]["why"]))
    d2 = run_in_sandbox(HEALTHY, [{"name": "x", "call": "next(__g)", "expect": 999}],
                        prelude=prelude)
    ck("D2 篡改 expect ⇒ mismatch（判据有牙）",
       (not d2.results[0]["passed"]) and d2.results[0]["why"] == "mismatch")
    d3 = run_in_sandbox(HEALTHY, [{"name": "x", "call": "next(__g)",
                                   "raises": "StopIteration"}], prelude=prelude)
    ck("D3 该抛没抛（健康第1步不抛）⇒ mismatch",
       (not d3.results[0]["passed"]) and d3.results[0]["why"] == "mismatch")

    print("E 组：fail-closed 边界")
    ck("E1 vararg 生成器拒收（不造假判据）",
       _constant_args(next(n for n in _generator_functions(
           "def g(*xs):\n    yield 1\n") if n.name == "g")) is None)
    ck("E2 无注解参数拒收",
       _constant_args(next(n for n in _generator_functions(
           "def g(x):\n    yield x\n") if n.name == "g")) is None)
    ck("E3 非收敛生成器 probe 返回 None（无限循环）",
       probe_steps("def g(x: int):\n    while True:\n        yield x\n",
                   "g", [1], max_steps=3) is None)
    ck("E4 非生成器源码产出空（老路径不变）",
       build_multistep("def f(x: int):\n    return x + 1\n")["n_built"] == 0)

    print("F0 组：合成多步环境 fixture 可解析 + 判据有牙")
    import json
    fx = ROOT / "tests" / "fixtures" / "ms_once"
    src = (fx / "task.py").read_text(encoding="utf-8")
    d = json.loads((fx / "tests.jsonl").read_text(encoding="utf-8").splitlines()[0])
    ck("F0a fixture 可解析（env_id + 2 tests）",
       d["env_id"] == "ms_once" and len(d["tests"]) == 2,
       f"{d['env_id']}/{len(d['tests'])}")
    efv = run_in_sandbox(src, d["tests"], prelude=d["prelude"])
    ck("F0b fixture 判据健康源全绿",
       all(x["passed"] for x in efv.results),
       str([(x["passed"], x["why"]) for x in efv.results]))
    bfv = run_in_sandbox(BUGGY, d["tests"], prelude=d["prelude"])
    ck("F0c fixture 判据能抓 bug（末步 mismatch）",
       (not bfv.results[1]["passed"]) and bfv.results[1]["why"] == "mismatch")

    print("F0' 组：扫描面纪律（fixture 不得用 .json，会撞 coverage 钉死）")
    ck("F0'd fixture 用 .jsonl 不在 *.json 扫描面",
       (fx / "tests.jsonl").is_file() and not (fx / "tests.json").exists())
    # 同源实算：coverage_scripts = round(len(scripts)/len(allj),4)，存档钉 0.0227
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "pzd", ROOT / "scripts" / "probe_zero_discrimination.py")
    pzd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pzd)
    cov = pzd.account_b()["coverage_scripts"]
    ck("F0'e coverage_scripts 与钉死存档一致（0.0227）",
       cov == 0.0227, f"coverage={cov}")

    print("F 组：真实 repo 覆盖率（诚实读数，不报收益）")
    import ast
    import collections
    real = Path("/tmp/realrepo")
    stats = collections.Counter()
    if real.exists():
        for root in (real / "boltons" / "boltons", real / "more-itertools"):
            if not root.exists():
                continue
            for p in root.rglob("*.py"):
                try:
                    tree = ast.parse(p.read_text(encoding="utf-8"))
                except Exception:
                    continue
                for node in tree.body:
                    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    if node.name.startswith("_"):
                        continue
                    if not any(isinstance(n, (ast.Yield, ast.YieldFrom))
                               for n in ast.walk(node)):
                        continue
                    stats["generators"] += 1
                    if _constant_args(node) is None:
                        stats["unguessable"] += 1
                    else:
                        stats["guessable"] += 1
    ck("F1 真实 repo 覆盖率读数已量化（不掩盖 0 覆盖）",
       stats.get("generators", 0) > 0,
       f"generators={stats.get('generators',0)} guessable={stats.get('guessable',0)}")
    print(f"      真实读数：{dict(stats)}（guessable=0 是诚实边界，不报自动产出收益）")

    print("G 组：r150 扩猜参来源（新旧分轨 + 事故版反证）")
    from aether.multistep_worldgen import expanded_args

    g_num = "def step(n):\n    x = n + 1\n    yield x\n"
    g_it = "def emit(xs):\n    for x in xs:\n        yield x\n"
    rn_new, rn_old = build_multistep(g_num), build_multistep(g_num, expanded=False)
    ck("G1 numeric 用途推断：新通道产出、老通道 0",
       rn_new["n_built"] == 1 and rn_old["n_built"] == 0,
       f"new={rn_new['n_built']} old={rn_old['n_built']}")
    e_num = rn_new["envs"][0]
    ck("G2 猜值 + 来源逐参可追溯（结论从哪来可回答）",
       e_num["meta"]["args"] == [2]
       and e_num["meta"]["arg_source"] == ["use:numeric"],
       str(e_num["meta"]))
    ri_new = build_multistep(g_it)
    ck("G3 iterable 用途推断产出 str 常量",
       ri_new["n_built"] == 1
       and ri_new["envs"][0]["meta"]["args"] == ["ab"]
       and ri_new["envs"][0]["meta"]["arg_source"] == ["use:iterable"],
       str(ri_new["envs"][0]["meta"]) if ri_new["n_built"] else str(ri_new))

    bad_callable = "def bad(func):\n    yield func(1)\n"
    got_c = expanded_args(_generator_functions(bad_callable)[0])
    ck("G4 事故版 callable 参数拒收（硬编码 oracle，不造假判据）",
       got_c == (None, ["use:callable"]), str(got_c))
    bad_unknown = "def bad(x):\n    yield str(x)\n"
    got_u = expanded_args(_generator_functions(bad_unknown)[0])
    ck("G5 事故版 unknown 用途拒收（无证据不硬猜）",
       got_u == (None, ["use:unknown"]), str(got_u))
    got_v = expanded_args(_generator_functions("def g(*xs):\n    yield 1\n")[0])
    ck("G6 可变参数仍拒收（扩来源不放宽旧 fail-closed）",
       got_v == (None, ["special_args"]), str(got_v))

    a_new, a_old = build_multistep(HEALTHY), build_multistep(HEALTHY, expanded=False)
    ck("G7 老判据形态零漂移（带注解源新旧 tests/prelude 逐字相等）",
       a_new["envs"][0]["tests"] == a_old["envs"][0]["tests"]
       and a_new["envs"][0]["prelude"] == a_old["envs"][0]["prelude"])

    real_new = real_old = 0
    if real.exists():
        for root in (real / "boltons" / "boltons", real / "more-itertools"):
            if not root.exists():
                continue
            for p in root.rglob("*.py"):
                try:
                    src_r = p.read_text(encoding="utf-8")
                except Exception:
                    continue
                real_new += build_multistep(src_r)["n_built"]
                real_old += build_multistep(src_r, expanded=False)["n_built"]
    ck("G8 真实 repo 新旧两本账分开报（新>0、老=0）",
       real_new > 0 and real_old == 0, f"new={real_new} old={real_old}")
    # 硬编码保守上界（原型实测 11），防「扩来源」误放成大面积假判据
    ck("G9 新产出受保守上界约束（1..20）", 1 <= real_new <= 20, f"new={real_new}")
    print(f"      真实读数：新口径 built={real_new} / 老口径 built={real_old}（不混账）")

    n_pass = sum(1 for _, ok, _ in CHECKS if ok)
    n_fail = len(CHECKS) - n_pass
    print(f"\n合计 {n_pass}/{len(CHECKS)} pass, {n_fail} fail")
    result = {"checks": [{"name": n, "ok": ok, "detail": d}
                         for n, ok, d in CHECKS],
              "pass": n_pass, "fail": n_fail,
              "coverage": dict(stats)}
    if "--json" in sys.argv:
        import json
        print("JSON:" + json.dumps(result, ensure_ascii=False))
    return 1 if n_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
