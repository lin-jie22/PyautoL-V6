"""契约：r156 副作用观察判据形态（用户拍板 B）。

守五条（skill 契约①③⑥ + r156 诚实边界）：
  1. 健康源 valid=True，gold 来自**实跑**（reads 固定为真实读数，不硬编码）；
  2. 真实缺陷源（boltons f1034b0^ 无限 read）valid=False ⇒ F2P 可判；
  3. 候选不可写判据：改被测源码不能改写 expect / reads_limit / BoundedIO；
  4. 恒绿反证：把「精确读数断言」换成 `True` 的事故版必须转红（非死代码）；
  5. 老 producer 逐字零漂移：build_multistep 不含 sideeffect、CLI 不接线；
  6. r157 假绿反证：产出相同但 reads=0 的「跳过读取」源，上界口径放过、
     精确口径拦住（真实缺陷 f1034b0 的伪修形态）。

⛔ 本契约不依赖真实 repo：用内存合成源（构造期无限 read）复刻缺陷形态，
   真实 repo 读数写在报告 §15，契约本身离线可回归。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

HEALTHY = """import io
class Target:
    def __init__(self, reader):
        self.n = 0
        while '\\n' not in reader(1):
            if self.n > 12:      # 健康版：构造期有界退出
                break
            self.n += 1
"""

#: 事故版：去掉有界 guard ⇒ 构造期一直 read（复刻 f1034b0^ 的形态）。
#: 上限由 BoundedIO 的 max_reads 兜底 ⇒ 事故版抛 BOUNDED_IO_EXHAUSTED，
#: 而不是真的死循环（测试必须终止）。
UNBOUNDED = HEALTHY.replace(
    "            if self.n > 12:      # 健康版：构造期有界退出\n"
    "                break\n", "")

SETUP = "__fo = BoundedIO('abc')\n__it = Target(__fo.read)"
CALL = "__it.n"


def main():
    from aether.sideeffect_worldgen import (
        SIDEEFFECT_KIND, SideEffectSpec, _BOUNDED_IO_SRC,
        build_sideeffect_tasks, probe_bounded)
    from aether import multistep_worldgen as old

    fails = []

    def ck(name, cond, extra=""):
        print(("  PASS " if cond else "  FAIL ") + name
              + (f" — {extra}" if extra and not cond else ""))
        if not cond:
            fails.append(name)

    #: 健康源构造期真实读数：读 14 次后 n=13（已实测，非猜测）
    spec = SideEffectSpec(setup=SETUP, call=CALL, expect=13,
                          reads_limit=20)
    print("A 组：健康源 gold 来自实跑")
    r = build_sideeffect_tasks(HEALTHY, spec, timeout=6)
    ck("A1 健康源 valid=True", r["valid"], str(r))
    ck("A2 kind 独立命名空间", r["kind"] == SIDEEFFECT_KIND == "sideeffect")
    ck("A3 两条判据（产出+精确读数）", len(r["tasks"]) == 2
       and [t["name"] for t in r["tasks"]] == ["side_output", "side_bounded"])
    ck("A4 gold.reads 是实跑真值 14（非硬编码）",
       r["gold"]["reads"] == 14, str(r.get("gold")))
    ck("A5 判据写入精确 gold.reads（==14）且不可由源码提供",
       r["tasks"][1]["call"] == "__fo.reads == 14"
       and "14" not in HEALTHY, r["tasks"][1]["call"])
    ck("A6 prelude 带唯一观察面",
       all(t["prelude"]["__bounded_io"] == _BOUNDED_IO_SRC
           for t in r["tasks"]))

    print("B 组：真实缺陷形态转红（F2P）")
    rb = build_sideeffect_tasks(UNBOUNDED, spec, timeout=6)
    ck("B1 无限读 bug 源 valid=False", not rb["valid"], str(rb))
    ck("B2 失败原因 probe_failed（fail-closed 非静默）",
       rb.get("reason") == "probe_failed")

    print("C 组：反证——判据不是死代码")
    # C1: 用 build 实际生成的精确读数断言（不是手写副本）验健康绿 / bug 红
    from aether.synthesize import score_source
    real_call = r["tasks"][1]["call"]        # "__fo.reads == 14"
    bad_spec = SideEffectSpec(setup=SETUP, call=CALL, expect=13, reads_limit=20)
    pl = {"__bounded_io": _BOUNDED_IO_SRC, "__side_setup": bad_spec.setup}
    ok_h, bad_h, blown_h = score_source(
        HEALTHY, [{"name": "b", "call": real_call,
                   "expect": True, "prelude": pl}], timeout=6)
    ok_bug, bad_bug, blown_bug = score_source(
        UNBOUNDED, [{"name": "b", "call": real_call,
                     "expect": True, "prelude": pl}], timeout=6)
    ck("C1 精确读数断言在健康源绿", ok_h == 1 and not blown_h, str((ok_h, bad_h, blown_h)))
    #: ⛔ 事故版在**构造期**抛 BOUNDED_IO_EXHAUSTED ⇒ runner 记为
    #:    import-failed（blown=True）。这也是「红」的一种，且是真实缺陷
    #:    的本来形态（f1034b0^ 实测同样 blown）。不强制 blown=False。
    #: score_source 的 import-failed 用 -1 哨兵（不是 0）⇒ 红 = ok<=0。
    ck("C2 精确读数断言在 bug 源红（构造期炸也算红）", ok_bug <= 0,
       str((ok_bug, bad_bug, blown_bug)))
    # C3: 去掉 BoundedIO 观察面 ⇒ 构造期拒收
    try:
        SideEffectSpec(setup="__it = Target(None)", call=CALL,
                       expect=13, reads_limit=20)
        c3 = False
    except ValueError:
        c3 = True
    ck("C3 setup 绕过观察面 ⇒ 构造期拒绝", c3)
    # C4: 非法 reads_limit ⇒ fail-closed
    try:
        SideEffectSpec(setup=SETUP, call=CALL, expect=0, reads_limit=0)
        c4 = False
    except ValueError:
        c4 = True
    ck("C4 reads_limit=0 ⇒ 构造期拒绝", c4)

    print("E 组：r157 假绿反证——上界放过、精确拦住")
    #: 假绿形态：产出断言照给（n=13），但构造期**不读数据**（reads=0）。
    #: 对应真实缺陷 f1034b0 的伪修 `if rs==1.0`→`!=`：跳过对齐直接 EOF，
    #: 产出都是 []，只靠上界 reads<=100 会放过它。精确口径必须拦住。
    #: ⛔ 判据只读全部来自上方 A 组在健康源上 build 的 `r["tasks"]`：
    #:    gold 只生成一次，假绿源拿固定判据判，不能给它重算 gold 的机会。
    FAKE_GREEN = """import io
