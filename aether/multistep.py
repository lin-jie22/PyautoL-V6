"""多步判据抽取层（L2 / r138）。

把测试源码里的 setup 绑定抽成 runner 可直接消费的 prelude 语句串，
让 `next(g)` 这类**保留引用**的 call 在多次求值间共享同一个可变对象
（否则每次新建 ⇒ §172 的 1,1 退化）。

## 为什么是新文件，而不是改 extract.py（用户 r138 拍板）

`aether/extract.py` 被 27 份存档的 caliber 钉死；改它本体必触发 27 份
签名红，而救未接归一层契约的部分又会撞 7 产物闸的自豁免红线（r137
刚刹过）。故按 L1 同款增量模式新增本文件：**extract.py 零改动 ⇒ 零
漂移、零连锁**。

## 同源纪律（不另写抽取器）

绑定的 AST **完全复用** `aether.extract.collect_bindings`（:325-358）——
它已实现「同作用域同名两个不同 rhs ⇒ 整条剔除」的语义。本文件只把
它的输出 `{scope: {name: rhs_ast}}` 渲染成语句串，不自带第二份 AST 规则。
"""
from __future__ import annotations

import ast
from typing import Dict

from aether.extract import collect_bindings  # 同源：唯一 AST 抽取器


def extract_prelude(test_src: str, scope: str = "<module>") -> Dict[str, str]:
    """把 `test_src` 中 `scope` 作用域的 setup 绑定渲染成 runner prelude。

    返回 `{绑定名: "name = <ast.unparse(rhs)>"}`，直接可作
    `run_in_sandbox(..., prelude=...)` 的入参（见 L1 契约 A3）。

    - `scope` 默认是 `<module>`；传测试函数名（如 `test_next_g`）取该函数
      作用域的绑定（与 `extract_criteria` 的 row `fn` 字段同源）。
    - 只产出赋值绑定（collect_bindings 已剔除非 Name 目标、同名多 rhs），
      不产出任意语句 ⇒ 无 IO、无 import 注入面；真正的越界拦截由 runner
      的 audit hook 负责（L1 R1 已实测 fail-closed），本层不重复造闸。

    ⛔ 不传 `scope` 时若 `<module>` 无绑定，返回空 dict（老路径不变），
    不猜测、不回退到其它作用域（避免跨函数绑定串味）。
    """
    envs = collect_bindings(test_src)
    binds = envs.get(scope, {})
    return {name: f"{name} = {ast.unparse(rhs)}" for name, rhs in binds.items()}


def extract_prelude_all(test_src: str) -> Dict[str, Dict[str, str]]:
    """返回 `{scope: prelude}` 的全作用域版本，供契约对拍多作用域隔离。"""
    envs = collect_bindings(test_src)
    return {
        scope: {name: f"{name} = {ast.unparse(rhs)}" for name, rhs in binds.items()}
        for scope, binds in envs.items()
    }


def _contains_assert(node: ast.AST) -> bool:
    """子树里是否含 `assert`（含嵌套循环/分支内的 assert）。"""
    return any(isinstance(x, ast.Assert) for x in ast.walk(node))


def extract_setup_prelude(test_src: str, scope: str = "<module>") -> Dict[str, str]:
    """结构型 setup 抽取（B 专项 / r143）：切出**纯 setup 语句**，含循环内方法调用。

    `extract_prelude` 只覆盖 `name = rhs` 简单绑定（L2 同源 collect_bindings），
    对 `for i in xs: obj.add(i)` 这类 setup 无能为力——方法调用不是赋值，
    collect_bindings 收不到；而断言循环里的 `index = obj.index(i)` 又会被
    误收成有害绑定（含未定义 i ⇒ runner import-failed，r141 实测）。

    本函数用**纯 AST 结构判据**（非名字启发式，绕开 r142 死结）：
      - 在 `scope` 函数体（module 层则用模块体）里，按源码顺序保留所有
        **整棵子树不含 `ast.Assert`** 的顶层语句；
      - 每条语句 `ast.unparse` 成独立 prelude 语句串，键用 `setup_0..n` 序号
        （runner 只按 value exec，key 是标签，见 environment.py:254）。
    于是 setup 的 add 循环被保留、断言循环（含 assert 及其 `index=...` 兄弟
    绑定）被整棵排除。这是「归位从宽、判定从严」：少抽一条 setup 顶多让
    判据不可用（runner fail-closed），抽错一条才会假绿——结构规则宁可少抽。

    ⛔ 不调用 collect_bindings（它只认赋值，语义不同），但**不另造 IO/import
    闸**：渲染出的语句仍由 runner 的 audit hook 在 exec 时兜底 fail-closed
    （L1 R1）。未知 scope ⇒ 空 prelude；无 setup 语句 ⇒ 空（老路径不变）。
    """
    tree = ast.parse(test_src)
    if scope == "<module>":
        body = tree.body
    else:
        fn = next((n for n in ast.walk(tree)
                   if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and n.name == scope), None)
        if fn is None:
            return {}
        body = fn.body
    setup = [st for st in body if not _contains_assert(st)]
    return {f"setup_{i}": ast.unparse(st) for i, st in enumerate(setup)}
