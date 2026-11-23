#!/usr/bin/env python3
"""状态机变异算子专属契约（r145；`*_check.py` 命名绕开 discover 扫描面）。

验证四件事：
A 结构规则：只变异含 Yield 的函数，return→可达无限 yield，非生成器拒绝。
B 点位同源：probe(which=-1) 与真实变异用同一张点位表。
C 真实 runner F2P：健康源多步 2/2、变异源 1/2、why=mismatch(behavior 强题)。
D fail-closed：无点位/变不动抛异常，不静默返回原文。
E 反证组：撤变异/单步零鉴别力/健康源逐字不变（证明断言不是死代码）。

运行：python tests/stateful_mutator_check.py
"""
from __future__ import annotations

import ast
import contextlib
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aether.stateful_mutator import (  # noqa: E402
    STATEFUL_KIND, StatefulMutator, mutate_stateful, mutation_sites)
from aether.environment import run_in_sandbox  # noqa: E402
from aether.multistep import extract_setup_prelude  # noqa: E402

FAILS: list = []


def ck(name: str, cond: bool, detail: str = "") -> None:
    mark = "OK  " if cond else "FAIL"
    print(f"  [{mark}] {name}" + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


HEALTHY = "def once():\n    yield 1\n    return\n"
NON_GEN = "def add(a, b):\n    return a + b\n"
BARE_YIELD = "def bare():\n    yield\n    return\n"

TEST_SRC = "def test_once():\n    g = once()\n    assert next(g) == 1\n"
PRELUDE = extract_setup_prelude(TEST_SRC, "test_once")
MULTI = [{"name": "first", "call": "next(g)", "expect": 1},
         {"name": "second", "call": "next(g)", "raises": "StopIteration"}]
SINGLE = [{"name": "s1", "call": "next(once())", "expect": 1}]


def _run(src, tests, prelude=None):
    buf = io.StringIO()
    with contextlib.redirect_stderr(buf):
        r = run_in_sandbox(src, tests, timeout=10.0, prelude=prelude)
    return [(x["passed"], x["why"]) for x in r.results]


def main() -> int:
    print("A 组：结构规则（生成器识别 + return→可达无限 yield）")
    mut, desc = mutate_stateful(HEALTHY, which=0)
    ck("A1 变异成功且描述含「终止条件」", "终止条件" in desc, desc)
    tree = ast.parse(mut)
    fn = tree.body[0]
    ck("A2 变异后末尾是 While(True)",
       isinstance(fn.body[-1], ast.While)
       and isinstance(fn.body[-1].test, ast.Constant)
       and fn.body[-1].test.value is True)
    ck("A3 原 return 被删除（无限循环可达，非死代码）",
       not any(isinstance(s, ast.Return) for s in fn.body))
    ck("A4 新 kind 名独立", STATEFUL_KIND == "stateful")

    print("\nB 组：点位枚举同源（probe 与真实变异同一张表）")
    sites = mutation_sites(HEALTHY)
    ck("B1 生成器算子点位数 == 1", len(sites) == 1, str(sites))
    ck("B2 点位维度全是 stateful", all(s == STATEFUL_KIND for s in sites))
    ck("B3 非生成器点位表为空", mutation_sites(NON_GEN) == [])

    print("\nC 组：真实 runner F2P 对拍（多步能区分、强题口径）")
    h = _run(HEALTHY, MULTI, PRELUDE)
    b = _run(mut, MULTI, PRELUDE)
    ck("C1 健康源多步全过", all(p for p, _ in h), str(h))
    ck("C2 变异源多步转红", not all(p for p, _ in b), str(b))
    ck("C3 转红是 mismatch=behavior 强题（非 crash）",
       any((not p) and w == "mismatch" for p, w in b), str(b))
    ck("C4 F2P 鉴别成立", all(p for p, _ in h) and not all(p for p, _ in b))

    print("\nD 组：fail-closed（无点位/变不动抛异常，不静默）")
    try:
        mutate_stateful(NON_GEN, which=0)
        ck("D1 非生成器抛 ValueError", False, "未抛")
    except ValueError:
        ck("D1 非生成器抛 ValueError", True)
    try:
        mutate_stateful(BARE_YIELD, which=0)
        ck("D2 裸 yield(变不动)抛 ValueError", False, "未抛")
    except ValueError:
        ck("D2 裸 yield(变不动)抛 ValueError", True)
    try:
        mutate_stateful(HEALTHY, which=5)
        ck("D3 越界 which 抛 ValueError", False, "未抛")
    except ValueError:
        ck("D3 越界 which 抛 ValueError", True)

    print("\nE 组：反证组（证明断言不是死代码）")
    # E1 撤变异：健康源在健康判据下必须全过（变异确实是转红的唯一原因）
    ck("E1 对照组：健康源健康判据全过", all(p for p, _ in h))
    # E2 单步判据零鉴别力：健康/变异都只看到第一个值
    sh = _run(HEALTHY, SINGLE, {})
    sb = _run(mut, SINGLE, {})
    ck("E2 单步判据零鉴别力（都过）",
       all(p for p, _ in sh) and all(p for p, _ in sb),
       f"健康={sh} 变异={sb}")
    # E3 多源对照：非生成器源码逐字不变（变异只作用于生成器）
    try:
        mutate_stateful(NON_GEN)
    except ValueError:
        pass
    src_tree = ast.parse(NON_GEN)
    m = StatefulMutator(which=-1)
    m.visit(src_tree)
    ck("E3 非生成器不被 _Mutator 改动", m.site_kinds == [] and not m.done)

    print(f"\n{'=' * 60}")
    if FAILS:
        print(f"FAIL {len(FAILS)}: {FAILS}")
        return 1
    print("OK: 状态机变异算子契约全绿（含反证组）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
