"""多步判据生产路径（r146 · A 平行判据轨）。

把真实源码里的**生成器函数**转成 runner 可直接执行的多步判据：
`prelude` 建生成器对象，`tests` 用 `next(g)` 序列，末步 `raises=StopIteration`
钉住「健康版会在第 n 次收敛」。对「第 n 次该停却不停」的 bug（状态机类，
r145 变异算子产出的那一类），单步判据零鉴别力（r144 C3），多步判据让
末步「该抛没抛」⇒ `mismatch` ⇒ 归 behavior ⇒ 强题。

## 为什么要平行，而不是改 scripts/worldgen.py 老路径（用户 r146 拍板 A）

老路径 `candidate_functions`/`_PROBE`/`gen_cases` 全是单步纯函数口径，
改它们 = 改生产判据本体口径 = 老存档不可比（契约①「尺子不可被被测者改写」）。
A 轨：老路径**逐行不动**，本模块只做「额外产出」，落到**新环境**，
老环境/存档/基线零漂移。本模块新文件、零钉死、不进 discover（由专属契约显式调用）。

## 同源纪律

- 评测复用真实 runner `aether.environment.run_in_sandbox(prelude=...)`（L1 已支持），
  不另写解释器（避免 r133「另写一份判据 = 差 3.8 个百分点」）。
- 判据字段沿用 r136 §7.1 已拍板的 `prelude + raises + call` 形态，不引新字段。
- fail-closed：抽不到生成器 / 参数猜不出 / probe 拿不到确定返回值 ⇒ 返回空，不硬造判据。
"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# 托管 Python 全路径（V6 无 .venv，系统 3.9 会假失败 — 见 MEMORY §1）
_PY = sys.executable


# 探测探针：与 scripts/worldgen.py 的 _PROBE 同源（characterization 取 gold 值）。
# ⛔ 这不是"另写判据层"：判据的实际 F2P 求值完全走真实 runner
# (run_in_sandbox)。本探针只在生产时取"健康版第 n 步的值"，正如 worldgen
# _PROBE 取单步 expect —— gold 值来自真实执行，不是文案解析。
_STEP_PROBE = r'''
import json, sys
src = sys.stdin.read()
spec = json.loads(open(sys.argv[1], encoding="utf-8").read())
ns = {"__name__": "task"}
try:
    exec(compile(src, "task.py", "exec"), ns)
except Exception as e:
    print(json.dumps({"error": "import", "msg": str(e)[:200]}))
    sys.exit(0)
try:
    g = ns[spec["gen"]](*spec["args"])
    vals, stopped = [], False
    for _ in range(spec["max_steps"]):
        try:
            v = next(g)
        except StopIteration:
            stopped = True
            break
        json.loads(json.dumps(v))       # JSON round-trip 无损才收
        vals.append(v)
    print(json.dumps({"values": vals, "stopped": stopped,
                      "n_stop": len(vals) if stopped else None}))
except Exception as e:
    print(json.dumps({"error": type(e).__name__, "msg": str(e)[:200]}))
'''


def _generator_functions(source: str) -> List[ast.FunctionDef]:
    """模块顶层可见的公开生成器函数（含 yield，非嵌套）。"""
    tree = ast.parse(source)
    out: List[ast.FunctionDef] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name.startswith("_"):
            continue
        if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(node)):
            out.append(node)
    return out


def _constant_args(fn: ast.FunctionDef) -> Optional[List[Any]]:
    """只接受全体参数为 JSON 常量的情形，猜不出就放弃（fail-closed）。

    ⛔ 与 worldgen.candidate_functions:442 同款纪律：vararg/kwarg/kwonlyargs
    一律拒收 —— `*args`/`**kw` 的真实实参个数未知，当成无参会产出**假判据**
    （空 arg 调用 ⇒ 语义错位），宁可跳过也不硬造。
    """
    if fn.args.vararg or fn.args.kwarg or fn.args.kwonlyargs:
        return None
    args = fn.args.args
    if args and fn.args.defaults:
        # 有默认值的尾部参数用默认值补齐
        base = len(args) - len(fn.args.defaults)
        vals: List[Optional[Any]] = [None] * len(args)
        for i, d in enumerate(fn.args.defaults):
            try:
                vals[base + i] = ast.literal_eval(d)
            except Exception:
                return None
        for i in range(base):
            vals[i] = _literal(args[i])
            if vals[i] is _MISSING:
                return None
        return vals
    vals2: List[Any] = []
    for a in args:
        v = _literal(a)
        if v is _MISSING:
            return None
        vals2.append(v)
    return vals2


_MISSING = object()


def _literal(arg: ast.arg) -> Any:
    """从注解里猜一个 JSON 常量参数值；猜不出返回 _MISSING。"""
    # 无默认值 + 无注解类型提示 ⇒ 无法取值
    ann = arg.annotation
    if ann is None:
        return _MISSING
    name = getattr(ann, "id", None) or getattr(ann, "attr", None)
    table = {
        "int": 2, "float": 2.0, "str": "ab", "bool": True,
    }
    if name in table:
        return table[name]
    return _MISSING


# ---- r150 扩猜参来源（用户拍板）------------------------------------------
# ⛔ 这是「源码用途推断」，不是「运行观察」（skill 契约⑤）：真实语义由
# probe_steps 的子进程执行终裁 —— 猜错则 probe 失败 ⇒ fail-closed，
# 绝不把「能跑通」当成「语义正确」。`_constant_args` 老口径锚逐行不动。
_ITER_FUNCS = frozenset({
    "iter", "len", "list", "tuple", "set", "enumerate", "sorted",
    "reversed", "sum", "any", "all", "max", "min",
})
_STR_METHODS = frozenset({
    "split", "strip", "lstrip", "rstrip", "join", "startswith",
    "endswith", "find", "replace", "index", "partition",
})
_USE_VALUE = {"iterable": "ab", "numeric": 2}


def _annotate_parents(node: ast.AST) -> None:
    for child in ast.iter_child_nodes(node):
        child._mwg_parent = node
        _annotate_parents(child)


def _arg_use_kinds(fn: ast.AST) -> Dict[str, str]:
    """从函数体 AST 推断每个参数的使用形态（iterable/numeric/callable/unknown）。

    ⛔ 只做保守归类：callable 无法用 JSON 常量表达、unknown 无证据 ⇒ 都拒收。
    一个参数有多种用途时按 callable > iterable > numeric 的优先级收敛，
    宁可少猜，不可硬造假判据（skill 契约③⑥）。
    """
    kinds = {a.arg: "unknown" for a in fn.args.args + fn.args.posonlyargs}
    _annotate_parents(fn)
    for node in ast.walk(fn):
        if not isinstance(node, ast.Name) or not isinstance(node.ctx, ast.Load):
            continue
        if node.id not in kinds:
            continue
        p = getattr(node, "_mwg_parent", None)
        if p is None:
            continue
        k = None
        if isinstance(p, ast.Call):
            if p.func is node:
                k = "callable"
            elif isinstance(p.func, ast.Name) and p.func.id in _ITER_FUNCS:
                k = "iterable"
            elif isinstance(p.func, ast.Attribute) and p.func.attr in _STR_METHODS:
                k = "iterable"
        elif isinstance(p, (ast.For, ast.comprehension)) and p.iter is node:
            k = "iterable"
        elif isinstance(p, ast.Subscript) and p.slice is node:
            k = "numeric"
        elif isinstance(p, ast.BinOp) and (p.left is node or p.right is node):
            k = "numeric"
        elif isinstance(p, ast.Compare) and (
                p.left is node or any(node is c for c in p.comparators)):
            k = "numeric"
        if k == "callable":
            kinds[node.id] = "callable"          # 最高优先，不可降级
        elif k == "iterable" and kinds[node.id] != "callable":
            kinds[node.id] = "iterable"
        elif k == "numeric" and kinds[node.id] == "unknown":
            kinds[node.id] = "numeric"
    return kinds


def expanded_args(fn: ast.FunctionDef) -> Tuple[Optional[List[Any]], List[str]]:
    """扩来源猜参：注解 → 字面量默认值 → 源码用途推断。

    与老口径 `_constant_args` 平行：老函数逐行不动，`expanded=False` 可复现
    老读数（真实 repo 72/72 guessable=0）。返回的 sources 逐参记录来源，
    供 env meta 追溯（结论「从哪来」必须可回答，skill 契约⑤）。
    """
    if fn.args.vararg or fn.args.kwarg or fn.args.kwonlyargs:
        return None, ["special_args"]
    kinds = _arg_use_kinds(fn)
    defaults = fn.args.defaults
    base = len(fn.args.args) - len(defaults)
    args: List[Any] = []
    sources: List[str] = []
    for i, arg in enumerate(fn.args.args):
        v = _literal(arg)
        if v is not _MISSING:
            args.append(v)
            sources.append("annotation")
            continue
        if i >= base:
            try:
                args.append(ast.literal_eval(defaults[i - base]))
            except Exception:
                return None, ["default_not_literal"]
            sources.append("default")
            continue
        k = kinds.get(arg.arg, "unknown")
        if k in _USE_VALUE:
            args.append(_USE_VALUE[k])
            sources.append("use:" + k)
            continue
        return None, ["use:" + k]
    return args, sources


def probe_steps(source: str, gen_name: str, args: List[Any],
                max_steps: int = 8) -> Optional[Dict[str, Any]]:
    """在子进程里探出健康版前 N 步的真实产出，直到 StopIteration。

    与 worldgen._PROBE 同源（characterization 取 gold 值），不靠解析 runner
    evidence 文案猜值（契约⑤）。返回 `{"values": [...], "n_stop": <步号>}`
    或 `None`（探不出确定行为 / import 失败 / 非 JSON 值 ⇒ fail-closed）。
    """
    with tempfile.TemporaryDirectory(prefix="mwg_") as td:
        spec_f = Path(td) / "spec.json"
        runner_f = Path(td) / "probe.py"
        spec_f.write_text(json.dumps({"gen": gen_name, "args": args,
                                      "max_steps": max_steps}), encoding="utf-8")
        runner_f.write_text(_STEP_PROBE, encoding="utf-8")
        try:
            p = subprocess.run([_PY, str(runner_f), str(spec_f)],
                               input=source.encode("utf-8"),
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=15.0, cwd=td)
        except subprocess.TimeoutExpired:
            return None
        if p.returncode != 0:
            return None
        try:
            data = json.loads(p.stdout.decode("utf-8").strip().splitlines()[-1])
        except Exception:
            return None
        if "error" in data or not data.get("stopped"):
            return None                      # 未在 max_steps 内收敛 ⇒ 放弃
        n_stop = data.get("n_stop")
        if not isinstance(n_stop, int) or n_stop < 1:
            return None                      # 0 步就停 ⇒ 无多步价值，放弃
        return {"values": data["values"], "n_stop": n_stop}


def build_multistep(source: str, max_steps: int = 8,
                    expanded: bool = True) -> Dict[str, Any]:
    """主入口：从源码产出平行多步判据。

    r150：`expanded=True`（默认）启用扩猜参通道「注解→默认值→用途推断」；
    `expanded=False` 逐字复现 r146 老口径（用于尺子可比，不随能力提升改写）。

    返回 `{"env": {...}, "skipped": [...], "n_built": int}`：
    `env` 是可直接写进 `tests.json` 的 dict（`tests` + `prelude` + 元信息），
    仅在至少一条生成器函数探出确定行为时非空；否则 `env=None`（fail-closed）。

    ⛔ 判据形态：前 n_stop 步 `expect=<健康值>`，末步（第 n_stop 次）
    `raises=StopIteration`。bug 版若「该停不停」⇒ 末步函数跑完 ⇒ mismatch ⇒ 强题。
    """
    envs: List[Dict[str, Any]] = []
    skipped: List[str] = []
    for fn in _generator_functions(source):
        if expanded:
            args, sources = expanded_args(fn)
        else:
            args, sources = _constant_args(fn), ["legacy"]
        if args is None:
            skipped.append(fn.name)
            continue
        probe = probe_steps(source, fn.name, args, max_steps=max_steps)
        if probe is None:
            skipped.append(fn.name)
            continue
        vals, n_stop = probe["values"], probe["n_stop"]
        prelude = {"g": f"__g = {fn.name}({', '.join(repr(a) for a in args)})"}
        tests: List[Dict[str, Any]] = []
        for i, v in enumerate(vals):
            tests.append({"name": f"{fn.name}_step{i}", "call": "next(__g)",
                          "expect": v})
        tests.append({"name": f"{fn.name}_stop", "call": "next(__g)",
                      "raises": "StopIteration"})
        envs.append({
            "name": f"ms_{fn.name}",
            "prelude": prelude,
            "tests": tests,
            "meta": {"generator": fn.name, "args": args, "n_stop": n_stop,
                     "arg_source": sources, "expanded": expanded,
                     "origin": "aether/multistep_worldgen.py"},
        })
    return {"envs": envs, "skipped": skipped, "n_built": len(envs)}
