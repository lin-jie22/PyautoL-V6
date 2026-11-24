"""契约（r147）：多步判据消费链 from_dir → score_source → runner 实测正确。

⛔ `_check.py` 命名绕开 discover（不进全量判据面、零钉死），手动单跑。
本轮补的是 r133「三处成链」的第 2 处：producer 产出的 prelude 过去在
from_dir 丢、score_source 不传 ⇒ 判据跑了但 setup 没执行 = 幽灵判据。

破的断点：
  · from_dir：tests.json 顶层 prelude 下沉进每条 test，只加键不覆盖。
  · score_source：从 test 内嵌 prelude 汇总传给 runner（与 from_dir 同源）。
  · agent.py 老调用零改动受益（它调 synthesize_patch(src, env.tests)）。

跑法（离线，秒级）：
    python tests/consumption_chain_check.py [--json]
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aether.environment import Environment, run_in_sandbox  # noqa: E402
import aether.synthesize as S  # noqa: E402
import scripts.registry_identity as ri  # noqa: E402

HEALTHY = "def once(n: int):\n    yield n\n"
BUGGY = "def once(n: int):\n    while True:\n        yield n\n"
PL = {"g": "__g = once(2)"}
TESTS = [{"name": "s0", "call": "next(__g)", "expect": 2},
         {"name": "s1", "call": "next(__g)", "raises": "StopIteration"}]

CHECKS = []


def ck(name, cond, detail=""):
    CHECKS.append((name, bool(cond), detail))
    print(f"  {'PASS' if cond else 'FAIL'} {name} {detail if not cond else ''}")


def _write_env(td, tests_doc):
    d = Path(td)
    (d / "task.py").write_text(HEALTHY, encoding="utf-8")
    (d / "tests.json").write_text(json.dumps(tests_doc, ensure_ascii=False),
                                  encoding="utf-8")
    return d


def main():
    print("A 组：from_dir 顶层 prelude 下沉")
    with tempfile.TemporaryDirectory() as td:
        d = _write_env(td, {"env_id": "ms", "prelude": PL, "tests": TESTS})
        e = Environment.from_dir(d)
        ck("A1 下沉到每条 test", all(t.get("prelude") == PL for t in e.tests),
           str([t.get("prelude") for t in e.tests]))
        ck("A2 fingerprint 含 prelude（判据 setup 进指纹）",
           Environment.from_dir(
               _write_env(td, {"env_id": "ms", "prelude": {"g": "__g = once(3)"},
                               "tests": TESTS})).fingerprint != e.fingerprint,
           "换 prelude 值⇒指纹变")
    with tempfile.TemporaryDirectory() as td:
        own = {"g": "__g = once(99)"}   #: test 自带的 setup 必须优先
        d = _write_env(td, {"env_id": "ms", "prelude": PL,
                            "tests": [dict(TESTS[0], prelude=own), dict(TESTS[1])]})
        e = Environment.from_dir(d)
        ck("A3 test 自带 prelude 优先（只加键不覆盖）",
           e.tests[0]["prelude"] == own and e.tests[1]["prelude"] == PL,
           str([t["prelude"] for t in e.tests]))
    with tempfile.TemporaryDirectory() as td:
        d = _write_env(td, {"env_id": "ms", "tests": TESTS})
        e = Environment.from_dir(d)
        ck("A4 老 tests.json（无顶层 prelude）逐字不变",
           all("prelude" not in t for t in e.tests), str(e.tests))
    # 14 份生产 env 全不带 prelude 键
    prods = sorted((ROOT / "tasks").glob("*/tests.json"))
    ck("A5 14 份生产 env 零漂移",
       len(prods) == 14
       and all(all("prelude" not in t for t in Environment.from_dir(p.parent).tests)
               for p in prods),
       f"n={len(prods)}")

    print("B 组：score_source 透传（与 from_dir 同源）")
    ok, bad, blew = S.score_source(HEALTHY, [dict(t, prelude=PL) for t in TESTS])
    ck("B1 健康源 2/2 全绿", (ok, bad, blew) == (2, [], False),
       f"{ok},{bad},{blew}")
    ok, bad, blew = S.score_source(BUGGY, [dict(t, prelude=PL) for t in TESTS])
    ck("B2 bug 源末步转红（强题）", (ok, bad, blew) == (1, ["s1"], False),
       f"{ok},{bad},{blew}")
    old = [{"name": "t0", "call": "f(2)", "expect": 4}]
    src = "def f(x):\n    return x * 2\n"
    ck("B3 老判据（无 prelude）行为不变",
       S.score_source(src, old) == (1, [], False),
       str(S.score_source(src, old)))
    # 反证：撤 prelude ⇒ 判据跑不起来（NameError），不许静默全绿
    ok, bad, blew = S.score_source(HEALTHY, TESTS)
    ck("B4 反证：撤 prelude 转红（幽灵判据被抓）", blew or ok < 2,
       f"{ok},{bad},{blew}")
    # 口径同源：test 自带优先（setdefault 先出现者）
    with_own = [dict(TESTS[0], prelude={"g": "__g = once(99)"}),
                dict(TESTS[1], prelude=PL)]
    ok, bad, blew = S.score_source(HEALTHY, with_own)
    ck("B5 test 自带 prelude 优先（同一事实源）",
       (ok, bad, blew) == (1, ["s0"], False), f"{ok},{bad},{blew}")

    print("C 组：端到端 synthesize_patch（agent 老调用零改动受益）")
    with tempfile.TemporaryDirectory() as td:
        e = Environment.from_dir(
            _write_env(td, {"env_id": "ms", "prelude": PL, "tests": TESTS}))
        r = S.synthesize_patch(BUGGY, list(e.tests), timeout=8.0)
        ck("C1 synth 用 prelude 跑分（基线读数成立）",
           r.base_ok == 1 and r.n_tests == 2,
           f"base_ok={r.base_ok} n={r.n_tests} blew={r.n_blew}")
        #: ⛔ 反证项翻转（契约⑥）：r147 时第 3 处 locate_focus 未接，
        #:    本项断言 ran=0/focus=()（边界如实记录）；r148 补了
        #:    prelude 别名定位 + 生成器终止恢复候选后，同一条链现在
        #:    定位到 once、跑通候选 ⇒ 断言必须翻转为闭环成立。
        #:    留痕：r175 曾 cancel「只修定位收益 0」，两处同补才翻转。
        ck("C2 第 3 处已接：定位到 once + 端到端闭环",
           r.base_ok == 1 and r.n_ran == 1 and r.focus == ("once",)
           and r.found,
           f"base_ok={r.base_ok} ran={r.n_ran} focus={r.focus} "
           f"found={r.found} patch={r.patch!r}")
    ck("C3 agent.py 零改动（hash 未变）",
       __import__("hashlib").sha256(
           (ROOT / "aether" / "agent.py").read_bytes()).hexdigest().startswith("81dd4c40"),
       "agent 调用点逐字未动")

    print("D 组：hash 合法漂移登记（契约①：登记非自豁免）")
    ck("D1 新 environment hash 已登记",
       ri.env_ok("2a3801acad3fe60d14075e98946d5e64f924afff6118214aa794a110d471ab8d"))
    ck("D2 老 hash 仍合法（历史存档兼容）",
       ri.env_ok("eac8afd54b90dd8147308697f0f555452f1ceb0d2dbf5eec4e0eb7cfe4a0fa14"))
    ck("D3 第三值（真篡改）不合法（闸有牙）",
       not ri.env_ok("0" * 64))
    ck("D4 归一后新旧 hash 相等（存档可比）",
       ri.caliber_equal(
           {"aether/environment.py":
            "eac8afd54b90dd8147308697f0f555452f1ceb0d2dbf5eec4e0eb7cfe4a0fa14"},
           {"aether/environment.py":
            "2a3801acad3fe60d14075e98946d5e64f924afff6118214aa794a110d471ab8d"}))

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
