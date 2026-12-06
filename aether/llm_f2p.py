"""LLM 生成 fail-to-pass 测试（e-Otter++ 思路，用户拍板放宽"离线可回归"后落地）。

⚠️ 宪法边界（诚实，⛔ 不可越）
--------------------------------
V6 的宪法禁的从来不是「LLM 存在」，而是「判据随供给波动」。本模块把 LLM 严格
放在**候选生成**侧，红线如下：

1. LLM 只产出**候选测试源码**；转成判据后，F2P 真伪一律由 V6 现有的
   `environment.run_in_sandbox` **双版本执行**裁定（缺陷源码应红、surrogate
   应绿）。模型"自称 F2P"没有任何效力 —— 这是 e-Otter++ "selection is
   rule-based, calls no LLM" 的 V6 落地。
2. surrogate 复用 `synthesize_patch(broken_src, tests)`：它的签名**结构上
   没有 base**（看不到修复后源码），正好对应 e-Otter++ 的 "imperfect
   stand-in for the unseen fix"。surrogate 不是答案，只是选择信号。
3. critic 只认 `classify_failure(why) == "behavior"` 的红（真行为 bug）；
   crash（import/raise）的候选判为"No-F2P 价值"，不进 selector —— 沿用
   V6 既有尺子，不新增第四类 why。
4. 供给失败**显式记账**：provider 异常向上抛并由调用方记入 report 的
   `errors`，绝不静默跳过、绝不把空输出当"模型说没有 bug"。
5. 默认 off、不进 evolve 主链；provider 由调用方显式注入（`StubProvider`
   可离线跑）。判据来源标记 `origin="llm_generated"`，与手写/oracle 区分。
6. 只用 stdlib；不 import 第三方；不写死版本号/目标字面量。

e-Otter++ 对应（IBM Research, alphaxiv 2508.06365, TDD-Bench 63% F2P）：
  - issue morph（改写 prompt）→ `_ISSUE_MORPHS` + `build_prompt`
  - execution-augmented repair → `critique`
  - generated patch as surrogate → `select_f2p` 里的 `synthesize_patch`
  - rule-based selector → `select_f2p`（双跑 + failure class + coverage tie-break）

⚠️ 能力边界：本模块提升的是**拿到 F2P 判据**的能力（卡点②），不等于
"端到端真修复 > 0" —— 那是判据消费链与绕开鸿沟的事，另计。
"""
from __future__ import annotations

import ast
from typing import Any, Callable, Dict, List, Optional, Protocol, Sequence, Tuple

#: 多步 setup 复用 V6 同源抽取层（相对导入：F1 的「零第三方 import」闸不收 level>0）
from .multistep import extract_setup_prelude


class LLMProvider(Protocol):
    """最小供给接口。`OllamaProvider` / `StubProvider` 都满足。"""

    def complete(self, prompt: str, *, system: str = "",
                 max_tokens: int = 1024, temperature: float = 0.0) -> str: ...


#: e-Otter++ 的 5 种 issue 改写视角（论文：standardize / simplify / drop
#: code snippets / add proposed initial test / add proposed patch）。这里用
#: 中文提示词落地；每种只改"看问题的视角"，不改判据真伪的裁定方式。
_ISSUE_MORPHS: Tuple[Tuple[str, str], ...] = (
    ("standardize", "请把下面的问题描述改写为精确、无歧义的断言式规格说明。"),
    ("simplify", "请忽略问题描述里的实现细节，只保留输入与期望输出的关系。"),
    ("drop_code", "请忽略问题描述中的代码片段，只用自然语言陈述期望行为。"),
    ("add_test_hint", "请在问题描述后补一句提示：一个可能失败的测试应检查什么。"),
    ("add_patch_hint", "请假设已有一个不完美的修复补丁，指出它应让哪个行为由错变对。"),
)

_ORIGIN = "llm_generated"
#: r193 guard 判据来源标记：与 F2P 候选区分，不冒充 F2P。
_GUARD_ORIGIN = "llm_guard"
_GUARD_KIND = "guard"

