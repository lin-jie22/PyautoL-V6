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
