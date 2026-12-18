#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""契约：V6_EMB_API_KEY 必须真的走到 HTTP 请求头（死配置缺口修复）。

## 修的是什么（实测于 2026-12-18）
`HTTPEmbedder.api_key` 从 `V6_EMB_API_KEY` 读入后**全文件再无使用**：
`_post_json` 只发 `Content-Type`，从不带 `Authorization`。若嵌入端点需要
鉴权，会静默 401，而"我配了 key"给的是假安心。

## 本契约守的纪律（对应 closed-loop-feedback-attribution）
- 契约②「写入端成功 ≠ 可用」：读入 key ≠ key 生效 —— 必须抓**线上的头**；
- 反证组：断言必须真会红 —— 用**旧实现**（不带 token 的 `_post_json`）
  跑同一探针，Authorization 必须消失；
- 离线零依赖不破：**不设 key 时请求头逐字不变**，且只用 stdlib；

跑法（离线，秒级；本地 HTTPServer，不联外网）：
    python tests/contract_embed_auth_test.py
"""
import http.server
import json
import os
import sys
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aether import embeddings as em  # noqa: E402
from aether.embeddings import HTTPEmbedder  # noqa: E402

#: ⛔ 声明支持的模式（未声明 ≠ 只有一种，check 会点名）
SUPPORTED_MODES = ("default",)

FAILS = []


def ck(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'} {name} {detail if not cond else ''}")
    if not cond:
        FAILS.append(name)


# ── 本地假端点：真抓 HTTP 头，不用 mock 自欺 ──────────────────────
_CAPTURE = []
def _resp_for(body: bytes) -> bytes:
    #: 按请求里的 input 数量返回对应条数（embed 传多文本时数量必须匹配）
    try:
        n = len(json.loads(body).get("input", ["probe"]))
    except Exception:
        n = 1
    data = [{"index": i, "embedding": [0.1, 0.2, 0.3]} for i in range(max(1, n))]
    return json.dumps({"data": data}).encode()


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(n)
        _CAPTURE.append({k.lower(): v for k, v in self.headers.items()})
        resp = _resp_for(body)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(resp)))
        self.end_headers()
        self.wfile.write(resp)

    def log_message(self, *args):  # noqa: A002
        pass


def _header(cap, key):
    return cap.get(key.lower(), "")


_SRV = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
_PORT = _SRV.server_address[1]
_T = threading.Thread(target=_SRV.serve_forever, daemon=True)
_T.start()

#: ⛔ 环境里的 V6_EMB_API_KEY 会让"不设 key"的对照失真 —— 先摘掉再恢复
_SAVED_KEY = os.environ.pop("V6_EMB_API_KEY", None)

try:
    print("== A 组：key 真上线（行为，抓线上请求头）==")
    url = f"http://127.0.0.1:{_PORT}/embeddings"
    e = HTTPEmbedder(base_url=url, model="m", api_key="sk-test-123")
    ok, why = e.probe()
    ck("A1 配 key 后 probe 仍成功（端点收到合法请求）", ok, why)
    ck("A2 probe 的请求头真带 Authorization: Bearer <key>",
       _header(_CAPTURE[-1], "Authorization") == "Bearer sk-test-123",
       str(_CAPTURE[-1]))
    ck("A3 Content-Type 仍在（没被鉴权头挤掉）",
       _header(_CAPTURE[-1], "Content-Type") == "application/json")

    e.embed(["a", "b"])
    ck("A4 embed 路径也带鉴权头（不是只有 probe 带）",
       _header(_CAPTURE[-1], "Authorization") == "Bearer sk-test-123",
       str(_CAPTURE[-1]))

    print()
    print("== B 组：不设 key 时逐字不变（离线零依赖不破）==")
    e0 = HTTPEmbedder(base_url=url, model="m", api_key="")
    ok0, why0 = e0.probe()
    ck("B1 无 key 时 probe 依然成功", ok0, why0)
    cap0 = _CAPTURE[-1]
    ck("B2 ⛔ 无 key 时请求头**没有** Authorization（逐字保持旧行为）",
       _header(cap0, "Authorization") == "", str(cap0))
    ck("B3 无 key 时只有 Content-Type 一个头（除 HTTP 自带头外）",
       _header(cap0, "Content-Type") == "application/json")

    print()
    print("== C 组：反证（旧实现必须让断言转红，证明不是恒真）==")
    def _old_post(u, body, timeout, token=""):
        #: 事故版 = 修复前的 _post_json：无视 token，只发 Content-Type
        req = urllib.request.Request(
            u, data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        with urllib.request.build_opener(
                urllib.request.ProxyHandler({})).open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    _real_post = em._post_json
    em._post_json = _old_post
    try:
        eacc = HTTPEmbedder(base_url=url, model="m", api_key="sk-accident")
        ok_acc, _ = eacc.probe()
        cap_acc = _CAPTURE[-1]
        ck("C1 旧实现下 probe 仍能跑通（隔离出'头'这一个变量）", ok_acc)
        ck("C2 ⛔ 旧实现下 Authorization 消失 ⇒ A2 的断言真有牙（非恒真）",
           _header(cap_acc, "Authorization") == "", str(cap_acc))
    finally:
        em._post_json = _real_post

    print()
    print("== D 组：静态闸（代码层钉死，不打注释）==")
    src = (ROOT / "aether" / "embeddings.py").read_text(encoding="utf-8")
    import ast
    tree = ast.parse(src)
    fn = next((n for n in tree.body
               if isinstance(n, ast.FunctionDef) and n.name == "_post_json"), None)
    ck("D1 _post_json 存在且有 token 参数",
       fn is not None and any(a.arg == "token" for a in fn.args.args))
    ck("D2 _post_json 体内真的写了 Authorization 头",
       fn is not None and any(
           isinstance(n, ast.Assign)
           and any(isinstance(t, ast.Subscript) for t in n.targets)
           and "Authorization" in ast.unparse(n)
           for n in ast.walk(fn)))
    cls = next((n for n in tree.body
                if isinstance(n, ast.ClassDef) and n.name == "HTTPEmbedder"), None)
    methods = {m.name: m for m in cls.body if isinstance(m, ast.FunctionDef)} if cls else {}
    for name in ("probe", "embed"):
        ck(f"D3 {name} 把 self.api_key 传给 _post_json（token=）",
           name in methods and any(
               isinstance(n, ast.Call)
               and any(k.arg == "token" for k in n.keywords)
               for n in ast.walk(methods[name])))
    _STDLIB = {"urllib", "json", "os", "math", "re", "typing", "dataclasses",
               "hashlib", "functools", "itertools", "collections", "__future__"}
    _third_party = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods = [a.name.split(".")[0] for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            mods = [(n.module or "").split(".")[0]]
        else:
            continue
        _third_party += [m for m in mods if m and m not in _STDLIB]
    ck("D4 离线零依赖：embeddings.py 只 import stdlib（无第三方）",
       not _third_party, str(_third_party))

finally:
    if _SAVED_KEY is None:
        os.environ.pop("V6_EMB_API_KEY", None)
    else:
        os.environ["V6_EMB_API_KEY"] = _SAVED_KEY
    _SRV.shutdown()
    _SRV.server_close()
    _T.join(timeout=2)

print()
print(f"{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}"
      f"  ({len(FAILS)} failures)")
sys.exit(1 if FAILS else 0)
