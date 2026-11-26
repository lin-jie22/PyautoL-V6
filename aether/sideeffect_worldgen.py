"""副作用观察判据形态（r156，用户拍板 B）。

背景
----
r146 producer 的判据形态是「逐 step expect 健康值 + 末步 raises
StopIteration」。真实 repo 里有一类缺陷（例 boltons `f1034b0`
JSONLIterator 在 EOF 无换行时无限 read）**产出序列相同、只在外部
状态上失控**：健康版构造期 read 有界，bug 版无限 read。老形态看不到
这种差异（§14.2 实测：extract 的 bug/fix 在逐 step + 末步口径下同分）。

本模块提供**平行**的第二形态：副作用读数观察。
  - 观察面是 `BoundedIO`（注入 prelude 的读次数计数器）；
  - 判据由「产出断言」+「精确读数断言」两条组成，缺一不可；
  - gold（健康读数）由 `probe_bounded()` 在健康源码上**实跑**取得，
    不硬编码、不由候选提供（skill 契约①③：标准不可被被测者改写）。
  - r157 收紧：读数断言为 `reads == gold`（精确），不是 `reads <= limit`
    （上界）。上界放过 reads=0 的「跳过读取直接给产出」假绿（真实缺陷
    f1034b0 的伪修形态）；精确口径要求真读次数与健康源一致。
    `reads_limit` 退为构造期 fail-closed 与 gold 搜索上界，不参与判定。

⛔ 边界（诚实）
----------------
1. 本模块**不进** `multistep_worldgen.build_multistep` 的默认路径，
   CLI 也未接线 ⇒ 老 71+ 次账本逐字可比；是否上生产须另行拍板。
2. 只观察 `read()` 次数这一种副作用；`peek()`/写侧副作用未覆盖，
   不外推「所有副作用都能判」。
3. 观察包装需要调用方按被测 API 手写 setup（例 `JSONLIterator(...)`）⇒
   不是全自动 producer，不能宣称自动覆盖真实 repo 全集。
4. `BoundedIO` 用 `io.StringIO` 内存文件，不碰真实文件系统： runner 的
   沙箱审计正确拒绝 `open`（实测 `V6_SANDBOX_DENY:open`），本模块顺其边界。

触发原因：用户拍板 §14.4 B「扩判据形态加副作用观察口径」。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from aether.synthesize import score_source

#: 独立 kind 名，不进 environment 的 kind 全集、不碰老 producer。
SIDEEFFECT_KIND = "sideeffect"

#: 观察包装的单一事实源。注入 prelude 后由判据唯一持有；候选只改被测源码，
#: 无法改写 `read` 的计数逻辑或上限（skill 契约①）。
_BOUNDED_IO_SRC = """import io
class BoundedIO:
    def __init__(self, s, max_reads=100):
        self.fo = io.StringIO(s)
        self.reads = 0
        self.max_reads = max_reads
    def read(self, size=-1):
        self.reads += 1
        if self.reads > self.max_reads:
            raise RuntimeError('BOUNDED_IO_EXHAUSTED')
        return self.fo.read(size)
    def __iter__(self):
        return iter(self.fo)
    def __getattr__(self, k):
        return getattr(self.fo, k)
