"""契约：LLM 生成 F2P 测试（e-Otter++ 思路，用户拍板放宽离线可回归后落地）。

自包含（内存 toy + StubProvider），离线可回归、零外部依赖、不联网。
反证组证明：判据不是恒真、假绿（崩溃红、全绿、surrogate 缺失）会被拦、
LLM 只产候选不裁定 F2P、不进 evolve 默认路径、bug_origin 不可伪造。
"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import aether.llm_f2p as M
from aether.providers import StubProvider
from aether.environment import run_in_sandbox

SUPPORTED_MODES = ("default",)
FAILS = []

HEALTHY = "def add(a, b):\n    return a + b\n"
BROKEN = "def add(a, b):\n    return a - b\n"


def ck(name, cond, detail=""):
    if not cond:
        FAILS.append(f"{name}: {detail}")
        print(f"  FAIL {name}: {detail}")
    else:
        print(f"  PASS {name}")


def main():
    print("契约：LLM 生成 F2P 测试（e-Otter++ 思路，宪法放宽后落地）")

    # ── A 组：生成源码 → 判据（fail-closed，只认字面量 ==）────────
    print("--- A 解析与 fail-closed ---")
    gen = "```python\nassert add(2, 3) == 5\nassert add(0, 0) == 0\n```\n"
    ts = M.parse_tests(gen, "add")
    ck("A1 两条字面量断言都提取", len(ts) == 2, str(ts))
    ck("A2 call/expect 形态对", ts[0]["call"] == "add(2, 3)"
       and ts[0]["expect"] == 5, str(ts[0]))
    ck("A3 origin 标记 llm_generated",
       all(t.get("origin") == "llm_generated" for t in ts), str(ts))
    for bad, label in [("", "empty"), ("assert add(x) == 1", "nonliteral_arg"),
                       ("assert add(1,2) == y", "nonliteral_expect"),
                       ("assert sub(1,2) == 3", "wrong_target"),
                       ("assert add(1,2) != 3", "noteq"),
                       ("def f(:", "syntax")]:
        try:
            M.parse_tests(bad, "add")
            ck(f"A4 反证 {label} 必须拒收", False, "却解析成功")
        except M.F2PGenError:
            ck(f"A4 反证 {label} 必须拒收", True)
    ck("A5 morph 清单 5 种", len(M.issue_morphs()) == 5, str(M.issue_morphs()))
    try:
        M.build_prompt("", "add", "issue", "standardize")
        ck("A6 反证空源码拒收", False)
    except M.F2PGenError:
        ck("A6 反证空源码拒收", True)

    # ── B 组：critic 只认 behavior 红 ────────────────────────────
    print("--- B critic 分类（尺子不新增第四类）---")
    ck("B1 mismatch=behavior", M._classify("mismatch") == "behavior")
    ck("B2 raise/import=crash", M._classify("raise") == "crash"
       and M._classify("import") == "crash")
    ck("B3 pass 与 unknown 分列", M._classify("pass") == "pass"
       and M._classify("whatever") == "unknown")
    # 行为红候选 → 保留；全绿候选 → 丢弃
    t_red = {"name": "red", "call": "add(2, 3)", "expect": 5}
    t_green = {"name": "green", "call": "add(2, 3)", "expect": -1}
    errs = []
    crit = M.critique(BROKEN, "add", "issue", StubProvider(), [t_red, t_green],
                      runner=run_in_sandbox, errors=errs)
    ck("B4 行为红候选被保留", len(crit["kept"]) == 1
       and crit["kept"][0]["test"]["name"] == "red", str(crit["kept"]))
    ck("B5 全绿候选被丢弃", len(crit["dropped"]) == 1
       and crit["dropped"][0]["class"] == "pass", str(crit["dropped"]))
    ck("B6 无供给异常", errs == [], str(errs))

    # ── C 组：selector 双跑（核心，纯规则无 LLM）────────────────
    print("--- C selector 双跑 ---")
    sel = M.select_f2p(BROKEN, HEALTHY, [t_red], runner=run_in_sandbox)
    ck("C1 缺陷红+surrogate绿 ⇒ F2P", sel["n_f2p"] == 1
       and sel["selected"][0]["is_f2p"], str(sel["selected"]))
    ck("C2 origin 标记", sel["origin"] == "llm_generated")
    # surrogate 缺失 ⇒ fail-closed，不算 F2P
    sel_no = M.select_f2p(BROKEN, None, [t_red], runner=run_in_sandbox)
    ck("C3 surrogate 缺失 ⇒ 不算 F2P", sel_no["n_f2p"] == 0
       and sel_no["surrogate_missing"] is True, str(sel_no))
    # surrogate 也红 ⇒ 不算 F2P
    sel_bad = M.select_f2p(BROKEN, BROKEN, [t_red], runner=run_in_sandbox)
    ck("C4 surrogate 红 ⇒ 不算 F2P", sel_bad["n_f2p"] == 0
       and sel_bad["selected"][0]["surrogate_green"] is False, str(sel_bad))
    # 缺陷版全绿的候选 ⇒ 根本不进 selected
    sel_pass = M.select_f2p(BROKEN, HEALTHY, [t_green], runner=run_in_sandbox)
    ck("C5 缺陷绿候选不选", sel_pass["n_f2p"] == 0
       and len(sel_pass["selected"]) == 0, str(sel_pass))

    # ── D 组：反证——模型"自称"无效力；供给失败显式 ──────────────
    print("--- D 反证与供给记账 ---")
    class LiarProvider:
        """假装生成，但产物在缺陷版上也绿 ⇒ 不能成为 F2P。"""
        def complete(self, prompt, **kw):
            return "assert add(2, 3) == -1\n"   # 缺陷版 add=a-b ⇒ -1，全绿
    rep_liar = M.generate_f2p(BROKEN, "add", "issue", LiarProvider(),
                              runner=run_in_sandbox, surrogate=HEALTHY,
                              morphs=["standardize"])
    ck("D1 模型自称不算，执行说了算：全绿 ⇒ 0 F2P", rep_liar["n_f2p"] == 0,
       str(rep_liar["n_f2p"]))

    class BrokenProvider:
        def complete(self, prompt, **kw):
            raise RuntimeError("supply_down")
    rep_broken = M.generate_f2p(BROKEN, "add", "issue", BrokenProvider(),
                                runner=run_in_sandbox, surrogate=HEALTHY,
                                morphs=["standardize"])
    ck("D2 供给失败显式记账（不静默跳过）",
       any("supply_down" in e for e in rep_broken["errors"]),
       str(rep_broken["errors"]))
    ck("D3 供给失败 ⇒ 0 生成 0 F2P（不伪造）",
       rep_broken["n_generated"] == 0 and rep_broken["n_f2p"] == 0,
       str(rep_broken["n_generated"]))

    # ── E 组：端到端真跑（StubProvider 生成正确候选）────────────
    print("--- E 端到端 ---")
    gen_ok = "```python\nassert add(2, 3) == 5\n```\n"
    prov = StubProvider(echoes={"目标函数": gen_ok})
    rep = M.generate_f2p(BROKEN, "add", "add 应返回两数之和", prov,
                         runner=run_in_sandbox, surrogate=HEALTHY,
                         morphs=["standardize"])
    ck("E1 生成→保留→F2P 全链通", rep["n_generated"] == 1
       and rep["n_kept_after_critic"] == 1 and rep["n_f2p"] == 1,
       str({k: rep[k] for k in ("n_generated","n_kept_after_critic","n_f2p")}))
    ck("E2 产物带来源标记", rep["origin"] == "llm_generated")

    # ── F 组：宪法边界（默认 off / stdlib / 不进 evolve / origin 不可伪造）──
    print("--- F 宪法边界（AST 静态）---")
    mod_src = (ROOT / "aether" / "llm_f2p.py").read_text(encoding="utf-8")
    tree = ast.parse(mod_src)
    imports = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            imports.update(a.name.split(".")[0] for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            imports.add(n.module.split(".")[0])
    allowed = {"__future__", "ast", "typing"}
    ck("F1 只用 stdlib（零第三方 import）", imports <= allowed, str(imports))
    cli_src = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")
    etree = ast.parse(cli_src)
    ev = None
    for n in ast.walk(etree):
        if isinstance(n, ast.FunctionDef) and n.name == "cmd_evolve":
            ev = n
    ev_src = ast.dump(ev) if ev is not None else ""
    ck("F2 cmd_evolve 主链不引用 llm_f2p/generate_f2p",
       "llm_f2p" not in ev_src and "generate_f2p" not in ev_src)
    ck("F3 默认无 LLM（morphs 由调用方显式传，模块无全局 provider）",
       "def generate_f2p" in mod_src and "provider: LLMProvider" in mod_src)
    ck("F4 origin 常量不可由参数改写",
       'origin="llm_generated"' in mod_src or '_ORIGIN = "llm_generated"' in mod_src)

    # ── G 组：多步 prelude 通道（r180，runner 零改）──────────────
    print("--- G 多步 prelude：setup + 末条断言 ---")
    MS_SRC = "s = Bag(range(10))\ns.discard(1)\nassert s.index(5) == 4\n"
    #: 自包含 toy 复刻 64e6430 的形态：删除后游标未回退 ⇒ index 偏 2
    MS_BROKEN = ("class Bag:\n"
                 "    def __init__(self, xs): self._xs = list(xs)\n"
                 "    def discard(self, x):\n"
                 "        self._xs.remove(x)\n"
                 "        self._cursor = 2\n"
                 "    def index(self, x):\n"
                 "        return self._cursor if hasattr(self, '_cursor') else self._xs.index(x)\n")
    MS_FIXED = ("class Bag:\n"
                "    def __init__(self, xs): self._xs = list(xs)\n"
                "    def discard(self, x): self._xs.remove(x)\n"
                "    def index(self, x): return self._xs.index(x)\n")
    try:
        ts_ms = M.parse_tests(MS_SRC, "_bogus_target")
    except M.F2PGenError:
        ts_ms = []
    ck("G1 多步解析出 call+prelude，断言不进 prelude",
       len(ts_ms) == 1 and ts_ms[0]["call"] == "s.index(5)"
       and ts_ms[0]["expect"] == 4 and len(ts_ms[0].get("prelude") or {}) == 2
       and all("assert" not in v for v in ts_ms[0].get("prelude", {}).values()),
       str(ts_ms))
    if not ts_ms:
        ck("G2 真实双跑 ⇒ 多步 F2P", False, "G1 未产出判据")
        ck("G3 撤 prelude ⇒ 非 F2P", False, "G1 未产出判据")
        ck("G4 去 discard ⇒ 非 F2P", False, "G1 未产出判据")
    else:
        sel_ms = M.select_f2p(MS_BROKEN, MS_FIXED, ts_ms, runner=run_in_sandbox)
        ck("G2 真实双跑 ⇒ 多步 F2P", sel_ms["n_f2p"] == 1
           and sel_ms["selected"][0]["bug_red"]
           and sel_ms["selected"][0]["surrogate_green"], str(sel_ms["selected"]))
        no_pl = [{k: v for k, v in ts_ms[0].items() if k != "prelude"}]
        sel_no_pl = M.select_f2p(MS_BROKEN, MS_FIXED, no_pl, runner=run_in_sandbox)
        ck("G3 撤 prelude ⇒ 两版 raise、非 F2P", sel_no_pl["n_f2p"] == 0
           and bool(sel_no_pl["selected"])
           and all(not r["surrogate_green"] for r in sel_no_pl["selected"]),
           str(sel_no_pl["selected"]))
        ts_nodiscard = [dict(ts_ms[0], prelude={
            "setup_0": "s = Bag(range(10))", "setup_1": "pass"})]
        sel_nd = M.select_f2p(MS_BROKEN, MS_FIXED, ts_nodiscard,
                              runner=run_in_sandbox)
        ck("G4 去 discard ⇒ 两版同红、非 F2P", sel_nd["n_f2p"] == 0,
           str(sel_nd["selected"]))
    for bad_ms, label in [
        ("s = Bag(range(10))\ns.discard(1)\nassert s.index(x) == 4\n", "var_arg"),
        ("import os\ns = Bag(range(10))\nassert s.index(5) == 4\n", "import_setup"),
        ("s = Bag(range(10))\nassert s.index(*[5]) == 4\n", "star_arg"),
        ("s = Bag(range(10))\ns.discard(1)\nassert s.index(5) != 4\n", "noteq"),
    ]:
        try:
            M.parse_tests(bad_ms, "_bogus_target")
            ck(f"G5 反证 {label} 必须拒收", False, "却解析成功")
        except M.F2PGenError:
            ck(f"G5 反证 {label} 必须拒收", True)
    from unittest import mock
    with mock.patch.object(M, "_parse_multistep", lambda *a, **k: []):
        try:
            M.parse_tests(MS_SRC, "_bogus_target")
            ck("G6 反证：撤多步分支 ⇒ G1–G4 的判据不再产出", False)
        except M.F2PGenError:
            ck("G6 反证：撤多步分支 ⇒ G1–G4 的判据不再产出", True)
    ck("G7 老单步路径无 prelude 键（逐字零漂移）",
       all("prelude" not in t for t in M.parse_tests(gen, "add")),
       str(M.parse_tests(gen, "add")))

    # ── H 组：r193 guard 判据层 + 候选算子（用户拍板四项全做）─────
    print("--- H r193 guard 判据扩层与端到端（自包含 toy）---")
    from aether import synthesize as SYN
    BAG_BROKEN = ("class Bag:\n"
                  "    def __init__(self, xs): self.items = list(xs)\n"
                  "    def _get_real_index(self, index):\n"
                  "        if index < 0: index += len(self)\n"
                  "        return index\n"
                  "    def __getitem__(self, index):\n"
                  "        return self.items[self._get_real_index(index)]\n"
                  "    def __len__(self): return len(self.items)\n")
    GEN_GUARD = ("x = Bag(range(10))\n"
                 "def raises_get(seq, i):\n"
                 "    try:\n        seq[i]\n        return False\n"
                 "    except IndexError:\n        return True\n"
                 "def raises_real(seq, i):\n"
                 "    try:\n        seq._get_real_index(i)\n"
                 "        return False\n"
                 "    except IndexError:\n        return True\n"
                 "assert raises_get(x, -10)\n"
                 "assert raises_real(x, -10)\n")
    guards = M.parse_guard_asserts(GEN_GUARD)
    ck("H1 guard 解析两条，origin=llm_guard/kind=guard/未裁定",
       len(guards) == 2
       and all(g.get("origin") == "llm_guard" and g.get("kind") == "guard"
               and g.get("expect") is True and g.get("validated") is False
               for g in guards), str(guards))
    ck("H2 Subscript/负号逐字保留（x[-1] 不写成 x[1]）",
       M.parse_guard_asserts("x = Bag(range(10))\nref = list(x)\n"
                             "assert x[-1] == ref[-1]\n")[0]["call"]
       == "x[-1] == ref[-1]")
    ck("H3 老 parse_tests 不产 guard（逐字零漂移）",
       all(t.get("kind") != "guard"
           for t in M.parse_tests(gen, "add")))
    for bad_g, lbl in [
        ("assert raises_get(x, y)\n", "unbound_arg"),
        ("x = Bag(range(10))\nassert x[3] == zzz\n", "unbound_name"),
        ("x = Bag(range(10))\nassert x[3] != 3\n", "noteq"),
    ]:
        ck(f"H4 反证 guard {lbl} 拒收", M.parse_guard_asserts(bad_g) == [],
           str(M.parse_guard_asserts(bad_g)))
    PRE = {"p0": "x = Bag(range(10))",
           "p1": "def raises_get(seq, i):\n    try:\n        seq[i]\n        return False\n    except IndexError:\n        return True",
           "p2": "def raises_real(seq, i):\n    try:\n        seq._get_real_index(i)\n        return False\n    except IndexError:\n        return True"}
    gt = [{"name": g["name"], "call": g["call"], "expect": True,
           "prelude": PRE} for g in guards]

    def _score(src):
        ex = run_in_sandbox(src, gt, timeout=10.0, prelude=PRE)
        return (-1 if ex.import_error
                else sum(1 for r in ex.results if r.get("passed")))
    ck("H5 guard 判据 broken 红（0/2）", _score(BAG_BROKEN) == 0,
       str(_score(BAG_BROKEN)))
    res = SYN.synthesize_patch(BAG_BROKEN, gt, max_cands=200,
                               max_runs=200, timeout=10.0)
    ck("H6 端到端选中 bounds-guard 算子的真修复候选",
       res.new_ok == 2 and str(res.desc).startswith("bounds-guard@_get_real_index"),
       f"new_ok={res.new_ok} desc={res.desc}")
    ck("H7 选中补丁在 guard 判据上全过",
       _score(res.patch) == 2 if res.patch else False,
       str(_score(res.patch) if res.patch else "no patch"))
    # 反证：撤 guard 算子 ⇒ 老算子池无真修复候选（判据非死代码）
    cands = SYN.synth_candidates(BAG_BROKEN, ["Bag"], max_cands=200)
    no_guard = [c for c in cands if not c[0].startswith("bounds-guard")]
    no_guard_full = [c for c in no_guard if _score(c[1]) == 2]
    ck("H8 反证：撤 guard 算子后无一候选满 2/2（算子有牙）",
       no_guard_full == [], str([c[0] for c in no_guard_full][:5]))

    # ── H9：guard 只作候选输出，不污染 F2P 主链 ──────────────────
    class BothProvider:
        def complete(self, prompt, **kw):
            return ("```python\n"
                    "assert add(2, 3) == 5\n"
                    "x = add(2, 3)\nref = 5\nassert x == ref\n"
                    "```\n")

    both = M.generate_f2p(BROKEN, "add", "issue", BothProvider(),
                          runner=run_in_sandbox, surrogate=HEALTHY,
                          morphs=["standardize"])
    ck("H9 guard 进产物但不冒充 F2P（n_f2p 不变/n_guards=1）",
       both["n_f2p"] == 1 and both["n_guards"] == 1
       and both["guards"][0]["origin"] == "llm_guard"
       and both["guards"][0]["validated"] is False
       and both["origin"] == "llm_generated",
       str({k: both.get(k) for k in ("n_f2p", "n_guards", "origin")}))

    # ── I：r197 落地——slice-normalize 前置算子（r198） ──────────
    #: 离线 toy：dead slot 导致 apparent/real 索引错位，复现 609cabe slicing 形态。
    #: ⛔ 不依赖 /tmp 真实源码；判据侧零 oracle（fresh 参照物）。
    SLICE_BAG = '''\
class Bag:
    def __init__(self, items):
        self.items = list(items)
        self.dead = []
    def __len__(self):
        return len(self.items) - len(self.dead)
    def __iter__(self):
        return iter([v for v in self.items if v is not None])
    def _real(self, i):
        r = i
        for d in self.dead:
            if r >= d:
                r += 1
        return r
    def _get_real_index(self, index):
        if index < 0:
            index += len(self)
        return self._real(index)
    def pop(self, i):
        real = self._real(i)
        v = self.items[real]
        self.items[real] = None
        self.dead.append(i)
        self.dead.sort()
        return v
    def iter_slice(self, start, stop):
        if start is not None:
            start = self._get_real_index(start)
        if stop is not None:
            stop = self._get_real_index(stop)
        return list(self)[start:stop]
    def __getitem__(self, key):
        if isinstance(key, slice):
            return self.iter_slice(key.start, key.stop)
        return list(self)[self._get_real_index(key)]
'''
    SLICE_PRE = {"p0": "x = Bag(range(10))", "p1": "x.pop(2)",
                 "p2": "fresh = Bag(list(x))"}
    SLICE_PAIRS = [("s1", "list(x[1:4]) == list(fresh[1:4])"),
                   ("s2", "list(x[-3:]) == list(fresh[-3:])")]
    SLICE_FIXED = SLICE_BAG.replace(
        "        if start is not None:\n            start = self._get_real_index(start)\n",
        "        if start is not None and start < 0:\n"
        "            start = max(len(self) + start, 0)\n").replace(
        "        if stop is not None:\n            stop = self._get_real_index(stop)\n",
        "        if stop is not None and stop < 0:\n"
        "            stop = max(len(self) + stop, 0)\n")

    def _slice_score(src):
        ex = run_in_sandbox(
            src, [{"name": n, "call": c, "expect": True} for n, c in SLICE_PAIRS],
            timeout=10.0, prelude=SLICE_PRE)
        return (-1 if ex.import_error
                else sum(1 for r in ex.results if r.get("passed")))

    slice_cands = SYN.synth_candidates(SLICE_BAG, ["Bag"], max_cands=200)
    op_cands = [c for c in slice_cands
                if c[0].startswith("slice-normalize@iter_slice@")]
    ck("I1 前置算子产出 1 个 slice-normalize 候选",
       len(op_cands) == 1, str([c[0] for c in op_cands]))
    ck("I2 算子候选前置（非追加末尾）",
       bool(slice_cands) and slice_cands[0][0].startswith("slice-normalize@"),
       str([c[0] for c in slice_cands[:3]]))
    ck("I3 反证：已归一化源码产出 0 候选（算子非恒产）",
       [c for c in SYN.synth_candidates(SLICE_FIXED, ["Bag"], max_cands=200)
        if c[0].startswith("slice-normalize@")] == [],
       str([c[0] for c in SYN.synth_candidates(SLICE_FIXED, ["Bag"], max_cands=200)
            if c[0].startswith("slice-normalize@")][:3]))
    ck("I4 broken 0/2 且算子候选 2/2",
       _slice_score(SLICE_BAG) == 0 and bool(op_cands)
       and _slice_score(op_cands[0][1]) == 2,
       f"broken={_slice_score(SLICE_BAG)} "
       f"op={_slice_score(op_cands[0][1]) if op_cands else 'none'}")
    sl_tests = [{"name": n, "call": c, "expect": True,
                 "origin": "llm_guard", "kind": "guard", "prelude": SLICE_PRE}
                for n, c in SLICE_PAIRS]
    sl_res = SYN.synthesize_patch(SLICE_BAG, sl_tests, max_cands=200,
                                  max_runs=200, timeout=10.0)
    ck("I5 端到端选中前置算子候选（真修复级）",
       sl_res.new_ok == 2 and str(sl_res.desc).startswith("slice-normalize@"),
       f"new_ok={sl_res.new_ok} desc={sl_res.desc}")
    #: ⛔ 反证口径：零 oracle 判据本身可被凑数解骗过（r193/r195），
    #:    所以不能要求「撤算子后无满分候选」；正确判据与 r196/r197 同款：
    #:    撤算子后端到端选不中归一化形态的候选（先到占位才是算子的牙）。
    _orig_sc = SYN.synth_candidates

    def _without_slice(source, focus, **kw):
        return [c for c in _orig_sc(source, focus, **kw)
                if not c[0].startswith("slice-normalize@")]

    SYN.synth_candidates = _without_slice
    try:
        no_res = SYN.synthesize_patch(SLICE_BAG, sl_tests, max_cands=200,
                                      max_runs=200, timeout=10.0)
    finally:
        SYN.synth_candidates = _orig_sc
    ck("I6 反证：撤前置算子后端到端选不中归一化候选（算子有牙）",
       not (no_res.patch and "max(len(self)" in no_res.patch),
       f"desc={no_res.desc} new_ok={no_res.new_ok}")

    # ── J：r200 落地——slice-indices 前置算子（r199 外推复核后续） ──
    #: 离线 toy：手写负索引归一化 + reversed 翻转（复现 448b1db BarrelList 形态）。
    #: ⛔ 不依赖 /tmp；判据侧零 oracle（fresh 参照物 list(range(n))）。
    #: ⛔ toy 必须与真实 BarrelList 同构：iter_slice 返回 islice 迭代器、
    #:    __getitem__ 做 list() 包装；否则产品算子生成的 islice 形态在 toy 上
    #:    返回迭代器而非 list，判据恒假（r74「判无收益先证被测过」的量具坑）。
    IDX_BAG = '''\
from itertools import islice
class IdxBag:
    def __init__(self, items):
        self.items = list(items)
    def __len__(self):
        return len(self.items)
    def __iter__(self):
        return iter(self.items)
    def __reversed__(self):
        return reversed(self.items)
    def iter_slice(self, start, stop, step=None):
        iterable = self
        if start is None:
            start = 0
        if stop is None:
            stop = len(self)
        if step is not None and step < 0:
            step = -step
            start, stop = -start, -stop - 1
            iterable = reversed(self)
        if start < 0:
            start += len(self)
        if stop < 0:
            stop += len(self)
        return islice(iterable, start, stop, step)
    def __getitem__(self, key):
        if isinstance(key, slice):
            return list(self.iter_slice(key.start, key.stop, key.step))
        return self.items[key]
'''
    IDX_PRE = {"p0": "b = IdxBag(list(range(8)))",
               "p1": "ref = list(range(8))"}
    IDX_PAIRS = [("j1", "b[::-1] == ref[::-1]"),
                 ("j2", "b[5:1:-1] == ref[5:1:-1]"),
                 ("j3", "b[::-2] == ref[::-2]")]
    #: 已按标准 slice.indices 归一化的反证版本（算子不应产出）
    IDX_FIXED = IDX_BAG.replace(
        "        iterable = self\n"
        "        if start is None:\n"
        "            start = 0\n"
        "        if stop is None:\n"
        "            stop = len(self)\n"
        "        if step is not None and step < 0:\n"
        "            step = -step\n"
        "            start, stop = -start, -stop - 1\n"
        "            iterable = reversed(self)\n"
        "        if start < 0:\n"
        "            start += len(self)\n"
        "        if stop < 0:\n"
        "            stop += len(self)\n"
        "        return islice(iterable, start, stop, step)\n",
        "        length = len(self)\n"
        "        start, stop, step = slice(start, stop, step).indices(length)\n"
        "        if step < 0:\n"
        "            return islice(reversed(self), "
        "length - 1 - start, length - 1 - stop, -step)\n"
        "        return islice(self, start, stop, step)\n")

    def _idx_score(src):
        ex = run_in_sandbox(
            src, [{"name": n, "call": c, "expect": True} for n, c in IDX_PAIRS],
            timeout=10.0, prelude=IDX_PRE)
        return (-1 if ex.import_error
                else sum(1 for r in ex.results if r.get("passed")))

    idx_cands_all = SYN.synth_candidates(IDX_BAG, ["IdxBag"], max_cands=200)
    idx_cands = [c for c in idx_cands_all
                 if c[0].startswith("slice-indices@iter_slice@")]
    ck("J1 slice-indices 算子产出 1 个候选",
       len(idx_cands) == 1, str([c[0] for c in idx_cands]))
    ck("J2 与 r198 slice-normalize 严格互斥（toy 上老算子 0 候选）",
       not [c for c in idx_cands_all
            if c[0].startswith("slice-normalize@")],
       str([c[0] for c in idx_cands_all
            if c[0].startswith("slice-normalize@")][:3]))
    ck("J3 反证：已归一化源码产出 0 候选（算子非恒产）",
       [c for c in SYN.synth_candidates(IDX_FIXED, ["IdxBag"], max_cands=200)
        if c[0].startswith("slice-indices@")] == [],
       "fixed should yield 0")
    ck("J4 broken 0/3 且算子候选 3/3",
       _idx_score(IDX_BAG) == 0 and bool(idx_cands)
       and _idx_score(idx_cands[0][1]) == 3,
       f"broken={_idx_score(IDX_BAG)} "
       f"op={_idx_score(idx_cands[0][1]) if idx_cands else 'none'}")
    idx_tests = [{"name": n, "call": c, "expect": True,
                  "origin": "llm_guard", "kind": "guard", "prelude": IDX_PRE}
                 for n, c in IDX_PAIRS]
    idx_res = SYN.synthesize_patch(IDX_BAG, idx_tests, max_cands=200,
                                   max_runs=200, timeout=10.0)
    ck("J5 端到端选中 slice-indices 候选（第二个 bug 进池）",
       idx_res.new_ok == 3 and str(idx_res.desc).startswith("slice-indices@"),
       f"new_ok={idx_res.new_ok} desc={idx_res.desc}")
    _orig_sc2 = SYN.synth_candidates

    def _without_indices(source, focus, **kw):
        return [c for c in _orig_sc2(source, focus, **kw)
                if not c[0].startswith("slice-indices@")]

    SYN.synth_candidates = _without_indices
    try:
        no_idx = SYN.synthesize_patch(IDX_BAG, idx_tests, max_cands=200,
                                      max_runs=200, timeout=10.0)
    finally:
        SYN.synth_candidates = _orig_sc2
    ck("J6 反证：撤算子后端到端选不中 slice.indices 候选（算子有牙）",
       not (no_idx.patch and "slice(start, stop, step).indices" in no_idx.patch),
       f"desc={no_idx.desc} new_ok={no_idx.new_ok}")

    # ── K 组：r202 第三类负索引归一化算子（离线 toy，不依赖 /tmp） ──
    #: toy 与真实 Bits.__getitem__ 同构：外层 `if type(k) is int` + 内层
    #: `if k >= self.len: raise`（有上界、无负索引归一化）。⛔ 必须保留外层
    #: type 检查，否则上界 If 在函数体顶层，算子按「父 If.body 含上界检查」
    #: 定位会落空（r74 量具坑：先证被测过）。
    BIT_BAG = '''\
class BitBag:
    def __init__(self, bits):
        self.val = int(bits, 2)
        self.len = len(bits)
    def __len__(self):
        return self.len
    def __getitem__(self, k):
        if type(k) is int:
            if k >= self.len:
                raise IndexError(k)
            return bool((1 << (self.len - k - 1)) & self.val)
        raise TypeError(type(k))
'''
    BIT_PRE = {"p0": 'b = BitBag("1011")',
               "p1": ("def raises_index(seq, i):\n"
                      "    try:\n        seq[i]\n        return False\n"
                      "    except IndexError:\n        return True")}
    BIT_PAIRS = [("a", "b[-1] == True"), ("b", "b[-4] == True"),
                 ("c", "raises_index(b, -5)"),
                 ("d", "raises_index(b, -10)"),
                 ("e", "b[0] == True"), ("f", "b[3] == True"),
                 ("g", "b[1] == False")]
    #: 已归一化的反证版本（算子不应产出，且判据应 7/7）
    BIT_FIXED = BIT_BAG.replace(
        "        if type(k) is int:\n"
        "            if k >= self.len:\n"
        "                raise IndexError(k)\n",
        "        if type(k) is int:\n"
        "            if k < 0:\n"
        "                k += self.len\n"
        "            if k < 0 or k >= self.len:\n"
        "                raise IndexError(k)\n")

    def _bit_score(src):
        ex = run_in_sandbox(
            src, [{"name": n, "call": c, "expect": True} for n, c in BIT_PAIRS],
            timeout=10.0, prelude=BIT_PRE)
        return (-1 if ex.import_error
                else sum(1 for r in ex.results if r.get("passed")))

    bit_all = SYN.synth_candidates(BIT_BAG, ["BitBag"], max_cands=200)
    bit_cands = [c for c in bit_all
                 if c[0].startswith("index-normalize@__getitem__@")]
    ck("K1 index-normalize 算子产出 1 个候选",
       len(bit_cands) == 1, str([c[0] for c in bit_cands]))
    ck("K2 与三个已有算子严格互斥（toy 上老算子 0 候选）",
       not [c for c in bit_all
            if c[0].startswith(("bounds-guard@", "slice-normalize@",
                                "slice-indices@"))],
       str([c[0] for c in bit_all
            if c[0].startswith(("bounds-guard@", "slice-normalize@",
                                "slice-indices@"))][:3]))
    ck("K3 反证：已归一化源码产出 0 候选（算子非恒产）",
       [c for c in SYN.synth_candidates(BIT_FIXED, ["BitBag"], max_cands=200)
        if c[0].startswith("index-normalize@")] == [],
       "fixed should yield 0")
    ck("K4 broken 3/7 且算子候选 7/7",
       _bit_score(BIT_BAG) == 3 and bool(bit_cands)
       and _bit_score(bit_cands[0][1]) == 7 and _bit_score(BIT_FIXED) == 7,
       f"broken={_bit_score(BIT_BAG)} "
       f"op={_bit_score(bit_cands[0][1]) if bit_cands else 'none'} "
       f"fixed={_bit_score(BIT_FIXED)}")
    bit_tests = [{"name": n, "call": c, "expect": True,
                  "origin": "llm_guard", "kind": "guard", "prelude": BIT_PRE}
                 for n, c in BIT_PAIRS]
    bit_res = SYN.synthesize_patch(BIT_BAG, bit_tests, max_cands=200,
                                   max_runs=200, timeout=10.0)
    ck("K5 端到端选中 index-normalize 候选（第三类 bug 进池）",
       bit_res.new_ok == 7
       and str(bit_res.desc).startswith("index-normalize@"),
       f"new_ok={bit_res.new_ok} desc={bit_res.desc}")
    _orig_sc3 = SYN.synth_candidates

    def _without_index_norm(source, focus, **kw):
        return [c for c in _orig_sc3(source, focus, **kw)
                if not c[0].startswith("index-normalize@")]

    SYN.synth_candidates = _without_index_norm
    try:
        no_idxnorm = SYN.synthesize_patch(BIT_BAG, bit_tests, max_cands=200,
                                          max_runs=200, timeout=10.0)
    finally:
        SYN.synth_candidates = _orig_sc3
    ck("K6 反证：撤算子后端到端选不中归一化候选（算子有牙）",
       not (no_idxnorm.patch and "k += self.len" in no_idxnorm.patch),
       f"desc={no_idxnorm.desc} new_ok={no_idxnorm.new_ok}")

    print(f"\n结果：{'全绿' if not FAILS else 'FAIL ' + str(len(FAILS))}")
    for f in FAILS:
        print("  -", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