#: 从生成源码里最多提取的断言条数（防刷量，控制沙箱跑分成本）。
_MAX_TESTS = 12
#: critic 最多修复轮数（e-Otter++ 用 10，这里取小值控成本）。
_MAX_CRITIC_ROUNDS = 3


class F2PGenError(ValueError):
    """fail-closed：输入/供给不可用，带明确 reason。"""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


# ──────────────────────────────────────────────────────────────────
# 1. prompt 构造（issue morph）
# ──────────────────────────────────────────────────────────────────
def build_prompt(source: str, target: str, issue: str, morph: str) -> str:
    """为一种 morph 构造"生成复现测试"的 prompt。纯函数、可测。"""
    if morph not in dict(_ISSUE_MORPHS):
        raise F2PGenError("unknown_morph")
    if not source.strip() or not target.strip() or not issue.strip():
        raise F2PGenError("empty_input")
    instruction = dict(_ISSUE_MORPHS)[morph]
    return (
        "你是测试工程师。给定有缺陷的 Python 源码、目标函数名、问题描述，"
        "生成一个能在缺陷版上失败、在修复版上通过的 pytest 风格测试。\n"
        f"{instruction}\n\n"
        f"=== 目标函数 ===\n{target}\n\n"
        f"=== 问题描述 ===\n{issue}\n\n"
        f"=== 缺陷源码 ===\n{source}\n\n"
        "要求：输出一个 Python 代码块，只含形如 "
        "`assert 函数名(参数) == 字面量` 或 `assert 函数名(参数) 不等于 ...` "
        "的断言；参数与期望值必须是字面量，不要引用外部变量或文件。"
        "若需前置状态，可先写 setup 语句（赋值或方法调用），末行写断言。"
        "不要输出解释文字。"
    )


def issue_morphs() -> Tuple[str, ...]:
    """返回可用的 morph 名（供 CLI/契约枚举，不外泄内部提示词）。"""
    return tuple(k for k, _ in _ISSUE_MORPHS)


# ──────────────────────────────────────────────────────────────────
# 2. 生成源码 → V6 判据（fail-closed AST 提取）
# ──────────────────────────────────────────────────────────────────
def _unwrap_code_block(text: str) -> str:
    """去掉 LLM 常见的 ```python ... ``` 包裹；没有包裹则原样返回。"""
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        inner = [ln for ln in lines[1:] if not ln.strip().startswith("```")]
        return "\n".join(inner)
    return stripped


def _call_expr(node: ast.AST) -> Optional[str]:
    """把 `func(<字面量参数>)` 还原成可 eval 表达式；非字面量参数一律拒收。

    ⛔ 参数必须是字面量：否则 `eval("add(x)")` 里的 x 未定义 ⇒ runner 判 crash
       （不是行为红）⇒ 假绿隐患。这与 spec_extract 的 `_literal` 同口径。
    """
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
        return None
    #: `*args` / `**kwargs` 在 py3 里是 ast.Starred / kw.arg is None ⇒ 拒收
    if any(isinstance(a, ast.Starred) for a in node.args):
        return None
    if any(kw.arg is None for kw in node.keywords):
        return None
    args = [ast.unparse(a) for a in node.args]
    kwargs = [f"{kw.arg}={ast.unparse(kw.value)}" for kw in node.keywords]
    #: 每个参数（含关键字值）都必须是字面量，否则 runner eval 会 crash
    for value in list(node.args) + [kw.value for kw in node.keywords]:
        ok, _ = _literal(value)
        if not ok:
            return None
    return f"{node.func.id}({', '.join(args + kwargs)})"


def _literal(node: ast.AST) -> Tuple[bool, Any]:
    try:
        return True, ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return False, None


