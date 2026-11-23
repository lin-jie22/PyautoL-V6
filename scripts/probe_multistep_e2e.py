#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""多步判据能力链 E2E 探针（r144，只读诊断，不进 discover 判据面）。

把 L1/L2/L3/B 四层能力串成一条**端到端可回查**的证据链：

    测试源码 → extract_setup_prelude(B) → prelude → 真实 runner(L1/L2)
            → 健康源 vs bug 源 F2P 对拍

核心命题（契约⑥：反证组证明判据不是死代码）：
  - 合成 bug = 状态机"第 2 次才出错"（`once()` 产 1 值后应停、bug 版无限产出）；
  - 多步判据（保留 g 引用）应鉴别出 bug：健康 2/2、bug 1/2；
  - 单步判据（每次新建）应**零鉴别力**：健康 1/1、bug 1/1（结构上只能看到第 1 次）；
  - 反证：撤 prelude ⇒ NameError（fail-closed）；篡改 setup ⇒ 转红。

⛔ 分寸：这是**合成 bug 的能力链验证**，不是生产 worldgen 产出的真实多步判据（r140：
   生产 tasks/tests.json 全单步）。它证明"能力链能闭合"，不证明"生产已消费"。
   `discover()` 只收 tests/contract_*_test.py ⇒ 本探针不进全量判据面、零连锁。

跑法：python scripts/probe_multistep_e2e.py [--json]
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aether.environment import run_in_sandbox  # noqa: E402
from aether.multistep import extract_setup_prelude  # noqa: E402

# 干净用例：setup 只构造对象，消费全在断言/判据里。
# ⛔ 边界（r144 实测）：若 setup 含"隐式消费被测对象"的语句（如
#    `items.append(next(g))`），它虽不含 assert 但会提前消耗 g ⇒ 被误收进
#    prelude 后状态错位。extract_setup_prelude 的结构规则按"子树不含 assert"
#    切分，无法识别隐式消费 ⇒ 此类测试须把消费写进 assert/判据，不放 setup。
TEST_SRC = '''
def test_once_consumed_twice():
    g = once()
    assert next(g) == 1
'''

HEALTHY = "def once():\n    yield 1\n    return\n"
BUGGY = "def once():\n    while True:\n        yield 1\n"

MULTI = [
    {"name": "first", "call": "next(g)", "expect": 1},
    {"name": "second", "call": "next(g)", "raises": "StopIteration"},
]
SINGLE = [{"name": "s1", "call": "next(once())", "expect": 1}]


def _run(src: str, tests: list, prelude: dict) -> list:
    buf = io.StringIO()
    with contextlib.redirect_stderr(buf):
        r = run_in_sandbox(src, tests, timeout=10.0, prelude=prelude)
    return [{"passed": x["passed"], "why": x["why"]} for x in r.results]


def probe() -> dict:
    prelude = extract_setup_prelude(TEST_SRC, "test_once_consumed_twice")
    multi_healthy = _run(HEALTHY, MULTI, prelude)
    multi_buggy = _run(BUGGY, MULTI, prelude)
    single_healthy = _run(HEALTHY, SINGLE, {})
    single_buggy = _run(BUGGY, SINGLE, {})
    counter_no_prelude = _run(HEALTHY, MULTI, {})
    counter_tamper = _run(HEALTHY, MULTI, {"setup_0": "g = iter([1, 1, 1])"})

    def discriminates(h, b):
        return all(x["passed"] for x in h) and not all(x["passed"] for x in b)

    multi_disc = discriminates(multi_healthy, multi_buggy)
    single_disc = discriminates(single_healthy, single_buggy)
    no_prelude_fc = all((not x["passed"]) for x in counter_no_prelude)
    tamper_red = not all(x["passed"] for x in counter_tamper)

    checks = {
        "C1_extract_setup_from_source": prelude == {"setup_0": "g = once()"},
        "C2_multi_discriminates_bug": multi_disc,
        "C3_single_zero_discrimination": not single_disc,
        "C4_counter_no_prelude_fail_closed": no_prelude_fc,
        "C5_counter_tamper_turns_red": tamper_red,
        # 多步 healthy 必须全绿（否则 C2 的"鉴别力"可能来自 healthy 也崩）
        "C6_multi_healthy_all_pass": all(x["passed"] for x in multi_healthy),
    }
    return {
        "prelude": prelude,
        "multi_healthy": multi_healthy,
        "multi_buggy": multi_buggy,
        "single_healthy": single_healthy,
        "single_buggy": single_buggy,
        "counter_no_prelude": counter_no_prelude,
        "counter_tamper": counter_tamper,
        "checks": checks,
        "all_pass": all(checks.values()),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    d = probe()
    if args.json:
        print(json.dumps(d, ensure_ascii=False, indent=2))
    else:
        print("=== E2E F2P 对拍读数 ===")
        for k in ("multi_healthy", "multi_buggy", "single_healthy", "single_buggy",
                  "counter_no_prelude", "counter_tamper"):
            print(f"  {k:20} = {[(x['passed'], x['why']) for x in d[k]]}")
        print("=== checks ===")
        for k, v in d["checks"].items():
            print(f"  {'PASS' if v else 'FAIL'} {k}")
        print("ALL PASS" if d["all_pass"] else "FAILED")
    return 0 if d["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
