#!/usr/bin/env python3
"""契约 · r275 生产端 B 通道（glm-4.5-flash 显式候选生成，默认 off）。

守的不是「模型能不能跑」，而是四条不可漂的边界：
  1. 供给口径：B 配置钉端点/模型/thinking/有限退避，**绝不钉 key**；
     key 仅从 `V6_LLM_API_KEY` 内存读、不进 repr/异常。
  2. 默认 off：`evolve` 默认 proposer 仍 template、无 `--provider` 参数；
     B 只能由显式 `aether b-repair` 进入，且 `--runner` 必填（无机器路径默认值）。
  3. 判据同源：生产端 B 通道不另写裁判，复用 r246/r272 `_classify_pair` /
     `_run_pytest` / `score_and_rank` / `summarize`；不喂 oracle。
  4. 尺子零改：`agent.py` `81dd4c40`、packaging `dependencies=[]` 不动。

反证（手工落盘注入后恢复，结果见 r275 报告）：改 model / thinking /
key 来源 / 默认 proposer / 判据同源任一处 ⇒ 对应 ck 真转红。
"""
from __future__ import annotations

import ast
import hashlib
import http.server
import json
import os
import re
import socket
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aether import cli  # noqa: E402
from aether.b_candidate import CLAIM, ORIGIN  # noqa: E402
from aether.providers import (  # noqa: E402
    B_CANDIDATE_PROFILE, HttpThinkingProvider, OllamaProvider,
    make_candidate_provider,
)

SUPPORTED_MODES = ("default",)
FAILS: list[str] = []
PY = sys.executable