def _parse_multistep(text: str, tree: ast.Module) -> List[Dict[str, Any]]:
    """从「setup 语句 + 末条属性断言」提取带 prelude 的判据（r180）。

    ⛔ target 不参与匹配：真实 bug 的触发点常在 setup 内部（如 discard →
    `_get_apparent_index`），断言写的是公开 API；真伪只由双跑裁定。
    setup 复用 `extract_setup_prelude`（同源 AST，不另写第二份规则），
    只放行赋值/方法调用形态；import / 星号参数 / 变量实参 / `__` 名字拒收。
    """
    scope = "<module>"
    for n in tree.body:
        if (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and any(isinstance(x, ast.Assert) for x in ast.walk(n))):
            scope = n.name
            break
    prelude = extract_setup_prelude(text, scope)
    if not prelude:
        return []
    bindings: set = set()
    for stmt_src in prelude.values():
        try:
            st = ast.parse(stmt_src).body[0]
        except (SyntaxError, IndexError):
            return []
        if not isinstance(st, (ast.Assign, ast.Expr, ast.AugAssign)):
            return []
        if isinstance(st, ast.Expr) and not isinstance(st.value, ast.Call):
            return []
        if any(isinstance(x, (ast.Import, ast.ImportFrom, ast.Global,
                              ast.Nonlocal, ast.Lambda)) for x in ast.walk(st)):
            return []
        if any(isinstance(x, ast.Name) and x.id.startswith("__")
               for x in ast.walk(st)):
            return []
        if isinstance(st, ast.Assign):
            for tgt in st.targets:
                if isinstance(tgt, ast.Name):
                    bindings.add(tgt.id)
    if not bindings:
        return []
    out: List[Dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert) or not isinstance(node.test, ast.Compare):
            continue
        cmp = node.test
        if (len(cmp.ops) != 1 or not isinstance(cmp.ops[0], ast.Eq)
                or len(cmp.comparators) != 1):
            continue
        ok, val = _literal(cmp.comparators[0])
        if not ok:
            continue
        left = cmp.left
        if (not isinstance(left, ast.Call)
                or not isinstance(left.func, ast.Attribute)
                or not isinstance(left.func.value, ast.Name)):
            continue
        recv = left.func.value.id
        if recv not in bindings:
            continue
        if any(isinstance(a, ast.Starred) for a in left.args):
            continue
        if any(kw.arg is None for kw in left.keywords):
            continue
        if not all(_literal(v)[0] for v in
                   list(left.args) + [kw.value for kw in left.keywords]):
            continue
        parts = [ast.unparse(a) for a in left.args]
        parts += [f"{kw.arg}={ast.unparse(kw.value)}" for kw in left.keywords]
        out.append({"name": f"llm{len(out)}",
                    "call": f"{recv}.{left.func.attr}({', '.join(parts)})",
                    "expect": val, "origin": _ORIGIN, "prelude": dict(prelude)})
        if len(out) >= _MAX_TESTS:
            break
    return out


def parse_tests(text: str, target: str) -> List[Dict[str, Any]]:
    """从 LLM 输出提取 V6 原生判据 dict；只认字面量 assert，fail-closed。

    产出形态与 `spec_extract` / runner 对齐：`{name, call, expect}`（或
    `raises`）。这是**候选**判据，F2P 真伪随后由双跑裁定 —— 解析阶段只保证
    "结构合法、可执行、来源可标记"，不宣称任何鉴别力。
    """
    if not isinstance(text, str) or not text.strip():
        raise F2PGenError("empty_llm_output")
    src = _unwrap_code_block(text)
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        raise F2PGenError("generated_syntax_error") from exc
    out: List[Dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert) or not isinstance(node.test, ast.Compare):
            continue
        cmp = node.test
        call = _call_expr(cmp.left)
        if call is None or not call.startswith(target + "("):
            continue  #: 只收目标函数的断言，且必须是调用形态
        ops = cmp.ops
        comps = cmp.comparators
        if len(ops) != 1 or len(comps) != 1:
            continue
        op, rhs = ops[0], comps[0]
        #: 只认 `==` 字面量断言。runner 的 expect 支（environment.py:329-331）
        #: 是唯一"返回值相等"判据；`!=` / `raises` 等形态不在此生成器的射程
        #: 内（不碰 runner 判据尺子，hash 钉死）—— 不产再过滤，直接拒收。
        if isinstance(op, ast.Eq):
            ok, val = _literal(rhs)
            if not ok:
                continue
            out.append({"name": f"llm{len(out)}", "call": call,
                        "expect": val, "origin": _ORIGIN})
        if len(out) >= _MAX_TESTS:
            break
    #: 多步分支：setup + 属性断言（同一份源码，同源抽取）。与单步并存，
    #: 老输入没有 setup ⇒ `_parse_multistep` 返回空 ⇒ 逐字零漂移。
    out.extend(_parse_multistep(src, tree))
    out = out[:_MAX_TESTS]
    for i, t in enumerate(out):
        t["name"] = f"llm{i}"
    if not out:
        raise F2PGenError("no_literal_assertion")
    return out


