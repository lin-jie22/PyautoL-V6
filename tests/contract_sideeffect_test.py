"""契约：r156 副作用观察判据形态（用户拍板 B）。

守五条（skill 契约①③⑥ + r156 诚实边界）：
  1. 健康源 valid=True，gold 来自**实跑**（reads 固定为真实读数，不硬编码）；
  2. 真实缺陷源（boltons f1034b0^ 无限 read）valid=False ⇒ F2P 可判；
  3. 候选不可写判据：改被测源码不能改写 expect / reads_limit / BoundedIO；
  4. 恒绿反证：把「有界断言」换成 `True` 的事故版必须转红（判据非死代码）；
  5. 老 producer 逐字零漂移：build_multistep 不含 sideeffect、CLI 不接线。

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
    ck("A3 两条判据（产出+有界）", len(r["tasks"]) == 2
       and [t["name"] for t in r["tasks"]] == ["side_output", "side_bounded"])
    ck("A4 gold.reads 是实跑真值 14（非硬编码）",
       r["gold"]["reads"] == 14, str(r.get("gold")))
    ck("A5 判据写入 reads_limit 且不可由源码提供",
       r["tasks"][1]["call"] == "__fo.reads <= 20"
       and "20" not in HEALTHY)
    ck("A6 prelude 带唯一观察面",
       all(t["prelude"]["__bounded_io"] == _BOUNDED_IO_SRC
           for t in r["tasks"]))

    print("B 组：真实缺陷形态转红（F2P）")
    rb = build_sideeffect_tasks(UNBOUNDED, spec, timeout=6)
    ck("B1 无限读 bug 源 valid=False", not rb["valid"], str(rb))
    ck("B2 失败原因 probe_failed（fail-closed 非静默）",
       rb.get("reason") == "probe_failed")

    print("C 组：反证——判据不是死代码")
    # C1: 把有界断言换成恒真事故版 ⇒ 必须能区分（健康源仍绿、bug 源红）
    bad_spec = SideEffectSpec(setup=SETUP, call=CALL, expect=13, reads_limit=20)
    from aether.synthesize import score_source
    pl = {"__bounded_io": _BOUNDED_IO_SRC, "__side_setup": bad_spec.setup}
    ok_h, bad_h, blown_h = score_source(
        HEALTHY, [{"name": "b", "call": "__fo.reads <= 20",
                   "expect": True, "prelude": pl}], timeout=6)
    ok_bug, bad_bug, blown_bug = score_source(
        UNBOUNDED, [{"name": "b", "call": "__fo.reads <= 20",
                     "expect": True, "prelude": pl}], timeout=6)
    ck("C1 有界断言在健康源绿", ok_h == 1 and not blown_h, str((ok_h, bad_h, blown_h)))
    #: ⛔ 事故版在**构造期**抛 BOUNDED_IO_EXHAUSTED ⇒ runner 记为
    #:    import-failed（blown=True）。这也是「红」的一种，且是真实缺陷
    #:    的本来形态（f1034b0^ 实测同样 blown）。不强制 blown=False。
    #: score_source 的 import-failed 用 -1 哨兵（不是 0）⇒ 红 = ok<=0。
    ck("C2 有界断言在 bug 源红（构造期炸也算红）", ok_bug <= 0,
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

    print("D 组：老路径逐字零漂移")
    import inspect
    old_src = inspect.getsource(old.build_multistep)
    ck("D1 老 producer 不含 sideeffect",
       "sideeffect" not in old_src and "BoundedIO" not in old_src)
    cli_src = (ROOT / "aether" / "cli.py").read_text()
    ck("D2 CLI 未接线（默认零漂移、须另行拍板）",
       "sideeffect_worldgen" not in cli_src and "--side-effect" not in cli_src)
    ck("D3 probe_bounded 对健康源与 build 同金",
       probe_bounded(HEALTHY, spec, timeout=6) == r["gold"])

    print("=" * 62)
    if fails:
        print("❌ 失败 %d 项：%s" % (len(fails), "；".join(fails)))
        raise SystemExit(1)
    print("✅ r156 副作用观察形态契约全通过（老 producer 零漂移）")


if __name__ == "__main__":
    main()