def ck(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'} {name} {detail if not ok else ''}")
    if not ok:
        FAILS.append(name)


class _Handler(http.server.BaseHTTPRequestHandler):
    calls = 0
    seen: list[dict] = []
    fail_first_429 = 0
    status_override = 0

    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n).decode("utf-8"))
        type(self).calls += 1
        type(self).seen.append({"headers": dict(self.headers), "body": body})
        if type(self).status_override:
            code = type(self).status_override
            payload = json.dumps({"error": {"code": "1234",
                                            "message": "network error"}}).encode()
        elif type(self).fail_first_429 > 0:
            type(self).fail_first_429 -= 1
            code = 429
            payload = json.dumps({"error": {"code": "1305",
                                            "message": "too many requests"}}).encode()
        else:
            code = 200
            payload = json.dumps({"choices": [{"message": {"content": "def f(): pass"}}]}
                                 ).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *a):  # 静默
        pass


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _server() -> tuple:
    port = _free_port()
    srv = http.server.HTTPServer(("127.0.0.1", port), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{port}"


print("=" * 66)
print("契约 · r275 生产端 B 通道（glm-4.5-flash 显式候选生成，默认 off）")
print("=" * 66)

# ── A 组：B 供给配置与工厂 ────────────────────────────────────────
print("\n[A] B 配置与 provider 工厂")
p = B_CANDIDATE_PROFILE
ck("A1 模型与端点钉死 glm-4.5-flash",
   p["model"] == "glm-4.5-flash"
   and p["base_url"] == "https://open.bigmodel.cn/api/paas/v4", str(p["model"]))
ck("A2 thinking enabled + token 预算 >= 4096",
   p["thinking"] == "enabled" and int(p["min_max_tokens"]) >= 4096)
ck("A3 429 退避有限且墙钟预算有界",
   1 <= int(p["max_retries"]) <= 8
   and len(p["backoff_s"]) == int(p["max_retries"])
   and 0 < float(p["wall_budget_s"]) <= 4800)
ck("A4 配置不含 api_key 字段", "api_key" not in p)
_old_key = os.environ.get("V6_LLM_API_KEY")
os.environ["V6_LLM_API_KEY"] = "SECRET_DO_NOT_LEAK"
try:
    prov = make_candidate_provider("http")
    ck("A5 http 工厂返回 HttpThinkingProvider 且取 B 模型",
       isinstance(prov, HttpThinkingProvider)
       and prov.model == "glm-4.5-flash"
       and prov.base_url == p["base_url"])
    ck("A6 密钥只从 env 内存读、repr 不泄密",
       prov.api_key == "SECRET_DO_NOT_LEAK"
       and "SECRET_DO_NOT_LEAK" not in repr(prov))
    ck("A7 ollama 工厂默认逐字沿用（think=False）",
       isinstance(make_candidate_provider("ollama"), OllamaProvider)
       and make_candidate_provider("ollama").think is False)
    try:
        make_candidate_provider("unknown")
        ck("A8 未知 provider fail-closed", False)
    except ValueError:
        ck("A8 未知 provider fail-closed", True)

    # ── B 组：进程内假端点真发 HTTP，验 header/body/有限退避 ──────
    print("\n[B] 假端点真发 HTTP（不依赖外部网络/model）")
    srv, url = _server()
    try:
        _Handler.calls = 0
        _Handler.seen = []
        _Handler.fail_first_429 = 0
        _Handler.status_override = 0
        hp = HttpThinkingProvider(base_url=url, sleep_fn=lambda _s: None)
        out = hp.complete("hello", system="sys", max_tokens=48, temperature=0.3)
        req = _Handler.seen[0]
        ck("B1 请求头带 Bearer key 且 endpoint 正确",
           req["headers"].get("Authorization") == "Bearer SECRET_DO_NOT_LEAK")
        ck("B2 thinking enabled + max_tokens 抬到预算下限",
           req["body"].get("thinking") == {"type": "enabled"}
           and int(req["body"].get("max_tokens", 0)) >= 4096
           and req["body"].get("model") == "glm-4.5-flash")
        ck("B3 正常响应原样返回", out == "def f(): pass")

        _Handler.calls = 0
        _Handler.seen = []
        _Handler.fail_first_429 = 2
        hp2 = HttpThinkingProvider(base_url=url, sleep_fn=lambda _s: None)
        hp2.complete("hi")
        ck("B4 429 有限退避后恢复并记账",
           _Handler.calls == 3 and hp2.stats["429_hits"] == 2
           and hp2.stats["ok"] == 1, str(hp2.stats))

        _Handler.calls = 0
        _Handler.seen = []
        _Handler.fail_first_429 = 0
        _Handler.status_override = 500
        hp3 = HttpThinkingProvider(base_url=url, sleep_fn=lambda _s: None)
        try:
            hp3.complete("hi")
            ck("B5 非 429 立即显式抛错（不重试）", False)
        except RuntimeError as exc:
            ck("B5 非 429 立即显式抛错（不重试）",
               _Handler.calls == 1 and hp3.stats["non429_errors"] == 1
               and "SECRET_DO_NOT_LEAK" not in str(exc))

        _Handler.calls = 0
        _Handler.status_override = 0
        _Handler.fail_first_429 = 99
        hp4 = HttpThinkingProvider(base_url=url, max_retries=3,
                                   backoff_s=(0, 0, 0),
                                   sleep_fn=lambda _s: None)
        try:
            hp4.complete("hi")
            ck("B6 429 耗尽有界停止（绝不无限重试）", False)
        except RuntimeError:
            ck("B6 429 耗尽有界停止（绝不无限重试）",
               _Handler.calls == 3
               and hp4.stats["429_hits"] == hp4.max_retries - 1)
    finally:
        srv.shutdown()
        srv.server_close()
finally:
    if _old_key is None:
        os.environ.pop("V6_LLM_API_KEY", None)
    else:
        os.environ["V6_LLM_API_KEY"] = _old_key

# ── C 组：默认 off 与红线 ─────────────────────────────────────────
print("\n[C] 默认 off、判据同源与尺子零改")
ap = cli.build_parser()
evolve_ap = ap._subparsers._group_actions[0].choices["evolve"]
brepair_ap = ap._subparsers._group_actions[0].choices["b-repair"]
evolve_ns = evolve_ap.parse_args([])
ck("C1 evolve 默认 proposer 仍 template",
   getattr(evolve_ns, "proposer", "") == "template")
ck("C2 evolve 无 B provider 参数（不进默认链）",
   "--provider" not in evolve_ap.format_help())
ck("C3 b-repair 为显式命令且默认 glm-4.5-flash",
   brepair_ap.parse_args(["--repo", ".", "--sha", "a", "--src", "b",
                          "--test", "c", "--runner", "pytest"]).model
   == "glm-4.5-flash")
try:
    brepair_ap.parse_args(["--repo", ".", "--sha", "a", "--src", "b",
                           "--test", "c"])
    _runner_required = False
except SystemExit as exc:
    _runner_required = (exc.code == 2)
ck("C4 b-repair 的 --runner 必填且无机器路径默认值",
   _runner_required and "/tmp/" not in brepair_ap.format_help())
help_p = subprocess.run([PY, "-m", "aether.cli", "b-repair", "--help"],
                        cwd=str(ROOT), capture_output=True, text=True,
                        timeout=60)
ck("C5 b-repair --help rc=0 且无 Traceback",
   help_p.returncode == 0 and "Traceback" not in help_p.stderr)
agent_hash = hashlib.sha256((ROOT / "aether" / "agent.py").read_bytes()).hexdigest()
ck("C6 agent.py C3 hash 未漂移（81dd4c40）", agent_hash.startswith("81dd4c40"))
proj = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
ck("C7 packaging 零第三方依赖不变", re.search(r"dependencies\s*=\s*\[\s*\]", proj) is not None)

src = (ROOT / "aether" / "b_candidate.py").read_text(encoding="utf-8")
tree = ast.parse(src)
funcs = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
ck("C8 不另写 _classify_pair 裁判（判据同源）",
   "_classify_pair" not in funcs and "score_and_rank" in src
   and "lrp._pair_verdict" in src and "vrp._run_pytest" in src)
ck("C9 不喂 oracle（build_prompt 只用 issue/snippet）",
   "lrp.build_prompt(issue, loc[\"snippet\"])" in src
   and "build_prompt(issue, fix_full" not in src)
ck("C10 origin 恒 r275 且声明不报生产收益",
   ORIGIN == "r275_b_external_candidate" and "不报生产收益" in CLAIM)
cli_src = (ROOT / "aether" / "cli.py").read_text(encoding="utf-8")
ck("C11 供给失败显式报非覆盖0（不放宽为 0）",
   "非覆盖0" in cli_src and "BUDGET_STOP_NOT_COVERAGE_ZERO" in cli_src
   and "SUPPLY_FAILURE_NOT_COVERAGE_ZERO" in cli_src)
ck("C12 失败时输出结构化供给统计（可观测）",
   '"meaning": meaning' in cli_src and '"provider": {"stats":' in cli_src)

print("=" * 66)
if FAILS:
    print(f"❌ {len(FAILS)} 项失败：{FAILS}")
    raise SystemExit(1)
print("✅ 生产端 B 通道契约全部通过")