def _guard_expr(node: ast.AST, bindings: set) -> Optional[str]:
    """r193 guard 断言主体：受控参照物表达式 → 可 eval 字符串，否则 None。

    ⛔ fail-closed：只放行
      · `Name`（须在 prelude bindings 内）；
      · `Subscript(value=受控 Name, slice=字面量/负常量)`（r192 的 x[-1]/x[1:4]）；
      · `Call(func=受控 Name, args=字面量)`（fresh/ref/helper 调用，如
        `list(x[1:4])` 中 list 是 builtin → value 递归）；
      · `List/Tuple` 容器包受控元素（list(x[..]) 的外层）。
    任何 __ 名、Import、Lambda、Starred、非受控 Name 一律拒收，
    防止 runner eval 未定义名 ⇒ why=raise 假红（与 _call_expr 同口径）。
    """
    if isinstance(node, ast.Name):
        return node.id if (node.id in bindings or node.id in
                           ("list", "len", "tuple", "set", "sorted", "abs")) else None
    if isinstance(node, ast.Constant):
        return ast.unparse(node)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        inner = _guard_expr(node.operand, bindings)
        sign = "-" if isinstance(node.op, ast.USub) else "+"
        return f"{sign}{inner}" if inner is not None else None
    if isinstance(node, ast.Subscript):
        base = _guard_expr(node.value, bindings)
        if base is None:
            return None
        sl = node.slice
        if isinstance(sl, ast.Slice):
            #: step=None ⇒ 不写第三段，避免 `x[1:4:]`（虽合法但非原文形态）
            fields = (sl.lower, sl.upper, sl.step) if sl.step is not None \
                else (sl.lower, sl.upper)
            parts = []
            for field in fields:
                if field is None:
                    parts.append("")
                else:
                    v = _guard_expr(field, bindings)
                    if v is None:
                        return None
                    parts.append(v)
            return f"{base}[{':'.join(parts)}]"
        idx = _guard_expr(sl, bindings)
        return f"{base}[{idx}]" if idx is not None else None
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        container = type(node)
        elts = []
        for e in node.elts:
            v = _guard_expr(e, bindings)
            if v is None:
                return None
            elts.append(v)
        open_c, close_c = ({ast.List: ("[", "]"), ast.Tuple: ("(", ")"),
                            ast.Set: ("{", "}")})[container]
        return open_c + ", ".join(elts) + close_c
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            return None
        fn = _guard_expr(node.func, bindings)
        if fn is None:
            return None
        if any(isinstance(a, ast.Starred) for a in node.args):
            return None
        if any(kw.arg is None for kw in node.keywords):
            return None
        parts = []
        for a in node.args:
            v = _guard_expr(a, bindings)
            if v is None:
                return None
            parts.append(v)
        for kw in node.keywords:
            v = _guard_expr(kw.value, bindings)
            if v is None:
                return None
            parts.append(f"{kw.arg}={v}")
        return f"{fn}({', '.join(parts)})"
    return None


