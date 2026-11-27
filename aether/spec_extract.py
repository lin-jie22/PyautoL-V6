"""从真实 commit 的测试源码自动提取 SideEffectSpec（r162，用户「继续」授权落地）。

可行性取证 → 报告 §27：真实 commit 自带测试是 spec 的**外部权威**来源
（测试不是被测源码，满足 skill 契约①：标准不可被被测者改写）。本模块把
取证里的 AST 提取逻辑产品化。

能力边界（诚实，⛔ 不可越）
--------------------------
1. 只覆盖**字面形态**：测试用 `write_text(<字面量>)` 造数据、`assert
   list(<迭代器>) == <字面量>` 断言、`rel_seek=<字面量>` 传参。相对断言
   （`tail == ref[-n:]`）、外部数据文件、`tmp_path` 间接数据 ⇒ fail-closed
   返回明确 reason，不猜测（skill 契约③：判定从严）。
2. 提取器只产出 spec 的**字段**（setup/call/expect/reads_limit），不含 gold；
   gold 仍由健康源 `probe_bounded` 实跑取得（契约①）。产出走与手写文件
   **同一** `SPEC_FIELDS` 白名单校验，新通道不旁路任何闸。
3. 「哪个 commit/测试有缺陷」仍需外部输入；本模块是「给定测试 → 自动转
   spec → 搜修复」，不是系统自主发现缺陷。
4. 单形态取证，不外推「任意 repo 测试都能转 spec」（规则 74）。
"""
from __future__ import annotations

import ast
from typing import Any, Dict, Optional

#: 观察包装读次数上限（与 sideeffect_worldgen 的 BoundedIO 默认值一致）。
#: 是观察面自身的防挂死保险，与 spec.reads_limit（gold 搜索上界）分开。
_OBS_MAX_READS = 100


def _literal(node: ast.AST) -> tuple[bool, Any]:
    """只认可 literal_eval 的常量；相对断言/名字/下标/调用一律拒。"""
    try:
        return True, ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return False, None


class SpecExtractError(ValueError):
    """fail-closed：测试形态不可自动提取，带明确 reason。"""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def extract_spec_fields(test_source: str, test_name: str,
                        *, obs_max_reads: int = _OBS_MAX_READS) -> Dict[str, Any]:
    """从测试源码提取 spec 四字段；不可提取则抛 SpecExtractError(reason)。

    纯函数：同一 (test_source, test_name) 恒得同一结果；不含任何测试名/数据
    特判（反证见 contract_spec_extract_test.py A 组）。⛔ 不注入 gold。
    """
    if not isinstance(test_source, str) or not test_source.strip():
        raise SpecExtractError("empty_test_source")
    if obs_max_reads < 1:
        raise SpecExtractError("bad_obs_max_reads")
    try:
        tree = ast.parse(test_source)
    except SyntaxError as exc:
        raise SpecExtractError("test_syntax_error") from exc

    fn = next((n for n in tree.body
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
               and n.name == test_name), None)
    if fn is None:
        raise SpecExtractError("test_not_found")

    # 1) 字面数据：任何 <obj>.write_text(<literal>) 的首参
    data_ok = data = False
    for n in ast.walk(fn):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr == "write_text" and n.args):
            data_ok, data = _literal(n.args[0])
            if data_ok and isinstance(data, str):
                break
    if not (data_ok and isinstance(data, str)):
        raise SpecExtractError("data_not_literal")

    # 2) 产出断言（外部权威 expect）：assert <call>(<it>) == <literal>
    expect_ok = expect = False
    it_var: Optional[str] = None
    for n in ast.walk(fn):
        if not isinstance(n, ast.Assert) or not isinstance(n.test, ast.Compare):
            continue
        cmp = n.test
        if len(cmp.ops) != 1 or not isinstance(cmp.ops[0], ast.Eq):
            # 非等值断言 ⇒ refuse
            continue
        #: 字面性统一交给 _literal（[] / [{'a':1}] 是 ast.List/Dict 而非
        #: ast.Constant，不能在此预筛；相对断言 ref[-n:] 由 literal_eval 拒）
        lhs = cmp.left
        if (isinstance(lhs, ast.Call) and isinstance(lhs.func, ast.Name)
                and lhs.func.id == "list" and lhs.args
                and isinstance(lhs.args[0], ast.Name)):
            expect_ok, expect = _literal(cmp.comparators[0])
            it_var = lhs.args[0].id
            if expect_ok:
                break
    if not expect_ok or it_var is None:
        raise SpecExtractError("expect_relative_or_not_literal")

    # 3) 被测迭代器构造：it_var = <Ctor>(<fo>, ..., rel_seek=<literal>)
    ctor: Optional[str] = None
    rel_seek_ok = rel_seek = False
    for n in ast.walk(fn):
        if not isinstance(n, ast.Assign) or not isinstance(n.value, ast.Call):
            continue
        targets = [t.id for t in n.targets if isinstance(t, ast.Name)]
        if it_var not in targets or not isinstance(n.value.func, ast.Name):
            continue
        ctor = n.value.func.id
        for kw in n.value.keywords:
            if kw.arg == "rel_seek":
                rel_seek_ok, rel_seek = _literal(kw.value)
        break
    if ctor is None:
        raise SpecExtractError("ctor_not_found")
    if not rel_seek_ok:
        raise SpecExtractError("rel_seek_not_literal")

    setup = ("__fo = BoundedIO(%r, max_reads=%d)\n"
             "__it = %s(__fo, rel_seek=%r)" % (data, obs_max_reads, ctor, rel_seek))
    return {
        "setup": setup,
        "call": "list(__it)",
        "expect": expect,
        "reads_limit": obs_max_reads,
    }
