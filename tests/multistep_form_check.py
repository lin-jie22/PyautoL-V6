#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""契约（L1 / r136 + L2 / r138）：runner 的 setup prelude 注入 + match= 形态 + 抽取层同源产出，必须**实测生效**。

## 为什么要有这一组（施工蓝图 A 节真实 runner 三态）

§207 多步判据的形态缺口机械成因：`next(g)` 保留引用 ⇒ NameError（setup
对象不在 runner ns）；内联 `next(daterange(...))` ⇒ 每次新建（§172，
两条 call 得 1,1）；唯一出路是 runner 在 exec(src) 后把 setup 作为
prelude exec 进同一 ns。§171 的 `match=` 缺口：现有 runner 只判异常
类型，拿不到 `pytest.raises(..., match='...')` 的消息鉴别力。

## 守什么

1. **态1/态2/态3** 三态读数逐字钉死（真实 run_in_sandbox，非模拟 runner）。
2. **反证**：不带 prelude 的同样 call 必须 NameError —— 证明 prelude
   注入是态3 pass 的**唯一成因**（skill 契约⑥：撤回只换条件）。
3. **match=** 命中/不命中/非法正则三例，`why` 只出既有三类（不新增尺子）。
4. **老路径字节不变**：不传 prelude / match 时行为与改造前一致。
5. **(L2)** 抽取层 `extract_prelude` 从测试源码抽出的 prelude 喂进同一真实
   runner 必须得到态3 读数；同源（复用 collect_bindings）+ 非万能注入有反证。

跑法（离线，秒级）：
    python tests/contract_multistep_form_test.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aether.environment import run_in_sandbox  # noqa: E402
from aether.multistep import extract_prelude, extract_prelude_all  # noqa: E402

FAILS = []