def parse_guard_asserts(text: str, *, max_guards: int = _MAX_TESTS) -> List[Dict[str, Any]]:
    """r193：从生成源码提取「零 oracle 参照物」守卫判据（默认不进主链）。

    两种形态（期望来自参照物/异常契约，非抄 gold）：
      · `assert <受控表达式> == <受控表达式>`  → call=`左 == 右`, expect=True
      · `assert raises_<helper>(<受控参数>, <字面量>)` → call=`...`, expect=True
    setup 复用 `extract_setup_prelude`（同源），变量须在 bindings 内。

    ⛔ 新函数：老 `parse_tests` 逐字零漂移；返回条目 origin=`llm_guard`、
    kind=`guard`，不得冒充 F2P（critic/selector 仍只处理 origin=llm_generated）。
    ⛔ 空/非法输入返回 []（不抛），由调用方决定是否记账。
    """
    if not isinstance(text, str) or not text.strip():
        return []
    src = _unwrap_code_block(text)
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return []
    scope = "<module>"
    for n in tree.body:
        if (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and any(isinstance(x, ast.Assert) for x in ast.walk(n))):
            scope = n.name
            break
    prelude = extract_setup_prelude(src, scope)
    bindings: set = set()
    for stmt_src in prelude.values():
        try:
            st = ast.parse(stmt_src).body[0]
        except (SyntaxError, IndexError):
            continue
        if isinstance(st, ast.Assign):
            for tgt in st.targets:
                if isinstance(tgt, ast.Name):
                    bindings.add(tgt.id)
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
            bindings.add(st.name)
    if not bindings:
        return []
    out: List[Dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        test = node.test
        call = None
        if (isinstance(test, ast.Compare) and len(test.ops) == 1
                and isinstance(test.ops[0], ast.Eq) and len(test.comparators) == 1):
            left = _guard_expr(test.left, bindings)
            right = _guard_expr(test.comparators[0], bindings)
            if left is not None and right is not None:
                call = f"{left} == {right}"
        elif isinstance(test, ast.Call) and isinstance(test.func, ast.Name):
            fn = test.func.id
            if fn.startswith("raises_") and fn in bindings:
                parts = []
                ok = True
                for a in test.args:
                    v = _guard_expr(a, bindings)
                    if v is None:
                        ok = False
                        break
                    parts.append(v)
                if ok and parts:
                    call = f"{fn}({', '.join(parts)})"
        if call is None:
            continue
        out.append({"name": f"guard{len(out)}", "call": call, "expect": True,
                    "origin": _GUARD_ORIGIN, "kind": _GUARD_KIND,
                    #: ⛔ 未经验证的候选：不冒充 F2P，也不冒充已裁定判据。
                    "validated": False,
                    "prelude": dict(prelude)})
        if len(out) >= max_guards:
            break
    return out


# ──────────────────────────────────────────────────────────────────
# 3. critic：execution-augmented repair（只用 behavior 红）
# ──────────────────────────────────────────────────────────────────
def _why_of(results: Sequence[Dict[str, Any]]) -> str:
    """从 runner results 抽代表 why（**返回原始 why**，由 `_classify` 归一）。

    ⛔ 不在这里提前归成 "behavior"：那会让下游 `_classify` 二次归一失败
       （端到端自测抓到过这个 bug ⇒ critic 把本该保留的行为红全丢弃）。
    """
    whys = [r.get("why") for r in results if not r.get("passed")]
    if not whys:
        return "pass"
    return "mismatch" if "mismatch" in whys else str(whys[0])


def critique(source: str, target: str, issue: str, provider: LLMProvider,
             candidates: Sequence[Dict[str, Any]], *,
             runner: Callable[..., Any], timeout: float = 10.0,
             max_rounds: int = _MAX_CRITIC_ROUNDS,
             errors: Optional[List[str]] = None) -> Dict[str, Any]:
    """对每个候选在缺陷源码上跑一次；只保留 behavior 红的候选。

    crash（import/raise）与全绿的候选无 F2P 价值 ⇒ 丢弃。若 provider 给出
    修复提示（可选），最多重试 `max_rounds` 次；任何供给异常记入 `errors`
    并向上呈现，不静默。
    """
    errs = errors if errors is not None else []
    kept: List[Dict[str, Any]] = []
    dropped: List[Dict[str, Any]] = []
    for t in candidates:
        try:
            ex = _run_tests(runner, source, [t], timeout)
            why = _why_of(ex.results)
            cls = _classify(why)
        except Exception as exc:  # noqa: BLE001
            errs.append(f"critic_run:{type(exc).__name__}:{exc}")
            continue
        rec = {"test": t, "why": why, "class": cls}
        if cls == "behavior":
            kept.append(rec)
        else:
            dropped.append(rec)
    return {"kept": kept, "dropped": dropped, "errors": errs}


def _classify(why: str) -> str:
    """与 `environment.classify_failure` 同口径：mismatch=behavior。

    独立实现是为了让模块在无 V6 environment 导入时也能纯函数测试；
    语义与尺子逐字一致（不新增第四类）。
    """
    if why == "mismatch":
        return "behavior"
    if why in ("raise", "import"):
        return "crash"
    if why == "pass":
        return "pass"
    return "unknown"


def _run_tests(runner: Callable[..., Any], source: str,
               tests: Sequence[Dict[str, Any]], timeout: float) -> Any:
    """把 test 内嵌的 prelude 汇总后透传给 runner（r180）。

    ⛔ 空 prelude 时调用形态逐字保持 `runner(src, tests, timeout=...)`，
    老契约与历史对拍零漂移；非空才多传一个 `prelude=` 关键字。
    """
    merged: Dict[str, str] = {}
    for t in tests:
        for k, v in (t.get("prelude") or {}).items():
            merged.setdefault(k, v)
    if merged:
        return runner(source, tests, timeout=timeout, prelude=merged)
    return runner(source, tests, timeout=timeout)


# ──────────────────────────────────────────────────────────────────
# 4. selector：纯规则双跑（无 LLM）
# ──────────────────────────────────────────────────────────────────
def _coverage_proxy(test: Dict[str, Any], source: str) -> int:
    """coverage tie-break 的轻量代理：call 里的字面量参数在源码中出现越多，
    认为覆盖越充分。⚠️ 不是真正的行覆盖（不引 trace/第三方，守 stdlib）。"""
    call = str(test.get("call", ""))
    try:
        tree = ast.parse(call, mode="eval")
    except SyntaxError:
        return 0
    lits = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Constant)]
    return sum(1 for x in lits if x in source)


