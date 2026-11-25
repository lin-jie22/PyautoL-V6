"""多步判据**消费路径**（r151 · 生产闭环消费链）。

r146/r150 producer (`build_multistep`) 能把真实源码里的生成器函数转成
多步判据（prelude + next() 序列 + 末步 raises=StopIteration），但此前
**没有任何入口**进入主流程：`synthesize_tasks` 只调 `mutate_source`（老
单步算子，`DEFAULT_MUTATION_KINDS`），producer 的 env dict 无处可去。

本模块补的是**消费侧的两环**，且刻意做成平行通道：

1. `envs_from_multistep(source)` —— producer 产出 → 逐条过健康闸 →
   `Environment`。健康闸用真实 runner `score_source` 在**未变异的健康源码**
   上跑一遍，必须全绿才登记；⛔ 假阳性（如 r150 `chunk_ranges`：`probe`
   把 tuple 序列化成 JSON list，`got=(0,2) expect=[0,2]` 健康版就红）
   在此 fail-closed 拦下，绝不让它进主流程制造噪声（反证组 H2/H3）。
2. `synthesize_multistep_tasks(env, ...)` —— 用 r145 `mutate_stateful`
   造「该停不停」的 bug（而不是老单步算子），用 `score_source`（r147 已
   正确透传 prelude）判定，只留**真 F2P**：健康全绿 + 变异后末步转红。

## 为什么平行，不改 `synthesize_tasks` / `verify_source`（用户拍板纪律）

- ⛔ `synthesize_tasks` / `verify_source` 是判据核心，改其默认口径 ⇒ 全量
  128/1 账本、14 env/159 判据、冻结基线全部不可比（契约①尺子不可被
  被测者改写）。本模块**不改它们任何一行**，新函数显式调用才生效。
- ⛔ `verify_source` 不传 prelude（它调 `run_in_sandbox` 不带 prelude），
  所以多步判据走它会被误判成 import 红。本模块统一用 `score_source`
  （r147 已修，正确汇总每条 test 的 prelude）—— 这是唯一的判定入口。
- 新文件、零钉死、不进 discover（`*_consumer.py` 非 `*_test.py`），由专属
  契约 `tests/multistep_consumer_check.py` 显式调用。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .environment import Environment
from .multistep_worldgen import build_multistep
from .synthesize import score_source
from .stateful_mutator import (mutation_sites as stateful_sites,
                               mutate_stateful)


def envs_from_multistep(source: str, *, max_steps: int = 8,
                        timeout: float = 20.0,
                        expanded: bool = True
                        ) -> Tuple[List[Environment], Dict[str, Any]]:
    """producer 产出 → 健康闸 → `Environment` 列表。

    返回 `(healthy_envs, report)`：
    - `healthy_envs` 只含**健康源码上全绿**的判据（可安全进主流程）；
    - `report` 逐条记账：`accepted` / `rejected`（含假阳性 why）、`n_built`
      / `n_accepted`，供观测侧分辨「没产出」与「产出了但被闸拦下」。

    ⛔ 健康闸是**消费侧**新加的，不改 producer `build_multistep` 的返回
    （老 11 条读数保留可比）；老口径 `expanded=False` 亦可复现。
    """
    produced = build_multistep(source, max_steps=max_steps, expanded=expanded)
    healthy: List[Environment] = []
    accepted: List[str] = []
    rejected: List[Dict[str, str]] = []
    for env in produced["envs"]:
        #: ⛔ 先下沉 prelude 再判定 —— `score_source` 从**每条 test 的
        #: `prelude` 键**读 setup（与 `Environment.from_dir` 同源），
        #: producer 原始 env 的 prelude 在顶层，不下沉则 runner 里 `__g`
        #: 未定义 ⇒ 每条判据 import 红 ⇒ 健康闸误杀全部（r151 烟测抓到）。
        pl = env.get("prelude") or {}
        armed = []
        for t in env["tests"]:
            tc = dict(t)
            if not tc.get("prelude"):
                tc["prelude"] = dict(pl)
            armed.append(tc)
        n_pass, bad, blown = score_source(source, armed, timeout=timeout)
        n_total = len(armed)
        if blown or n_pass != n_total or bad:
            #: 健康源码都过不了 ⇒ 假阳性判据，fail-closed。
            rejected.append({"name": env["name"],
                             "why": ("blown" if blown else "unhealthy"),
                             "n_pass": str(n_pass), "n_total": str(n_total),
                             "bad": ",".join(bad[:5])})
            continue
        healthy.append(Environment(
            env_id=env["name"], source=source, tests=tuple(armed),
            note=f"multistep::{env['meta']['generator']}"))
        accepted.append(env["name"])
    report = {"n_built": produced["n_built"], "n_accepted": len(healthy),
              "n_rejected": len(rejected), "accepted": accepted,
              "rejected": rejected, "skipped": produced["skipped"]}
    return healthy, report


def synthesize_multistep_tasks(env: Environment, *, max_n: int = 8,
                               timeout: float = 20.0,
                               kinds: Tuple[str, ...] = ("stateful",)
                               ) -> Dict[str, Any]:
    """对一条多步 env 合成真 F2P 任务：状态机造 bug + 多步判据判定。

    ⛔ 只保留真 F2P：健康全绿（envs_from_multistep 已保证）+ 变异后至少
    一条判据由绿转红，且**末步 `raises=StopIteration` 那条**转红（证明抓的
    正是「该停不停」这个多步维度，而不是随便一个单步差异）。

    返回 dict（不引新类，避免碰 genome/账本反序列化）：
    `{"tasks": [...], "attempted", "valid", "n_no_failure", "n_not_tail"}`
    """
    sites = stateful_sites(env.source, kinds=kinds)
    tasks: List[Dict[str, Any]] = []
    attempted = n_no_failure = n_not_tail = 0
    tests = list(env.tests)
    tail_name = tests[-1].get("name") if tests else None
    for i in range(min(max_n, len(sites))):
        attempted += 1
        try:
            bug_src, desc = mutate_stateful(env.source, which=i, kinds=kinds)
        except Exception:                                   # noqa: BLE001
            continue
        n_pass, bad, blown = score_source(bug_src, tests, timeout=timeout)
        if blown or not bad:
            n_no_failure += 1
            continue
        #: 末步转红才算抓到多步维度（健康全绿 ⇒ 这里的 bad 都是新红的）。
        if tail_name not in bad:
            n_not_tail += 1
            continue
        #: ⛔ r155：形态名写进任务元数据（不是难度标注）——它是 CLI 注入
        #:    判别轴的**唯一来源**，候选/reward 都碰不到（第 0 条）。
        #:    ⛔ 老 `stateful` 的 task_id 逐字不变（`s{i}`）；新形态另起
        #:    `op{i}` 前缀，避免同一 env 上两形态撞 id（H1 不重叠闸）。
        _kind = tuple(kinds)[0] if len(tuple(kinds)) == 1 else "mixed"
        _tag = "s" if _kind == "stateful" else "op"
        tasks.append({
            "task_id": f"ms::{env.env_id}::{_tag}{i}",
            "env_id": env.env_id,
            "kind": _kind,
            "broken_source": bug_src,
            "desc": desc,
            "fail_to_pass": bad,
        })
    return {"tasks": tasks, "attempted": attempted, "valid": len(tasks),
            "n_no_failure": n_no_failure, "n_not_tail": n_not_tail}
