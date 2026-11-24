"""契约（r148）：合成源端到端闭环——多步判据能驱动 synth 真修好 bug。

⛔ `_check.py` 命名绕开 discover（不进全量判据面、零钉死），手动单跑。
补的是 r133「三处成链」第 3 处（定位 + 候选层），r175 曾 cancel
「只修 locate_focus 收益 0」——本契约实测证明：定位 + 候选**两处**同时补，
合成 once bug 才能端到端从 base_ok=1 修到 new_ok=2。

反证组（契约⑥）：
  · B4 撤 prelude ⇒ 基线跑不起来（setup 没执行，幽灵判据被抓）
  · B5 篡改 expect ⇒ 判据有牙（健康源也转红）
  · C3 健康源 ⇒ 零候选零修复（判据失败才触发定位，非恒真）
  · D 组老判据/普通函数候选数零漂移（只加候选不动老三类）

⛔ 诚实边界：生产 14 env / 159 判据全单步、真实 repo producer guessable=0
   ⇒ 本契约是**合成源**闭环证明，不报「生产端到端自动修复」收益。

跑法（离线，秒级）：
    python tests/e2e_fix_check.py [--json]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import aether.synthesize as S  # noqa: E402
from aether.environment import run_in_sandbox  # noqa: E402

HEALTHY = "def once(n: int):\n    yield n\n"
BUGGY = "def once(n: int):\n    while True:\n        yield n\n"
PL = {"g": "__g = once(2)"}
T0 = {"name": "s0", "call": "next(__g)", "expect": 2, "prelude": PL}
T1 = {"name": "s1", "call": "next(__g)", "raises": "StopIteration", "prelude": PL}
TESTS = [T0, T1]
PLAIN = "def f(x):\n    if x > 0:\n        return x + 1\n    return x\n"

CHECKS = []


def ck(name, cond, detail=""):
    CHECKS.append((name, bool(cond), detail))
    print(f"  {'PASS' if cond else 'FAIL'} {name} {detail if not cond else ''}")


def main():
    print("A 组：r175 自证伪——只修定位收益仍 0（两断点都需补）")
    bad = ["s1"]
    texts = [f"{t['name']} {t['call']} "
             f"{' '.join(str(v) for v in (t.get('prelude') or {}).values())}"
             for t in TESTS if t["name"] in bad]
    focus = S.locate_focus(BUGGY, texts)
    ck("A1 prelude 别名解析：__g→once", focus == ["once"], str(focus))
    # 反过来：不拼 prelude ⇒ 定位失败（证明这一步有牙）
    texts_no_pl = [f"{t['name']} {t['call']}" for t in TESTS if t["name"] in bad]
    ck("A2 反证：撤 prelude 文本则定位失败",
       S.locate_focus(BUGGY, texts_no_pl) == [],
       str(S.locate_focus(BUGGY, texts_no_pl)))
    # 就算 forced focus=once，老候选层对生成器仍 0（r175 结论在新场景仍成立）
    cands_once = S.synth_candidates(
        "def once(n: int):\n    while True:\n        yield n", ["once"])
    ck("A3 r175 成立：旧候选层对生成器 0（新算子是必要补充）",
       len([c for c in cands_once if not c[0].startswith("gen-unroll")]) == 0,
       f"old-descs={[c[0] for c in cands_once if not c[0].startswith('gen-unroll')]}")

    print("B 组：判据鉴别力 + 反证")
    hv = run_in_sandbox(HEALTHY, TESTS, prelude=PL)
    bv = run_in_sandbox(BUGGY, TESTS, prelude=PL)
    ck("B1 健康源 2/2 全绿",
       all(x["passed"] for x in hv.results),
       str([(x["passed"], x["why"]) for x in hv.results]))
    ck("B2 bug 源末步 mismatch（F2P）",
       bv.results[0]["passed"] and not bv.results[1]["passed"]
       and bv.results[1]["why"] == "mismatch",
       str([(x["passed"], x["why"]) for x in bv.results]))
    # 反证：撤 prelude ⇒ next(__g) NameError ⇒ 两条判据 why=raise、ok=0。
    # ⛔ runner 把 raise 记成普通判据失败（非 import_error）⇒ blew=False；
    #    真实表现是「判据全红」而非 blown，断言必须贴实测形状（契约⑤）。
    no_pl_tests = [{k: v for k, v in t.items() if k != "prelude"} for t in TESTS]
    b_no_pl = S.score_source(BUGGY, no_pl_tests)
    v_no_pl = run_in_sandbox(BUGGY, no_pl_tests)
    ck("B3 反证：撤 prelude ⇒ 判据全红(why=raise)",
       b_no_pl[0] == 0 and all(x["why"] == "raise" for x in v_no_pl.results),
       f"score={b_no_pl} why={[x.get('why') for x in v_no_pl.results]}")
    # 反证：篡改 expect ⇒ 健康源也转红（判据有牙，非恒真）
    tampered = [dict(T0, expect=999), dict(T1)]
    tv = run_in_sandbox(HEALTHY, tampered, prelude=PL)
    ck("B4 反证：篡改 expect ⇒ 健康源转红",
       not tv.results[0]["passed"], str([(x["passed"], x["why"]) for x in tv.results]))

    print("C 组：端到端 synthesize_patch（产品链，非探针）")
    r = S.synthesize_patch(BUGGY, TESTS, timeout=8.0)
    ck("C1 找到补丁且读数成立",
       r.found and r.base_ok == 1 and r.new_ok == 2 and r.n_tests == 2,
       f"found={r.found} {r.base_ok}→{r.new_ok}/{r.n_tests}")
    ck("C2 定位+候选全程有牙",
       r.focus == ("once",) and r.n_cands == 1 and r.n_ran == 1 and r.n_blew == 0,
       f"focus={r.focus} cands={r.n_cands} ran={r.n_ran} blew={r.n_blew}")
    ck("C3 补丁 = 有限生成器（展开循环体保留 yield）",
       r.patch == "def once(n: int):\n    yield n", repr(r.patch))
    # 补丁真跑：执行后 next 两次应 STOP
    ck("C4 补丁执行验证（终止且仍是生成器）",
       _patch_ok(r.patch))
    # 健康源零改动：无失败判据 ⇒ 停机不搜
    r2 = S.synthesize_patch(HEALTHY, TESTS, timeout=8.0)
    ck("C5 健康源零修复（判据失败才触发，非恒真）",
       not r2.found and r2.base_ok == 2 and r2.n_cands == 0,
       f"found={r2.found} base={r2.base_ok} cands={r2.n_cands}")

    print("D 组：零漂移（老判据/普通函数候选数不变）")
    # 普通函数老三类候选数：与改动前实测一致（8）
    cands_plain = S.synth_candidates(PLAIN, ["f"])
    ck("D1 普通函数老候选数不变（8）", len(cands_plain) == 8,
       f"n={len(cands_plain)}")
    ck("D2 普通函数无 gen-unroll 候选",
       not any(c[0].startswith("gen-unroll") for c in cands_plain),
       str([c[0] for c in cands_plain]))
    # 健康生成器零新候选
    cands_h = S.synth_candidates(HEALTHY, ["once"])
    ck("D3 健康生成器零候选（无限 yield 判据精确）", len(cands_h) == 0,
       str([c[0] for c in cands_h]))
    # 老判据（无 prelude）texts 逐字不变：走 locator 行为
    old = [{"name": "t1", "call": "f(10)", "expect": 20}]
    texts_old = [f"{t.get('name','')} {t.get('call','')} "
                 f"{' '.join(str(v) for v in (t.get('prelude') or {}).values())}"
                 for t in old]
    ck("D4 老判据定位射程不变",
       S.locate_focus(PLAIN, texts_old) == ["f"], str(S.locate_focus(PLAIN, texts_old)))
    ck("D5 synthesize 签名守 A2/A3/A4（无 base/env）",
       not any(k in S.synthesize_patch.__code__.co_varnames
               for k in ("base", "base_src", "env")))

    print("=" * 74)
    fails = [n for n, ok_, _ in CHECKS if not ok_]
    if fails:
        print(f"❌ {len(fails)} 项未通过：{fails}")
    else:
        print(f"✅ 全部通过 共 {len(CHECKS)} 项，FAILS=[]")
    return 1 if fails else 0


def _patch_ok(patch):
    ns = {}
    try:
        exec(patch, ns)
        g = ns["once"](2)
        if next(g) != 2:
            return False
        try:
            next(g)
            return False
        except StopIteration:
            return True
    except Exception:
        return False


if __name__ == "__main__":
    rc = main()
    if "--json" in sys.argv:
        print("JSON:" + json.dumps(
            {"n": len(CHECKS), "pass": sum(1 for _, p, _ in CHECKS if p),
             "fails": [n for n, p, _ in CHECKS if not p]}, ensure_ascii=False))
    raise SystemExit(rc)