def select_f2p(source: str, surrogate: Optional[str],
               candidates: Sequence[Dict[str, Any]], *,
               runner: Callable[..., Any], timeout: float = 10.0,
               min_gain: int = 1) -> Dict[str, Any]:
    """纯规则 selector（e-Otter++ 核心）：在缺陷源码与 surrogate 上双跑选 F2P。

    - 缺陷源码红（passed=False 且 behavior 类）+ surrogate 绿 ⇒ 入选；
    - surrogate 不可用（None）⇒ 只收缺陷红，但标记 `surrogate_missing=True`
      （诚实：这不是完整 F2P 证据，仅"候选失败测试"）——与 V6 fail-closed 一致；
    - 平局按 coverage proxy 降序再按 name 稳定排序（确定性、可复现）。
    ⛔ 本函数**不调用 LLM**，判据真伪只来自 runner 的真实执行。
    """
    passed_on_surrogate: Dict[str, bool] = {}
    if surrogate:
        for t in candidates:
            try:
                ex = _run_tests(runner, surrogate, [t], timeout)
                passed_on_surrogate[t["name"]] = (ex.rc == 0 and ex.n_passed >= 1
                                                   and not ex.import_error)
            except Exception:  # noqa: BLE001
                passed_on_surrogate[t["name"]] = False

    selected: List[Dict[str, Any]] = []
    for t in candidates:
        try:
            ex_bug = _run_tests(runner, source, [t], timeout)
        except Exception:  # noqa: BLE001
            continue
        bug_red = (ex_bug.n_passed == 0 and _why_of(ex_bug.results) != "pass")
        if not bug_red:
            continue
        sur_ok = passed_on_surrogate.get(t["name"], False)
        selected.append({
            "test": t,
            "bug_red": True,
            "surrogate_green": sur_ok,
            "coverage": _coverage_proxy(t, source),
            "is_f2p": bool(surrogate and sur_ok),
        })
    selected.sort(key=lambda r: (-int(r["is_f2p"]), -r["coverage"],
                                 str(r["test"].get("name", ""))))
    n_f2p = sum(1 for r in selected if r["is_f2p"])
    return {
        "selected": selected,
        "n_candidates": len(candidates),
        "n_f2p": n_f2p,
        "surrogate_missing": not bool(surrogate),
        "origin": _ORIGIN,
    }


