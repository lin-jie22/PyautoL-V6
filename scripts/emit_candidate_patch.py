#!/usr/bin/env python3
"""r230：把 synthesize_patch 搜到的候选补丁本体**单独落盘成 .patch 文件**。

⛔ 定位（用户拍板「先出默认输出候选补丁 / 补丁单独落盘文件」）：
  - 这是**脚本层工具**，不是 evolve 默认链的自动修复。它把「合成层搜到的候选
    补丁」导出成可 diff / 可审计 / 可人工应用的独立文件——补上 r213/R3 记录的
    「补丁只进 trajectory 记账字符串、零落盘出口」这一环。
  - ⛔ 不碰 `aether/agent.py`（consumption_chain_check C3 字节 hash 硬钉 81dd4c40）、
    不碰 `aether/synthesize.py`（签名被 contract_synthesize_test inspect 钉死）。
    复用现成的 `synthesize_patch` / `probe_synth_layer.probe`，零产品/判据改动。
  - ⛔ 默认模式用内置 TOY setup（selftest 已证稳定 found），保证「默认输出」有
    真实产物；`--task` / `--tasks-root` 处理真实格式的 bug 目录。
  - ⛔ 落盘的是**候选补丁**（合成层按发展集判据搜出的最优解），不是「已验证的
    真实 bug 修复」：它必然发展集更绿、held-out 未裁决（agent.py:505 口径）。
    生产端到端真修复计数不因本工具改变（仍 0，r220）。

用法：
    python3 scripts/emit_candidate_patch.py                    # 默认 toy → data/candidate_patches/
    python3 scripts/emit_candidate_patch.py --out-dir /tmp/patches
    python3 scripts/emit_candidate_patch.py --task <dir-with-broken_source.py+tests.json>
    python3 scripts/emit_candidate_patch.py --tasks-root <dir> --limit 3
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.probe_synth_layer import (  # noqa: E402
    TOY_BUGGY, TOY_TESTS, probe,
)
from aether.synthesize import synthesize_patch  # noqa: E402


DEFAULT_OUT_DIR = "data/candidate_patches"


def _atomic_write_text(path: Path, text: str) -> None:
    """tmp+replace 原子写（同 defect_discovery.py:288-292 范式）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _safe_name(raw: str) -> str:
    """文件名安全化：只留 [A-Za-z0-9._-]，防路径穿越。"""
    out = "".join(c if (c.isalnum() or c in "._-") else "_" for c in raw)
    return out.strip("._")[:80] or "candidate"


def _emit_one(name: str, patch: str, meta: Dict[str, Any],
              out_dir: Path) -> Path:
    """把一个补丁本体原子落盘成 <out_dir>/<name>.patch，并回报路径。"""
    patch_path = out_dir / (_safe_name(name) + ".patch")
    _atomic_write_text(patch_path, patch)
    return patch_path


def emit_toy(out_dir: Path, max_cands: int) -> List[Dict[str, Any]]:
    """默认模式：内置 TOY setup（稳定 found），落盘一份候选补丁。"""
    r = synthesize_patch(TOY_BUGGY, TOY_TESTS, max_cands=max_cands)
    rec: Dict[str, Any] = {
        "source": "toy", "found": r.found, "desc": r.desc,
        "gain": r.gain, "n_cands": r.n_cands, "n_ran": r.n_ran,
        "patch_path": None,
    }
    if r.found and r.patch:
        p = _emit_one("toy_synth", r.patch, rec, out_dir)
        rec["patch_path"] = str(p)
        rec["patch_bytes"] = len(r.patch.encode("utf-8"))
    return [rec]


def emit_tasks(tasks: List[Path], out_dir: Path,
               max_cands: int) -> List[Dict[str, Any]]:
    """真实模式：复用 probe_synth_layer.probe，逐任务落盘 found 的补丁。"""
    rows: List[Dict[str, Any]] = []
    for t in tasks:
        r = probe(t, max_cands)
        rec = dict(r)
        rec.pop("patch", None)  # 补丁本体单独落盘，不复制进摘要
        rec["source"] = "task"
        rec["patch_path"] = None
        if r.get("found") and r.get("patch"):
            p = _emit_one(t.name, r["patch"], rec, out_dir)
            rec["patch_path"] = str(p)
            rec["patch_bytes"] = len(r["patch"].encode("utf-8"))
        rows.append(rec)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", default="", help="单任务目录（broken_source.py + tests.json）")
    ap.add_argument("--tasks-root", default="", help="批量：目录下每个任务")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--max-cands", type=int, default=400)
    ap.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    ap.add_argument("--out", default="", help="落盘摘要 JSON（可选）")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    if args.task:
        rows = emit_tasks([Path(args.task)], out_dir, args.max_cands)
    elif args.tasks_root:
        root = Path(args.tasks_root)
        tasks = sorted(p for p in root.iterdir()
                       if (p / "broken_source.py").exists()
                       and (p / "tests.json").exists())
        if args.limit:
            tasks = tasks[:args.limit]
        rows = emit_tasks(tasks, out_dir, args.max_cands)
    else:
        rows = emit_toy(out_dir, args.max_cands)

    n_patch = sum(1 for r in rows if r.get("patch_path"))
    summary = {
        "ok": True, "n_tasks": len(rows), "n_patch_files": n_patch,
        "out_dir": str(out_dir), "seconds": round(time.time() - t0, 1),
        "rows": rows,
    }
    #: ⛔ 摘要 JSON 原子写（与补丁同范式），供审计「谁在什么时候导出了什么」。
    summary_path = out_dir / "manifest.json"
    _atomic_write_text(summary_path,
                       json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps({"ok": True, "n_patch_files": n_patch,
                      "out_dir": str(out_dir),
                      "manifest": str(summary_path)}, ensure_ascii=False))
    if args.out:
        _atomic_write_text(Path(args.out),
                           json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
