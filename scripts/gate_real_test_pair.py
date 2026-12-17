#!/usr/bin/env python3
"""r246（用户拍板「破铁律上真跑闸」，阈值方案 A）：CI 真跑层的**独立真值闸**。

⛔ 为什么单独存在：`verify_real_test_pair.py` 的 `main()` 恒 `return 0`
（r242 脚本层取证工具，退出码不参与判据）。直接把它接进 CI = **恒绿假闸**
——即使三仓全 `collect_error`、f2p=0 也绿（skill：判据自杀 / 暴露当使用，
r245 smoke `runner_resolvable` 只查 `command -v` 的陷阱同族）。

⛔ 职责单一：本脚本**不跑 pytest、不改 verdict、不 import 产品判据**；只读
`verify_real_test_pair.py --out` 落盘的 verdict JSON，按下面的口径决定退出码。
判据打在「真跑完了的计数」（`n_f2p` / `n_error` / `n_candidates`），不打在
「脚本启动了 / runner 解析到了 / 文件写成功了」。

判据（方案 A，逐仓）：
  1. origin == "real_test_pair"（硬编码权威口径，不可被升 real_auto_fix）
  2. mode != "smoke" 且 n_candidates > 0（真跑了候选，不是 smoke）
  3. n_f2p >= F2P_MIN（每仓至少 1 个 bug FAIL + fix PASS）
  4. n_error <= ERR_MAX（每仓 collect_error 受控，防缺依赖蒙混）
  5. 三仓 verdict 必须齐全（防只喂一仓就绿）

⛔ 归属隔离：本闸判的是「真仓人类 commit 的测试对 f2p 有效 + CI 工具链真可用」，
**不是**「V6 自动修好了 bug」。生产端到端真修复仍 0（r220/r243 定案不变）。
不接 evolve 默认链、不改 synthesize、不放宽 spec_extract 形态门。

用法：
    python3 scripts/gate_real_test_pair.py --verdicts /tmp/realpair_*.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

#: ⛔ 方案 A 阈值（r246 §3 唯一决策点，用户拍板 A）：
#:    闸定位是「工具链真可用 + 真测试原料仍有效」，不是「V6 修好了 bug」。
#:    实测 collect_error 全发生时 n_f2p=0 < 1 ⇒ 闸仍能转红（有牙）。
EXPECTED_ORIGIN = "real_test_pair"
F2P_MIN = 1
ERR_MAX = 2
REQUIRED_REPOS = ("boltons", "attrs", "more-itertools")


def _load_verdict(path: Path) -> Tuple[Dict[str, Any], str]:
    """读 verdict JSON；读不到/格式坏 ⇒ 返回空 dict + 原因（fail-closed）。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:                                     # noqa: BLE001
        return {}, f"verdict_unreadable:{type(exc).__name__}"
    if not isinstance(data, dict):
        return {}, "verdict_not_object"
    return data, ""


def _repo_of(path: Path, data: Dict[str, Any]) -> str:
    """verdict 自带 repo 字段优先；否则从文件名 /tmp/realpair_<repo>.json 兜底。"""
    repo = str(data.get("repo", ""))
    if repo:
        return Path(repo).name
    name = path.stem
    return name[len("realpair_"):] if name.startswith("realpair_") else name


def judge_one(path: Path, data: Dict[str, Any]) -> Tuple[bool, List[str], str]:
    """逐仓判据；返回 (ok, 红项列表, 仓库名)。不改 verdict、不跑测试。"""
    repo = _repo_of(path, data)
    fails: List[str] = []
    if not data:
        return False, [f"{repo}: verdict 文件不可读"], repo

    origin = data.get("origin")
    if origin != EXPECTED_ORIGIN:
        fails.append(f"{repo}: origin={origin!r} 非权威 {EXPECTED_ORIGIN!r}（来源不可升）")

    mode = data.get("mode")
    if mode == "smoke":
        fails.append(f"{repo}: mode=smoke 只证工具链，不算真跑")

    nc = data.get("n_candidates")
    if not isinstance(nc, int) or isinstance(nc, bool) or nc <= 0:
        fails.append(f"{repo}: n_candidates={nc!r} 缺真跑候选（不是 smoke）")

    f2p = data.get("n_f2p")
    if not isinstance(f2p, int) or isinstance(f2p, bool) or f2p < F2P_MIN:
        fails.append(f"{repo}: n_f2p={f2p!r} < F2P_MIN={F2P_MIN}（真跑层未取到 f2p）")

    err = data.get("n_error")
    if not isinstance(err, int) or isinstance(err, bool) or err > ERR_MAX:
        fails.append(f"{repo}: n_error={err!r} > ERR_MAX={ERR_MAX}（收集错误失控）")

    return not fails, fails, repo


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verdicts", nargs="+", required=True,
                    help="三仓 verdict JSON 路径（shell glob 展开）")
    args = ap.parse_args(argv)

    verdicts: Dict[str, Tuple[Dict[str, Any], str]] = {}
    read_fails: List[str] = []
    for raw in args.verdicts:
        p = Path(raw)
        data, why = _load_verdict(p)
        if why:
            read_fails.append(f"{p.name}: {why}")
            continue
        verdicts[_repo_of(p, data)] = (data, str(p))

    all_fails: List[str] = list(read_fails)
    for repo in REQUIRED_REPOS:
        if repo not in verdicts:
            all_fails.append(f"{repo}: verdict 缺失（三仓必须齐全，防只喂一仓就绿）")

    rows: List[Tuple[str, int, int, int]] = []
    for repo, (data, _path) in sorted(verdicts.items()):
        ok, fails, _ = judge_one(Path(_path), data)
        all_fails.extend(fails)
        # 打印真实读数（判据真触发的证据，不是「脚本启动」字样）
        rows.append((repo, data.get("n_candidates", -1),
                     data.get("n_f2p", -1), data.get("n_error", -1)))

    print("=" * 66)
    print(f"真跑闸（方案 A）：F2P_MIN={F2P_MIN} ERR_MAX={ERR_MAX} "
          f"origin={EXPECTED_ORIGIN}")
    print("  repo              n_candidates  n_f2p  n_error")
    for repo, nc, f2p, err in rows:
        print(f"  {repo:<17} {str(nc):>11}  {str(f2p):>5}  {str(err):>7}")
    if all_fails:
        for f in all_fails:
            print("  ❌ " + f)
        print(f"GATE FAILED: {len(all_fails)} 项")
        print("=" * 66)
        return 1
    print("GATE PASS: 三仓真跑层可用；origin=real_test_pair，不报生产端到端收益")
    print("=" * 66)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
