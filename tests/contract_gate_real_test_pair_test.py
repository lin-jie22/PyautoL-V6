#!/usr/bin/env python3
"""r246 契约：破铁律真跑闸（gate_real_test_pair）的判据/反证/归属钉死。

⛔ 只测脚本层新增真值闸，不跑真 pytest、不碰产品判据。合成 verdict dict
喂纯函数 `judge_one` + 临时落盘喂 `main()`（反证组），CI 托管 python 无
pytest/hypothesis 也能跑（契约⑤：静态不得声称看到运行）。

- A 组 正向：三仓正常 verdict ⇒ main rc=0，日志打印真读数 n_f2p。
- B 组 反证（契约⑥）：去依赖 f2p=0 / origin 伪造 / smoke / n_candidates=0 /
  n_error 超阈 / 缺仓 / 坏文件，各自只换一个字段（保留 dict 结构）⇒ rc=1；
  撤回换回正常 ⇒ rc=0（证明判据由真实数据得出，非恒红/恒绿死代码）。
- C 组 归属：闸只读 verdict 不跑 pytest、不改产品、阈值方案 A 钉死。
- D 组 退出码诚实：main 真返回 1（非恒 0，堵 r245 smoke 恒绿陷阱）。
- E 组 受钉产品零漂移：agent.py hash / packaging 零依赖不变。
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import inspect
import io
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CHECKS = []


def ck(name, cond, detail=""):
    CHECKS.append((name, bool(cond), detail))


def _load(name, rel):
    s = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


gate = _load("gate_rp", "scripts/gate_real_test_pair.py")


def _verdict(repo, *, n=6, f2p=6, err=0, origin="real_test_pair",
             mode=None, cand=True):
    """合成 verdict：只换关键字参数，dict 结构恒定（反证撤回纪律）。"""
    d = {
        "ok": True, "tool": "verify_real_test_pair", "origin": origin,
        "claim": "真实测试 fail→pass 判据验证；非 V6 自动修复；不报生产端到端收益",
        "runner": "python -m pytest", "repo": "/tmp/realrepo/" + repo,
        "repo_head": "test", "n_candidates": n if cand else 0,
        "n_f2p": f2p, "n_non_f2p": 0, "n_error": err, "items": [],
    }
    if mode is not None:
        d["mode"] = mode
    return d


THREE = (_verdict("boltons"),
         _verdict("attrs", n=10, f2p=7, err=1),
         _verdict("more-itertools", n=12, f2p=11))


def _run_gate(verdicts):
    """把 verdict 写临时文件，真调 main 拿 rc + stdout（非恒绿取证）。"""
    with tempfile.TemporaryDirectory() as td:
        paths = []
        for i, d in enumerate(verdicts):
            p = Path(td) / f"realpair_{d['repo'].split('/')[-1]}_{i}.json"
            p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            paths.append(str(p))
        buf = io.StringIO()
        sys.argv = ["gate_real_test_pair.py", "--verdicts", *paths]
        try:
            with contextlib.redirect_stdout(buf):
                rc = gate.main(["--verdicts", *paths])
        finally:
            sys.argv = ["gate_real_test_pair.py"]
        return rc, buf.getvalue()


# ── A 组：正向 ─────────────────────────────────────────────────────
ok_one, _, _ = gate.judge_one(Path("x.json"), THREE[0])
ck("A1 正常 verdict 逐仓判据 ok", ok_one)
rc_ok, out_ok = _run_gate(THREE)
ck("A2 三仓正常 verdict ⇒ main rc=0", rc_ok == 0, str(rc_ok))
ck("A3 判据真触发：日志打印三仓真读数 n_f2p",
   all(s in out_ok for s in ("6", "7", "11", "n_f2p", "GATE PASS")), out_ok[:200])

# ── B 组：反证（每例只换一个字段，结构保留）────────────────────────
# B1 去依赖：r245 环境三仓 collect_error ⇒ f2p=0，闸必须红（非崩溃）
rc1, out1 = _run_gate([_verdict("boltons", n=6, f2p=0, err=6),
                       _verdict("attrs", n=10, f2p=0, err=10),
                       _verdict("more-itertools", n=12, f2p=0, err=12)])
ck("B1 去依赖 f2p=0 ⇒ rc=1（真红，非恒绿）", rc1 == 1, str(rc1))
ck("B1b 红因点名 f2p 阈值非 runner 字样",
   "n_f2p=0" in out1 and "F2P_MIN=1" in out1, out1[:200])

# B2 origin 伪造（来源不可升）
rc2, out2 = _run_gate([_verdict("boltons", origin="real_auto_fix"), *THREE[1:]])
ck("B2 origin=real_auto_fix ⇒ rc=1（来源不可升）", rc2 == 1, str(rc2))
ck("B2b 红因点名 origin", "origin" in out2, out2[:200])

# B3 smoke 不算数（堵 r245 toolchain_ok 陷阱）
rc3, out3 = _run_gate([_verdict("boltons", mode="smoke", cand=False), *THREE[1:]])
ck("B3 smoke/n_candidates=0 ⇒ rc=1（不算真跑）", rc3 == 1, str(rc3))

# B4 n_error 超阈（防缺依赖蒙混）
rc4, out4 = _run_gate([_verdict("boltons", err=3), *THREE[1:]])
ck("B4 n_error=3 > ERR_MAX=2 ⇒ rc=1", rc4 == 1, str(rc4))

# B5 缺仓（防只喂一仓就绿）
rc5, out5 = _run_gate(THREE[:2])
ck("B5 缺 more-itertools verdict ⇒ rc=1（三仓必须齐全）", rc5 == 1, str(rc5))

# B6 坏文件不可读 ⇒ fail-closed
with tempfile.TemporaryDirectory() as td:
    bad = Path(td) / "realpair_bad.json"
    bad.write_text("{not json", encoding="utf-8")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc6 = gate.main(["--verdicts", str(bad)])
    out6 = buf.getvalue()
ck("B6 verdict 坏文件 ⇒ rc=1（不静默吞）", rc6 == 1, str(rc6))
ck("B6b 坏文件红因点名 unreadable", "unreadable" in out6, out6[:200])

# B7 撤回换回正常 ⇒ rc=0（证明判据由数据得出，非恒红死代码）
rc7, _ = _run_gate(THREE)
ck("B7 撤回异常字段后 rc=0（判据真由 verdict 得出）", rc7 == 0, str(rc7))

# ── C 组：归属与阈值口径 ──────────────────────────────────────────
gate_src = (ROOT / "scripts" / "gate_real_test_pair.py").read_text(encoding="utf-8")
ck("C0 EXPECTED_ORIGIN 恒 real_test_pair", gate.EXPECTED_ORIGIN == "real_test_pair")
ck("C1 方案 A 阈值钉死 F2P_MIN=1 ERR_MAX=2",
   gate.F2P_MIN == 1 and gate.ERR_MAX == 2)
ck("C2 闸只读 verdict 不跑 pytest（无 subprocess/pytest 调用）",
   "subprocess" not in gate_src and "import pytest" not in gate_src)
#: ⛔ 断言行为不断言注释：gate_src 的 docstring 里逐字写着「不接默认链/
#:    不放宽形态门」「r245 runner_resolvable 陷阱」这些诚实边界说明，
#:    扫全文会把说明文字当实现命中 ⇒ 假红（skill 契约⑥第4条）。
#:    改为只扫**可执行体**：add_argument 参数 + judge_one 函数源码。
gate_body = inspect.getsource(gate.judge_one)
ck("C3 闸不接默认链/不改 synthesize/不放宽形态门（扫可执行体非注释）",
   all(s not in gate_src for s in ('add_argument("--repair"',
                                   'add_argument("--stateful-eval"'))
   and all(s not in gate_body for s in ("spec_extract", "synthesize_patch",
                                        "stateful", "repair")))
ck("C4 判据打在 n_f2p/n_error/n_candidates，非 command -v/runner_resolvable",
   all(s in gate_body for s in ("n_f2p", "n_error", "n_candidates"))
   and all(s not in gate_body for s in ("runner_resolvable", "command -v")))

# ── D 组：退出码诚实 ──────────────────────────────────────────────
ck("D1 main 真能返回 1（非恒 0，堵 r245 smoke 恒绿陷阱）", rc1 == 1)
ck("D2 入口 raise SystemExit(main())（退出码为 CI 闸）",
   "raise SystemExit(main())" in gate_src)

# ── E 组：受钉产品零漂移 ──────────────────────────────────────────
agent_hash = hashlib.sha256((ROOT / "aether" / "agent.py").read_bytes()).hexdigest()
ck("E1 agent.py C3 hash 未漂移（81dd4c40）",
   agent_hash.startswith("81dd4c40"), agent_hash[:12])
pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
ck("E2 pyproject 产品零依赖声明未改（dependencies 仍空）",
   "dependencies = []" in pyproject)

print("=" * 74)
fails = [n for n, ok, _ in CHECKS if not ok]
for n, ok, detail in CHECKS:
    print(f"  {'✅' if ok else '❌'} {n}" + (f"  [{detail}]" if detail else ""))
print("=" * 74)
print(f"{len(CHECKS) - len(fails)}/{len(CHECKS)} passed")
if any(not ok for _, ok, _ in CHECKS):
    print("FAILED:", fails)
    raise SystemExit(1)
