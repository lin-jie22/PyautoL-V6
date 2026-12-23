#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""契约：撤回态驱动器 X1–X8 反证组 + 147 份锚点静态唯一性（r267）。

只测纯函数反证与静态锚点，不真调 worktree / 全量，CI 零依赖可跑。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import withdraw_check as W  # noqa: E402
from withdraw_cases import CASES, NON_WITHDRAWABLE, UNVERIFIED_REPLAY  # noqa: E402

FAILS: list[str] = []


def ck(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'PASS' if cond else 'FAIL'} {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)
    return bool(cond)


def _red_out(fail_names, *, tb=0, ok_line=False, has_summary=True, n_pass=10):
    return {"tracebacks": tb, "ok_line": ok_line,
            "has_fail_summary": has_summary, "n_fail": len(fail_names),
            "n_pass": n_pass, "fail_names": list(fail_names)}


def main() -> int:
    print("X 组：撤回态驱动器反证（证明判据不是死代码）")

    # X1 两套输出风格：✅/❌ + 汇总段 不得报 fail=0
    emoji_txt = "\n".join([
        "  ❌ B2 check 缺 evidence ⇒ 判定无效 — got False",
        "  ✅ A1 退出码 0",
        "❌ 1 项未通过：",
        "   - B2 check 缺 evidence ⇒ 判定无效",
    ])
    o1 = W.parse_contract_output(emoji_txt)
    ck("X1 ✅/❌ 风格正确识别失败名（不报 fail=0）",
       o1["n_fail"] == 1 and "B2" in o1["fail_names"][0] and o1["n_pass"] == 1,
       str(o1["fail_names"]))
    plain_txt = "  FAIL C1 self_report\n  PASS A1\n❌ 1 项未通过：\n   - C1 self_report\n"
    o1b = W.parse_contract_output(plain_txt)
    ck("X1b PASS/FAIL 风格同一口径", o1b["n_fail"] == 1 and "C1" in o1b["fail_names"][0])
    alt_txt = "  ❌ D1 空壳\n❌ 共 1 条失败：\n"
    o1c = W.parse_contract_output(alt_txt)
    ck("X1c 「共 N 条失败」汇总行识别", o1c["has_fail_summary"] and o1c["n_fail"] >= 1)
    alt2 = "22/24 passed\nFAILED: ['A1']\n"
    o1d = W.parse_contract_output(alt2)
    ck("X1d 「N/M passed + FAILED:」汇总行识别", o1d["has_fail_summary"])
    alt3 = "结果：1 FAILED -> ['E4']\n"
    o1e = W.parse_contract_output(alt3)
    ck("X1e 「N FAILED ->」与「pass=N fail=N」汇总行识别",
       o1e["has_fail_summary"] and W.parse_contract_output("pass=3  fail=1  skip=0\n")["has_fail_summary"])

    # X2 锚点唯一性：0 次 / 2 次都拒
    ck("X2 锚点命中 0 次拒写盘",
       not W.check_anchor_unique("if x:\n    pass\n", "\n    if hit:\n"))
    ck("X2b 锚点命中 2 次拒写盘（行首锚定防子串）",
       not W.check_anchor_unique("\n    if hit:\n        pass\n    if hit:\n        pass\n", "\n    if hit:\n"))
    ck("X2c 锚点恰好 1 次放行",
       W.check_anchor_unique("\n    if hit:\n        pass\n", "\n    if hit:\n"))

    # X3 崩溃冒充判红
    crash = _red_out(["A3"], tb=1, has_summary=False)
    ck("X3 Traceback 判崩溃冒充判红",
       W.judge_precise_red(crash, ["A3"], [])[1] == "崩溃冒充判红")
    ck("X3b 汇总行消失判验证无效",
       W.judge_precise_red(_red_out(["A3"], has_summary=False), ["A3"], [])[1] == "汇总行缺失（验证无效）")

    # X4 未精确转红
    ck("X4 全绿不算精确转红",
       "未精确转红" in W.judge_precise_red(_red_out([], n_pass=20), ["A3"], [])[1])
    ck("X4b 失败名不含预期关键词不算精确转红",
       "预期断言名未命中" in W.judge_precise_red(_red_out(["B1"]), ["A3"], [])[1])

    # X5 额外失败不在 coupled 白名单
    extra = _red_out(["A3", "Z9 跨组"])
    ck("X5 额外失败不在 coupled ⇒ 跨组误伤",
       W.judge_precise_red(extra, ["A3"], [])[1].startswith("跨组误伤"))
    ck("X5b coupled 白名单放行同因连带",
       W.judge_precise_red(extra, ["A3"], ["Z9"])[0])

    # X6 哨兵排除目标自身（目标=哨兵时不自相矛盾）
    ck("X6 contract_check_test 目标排除自身哨兵",
       W.sentinels_for("contract_check_test.py") == ("contract_assert_wiring_test.py",))
    ck("X6b 普通目标两份哨兵都在",
       len(W.sentinels_for("contract_agent_test.py")) == 2)

    # X7 备份过期拒绝覆盖
    ck("X7 当前内容 != mutated sha ⇒ 拒绝覆盖",
       not W.restore_allowed("aaa111", "bbb222"))
    ck("X7b 内容 == mutated sha ⇒ 允许还原",
       W.restore_allowed("bbb222", "bbb222"))

    # X8 干净样本（r266 已校准的三条锚，证明 X1–X7 不是恒红）
    by_tag = {c[0]: c for c in CASES}
    clean_ok = True
    for tag in ("W001", "W045", "W142"):
        c = by_tag.get(tag)
        if c is None:
            clean_ok = False
            continue
        src = (ROOT / c[1]).read_text(encoding="utf-8")
        clean_ok = clean_ok and W.check_anchor_unique(src, c[2]) and ("if False:" in c[3])
    ck("X8 r266 三条已校准干净锚在册且唯一", clean_ok)

    # 全量静态结构
    st = W.verify_static(ROOT)
    ck("S1 147 份分账对称且全部锚点唯一、目标契约存在",
       st["ok"] and len(CASES) + len(NON_WITHDRAWABLE) == 147,
       f"cases={len(CASES)} non={len(NON_WITHDRAWABLE)} bad={st['bad'][:3]}")

    # X9/X10 严口径重放四类分账（99 精确锚 / 15 D7 拒绝 / 33 不可撤回）
    ck("X9 UNVERIFIED_REPLAY 15 条全部来自 CASES 且与 NON_WITHDRAWABLE 无交集",
       set(UNVERIFIED_REPLAY).issubset({c[0] for c in CASES})
       and not (set(UNVERIFIED_REPLAY) & set(NON_WITHDRAWABLE))
       and len(UNVERIFIED_REPLAY) == 15)
    active = W.active_cases()
    ck("X10 实时重放仅 99 条严口径通过锚、r266 三锚仍在册",
       len(active) == 99
       and {"W001", "W045", "W142"}.issubset({c[0] for c in active})
       and st.get("n_replay") == 99 and st.get("n_unverified_replay") == 15)

    print(f"\n{'✅ 全部通过' if not FAILS else f'❌ {len(FAILS)} 项未通过：'}")
    for f in FAILS:
        print(f"   - {f}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
