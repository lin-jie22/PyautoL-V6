#!/usr/bin/env python3
"""能力边界契约（C 方向，2026-11-30）：把「系统能做什么/不能做什么」钉死，止住误立项。

═══ 为什么有这份契约 ═══

r177 取证 + B 方向两轮只读取证确认：「生产端到端真实修复 = 0」是
**目标与能力的结构性错配**，不是接线问题：

  · `cmd_evolve`（cli.py）是基因组/技能进化主链，从设计上不修真实 bug；
  · `repair-synthetic` 是唯一的端到端闭环入口，但只做合成 bug（bug_origin 恒 synthetic）；
  · 扩 `match=` 形态（切片 1）能拿到 F2P，但绕开补丁在合法输入空间内
    **黑盒不可区分**（本轮 16236 次随机 + n≤9 穷举负结果），端到端真修复仍 0。

这些结论若只写在报告里，下一个人会重开「把修复接进 evolve」「加 match= 形态
就能真修」的立项。本契约把它们钉成**密闭可回归、有反证**的断言：谁把职责
边界接错、谁把 synthetic 冒充 real、谁把「真修复 0」的口径改掉，全量转红。

⛔ 只读取证契约：不跑真实 repo、不跑 synthesize_patch、不改任何产品文件。
   A/B 组用 AST（静态、密闭）；C/D 组用产物口径对拍。

═══ 分组 ═══
  · A  cmd_evolve + evolution.py 对 bug 修复/发现模块零引用（能力边界）
  · B  反证：注入禁词引用 ⇒ A 组判据必须转红（证明非恒真）
  · C  repair-synthetic 是唯一闭环入口且 bug_origin 恒 synthetic（职责分离）
  · D  口径不可篡改：README 的 r177「真修复 0」结论段仍在（防误改结论）

跑法： python tests/contract_capability_boundary_test.py
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parents[1]       # ⛔ 第 99 条：根从 __file__ 推导
sys.path.insert(0, str(ROOT))

SUPPORTED_MODES = ("default",)

FAILS: List[str] = []
N = [0]


def ck(group: str, name: str, ok: bool, note: str = "") -> bool:
    N[0] += 1
    mark = "PASS" if ok else "FAIL"
    print(f"  {mark} [{group}] {name}" + (f" — {note}" if note else ""))
    if not ok:
        FAILS.append(f"[{group}] {name}")
    return bool(ok)


#: 能力边界禁词：这些符号一旦出现在 evolve 主链，就意味着「修 bug」被接进了进化链。
#: 与 r177 的 F1 互补——F1 钉 cli.py 全局 synthesize 引用位置，本组钉 evolve 主链零引用。
BUG_FIX_SYMBOLS = (
    "synthesize_and_repair",
    "synthesize_patch",
    "defect_discovery",
    "spec_extract",
    "judge_candidate",
    "synthetic_bug_pipeline",
    "repair_synthetic",
    "cmd_repair_synthetic",
    "bug_origin",
)


def _symbols(src: str) -> set:
    """抽 import 名 + call 名 + attr 名 + 字符串常量。

    ⛔ 字符串常量必须抽：动态访问 `getattr(args, 'bug_origin')` /
    `__import__('aether.synthetic_bug_pipeline')` 不走 import/call/attr 节点，
    漏掉它 ⇒「修复接进 evolve」可用字符串绕过判据（B-attr 反证抓到这个洞）。
    """
    tree = ast.parse(src)
    found = set()
    for x in ast.walk(tree):
        if isinstance(x, ast.ImportFrom):
            found.add(str(x.module or ""))
        elif isinstance(x, ast.Import):
            found.update(a.name for a in x.names)
        elif isinstance(x, ast.Call) and isinstance(x.func, ast.Name):
            found.add(x.func.id)
        elif isinstance(x, ast.Attribute):
            found.add(x.attr)
        elif isinstance(x, ast.Constant) and isinstance(x.value, str):
            found.add(x.value)
    return found


def _cmd_evolve_src(cli_src: str) -> str:
    tree = ast.parse(cli_src)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == "cmd_evolve":
            return ast.get_source_segment(cli_src, node) or ""
    return ""


def _hits(src: str) -> List[str]:
    syms = _symbols(src)
    return [b for b in BUG_FIX_SYMBOLS if any(b == s or b in s for s in syms)]


# ── A 组：evolve 主链零引用 bug 修复/发现模块 ──────────────────
def group_a() -> None:
    print("\n【A】cmd_evolve + evolution.py 对修复模块零引用（能力边界）")
    cli_src = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")
    evo_src = (ROOT / "aether" / "evolution.py").read_text(encoding="utf-8")
    cmd = _cmd_evolve_src(cli_src)
    ck("A", "A0 cmd_evolve 函数体可定位", len(cmd) > 100, f"len={len(cmd)}")
    h_cmd = _hits(cmd)
    ck("A", "A1 cmd_evolve 零引用 bug 修复/发现符号",
       not h_cmd, f"命中={h_cmd}")
    h_evo = _hits(evo_src)
    ck("A", "A2 evolution.py 零引用 bug 修复/发现符号",
       not h_evo, f"命中={h_evo}")


# ── B 组：反证（判据不是恒真）───────────────────────────────────
def group_b() -> None:
    print("\n【B】反证：注入禁词引用 ⇒ A 组判据必须转红")
    #: 在 cmd_evolve 源码副本里注入每一类禁词形态（import / call / attr），
    #: 证明 _hits 真能抓到「修复被接进 evolve」，A1 不是恒真断言。
    base = "def cmd_evolve(args):\n    return EvolutionLoop(args).run()\n"
    ck("B", "B0 基线（无禁词）判据为绿", not _hits(base), str(_hits(base)))
    injected = {
        "import": "def cmd_evolve(args):\n    from aether.synthetic_bug_pipeline import synthesize_and_repair\n    return synthesize_and_repair(args)\n",
        "call": "def cmd_evolve(args):\n    return synthesize_patch(args)\n",
        "attr": "def cmd_evolve(args):\n    return getattr(args, 'bug_origin')\n",
    }
    for kind, src in injected.items():
        hit = _hits(src)
        ck("B", f"B-{kind} 注入禁词 ⇒ 判据转红", bool(hit), f"命中={hit}")


# ── C 组：repair-synthetic 是唯一闭环入口，bug_origin 恒 synthetic ──
def group_c() -> None:
    print("\n【C】职责分离：唯一闭环入口 + synthetic 不可冒充 real")
    cli_src = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")
    tree = ast.parse(cli_src)
    #: 找出所有引用 synthesize_and_repair 的函数（与 r177 F1 同口径，独立复算）
    ref_funcs = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any((isinstance(x, ast.Call) and isinstance(x.func, ast.Name)
                    and x.func.id == "synthesize_and_repair")
                   for x in ast.walk(node)):
                ref_funcs.append(node.name)
    ck("C", "C1 全 cli.py 只有 cmd_repair_synthetic 引用闭环",
       ref_funcs == ["cmd_repair_synthetic"], str(ref_funcs))
    #: bug_origin 在生产 CLI 里没有参数可切成 real
    ck("C", "C2 CLI 无 --bug-origin 之类参数（synthetic 不可伪造）",
       "--bug-origin" not in cli_src and "bug_origin=\"real\"" not in cli_src
       and "bug_origin='real'" not in cli_src)


# ── D 组：口径不可篡改（防把「真修复 0」改口成能力声明）─────────
def group_d() -> None:
    print("\n【D】README r177 结论段仍在（防误改结论）")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    ck("D", "D1 r177 标题含「真修复 0」口径",
       "真修复仍是 0" in readme or "端到端真修复仍是 0" in readme
       or "真修复 0" in readme)
    ck("D", "D2 结论段未被改成「能修真实 bug」的宣称",
       "自动修复真实世界 bug" not in readme
       or "不宣称" in readme)


def main() -> int:
    print("=" * 66)
    print("能力边界契约：evolve 非修 bug / synthetic 唯一 / 真修复 0 口径")
    print("=" * 66)
    for fn in (group_a, group_b, group_c, group_d):
        try:
            fn()
        except Exception as e:                           # noqa: BLE001
            print(f"  FAIL {fn.__name__} 抛异常: {type(e).__name__}: {e}")
            FAILS.append(f"{fn.__name__} raised")
    print("\n" + "=" * 66)
    print(f"总计 {N[0]} 项，通过 {N[0] - len(FAILS)}，失败 {len(FAILS)}")
    for f in FAILS:
        print(f"  - {f}")
    print("=" * 66)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
