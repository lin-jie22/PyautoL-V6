"""环境优先（Environment-First）的任务环境与合成。

2026 的共识（Meta ARE 平台、SWE-smith、R2E-Gym 一致）：
    **agentic 训练/进化的瓶颈不是 GPU，是"环境 + 判据"的供给。**
    SWE-smith 的关键倒置：先建一个**共享**执行环境（O(repos) 而非
    O(instances) 的镜像），再在环境里合成成百上千个任务实例，
    用"是否让既有测试变红"来筛选（execution-based validation）。

V6 照搬这个结构，但缩到可以在本机秒级跑：
    Environment（共享）  ──►  synthesize_task()  ──►  execution 验证（F2P）

四条纪律：
  1. **执行验证优先**：任务是否成立，由"变异后既有测试确实变红"决定，
     不是由"看起来像 bug"决定（SWE-smith 的 Fail-to-Pass 筛选）。
  2. **环境指纹**：每个环境有 fingerprint，判据跨环境不可比
     （V5 教训：口径不同却同表对比）。
  3. **沙箱隔离**：代码执行走 subprocess，超时/崩溃都被记账，
     ⛔ 绝不因"执行器自己挂了"给 reward。
  4. **yield 记账**：合成成功率要统计（合成不出来 = 环境没用），
     不能只看"生成了多少任务"。
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import (Any, Dict, Iterable, List, Optional, Tuple, Union)

from .ledger import content_hash
from .verifier import Verdict, all_of, error_verdict

PY = sys.executable or "python3"

#: 寻址指纹前缀长度（hex 字符数）。
#: ⛔ 与 `genome._ID_PREFIX` / `nongression._ID_PREFIX` 保持同值。
#:    `[:16]`（64 位）在 append-only、永不删的账本上长期会碰撞；
#:    `Environment.fingerprint`（跨轮对比锚点）与 `TaskInstance.fingerprint`
#:    （追踪源码版本）都是**寻址键**，不是人眼比对。
_ID_PREFIX = 32


# 沙箱内执行器：读源码 + 测试 spec，输出 JSON。
# ⛔ 它**不判断**"好不好"，只报"每个断言的实际结果"——判断在 verifier 里。
_RUNNER = r'''
import json, sys, io, os, traceback, contextlib, re

# ── V6 沙箱引导（audit hook）────────────────────────────────────────
# ⛔ 装在**执行被测代码之前**：被测代码是不可信输入，它可能读 ~/.ssh、
#    写工作目录之外、或起子进程。⛔ OS 层沙箱（seatbelt / bwrap）在部分
#    环境用不了（实测 macOS 宿主里 `deny default` 一律 Operation not
#    permitted），这一层是**唯一能跨平台生效的文件系统闸门**。
_SB = {"audit": False, "denied": [], "error": "", "mem_guard": False}
try:
    #: 🔴 修复二：配置加载失败 ⇒ **raise**（不静默降级为 `_cfg={}`）。
    #:    原版内层 `except: _cfg = {}` ⇒ 允许为空 ⇒ `addaudithook(_hook)`
    #:    照常执行、`_SB["audit"] = True`，但 hook 是空操作 ⇒ 父进程读到
    #:    `fs_audit_applied=True` 而实际**任何越界读写都不被拦**。
    #:    这是安全层的**假仪表**：安全层说它装上了，比它说没装上危险得多。
    #:    类型不对也 raise（防止 JSON 里是 list/str 被当作 dict 用）。
    _cfg = json.loads(open(sys.argv[2], encoding="utf-8").read())
    if not isinstance(_cfg, dict):
        raise ValueError(
            f"config 必须是 dict，实得 {type(_cfg).__name__}")
    _allow = [os.path.realpath(p) for p in (_cfg.get("allow") or [])]
    _path_events = set(_cfg.get("path_events") or [])
    _deny_events = set(_cfg.get("deny_events") or [])
    #: 原生扩展模块黑名单（见 `_AUDIT_DENY_MODULES`）。
    _deny_modules = set(_cfg.get("deny_modules") or [])

    def _ok_path(p):
        try:
            rp = os.path.realpath(os.fspath(p))
        except Exception:
            return True                       # 判不了 ⇒ 放行（不误伤）
        for a in _allow:
            if rp == a or rp.startswith(a + os.sep):
                return True
        return False

    def _hook(event, args):
        if event in _deny_events:
            _SB["denied"].append(event)
            raise PermissionError("V6_SANDBOX_DENY:" + event)
        #: 原生扩展：拦截在 import 层（dlopen 之外的那半通道）。
        #: ⛔ 记账写成 `import:<模块名>`，与事件类 deny 区分得开 ——
        #:    否则观测侧分不清"被拒的是动作还是模块"。
        if event == "import" and args and args[0] in _deny_modules:
            _SB["denied"].append("import:" + str(args[0]))
            raise PermissionError("V6_SANDBOX_DENY:import:" + str(args[0]))
        if event in _path_events:
            for p in args:
                if isinstance(p, int):        # fd：不是路径
                    continue
                if isinstance(p, (str, bytes, os.PathLike)) and not _ok_path(p):
                    _SB["denied"].append(event + ":" + str(p)[:120])
                    raise PermissionError("V6_SANDBOX_DENY:" + event)
    #: ⛔⛔ 内存守卫要的模块必须在 `addaudithook` **之前** import。
    #:    2026-10-14（r28）：`resource` 进了原生扩展黑名单（它能改 rlimit
    #:    ⇒ 可以拆掉我们自己的限制）。而 hook 一旦装上就不再区分"runner
    #:    自己 import"和"被测代码 import" ⇒ 放在 hook 之后 runner 会自杀。
    #:    先把依赖备齐，再装 hook —— 顺序本身就是这条防线的一部分。
    import resource as _res, threading as _th, time as _tm
    sys.addaudithook(_hook)
    _SB["audit"] = True
except Exception as _e:
    #: ⛔ 配置加载或 hook 安装失败 ⇒ `audit=False` 且 `error` 非空。
    #:    **绝不**降级成"无隔离但报 audit=True"。
    _SB["error"] = f"config_or_setup_failed: {type(_e).__name__}: {_e}"

# ── 内存守卫（进程内自限）────────────────────────────────────────────
# ⛔⛔ 2026-10-13 实测：macOS 上 RLIMIT_AS / RLIMIT_DATA / RLIMIT_RSS
#    **三条全部**抛 `ValueError: current limit exceeds maximum limit`
#    ⇒ "限制内存"在 rlimit 层根本没生效，而调用方看到的 sandbox.rlimits
#    却写着 1 GB（假仪表）。进程内看 RSS 并自杀是这里唯一能生效的路线。
try:
    _cap = int(_cfg.get("mem_cap_bytes") or 0)
    if _cap > 0:
        #: ⛔ ru_maxrss 单位**跨平台不同**：macOS = 字节，Linux = KB。
        _scale = 1 if sys.platform == "darwin" else 1024
        def _guard():
            while True:
                try:
                    if _res.getrusage(_res.RUSAGE_SELF).ru_maxrss * _scale > _cap:
                        sys.stderr.write("V6_MEMGUARD_KILL\n")
                        sys.stderr.flush()
                        os._exit(137)
                except Exception:
                    return
                _tm.sleep(0.02)
        _th.Thread(target=_guard, daemon=True).start()
        _SB["mem_guard"] = True
except Exception:
    _SB["mem_guard"] = False

# ── 自检模式：给父进程做探测（与真实执行**同源**，不写第二份逻辑）────
if "--selftest" in sys.argv:
    _probe = {"audit": _SB["audit"], "ok": False, "denied": list(_SB["denied"])}
    try:
        import math                                   # 冷 import 不许被误伤
        _f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_rw.tmp")
        open(_f, "w").write("ok"); os.remove(_f)      # 界线内读写不许被误伤
        try:
            open("/etc/hosts").read(4)                # 越界读**必须**被拒
            _probe["escaped"] = True
        except PermissionError:
            _probe["escaped"] = False
        _probe["ok"] = (_SB["audit"] and not _probe["escaped"]
                        and len(_SB["denied"]) >= 1)
    except Exception as _pe:
        _probe["error"] = f"{type(_pe).__name__}: {_pe}"
    print(json.dumps(_probe))
    sys.exit(0)

src = sys.stdin.read()
payload = json.loads(open(sys.argv[1], encoding="utf-8").read())
tests = payload["tests"]
_pkg = payload.get("pkg")
err = None
#: ⛔ `raises` 的取值是**受控词表**（内建异常名），绝不用 eval 把它解析成
#:    类型 —— 那是把不可信数据当代码执行。表外的值一律判失败，
#:    ⛔ 不许静默降级成 truthy 检查（那会把它变成另一种判据）。
import builtins as _bi
import types as _ty
_EXC_TABLE = {n: v for n, v in vars(_bi).items()
              if isinstance(v, type) and issubclass(v, BaseException)}

_PNAME = ""                          #: 整包装载时的包名（`_pkg_getattr` 用）

def _mkmod(full, pname):
    m = _ty.ModuleType(full)
    m.__package__ = pname
    m.__path__ = []                  #: 让 `from . import x` 有父包可查
    return m

def _pkg_getattr(_n):
    """⛔ 父包属性兜底（PEP 562）。

    真实的 import 系统在加载子模块后会把它**设成父包的属性**，而我们手工
    `sys.modules[full] = m` **不会** ⇒ `from . import _config` / `from attr
    import _config` 会报 `cannot import name '_config'`（实测 attrs 25 个
    里 23 个卡在这里）。这里按名从 `sys.modules` 回捞，找不到就照常抛
    AttributeError（⛔ 不许返回 None 之类的假对象 —— 那会把"缺模块"变成
    "属性是空"，更难查）。
    """
    _m = sys.modules.get(_PNAME + "." + _n)
    if _m is None:
        raise AttributeError(f"module {_PNAME!r} has no attribute {_n!r}")
    return _m

try:
    if _pkg:
        #: ── 整包装载（README 164）────────────────────────────────────
        #: 默认路径把源码当 `task.py` **单独 exec** ⇒ 没有父包 ⇒ 任何
        #: 包内相对导入（`from .recipes import ...`）都炸
        #: `ImportError: attempted relative import with no known parent
        #: package`。实测正常的 Python 包仓库 92% 卡在这一步（连门都进
        #: 不去），而 boltons 恰好不用相对导入 ⇒ 才有了那个 5%。
        #:
        #: ⛔ 边界**没变**：这里的每个字节都来自 payload 里调用方给的
        #:    dict，runner 一行文件系统都不读、不联网、不 import 仓库外
        #:    的东西。装载面变大的是"同一批不可信源码内部能否互相引用"。
        _pname, _mod = _pkg["name"], _pkg["module"]
        _PNAME = _pname
        _parent = sys.modules.get(_pname) or _mkmod(_pname, _pname)
        sys.modules[_pname] = _parent
        _parent.__getattr__ = _pkg_getattr   #: `from . import x` 的属性回捞
        _mods = dict(_pkg.get("modules") or {})
        _init = _mods.pop("", None)          #: `__init__` **最后**装

        #: ⓵ 同包模块（不含 `__init__`）：被测模块可能 `from .x import y`
        for _rel, _msrc in _mods.items():
            if _rel == _mod:
                continue                     #: 被测模块自己由 stdin 给
            _full = f"{_pname}.{_rel}"
            _m = sys.modules.get(_full) or _mkmod(_full, _pname)
            sys.modules[_full] = _m
            #: ⛔ 绑成父包属性：手工注册进 `sys.modules` 不会自动绑，
            #:    而 `from . import x` 走的是 getattr。
            setattr(_parent, _rel.split(".")[0], _m)
            exec(compile(_msrc, _full.replace(".", "/") + ".py", "exec"),
                 _m.__dict__)
        #: ⓶ 被测模块：**先注册再 exec** —— 注册在前是为了让 `__init__`
        #:    里的 `from .<被测> import *` 能找到它（实测包都这么写）。
        _self = _mkmod(f"{_pname}.{_mod}", _pname)
        sys.modules[f"{_pname}.{_mod}"] = _self
        setattr(_parent, _mod, _self)
        ns = _self.__dict__
        exec(compile(src, f"{_pname}/{_mod}.py", "exec"), ns)
        #: ⓷ `__init__`：放最后，因为它通常要 import 包内其它成员
        if _init is not None:
            exec(compile(_init, f"{_pname}/__init__.py", "exec"),
                 _parent.__dict__)
    else:
        ns = {"__name__": "task"}
        exec(compile(src, "task.py", "exec"), ns)
    #: ── 多步判据形态（r136 / §207）：注入测试 setup prelude ─────────────
    #: 被测模块只由 stdin 的 src 建立 ns；测试里的 setup 对象（如
    #: `g = daterange(...)`）从来不在其中 ⇒ call 保留引用会 NameError、
    #: 内联构造器会每次新建（§172 机械成因）。唯一出路：把 setup 语句
    #: 单独作为 prelude 在 exec(src) 后 exec 进**同一 ns**，多步判据才能
    #: 在同一对象上连续求值（第 n 次）。⛔ 放在 try 级别、if/else 之后 ⇒
    #: 包/非包两种装载都生效；⛔ prelude 异常落进 err ⇒ 走 import-failed
    #: 记账，不静默（R1 边界：审计 hook 已装，prelude 越界同样被拦）。
    #: prelude 由调用方随 tests 传入，老路径不含该键 ⇒ 字节不变。
    for _pk, _pv in (payload.get("prelude") or {}).items():
        exec(compile(_pv, f"prelude::{_pk}", "exec"), ns)
except Exception:
    err = traceback.format_exc()
out = []
for t in tests:
    name = t.get("name", "?")
    if err:
        out.append({"name": name, "passed": False, "why": "import",
                    "evidence": "import-failed: " + err[:200]})
        continue
    try:
        fn = ns.get(t["call"])
        args = t.get("args", [])
        kwargs = t.get("kwargs", {})
        _go = ((lambda: fn(*args, **kwargs)) if callable(fn)
               else (lambda: eval(t["call"], ns)))
        if "raises" in t:
            #: ⛔ 判据形态第三支：**期望抛出指定异常**（2026-10-26）。
            #:    边界条件类 bug 大量用异常表达 F2P（`pytest.raises` /
            #:    `with raises(...)`），而原来只有 `expect`（返回值相等）
            #:    与 truthy 两支 ⇒ 这类真实 bug **进不了判据**（README 153
            #:    记的三道门里的"判据门"）。
            #:
            #: ⛔⛔ `why` 的归属决定这道题是**强题还是弱题**（见
            #:    `classify_failure`：behavior=真 bug / crash=会吹胖读数）：
            #:       抛对了         ⇒ behavior
            #:       **该抛没抛**   ⇒ mismatch ⇒ 归 behavior ⇒ **强题**
            #:                        （函数跑完了，只是"该抛没抛"，
            #:                        不是崩溃 —— 这才是我们要的题）
            #:       抛了别种类型   ⇒ raise    ⇒ 归 crash（弱题）
            #:    ⛔ 不新增第四类 why：三类口径是**尺子**，为迁就新功能改
            #:    尺子会让既有读数不可比（第 83 条）。
            _want = t["raises"]
            _cls = _EXC_TABLE.get(_want) if isinstance(_want, str) else None
            if _cls is None:
                out.append({"name": name, "passed": False, "why": "mismatch",
                            "evidence": f"bad raises spec: {_want!r}"})
                continue
            _match = t.get("match")   #: match= 形态（r136 / §171 f5f5cd8）
            try:
                _go()
            except _cls as _e:
                ok, why = True, "behavior"
                ev = f"raised={_want}"
                if _match is not None:
                    #: ⛔ 异常**消息**必须匹配正则 pattern（§171 的形态缺口：
                    #:    现有形态只判异常类型，拿不到 `pytest.raises(
                    #:    ..., match='...')` 的鉴别力）。⛔ pattern 是数据
                    #:    （re.search），绝不 eval 成代码。⛔ 非字符串 /
                    #:    非法正则 ⇒ mismatch（表外值不静默降级）；消息
                    #:    不匹配 ⇒ mismatch ⇒ 归 behavior（强题，非 crash）。
                    #:    不新增第四类 why（三类口径是尺子，第 83 条）。
                    if not isinstance(_match, str):
                        ok, why = False, "mismatch"
                        ev = f"bad match spec: {_match!r}"
                    else:
                        try:
                            _hit = re.search(_match, str(_e))
                        except re.error as _re:
                            ok, why = False, "mismatch"
                            ev = f"bad match regex: {_re}"
                        else:
                            ok = bool(_hit)
                            why = "behavior" if ok else "mismatch"
                            ev = (f"raised={_want} match={_match!r} "
                                  f"hit={ok} msg={str(_e)[:80]!r}")
            except BaseException as _e:
                ok, why = False, "raise"
                ev = f"raised={type(_e).__name__} expect={_want}"
            else:
                ok, why = False, "mismatch"
                ev = f"no raise expect={_want}"
        else:
            got = _go()
            if "expect" in t:
                ok = (got == t["expect"])
                ev = f"got={got!r} expect={t['expect']!r}"
            else:
                ok = bool(got)
                ev = f"got={got!r} (truthy check)"
            why = "behavior" if ok else "mismatch"
        #: ⛔ `why` 由**产出方**写死，下游不许靠解析 evidence 文案去猜
        #:    （那是两套逻辑：文案一改，分类就静默错位 —— 与 BFS/DFS
        #:    错位同一个病）。见 `classify_failure`。
        out.append({"name": name, "passed": bool(ok), "evidence": ev,
                    "why": why})
    except Exception:
        out.append({"name": name, "passed": False, "why": "raise",
                    "evidence": traceback.format_exc().splitlines()[-1][:200]})
print(json.dumps({"results": out, "import_error": err, "sandbox": _SB}))
'''


@dataclass(frozen=True)
class Environment:
    """一个共享执行环境 = 源码 + 测试集 + 元信息。"""
    env_id: str
    source: str
    tests: Tuple[Dict[str, Any], ...]
    note: str = ""

    @property
    def fingerprint(self) -> str:
        #: 🟠 修复三：`[:16]` → `[:32]` —— 与 `genome._ID_PREFIX` 同值。
        #:    `env_fingerprint` 是"两轮口径是否相同"的对比锚点，寻址键
        #:    不能用 64 位（append-only 账本会长期碰撞）。
        return content_hash({"env_id": self.env_id, "source": self.source,
                             "tests": list(self.tests)})[:_ID_PREFIX]

    @staticmethod
    def from_dir(root: str | Path, env_id: str = "") -> "Environment":
        """从目录构建：读 `task.py` + `tests.json`。

        ⛔ `env_id` 默认为 `root.name`：若两个不同 root 下恰好有同名目录
            （`tasks/a/textscore` 与 `tasks/b/textscore`），`env_id` 相同
            ⇒ 日志/账本里"env_id=textscore"无法区分是哪一个 root。
            ⛔ 但 `Environment.fingerprint` 已经含 `source` + `tests`
            ⇒ 只要内容不同，指纹就不同，下游按指纹对齐的判定**不受影响**。
            ⛔ **不做默认改写**（如 `parent/name`）：会破坏既有 harness_id
            与冻结基线的可比性。需要跨 root 唯一标识时，调用方**显式**传
            `env_id`。
        """
        root = Path(root)
        src = (root / "task.py").read_text(encoding="utf-8")
        #: r152 默认并入建卷：多步 env 用 tests.jsonl（扫描面外，避免
        #: 新增 *.json 撞 coverage_scripts=0.0227 钉死——r146 同坑）。
        #: ⛔ 只加一条显式优先分支：老 env 只有 tests.json ⇒ 逐字不变；
        #:    两者并存时 jsonl 优先（新口径显式、可分辨）。
        _tests_jsonl = root / "tests.jsonl"
        _tests_file = (_tests_jsonl if _tests_jsonl.is_file()
                       else root / "tests.json")
        tests = json.loads(_tests_file.read_text(encoding="utf-8"))
        top_prelude: Dict[str, str] = {}
        if isinstance(tests, dict):
            top_prelude = tests.get("prelude") or {}
            tests = tests.get("tests", [])
        #: r147 消费链：tests.json **顶层** prelude → 下沉进每条 test 的
        #: `prelude` 键（runner 只在 payload 顶层读 setup，而 score_source
        #: 只拿到 `tests` 数组 —— 两处口径不同源，故在此处统一）。
        #: ⛔ 只加键不覆盖：test 自带 prelude（更细粒度 setup）优先，
        #:    老 env（14 份 tests.json 无顶层 prelude）逐字零漂移。
        if top_prelude:
            _merged = []
            for _t in tests:
                _tc = dict(_t)
                if isinstance(_tc.get("prelude"), dict) and _tc["prelude"]:
                    pass                     #: test 自带 ⇒ 优先，不覆盖
                else:
                    _tc["prelude"] = dict(top_prelude)
                _merged.append(_tc)
            tests = _merged
        return Environment(env_id=env_id or root.name, source=src,
                           tests=tuple(tests), note=str(root))

    def to_dict(self, include_source: bool = True) -> Dict[str, Any]:
        return {
            "env_id": self.env_id,
            "fingerprint": self.fingerprint,
            "tests": [dict(t) for t in self.tests],
            "source": self.source if include_source else "",
            "note": self.note,
        }


@dataclass
class ExecResult:
    """一次沙箱执行的原始结果（还不是 Verdict）。"""
    results: List[Dict[str, Any]] = field(default_factory=list)
    import_error: str = ""
    rc: int = -1
    cost_s: float = 0.0
    stdout: str = ""
    stderr: str = ""
    #: 沙箱实际生效情况。⛔ "有沙箱"和"沙箱生效了"是两件事 ——
    #: 这个字段让调用方能分辨，避免把降级当成隔离（V5：绝不静默降级）。
    sandbox: Dict[str, Any] = field(default_factory=dict)

    @property
    def n_passed(self) -> int:
        return sum(1 for r in self.results if r.get("passed"))


# ──────────────────────────────────────────────────────────────────
# 沙箱：进程层加固（跨平台 / 零依赖 / 可实测）
# ──────────────────────────────────────────────────────────────────
# ⛔ 2026-10-13 实测（scripts/probe_sandbox_audit.py）：原来的
#    `subprocess.run(timeout=, cwd=临时目录)` 不是隔离，7 项里 5 项未拦住：
#      · 宿主的 **181 个环境变量全被继承**，其中含 PYAUTOL_VAULT_KEY、
#        TAVILY_API_KEY、WORKBUDDY_PAC_RPC_TOKEN 等**真实密钥**；
#      · 能读 /etc/hosts、能写 /tmp、能 fork 子进程；
#      · 20 MB 输出被 capture_output **全量读进内存**。
#    只有 timeout 对 CPU/内存有效 —— 那条是"超时兜底"，不是隔离。
#    而这里执行的是**合成/模型产出的不可信代码**，所以这是真缺口。

#: 子进程 env **白名单**。⛔ 除这几项外**一律不继承**。
_SAFE_ENV_KEYS = ("PATH", "LANG", "LC_ALL", "TZ")

#: 输出上限（字节）。⛔ 不加会 OOM：实测单次 20 MB 全量进内存。
MAX_OUTPUT_BYTES = 4 * 1024 * 1024

#: 地址空间上限（字节）。Python 解释器启动约需 20–80 MB。
RLIMIT_AS_BYTES = 1024 * 1024 * 1024

#: 单文件写入上限（字节）。
RLIMIT_FSIZE_BYTES = 32 * 1024 * 1024

#: 内存上限（字节）。⛔ 在 macOS 上**不是**靠 rlimit 生效的（AS/DATA/RSS
#: 三条全拒，见 `_child_limits`），而是靠进程内守卫 + 父进程看门狗。
MEM_CAP_BYTES = 256 * 1024 * 1024

#: audit hook 拦的**路径类**事件（越界即拒）。
_AUDIT_PATH_EVENTS = (
    "open", "os.open", "os.remove", "os.rename", "os.rmdir", "os.mkdir",
    "os.makedirs", "os.listdir", "os.scandir", "os.chdir", "os.link",
    "os.symlink", "os.readlink", "os.stat", "os.lstat", "os.chmod",
    "os.truncate", "os.utime", "os.access", "shutil.copyfile",
    "shutil.copytree", "shutil.move", "shutil.rmtree",
)
#: audit hook **一律拒绝**的事件（沙箱里不该起进程、不该联网、
#: 不该加载原生库）。
#:
#: ⛔⛔ ctypes 这一段是 2026-10-14 补的（`scripts/probe_boundary_audit.py`
#:    A6 实测）。补它之前，`os.system` / `subprocess` / `socket` 全被拦着，
#:    而 `ctypes.CDLL(None)`、`ctypes.CDLL('/usr/lib/libSystem.B.dylib')`、
#:    `ctypes.util.find_library('c')` **三种方式全部成功**，且 `denied=[]`。
#:    也就是说：Python 层的限制一应俱全，而**原生 syscall 通道是敞开的**
#:    —— 不可信代码只要 `dlopen` 一下，前面拦的所有东西都可以绕过。
#:    这是"沙箱"这个词最容易被高估的地方：拦住了 Python 侧的入口，
#:    不等于拦住了进程能做的事。
#:
#:    CPython 3.13 实测到的事件名只有这三个（`ctypes.dlopen` 由 CDLL 触发，
#:    `ctypes.dlsym` 由取符号触发）—— ⛔ 别照抄文档猜事件名，要实测。
_AUDIT_DENY_EVENTS = (
    "os.system", "os.exec", "os.execv", "os.execve", "os.execvp",
    "os.execvpe", "os.spawn", "os.spawnv", "os.spawnve", "os.posix_spawn",
    "os.fork", "os.forkpty", "subprocess.Popen", "os.popen",
    "socket.connect", "socket.bind", "socket.create_connection",
    #: 原生 syscall 通道（见上）：加载库 / 解析符号 / 造可写原生缓冲区
    "ctypes.dlopen", "ctypes.dlsym", "ctypes.create_string_buffer",
    #: ⛔ `resource.setrlimit`：被测代码可以改 rlimit ⇒ 拆掉我们自己的
    #:    限制（超时/写盘/描述符）。实测它**不是**靠 `import resource`
    #:    拦得住的 —— runner 自己要用 resource 做内存守卫，早已把它
    #:    装进 `sys.modules`，而 CPython 只对**首次加载**发 `import`
    #:    事件 ⇒ 模块黑名单对它无效（实测 `import resource` 仍 n_passed=1）。
    #:    ⇒ 改拦**动作**：`setrlimit` 拒、`getrlimit` 放行（只读不改，
    #:    零误伤）。事件名同样是实测出来的。
    "resource.setrlimit",
)

#: audit hook 拦的**原生扩展模块名**（`import` 事件的 `args[0]`）。
#:
#: ⛔⛔ 这是 §5.6 「原生扩展不受 audit 管辖」的补法（2026-10-14 · r28）。
#:    `ctypes.dlopen` 只拦**加载**这一步；而 CPython 里相当一部分能力是
#:    import 一个 C 扩展就直接拿到手的，中间根本没有 `dlopen` 事件
#:    （实测：`import mmap` / `fcntl` / `termios` / `pty` 都只发 `import`）。
#:    ⇒ 只堵 dlopen 等于堵了正门、留着侧门。
#:
#: ⛔ 模块名是**实测**出来的（addaudithook 打印 `import` 事件的 args[0]），
#:    不是照着文档猜。⛔ 每个名字都必须能回答"不拦会怎样"：
#:      mmap      —— 映射可执行内存 / 绕过文件读写审计直接改磁盘
#:      fcntl     —— ioctl / 文件锁，能碰文件描述符底层
#:      termios/tty/pty —— 夺终端、起伪终端会话（pty 能开 shell）
#:      syslog    —— 往系统日志写（带外通道）
#:      signal    —— 改信号处置，能让父进程的 kill 失效
#:
#: ⛔ `resource` **刻意不在这里**：实测拦不住（runner 自用在先，
#:    `sys.modules` 已有 ⇒ 不再发 `import` 事件）。它的真闸是事件级
#:    `resource.setrlimit`（见 `_AUDIT_DENY_EVENTS`）—— 拦动作比拦
#:    模块更准，而且 `getrlimit` 仍能读 ⇒ 零误伤。
#:    把拦不住的条目留在黑名单里就是**假仪表**（看着有，实际没有）。
#:      _posixsubprocess / _subprocess —— subprocess 的底层入口
#:      ctypes / _ctypes / ctypes.util —— 原生 syscall（dlopen 之外的路径）
#:      curses / readline —— 终端与历史文件（readline 会写 ~/.python_history）
_AUDIT_DENY_MODULES = (
    "ctypes", "_ctypes", "ctypes.util", "mmap", "fcntl", "termios",
    "tty", "pty", "syslog", "signal", "_posixsubprocess",
    "_subprocess", "_curses", "curses", "readline",
    #: ⛔ `subprocess` 单独列出是**为了记账可读**，不是因为它拦不住：
    #:    它本来就撞 `signal` / `_posixsubprocess`。但不列它，观测侧看到的
    #:    是 `import:signal` —— 看着像"想装信号处理器"，实际是"想 fork
    #:    子进程"。归因错位会让排障方向全反（V5 反复栽的同一条）。
    "subprocess",
)


def build_child_env(workdir: str) -> Dict[str, str]:
    """构造子进程的**最小**环境。

    ⛔ 为什么必须做：子进程执行的是不可信代码，而继承宿主 env 会把
       API key / vault key 直接递到它手上（实测 181 个变量，含真密钥）。
       "代码看起来只是在算分"不构成理由 —— 判据只看它**能不能**读到。

    ⛔ 为什么是白名单不是黑名单：黑名单拦不住没见过的名字
       （`WORKBUDDY_PAC_RPC_TOKEN` 这种前缀根本猜不到）。
    """
    env = {k: os.environ[k] for k in _SAFE_ENV_KEYS if k in os.environ}
    env.update({
        "HOME": workdir,
        "TMPDIR": workdir,
        "PYTHONHASHSEED": "0",          # 可复现（hash 随机化会让结果漂移）
        #: 🔵 修复十三：原版 `PYTHONDONTWRITEBYTECODE` 在字面量里**写了两次**
        #:    （字典字面量里重复键，最后一个生效）。去掉重复。
        "PYTHONDONTWRITEBYTECODE": "1",  # 不往磁盘写 .pyc
        "PYTHONNOUSERSITE": "1",        # 不加载用户 site-packages
    })
    env.pop("PYTHONPATH", None)         # ⛔ 路径注入的口子，必须掐掉
    env.pop("PYTHONSTARTUP", None)
    return env


def _child_limits(timeout: float, report_path: str) -> Any:
    """子进程的资源上限（在 fork 后、exec 前执行）+ **实测报告**。

    ⛔⛔ 为什么必须有 `report_path`：setrlimit 会**静默失败**。
       2026-10-13 实测 macOS 上 `RLIMIT_AS` 直接抛
       `ValueError: current limit exceeds maximum limit` —— 于是"限制内存"
       这条**根本没生效**，而调用方看到的 `sandbox.rlimits` 却写着 1 GB，
       看起来像一切都设好了。那是**假仪表**（V5 同款病）：
       声明了意图、没验证结果。所以这里把**每一条实际结果**写回文件，
       父进程读出来放进 `sandbox.rlimits_applied`，两者分开显示。

    ⛔ 刻意**不用** `RLIMIT_NPROC`：在 macOS 上它是 **per-uid** 语义，
       会把用户其它进程的计数一起算进去 ⇒ 一旦触发会误杀无关进程。
       限制"只能跑一个进程"这件事靠 OS 层沙箱，不靠这个。

    ⛔ `RLIMIT_CPU` 给 timeout 留缓冲：设得比 timeout 小会先触发
       SIGXCPU，让"超时"和"到点被杀"两种失败混成一种，看不出是哪个。

    ⛔ 整个函数**不许抛**：preexec_fn 抛异常会变成 `SubprocessError`
       让整次执行失败 ⇒ 沙箱问题反而把系统打挂。所以里外都包 try。
    """
    def _apply() -> None:
        import resource
        applied: Dict[str, Any] = {}
        cpu = int(max(1.0, float(timeout))) + 2
        for name, key, val in (
                ("as_bytes", getattr(resource, "RLIMIT_AS", None),
                 RLIMIT_AS_BYTES),
                # ⛔ 备用项：实测 macOS 上 AS / DATA / RSS **三个都**抛
                #    ValueError（宿主已限制，子进程收紧不了）。但在别的
                #    平台上 DATA 可能可用 ⇒ 两个都试，用 `applied` 看哪个
                #    真成了。⛔ 不许因为"AS 通常够用"就只写一条 ——
                #    那样在 AS 不可用的平台上等于没有内存限制。
                ("data_bytes", getattr(resource, "RLIMIT_DATA", None),
                 RLIMIT_AS_BYTES),
                ("fsize_bytes", getattr(resource, "RLIMIT_FSIZE", None),
                 RLIMIT_FSIZE_BYTES),
                ("cpu_s", getattr(resource, "RLIMIT_CPU", None), cpu),
                ("nofile", getattr(resource, "RLIMIT_NOFILE", None), 256),
        ):
            if key is None:
                applied[name] = "unsupported"
                continue
            try:
                resource.setrlimit(key, (val, val))
                applied[name] = True
            except Exception as e:  # noqa: BLE001 —— 记下来，不假装生效
                applied[name] = f"failed: {type(e).__name__}"
        try:
            fd = os.open(report_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                         0o600)
            try:
                os.write(fd, json.dumps(applied).encode("utf-8"))
            finally:
                os.close(fd)
        except Exception:  # noqa: BLE001
            pass

    return _apply


def _read_capped(path: Union[str, os.PathLike], cap: int) -> Tuple[str, bool]:
    """读文件但**最多** cap 字节，返回 (内容, 是否被截断)。

    ⛔ 截断必须**可见**：静默截断会让"输出巨大"伪装成"输出正常"，
       而解析失败时调用方会误以为是 runner 坏了。

    ⛔🟠 修复五：原版吞**所有** Exception 并返回 `("", False)` —— 会把
        `PermissionError` / `MemoryError` / `OSError` 伪装成"没有输出"。
        只吞 `FileNotFoundError`，其他异常如实抛。
    """
    try:
        with Path(path).open("rb") as f:
            data = f.read(cap + 1)
    except FileNotFoundError:
        return "", False
    if len(data) > cap:
        return data[:cap].decode("utf-8", "replace"), True
    return data.decode("utf-8", "replace"), False


def _sb_str(s: str) -> str:
    """Seatbelt profile 里的字符串字面量（转义，避免路径注入 profile）。

    🟡 修复九：原版只转义 `\\` 与 `"` —— 一个带**换行**的路径就能往
        profile 里注入新规则（`...\n(allow file-read* ...)`）。
        加 `\\n` / `\\r` 转义。
    """
    return '"' + (s.replace("\\", "\\\\")
                  .replace('"', '\\"')
                  .replace("\n", "\\n")
                  .replace("\r", "\\r")) + '"'


def _seatbelt_profile(workdir: str) -> str:
    """Seatbelt profile 的**唯一构造处**。

    🟠 修复四：`_os_sandbox_usable`（探测）与 `_os_sandbox_cmd`（真实调用）
        必须用**同一份** profile —— 原版两处各写一份，探测用的少一条
        `/private/tmp`。两条路径判定的"能不能用"就不在同一把尺子上：
        探测用更严格的 profile ⇒ 假阴性（真实可用但探测说不可用）
        ⇒ seatbelt 被**无谓关闭**。
    """
    return (
        "(version 1)\n"
        "(deny default)\n"
        "(allow process-exec)\n"
        "(allow process-fork)\n"
        "(allow signal (target self))\n"
        "(allow sysctl-read)\n"
        "(allow file-read* (subpath \"/usr/lib\"))\n"
        "(allow file-read* (subpath \"/usr/local\"))\n"
        "(allow file-read* (subpath \"/opt/homebrew\"))\n"
        "(allow file-read* (subpath \"/Library\"))\n"
        "(allow file-read* (subpath \"/System/Library\"))\n"
        "(allow file-read* (subpath \"/private/tmp\"))\n"
        f"(allow file-read* (subpath {_sb_str(workdir)}))\n"
        f"(allow file-write* (subpath {_sb_str(workdir)}))\n"
    )


def _os_sandbox_cmd(workdir: str) -> Optional[Tuple[List[str], str]]:
    """探测 OS 层沙箱。**能用才返回**，不能返回 None（由调用方记账）。

    ⛔ 刻意做成探测式：2026-10-13 实测，macOS 的 `sandbox-exec` 在
       已沙箱化的宿主里连 `(deny default)` 都 `Operation not permitted`
       （`allow default` 却能跑）⇒ 它不是"没有"，是"这里收紧不了"。
       硬依赖它会让整个执行层在部分环境直接不可用 ⇒ 必须可降级。

    ⛔ 降级**不许静默**：调用方必须把 tier 写进结果并暴露到观测侧。
    """
    import shutil
    import platform

    if platform.system() == "Darwin":
        exe = shutil.which("sandbox-exec")
        if not exe:
            return None
        pf = Path(workdir) / "_sandbox.sb"
        try:
            #: 🟠 修复四：用共用的 `_seatbelt_profile` 构造 profile
            pf.write_text(_seatbelt_profile(workdir), encoding="utf-8")
        except Exception:  # noqa: BLE001
            return None
        # ⛔ **先自探测一次**：profile 在这个环境到底能不能 apply，
        #    只有真跑一次才知道（实测 deny default 在受限宿主里会失败）。
        #
        #    ⛔⛔ 2026-10-14（r28）：探测**必须缓存**。它要真起一个子进程
        #    （约 10ms~），而 `_os_sandbox_cmd` 被放进每次执行的热点路径
        #    ⇒ 每次跑测试 / 每次 UCI 调用都白搭一个子进程。
        #    可用性只取决于"这台机器上 seatbelt 能不能 apply"，
        #    **与 workdir 无关** ⇒ 可以全局缓存；变的是 profile 路径。
        ok, why = _os_sandbox_usable(exe)
        if not ok:
            return None
        del why
        return [exe, "-f", str(pf)], "seatbelt"
    # Linux：bwrap / unshare 存在才用（同样的探测式接入）
    for name, tmpl in (("bwrap", None), ("unshare", None)):
        exe = shutil.which(name)
        if not exe or tmpl is not None:
            continue
        return None  # ⛔ 未实测过 ⇒ 不启用（不声明没验证过的隔离）
    return None


#: OS 层沙箱**可用性**的探测缓存（2026-10-14 · r28）。
#: ⛔ 只缓存"能不能用"，**不缓存**命令 —— 命令里含 workdir 相关的
#:    profile 路径，跨目录复用会把别处的目录写进 profile（越权）。
_OSB_USABLE: Dict[str, Any] = {}


def _os_sandbox_usable(exe: str) -> Tuple[bool, str]:
    """探测 seatbelt 在这台机器上能不能真正 apply。**结果全局缓存**。

    ⛔ 为什么值得单独抽出来：可用性是**机器级**属性（与 workdir 无关），
       而探测本身要起一个子进程。放进每次执行的热点路径却不缓存
       ⇒ 每次跑测试都白搭一个子进程。
    ⛔ 缓存的是**结论**不是命令：命令里的 profile 路径与 workdir 绑定，
       跨目录复用等于把别处的目录写进 profile（越权）。
    ⛔ 仍然返回"为什么不可用"，不许空串 —— 调用方要能区分
       "探测过确实没有" 与 "根本没探测"。
    """
    if "ok" in _OSB_USABLE and _OSB_USABLE.get("exe") == exe:
        return bool(_OSB_USABLE["ok"]), str(_OSB_USABLE.get("why", ""))
    ok, why = False, ""
    try:
        #: ⛔ 必须用**与真实调用同形态**的 profile 来探测，不能图省事用
        #:    `(deny default)`：那个连 Python 自己的标准库都读不了 ⇒
        #:    必然失败 ⇒ 会永远把 seatbelt 判成不可用（假的"没有"）。
        #:    判"能用"和判"不能用"用的是同一把尺子，才叫探测。
        #:    🟠 修复四：profile 从 `_seatbelt_profile` 取，与真实调用同源。
        with tempfile.TemporaryDirectory(prefix="v6osb_") as td:
            pf = Path(td) / "_probe.sb"
            pf.write_text(_seatbelt_profile(td), encoding="utf-8")
            chk = subprocess.run([exe, "-f", str(pf), PY, "-c", "print(1)"],
                                 capture_output=True, text=True, timeout=10)
        if chk.returncode != 0 or "1" not in (chk.stdout or ""):
            why = (f"自探测失败（rc={chk.returncode}）："
                   f"{(chk.stderr or '').strip()[:120]}")
        else:
            ok = True
    except Exception as ex:                             # noqa: BLE001
        why = f"自探测抛异常：{type(ex).__name__}"
    _OSB_USABLE.update({"ok": ok, "why": why, "exe": exe})
    return ok, why


_AUDIT_PROBE: Dict[str, Any] = {}


def _audit_allowed_paths(workdir: str) -> List[str]:
    """audit hook 的**白名单**：界线内 = 工作目录 + Python 运行时。

    ⛔ 为什么必须有 `sys.prefix` / `sys.exec_prefix`：装了 hook 之后
       **冷 import 也会触发 open 事件**（要读 .py 源文件）。只放行工作
       目录的话，被测代码 `import math` 就会被拒 ⇒ 沙箱把自己要执行的代码
       一起拒了（实测：放行 stdlib 后冷 import 零误伤）。
    ⛔⛔ 为什么还必须有 `sys.base_prefix` / `base_exec_prefix`（r61 实测）：
       在 **venv** 里 `sys.prefix` 是 venv 目录，而 **stdlib 在
       `sys.base_prefix`**（解释器本体）—— 只放行前者，等于在"正常安装"
       的形态下把 stdlib 关在门外。实测后果：`pip install` 出来的包
       （必然跑在 venv 里）执行任何需要**冷 import** 的任务都报
       `PermissionError: V6_SANDBOX_DENY:open`，而错误信息还被同一道
       机制掩盖成了 `traceback.format_exc()` 里的二次拒绝 ——
       看起来是"任务写错了"，实际是沙箱配置漏了一个前缀。
       ⛔ 它在仓库里永远测不出来：仓库直接用解释器本体跑，两个 prefix
       恰好相等 ⇒ 这条分支**只**在安装态暴露。
    ⛔ `/dev/null` 与 `/dev/urandom`：子进程的 stdout/stderr 与随机源。
    """
    out = [os.path.realpath(workdir)]
    seen = set(out)
    for p in (getattr(sys, "prefix", ""), getattr(sys, "exec_prefix", ""),
              getattr(sys, "base_prefix", ""), getattr(sys, "base_exec_prefix", "")):
        if not p:
            continue
        rp = os.path.realpath(p)
        #: ⛔ 去重：非 venv 时四个值全是同一个目录（写四遍只会让
        #:    白名单看起来比实际更宽，掩盖真正缺的那一项）。
        if rp not in seen:
            seen.add(rp)
            out.append(rp)
    for p in ("/dev/null", "/dev/urandom", "/dev/zero"):
        out.append(p)
    return out


def _probe_audit(workdir: str) -> bool:
    """**实测** audit hook 在这个环境能不能用（能用才启用）。

    ⛔ 与真实执行**同源**：跑的是同一份 `_RUNNER` 的 `--selftest` 分支，
       不是另外写一段探测代码 —— 另写一份就会在"哪些事件被拦"上漂移，
       探测通过而真实执行误伤（或反之）。
    ⛔ 结果缓存：每次执行都探测会把成本翻倍。
    """
    key = "ok"
    if key in _AUDIT_PROBE:
        return bool(_AUDIT_PROBE[key])
    with tempfile.TemporaryDirectory(prefix="v6audit_") as td:
        cfg = Path(td) / "sb.json"
        cfg.write_text(json.dumps({
            "allow": _audit_allowed_paths(td),
            "path_events": list(_AUDIT_PATH_EVENTS),
            "deny_events": list(_AUDIT_DENY_EVENTS),
            "deny_modules": list(_AUDIT_DENY_MODULES),
            "mem_cap_bytes": 0,
        }), encoding="utf-8")
        runner = Path(td) / "runner.py"
        runner.write_text(_RUNNER, encoding="utf-8")
        try:
            p = subprocess.run([PY, str(runner), str(cfg), str(cfg),
                                "--selftest"],
                               capture_output=True, text=True, timeout=20,
                               cwd=td, env=build_child_env(td))
            data = json.loads((p.stdout or "{}").strip().splitlines()[-1])
            ok = bool(data.get("ok"))
        except Exception:  # noqa: BLE001
            data, ok = {"error": "probe-failed"}, False
    _AUDIT_PROBE[key] = ok
    _AUDIT_PROBE["detail"] = data
    return ok


def _ps_rss_kb(pid: int) -> Optional[int]:
    """读某个**运行中**进程的 RSS（KB）。不可用返回 None（不许猜）。

    ⛔ macOS 没有 /proc；`resource.getrusage(RUSAGE_CHILDREN)` 只统计
       **已终止**的子进程 ⇒ 对"正在吃内存"的那个进程拿不到数。
    """
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)],
                             capture_output=True, text=True, timeout=5)
        if out.returncode != 0:
            return None
        return int((out.stdout or "").strip().split()[0])
    except Exception:  # noqa: BLE001
        return None


def _mem_watchdog(proc: Any, cap_bytes: int, stop: Dict[str, bool],
                  report: Dict[str, Any]) -> None:
    """父进程侧内存看门狗：进程内守卫被卡住时（例如 C 扩展不释放 GIL，
    守护线程没机会跑）**外面**还能砍一刀。

    ⛔ 这层是**补充不是替代**：进程内守卫不依赖 ps、响应更快；看门狗能在
       子进程完全不配合时兜底。两层都记账，缺哪一层外部都看得见。

    🟡 修复七：轮询间隔从 **0.2s 改 1.0s** —— 每次 `ps` 都是一个子进程；
       10s 执行 spawn 50 个 `ps`，合成任务会跑成百上千次 ⇒ 数万个 `ps`。
       内存杀进程对秒级执行不敏感，1s 就够。
    """
    cap_kb = cap_bytes // 1024
    peak = 0
    while not stop.get("stop"):
        rss = _ps_rss_kb(getattr(proc, "pid", 0) or 0)
        if rss is None:
            report["watchdog_usable"] = False
            return
        report["watchdog_usable"] = True
        peak = max(peak, rss)
        report["peak_rss_kb"] = peak
        if rss > cap_kb:
            report["killed"] = True
            report["peak_rss_kb"] = rss
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
            return
        time.sleep(1.0)


def run_in_sandbox(source: str, tests: List[Dict[str, Any]],
                   timeout: float = 10.0,
                   pkg: Optional[Dict[str, Any]] = None,
                   prelude: Optional[Dict[str, str]] = None) -> ExecResult:
    """跑一次测试。**不做判断**，只报事实。

    ⛔ 崩溃/超时都被如实记账（rc / stderr），绝不返回"通过"。

    `pkg`（可选，README 164）—— 让被测模块以**包成员**身份装载，从而
    支持包内相对导入。形态 `{"name": 包名, "module": 模块名,
    "modules": {相对名: 源码}}`，`modules` 里 `""` 键 = 包 `__init__`。

    ⛔ **默认 None ⇒ 与加这个参数之前一字不差**（单文件 `task.py` 路径）。
    ⛔ 隔离边界**不因传了 pkg 而削弱**：源码仍全部来自调用方传入的
       dict，runner 不读文件系统、不联网；变的只是"这批源码内部能否
       互相 import"。传了 pkg 也一样跑在同一层沙箱里（`sandbox` 字段
       照常逐级记账）。

    ⛔ 隔离分两层，**两层都要如实记账**（`ExecResult.sandbox`）：

        process  —— 跨平台、零依赖、本函数**总是**生效：
                    净化 env（不继承宿主密钥）+ rlimit（内存/写文件/CPU/
                    文件描述符）+ 输出按字节封顶。
        seatbelt —— macOS `sandbox-exec`，**探测式**接入：本函数会先跑一次
                    自探测，失败就**不启用**（实测在已沙箱化的宿主里
                    `deny default` 一律 `Operation not permitted`）。
                    ⛔ 它不生效时**不许静默** —— tier 会落到 `process`
                    并写入结果，让调用方与观测侧看得见。

    ⛔ 注意 `process` 这一层**拦不住文件系统越界**（读 /etc/hosts、
       写 /tmp 仍然可能）。这是诚实的边界，不是"已隔离"；想堵住它
       必须靠 OS 层，而 OS 层在部分环境用不了 —— 所以边界写在这里。

    `prelude`（可选，r136 / §207 多步判据）：`{绑定名: setup 语句源码}`，
    在被测源码 exec 之后、跑判据之前 exec 进**同一 ns**，使多步判据能
    在同一对象上连续求值（第 n 次）。⛔ 默认 None ⇒ 老路径 spec 字节不变。
    ⛔ 内容视为**可信 setup**（来自测试源码的 `name=rhs` 绑定），不是被测
    代码；它同样跑在 audit hook 之下，越界会被拦（R1 边界）。
    """
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="v6env_") as td:
        spec = Path(td) / "tests.json"
        runner = Path(td) / "runner.py"
        #: ⛔ `pkg` **只在传了的时候**写进 payload ⇒ 老路径的 spec 字节不变。
        _pl: Dict[str, Any] = {"tests": tests}
        if pkg:
            _pl["pkg"] = pkg
        #: ⛔ `prelude` 同理：仅非空才写 ⇒ 不含多步判据的老路径 spec 字节
        #:    一字不变（第 81 条：默认不引入新键，避免误伤历史对拍）。
        if prelude:
            _pl["prelude"] = prelude
        spec.write_text(json.dumps(_pl), encoding="utf-8")
        runner.write_text(_RUNNER, encoding="utf-8")

        osb = _os_sandbox_cmd(td)
        #: audit 层：**探测式**接入（能用才用，不能用就记账降级，不静默）
        audit_ok = _probe_audit(td)
        sb_cfg = Path(td) / "_sandbox.json"
        sb_cfg.write_text(json.dumps({
            "allow": _audit_allowed_paths(td) if audit_ok else [],
            "path_events": list(_AUDIT_PATH_EVENTS) if audit_ok else [],
            "deny_events": list(_AUDIT_DENY_EVENTS) if audit_ok else [],
            "deny_modules": list(_AUDIT_DENY_MODULES) if audit_ok else [],
            "mem_cap_bytes": int(MEM_CAP_BYTES),
        }), encoding="utf-8")
        cmd = (osb[0] if osb else []) + [PY, str(runner), str(spec),
                                         str(sb_cfg)]
        sandbox: Dict[str, Any] = {
            "tier": "seatbelt" if osb else "process",
            "os_sandbox": (osb[1] if osb else None),
            "env_purged": True,
            #: ⛔ `os_isolated` 与 `fs_isolated` **必须分成两个字段**：
            #:    2026-10-13 加了 audit 层之后，文件系统隔离不再只有 OS 层
            #:    一条路。合成一个 `fs_isolated = bool(osb)` 会把真正生效的
            #:    audit 层说成不存在（假仪表）；而继续让 `fs_isolated` 跟着
            #:    tier 走又会让"OS 层没拿到"这件事消失。
            #:    ⇒ `os_isolated` = OS 层是否生效；`fs_isolated` = **能力**
            #:      （OS 层或 audit 层任一生效），且它的真假由 G 组的实测盯。
            "os_isolated": bool(osb),
            "fs_isolated": bool(osb) or bool(audit_ok),
            "fs_audit": bool(audit_ok),
            "rlimits": {"as_bytes": RLIMIT_AS_BYTES,
                        "data_bytes": RLIMIT_AS_BYTES,
                        "fsize_bytes": RLIMIT_FSIZE_BYTES,
                        "cpu_s": int(max(1.0, float(timeout))) + 2,
                        "nofile": 256},
            "mem_cap_bytes": int(MEM_CAP_BYTES),
        }

        out_f = Path(td) / "_out.txt"
        err_f = Path(td) / "_err.txt"
        rl_f = Path(td) / "_rlimit.json"
        # ⛔ 写文件而不是 `capture_output=True`：后者会把**全部**输出读进
        #    内存（实测 20 MB 一次），是 OOM 的口子。这里按字节封顶读取。
        try:
            with out_f.open("wb") as fo, err_f.open("wb") as fe:
                p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=fo,
                                     stderr=fe, cwd=td,
                                     env=build_child_env(td),
                                     preexec_fn=_child_limits(timeout,
                                                              str(rl_f)),
                                     close_fds=True)
                #: 内存看门狗（父进程侧）：进程内守卫之外的第二道。
                #: ⛔ 只在 ps 能用时才算"装上了"，不能用要记账（不许假装）。
                wd: Dict[str, Any] = {"watchdog_usable": False,
                                      "killed": False, "peak_rss_kb": 0}
                stop: Dict[str, bool] = {"stop": False}
                wd_th = threading.Thread(
                    target=_mem_watchdog,
                    args=(p, int(MEM_CAP_BYTES), stop, wd), daemon=True)
                wd_th.start()
                try:
                    p.communicate(input=source.encode("utf-8"),
                                  timeout=timeout)
                    rc = p.returncode
                except subprocess.TimeoutExpired:
                    p.kill()
                    try:
                        p.communicate(timeout=5)
                    except Exception:  # noqa: BLE001
                        pass
                    rc = 124
                finally:
                    stop["stop"] = True
        except Exception as e:  # noqa: BLE001
            return ExecResult(rc=1, cost_s=time.time() - t0,
                              stderr=f"{type(e).__name__}: {e}",
                              sandbox=sandbox)

        out, out_cut = _read_capped(out_f, MAX_OUTPUT_BYTES)
        err, err_cut = _read_capped(err_f, MAX_OUTPUT_BYTES)
        sandbox["output_truncated"] = bool(out_cut or err_cut)
        #: 父进程看门狗的**实测**结果（与进程内守卫分开记：两层缺一层都可见）
        sandbox["mem_watchdog"] = {
            "usable": bool(wd.get("watchdog_usable")),
            "killed": bool(wd.get("killed")),
            "peak_rss_kb": int(wd.get("peak_rss_kb") or 0),
        }
        if wd.get("killed"):
            rc = 137
            err = (err or "") + " | mem_watchdog_killed"
        #: ⛔ 被杀的进程**没有输出** ⇒ 子进程自报的那几个 applied 字段会是
        #:    None。别让 None 被读成"守卫没启用"（那是假仪表）：死法本身
        #:    就是证据，这里显式记一层"谁动的手"。
        #:
        #: 🟡 修复八：原版 unknown 分支把所有未归因的 rc==137 混成一类
        #:    （OS OOM killer / seatbelt deny / 其他信号）。加 sandbox_deny
        #:    分支 + 未归因时保留 stderr tail 供上游分析。
        if rc == 137:
            if wd.get("killed"):
                sandbox["mem_killed"] = "watchdog"
            elif "V6_MEMGUARD_KILL" in (err or ""):
                sandbox["mem_killed"] = "in_process_guard"
            elif "V6_SANDBOX_DENY" in (err or ""):
                sandbox["mem_killed"] = "sandbox_deny"
            else:
                sandbox["mem_killed"] = "unknown"
                sandbox["mem_killed_stderr_tail"] = (err or "")[-200:]
        #: ⛔ **实测**生效了什么，与上面的"意图"分开记。两者不一致
        #:    ⇒ 声明的限制是假的（实测 macOS 上 AS 就设不上）。
        try:
            sandbox["rlimits_applied"] = json.loads(
                rl_f.read_text(encoding="utf-8") or "{}")
        except Exception:  # noqa: BLE001
            sandbox["rlimits_applied"] = {"_unreadable": True}
        if rc == 124:
            err = (err or "") + f" | timeout {timeout}s"

    res = ExecResult(rc=rc, cost_s=time.time() - t0, stdout=out, stderr=err,
                     sandbox=sandbox)
    try:
        data = json.loads((out or "{}").strip().splitlines()[-1])
        res.results = data.get("results", [])
        res.import_error = data.get("import_error") or ""
        #: ⛔ 子进程**自己报**的沙箱状态（audit 装没装、内存守卫起没起、
        #:    拒了几次）。与父进程的"意图"分开：两者不一致 ⇒ 声明是假的。
        sb = data.get("sandbox")
        if isinstance(sb, dict):
            sandbox["fs_audit_applied"] = bool(sb.get("audit"))
            sandbox["mem_guard_applied"] = bool(sb.get("mem_guard"))
            #: ⛔⛔ 拒绝事件**必须单独记账**，不许混进"测试失败"：
            #:    混进去的话，自演化会以为"这段代码有 bug"去修一个
            #:    根本不存在的 bug（V5 同款病：静默降级 ⇒ 假信号）。
            sandbox["denied"] = list(sb.get("denied") or [])
            sandbox["denied_count"] = len(sandbox["denied"])
            if sb.get("error"):
                sandbox["audit_error"] = str(sb["error"])[:200]
    except Exception:  # noqa: BLE001
        res.stderr = (res.stderr or "") + " | unparsable-runner-output"
    return res


def verify_source(env: Environment, source: Optional[str] = None,
                  timeout: float = 10.0,
                  pkg: Optional[Dict[str, Any]] = None) -> Verdict:
    """对某个源码版本做**可执行判定** —— 这就是 reward 的来源。

    ⛔ evidence 是真实断言结果（got/expect），不是"跑过了"。
    """
    src = source if source is not None else env.source
    #: r152 默认并入建卷：多步判据的 setup prelude 存在每条 test 的
    #: `prelude` 键里，而 runner 只读 `payload["prelude"]`（:254）。终裁
    #: 若不去汇总，多步题的健康源/bug 源都会被判 import 红 ⇒ 双向红废题。
    #: ⛔ 与 `score_source`（synthesize.py:191-194）同源同逻辑：setdefault
    #:    ⇒ 先出现者优先，与 from_dir「test 自带优先」一致。
    #: ⛔ 零漂移保证：14 老 env / 159 老判据无 prelude ⇒ 汇总为空 ⇒
    #:    传 None ⇒ run_in_sandbox 的 `if prelude:` 不写键 ⇒ spec 字节不变。
    _prelude: Dict[str, str] = {}
    for _t in env.tests:
        for _k, _v in (_t.get("prelude") or {}).items():
            _prelude.setdefault(_k, _v)
    try:
        ex = run_in_sandbox(src, list(env.tests), timeout=timeout, pkg=pkg,
                            prelude=_prelude or None)
    except Exception as e:  # noqa: BLE001
        return error_verdict(f"env/{env.env_id}", e)

    #: ⛔ 每个判定都带上**它是在什么隔离级别下产出的**。
    #:    判定结果的可信程度依赖这一点：一份"通过"如果来自未被 fs 隔离的
    #:    执行，它可能被越界读写污染过 —— 不看 tier 就无法区分。
    sb = dict(ex.sandbox or {})
    sb.pop("rlimits", None)          # 逐条记太吵，tier 才是判读需要的
    if ex.sandbox and not ex.sandbox.get("fs_isolated"):
        _warn_fs_not_isolated_once()

    if ex.rc != 0 or ex.import_error:
        #: 🟠 修复六：rc != 0 时**一并记 stdout tail** —— runner 被打断时
        #:    可能已算出一半 results；丢掉它无法区分"全崩"与"跑到一半崩"。
        #:    用 tail 不用 head（Python traceback 末尾才是错误本身）。
        return Verdict(passed=False, checks=(),
                       error=ex.import_error or ex.stderr[:200],
                       evidence={"rc": ex.rc,
                                 "stdout_tail": ex.stdout[-400:],
                                 "stderr_tail": ex.stderr[-400:],
                                 "sandbox": sb,
                                 #: ⛔ 整段崩掉时 runner 不会逐条给 `why`
                                 #:    ⇒ 这里**显式**给出：导入失败 ⇒
                                 #:    import；否则（超时 / 内存守卫 / rc!=0）
                                 #:    是**装置自己**出问题，归 unknown，
                                 #:    ⛔ 绝不能记成 behavior（那是把装置
                                 #:    故障冒充成"找到了真 bug"）。
                                 "why": {str(t.get("name", "?")):
                                         ("import" if ex.import_error
                                          else None)
                                         for t in env.tests}},
                       env_fingerprint=env.fingerprint, cost_s=ex.cost_s)

    #: ⛔ `bool(r["passed"])` 会**架空** `all_of` 的类型校验（`bool("false")
    #:    == True` ⇒ 一个非 bool 的结果被静默翻成"通过"）。原样传下去，
    #:    让 `all_of` 的 `_coerce_pass` 在构造处抛错。
    checks = [(r["name"], r["passed"], str(r.get("evidence", "")))
              for r in ex.results]
    v = all_of(env.env_id, checks)
    return Verdict(passed=v.passed, checks=v.checks,
                   evidence={"n_passed": ex.n_passed, "n_total": len(ex.results),
                             "env_id": env.env_id, "sandbox": sb,
                             #: ⛔ `why` 逐条带出 —— 「测试为什么红」是判据
                             #:    自身的诚实度问题，不能靠下游猜文案。
                             "why": {str(r.get("name", "?")): r.get("why")
                                     for r in ex.results}},
                   env_fingerprint=env.fingerprint, cost_s=ex.cost_s)


#: ⛔ 只提示一次：fs 未隔离是**环境属性**，不是每次执行的事件，
#:    每次都打会把真正的告警淹掉（V5：狼来了）。
_FS_WARNED = False


def _warn_fs_not_isolated_once() -> None:
    global _FS_WARNED
    if _FS_WARNED:
        return
    _FS_WARNED = True
    print("⚠️ 沙箱只到进程层（env 已净化 / 资源受限 / 输出封顶），"
          "文件系统**未隔离**：OS 层沙箱在本环境不可用 ⇒ "
          "被执行代码仍可能越界读写或 fork 子进程。"
          "这是已知边界（见 docs/ARCHITECTURE.md §14）", file=sys.stderr)


# ──────────────────────────────────────────────────────────────────
# 任务合成（SWE-smith 式：变异源码 → 执行验证 → 只留真让测试变红的）
# ──────────────────────────────────────────────────────────────────
_FLIP_OPS = {
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq,
    ast.Lt: ast.GtE, ast.Gt: ast.LtE, ast.LtE: ast.Gt, ast.GtE: ast.Lt,
    ast.Add: ast.Sub, ast.Sub: ast.Add,
    ast.Mult: ast.FloorDiv, ast.FloorDiv: ast.Mult,
}


#: `string` 算子的候选改写。**必须每一种都可逆**（有技能能修回来），
#: 否则产生的任务是无解的噪音 —— 而 F2P 只保证"会被打穿"，不保证"能修"。
#: ⛔ 不改 `len` 以外的语义层级：换行/大小写/去尾/去空格都是"串就是这样，
#: 但你拿错了那个串"的经典 bug 形态。
def _string_variant(v: str) -> Optional[str]:
    cands = [v.swapcase(), v + "\n", v[:-1], v.replace(" ", "")]
    for c in cands:
        if c != v:
            return c
    return None


class _ConstantCollector(ast.NodeVisitor):
    """按 `NodeTransformer` 的 **DFS 序**收集数值常量。

    🔴 修复一：不用 `ast.walk` —— 它是 **BFS**，与 `_Mutator` 的 DFS 序在
        嵌套表达式下不一致（`ast.walk((1+2)+3)` 得到 `[3, 1, 2]`，
        而 `_Mutator` 得到 `[1, 2, 3]`）⇒ `which` 编号与
        `numeric_literals` 的索引错位 ⇒ 修法把本来正确的常量改坏
        （比"修不好"更糟，它污染没坏的地方）。
        `NodeVisitor` 默认 DFS，与 `NodeTransformer.generic_visit` 序一致。
    """
    def __init__(self) -> None:
        self.out: List[ast.Constant] = []

    def visit_Constant(self, node: ast.Constant):
        #: ⛔ **包含 bool** —— 与 `_Mutator.visit_Constant` 同口径。
        #:    `isinstance(True, int)` 为真 ⇒ bool 自动命中。
        #:    两边**同一套判定** ⇒ 序列长度相同、顺序相同 ⇒ 索引对齐。
        if isinstance(node.value, (int, float)):
            self.out.append(node)
        #: 常量无子节点，无需 generic_visit


class _StringCollector(_ConstantCollector):
    """按同一份 DFS 序收集**字符串**常量 —— 与 `_Mutator` 的 `string`
    算子口径同源（都由 `isinstance(value, str)` 判定）。

    ⛔ 为什么必须单独一个类而不是复用 `_ConstantCollector`：那个收集器的
       口径是"数值"，两条选点口径若共用一个 muddle 出来的实现，
       `revert_*` 与 `_Mutator` 的序列就会错位 ⇒ 修法反过来把没坏的地方
       改坏（这正是 `numeric_literals` docstring 里记过的那个自洽性 bug）。
    """
    def __init__(self) -> None:
        super().__init__()

    def visit_Constant(self, node: ast.Constant):
        if isinstance(node.value, str):
            self.out.append(node)


def string_literals(tree: ast.AST) -> List[ast.Constant]:
    """按 `_Mutator` 的 DFS 序收集字符串常量节点（给 `revert_strings` 用）。

    ⛔ 与 `numeric_literals` 同一套纪律：入参是**已解析的树**（就地改值），
       顺序必须与变异器同源，否则对齐会整体错位。
    """
    c = _StringCollector()
    c.visit(tree)
    return c.out


def numeric_literals(tree: ast.AST) -> List[ast.Constant]:
    """按 `ast.NodeTransformer` 的 **DFS 序**收集数值字面量节点。

    ⛔ 入参是**已解析的树**，不是源码字符串：调用方要拿这些节点**就地改值**
       再 `unparse`。若这里内部重新 `ast.parse`，返回的是**另一棵树**的节点
       ⇒ 赋值改不到调用方那棵树上 ⇒ 修法静默失效（改了个寂寞）。

    ⛔⛔ 这个函数存在的唯一理由，是修掉一个**自洽性 bug**（2026-10-14
        实测 `scripts/probe_residual_diag.py`）：

        · 变异器 `_Mutator.visit_Constant` 用 `isinstance(v, (int, float))`
          选点 ⇒ `bool` 是 `int` 的子类 ⇒ `False` 会被选中并被 `+1` 成 `1`；
        · 修法 `revert_literals` 的收集器却**排除 bool**（原文注释说怕
          "把 `if x` 变成 `if 1`"）⇒ 两边的常量序列**长度不同**；
        · 对齐代码取 `min(len(bo), len(go))` ⇒ 从变异点起**后面全部错位**
          ⇒ 修法把本来正确的常量改坏。这比"修不好"更糟：它污染了没坏的地方。

        选点口径必须**只有一个来源**，否则"修法"就退化成"随机改写器"。

    ⛔ 最终实现**包含 bool**（与变异器同口径）：
        · 包含 bool **不丢任务**：bool 变异题仍能被造出来、也能被修好；
        · 那个"把 `if x` 变 `if 1`"的担忧不成立 —— 对齐只发生在
          broken 与 base 的**同一遍历序**之间，而两边树形一致
          ⇒ 对应位只可能是"同一常量被改坏了"，写回基线值必然正确；
        · 真正会造成类型错乱的恰恰是**口径不一致导致的错位**，
          而不是"允许对齐 bool"。
        · ⛔ 反方向也不行：把变异器改成排除 bool 会**缩小任务空间**
          （bool 不再是变异点），而 `which` 的编号含义也会变
          ⇒ 既有账本与基线不可比。所以动修法侧，不动变异器。

    ⛔⛔ **顺序必须与 `_Mutator` 同源（DFS）**：`ast.walk` 是 BFS，
        对嵌套表达式（如 `(1+2)+3`）会产出与 DFS **不同**的常量序
        ⇒ `which` 是 DFS 序编号，`numeric_literals` 的索引却是 BFS 序
        ⇒ 前面那个自洽性 bug **原样复现**（触发条件从"bool 是否算入"
        变成"表达式是否嵌套"）。
        `_ConstantCollector` 用 `NodeVisitor`（DFS），真正同源。
    """
    c = _ConstantCollector()
    c.visit(tree)
    return c.out


#: ⛔ 默认变异种类**刻意不变**：`which` 是按遍历序的全局编号，加一种算子
#:    就会让 `which=3` 指向另一个变异点 ⇒ 既有账本与基线全部不可比
#:    （等于偷偷改了考卷）。要扩种类必须**显式传** `kinds=`，那是新实验。
DEFAULT_MUTATION_KINDS: Tuple[str, ...] = ("compare", "binop", "constant")
ALL_MUTATION_KINDS: Tuple[str, ...] = ("compare", "binop", "constant",
                                       "boolop", "unaryop", "string")


class _Mutator(ast.NodeTransformer):
    """AST 级变异（SWE-smith 的 Procedural Mod 的迷你版）。"""

    def __init__(self, which: int = 0,
                 kinds: Iterable[str] = DEFAULT_MUTATION_KINDS):
        #: ⛔ `which = -1` ⇒ **探针模式**：永不命中任何点位（`seen-1 >= 0`
        #:    恒不等于 -1）⇒ `done` 恒 False ⇒ 遍历走完整棵树 ⇒
        #:    `site_kinds` 拿到**全部**点位。这是"点位枚举"与"真实变异"
        #:    **同源**的关键：两者是同一个类的同一次遍历（第 2 条纪律）。
        #:    ⛔ 没有它会怎样：只能靠"逐个 `mutate_source(which=i)` 直到抛
        #:    异常"来枚举 —— 而那个异常有**两种**含义（点位耗尽 / 点位存在
        #:    但变不动，如空串无变体）⇒ 量具会把后者读成前者 ⇒ 点位被低估
        #:    ⇒ 均衡采样的底数从一开始就是错的（2026-10-17 实测：unaryop
        #:    点位被读成 2 个，真值 15 个）。
        #: 🔵 修复十四：字符串会被 `set()` 拆成单个字符 ⇒ 静默变成
        #:    "所有 kind 都没启用"（每个字母一个 kind，都不匹配）。
        if isinstance(kinds, str):
            raise TypeError(
                f"kinds 应是 Iterable[str]（如 ('compare', 'binop')），"
                f"实得 str {kinds!r} —— set(str) 会拆成单个字符")
        self.which = which
        self.kinds = set(kinds)
        self.seen = 0
        self.done = False
        self.desc = ""
        #: ⛔ **点位表**：`site_kinds[i]` = `which=i` 属于哪个变异维度。
        #:    无论 `which` 取什么都记（含探针模式）⇒ 枚举与变异同源。
        self.site_kinds: List[str] = []

    def visit_Compare(self, node: ast.Compare):
        self.generic_visit(node)
        if "compare" not in self.kinds:
            return node
        if self.done:
            return node
        self.seen += 1
        self.site_kinds.append("compare")
        if self.seen - 1 == self.which and node.ops:
            old = type(node.ops[0])
            new = _FLIP_OPS.get(old)
            if new is not None:
                node.ops[0] = new()
                self.done = True
                self.desc = f"比较符反转 {old.__name__}→{new.__name__}"
        return node

    def visit_BinOp(self, node: ast.BinOp):
        self.generic_visit(node)
        if self.done or "binop" not in self.kinds:
            return node
        self.seen += 1
        self.site_kinds.append("binop")
        if self.seen - 1 == self.which:
            old = type(node.op)
            new = _FLIP_OPS.get(old)
            #: ⛔ `ast.Str` 在 3.8+ 已废弃，parser 不再产生它 ⇒ 这个守卫
            #:    恒为真（失效）。保留它只为不改动既有行为；真正的边界由
            #:    `synthesize_tasks` 的 Fail-to-Pass 校验兜底（造不出真失败
            #:    的变异会被 rejected_no_failure 记掉）。
            if new is not None and not isinstance(node.left, ast.Str):
                node.op = new()
                self.done = True
                self.desc = f"运算符替换 {old.__name__}→{new.__name__}"
        return node

    def visit_BoolOp(self, node):
        """`and` ↔ `or` 互换 —— **第三个正交维度**。

        ⛔ 它跟前三类正交：只动 `BoolOp.op`，不碰比较符/运算符/常量。
           于是"会修比较符"的技能修不好它，"会对齐常量"的技能也修不好它
           ⇒ 它构成了一个**独立的能力维度**，可以用来检验闭环是否真的
           能长出"第三个技能"（而不是只会二选一）。
        """
        self.generic_visit(node)
        if self.done or "boolop" not in self.kinds:
            return node
        self.seen += 1
        self.site_kinds.append("boolop")
        if self.seen - 1 == self.which:
            old = type(node.op)
            node.op = ast.Or() if old is ast.And else ast.And()
            self.done = True
            self.desc = (f"布尔运算 {old.__name__}→{type(node.op).__name__}")
        return node

    def visit_UnaryOp(self, node):
        """`not x` 增删 —— 与 boolop 同族的第四类（默认关闭）。

        ⛔⛔ **这个算子曾经在 Python 3.13 上 100% 失效，而且失效得很安静**
            （2026-10-17 r50 实测）：`ast.UnaryOp` 的操作数字段在 3.12 起
            从 `.value` 改名为 `.operand`（`_fields = ('op', 'operand')`），
            原代码 `return node.value` ⇒ **必抛** `AttributeError`。
            它被 `synthesize_tasks` 的 `note_error` 记成"合成失败" ⇒
            账面看到的是"这个环境造不出 unaryop 题" ⇒ r49 据此判定
            **「10 个环境里 unaryop 变异点 0 个 ⇒ 这条维度是死路」**。

            ⛔ 那是误判：**不是世界里没有，是工具坏了**。这类失效是最贵的
            一种 —— 它不报错、不崩、只是让一个维度安静地消失，而所有
            下游读数（"没有这类变异点"）看起来都像是事实。
            ⇒ 教训：**一个维度产出恒为 0 时，先怀疑工具，再怀疑世界。**
        """
        self.generic_visit(node)
        if self.done or "unaryop" not in self.kinds:
            return node
        if not isinstance(node.op, ast.Not):
            return node
        self.seen += 1
        self.site_kinds.append("unaryop")
        if self.seen - 1 == self.which:
            #: ⛔ 兼容两个字段名：`operand`（3.12+）优先，回落 `value`（旧版）。
            #:    两边都取不到 ⇒ **不改**（返回原节点），绝不静默造出坏树。
            operand = getattr(node, "operand", None)
            if operand is None:
                operand = getattr(node, "value", None)
            if operand is None:
                return node
            self.done = True
            self.desc = "取反 删除 not"
            return operand
        return node

    def visit_Constant(self, node: ast.Constant):
        #: ⛔ **字符串常量**单独一种（`string`），默认关闭。分出来的原因：
        #:    `_ConstantCollector` / `numeric_literals` 那条链是给**数值**用的，
        #:    如果把 str 并进去，常量序列长度与含义都会变 ⇒ `which` 口径漂移
        #:    ⇒ 既有账本不可比。⇒ 必须作为**独立且默认关闭**的算子。
        if isinstance(node.value, str):
            if self.done or "string" not in self.kinds:
                return node
            self.seen += 1
            self.site_kinds.append("string")
            if self.seen - 1 == self.which:
                new = _string_variant(node.value)
                if new is not None:
                    self.done = True
                    self.desc = (f"字符串常量 "
                                 f"{node.value[:14]!r}→{new[:14]!r}")
                    node.value = new
            return node
        if self.done or "constant" not in self.kinds \
                or not isinstance(node.value, (int, float)):
            return node
        self.seen += 1
        self.site_kinds.append("constant")
        if self.seen - 1 == self.which:
            node.value = node.value + 1
            self.done = True
            self.desc = f"常量 {node.value - 1}→{node.value}"
        return node


def mutation_sites(source: str,
                   kinds: Iterable[str] = DEFAULT_MUTATION_KINDS,
                   limit: int = 4096) -> List[str]:
    """枚举**全部**变异点位：`site_kinds[i]` = `which=i` 属于哪个维度。

    ⛔ 与真实变异**同源**（第 2 条纪律）：走的是同一个 `_Mutator`，只把
        `which` 设成 -1（探针模式：永不命中 ⇒ 遍历完整棵树）。
        ⛔ 另写一份枚举（比如自己 `ast.walk` 数节点）会立刻踩两个坑：
          · `ast.walk` 是 BFS 而 `_Mutator` 是 DFS ⇒ 序号整体错位
            （这个病在本仓库出现过**三次**）；
          · "哪些节点算变异点"的判定（`_FLIP_OPS` 里有没有、字符串有没有
            变体、`not` 才算 unaryop）会漂移 ⇒ 枚举与实际不匹配。

    ⛔ 它给出的是**点位**，不保证该点位**变得动**：空串没有字符串变体、
        `is` / `in` 不在 `_FLIP_OPS` 里 ⇒ 采样到那些点位会白试一次。
        这是诚实的（点位存在性是遍历事实，能否变异是另一件事），
        ⛔ 但**不能**因此把"变不动"读成"没有点位" —— 那正是旧量具的错。
    """
    tree = ast.parse(source)
    m = _Mutator(-1, kinds)
    m.visit(tree)
    return list(m.site_kinds[:limit])


def balanced_which_order(sites: List[str], max_n: int) -> List[int]:
    """按维度**轮流**取点位（round-robin），返回 `which` 序列。

    ⛔ 为什么需要它 —— `which` 是**全局 DFS 序号**：遍历时遇到的第 i 个
        可变异点（**不分种类**）就是 `which=i`。于是 AST 里数量最多的那种
        算子会把前 N 个序号**全部占满**，后加的维度一条题都进不来。

        2026-10-17 实测（14 环境 / 全算子 / max_n=12）：

            顺序采样   59 条题  string=19 constant=17 compare=12
                                binop=8 boolop=2 unaryop=1
            均衡采样   81 条题  binop=20 compare=18 constant=16
                                unaryop=11 boolop=9 string=7

        ⇒ 总题量 +37%，而**最稀缺的两个维度翻了 5–11 倍**。dev 环境
        （textscore）从「3 条全是 compare」变成「6 条 / 3 个维度」。

    ⛔ **尝试次数不变**：返回序列长度 = `min(max_n, len(sites))`，与顺序
        采样完全相同 ⇒ 是一次"只差一个变量"的对照（第 39 条纪律），
        不是"多试几次当然多得题"。

    ⛔ 顺序必须**确定**（按维度名排序轮流），否则同一份输入两次跑出
        不同的采样 ⇒ 账本不可复现。
    """
    by_kind: Dict[str, List[int]] = {}
    for i, k in enumerate(sites):
        by_kind.setdefault(k, []).append(i)
    target = min(max_n, len(sites))
    out: List[int] = []
    idx = {k: 0 for k in by_kind}
    kinds_sorted = sorted(by_kind)
    while len(out) < target:
        added = False
        for k in kinds_sorted:
            if idx[k] < len(by_kind[k]):
                out.append(by_kind[k][idx[k]])
                idx[k] += 1
                added = True
                if len(out) >= target:
                    break
        if not added:
            break
    return out


def mutate_source(source: str, which: int = 0,
                  kinds: Iterable[str] = DEFAULT_MUTATION_KINDS
                  ) -> Tuple[str, str]:
    """对源码做一次 AST 变异，返回 (新源码, 描述)。

    ⛔ 语法错误 ⇒ 抛异常（不静默返回原文）—— 静默返回原文会造出
    "看起来合成成功但什么都没变"的假任务。

    ⛔⛔ 渲染走**最小编辑**（`repair.render_patch`），不是 `ast.unparse(整棵树)`
        （2026-10-25）：整份 unparse 会把 license 头 / 注释 / 空行 / 引号全抹掉
        ⇒ 合成题的源码是**规范化**的 ⇒ 题面不像真实代码 ⇒ 连带把"补丁噪声"
        这类缺陷挡在判据视野之外（第 24 / 133 条的形状）。变异只改一个点，
        题面就该只差那一个点。

    ⛔⛔ `source` 也接受 **AST 对象**（`ast.Module`）—— 向下兼容，不是新功能
        （2026-10-26 全量验收抓到）：旧实现的 `ast.parse(source)` 底层是
        `compile()`，而 `compile()` **接受 AST** ⇒ 传 Module 一直能用；
        `contract_aging_test.py:159` 等 3 处契约就是这么调的。新实现要走
        `source.splitlines()` ⇒ 传 Module 直接 `AttributeError`。
        ⇒ 入口处统一归一化成 str。⛔ 不要为了迁就新实现去改那 3 处判据 ——
        它们依赖的是既有行为，改判据等于把回归藏起来。
    """
    #: ⛔ 只能**函数内**导入：`repair` 依赖本模块，模块级导入会成环。
    from .repair import render_patch

    if not isinstance(source, str):
        #: AST ⇒ 先打印成源码。⛔ 这里不是"渲染"，只是把 AST 变回可解析的文本：
        #:    AST 里本来就没有注释/空行/引号信息，不存在"丢格式"这回事。
        source = ast.unparse(source)

    m = _Mutator(which, kinds)

    def _mutate(tree: ast.AST, _base: ast.AST) -> ast.AST:
        #: ⛔ 变异会新建节点（`ast.Not()` / 新的 `cmpop`）⇒ 它们没有位置。
        #:    原实现在这里补位置，保留它以维持行为一致（渲染层只认有位置的
        #:    `expr`/`stmt`，补位置不影响它，但少这一步就与原行为不同了）。
        new_tree = m.visit(tree)
        ast.fix_missing_locations(new_tree)
        return new_tree

    out, _mode = render_patch(source, source, _mutate)
    if not m.done:
        raise ValueError(f"没有可变异点（which={which}）")
    return out, m.desc


@dataclass
class TaskInstance:
    """合成出来的任务实例：一个"坏掉"的环境 + 判据。"""
    task_id: str
    env_id: str
    broken_source: str
    desc: str
    fingerprint: str
    fail_to_pass: Tuple[str, ...] = ()     # 变异后变红的测试名
    #: ⛔ 「打红原因」：behavior（真行为变化）/ crash（崩了）/ unknown。
    #:    它是这个任务**值不值钱**的读数 —— 崩溃题会把题源强度吹胖。
    fail_reason: str = "unknown"

    def to_dict(self) -> Dict[str, Any]:
        return {"task_id": self.task_id, "env_id": self.env_id, "desc": self.desc,
                "fingerprint": self.fingerprint, "fail_to_pass": list(self.fail_to_pass),
                "fail_reason": self.fail_reason}


@dataclass
class SynthesisReport:
    attempted: int = 0
    valid: int = 0
    rejected_no_failure: int = 0
    rejected_error: int = 0
    tasks: List[TaskInstance] = field(default_factory=list)
    #: 🔵 修复十三（附）：失败样本（最多保留 5 条）—— 审计者需要看到
    #:    **为什么**合成失败。原版只计数不记因，"yield 低"时无从下手。
    error_samples: List[str] = field(default_factory=list)
    #: ⛔ 打红原因分账（r50）：`valid` 会撒谎，必须伴生"其中多少是真行为变化"。
    #:    ⛔ unknown 单独记账，**不许**并入 behavior（否则装置故障被读成
    #:    "找到了真 bug"，与第 11 条"三态必须分开"同源）。
    n_behavior: int = 0
    n_crash: int = 0
    n_unknown: int = 0
    #: 开了 `require_behavior` 后被过滤掉的题数（默认恒 0）
    rejected_not_behavior: int = 0
    #: ⛔ 采样口径必须**进报告**（r51）：题量/维度分布会撒谎 —— 同样的
    #:    `max_n`，顺序采样与均衡采样能差 37% 的题量和 11 倍的维度覆盖。
    #:    不记 ⇒ 看到"这次出了 81 条题"时无从知道是换口径还是换世界。
    sampling: str = "sequential"
    #: 这个环境**实际存在**的各维度点位数（None = 没枚举，即顺序口径）
    sites_by_kind: Optional[Dict[str, int]] = None
    #: 本次**采到**的各维度点位数（顺序口径下同样为 None）
    chosen_by_kind: Optional[Dict[str, int]] = None

    def note_reason(self, reason: str) -> None:
        """记一次"有效任务"的打红原因（三态分开，不合并）。"""
        if reason == "behavior":
            self.n_behavior += 1
        elif reason == "crash":
            self.n_crash += 1
        else:
            self.n_unknown += 1

    def note_error(self, where: str, exc: BaseException) -> None:
        """记一次合成失败 —— 计数 + 保留样本（最多 5 条）。"""
        self.rejected_error += 1
        if len(self.error_samples) < 5:
            self.error_samples.append(
                f"{where}: {type(exc).__name__}: {exc}")

    @property
    def yield_rate(self) -> float:
        return (self.valid / self.attempted) if self.attempted else 0.0

    @property
    def behavior_rate(self) -> float:
        """有效任务里**真行为变化**的占比 —— 题源的"含金量"。"""
        return (self.n_behavior / self.valid) if self.valid else 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {"attempted": self.attempted, "valid": self.valid,
                "rejected_no_failure": self.rejected_no_failure,
                "rejected_error": self.rejected_error,
                "yield_rate": round(self.yield_rate, 4),
                #: ⛔ 打红原因三态分账（r50）
                "n_behavior": self.n_behavior,
                "n_crash": self.n_crash,
                "n_unknown": self.n_unknown,
                "behavior_rate": round(self.behavior_rate, 4),
                "rejected_not_behavior": self.rejected_not_behavior,
                #: ⛔ 采样口径（r51）：题量读数必须带"用什么口径采的"
                "sampling": self.sampling,
                "sites_by_kind": self.sites_by_kind,
                "chosen_by_kind": self.chosen_by_kind,
                #: ⛔ 失败样本进 dict —— 观测侧能直接看到
                "error_samples": list(self.error_samples)}


def classify_failure(why: Optional[str]) -> str:
    """把 runner 写的 `why` 归一成三类：**测试为什么红**。

    ⛔ 这三类不是修辞差别，是**判据的真假**：

        behavior ⇒ 函数跑完了，但**返回值变了** —— 这是真 bug，
                   也是唯一能用来检验"修法有没有真的修对"的题；
        raise    ⇒ 调用时抛异常；import ⇒ 源码本身导入就炸 ——
                   这两类是**崩溃**，不是行为变化。崩溃题任何"把源码
                   改回接近基线"的修法都能顺手修好（甚至恒等变换都能
                   在别的维度上蒙对）⇒ 它们会把题源强度读数**吹胖**：
                   账面上多了一堆题，reward 里完全看不见。
                   （r49 实测 `editor` 环境 39 个变异点、有效变异体 1/8，
                   那 1 个就是崩溃类 —— 人工才发现的，量具当时看不见。）
    """
    if why == "mismatch":
        return "behavior"
    if why in ("raise", "import"):
        return "crash"
    return "unknown"


def synthesize_tasks(env: Environment, max_n: int = 8,
                     timeout: float = 10.0, *, depth: int = 1,
                     kinds: Iterable[str] = DEFAULT_MUTATION_KINDS,
                     require_behavior: bool = False,
                     balanced: bool = False
                     ) -> SynthesisReport:
    """从一个环境合成任务实例：**只保留真让测试变红的**（Fail-to-Pass）。

    ⛔ yield 必须统计：合成不出任务 = 这个环境没用，得记账，
    不能拿"尝试次数"冒充"任务数"。

    ⛔⛔ **为什么需要 `depth`（多点变异）** —— 这是天花板真正的来源：
        单点变异题，任何一个对口的单技能都能修好 ⇒ "链能叠加"这件事
        在题面上**根本测不出来**。只有当一道题同时坏在两个维度上，
        "装第二个技能会顶掉第一个"才会变成可观测的失败
        （实测 `probe_growth_ceiling` B 段：flow=0 / lit=0 / chain=1.0）。
        默认 `depth=1` 保持既有任务集不变 ⇒ 基线可比。

    ⛔⛔ `balanced`（按维度轮流取点位）**默认关闭**：`which` 是全局遍历序
        号，换采样顺序就换了一批题 ⇒ 与既有账本不可比。开它的那次是
        **新实验口径**，必须显式传参（第 33 条）。
        ⛔ 它只改**取点顺序**，尝试次数与判据完全不变 ⇒ 是一次干净的
        单变量对照（顺序 59 条 / 均衡 81 条，同 max_n=12）。
    """
    rep = SynthesisReport()
    if balanced:
        _sites = mutation_sites(env.source, kinds)
        rep.sampling = "balanced"
        rep.sites_by_kind = dict(Counter(_sites))
        _order = balanced_which_order(_sites, max_n)
        rep.chosen_by_kind = dict(Counter(_sites[i] for i in _order))
    else:
        _order = list(range(max_n))
    before = verify_source(env, timeout=timeout)
    before_names = {c.name for c in before.checks if c.passed}

    def _add(attempted_src: str, desc: str, task_id: str) -> bool:
        """合成一条候选任务，成功返回 True。"""
        rep.attempted += 1
        try:
            after = verify_source(env, source=attempted_src, timeout=timeout)
        except Exception as e:                                  # noqa: BLE001
            #: 🔵 修复十三：用 `note_error` 记账 + 保留样本
            rep.note_error(task_id, e)
            return False
        after_names = {c.name for c in after.checks if c.passed}
        broken = tuple(sorted(before_names - after_names))
        if not broken:
            #: 变异了但测试没变红 ⇒ 不是有效任务（不能拿它充数）
            rep.rejected_no_failure += 1
            return False
        #: ⛔ 「打红」≠「有 bug」：区分**行为变了**和**崩了**。
        #:    why 由 runner 逐条给出（`verify_source` 透传），这里只归一。
        why_map = dict((after.evidence or {}).get("why") or {})
        cats = [classify_failure(why_map.get(n)) for n in broken]
        if "behavior" in cats:
            reason = "behavior"
        elif "crash" in cats:
            reason = "crash"
        else:
            reason = "unknown"
        #: ⛔ **只留真 bug** 的口径（默认关闭 ⇒ 历史可比）。开它的那次是
        #:    新实验：用来回答"第 3 代是不是建立在崩溃题上"这类可信度问题
        #:    —— 崩溃题任何"把源码改回接近基线"的修法都能顺手修好，靠它
        #:    拿到的 reward 提升是**假的**。
        if require_behavior and reason != "behavior":
            rep.rejected_not_behavior += 1
            return False
        rep.note_reason(reason)
        rep.valid += 1
        rep.tasks.append(TaskInstance(
            task_id=task_id, env_id=env.env_id,
            broken_source=attempted_src, desc=desc,
            #: 🟠 修复三：`[:16]` → `[:32]`（寻址键）
            fingerprint=content_hash(attempted_src)[:_ID_PREFIX],
            fail_to_pass=broken, fail_reason=reason))
        return True

    for i in _order:
        try:
            src1, desc1 = mutate_source(env.source, which=i, kinds=kinds)
        except Exception as e:                                  # noqa: BLE001
            #: 🔵 修复十三：用 `note_error` 记账 + 保留样本
            rep.note_error(f"m{i}", e)
            continue
        if depth < 2:
            _add(src1, desc1, f"{env.env_id}::m{i}")
            continue
        #: depth >= 2：在单点变异基础上**再变异一次**（不同变异点）
        got = False
        for j in _order:
            if j == i:
                continue
            try:
                src2, desc2 = mutate_source(src1, which=j, kinds=kinds)
            except Exception:                                   # noqa: BLE001
                continue
            if _add(src2, f"{desc1} + {desc2}",
                    f"{env.env_id}::m{i}+m{j}"):
                got = True
                break
        if not got:
            #: 造不出二级变异 ⇒ 退回一级（记账如实，不静默丢任务）
            _add(src1, desc1, f"{env.env_id}::m{i}")
    return rep