class Target:
    def __init__(self, reader):
        self.n = 13
"""
    pl_fg = {"__bounded_io": _BOUNDED_IO_SRC, "__side_setup": SETUP}
    fg_out, _, fg_blown = score_source(
        FAKE_GREEN, [{"name": "out", "call": CALL, "expect": 13,
                      "prelude": pl_fg}], timeout=6)
    fg_upper, _, _ = score_source(
        FAKE_GREEN, [{"name": "b", "call": "__fo.reads <= 20",
                      "expect": True, "prelude": pl_fg}], timeout=6)
    fg_exact, fg_bad, _ = score_source(
        FAKE_GREEN, [{"name": "b", "call": real_call,
                      "expect": True, "prelude": pl_fg}], timeout=6)
    ck("E1 假绿源产出断言绿（上界口径无法从产出区分）",
       fg_out == 1 and not fg_blown, str((fg_out, fg_blown)))
    ck("E2 上界口径放过假绿（reads=0<=20 ⇒ 旧口径有洞）",
       fg_upper == 1, str(fg_upper))
    ck("E3 精确口径拦住假绿（reads!=gold ⇒ 转红）",
       fg_exact == 0 and "b" in fg_bad, str((fg_exact, fg_bad)))

    print("D 组：老路径逐字零漂移 + r161 接线后反证项翻转")
    import inspect
    old_src = inspect.getsource(old.build_multistep)
    ck("D1 老 producer 不含 sideeffect",
       "sideeffect" not in old_src and "BoundedIO" not in old_src)
    cli_src = (ROOT / "aether" / "cli.py").read_text()
    #: r161 拍板「轻量接线」⇒ D2 反证项**翻转且加强**（skill eval-standard-
    #: anchoring 契约⑥：红测试的反证项在实现后必须翻转，不能删掉或靠改名
    #: 绕过）。旧断言「CLI 未接线」是暂态，接线后必须换成更强的精确断言：
    #:   ① 接线只在独立 sideeffect 子命令；② cmd_evolve 默认路径 AST 函数体
    #:      零引用（全文搜会因新增 cmd 函数假红，必须按函数体取）；
    #:   ③ spec 文件白名单拒绝注入 gold（标准不可被被测者改写，契约①）。
    #: ⛔ 断言行为/结构，不断言注释——注释可留旧写法照样通过。
    import ast as _ast
    _tree = _ast.parse(cli_src)
    _evolve_body = ""
    for _n in _tree.body:
        if isinstance(_n, (_ast.FunctionDef, _ast.AsyncFunctionDef)) \
                and _n.name == "cmd_evolve":
            _evolve_body = _ast.get_source_segment(cli_src, _n) or ""
            break
    ck("D2a sideeffect 独立子命令已接线（r161 拍板）",
       'def cmd_sideeffect' in cli_src and
       '"sideeffect": cmd_sideeffect' in cli_src and
       '_sub("sideeffect"' in cli_src)
    ck("D2b cmd_evolve 默认路径 AST 函数体零 sideeffect 引用",
       bool(_evolve_body) and "sideeffect" not in _evolve_body.lower(),
       "cmd_evolve 函数体 %d 行" % _evolve_body.count("\n"))
    se_cli_src = (ROOT / "aether" / "sideeffect_cli.py").read_text()
    ck("D2c spec 白名单拒 gold 注入（标准不可写）",
       "SPEC_FIELDS" in se_cli_src and "unknown" in se_cli_src)
    ck("D3 probe_bounded 对健康源与 build 同金",
       probe_bounded(HEALTHY, spec, timeout=6) == r["gold"])

    print("=" * 62)
    if fails:
        print("❌ 失败 %d 项：%s" % (len(fails), "；".join(fails)))
        raise SystemExit(1)
    print("✅ r156 副作用观察形态契约全通过（老 producer 零漂移）")


if __name__ == "__main__":
    main()