def ck(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'} {name} {detail if not cond else ''}")
    if not cond:
        FAILS.append(name)


SRC = '''def daterange(a, b):
    cur = a
    while cur <= b:
        yield cur
        cur += 1
def validate(n):
    if not (0 < n < 100):
        raise ValueError(f"20 <= size <= 36 got {n}")
'''


def run(tests, **kw):
    return run_in_sandbox(SRC, tests, timeout=15.0, **kw)


# ── A 组：三态逐字读数 ───────────────────────────────────────────────
print("A 组：三态读数")
v1 = run([{"name": "q0", "call": "next(g)"},
          {"name": "q1", "call": "next(g)", "raises": "StopIteration"}])
ck("A1 态1 保留引用无 prelude ⇒ NameError",
   all((not r["passed"]) and r["why"] == "raise" and "NameError" in r["evidence"]
       for r in v1.results), str([(r["passed"], r["why"]) for r in v1.results]))

v2 = run([{"name": "q0", "call": "next(daterange(1,3))", "expect": 1},
          {"name": "q1", "call": "next(daterange(1,3))", "expect": 1}])
ck("A2 态2 内联构造器 ⇒ 两条都 got=1（每次新建）",
   all(r["passed"] for r in v2.results)
   and all("got=1" in r["evidence"] for r in v2.results),
   str([r["evidence"][:40] for r in v2.results]))

v3 = run([{"name": "q0", "call": "next(g)", "expect": 1},
          {"name": "q1", "call": "next(g)", "raises": "StopIteration"}],
         prelude={"g": "g = daterange(1, 1)"})
ck("A3 态3 注入 prelude ⇒ q0 got=1 + q1 StopIteration",
   v3.results[0]["passed"] and "got=1" in v3.results[0]["evidence"]
   and v3.results[1]["passed"] and v3.results[1]["why"] == "behavior"
   and "StopIteration" in v3.results[1]["evidence"],
   str([(r["passed"], r["why"], r["evidence"][:40]) for r in v3.results]))

# ── B 组：反证（撤回 prelude 注入 ⇒ 态3 转红）────────────────────────
print("B 组：反证（同 call 不带 prelude 必须失效）")
v3_without = run([{"name": "q0", "call": "next(g)", "expect": 1},
                  {"name": "q1", "call": "next(g)", "raises": "StopIteration"}])
ck("B1 态3 的 call 去掉 prelude ⇒ 两条 NameError（prelude 是唯一成因）",
   all((not r["passed"]) and "NameError" in r["evidence"]
       for r in v3_without.results),
   str([(r["passed"], r["evidence"][:40]) for r in v3_without.results]))
ck("B2 prelude 只作用于同一 ns 的对象（非全局注入）",
   v3.results[0]["passed"] and not v3_without.results[0]["passed"])

# ── C 组：match= 三例 + why 尺子不扩张 ────────────────────────────────
print("C 组：match= 形态")
vm = run([
    {"name": "m_hit", "call": "validate(500)", "raises": "ValueError",
     "match": r"20 <= size <= 36"},
    {"name": "m_miss", "call": "validate(500)", "raises": "ValueError",
     "match": r"XYZ_NOMATCH"},
    {"name": "m_bad", "call": "validate(500)", "raises": "ValueError",
     "match": r"["},
])
ck("C1 match 命中 ⇒ behavior pass",
   vm.results[0]["passed"] and vm.results[0]["why"] == "behavior"
   and "hit=True" in vm.results[0]["evidence"],
   str(vm.results[0]))
ck("C2 match 不命中 ⇒ mismatch（强题，非 crash）",
   (not vm.results[1]["passed"]) and vm.results[1]["why"] == "mismatch",
   str(vm.results[1]))
ck("C3 非法正则 ⇒ mismatch 不静默降级",
   (not vm.results[2]["passed"]) and vm.results[2]["why"] == "mismatch"
   and "bad match regex" in vm.results[2]["evidence"],
   str(vm.results[2]))
ck("C4 why 只出既有三类（未新增第四类尺子）",
   all(r["why"] in ("behavior", "mismatch", "raise", "import")
       for r in (v1.results + v2.results + v3.results + vm.results)))

# ── D 组：老路径字节不变 ─────────────────────────────────────────────
print("D 组：老路径不变")
v_old = run([{"name": "e0", "call": "daterange(1,3)", "expect": "NOPE"}])
ck("D1 无 prelude/match 时旧判据照常求值",
   (not v_old.results[0]["passed"]) and v_old.results[0]["why"] == "mismatch"
   and "got=" in v_old.results[0]["evidence"],
   str(v_old.results[0]))

# ── E 组（L2 / r138）：抽取层同源产出 → 真实 runner 三态 ──────────────
print("E 组：抽取层 extract_prelude → runner（新文件、extract.py 零改动）")
T_SRC = '''def test_next():
    g = daterange(1, 1)
    assert next(g) == 1
'''
DTESTS = [{"name": "q0", "call": "next(g)", "expect": 1},
          {"name": "q1", "call": "next(g)", "raises": "StopIteration"}]

#: 从测试源码抽 prelude（唯一入口，复用 collect_bindings 的 AST）
pl = extract_prelude(T_SRC, "test_next")
ck("E1 抽出 setup 绑定，逐字等于手工 prelude（同源非另写）",
   pl == {"g": "g = daterange(1, 1)"}, str(pl))
ve = run(DTESTS, prelude=pl)
ck("E2 抽出的 prelude 喂真实 runner ⇒ 态3（q0 got=1 + q1 StopIteration）",
   ve.results[0]["passed"] and "got=1" in ve.results[0]["evidence"]
   and ve.results[1]["passed"] and "StopIteration" in ve.results[1]["evidence"],
   str([(r["passed"], r["evidence"][:40]) for r in ve.results]))

#: 反证 1：撤掉抽取结果（空 prelude）⇒ 同 call 必 NameError。
#: 只换 prelude 一个条件，证明态3 pass 的成因是抽取内容而非 runner 本身。
ve_off = run(DTESTS, prelude={})
ck("E3 ⛔ 撤出抽取 prelude ⇒ 两条 NameError（抽取内容是唯一成因）",
   all((not r["passed"]) and "NameError" in r["evidence"]
       for r in ve_off.results),
   str([(r["passed"], r["evidence"][:40]) for r in ve_off.results]))

#: 反证 2：篡改抽取的 rhs（把 1,1 换成 1,3）⇒ q1 不再 StopIteration。
#: 证明抽取结果被真实执行、不是万能放行。
ve_tamper = run(DTESTS, prelude={"g": "g = daterange(1, 3)"})
ck("E4 ⛔ 篡改抽取 rhs ⇒ q1 不再 StopIteration（闸有牙、非万能注入）",
   ve_tamper.results[1]["passed"] is False,
   str([(r["passed"], r["evidence"][:40]) for r in ve_tamper.results]))

#: 作用域隔离：module 层无绑定、不跨函数串味（老路径不变）。
allsc = extract_prelude_all(T_SRC)
ck("E5 module 层无绑定、setup 只在 test_next 作用域（不串味）",
   allsc.get("<module>") == {}
   and allsc.get("test_next") == {"g": "g = daterange(1, 1)"},
   str(allsc))
ck("E6 未知作用域 ⇒ 空 prelude（不猜测、不回退）",
   extract_prelude(T_SRC, "nonexistent") == {})

print(f"\n{'='*60}")
if FAILS:
    print(f"FAIL {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("OK: L1 prelude+match + L2 抽取层同源产出契约全绿（含反证）")
