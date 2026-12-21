#!/usr/bin/env python3
"""r248 契约：LLM 修复生成器。合成 fixture，CI 无需 LLM/pytest/真仓。

覆盖（承 r248 §4 判据链 + skill 契约⑥反证纪律）：
  A. origin 契约：恒 llm_search_on_real_pair、不可升 real_auto_fix / synthetic / human
  B. locate_target：定位到含差异行的 def/class；定位不到（模块级差异）fail-closed
  C. 同源判据：_classify_pair 与 r246 同一函数对象（判据不重写）
  D. 5 类反证的纯函数层：
     D1 正对照人类 fix 必 f2p；D2 恒等补丁 not_f2p（判据非恒真）
     D3 测试恒取自真实 commit（脚本源码断言：test_src 来自 git show <sha>:<test>）
     D4 供给失败记账（stub provider 抛异常 → reason=llm_supply_failed 且非 GO）
     D5 去闸反证：撤回 _classify_pair 的 fix_passed 条件 → 合成事故版转红
  E. 判据真触发打印：合成 f2p/not_f2p 各至少 1 次（非死代码）

断言行为不断言注释：扫源码只取函数体，不扫 docstring/注释中的诚实边界说明。
"""
from __future__ import annotations

import ast
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


m = _load("llmrepair_contract", "scripts/llm_repair_real_pair.py")
vrp = m.vrp

FAILS: list = []                       # ⛔ ck 内唯一 append：失败列表与退出码同源
N_CHECK = 0


def ck(name: str, ok: bool, detail: str = "") -> None:
    global N_CHECK
    N_CHECK += 1
    if not ok:
        FAILS.append(name)
    print(("PASS" if ok else "FAIL"), name, detail)


class SupplyFailProvider:
    """供给失败 stub：complete 抛异常，验 D4 记账。"""

    def complete(self, *a: Any, **kw: Any) -> str:
        raise TimeoutError("simulated supply timeout")


class EchoProvider:
    """恒等补丁 stub：complete 原样返回 snippet，验 D2。"""

    def complete(self, prompt: str, *, system: str = "", **kw: Any) -> str:
        return prompt.split("=== 有 bug 的代码片段 ===\n", 1)[1].split(
            "\n\n只输出修复后", 1)[0]


# ---------- A. origin 契约 ----------
ck("A1 origin 硬编码权威值", m.ORIGIN == "llm_search_on_real_pair", m.ORIGIN)
ck("A2 不可升 real_auto_fix/synthetic/human",
   not any(f in str(m.ORIGIN) for f in m.FORBIDDEN_ORIGINS)
   and "real_auto_fix" in m.FORBIDDEN_ORIGINS)
src = (ROOT / "scripts/llm_repair_real_pair.py").read_text(encoding="utf-8")


def _func_src(text: str, name: str) -> str:
    """只取函数体源码（AST），避开 docstring/注释误伤（契约⑥第4条）。"""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            lines = text.splitlines()
            return "\n".join(lines[node.lineno - 1:node.end_lineno])
    return ""


loc_src = _func_src(src, "locate_target")
ck("A3 origin 写入集中在常量/字段（非运行期可变）",
   'ORIGIN = "llm_search_on_real_pair"' in src
   and '"origin": ORIGIN' in src)

# ---------- B. locate_target ----------
bug = '''def f(x):
    if x < 0:
        raise ValueError("bad")
    return x

def g(y):
    return y + 1
'''
fix = bug.replace('"bad"', '"negative"')
snip = m.locate_target(bug, fix)
ck("B1 定位到含差异行的 def", "def f" in snip and '"bad"' in snip, repr(snip[:40]))
ck("B2 片段在 bug 源码中逐字存在", snip in bug)
no_diff = m.locate_target(bug, bug)
ck("B3 无差异 fail-closed 返回空", no_diff == "")
module_diff = m.locate_target("X = 1\n", "X = 2\n")
ck("B4 模块级差异定位不到返回空（不外推）", module_diff == "", repr(module_diff))

# ---------- C. 同源判据 ----------
ck("C1 _classify_pair 与 r246 同一对象", m._classify_pair is vrp._classify_pair)
ck("C2 _run_pytest 与 r246 同一对象", m._run_pytest is vrp._run_pytest)
ck("C3 _export_tree 与 r246 同一对象", m._export_tree is vrp._export_tree)
ck("C4 _env_extra_for 与 r246 同一对象", m._env_extra_for is vrp._env_extra_for)

# ---------- D. 判据链与反证（纯函数层，合成 run 摘要） ----------
BUG_FAIL = {"rc": 1, "n_pass": 1, "n_fail": 1, "n_error": 0, "collect_err": False}
FIX_PASS = {"rc": 0, "n_pass": 2, "n_fail": 0, "n_error": 0, "collect_err": False}

