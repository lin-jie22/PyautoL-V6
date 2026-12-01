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

    print(f"\n结果：{'全绿' if not FAILS else 'FAIL ' + str(len(FAILS))}")
    for f in FAILS:
        print("  -", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
