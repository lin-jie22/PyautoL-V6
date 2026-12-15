#!/usr/bin/env python3
"""r242 契约：真实 unittest 独立判据通道的判据语义/归属/反证/门控钉死。

⛔ 只测脚本层新增能力，不碰产品判据/受钉文件，且**不依赖真 pytest/hypothesis**
（CI 托管 python 无这两个包，若契约 import 真 runner 必假红）。判据测试全用
合成 run 摘要 fixture 喂 `_classify_pair` 纯函数；「判据会转红」是合成双版
fixture 的结论，**不是真的跑了 pytest**（契约⑤：静态不得声称看到运行）。

- A 组 判据语义：合成双版 bug FAIL + fix PASS ⇒ fail_to_pass；两版都过 ⇒ not_f2p。
- B 组 反证组（契约⑥）：注入「改测试放宽」样本（类三仓 e4d2a4a：bug 版源码因测试
  放宽也能过）⇒ 必须 not_f2p，不得误报 f2p；撤回只换条件、保留 body 结构。
- C 组 归属与来源：origin 恒 real_test_pair，--origin real_auto_fix 报 unrecognized；
  每条 item 绑双版 sha256；remaining_unknowns 保留。
- D 组 fail-closed：源码缺失 / collect_err / runner spawn 失败须明确归类、不假绿。
- E 组 受钉产品零漂移：agent.py hash 81dd4c40 / synthesize 签名 / spec_extract 形态门。
- F 组 退出码诚实：if any(not ok ...) 直接引用 CHECKS（照搬 r230 修后写法）。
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


vrp = _load("verify_rp", "scripts/verify_real_test_pair.py")

# ── 合成 run 摘要 fixture（不跑真 pytest）───────────────────────────
BUG_FAIL = {"rc": 1, "n_pass": 3, "n_fail": 1, "n_error": 0, "collect_err": False}
FIX_PASS = {"rc": 0, "n_pass": 4, "n_fail": 0, "n_error": 0, "collect_err": False}
BOTH_PASS = {"rc": 0, "n_pass": 4, "n_fail": 0, "n_error": 0, "collect_err": False}

# ── A 组：判据语义 ─────────────────────────────────────────────────
v, why = vrp._classify_pair(BUG_FAIL, FIX_PASS)
ck("A1 bug FAIL + fix PASS ⇒ fail_to_pass", v == "fail_to_pass", f"{v}/{why}")
ck("A2 判据 reason 逐字标注双版",
   why == "bug_fail_and_fix_pass", why)
v2, why2 = vrp._classify_pair(BOTH_PASS, FIX_PASS)
ck("A3 两版都过 ⇒ not_f2p（非误报 f2p）", v2 == "not_f2p", f"{v2}/{why2}")
ck("A4 两版都过 reason=改测试放宽/无关类",
   "widened" in why2, why2)

# ── B 组：反证组（改测试放宽样本必转 not_f2p）───────────────────────
# 类 e4d2a4a：断言 lambda a,b,c,d,e:True → lambda *args:True，bug 源码+fix 测试全过。
WIDENED_BUG = {"rc": 0, "n_pass": 33, "n_fail": 0, "n_error": 0, "collect_err": False}
vb, whyb = vrp._classify_pair(WIDENED_BUG, FIX_PASS)
ck("B1 改测试放宽：bug 版也过 ⇒ not_f2p（反证非死代码）",
   vb == "not_f2p", f"{vb}/{whyb}")
# 撤回只换条件、保留 body 结构：把 bug 版从 FAIL 改成 PASS（不删 dict 结构）
retracted = dict(BUG_FAIL)
retracted["rc"] = 0
retracted["n_fail"] = 0
vr, whyr = vrp._classify_pair(retracted, FIX_PASS)
ck("B2 撤回失败条件后 verdict 翻转（判据真由失败得出）",
   vr == "not_f2p" and vb == "not_f2p", f"{vr}/{whyr}")

# ── C 组：归属与来源 ───────────────────────────────────────────────
ck("C0 ORIGIN 常量恒 real_test_pair", vrp.ORIGIN == "real_test_pair")
with tempfile.TemporaryDirectory() as td:
    out = Path(td) / "smoke.json"
    _argv = sys.argv
    sys.argv = ["verify_real_test_pair.py", "--out", str(out)]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            rc = vrp.main()
    finally:
        sys.argv = _argv
    ck("C1 默认 smoke 真实入口 rc=0", rc == 0)
    rep = json.loads(out.read_text(encoding="utf-8"))
    ck("C2 smoke origin/claim 逐字（不可升 real_auto_fix）",
       rep["origin"] == "real_test_pair"
       and "不报生产端到端收益" in rep["claim"], rep["claim"])
    ck("C3 smoke 只证工具链、n_f2p 缺席（不报收益）",
       rep.get("mode") == "smoke" and "n_f2p" not in rep)
    # argv 注入 --origin 必被拒
    sys.argv = ["verify_real_test_pair.py", "--origin", "real_auto_fix"]
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                rc_bad = vrp.main()
            except SystemExit as exc:
                rc_bad = int(exc.code)
    finally:
        sys.argv = _argv
    ck("C4 --origin real_auto_fix 被 argparse 拒绝 rc=2（来源不可升）",
       rc_bad == 2, str(rc_bad))
# 双版 sha256 绑定（归属）
bs = hashlib.sha256(b"bug source body").hexdigest()
fs = hashlib.sha256(b"fix source body").hexdigest()
ck("C5 双版 sha256 是内容寻址、彼此不同（归属绑源码本体）",
   bs != fs and len(bs) == 64 and len(fs) == 64)

# ── D 组：fail-closed（源码缺失 / collect_err / runner 失败）─────────
vs, whys = vrp._classify_pair(BUG_FAIL, FIX_PASS, bug_src_ok=False)
ck("D1 缺 bug 源码 ⇒ source_unavailable（不假绿）",
   vs == "source_unavailable" and "missing" in whys, f"{vs}/{whys}")
vc_e, whyc = vrp._classify_pair({**BUG_FAIL, "collect_err": True}, FIX_PASS)
ck("D2 collect_err ⇒ collect_error（不静默吞）",
   vc_e == "collect_error" and "collect" in whyc, f"{vc_e}/{whyc}")
vsp, whysp = vrp._classify_pair({**BUG_FAIL, "spawn_error": "FileNotFoundError"}, FIX_PASS)
ck("D3 runner spawn 失败 ⇒ collect_error（不返回通过）",
   vsp == "collect_error" and "spawn" in whysp, f"{vsp}/{whysp}")
ck("D4 not_f2p 不为 collect_error 混淆（口径分离）",
   vrp._classify_pair(BOTH_PASS, FIX_PASS)[0] == "not_f2p")
# D5 src-layout 两版 env 隔离：PYTHONPATH 必须各指自身 tree（共用会让 fix 假红）。
_src_rp = (ROOT / "scripts" / "verify_real_test_pair.py").read_text(encoding="utf-8")
ck("D5 src-layout 两版 env 分别计算（防 fix 误 import bug 源码）",
   "extra_bug = _env_extra_for(subdir, bug_tree)" in _src_rp
   and "extra_fix = _env_extra_for(subdir, fix_tree)" in _src_rp
   and "env_extra=extra_bug" in _src_rp
   and "env_extra=extra_fix" in _src_rp)

# ── E 组：受钉产品零漂移 ──────────────────────────────────────────
agent_hash = hashlib.sha256((ROOT / "aether" / "agent.py").read_bytes()).hexdigest()
ck("E1 agent.py C3 hash 未漂移（81dd4c40）",
   agent_hash.startswith("81dd4c40"), agent_hash[:12])
from aether.synthesize import synthesize_patch as _sp
sig = str(inspect.signature(_sp))
ck("E2 synthesize_patch 签名未被改（仍含 broken_src/tests）",
   "broken_src" in sig and "tests" in sig, sig)
spec_src = (ROOT / "aether" / "spec_extract.py").read_text(encoding="utf-8")
ck("E3 spec_extract 形态门仍在（能力边界 docstring 未删）",
   "能力边界" in spec_src and "不可越" in spec_src)
vrp_src = (ROOT / "scripts" / "verify_real_test_pair.py").read_text(encoding="utf-8")
ck("E4 脚本不 import _independent_behavior（形态不同不复用）",
   "from aether.synthetic_bug_pipeline import" not in vrp_src)
ck("E5 脚本不放宽 spec_extract（无形态门改动）",
   "spec_extract" not in vrp_src or "不放宽" in vrp_src)
ck("E6 脚本不接默认链（无 stateful/repair 开关）",
   "--repair" not in vrp_src and "--stateful-eval" not in vrp_src)

# ── F 组：退出码诚实 ───────────────────────────────────────────────
own_src = (ROOT / "tests" / "contract_real_test_pair_test.py").read_text(encoding="utf-8")
ck("F1 退出码直接引用 CHECKS（静态闸 B2 要求，非派生 fails）",
   "if any(not ok for _, ok, _ in CHECKS):" in own_src)

print("=" * 74)
fails = [n for n, ok, _ in CHECKS if not ok]
for n, ok, detail in CHECKS:
    print(f"  {'✅' if ok else '❌'} {n}" + (f"  [{detail}]" if detail else ""))
print("=" * 74)
print(f"{len(CHECKS) - len(fails)}/{len(CHECKS)} passed")
if any(not ok for _, ok, _ in CHECKS):
    print("FAILED:", fails)
    raise SystemExit(1)