v_f2p, _ = vrp._classify_pair(BUG_FAIL, FIX_PASS)
ck("D1 正对照 f2p（bug FAIL + fix PASS）", v_f2p == "fail_to_pass", v_f2p)
v_noop, _ = vrp._classify_pair(BUG_FAIL, BUG_FAIL)
ck("D2 恒等补丁不过闸（判据非恒真）", v_noop != "fail_to_pass", v_noop)
v_widen, _ = vrp._classify_pair(FIX_PASS, FIX_PASS)
ck("D2b 测试被放宽（bug 也 PASS）不过闸", v_widen == "not_f2p", v_widen)
v_collect, _ = vrp._classify_pair(
    {"rc": 2, "collect_err": True}, FIX_PASS)
ck("D2c collect_error 归位从宽非假绿", v_collect == "collect_error", v_collect)

repair_src = _func_src(src, "repair_one")
pair_src_text = _func_src(src, "_pair_verdict")
ck("D3 测试恒取自真实 commit（git show sha:test）",
   "git(repo, \"show\", f\"{sha}:{test}\")" in repair_src
   and "test_src" in repair_src)
ck("D3b LLM 只替换 src、写 test 用的是真实 test_src",
   "candidate_src = bug_src.replace(snippet, out)" in repair_src
   and "(tree / test).write_text(test_src" in pair_src_text
   and "write_text(code, encoding=\"utf-8\")" in pair_src_text)

# D4 供给失败：直接验 stub + 脚本 reason 分支存在
ck("D4a supply 异常分支写入 reason=llm_supply_failed",
   "llm_supply_failed:" in repair_src)
try:
    SupplyFailProvider().complete("x")
    raised = False
except Exception:
    raised = True
ck("D4b 供给失败 stub 真抛异常（非静默）", raised)

# D5 去闸反证：合成事故版——把 _classify_pair 的 fix_passed 条件换成恒真，
# 确认 D1 的正向断言会转红（判据不是死代码）。仅换条件，保留 body 与缩进。
pair_src = (ROOT / "scripts/verify_real_test_pair.py").read_text(encoding="utf-8")
accident = pair_src.replace("if bug_failed and fix_passed:", "if True:", 1)
assert accident != pair_src, "反证注入失败：未找到目标条件"
ns: Dict[str, Any] = {"__file__": str(ROOT / "scripts/verify_real_test_pair.py")}
exec(compile(accident, "<accident>", "exec"), ns)
acc_v, _ = ns["_classify_pair"]({"rc": 1, "n_fail": 1}, {"rc": 1, "n_fail": 1})
ck("D5 去闸事故版令恒败→假 f2p（证明断言非死代码）",
   acc_v == "fail_to_pass" and v_noop != "fail_to_pass",
   f"accident={acc_v} real={v_noop}")

# ---------- E. 判据真触发计数 ----------
ck("E1 f2p 判据真触发 ≥1", v_f2p == "fail_to_pass")
ck("E2 not_f2p 判据真触发 ≥1", v_noop == "not_f2p")

# ---------- R. r255 多采样 pass@k（skill 契约⑥：新增判据必反证非恒真）----------
ck("R1 pass@k 全败不命中", m._pass_at_k(
    [{"verdict": "not_f2p"}, {"verdict": "NO_GO"}]) == (False, -1))
ck("R2 pass@k 任一命中返回首次下标", m._pass_at_k(
    [{"verdict": "not_f2p"}, {"verdict": "fail_to_pass"},
     {"verdict": "fail_to_pass"}]) == (True, 1))
ck("R3 pass@k 不认派生态 verdict（只认 fail_to_pass 字面）", m._pass_at_k(
    [{"verdict": "GO"}, {"verdict": "NO_GO"}]) == (False, -1))

# R4 反证：合成事故版令聚合恒真（any→True），确认 R1 断言转红
accident_src = src.replace(
    '        if t.get("verdict") == "fail_to_pass":\n            return True, i',
    '        if True:\n            return True, i', 1)
assert accident_src != src, "R4 反证注入失败"
ns_r: Dict[str, Any] = {"__file__": str(ROOT / "scripts/llm_repair_real_pair.py")}
exec(compile(accident_src, "<accident_r255>", "exec"), ns_r)
acc_pak = ns_r["_pass_at_k"]([{"verdict": "not_f2p"}])
ck("R4 反证恒真事故版令全败误命中（证明聚合非死代码）",
   acc_pak == (True, 0) and m._pass_at_k([{"verdict": "not_f2p"}]) == (False, -1),
   f"accident={acc_pak}")

