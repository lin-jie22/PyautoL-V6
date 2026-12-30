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

    # r294 B3-1：10 条实测汇总句式正例 + 3 类事故反证（验证有效性闸不得被放宽）
    real_summaries = [
        "❌ FAILS=F1 caliber 14 项磁盘 hash 全对拍\n",
        "❌ 有失败  共 45 项，FAILS=['B10 x']\n",
        "❌ 有失败 A–E 162 项 + F 组 6 项\n",
        "❌ 未通过 ['F1 caliber 24 键同源实算逐键对拍']\n",
        "结果：FAIL 7\n  - A4 反证 nonliteral_arg 必须拒收: 却解析成功\n",
    ]
    ck("X1f r294 实测 5 类汇总句式全部识别且有失败名",
       all(W.parse_contract_output(s)["has_fail_summary"]
           and W.parse_contract_output(s)["n_fail"] >= 1 for s in real_summaries))
    bad_summaries = [
        "  FAIL A1 只有逐条没有汇总\n",
        "❌ FAILS=\n",
        "❌ 有失败  共 0 项，FAILS=[]\n",
        "❌ 未通过 []\n",
        "结果：FAIL 0\n",
    ]
    ck("X1g r294 事故输入（无汇总/空列表/零失败）不误判为有效汇总",
       not any(W.parse_contract_output(s)["has_fail_summary"] for s in bad_summaries))
    res_fail = W.parse_contract_output("结果：FAIL 2\n  - A4 反证 x\n  - G5 反证 y\n")
    ck("X1h 「结果：FAIL N」汇总段失败名逐条提取",
       res_fail["n_fail"] == 2 and "A4" in res_fail["fail_names"][0])
    x1i = W.parse_contract_output("  FAIL G1 服务起来了\n❌ 1 项失败：\n   ✗ G1 服务起来了\n")
    ck("X1i 「❌ N 项失败：」汇总行不被误当成第 N+1 条失败断言",
       x1i["has_fail_summary"] and x1i["n_fail"] == 1 and x1i["fail_names"] == ["G1 服务起来了"])
    ck("X1j 「❌ 0 项失败：」空汇总不算有效失败汇总",
       not W.parse_contract_output("❌ 0 项失败：\n")["has_fail_summary"])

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
    ck("X6c r294 W126 替代哨兵排除同源 contract_check_test.py 且保留两份",
       W.sentinels_for("contract_static_hygiene_test.py", "W126")
       == ("contract_assert_wiring_test.py", "contract_caliber_test.py"))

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

    # X9/X10 严口径重放四类分账（r294 B3 救回后：114 精确锚 / 0 未验证 / 33 不可撤回）
    ck("X9 r294 UNVERIFIED_REPLAY 清零且与 NON_WITHDRAWABLE 无交集",
       set(UNVERIFIED_REPLAY).issubset({c[0] for c in CASES})
       and not (set(UNVERIFIED_REPLAY) & set(NON_WITHDRAWABLE))
       and len(UNVERIFIED_REPLAY) == 0)
    active = W.active_cases()
    ck("X10 r294 实时重放 114 条严口径通过锚、r266 三锚仍在册",
       len(active) == 114
       and {"W001", "W045", "W142"}.issubset({c[0] for c in active})
       and st.get("n_replay") == 114 and st.get("n_unverified_replay") == 0)

    print(f"\n{'✅ 全部通过' if not FAILS else f'❌ {len(FAILS)} 项未通过：'}")
    for f in FAILS:
        print(f"   - {f}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
