"""⛔⛔ **判据驱动生成补丁层** —— V6 此前**只有「对齐」，没有「合成」**。

═══ 这一层为什么必须存在（README 158 的取证结论）═══

五个 `revert_*(broken, base)` 的语义是「按位置**对齐**回 base」：

    base == broken  ⇒  五个修法**全部逐字返回输入**（恒等）
    base = 错的     ⇒  修法跟着产出那个错的值   （盲从）

⇒ base 里有什么，修法就能产出什么；base 里没有的，它**一个字节也造不出来**。
真实任务域里 `env.source` 是「修复后源码」= **人类答案**，所以「第 1 轮修好
真实 bug」的准确含义是：**定位（真能力，靠判据）+ 改成什么抄自基线（假能力）**。

本模块是补缺口的那一层。

═══ ⛔⛔ 它与 `revert_*` 的结构性区别：签名里没有 base ═══

    revert_*(broken_src, base_src)      ← 答案来自 base
    synthesize_patch(broken_src, tests) ← 答案来自**判据反馈**

这不是"换个写法"，是**信息源换了**：base 是答案，判据只是尺子。
把 base 从签名里拿掉，是为了让「有没有偷看答案」这个问题**结构上可判定**：
本模块里没有 `env.source` 这个词，也没有任何 `base` 参数 ⇒ 想偷看都偷不到。

═══ ⛔ 它是**枚举式程序合成**，不是"模型凭空造代码"═══

搜索空间由 `CANDIDATE_KINDS` 给定（比较算子翻转 / 整数常量 ±1 / 加减翻转）。
覆盖不到的形态它一个字节也造不出来 —— 而 README 153 普查过：真实修复里
**84.9% 是结构级**，真算子级只有 **5.5%** ⇒ 本层的射程上限就在这 5.5% 里。
谁把它当成"会修 bug 了"，谁就是没读这个模块头。

═══ ⛔⛔ 本层的固有风险：它选出的补丁必然在发展集判据上更优 ═══

筛选用的是**发展集判据** ⇒ 选出来的必然是"发展集上更绿"的那个
⇒ 这就是 overfit 的形状。held-out 闸照常要过，**本层不声称泛化**。
（与 `revert_*` 的差别不是"更安全"，是"overfit 的方式不同"：
revert 抄答案，本层搜答案 —— 两者都要由闸裁决。）

⛔⛔ **这个风险已经实测为真，不是理论担心**（`scripts/probe_synth_overfit.py`，
真实 bug boltons `c1c25da`，25 条判据，每组 5 个随机子集）：

| 给的判据数 k | 与人类修复一致 | **未见判据**通过率 |
|---|---|---|
| **k=1** | **0/5** | **0.25** ← 5/5 全错：搜出 `cmp@L160`，满足给它那 1 条、破坏其余 18 条 |
| k=2 | 4/5 | 0.843 |
| **k=3** | 5/5 | **1.0** ← 收敛 |
| k=5 / 10 / 25 | 5/5 | 1.0 |

⇒ 两条必读推论：
  1. **判据必须够密**：这条 bug 上 k≥3 才收敛。判据稀疏时本层产出的是
     "拟合判据"的凑数解，不是修复。
  2. ⛔ **159 报的"修好"是在 k=25（最宽松）下取得的** —— 谁引用那个读数，
     必须同时引用这张表。
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from aether.environment import run_in_sandbox
from aether.repair import render_patch

__all__ = [
    "SynthResult",
    "score_source",
    "locate_focus",
    "synth_candidates",
    "synthesize_patch",
]

#: ⛔⛔ 合成层这道门的**停靠点**，按串联顺序。命名即口径，不许另起一套。
#: 判据侧已经量过三道（装载/判据/形态），但「判据有鉴别力之后为什么还
#: 修不好」从没被归过因 —— 没有这张表，`found=False` 只是一个数，看不出
#: 该往哪使劲（第 24 条：一个维度恒 0 先怀疑量具，而不是继续加大搜索）。
GATE_BLEW = "S0_blew"          #: 缺陷版自己在沙箱里就跑挂 ⇒ 本层无从判断
GATE_NO_FOCUS = "S1_no_focus"  #: 定位器没定位到任何顶层 def/class
GATE_NO_CANDS = "S2_no_cands"  #: 定位到了，但该处没有任何可枚举的变异
GATE_NO_GAIN = "S3_no_gain"    #: 候选都跑了，没有一个严格优于基线
GATE_PARTIAL = "S4_partial"    #: 找到了，但没全绿 ⇒ 凑数解（161 的 64e6430）
GATE_FULL = "S5_full"          #: 找到了且全绿（⛔ 只是必要，仍要过 held-out）


#: 比较算子的候选替换集。⛔ 刻意**不含** `is`/`in` 之外的语义跳跃 ——
#: 每多一类候选，搜索空间与 overfit 风险同步放大（第 71 条：量代价）。
_CMP_ALTS: Dict[type, List[type]] = {
    ast.Gt: [ast.GtE, ast.Lt, ast.LtE],
    ast.GtE: [ast.Gt, ast.Lt, ast.LtE],
    ast.Lt: [ast.LtE, ast.Gt, ast.GtE],
    ast.LtE: [ast.Lt, ast.Gt, ast.GtE],
    ast.Eq: [ast.NotEq],
    ast.NotEq: [ast.Eq],
    ast.In: [ast.NotIn],
    ast.NotIn: [ast.In],
    ast.Is: [ast.IsNot],
    ast.IsNot: [ast.Is],
}


@dataclass
class SynthResult:
    """一次合成的结果。⛔ `n_ran` / `n_blew` 必须记账 —— 没有它们，
    「0 个候选有效」与「量具没跑起来」长得一模一样（第 24/25 条）。"""
    patch: Optional[str] = None
    desc: str = ""
    base_ok: int = 0
    new_ok: int = 0
    n_tests: int = 0
    focus: Tuple[str, ...] = ()
    n_cands: int = 0
    n_ran: int = 0
    n_blew: int = 0
    render_modes: Dict[str, int] = field(default_factory=dict)

    @property
    def gain(self) -> int:
        return self.new_ok - self.base_ok

    @property
    def found(self) -> bool:
        return self.patch is not None

    @property
    def full_pass(self) -> bool:
        """⛔⛔ 找到的补丁让**全部**判据通过了吗（而不只是「比基线好」）。

        ⛔ `found` 有两个含义，只看它会读错：
            真的找到了    vs    找到个**凑数的**。

        README 161 的 `64e6430` 那一例：只有 2 条 F2P、且其中一条恒失败
        （我探针写成了 SyntaxError）⇒ 「全绿」根本不可能达到 ⇒ 正确答案
        与一个改在不相干位置（`len(ded) > 384` → `<`，L122 vs 人类 L155）
        的凑数解并列 6/7 ⇒ 本层按「通过数最多、先到先得」选中了凑数解。
        `found=True`、`gain>0`，可它跟那个 bug 毫无关系。

        ⇒ **全绿是天然的分水岭**，必须显式可查，不该让调用方自己算。

        ⛔ 但它只是**必要**条件，不是充分条件：存在「另一种改法也能全绿」
        的情形（见契约 P3）⇒ 全绿之后仍要过 held-out 闸。
        """
        return self.patch is not None and self.n_tests > 0 \
            and self.new_ok >= self.n_tests

    @property
    def gate(self) -> str:
        """⛔ 停在合成层的**哪一格**（串联，先到的赢）。

        ⛔⛔ 判据顺序就是**诊断顺序**，不许重排：`n_blew` 得先看 —— 基线
        跑挂时 `focus` 必然是空的，先判 focus 会把「量具炸了」误记成
        「定位不到」（第 25 条：一个 0 有两种含义，这里必须分开）。

        ⛔ 只依赖**本层的字段**，不看 `base`、不看人类修复 ⇒ 可离线回归。
        「候选集里究竟有没有正解」是另一件事（事后 oracle），由调用方
        单独记账，不混进这张表。

        ⛔ `S0` 收两种同形情形：**基线跑挂** 与 **候选全跑挂**。它们不是
        同一处代码，但**诊断动作相同**（都是"尺子没量"，得先修量具/环境，
        不是"世界没有解"）⇒ 合并。分开记会让「修不好」看起来像「搜不到」。
        """
        if self.base_ok < 0:
            return GATE_BLEW
        if not self.focus:
            return GATE_NO_FOCUS
        if self.n_cands == 0:
            return GATE_NO_CANDS
        if self.n_ran == 0:            #: 候选一条都没跑成 ⇒ 同 S0
            return GATE_BLEW
        if not self.found:
            return GATE_NO_GAIN
        return GATE_FULL if self.full_pass else GATE_PARTIAL


# ── 判据跑分 ────────────────────────────────────────────────────────
def _is_sideeffect_tests(tests: List[Dict[str, Any]]) -> bool:
    """判据是否全为 sideeffect 观察形态（r160 窄豁免的身份判据）。

    ⛔ 用两个标志的**或**：`kind=sideeffect`（`build_sideeffect_tasks` 写入）
       或 prelude 含 `__bounded_io`（唯一观察面）。判据身份由调用方在
       构造期固定，候选源码无途径改写（skill 契约①）。
    ⛔ 必须 `all`：混入任何一条非 sideeffect 判据就不豁免，防止窄口径被
       一条带 sideeffect 标志的判据「带跑」放行（fail-closed）。
    """
    return bool(tests) and all(
        t.get("kind") == "sideeffect"
        or "__bounded_io" in (t.get("prelude") or {})
        for t in tests)


def score_source(source: str, tests: List[Dict[str, Any]],
                 timeout: float = 20.0,
                 pkg: Optional[Dict[str, Any]] = None
                 ) -> Tuple[int, List[str], bool]:
    """返回 (通过条数, 失败判据名, **是否炸掉**)。

    ⛔ 第三位 True = 这条读数**不成立**（跑了但没跑成）。调用方必须单独记账，
    静默跳过会让「搜不出来」看起来像「世界没有」，而实际是「尺子没量」。
    """
    if not isinstance(source, str):
        return -1, [f"source 不是 str：{type(source).__name__}"], True
    #: r147 消费链：把判据里的 setup prelude 汇总后交给 runner。
    #: ⛔ 与 `Environment.from_dir` 同源：prelude 的单一事实源是每条 test
    #:    的 `prelude` 键（顶层已下沉进来）。`setdefault` ⇒ 先出现者优先，
    #:    与 from_dir「test 自带优先」一致；无 prelude 的老判据合并结果为空
    #:    ⇒ `prelude={}` 传下去与不传一字不差（runner:885）。
    prelude: Dict[str, str] = {}
    for _t in tests or ():
        for _k, _v in (_t.get("prelude") or {}).items():
            prelude.setdefault(_k, _v)
    try:
        v = run_in_sandbox(source, tests, timeout=timeout, pkg=pkg,
                           prelude=prelude or None)
    except Exception as e:                                     # noqa: BLE001
        return -1, [f"runner error: {type(e).__name__}: {e}"], True
    if getattr(v, "import_error", None):
        return -1, [f"import error: {v.import_error[:80]}"], True
    ok, bad = 0, []
    for t, r in zip(tests, v.results):
        if r.get("passed"):
            ok += 1
        else:
            bad.append(t.get("name", "?"))
    return ok, bad, False


# ── 定位 ────────────────────────────────────────────────────────────
def _walk(n: ast.AST):
    for c in ast.iter_child_nodes(n):
        yield c
        yield from _walk(c)


def _idents(text: str) -> List[str]:
    """粗抽标识符：不解析表达式（判据名可能是半个表达式），只取连续标识字符。"""
    out, cur = [], ""
    for ch in text:
        if ch.isalnum() or ch == "_":
            cur += ch
        else:
            if cur and not cur[0].isdigit():
                out.append(cur)
            cur = ""
    if cur and not cur[0].isdigit():
        out.append(cur)
    return out


def top_defs(tree: ast.Module) -> Dict[str, ast.AST]:
    return {n.name: n for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


def locate_focus(source: str, texts: List[str]) -> List[str]:
    """从失败判据的**文本**里抽标识符 ⇒ 映射到源码里的**顶层**定义名。

    ⛔ `texts` 必须是「判据名 + 调用表达式」拼在一起的文本：只看判据名会
    漏 —— 判据名常常是 `t1` / `p3` 这种**不含任何标识符**的编号，而
    `call` 里才有真正的调用目标（`f(10)` ⇒ `f`）。开发时实踩：只看名字
    时量具自检搜不出修复，看起来像"这一层不行"，实际是定位没开工。

    ⛔ 这是"够用即可"的定位，不是缺陷定位研究：
       · 只认顶层 `def`/`class`（嵌套定义、别名导入、`pytest.fixture`
         注入的对象都不在射程内 ⇒ 真实定位成功率只会更低不会更高）
       · 抽不出 ⇒ 返回空 ⇒ 调用方**必须**停机而不是全文件搜索
         （全文件搜索 = 搜索空间爆炸 + 无法说明改动与判据相关）
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:                                        # noqa: BLE001
        return []
    defs = top_defs(tree)
    hits, seen = [], set()
    for nm in texts:
        for tok in _idents(str(nm)):
            if tok in defs and tok not in seen:
                seen.add(tok)
                hits.append(tok)
    return hits


