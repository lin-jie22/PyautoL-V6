#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""契约：r270 可复跑一致性判据反证组（原生 ck 协议，CI 零依赖、秒级）。

只测纯函数、冻结样本、authority fail-closed 与 AST 只读性；不真跑 worktree 或全量。
真跑入口为 scripts/probe_consistency.py --run，与本契约分账（规则240）。
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import probe_consistency as P  # noqa: E402
import withdraw_check as W  # noqa: E402

FAILS: list[str] = []


def ck(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'PASS' if cond else 'FAIL'} {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)
    return bool(cond)


def _rows(*pairs):
    return [{"tag": t, "fast_green": f, "full_green": g} for t, f, g in pairs]


def _main():
    print("P 组：r270 可复跑一致性判据反证（证明判据不是死代码）")

    # P1 冻结样本静态校验：确定性分层、全在 114 精确锚全集、目标互异、无 UNVERIFIED_REPLAY
    st = P.verify_frozen_sample(ROOT)
    ck("P1 冻结 20 条 == 确定性分层复算且全在 114 精确锚全集内",
       st["ok"] and st["n_samples"] == 20 and st["n_targets"] == 20,
       str(st["bad"][:3]))

    # P2 judge_pair 四象限
    ck("P2 四象限判定精确区分假阴性/假阳性",
       P.judge_pair(False, False) == "consistent_red"
       and P.judge_pair(True, True) == "consistent_green"
       and P.judge_pair(True, False) == "false_negative"
       and P.judge_pair(False, True) == "false_positive")

    # P3 零假阴性反证：20 条中注入 1 例「快检绿 ∧ 全量红」必须判红并点名
    fn_rows = [{"tag": t, "fast_green": False, "full_green": False,
                "clean_fast_green": True} for t in P.FROZEN_SAMPLE_TAGS]
    fn_rows[3]["fast_green"] = True
    agg_fn = P.aggregate(fn_rows)
    ck("P3 单例假阴性即证伪且点名",
       (not agg_fn["ok"]) and agg_fn["n_false_negative"] == 1
       and agg_fn["violations"] == [fn_rows[3]["tag"]])

    # P4 零假阳性反证：洁净态「快检红 ∧ 全量绿」必须判红
    fp_rows = [{"tag": t, "fast_green": False, "full_green": False,
                "clean_fast_green": True} for t in P.FROZEN_SAMPLE_TAGS]
    fp_rows[7]["clean_fast_green"] = False
    agg_fp = P.aggregate(fp_rows)
    ck("P4 洁净态单例假阳性即证伪",
       (not agg_fp["ok"]) and (not agg_fp["clean_fast_green"]))

    # P5 样本不完整 / tag 篡改 fail-closed
    short = [{"tag": t, "fast_green": False, "full_green": False}
             for t in P.FROZEN_SAMPLE_TAGS[:-1]]
    dup = [{"tag": t, "fast_green": False, "full_green": False}
           for t in P.FROZEN_SAMPLE_TAGS[:-1]] + [
        {"tag": P.FROZEN_SAMPLE_TAGS[0], "fast_green": False, "full_green": False}]
    ck("P5 样本缺 1 条或重复 tag 一律 fail-closed",
       not P.aggregate(short)["complete"] and not P.aggregate(short)["ok"]
       and not P.aggregate(dup)["complete"] and not P.aggregate(dup)["ok"])

    # P6/P7/P8 L3 非平凡性反证组
    p1_rows = [{"tag": t, "fast_green": True, "full_green": False} for t in P.FROZEN_SAMPLE_TAGS]
    p2_rows = [{"tag": t, "fast_green": True, "full_green": False} for t in P.RANDOM_CONTROL_TAGS]
    l3 = P.evaluate_controls(p1_rows, p2_rows, {"fast_green": True, "full_green": True})
    ck("P6 恒真快检对照组必败", l3["ok"] and l3["p1_constant_green_must_fail"])
    ck("P7 随机 10/114 锚对照必败且与冻结样本零重叠",
       l3["p2_random_subset_must_fail"] and l3["p2_n_false_negative"] == 10
       and not (set(P.FROZEN_SAMPLE_TAGS) & set(P.RANDOM_CONTROL_TAGS)))
    l3_bad = P.evaluate_controls(p1_rows, [], {"fast_green": False, "full_green": True})
    ck("P8 安慰剂臂假阳性或 P2 无假阴性时反证组判红",
       not l3_bad["ok"] and not l3_bad["p2_random_subset_must_fail"]
       and not l3_bad["p3_placebo_consistent_green"])

    # P9 authority 只读 fail-closed（缺文件 / 坏 JSON / 非全绿 / 缺 head / HEAD 不匹配）
    with tempfile.TemporaryDirectory(prefix="v6_probe_auth_") as td:
        d = Path(td)
        missing = P.load_authority(d / "no.json", "abc")
        bad_json = d / "bad.json"
        bad_json.write_text("{not json", encoding="utf-8")
        not_green = d / "red.json"
        not_green.write_text(json.dumps({"ok": False, "counts": {"fail": 1}, "head": "abc"}), encoding="utf-8")
        no_head = d / "nohead.json"
        no_head.write_text(json.dumps({"ok": True, "counts": {"pass": 151, "fail": 0}}), encoding="utf-8")
        ok_file = d / "ok.json"
        ok_file.write_text(json.dumps({"ok": True, "counts": {"pass": 151, "fail": 0}, "head": "abc"}), encoding="utf-8")
        ck("P9 authority 六类异常全部 fail-closed、合法读数放行",
           (not missing["ok"]) and (not P.load_authority(bad_json, "abc")["ok"])
           and (not P.load_authority(not_green, "abc")["ok"])
           and (not P.load_authority(no_head, "abc")["ok"])
           and (not P.load_authority(ok_file, "def")["ok"])
           and P.load_authority(ok_file, "abc")["ok"])

    # P10 AST 只读性 + 4 份钉死 81dd4c40 契约不得列哨兵
    pinned = ("contract_candidate_patch_test.py", "contract_candidate_patch_verify_test.py",
              "contract_gate_real_test_pair_test.py", "contract_real_test_pair_test.py")
    ck("P10 AST 无写判据目标且钉死契约不在哨兵表",
       P.readonly_ast_violations() == []
       and not (set(pinned) & set(W.SENTINELS)))

    # P11 撤回只换 if 条件、保留 body 与缩进
    by_tag = {c[0]: c for c in P.REFERENCE_CASES}
    bad_withdraw = []
    for t in P.FROZEN_SAMPLE_TAGS:
        _tag, _rel, old, new, _target, _kw, _cp = by_tag[t]
        ol, nl = old.splitlines(), new.splitlines()
        if len(ol) != len(nl):
            bad_withdraw.append(t + ":lines")
            continue
        for a, b in zip(ol, nl):
            if not a.strip() and not b.strip():
                continue
            if not (a.lstrip().startswith("if ") and b.strip() in ("if False:", "if True:")
                    and len(a) - len(a.lstrip()) == len(b) - len(b.lstrip())):
                bad_withdraw.append(t + ":cond")
    ck("P11 冻结 20 条撤回只换 if 条件、body 与缩进不变", not bad_withdraw,
       ",".join(bad_withdraw[:3]))

    # P12 安慰剂臂不得落字节级钉死文件（4 份契约钉死 aether/agent.py 81dd4c40）
    ck("P12 安慰剂臂排除钉死 agent.py 且注释无家目录路径",
       P.PLACEBO_REL != P.AGENT_REL
       and (ROOT / P.PLACEBO_REL).is_file()
       and "/Users/" not in P.PLACEBO_COMMENT
       and P.PLACEBO_COMMENT.lstrip().startswith("#"))

    # P13 --run 缺 --authority 时 rc=2 fail-closed（秒级，不真跑）
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "probe_consistency.py"),
                           "--run"], capture_output=True, text=True)
    ck("P13 --run 缺权威读数 rc=2 fail-closed", proc.returncode == 2)

    # P14 安慰剂臂字节真还原且 restored 读数不得假报 False（with_full=False，秒级）
    with tempfile.TemporaryDirectory(prefix="v6_probe_placebo_") as td:
        wt = Path(td)
        target = wt / P.PLACEBO_REL
        target.parent.mkdir(parents=True, exist_ok=True)
        sentinel = b"# placebo target\n"
        target.write_bytes(sentinel)
        res = P.probe_placebo(wt, [], with_full=False)
        ck("P14 安慰剂臂还原后字节一致且 restored=True（非假报警）",
           res.get("restored") is True and target.read_bytes() == sentinel,
           str(res.get("restored")))

    print(f"\n{'✅ 全部通过' if not FAILS else f'❌ {len(FAILS)} 项未通过：'}")
    for f in FAILS:
        print(f"   - {f}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(_main())