"""


@dataclass(frozen=True)
class SideEffectSpec:
    """调用方声明的观察规格。⛔ gold 不在此处：由健康源实跑取得。"""

    setup: str                 #: 建立 `__fo = BoundedIO(...)` 与被测对象的 prelude 源码
    call: str                  #: 产出断言的表达式（例 `list(__it)`）
    expect: Any                #: 产出断言的期望值
    reads_limit: int = 100     #: 有界断言上界（候选不可写）

    def __post_init__(self) -> None:
        if not isinstance(self.setup, str) or not self.setup.strip():
            raise ValueError("setup 必须是非空源码字符串（fail-closed）")
        if not isinstance(self.call, str) or not self.call.strip():
            raise ValueError("call 必须是非空表达式字符串（fail-closed）")
        if not isinstance(self.reads_limit, int) or self.reads_limit < 1:
            raise ValueError("reads_limit 必须是正整数（fail-closed）")
        if "BoundedIO" not in self.setup:
            raise ValueError("setup 必须经 BoundedIO 建立观察面（判据不可旁路）")


def _prelude(spec: SideEffectSpec) -> Dict[str, str]:
    return {"__bounded_io": _BOUNDED_IO_SRC, "__side_setup": spec.setup}


def probe_bounded(source: str, spec: SideEffectSpec,
                  timeout: float = 10.0) -> Optional[Dict[str, Any]]:
    """在**健康源码**上实跑，取得 gold 读数；读不出/读炸 ⇒ None（fail-closed）。

    返回 `{"expect": <产出真值>, "reads": <真实读次数>, "n_tests": 2}`。
    ⛔ 不让调用方提供 gold：标准必须来自真实世界结果（skill 契约②③）。
    """
    pl = _prelude(spec)
    # step1: 产出断言在健康源上必须成立。expect 来自调用方声明的真实
    #        test 期望（外部权威），**不由被测源码提供**（skill 契约②③）。
    ok_out, bad_out, blown_out = score_source(
        source, [{"name": "__side_out", "call": spec.call,
                  "expect": spec.expect, "prelude": pl}], timeout=timeout)
    if blown_out or ok_out != 1 or bad_out:
        return None
    # step2: 读次数 gold —— setup 建好对象后立刻读 `__fo.reads`，此时未
    #        调用 spec.call，读数是构造阶段的真实副作用（真实缺陷就在这
    #        一步爆炸：`INFINITE_READ`）。从 0..limit 试，第一个真通过的
    #        即 gold。⛔ 不采信调用方给的读数，只采信健康源实跑。
    got_reads: Optional[int] = None
    for k in range(spec.reads_limit + 1):
        ok, _b, bl = score_source(
            source, [{"name": "__side_reads", "call": "__fo.reads",
                      "expect": k, "prelude": pl}], timeout=timeout)
        if not bl and ok == 1:
            got_reads = k
            break
    if got_reads is None:
        return None
    # step3: 消费后读次数必须仍 ≤ 上限（真缺陷会在消费中无限读）。
    ok_after, bad_after, blown_after = score_source(
        source,
        [{"name": "__side_out", "call": spec.call,
          "expect": spec.expect, "prelude": pl},
         {"name": "__side_bound", "call": "__fo.reads <= %d" % spec.reads_limit,
          "expect": True, "prelude": pl}],
        timeout=timeout)
    if blown_after or ok_after != 2 or bad_after:
        return None
    return {"expect": spec.expect, "reads": got_reads, "n_tests": 2}


def build_sideeffect_tasks(source: str, spec: SideEffectSpec,
                           timeout: float = 10.0) -> Dict[str, Any]:
    """产出两条判据（产出 + 有界观察）。健康源跑不通则 fail-closed 返回空。

    判据的 `expect` 与 `reads_limit` 只由本函数依据健康源真跑与调用方
    规格写入；被测源码里没有任何途径改写它们（skill 契约①）。
    """
    gold = probe_bounded(source, spec, timeout=timeout)
    if gold is None:
        return {"valid": False, "tasks": [], "reason": "probe_failed",
                "kind": SIDEEFFECT_KIND}
    pl = _prelude(spec)
    #: r157 收紧：读数断言从「≤ 上界」改为「== 健康源实跑 gold」。
    #: 上界口径放过了 reads=0 的假绿候选（跳过对齐直接 EOF：产出相同但不读
    #: 数据），真实缺陷 f1034b0 的伪修 `if rs==1.0`→`!=` 正是这种形态。
    #: ⛔ gold["reads"] 已在上方由 probe_bounded 在健康源实跑取得，此处只
    #:    把它写进判据；候选源码拿这组固定判据去判，无途径重算 gold（契约①）。
    #:    6 组场景实测真修复 reads 随内容/rs 变化而伪修恒为 0（报告 §17）。
    #:    reads_limit 仍保留作构造期 fail-closed 与 gold 搜索上界，不参与判定。
    tasks = [
        {"task_id": "se::output",
         "kind": SIDEEFFECT_KIND,
         "name": "side_output",
         "call": spec.call,
         "expect": gold["expect"],
         "prelude": pl},
        {"task_id": "se::bounded",
         "kind": SIDEEFFECT_KIND,
         "name": "side_bounded",
         "call": "__fo.reads == %d" % gold["reads"],
         "expect": True,
         "prelude": pl},
    ]
    return {"valid": True, "tasks": tasks, "gold": gold,
            "kind": SIDEEFFECT_KIND}