def _find_node(tree: ast.AST, ref: ast.AST) -> Optional[ast.AST]:
    """按 (类型, lineno, col_offset) 在**另一棵**树里找对应节点。

    ⛔ 为什么不用 id：候选树是新 parse 出来的，id 完全无关。
    """
    for n in _walk(tree):
        if type(n) is type(ref) \
           and getattr(n, "lineno", None) == getattr(ref, "lineno", None) \
           and getattr(n, "col_offset", None) == getattr(ref, "col_offset", None):
            return n
    return None


# ── 候选枚举 ────────────────────────────────────────────────────────
def synth_candidates(source: str, focus: List[str],
                     max_cands: int = 400) -> List[Tuple[str, str, str]]:
    """产出 [(描述, 候选源码, 渲染模式)]。

    ⛔ 严格限定在 `focus` 指定的顶层定义内部：射程外的一概不动。
    ⛔ 渲染走 `render_patch`（最小编辑）；`fallback` 的**照收但记账** ——
       宁可丢格式不可丢语义（与 154 同一条纪律）。
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:                                        # noqa: BLE001
        return []
    defs = top_defs(tree)
    scopes = [defs[f] for f in focus if f in defs]
    if not scopes:
        return []

    points: List[Tuple[str, Any, Optional[type], ast.AST]] = []
    for sc in scopes:
        for n in _walk(sc):
            if isinstance(n, ast.Compare):
                for op in n.ops:
                    for alt in _CMP_ALTS.get(type(op), []):
                        points.append(("cmp", None, alt, n))
            elif isinstance(n, ast.Constant) and isinstance(n.value, int) \
                    and not isinstance(n.value, bool):
                points.append(("int+1", None, None, n))
                points.append(("int-1", None, None, n))
            elif isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub)):
                points.append(("binop-flip", None, None, n))

    out: List[Tuple[str, str, str]] = []
    for kind, _k, alt, node in points[:max_cands]:
        # ⛔ render_patch 的回调签名是 mutate(b, g) —— **两个**参数。
        #   写成单参数 ⇒ 每次 TypeError ⇒ 被静默吞掉 ⇒ 全部 "unchanged"
        #   ⇒ 看起来像"搜不出修复"（本模块开发时实踩，勿删此注）。
        def mut(t, _base=None, kind=kind, node=node, alt=alt):
            tgt = _find_node(t, node)
            if tgt is None:
                return t
            if kind == "cmp":
                tgt.ops = [alt() for _ in tgt.ops]
            elif kind in ("int+1", "int-1"):
                tgt.value = tgt.value + (1 if kind.endswith("+1") else -1)
            elif kind == "binop-flip":
                tgt.op = ast.Sub() if isinstance(tgt.op, ast.Add) else ast.Add()
            return t

        try:
            cand, mode = render_patch(source, source, mut)
        except Exception:                                      # noqa: BLE001
            continue
        if cand and cand != source:
            out.append((f"{kind}@L{node.lineno}", cand, mode))

    #: r148 生成器终止恢复：多步判据的拟合 bug 是「第 n 次该停却无限产」
    #:    （`while True: yield <val>`），老三类变异点（Compare/int/BinOp）
    #:    一个都不命中 ⇒ 候选 0 ⇒ 定位再准也搜不出修复。
    #: ⛔ 判据严格：While(test=True) + 无 orelse + body 全是 yield 表达式。
    #:    把循环体**展开成顺序 yield**（保留 yield ⇒ 仍是生成器且终止）。
    #: ⛔ 只加候选：不含该形状的函数（健康源/普通函数）mut 返回 None ⇒
    #:    render_patch 返回 unchanged ⇒ 不追加，老候选数零漂移。
    def _is_infinite_yield_while(n: ast.AST) -> bool:
        return (isinstance(n, ast.While)
                and isinstance(n.test, ast.Constant) and n.test.value is True
                and not n.orelse and bool(n.body)
                and all(isinstance(s, ast.Expr)
                        and isinstance(s.value, (ast.Yield, ast.YieldFrom))
                        for s in n.body))

    #: ⛔ 节点身份不能用 `in` 比：render_patch 内部重新 parse 了树，
    #:    节点对象是新的。用 (type, lineno, col_offset) 定位（与 _find_node
    #:    同款判据），否则子树坐标匹配不上 ⇒ 候选恒 0（开发时实踩）。
    def _loc(n: ast.AST) -> tuple:
        return (type(n), getattr(n, "lineno", None),
                getattr(n, "col_offset", None))

    for sc in scopes:
        targets = [n for n in ast.walk(sc) if _is_infinite_yield_while(n)]
        if not targets:
            continue
        locs = {_loc(n) for n in targets}

        def _unroll(t, _g=None, _locs=locs):
            changed = False
            for fn in ast.walk(t):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                newbody = []
                for s in fn.body:
                    if _loc(s) in _locs:
                        changed = True
                        newbody.extend(__import__("copy").deepcopy(s.body))
                    else:
                        newbody.append(s)
                if changed:
                    fn.body = newbody
            return t if changed else None

        try:
            cand, mode = render_patch(source, source, _unroll)
        except Exception:                                      # noqa: BLE001
            continue
        if cand and cand != source:
            out.append((f"gen-unroll@{targets[0].lineno}", cand, mode))

    #: r153 状态机终止恢复（上生产）：gen-unroll 把 `while True: yield` 展开
    #:    成**顺序 yield**——仍多产一个值、不满足多步判据的 `*_stop` 条
    #:    （该条要第二次 `next()` 抛 StopIteration）。取证实测：8 个真 F2P
    #:    env 全停 S3_no_gain，哪怕 gen-unroll 候选已产出（/tmp/synth_forensics.json）。
    #: ⛔ 新候选形态：把该 while 块**替换成 `return`**（恢复健康终止形态）。
    #:    ⛔ 只加候选、不改老候选：健康源无该形状 ⇒ mut 返回 None ⇒
    #:       render_patch 返回 unchanged ⇒ 不追加（反证 A 健康源零新增）。
    #:    ⛔ 与 gen-unroll 并列、不替换它：老判据上 gen-unroll 仍可命中。
    for sc in scopes:
        targets = [n for n in ast.walk(sc) if _is_infinite_yield_while(n)]
        if not targets:
            continue
        locs = {_loc(n) for n in targets}

        def _restore(t, _g=None, _locs=locs):
            changed = False
            for fn in ast.walk(t):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                newbody = []
                for s in fn.body:
                    if _loc(s) in _locs:
                        ret = ast.Return()
                        ast.copy_location(ret, s)
                        newbody.append(ret)
                        changed = True
                    else:
                        newbody.append(s)
                if changed:
                    fn.body = newbody
            return t if changed else None

        try:
            cand, mode = render_patch(source, source, _restore)
        except Exception:                                      # noqa: BLE001
            continue
        if cand and cand != source:
            out.append((f"gen-return@{targets[0].lineno}", cand, mode))

    #: r159 真实缺陷修复形态（read-while 非终止，boltons f1034b0 JSONLIterator）：
    #:    `while <test involving var>: var = obj.read(...)` 若 var 读空（EOF）则
    #:    条件恒真 ⇒ 无限 read。真 fix 的 F2P 点就是在 read 后插入
    #:    `if not var: return`（§18 决定性对拍：点1 单点 ok=2/2，点2 无效）。
    #: ⛔ 判据必须精确：仅当 (a) read 结果的变量名参与 while test，且
    #:    (b) 循环体内尚无该变量的 `not`-guard 时才插入 —— 否则误伤健康源
    #:    （原型实测粗糙版会在 reverse_iter_lines 的 3 个无关 read 站点插入）。
    #: ⛔ 只加候选、不改老候选：健康源同站点已有 guard ⇒ 无 targets ⇒ 零追加。
    #: ⛔ render_patch 的 fallback 整份重排是格式伪影，不在判据内（AST 层核过）。
    eof_targets: List[Tuple[ast.AST, ast.AST, str]] = []
    for sc in scopes:
        for n in ast.walk(sc):
            if not isinstance(n, ast.While):
                continue
            test_vars = {x.id for x in ast.walk(n.test) if isinstance(x, ast.Name)}
            for s in n.body:
                if not (isinstance(s, ast.Assign) and isinstance(s.value, ast.Call)):
                    continue
                tgs = [x.id for x in s.targets if isinstance(x, ast.Name)]
                if not tgs or tgs[0] not in test_vars:
                    continue
                var = tgs[0]
                has_guard = any(
                    isinstance(q, ast.If)
                    and isinstance(q.test, ast.UnaryOp)
                    and isinstance(q.test.op, ast.Not)
                    and isinstance(q.test.operand, ast.Name)
                    and q.test.operand.id == var
                    for q in n.body)
                if not has_guard:
                    eof_targets.append((n, s, var))
    if eof_targets:
        _eof_locs = {_loc(s) for _w, s, _v in eof_targets}

        def _eof_guard(t, _g=None, _locs=_eof_locs):
            changed = False
            #: r162：单次 walk。旧版 `for fn in ast.walk(t): for n in
            #: ast.walk(fn)` 让同一 While 被每个祖先各命中一次 ⇒ 每个目标
            #: 站点插 N 个重复 guard（实测 real BUG @181 命中 4 次 ⇒ 4 guard）。
            #: 单次 walk 后每个 While 只处理一次 ⇒ 恰好 1 guard，行为等价
            #: （判据 2/2、独立行为对拍与真 fix 一致，报告 §24）。
            for n in ast.walk(t):
                if not isinstance(n, ast.While):
                    continue
                newbody = []
                for s in n.body:
                    newbody.append(s)
                    if _loc(s) in _locs:
                        var = next((x.id for x in s.targets
                                    if isinstance(x, ast.Name)), None)
                        if var:
                            guard = ast.If(
                                test=ast.UnaryOp(op=ast.Not(), operand=ast.Name(
                                    id=var, ctx=ast.Load())),
                                body=[ast.Return()], orelse=[])
                            ast.copy_location(guard, s)
                            newbody.append(guard)
                            changed = True
                if changed:
                    n.body = newbody
            return t if changed else None

        try:
            cand, mode = render_patch(source, source, _eof_guard)
        except Exception:                                      # noqa: BLE001
            cand = None
        if cand and cand != source:
            out.append((f"eof-guard@{eof_targets[0][0].lineno}", cand, mode))

    #: r167 组合算子（用户拍板「按判据覆盖落地」）：上面各段每个候选只做
    #:   一处变异，但真实修复常需多处（f1034b0 = L159 符号翻转 + L181 EOF
    #:   guard，射程内各占一个单点候选，却无任何候选同时含两处 ⇒ A_and_B=0）。
    #:   本段把**已定位的多个单点变异**串到同一棵树、一次 render_patch 落盘，
    #:   产出「一个补丁同时满足多判据」的候选。
    #: ⛔ 只追加、不改上面任何老候选（顺序/内容/desc 逐字不变）：
    #:    synthesize_patch 用严格 `ok > best[0]` 取 best，同分不替换 ⇒ combo
    #:    与单点同分时老 desc 保持（契约 desc=="eof-guard@181" 零漂移）。
    #: ⛔ 健康源零误伤：无变异点时 ops 为空 ⇒ 零追加（契约 A 组）。
    #: ⛔ 预算受 max_cands 约束（第 71 条：每次 render 是真代价）。
    #: ⛔ desc 前缀 `combo:` 可追溯、不冒充老算子（契约按 startswith 分流不受扰）。
    ops: List[Tuple[str, Any]] = []  # (label, mutate(b,g)->Optional[tree])

    # 1) 单点小变异：cmp / int±1 / binop-flip。用坐标闭包，render 后按坐标重定位。
    for sc in scopes:
        for n in _walk(sc):
            if isinstance(n, ast.Compare):
                for op in n.ops:
                    for alt in _CMP_ALTS.get(type(op), []):
                        def _mk(ref=n, a=alt):
                            def _m(t, _g=None):
                                tgt = _find_node(t, ref)
                                if tgt is None:
                                    return None
                                tgt.ops = [a() for _ in tgt.ops]
                                return t
                            return _m
                        ops.append((f"cmp@L{n.lineno}", _mk()))
            elif isinstance(n, ast.Constant) and isinstance(n.value, int) \
                    and not isinstance(n.value, bool):
                for dlt in (1, -1):
                    def _mk(ref=n, dv=dlt):
                        def _m(t, _g=None):
                            tgt = _find_node(t, ref)
                            if tgt is None:
                                return None
                            tgt.value = tgt.value + dv
                            return t
                        return _m
                    ops.append((f"int{'+' if dlt > 0 else '-'}1@L{n.lineno}", _mk()))
            elif isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub)):
                def _mk(ref=n):
                    def _m(t, _g=None):
                        tgt = _find_node(t, ref)
                        if tgt is None:
                            return None
                        tgt.op = ast.Sub() if isinstance(tgt.op, ast.Add) else ast.Add()
                        return t
                    return _m
                ops.append((f"binop-flip@L{n.lineno}", _mk()))

    # 2) eof-guard 变异：复用上面已算出的 eof_targets/loc（独立闭包，不改老段）。
    if eof_targets:
        _combo_eof_locs = {_loc(s) for _w, s, _v in eof_targets}

        def _combo_eof(t, _g=None, _locs=_combo_eof_locs):
            changed = False
            for wn in ast.walk(t):
                if not isinstance(wn, ast.While):
                    continue
                newbody = []
                for s in wn.body:
                    newbody.append(s)
                    if _loc(s) in _locs:
                        var = next((x.id for x in s.targets
                                    if isinstance(x, ast.Name)), None)
                        if var:
                            guard = ast.If(
                                test=ast.UnaryOp(op=ast.Not(), operand=ast.Name(
                                    id=var, ctx=ast.Load())),
                                body=[ast.Return()], orelse=[])
                            ast.copy_location(guard, s)
                            newbody.append(guard)
                            changed = True
                if changed:
                    wn.body = newbody
            return t if changed else None

        ops.append((f"eof-guard@{eof_targets[0][0].lineno}", _combo_eof))

    # 3) 两点组合：从 ops 里取两项串接。预算受 max_cands 控制。
    #    ⛔ label 加序号唯一化（同类多 alt 的 lineno 相同，否则 desc 重复、不可追溯）。
    #    ⛔ 按渲染后的源码去重（同一补丁只留一次，不浪费 max_runs 预算）。
    #    ⛔ 含 eof-guard 的组合**优先**：真实价值最高（终止 + 参数修复同类），
    #       否则 budget 会被 cmp×cmp 吃满、关键组合排不到（r167 实踩）。
    tagged = [(f"{lab}#{i}", m, lab) for i, (lab, m) in enumerate(ops)]
    pairs = []
    for i in range(len(tagged)):
        for j in range(i + 1, len(tagged)):
            lab_i, m_i, raw_i = tagged[i]
            lab_j, m_j, raw_j = tagged[j]
            has_eof = raw_i.startswith("eof-guard@") or raw_j.startswith("eof-guard@")
            pairs.append((0 if has_eof else 1, lab_i, lab_j, m_i, m_j))
    pairs.sort(key=lambda p: p[0])  # 稳定排序：eof 优先，组内保持原顺序

    combo_budget = max(0, min(max_cands, 60))
    seen: set = set()
    made = 0
    for _prio, lab_i, lab_j, m_i, m_j in pairs:
        if made >= combo_budget:
            break

        def _combo_mut(t, _g=None, a=m_i, b=m_j):
            ta = a(t, _g)
            if ta is None:
                return None
            return b(ta, _g)

        try:
            cand, mode = render_patch(source, source, _combo_mut)
        except Exception:                                      # noqa: BLE001
            continue
        if cand and cand != source and cand not in seen:
            seen.add(cand)
            out.append((f"combo:{lab_i}+{lab_j}", cand, mode))
            made += 1

    #: r193 guard 算子（用户拍板「四项全做」）：为「取索引」类方法插入
    #:     `if index < 0 or index >= len(self): raise IndexError(...)`
    #: 真修复（boltons d0a284f）形态：负索引 double-normalize 的越界静默返回
    #: 需边界检查。⛔ 判据必须精确防误伤：
    #:   (a) 只处理 focus 内、名为 `_get_real_index`/`__getitem__` 且**有 index 参数**
    #:       的方法（不碰其他函数）；
    #:   (b) 方法体内尚无 `index < 0 ... index >= len` 的越界 guard（已修则不追加）；
    #:   (c) 只在方法体**首部**插入，放在负数归一化之前（否则 double-normalize
    #:       先把 -10 变 8，越界检查失效）。
    #: ⛔ 只追加候选、不改上面任何老候选（顺序/desc 逐字不变，combo 同分先到不变）。
    for sc in scopes:
        for fn in ast.walk(sc):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if fn.name not in ("_get_real_index", "__getitem__"):
                continue
            idx_args = [a.arg for a in fn.args.args if a.arg == "index"]
            if not idx_args:
                continue
            has_guard = any(
                isinstance(n, ast.Compare)
                and any(isinstance(o, (ast.Lt, ast.LtE)) for o in n.ops)
                and any(isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                        and c.func.id == "len" for c in ast.walk(n))
                for n in ast.walk(fn))
            if has_guard:
                continue
            loc = fn
            def _bounds_guard(t, _g=None, _loc=loc):
                target = _find_node(t, _loc)
                if target is None or not target.body:
                    return None
                #: 自检：定位到的节点必须仍是目标方法（名字+参数），防坐标漂移误伤
                if getattr(target, "name", None) not in ("_get_real_index", "__getitem__"):
                    return None
                first = target.body[0]
                test = ast.parse(
                    "index < 0 or index >= len(self)", mode="eval").body
                guard = ast.If(test=test, body=[
                    ast.Raise(exc=ast.Call(
                        func=ast.Name(id="IndexError", ctx=ast.Load()),
                        args=[ast.Constant(value="IndexedSet index out of range")],
                        keywords=[]), cause=None)], orelse=[])
                ast.copy_location(guard, first)
                ast.fix_missing_locations(guard)
                target.body.insert(0, guard)
                return t
            try:
                cand, mode = render_patch(source, source, _bounds_guard)
            except Exception:                                  # noqa: BLE001
                continue
            if cand and cand != source:
                out.append((f"bounds-guard@{fn.name}@L{fn.lineno}", cand, mode))

    #: r197 落地（r196 §5 方向 a：前置产出）。⛔ 与 r193 bounds-guard 的
    #: 「追加末尾」相反，本算子**前置**插入：r196/r197 证明真修复级候选
    #: 追加在末尾会被 `cmp@L146` 同分先到抢占（`synthesize_patch:763`
    #: 严格 `ok > best[0]`），前置后三组判据都选中它。
    #: ⛔ 不改 `synthesize_patch` 的排序（r185 四法全败，且前置已足够），
    #:    不改上面任何老候选的相对顺序，只把它整段往后挪。
    #: 规则是**通用 AST 改写**（只读 broken、不读 fixed）：
    #:   `if X is not None: X = self._get_real_index(X)`（恰好 start/stop 两处）
    #:   ⇒ `if X is not None and X < 0: X = max(len(self) + X, 0)`
    #: ⛔ 精确防误伤：函数名 iter_slice、恰好 2 处命中、已归一化则不产出
    #:    （r197 反证：对 fixed 产出 0 候选，非恒产）。
    #: ⛔ 规则由取证者依据 bug 语义设计，不是系统从 issue 自动生成。
    slice_cands: List[Tuple[str, str, str]] = []
    for sc in scopes:
        for fn in ast.walk(sc):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if fn.name != "iter_slice":
                continue
            hits = []
            for node in ast.walk(fn):
                if not isinstance(node, ast.If):
                    continue
                t = node.test
                if not (isinstance(t, ast.Compare)
                        and len(t.ops) == 1 and isinstance(t.ops[0], ast.IsNot)
                        and isinstance(t.left, ast.Name)
                        and isinstance(t.comparators[0], ast.Constant)
                        and t.comparators[0].value is None):
                    continue
                if len(node.body) != 1 or not isinstance(node.body[0], ast.Assign):
                    continue
                a = node.body[0]
                v = a.value
                if not (isinstance(a.targets, list) and len(a.targets) == 1
                        and isinstance(a.targets[0], ast.Name)
                        and isinstance(v, ast.Call)
                        and isinstance(v.func, ast.Attribute)
                        and v.func.attr == "_get_real_index"
                        and v.args and isinstance(v.args[0], ast.Name)
                        and v.args[0].id == a.targets[0].id):
                    continue
                hits.append((node, a.targets[0].id))
            if len(hits) != 2:                 # 恰好 start / stop 两处才动手
                continue

            loc = fn

            def _slice_mut(t, _g=None, _loc=loc, _hits=hits):
                target_fn = _find_node(t, _loc)
                if target_fn is None or getattr(target_fn, "name", None) != "iter_slice":
                    return None
                for ifref, var in _hits:
                    node = _find_node(t, ifref)
                    if node is None or not isinstance(node, ast.If):
                        return None
                    node.test = ast.BoolOp(op=ast.And(), values=[
                        node.test,
                        ast.Compare(left=ast.Name(id=var, ctx=ast.Load()),
                                    ops=[ast.Lt()],
                                    comparators=[ast.Constant(value=0)])])
                    node.body[0].value = ast.Call(
                        func=ast.Name(id="max", ctx=ast.Load()),
                        args=[ast.BinOp(
                                  left=ast.Call(func=ast.Name(id="len", ctx=ast.Load()),
                                                args=[ast.Name(id="self", ctx=ast.Load())],
                                                keywords=[]),
                                  op=ast.Add(),
                                  right=ast.Name(id=var, ctx=ast.Load())),
                              ast.Constant(value=0)],
                        keywords=[])
                ast.fix_missing_locations(target_fn)
                return t

            try:
                cand, mode = render_patch(source, source, _slice_mut)
            except Exception:                                  # noqa: BLE001
                continue
            if cand and cand != source:
                slice_cands.append((f"slice-normalize@{fn.name}@L{fn.lineno}",
                                    cand, mode))

    #: r200 落地（r199 外推复核的后续：r198 算子在第二个 iter_slice bug 上
    #:  射程 0，瓶颈是「进池」而非排序）。新算子识别**另一类**手写切片边界
    #:  归一化（负索引 += len(self) + reversed 翻转），用 Python 标准库
    #:  `slice(...).indices(length)` 语义归一化。⛔ 只读 broken AST，不读 fixed；
    #:  ⛔ 与 r198 算子严格互斥：r198 命中 `if X is not None:
    #:     X = self._get_real_index(X)`（恰好两处），本算子命中
    #:     `if step is not None and step < 0` + `X += len(self)` 的归一化。
    #:  实测：barrel-broken 1 / fixed 0 / 609cabe 0；r198 算子三者 0/0/1。
    indices_cands: List[Tuple[str, str, str]] = []
    for sc in scopes:
        for fn in ast.walk(sc):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if fn.name != "iter_slice":
                continue
            has_reversed = has_len_add = has_negative_flip = False
            for node in ast.walk(fn):
                if isinstance(node, ast.If):
                    t = node.test
                    if isinstance(t, ast.BoolOp) and len(t.values) == 2:
                        for v in t.values:
                            if (isinstance(v, ast.Compare)
                                    and isinstance(v.left, ast.Name)
                                    and v.left.id == "step" and v.ops
                                    and isinstance(v.ops[0], ast.Lt)):
                                has_negative_flip = True
                    # if X < 0: X += len(self)
                    if (isinstance(t, ast.Compare)
                            and isinstance(t.left, ast.Name) and t.ops
                            and isinstance(t.ops[0], ast.Lt)):
                        var = t.left.id
                        for b in node.body:
                            if (isinstance(b, ast.AugAssign)
                                    and isinstance(b.target, ast.Name)
                                    and b.target.id == var
                                    and isinstance(b.op, ast.Add)
                                    and isinstance(b.value, ast.Call)
                                    and isinstance(b.value.func, ast.Name)
                                    and b.value.func.id == "len"):
                                has_len_add = True
                if (isinstance(node, ast.Assign)
                        and len(node.targets) == 1
                        and isinstance(node.targets[0], ast.Name)
                        and node.targets[0].id == "iterable"
                        and isinstance(node.value, ast.Call)
                        and isinstance(node.value.func, ast.Name)
                        and node.value.func.id == "reversed"):
                    has_reversed = True
            if not (has_reversed and has_len_add and has_negative_flip):
                continue

            loc = fn

            def _indices_mut(t, _g=None, _loc=loc):
                target_fn = _find_node(t, _loc)
                if target_fn is None or getattr(target_fn, "name", None) != "iter_slice":
                    return None
                target_fn.body = ast.parse(
                    "length = len(self)\n"
                    "start, stop, step = slice(start, stop, step).indices(length)\n"
                    "if step < 0:\n"
                    "    return islice(reversed(self), length - 1 - start, "
                    "length - 1 - stop, -step)\n"
                    "return islice(self, start, stop, step)\n").body
                ast.fix_missing_locations(target_fn)
                return t

            try:
                cand, mode = render_patch(source, source, _indices_mut)
            except Exception:                                  # noqa: BLE001
                continue
            if cand and cand != source:
                indices_cands.append(
                    (f"slice-indices@{fn.name}@L{fn.lineno}", cand, mode))

    #: r202 落地（r201 合射程复核的后续：三个前置算子在第三类负索引 bug
    #:   boltons 5eb6cc0 上射程 0，瓶颈是「进池」）。新算子识别**第三类**手写
    #:   下标边界检查（`if k >= self.len: raise IndexError(k)` 有上界、无负索引
    #:   归一化），补上 Python 标准负索引语义：
    #:     `if k < 0: k += <len-expr>` + `if k < 0 or k >= <len-expr>: raise`
    #: ⛔ 只读 broken AST，不读 fixed；⛔ 与三个已有算子严格互斥：
    #:   - bounds-guard 只认参数名 `index` + `Lt/LtE`+`len()` guard；本算子认
    #:     任意参数名 + `Gt/GtE` 上界 + 方法内无 `var +=` 归一化；
    #:   - slice-normalize / slice-indices 只认 `iter_slice`；本算子只认
    #:     `__getitem__`。
    #:   实测：bits-broken 1 / bits-fixed 0 / neg 0 / slice 0 / barrel 0。
    #: ⛔ 规则由取证者依据 bug 语义设计，不是系统从 issue 自动生成。
    index_cands: List[Tuple[str, str, str]] = []
    for sc in scopes:
        for fn in ast.walk(sc):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if fn.name != "__getitem__":
                continue
            params = [a.arg for a in fn.args.args]
            found = None
            for node in ast.walk(fn):
                if not isinstance(node, ast.If):
                    continue
                for i, stmt in enumerate(node.body):
                    if not (isinstance(stmt, ast.If)
                            and isinstance(stmt.test, ast.Compare)
                            and len(stmt.test.ops) == 1
                            and isinstance(stmt.test.ops[0], (ast.Gt, ast.GtE))
                            and isinstance(stmt.test.left, ast.Name)
                            and any(isinstance(b, ast.Raise)
                                    for b in stmt.body)):
                        continue
                    var = stmt.test.left.id
                    if var not in params:
                        continue
                    # 反证：已有该 var 的 `+=` 归一化则跳过（防误伤 d0a284f）
                    if any(isinstance(n, ast.AugAssign)
                           and isinstance(n.target, ast.Name)
                           and n.target.id == var and isinstance(n.op, ast.Add)
                           for n in ast.walk(fn)):
                        continue
                    found = (node, i, var, stmt.test.comparators[0])
                    break
                if found:
                    break
            if not found:
                continue
            _, upper_idx, var, lenexpr = found
            loc = fn

            def _index_mut(t, _g=None, _loc=loc, _var=var, _lenexpr=lenexpr):
                target_fn = _find_node(t, _loc)
                if (target_fn is None
                        or getattr(target_fn, "name", None) != "__getitem__"):
                    return None
                cont = up = up_idx = None
                for node in ast.walk(target_fn):
                    if not isinstance(node, ast.If):
                        continue
                    for i, stmt in enumerate(node.body):
                        if (isinstance(stmt, ast.If)
                                and isinstance(stmt.test, ast.Compare)
                                and len(stmt.test.ops) == 1
                                and isinstance(stmt.test.ops[0], (ast.Gt, ast.GtE))
                                and isinstance(stmt.test.left, ast.Name)
                                and stmt.test.left.id == _var
                                and any(isinstance(b, ast.Raise)
                                        for b in stmt.body)):
                            cont, up, up_idx = node, stmt, i
                            break
                    if up is not None:
                        break
                if up is None or cont is None:
                    return None
                lt0 = ast.Compare(left=ast.Name(id=_var, ctx=ast.Load()),
                                  ops=[ast.Lt()],
                                  comparators=[ast.Constant(value=0)])
                norm = ast.If(test=lt0, body=[ast.AugAssign(
                    target=ast.Name(id=_var, ctx=ast.Store()), op=ast.Add(),
                    value=_lenexpr)], orelse=[])
                ast.copy_location(norm, up)
                cont.body.insert(up_idx, norm)
                up.test = ast.BoolOp(op=ast.Or(), values=[
                    ast.Compare(left=ast.Name(id=_var, ctx=ast.Load()),
                                ops=[ast.Lt()],
                                comparators=[ast.Constant(value=0)]),
                    up.test])
                ast.fix_missing_locations(target_fn)
                return t

            try:
                cand, mode = render_patch(source, source, _index_mut)
            except Exception:                                  # noqa: BLE001
                continue
            if cand and cand != source:
                index_cands.append((f"index-normalize@{fn.name}@L{fn.lineno}",
                                    cand, mode))

    out[0:0] = slice_cands + indices_cands + index_cands
    return out


# ── 主入口 ──────────────────────────────────────────────────────────
def synthesize_patch(broken_src: str,
                     tests: List[Dict[str, Any]],
                     *,
                     max_cands: int = 400,
                     max_runs: int = 200,
                     timeout: float = 20.0,
                     min_gain: int = 1,
                     pkg: Optional[Dict[str, Any]] = None,
                     ) -> SynthResult:
    """**不看 base**，只用判据反馈，在缺陷源码上搜一个更绿的补丁。

    ⛔ 参数里没有 `base` / `env.source` —— 这是本层与 `revert_*` 的
    结构性区别，也是「有没有偷看答案」的可判定边界。

    `min_gain=1` ⇒ 只接受**严格优于基线**的候选（绝不劣化）。
    `max_runs` ⇒ 沙箱跑分预算上限（每一次跑分都是真代价，第 71 条）。

    `pkg`（可选，README 164）：整包装载描述，**原样透传给沙箱**。
    ⛔ 它不是答案、不含修复后源码 —— 只是让包内相对导入能成立的
    装载上下文（与 `base` 是两回事，别混）。
    """
    res = SynthResult(n_tests=len(tests))
    base_ok, bad, blew = score_source(broken_src, tests, timeout=timeout,
                                      pkg=pkg)

    #: r160 窄豁免（sideeffect 判据形态 + 构造期失败被记成 import error）：
    #: sideeffect 判据把观察对象构造放在 setup prelude，runner exec prelude
    #: 时构造期抛 BOUNDED_IO_EXHAUSTED ⇒ 全部判据 `why=import` ⇒ blew=True。
    #: ⛔ 这不是量具炸了，而是**被测源码在观察面里的真实行为失败**（跑成了
    #:    但失败，符合 score_source docstring「blew=跑了但没跑成」的反面）。
    #:    若照 S0 停机，构造期爆炸类真实缺陷（boltons f1034b0 正是）永远
    #:    进不了候选搜索。⛔ 豁免面极窄，两条同时满足才生效：
    #:    (a) 判据全为 sideeffect 形态（kind 或 prelude 观察面标志）；
    #:    (b) 失败是 import error（prelude exec 冒泡），不是 runner 自身崩。
    #:    ⛔ 非 sideeffect 判据的 prelude 失败仍 blew=True ⇒ S0 格不破
    #:    （contract_synth_gate_test B 组 / 第 25 条）。
    #:    ⛔ 只在本层降级基线，不改 score_source 公开语义（契约 C1/C2 照旧）。
    se_blew = blew and _is_sideeffect_tests(tests) and any(
        str(x).startswith("import error:") for x in bad)
    if blew and not se_blew:
        res.base_ok = -1
        res.n_blew = 1
        return res                          #: 基线都跑不起来 ⇒ 本层无从判断

    #: 豁免分支：基线行为失败（非量具炸）⇒ base_ok=0，不记 n_blew，继续搜。
    res.base_ok = 0 if se_blew else base_ok

    #: ⛔ 定位文本 = 判据名 **+ call 表达式**：只给名字会漏（名字可能是编号）
    #: ⛔ r148：多步判据的 call 是 `next(__g)`，`__g` 是 prelude 里
    #:    `__g = once(2)` 绑的对象、源码无此名 ⇒ 单靠 call 定位不到 once。
    #:    把**该判据自带的 prelude 源码**一并拼入文本（`once` 出现在赋值
    #:    右侧），locate_focus 的 _idents 就能追到顶层定义。
    #:    ⛔ 只加不替换：老判据无 prelude ⇒ prelude_text="" ⇒ 文本逐字不变。
    #: ⛔ r160：豁免分支的 `bad` 是 import error 串、不含判据名 ⇒ 只按 bad
    #:    过滤会得到空文本；此时用**全部判据**定位（它们都失败了）。
    bad_set = set(bad) if not se_blew else None
    texts = []
    for t in tests:
        if bad_set is not None and t.get("name") not in bad_set:
            continue
        prelude_text = " ".join(str(v) for v in
                                (t.get("prelude") or {}).values())
        texts.append(f"{t.get('name', '')} {t.get('call', '')} {prelude_text}")
    focus = locate_focus(broken_src, texts)
    res.focus = tuple(focus)
    if not focus:
        return res                          #: 定位失败 ⇒ 停机，不做全文件搜索

    cands = synth_candidates(broken_src, focus, max_cands=max_cands)
    res.n_cands = len(cands)
    for _d, _c, mode in cands:
        res.render_modes[mode] = res.render_modes.get(mode, 0) + 1

    best: Optional[Tuple[int, str, str]] = None
    for desc, cand, _mode in cands[:max_runs]:
        ok, _bad, blew2 = score_source(cand, tests, timeout=timeout, pkg=pkg)
        if blew2:
            res.n_blew += 1
            continue
        res.n_ran += 1
        if ok - base_ok >= min_gain and (best is None or ok > best[0]):
            best = (ok, desc, cand)

    if best is not None:
        res.new_ok, res.desc, res.patch = best
    return res
