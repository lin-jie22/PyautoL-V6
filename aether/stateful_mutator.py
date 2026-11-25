"""状态机变异算子（r145，最小切口）：注入「第 n 次才错」的 bug。

⛔ 为什么是**新文件**而不是给 `aether/environment.py::_Mutator` 加一个 `visit_*`：

1. `DEFAULT_MUTATION_KINDS` / `ALL_MUTATION_KINDS` 是**判据口径**（尺子）——
   加一个 kind 会让 `contract_sampling_test` 的平衡采样、`contract_worldgen_test:252`
   的 6-tuple、`mutation_sites` 的 `which` 点位全部换口径，既有账本不可比
   （`environment.py:1258` 的注释把这叫「偷偷改了考卷」）。
2. `environment.py` 的 hash 被 r137 归一层登记新旧双值；改它会引入连锁。
3. 本算子是**新实验维度**，默认不进任何生产 kind 全集；只有显式调用才生效。

⇒ 新文件承载、零改 environment.py、零 kind 全集漂移、零存档连锁。

算子语义（纯 AST 结构判据）：
- 候选：函数体内含 `Yield`/`YieldFrom` 的生成器函数。
- 变异：「终止条件丢失」——删掉函数体末尾的 `Return`，在末尾追加
  `while True: yield <最后一个 yield 的值>`，使生成器永不终止。
- 这是**只有多步判据能区分**的 bug 类：单步 `next(once())` 健康/变异都返回
  第一个值；多步 `first=1, second=raises StopIteration` 健康 2/2、变异 1/2
  （第二次该抛没抛 ⇒ why=mismatch ⇒ behavior 强题，非 crash）。

fail-closed：无候选点位 / 变异点变不动 ⇒ 抛 `ValueError`（与原 `mutate_source`
「语法错误不静默返回原文」同源），绝不产出「看起来合成成功但什么都没变」的假任务。
"""

from __future__ import annotations

import ast
from typing import Any, Dict, Iterable, List, Optional, Tuple

#: 本算子的 kind 名（独立命名空间，不进 environment 的 kind 全集）。
STATEFUL_KIND = "stateful"

#: r155 新增**第二种**形态：比较/算术算子翻转。「easy 层」的供给——
#: 它造成的 bug 能被生产唯一的通用修法 `revert_control_flow` 修好
#: （它按同遍历序把 Compare.ops / BinOp.op 对齐回基线），因此
#: `classify_difficulty` 执行判据会把它标成 easy。
#: ⛔ 与 `stateful`（终止丢失，恒 hard）**不共用节点、不共用 which 序列**：
#:    老形态的 task_id `ms::<env>::s<i>` 与全部读数逐字不变。
STATEFUL_OP_KIND = "stateful_op"

#: 逐字固定的算子替换表。⛔ 只改**算子**，不改操作数/字面量 ⇒ 通用修法
#:    能且只能靠"对齐回基线"修好它；不碰 `while True: yield` 形态 ⇒
#:    gen-return 候选对这类 bug 零命中（反证：easy 层不与正解恒绿重合）。
#: 取值经只读取证筛过：backoff_iter `Eq→NotEq`、factor `Gt→GtE`、
#: xfrange `Mult→Add` 都是真 F2P（末步转红）且 `revert_control_flow` 修复后
#: 全判据绿；其余条目是同一张表的确定性补全，不是逐个实测的收益声明。
_CMP_FLIP: Dict[type, type] = {
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq,
    ast.Lt: ast.LtE, ast.LtE: ast.Lt,
    ast.Gt: ast.GtE, ast.GtE: ast.Gt,
    ast.Is: ast.IsNot, ast.IsNot: ast.Is,
    ast.In: ast.NotIn, ast.NotIn: ast.In,
}
_BIN_FLIP: Dict[type, type] = {
    ast.Add: ast.Mult, ast.Sub: ast.Add, ast.Mult: ast.Add,
    ast.Div: ast.Add, ast.FloorDiv: ast.Div, ast.Mod: ast.FloorDiv,
    ast.Pow: ast.Mult,
}