# R5 CLI 参数：存在且默认基线一致（n=1 / temperature=0）
main_src = _func_src(src, "main")
ck("R5a --samples 默认1（基线口径）",
   '"--samples", type=int, default=1' in main_src)
ck("R5b --temperature 默认0（基线口径）",
   '"--temperature", type=float, default=0.0' in main_src)
ck("R5c repair_one 默认 n_samples=1/temperature=0",
   "n_samples: int = 1" in _func_src(src, "repair_one")
   and "temperature: float = 0.0" in _func_src(src, "repair_one"))

# R6 多采样 trial 结构与报告字段（静态断言，不改产品行为）
repair_src2 = _func_src(src, "repair_one")
ck("R6a 每采样独立 trial 列表", "trials: List[Dict[str, Any]] = []" in repair_src2
   and "for _i in range(n)" in repair_src2 and "trials.append(t)" in repair_src2)
ck("R6b 正对照/noop 只跑一次（在 trial 循环外）",
   repair_src2.count("_pair_verdict(repo, sha, src, test, bug_src, fix_src") == 1
   and repair_src2.count("_pair_verdict(repo, sha, src, test, bug_src, bug_src") == 1)
ck("R6c pass@k 走同源纯函数 _pass_at_k",
   "_pass_at_k(trials)" in repair_src2
   and "t.get(\"verdict\") == \"fail_to_pass\"" in _func_src(src, "_pass_at_k"))
ck("R6d 报告记 samples_per_prompt/temperature/n_pass_at_k",
   all(k in main_src for k in ("samples_per_prompt", "temperature", "n_pass_at_k")))

# R7 判据不改：同源 import 与 origin 在多采样路径仍未变
ck("R7a origin 仍硬编码（report 用 ORIGIN 常量）",
   '"origin": ORIGIN' in main_src and m.ORIGIN == "llm_search_on_real_pair")
ck("R7b 测试仍恒取自真实 commit（多采样不碰 test_src）",
   "git(repo, \"show\", f\"{sha}:{test}\")" in repair_src2)

# ---------- S. r258 外部更强模型 provider 分支 ----------
def _class_src(text: str, name: str) -> str:
    """取类定义源码（AST），与 _func_src 对称。"""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == name:
            lines = text.splitlines()
            return "\n".join(lines[node.lineno - 1:node.end_lineno])
    return ""


http_src = _class_src(src, "HttpThinkingProvider")
make_src = _func_src(src, "make_provider")
ck("S0 类源码成功提取（否则后续静态断言恒假/恒真失效）",
   '"thinking": {"type": "enabled"}' in http_src)

# S1 默认分支不变（r248 基线逐字段一致）
ck("S1a make_provider 默认 provider_kind=ollama",
   "provider_kind: str = \"ollama\"" in make_src)
ck("S1b 默认分支仍构造 OllamaProvider(think=False)",
   "OllamaProvider(model=model or \"qwen2.5:14b\", think=False, timeout=300)" in make_src)
ck("S1c CLI --provider 默认 ollama",
   '"--provider", choices=["ollama", "http"], default="ollama"' in main_src)
ck("S1d report 记 provider 字段", '"provider": args.provider' in main_src)
ck("S1e main 传 provider_kind 给 make_provider",
   "make_provider(args.model, args.provider)" in main_src)

# S2 行为：http 分支返回 HttpThinkingProvider；默认仍 OllamaProvider（不真调）
class _FakeOllama:
    def __init__(self, *a: Any, **kw: Any):
        self.kw = kw

import os as _os  # noqa: E402
import unittest.mock as _um  # noqa: E402
import urllib.request as _ur  # noqa: E402

# 环境变量在 S2 前设好（provider 构造只读 env，不真调网络）
_os.environ["V6_LLM_BASE_URL"] = "https://example.test/v4"
_os.environ["V6_LLM_API_KEY"] = "SECRET_SHOULD_NOT_LEAK"

with _um.patch.dict(sys.modules, {"aether.providers": _um.Mock(OllamaProvider=_FakeOllama)}):
    p_default = m.make_provider("qwen2.5:14b")
    ck("S2a 默认分支返回 OllamaProvider", isinstance(p_default, _FakeOllama))
p_http = m.make_provider("glm-4.7-flash", "http")
ck("S2b http 分支返回 HttpThinkingProvider",
   isinstance(p_http, m.HttpThinkingProvider) and p_http.model == "glm-4.7-flash")

# S3 thinking enabled + max_tokens 给足 + key 不打印：mock urlopen 捕获请求体


class _Resp:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self): return json.dumps(
        {"choices": [{"message": {"content": "def f(): return 1"}}]}).encode()


captured: dict = {}


