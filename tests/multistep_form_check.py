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
from aether.multistep import (extract_prelude, extract_prelude_all,  # noqa: E402
                              extract_setup_prelude)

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

# ── F 组（B / r143）：结构型 setup 抽取（循环内方法调用 → 真实 runner）─
print("F 组：结构型 setup 抽取 extract_setup_prelude（AST 切分，绕开 r142 死结）")
ISET_SRC = '''from boltons.setutils import IndexedSet
def test_iset_index_method():
    original_list = list(range(8, 20)) + list(range(8))
    indexed_list = IndexedSet()
    for i in original_list:
        indexed_list.add(i)
    for i in original_list:
        index = indexed_list.index(i)
        assert index == 0
        indexed_list.pop(index)
'''
ISET_IMPL = '''class IndexedSet:
    def __init__(self): self._l = []
    def add(self, x):
        if x not in self._l: self._l.append(x)
    def index(self, x): return self._l.index(x)
    def pop(self, i): return self._l.pop(i)
'''
ISET_TESTS = [{"name": "i0", "call": "indexed_list.index(original_list[0])", "expect": 0},
              {"name": "p0", "call": "indexed_list.pop(0)", "expect": 8},
              {"name": "i1", "call": "indexed_list.index(original_list[1])", "expect": 0}]

fpl = extract_setup_prelude(ISET_SRC, "test_iset_index_method")
#: F1 结构切分：保留 add 循环、整棵排除断言循环（含有害 index=... 兄弟绑定）
all_prelude = "\n".join(fpl.values())
ck("F1 结构切出任含 add 循环", "indexed_list.add(i)" in all_prelude, str(fpl))
ck("F2 ⛔ 断言循环整棵排除（无 assert / 无有害 index 绑定）",
   "assert" not in all_prelude and "index = indexed_list.index" not in all_prelude,
   str(fpl))
ck("F3 module 层只有 import（不把顶层语句误当 setup 串味）",
   "IndexedSet" in "\n".join(extract_setup_prelude(ISET_SRC, "<module>").values()))

#: F4 抽出的 setup 喂真实runner：循环方法调用执行，多步状态演进 3/3
fi = run_in_sandbox(ISET_IMPL, ISET_TESTS, timeout=15.0, prelude=fpl)
ck("F4 结构抽取 prelude → 真实 runner 多步 3/3（循环 add 真执行）",
   all(r["passed"] for r in fi.results),
   str([(r["passed"], r["why"], r["evidence"][:40]) for r in fi.results]))

#: 反证 1：撤出 prelude ⇒ NameError（证明 F4 pass 成因是抽取内容）
fi_off = run_in_sandbox(ISET_IMPL, ISET_TESTS, timeout=15.0, prelude={})
ck("F5 ⛔ 撤出 setup prelude ⇒ 全 NameError（抽取内容是唯一成因）",
   all((not r["passed"]) and "NameError" in r["evidence"] for r in fi_off.results),
   str([(r["passed"], r["evidence"][:40]) for r in fi_off.results]))

#: 反证 2：断言循环里若被错误收进 prelude（旧行为模拟）⇒ 整组 fail-closed
fi_bad = run_in_sandbox(ISET_IMPL, ISET_TESTS, timeout=15.0,
                        prelude={"bad": "index = indexed_list.index(i)"})
ck("F6 ⛔ 有害绑定喂 runner ⇒ fail-closed(why=import) 不假绿",
   all((not r["passed"]) and r["why"] == "import" for r in fi_bad.results),
   str([(r["passed"], r["why"]) for r in fi_bad.results]))

#: 反证 3：篡改 add 循环（range 8→20 改为 7→19）⇒ 首元素 index 变化 ⇒ 判据转红
fpl_tamper = {k: (v.replace("range(8, 20)", "range(20, 30)") if "original_list" in v else v)
              for k, v in fpl.items()}
fi_tamper = run_in_sandbox(ISET_IMPL, ISET_TESTS, timeout=15.0, prelude=fpl_tamper)
ck("F7 ⛔ 篡改 setup 源数据 ⇒ 判据转红（闸有牙、非万能放行）",
   not all(r["passed"] for r in fi_tamper.results),
   str([(r["passed"], r["evidence"][:40]) for r in fi_tamper.results]))

ck("F8 未知 scope ⇒ 空 prelude（不猜测）",
   extract_setup_prelude(ISET_SRC, "nonexistent") == {})

print(f"\n{'='*60}")
if FAILS:
    print(f"FAIL {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("OK: L1 prelude+match + L2 抽取层同源 + B 结构型 setup 抽取全绿（含反证）")