class StatefulMutator(ast.NodeTransformer):
    """AST 级状态机变异：与 `_Mutator` 同款 `which` 选点 + `site_kinds` 点位表。

    ⛔ `which=-1` 为探针模式：永不命中，走完整棵树 ⇒ `site_kinds` 拿到全部点位，
    保证「点位枚举」与「真实变异」同源（同一类的同一次遍历）。
    """

    def __init__(self, which: int = 0, kinds: Iterable[str] = (STATEFUL_KIND,)):
        if isinstance(kinds, str):
            raise TypeError(
                f"kinds 应是 Iterable[str]，实得 str {kinds!r}（set(str) 会拆成字符）")
        self.which = which
        self.kinds = set(kinds)
        self.seen = 0
        self.done = False
        self.desc = ""
        self.site_kinds: List[str] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        return self._visit_gen(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        return self._visit_gen(node)

    def _last_yield_value(self, node: ast.AST) -> Optional[ast.expr]:
        """取函数体里最后一个非空 `yield` 的值节点（深拷一份，避免复用原节点）。"""
        last: Optional[ast.expr] = None
        for x in ast.walk(node):
            if isinstance(x, ast.Yield) and x.value is not None:
                last = x.value
        if last is None:
            return None
        return _clone_expr(last)

    def _visit_gen(self, node: ast.AST) -> ast.AST:
        self.generic_visit(node)
        if STATEFUL_KIND not in self.kinds:
            return node
        is_gen = any(isinstance(x, (ast.Yield, ast.YieldFrom))
                     for x in ast.walk(node))
        if not is_gen:
            return node

        self.seen += 1
        self.site_kinds.append(STATEFUL_KIND)
        if self.done or self.seen - 1 != self.which:
            return node

        val = self._last_yield_value(node)
        if val is None:
            #: 生成器但所有 yield 都是裸 `yield`（产 None）——变不动，不静默。
            return node

        name = getattr(node, "name", "<anon>")
        # 规则：删末尾 Return，追加可达的无限 yield。
        body = [s for s in node.body if not isinstance(s, ast.Return)]
        if not body:
            return node
        body.append(ast.While(
            test=ast.Constant(value=True),
            body=[ast.Expr(value=ast.Yield(value=val))],
            orelse=[],
        ))
        node.body = body
        self.done = True
        self.desc = f"状态机终止条件丢失：{name}() 的 return→无限 yield"
        return node


def _op_sites(tree: ast.AST) -> List[Tuple[Any, int, str]]:
    """r155：`stateful_op` 的全部点位（整份源码，按 `ast.walk` 序）。

    ⛔ 与真实变异**同源**：枚举和实际改写调用同一个函数、同一棵树，
       否则 `which=i` 会指向另一处节点（第 13 条：名单与消费同源）。
    """
    out: List[Tuple[Any, int, str]] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Compare):
            for i, op in enumerate(n.ops):
                if type(op) in _CMP_FLIP:
                    out.append((n, i, "cmp"))
        elif isinstance(n, ast.BinOp):
            if type(n.op) in _BIN_FLIP:
                out.append((n, 0, "bin"))
    return out


def mutate_stateful_op(source: str, which: int = 0) -> Tuple[str, str]:
    """r155 easy 形态：把第 `which` 个比较/算术算子翻转一次。

    ⛔ 只改算子、不改操作数：通用修法 `revert_control_flow` 按同遍历序把
       算子对齐回基线即可修好 ⇒ 执行判据分类为 easy（不是靠标注）。
       `which` 越界 / 无点位 ⇒ `ValueError`（与老形态同款 fail-closed）。
    """
    tree = ast.parse(source)
    sites = _op_sites(tree)
    if not sites or which < 0 or which >= len(sites):
        raise ValueError(
            f"没有可翻转的算子点位（which={which}；n_sites={len(sites)}）")
    node, pos, kind = sites[which]
    before = type(node.ops[pos] if kind == "cmp" else node.op).__name__
    if kind == "cmp":
        node.ops[pos] = _CMP_FLIP[type(node.ops[pos])]()
    else:
        node.op = _BIN_FLIP[type(node.op)]()
    ast.fix_missing_locations(tree)
    return ast.unparse(tree), (f"状态机算子翻转：第 {which} 处 {kind} "
                               f"{before}→翻转（通用修法可对齐回基线）")


def _clone_expr(node: ast.expr) -> ast.expr:
    """只深拷值表达式（返回一个新节点，位置信息保留以利 render）。"""
    return ast.parse(ast.unparse(node), mode="eval").body


def mutation_sites(source: str,
                   kinds: Iterable[str] = (STATEFUL_KIND,)) -> List[str]:
    """枚举全部状态机变异点位：`site_kinds[i]` = `which=i` 的维度。

    ⛔ 与真实变异同源：同一个 `StatefulMutator` 类的探针模式遍历。
    """
    ks = set(kinds)
    if STATEFUL_OP_KIND in ks:
        if ks - {STATEFUL_OP_KIND}:
            raise ValueError(f"形态不可混用：{sorted(ks)}")
        return [f"op::{type(n.ops[i] if k == 'cmp' else n.op).__name__}"
                for n, i, k in _op_sites(ast.parse(source))]
    tree = ast.parse(source)
    m = StatefulMutator(which=-1, kinds=kinds)
    m.visit(tree)
    return list(m.site_kinds)


def mutate_stateful(source: str, which: int = 0,
                    kinds: Iterable[str] = (STATEFUL_KIND,)) -> Tuple[str, str]:
    """对源码做一次状态机变异，返回 (新源码, 描述)。

    ⛔ 无点位 / 变不动 ⇒ 抛 `ValueError`（fail-closed，不静默返回原文）。
    """
    ks = set(kinds)
    if STATEFUL_OP_KIND in ks:
        if ks - {STATEFUL_OP_KIND}:
            raise ValueError(f"形态不可混用：{sorted(ks)}")
        return mutate_stateful_op(source, which=which)
    tree = ast.parse(source)            # 语法错误自然抛，不静默
    m = StatefulMutator(which=which, kinds=kinds)
    new_tree = m.visit(tree)
    ast.fix_missing_locations(new_tree)
    if not m.done:
        raise ValueError(
            f"没有可变的状态机点位（which={which}；site_kinds={m.site_kinds}）")
    return ast.unparse(new_tree), m.desc
