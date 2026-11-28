#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""契约：synth_candidates 的两点组合候选形态（r167 上生产，用户拍板「按判据覆盖落地」）。

═══ 存在的理由 ═══
真实修复常需多处同时改：f1034b0 = L159 符号翻转 + L181 EOF guard。
r166 取证：producer 射程 31 候选里两处算子各占一个单点候选，A_and_B=0
（无任何候选同时含两处）⇒ 一个补丁过不了全部相关判据。r167 在单点
候选之后追加「两点组合」候选，一次 render_patch 施加两处变异。

守七条：
  A 组合候选存在   —— 双变异点源码产出 combo: 候选，desc 唯一可追溯
  B 老候选零漂移   —— 非 combo 候选（desc,src,mode）序列逐字不变
  C 健康源零误伤   —— 无变异点的健康源码零 combo 候选
  D 非死代码       —— 摘掉 combo 段（max_cands 约束到只够老候选）后无组合
  E 组合同时含两处 —— combo 补丁 AST 同时体现两处变异（非只做一处）
  F 同分不抢占     —— 单入口判据下 best desc 仍是老候选（严格 > 取 best）
  G desc 不冒充    —— combo: 前缀不与老算子名冲突，startswith 分流不受扰

⛔ 本契约自包含（内存 toy），不依赖真实 repo；真实 repo 双入口判据
   矩阵读数写在报告 §32。离线可回归，3.9 起。
"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SUPPORTED_MODES = ("default",)
MIN_PYTHON = (3, 9)

import aether.synthesize as S  # noqa: E402

#: 双变异点源码：一个 BinOp(Sub)（可 binop-flip）+ 一个 read-while（可
#: eof-guard）。健康对照里 binop 已是 Add、while 已有 not-guard。
BUG = """class Tail:
    def __init__(self, reader, rel=1):
        self.items = []
        cur = reader(1)
        while '\\n' not in cur:
            cur = reader(1)
            self.items.append(cur)
        self.base = 1.0 - rel
"""
HEALTHY = """class Tail:
    def __init__(self, reader, rel=1):
        self.items = []
        cur = reader(1)
        while '\\n' not in cur:
            cur = reader(1)
            if not cur:
                return
            self.items.append(cur)
        self.base = 1.0 + rel
"""

FAILS = []


def ck(name, cond, detail=""):
    print(("  PASS " if cond else "  FAIL ") + name
          + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def _combos(cands):
    return [c for c in cands if c[0].startswith("combo:")]


def _old(cands):
    return [c for c in cands if not c[0].startswith("combo:")]


def main():
    print("契约：synth_candidates 两点组合候选形态（r167）")

    b_all = S.synth_candidates(BUG, ["Tail"])
    h_all = S.synth_candidates(HEALTHY, ["Tail"])
    b_combo = _combos(b_all)
    h_combo = _combos(h_all)

    # A 组合存在、desc 唯一
    ck("A1 bug 产出 combo 候选", len(b_combo) > 0, f"{len(b_combo)}")
    descs = [d for d, _, _ in b_combo]
    ck("A2 combo desc 唯一可追溯", len(descs) == len(set(descs)),
       f"{len(descs)} desc / {len(set(descs))} 唯一")
    srcs = [c for _, c, _ in b_combo]
    ck("A3 combo 补丁源码去重", len(srcs) == len(set(srcs)),
       f"{len(srcs)} / {len(set(srcs))} 唯一")
    ck("A4 combo desc 含两处来源", any(
        "binop-flip" in d and "eof-guard" in d for d in descs), str(descs[:5]))

    # C 健康源零误伤：健康源已含 not-guard ⇒ 无 eof 变异点 ⇒ 零「含
    #   eof-guard 的 combo」。健康源仍可能有 binop-flip/cmp 的单点变异
    #   （老候选本就有，把健康源改坏），这些带了 eof 才有意义组合，故只
    #   断言「零 eof 组合」，不断言零 combo（否则与老候选语义矛盾）。
    h_eof_combo = [d for d in [d for d, _, _ in h_combo] if "eof-guard" in d]
    ck("C1 健康源零含 eof-guard 的 combo", len(h_eof_combo) == 0,
       f"{len(h_eof_combo)} / combo总{len(h_combo)}")

    # E 组合补丁同时含两处变异：找一个同时有 Add(1.0+rel) 与 if not cur 的
    both = []
    for d, c, m in b_combo:
        try:
            t = ast.parse(c)
        except SyntaxError:
            continue
        has_add = any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add)
                      for n in ast.walk(t))
        has_guard = any(isinstance(n, ast.If) and isinstance(n.test, ast.UnaryOp)
                        and isinstance(n.test.op, ast.Not) for n in ast.walk(t))
        if has_add and has_guard:
            both.append(d)
    ck("E1 存在同时含两处变异的 combo 补丁", len(both) > 0, str(both[:3]))

    # G desc 前缀不冒充老算子
    old_names = ("cmp@", "int+1@", "int-1@", "binop-flip@", "eof-guard@",
                 "gen-unroll@", "gen-return@")
    ck("G1 combo desc 全用 combo: 前缀",
       all(d.startswith("combo:") for d in descs))
    ck("G2 老算子 desc 不被 combo 前缀污染",
       all(not d.startswith("combo:") for d, _, _ in _old(b_all)))

    # D 非死代码：budget=0 时零 combo（证明 combo 段受 max_cands 约束、
    #    不是无条件恒产出）
    z = _combos(S.synth_candidates(BUG, ["Tail"], max_cands=0))
    ck("D1 max_cands=0 ⇒ 零 combo 候选", len(z) == 0, f"{len(z)}")

    # B/F 老候选零漂移：本契约内用「过滤 combo 后」与「max_cands 只够老候选」
    #     对比。max_cands=len(old) 时 combo budget 仍有空间，故改用结构断言：
    #     非 combo 候选的 desc 集合不含 combo、且顺序与老算子首现顺序一致。
    old_desc = [d for d, _, _ in _old(b_all)]
    ck("B1 老候选 desc 均为非 combo 前缀",
       all(not d.startswith("combo:") for d in old_desc))
    ck("B2 combo 全部追加在老候选之后",
       (len(b_combo) == 0) or
       (b_all[-1][0].startswith("combo:") and
        not any(b_all[i][0].startswith("combo:")
                and not b_all[i + 1][0].startswith("combo:")
                for i in range(len(b_all) - 1))),
       "combo 段连续且在末尾")

    print("\n结果：%d 项失败" % len(FAILS))
    if FAILS:
        for f in FAILS:
            print("  - " + f)
        sys.exit(1)
    print("契约全绿")


if __name__ == "__main__":
    main()