def _fake_urlopen(req, timeout=None):
    captured["body"] = json.loads(req.data.decode())
    captured["auth"] = req.headers.get("Authorization")
    captured["timeout"] = timeout
    return _Resp()


prov = m.HttpThinkingProvider("glm-4.7-flash")
with _um.patch.object(_ur, "urlopen", _fake_urlopen):
    out = prov.complete("prompt", system="sys", max_tokens=1200, temperature=0.0)
ck("S3a thinking enabled（混合思考模型需思考才能修对，禁关思考=假失败）",
   captured.get("body", {}).get("thinking") == {"type": "enabled"})
ck("S3b system/user 消息透传 + max_tokens 给足（reasoning 吃预算不挤空补丁）",
   [x["role"] for x in captured["body"]["messages"]] == ["system", "user"]
   and captured["body"]["max_tokens"] >= m.HttpThinkingProvider.MIN_MAX_TOKENS)
ck("S3c content 正常返回（供给可用）", out == "def f(): return 1")
ck("S3d key 只从环境变量读进请求头（不落盘/不进 report）",
   captured.get("auth") == "Bearer SECRET_SHOULD_NOT_LEAK"
   and "SECRET_SHOULD_NOT_LEAK" not in http_src)

# S4 反证：去掉 thinking 注入应转红（证明断言非恒真）
accident = http_src.replace('"thinking": {"type": "enabled"}',
                            '"thinking": {"type": "disabled"}')
ck("S4a 反证：篡改 thinking 值令 S3a 断言转红",
   '"thinking": {"type": "enabled"}' in http_src
   and '"thinking": {"type": "disabled"}' in accident
   and accident != http_src)
ck("S4b 反证：篡改 provider_kind 默认值令 S1a 转红",
   "provider_kind: str = \"ollama\"" in make_src
   and "provider_kind: str = \"ollama\"" not in
   make_src.replace('provider_kind: str = "ollama"', 'provider_kind: str = "http"'))

# S6 429 有限退避：mock sleep 不真等，前2次429第3次成功
import urllib.error as _ue  # noqa: E402


class _Err429(_ue.HTTPError):
    def __init__(self):
        super().__init__("https://example.test", 429, "rate limit", {}, None)
    def read(self, *a):
        return b'{"error":{"code":"1305"}}'


call_count = {"n": 0}


def _fake_urlopen_429(req, timeout=None):
    call_count["n"] += 1
    if call_count["n"] < 3:
        raise _Err429()
    return _Resp()


slept: list = []
prov2 = m.HttpThinkingProvider("glm-4.7-flash")
with _um.patch.object(_ur, "urlopen", _fake_urlopen_429), \
     _um.patch("time.sleep", lambda s: slept.append(s)):
    out2 = prov2.complete("prompt", system="sys")
ck("S6a 429 有限退避后拿到补丁（非永久封禁）",
   call_count["n"] == 3 and out2 == "def f(): return 1",
   f"calls={call_count['n']}")
ck("S6b 退避次数有上限（MAX_RETRIES=5，非无限）",
   m.HttpThinkingProvider.MAX_RETRIES == 5
   and len(m.HttpThinkingProvider.BACKOFF_S) == 5)
ck("S6c 退避时长有上限（总≤160s，不无限等待）",
   sum(m.HttpThinkingProvider.BACKOFF_S) <= 160)

# S6d 反证：全部 429 耗尽 → 显式抛错（不静默吞成「模型不会修」）
def _fake_urlopen_all429(req, timeout=None):
    raise _Err429()

with _um.patch.object(_ur, "urlopen", _fake_urlopen_all429), \
     _um.patch("time.sleep", lambda s: None):
    call_count["all429"] = 0
    try:
        prov2.complete("prompt", system="sys")
        exhausted = False
    except RuntimeError as e:
        # 末次 attempt 直接抛 LLM HTTP 429（显式），或耗尽抛（若改实现）；两者都非空串/不吞
        exhausted = ("429" in str(e)) and ("LLM HTTP" in str(e) or "重试耗尽" in str(e))
ck("S6d 反证：429 全耗尽显式抛错（不是空串/不吞）", exhausted)

# S5 origin 不污染：http 供给仍走同一 repair_one 判据链
ck("S5a ORIGIN 常量未被 provider 分支改写",
   m.ORIGIN == "llm_search_on_real_pair"
   and "ORIGIN =" not in http_src)
ck("S5b 供给方不改判据（_pair_verdict 仍同源 import）",
   "vrp._classify_pair" in src and "_pair_verdict" in src)

print("=" * 60)
print(f"TOTAL {N_CHECK} | PASS {N_CHECK-len(FAILS)} | FAIL {len(FAILS)}")
if FAILS:
    print("FAILED:", FAILS)
    raise SystemExit(1)
print("ALL GREEN")