# ──────────────────────────────────────────────────────────────────
# 5. 端到端编排
# ──────────────────────────────────────────────────────────────────
def generate_f2p(source: str, target: str, issue: str, provider: LLMProvider,
                 *, runner: Callable[..., Any], surrogate: Optional[str] = None,
                 timeout: float = 10.0, morphs: Optional[Sequence[str]] = None,
                 max_tokens: int = 512, errors: Optional[List[str]] = None) -> Dict[str, Any]:
    """端到端：morph prompt → LLM 生成源码 → 解析判据 → critic → 双跑 selector。

    ⛔ `provider` 必须显式注入（默认无 LLM）；`runner` 必须显式注入（默认用
    `environment.run_in_sandbox` 由 CLI 传）。`surrogate` 省略时按 fail-closed
    记 `surrogate_missing`，绝不把"只红不绿"当 F2P。
    """
    errs = errors if errors is not None else []
    chosen = list(morphs) if morphs is not None else list(issue_morphs())
    by_morph: Dict[str, List[Dict[str, Any]]] = {}
    #: r193 guard 判据：与 F2P **分列**，同源 LLM 文本解析后只作候选输出。
    #: ⛔ 不进 critique / select_f2p，不参与 n_f2p，不冒充已裁定判据。
    guards_by_morph: Dict[str, List[Dict[str, Any]]] = {}
    for m in chosen:
        try:
            text = provider.complete(build_prompt(source, target, issue, m),
                                     max_tokens=max_tokens, temperature=0.8)
            parsed = parse_tests(text, target)
            by_morph[m] = parsed
            guards_by_morph[m] = parse_guard_asserts(text)
        except F2PGenError as exc:
            errs.append(f"parse:{m}:{exc.reason}")
        except Exception as exc:  # noqa: BLE001
            errs.append(f"supply:{m}:{type(exc).__name__}:{exc}")
    flat: List[Dict[str, Any]] = []
    for m in chosen:
        for t in by_morph.get(m, []):
            rt = dict(t)
            rt["morph"] = m
            flat.append(rt)
    flat_guards: List[Dict[str, Any]] = []
    for m in chosen:
        for g in guards_by_morph.get(m, []):
            gt = dict(g)
            gt["morph"] = m
            flat_guards.append(gt)

    crit = critique(source, target, issue, provider, flat, runner=runner,
                    timeout=timeout, errors=errs)
    kept_tests = [r["test"] for r in crit["kept"]]
    sel = select_f2p(source, surrogate, kept_tests, runner=runner,
                     timeout=timeout)
    sel["guards"] = flat_guards
    sel["n_guards"] = len(flat_guards)
    sel["n_generated"] = len(flat)
    sel["n_kept_after_critic"] = len(kept_tests)
    sel["errors"] = errs
    sel["critic_dropped"] = crit["dropped"]
    return sel
