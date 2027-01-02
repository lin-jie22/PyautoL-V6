# V6 · AETHER

**可验证的自进化智能体骨架**（Autonomous Evolving Task-Harness with Empirical Reward）

> 📖 **想直接用它**（怎么敲、用在哪、任务怎么写）→ **`docs/USAGE.md`**
> 本文件是设计理由与纪律条目（110+ 条），当参考手册查，不要当入门读。

---

## 1. 一句话命题

> **每一次自我修改，都必须能被独立地证伪、回放和撤销。**

V5（mnemosyne）证明了：一个自改进系统要在"自证变好"这件事上不自我欺骗，
靠的是**纪律**——红契约、冻结基线、反证组、三轮对照、零新红。
但那些纪律住在工程师（和一份记忆手册）里，系统本身并不知道它们。

V6 做的事是把这些纪律**下沉成系统的结构**：

| V5 的做法 | V6 的结构 |
|---|---|
| 靠人记得"先写红测试" | 冻结非回归闸是**准入条件**：闸不过，根本不评估它有没有变好 |
| 靠人记得"发展集涨了也可能是假的" | held-out 泛化闸：另一个**从不参与选择**的环境，只在裁决时用一次 |
| 靠人记得"别信自述" | `Verdict` 无 evidence 即作废；自述/打分字段出现 ⇒ 判定作废 |
| 靠人记得"判据同源" | `Verdict.reward` 是唯一奖励定义，结构上去掉了第二条通路 |
| 靠人记得"口径变了要留痕" | `supersede()` 强制返回（新基线, 旧基线标记），旧基线禁止再当基准 |
| 状态散在 3 个 DB + 多个 JSON | 唯一事实源 = 账本（内容寻址 + 哈希链），改一条就断链 |
| 事后查日志才知道发生了什么 | 提交与回滚**两种结果都进账本**，可回放 |
| 靠外部 AI 写补丁来改进自己 | 自进化闭环内建：MINE → PROPOSE → VALIDATE → SELECT → COMMIT/REVERT |

---

## 2. 30 秒上手（离线，零依赖）

```bash
cd <你的仓库>                       # 本仓库根（clone 下来的那个目录）
PY=python3                          # 3.11+ 即可；也可写 venv 里的绝对路径

# ⛔ 只用 stdlib：**不需要 pip install**（`pyproject.toml` 只为"可安装"而存在，
#    运行期依赖是空的，且这一点由 `contract_packaging_test.py` 静态守着）。
#    `python -m aether` 与 `python -m aether.cli` 是同一个入口（前者是转发）。
$PY -m aether --version            # V6 · AETHER <版本>（账本格式 vN）
$PY -m aether synth                # 合成任务：看 yield，不是看尝试次数
$PY -m aether.cli evolve --rounds 3 --group 3
$PY -m aether.cli verify-chain     # 账本链是否被篡改过
$PY -m aether.cli rebuild --check  # 投影（SQLite）与账本对不对得上
$PY -m aether.cli rebuild          # 对不上时的恢复路径（备份旧库 → 重放 → 再对账）
$PY -m aether.cli memory show      # 记忆库完整性读数（混库/空向量/污染/对账）
$PY -m aether.cli memory backfill  # 存量记忆补记账本证据（对账告警的出口）
$PY -m aether.cli memory reindex --to hash   # 换 embedder 后的唯一恢复路径
$PY scripts/demo_evolve.py         # 端到端 demo + 出报告
$PY scripts/llm_e2e.py --rounds 3  # 真模型端到端：跑通 vs 赢过
$PY scripts/llm_e2e.py --no-llm    # 离线对照组（模板提议器）

# 契约测试（含反证组）—— ⛔ **一条命令，一个退出码**
# ⛔⛔ 以前这里是一句 shell `for` 循环。它**不是闸**：没有失败聚合 ⇒
#    退出码 = 最后一次迭代 ⇒ 中间任何一份契约变红都被吞掉；
#    而且 `--e2e` 被传给不支持的契约 ⇒ 几十次纯重复。
#    现在判据只有一份（`aether/check.py`），下面两条命令共用它。
$PY -m aether.cli check -j 4            # ← 全量验收（含 --e2e 与五态分类）
$PY scripts/run_contracts.py -j 4       # ← 同一判据的薄壳（默认并行）

# `check` 的五态：pass / fail / timeout / error / skip
#   · 任何 fail/timeout/error ⇒ 整条命令退出码非 0（真闸）
#   · skip 不算通过、也不拦（"不可判别 ≠ 有罪"），但报告里必须可见
#   · `--only X` 只跑子集 ⇒ 报告**明说**是子集，不与"全绿"同形
# ⛔ 每份契约用 `SUPPORTED_MODES = ("default", "e2e")` 声明自己支持哪些
#    模式；**未声明 ≠ 只有一种模式**（前者是"没接线"，报告要点名）。

# 运维面（r34 补齐）
$PY -m aether.cli doctor                # 一条命令体检（只读）
$PY -m aether.cli backup --to backups   # 备份账本/记忆/投影（自带校验和）
$PY -m aether.cli restore --from backups/backup-xxx --yes
$PY -m aether.cli evolve --checkpoint cp.json --resume   # 断点续跑
$PY -m aether.serve --api-token $TOKEN  # 非本机部署必须带上

# 环境变量：全部**可选**（不给就离线跑，这是设计不是妥协）。
# ⛔ 变量清单与代码**同源**：`contract_env_docs_test.py` 会把 `aether/` 里
#    出现的每个 V6_* 与 .env.example 逐个对照（漏一个就转红）。样例见
#    `.env.example`。注：V6_EMB_API_KEY 曾是被读入却不使用的死配置
#    （r251 已修：现在真作为 Bearer 头发给嵌入端点，由
#    `contract_embed_auth_test.py` 抓真实请求头守住）。
cp .env.example .env.my && $EDITOR .env.my   # 例：填入 LLM / 嵌入端点

# 发布与变更
$PY -m aether --version              # 版本 + 账本格式（唯一事实源 _version.py）
cat CHANGELOG.md                     # 含"已知边界"一节：没做/没验的事都在里面
git tag v0.2.0                       # 版本号必须能锚定到某个提交（有契约守）

# 种子现场：新克隆的仓库没有 data/（运行产物不进版本库）
$PY -m aether --root data/seed doctor    # ⛔ `--root` 在子命令前后都可以写
$PY -m aether --root data/seed rebuild   # 库只是视图：从账本重放出来

# 反证探针：单独挖某一类缺口的**对拍脚本**（不是契约测试，是取证工具）
$PY scripts/probe_spread_audit.py   # held-out 没判别力时闸会不会假放行
$PY scripts/probe_sandbox_audit.py  # 沙箱是"真隔离"还是"只是 subprocess"
$PY scripts/probe_memory_audit.py   # 一次 _collect 的内存峰值花在哪（含投影库场景）
$PY scripts/probe_self_reference.py # 自指负载：多少产出在给自己造机器（只读）

# TypeScript 监督器（Node ≥22 原生跑 TS，无需 npm install）
# ⛔ node 不一定在 PATH 上：脚本与契约都按「V6_NODE → PATH → 受管家目录」
#    同一顺序查找，找不到就明确报红而不是静默跳过。
NODE=${V6_NODE:-$(command -v node || ls -d ~/.workbuddy/binaries/node/versions/*/bin/node 2>/dev/null | tail -1)}
cd supervisor && $NODE src/selfcheck.ts                    # 含跨语言一致性验证
$NODE src/index.ts --ledger ../data/ledger.jsonl --watch 30

# 控制台（三栏工作台）
$PY -m aether.cli ui                       # 起服务 + 开桌面窗口（推荐）
$PY -m aether.cli ui --no-open            # 只起服务
$PY -m aether.serve --console console     # → http://127.0.0.1:8611/console/

# REA（外部逆向引擎，经能力清单调用）
$PY -m aether.cli caps --caps capabilities.rea.json list
$PY -m aether.cli caps discover                  # 探本机已有工具 → 生成能力清单
$PY -m aether.cli caps discover --out my.json    # 写成文件，之后 --caps my.json

# 能力候选：发现 → 候选 → 过闸 → **人批准** → 人装 → 复验
# ⛔ 这一串是"想装东西但**不自己装**"的完整路径：引擎不执行安装、
#    不发网络请求；它只产出提案、过闸、留痕，并把安装命令**交给人**。
$PY -m aether.cli caps candidates propose                    # 生成本机缺什么
$PY -m aether.cli caps candidates validate --tool radare2     # 过闸（看原因）
$PY -m aether.cli caps candidates approve --tool radare2 --by 你 --yes
#   ⛔ 没有 --yes 一律不推进（退出码非 0）；不留名也不批。
$PY -m aether.cli caps candidates hint --tool radare2        # 给人执行的命令
#   装完重跑 `caps discover` 复验；每次状态都进账本（cap.candidate）。

# 判据集（尺子）变更之后：**重新发布**，不是删事件
# ⛔ 判据集有内容寻址身份（`aether/judge.py`）：改一行判据代码，
#    历史读数与未来读数就**不同尺子** ⇒ 跨尺子比较被拒（doctor 会报）。
#    出路是"保留前缀 + 留痕 + 断点续新链"，删事件会**断链**（实测过）。
$PY scripts/relaunch_ledger.py --out data/ledger.v2.jsonl \
    --reason "为什么换尺子" --by 你            # 默认 dry-run，先看方案
$PY scripts/relaunch_ledger.py --out data/ledger.v2.jsonl \
    --reason "为什么换尺子" --by 你 --apply    # 真写新链（不覆盖原账本）
# ⛔ 为什么不直接自动装（三条都绕不过）：判据必须离线可回归（宪法）、
#    子进程网络动作被动作级拦下（沙箱）、"自动下载并执行"会跳过
#    "人审过这份清单"（信任）。详见 aether/caps_candidate.py。
# ⛔ 这个命令**只发现、不下载不安装**：它探路径与版本、生成清单。
#    "从网上找了装"是刻意不做的 —— 判据必须离线可回归（宪法）、
#    子进程的网络动作是动作级拦下的（沙箱）、且"自动下载并执行"
#    会把"人审过这份清单"这一步整个拿掉（见 aether/discover.py 的说明）。
#    装工具是**人**的事（会改环境、涉许可证与供应链）；装完重跑即可。
# ⛔ 探到的条目状态是 `discovered_unwrapped`：它证明工具**存在**，
#    但 argv 是版本探针命令 ⇒ 还没被包装成可用能力（存在 ≠ 可用）。
$PY -m aether.cli caps --caps capabilities.rea.json invoke rea.doctor --json '{}'
$PY -m aether.cli caps --caps capabilities.rea.json \
    invoke rea.analyze_javascript_application --json '{"path":"/绝对路径/目标"}'
$PY -m aether.cli caps --caps capabilities.rea.json \
    invoke rea.inspect_android_package --json '{"path":"/绝对路径/目标.apk"}'
# ⛔ `--caps` 是 **caps 子命令自己的**开关，写在 `caps list` 之后会报
#    unrecognized arguments（实测踩过）。
# ⛔⛔ APK **不走** `rea.analyze`：它的自动候选只有 ghidra/hopper/ida
#    三个**可执行体** provider，会统一拒掉 `target_kind=archive`。
# ⛔⛔ 原生二进制（Mach-O / ELF / PE）走 rea.analyze，需 Ghidra 引擎；
#    其 `normalized_result` 是**概览**：给 image_base / 段表 / 三个计数，
#    **不给**过程名与字符串实体（要名字需上游别的操作，别拿概览硬要）。
```

**零第三方依赖**（Python stdlib + Node 内置模块）。这不是洁癖：
自进化系统的判据必须离线可回归 —— 一旦依赖网络或模型，
"零新红""非回归"这些判据就会随供给波动而失效
（V5 实测：链首供应商 82% 429，整条供给链废掉两轮）。

### 2-bis. 作为**安装包**使用（`pip install`，r61）

```bash
python3 -m pip install .        # 零依赖；装完直接有 `aether` 命令
cd ~/my-agent-project           # ⛔ 换一个**空目录**，别有仓库
aether init                     # 建骨架：data/ tasks/ backups/ .aether
aether status                   # 数据落点 = ./data/ledger.jsonl
```

**装完就有能真跑的事（r61 修掉的「内容断层」）**

以前 `tasks/` 是仓库资产、刻意不打进 wheel ⇒ 装完能建骨架，但**没有一件能真跑
的事**（`synth` 直接报「没有任务源」）。现在 wheel 里带一份**示例任务集**：

```
aether/seeds/tasks/          ← 仓库里是 symlink → ../../tasks（零重复）
   _inspect/{task.py,tests.json}
   textscore/{task.py,tests.json}
   …（14 个任务 / 28 个文件）
```

- 构建时 setuptools 会**跟随符号链接**把真实文件写进 wheel ⇒ 仓库只有一份源码，
  安装物是真快照（不是指向仓库的指针）。
- `aether init` 把它们**物化**到 `<root>/tasks/`：已存在的不覆盖（记 `existing`）、
  `--dry-run` 一字节不落、包里没有就 `available=false` 并给理由。
- 判据是**装完能出数**，不是「文件在不在」：

```
$ cd ~/my-agent-project && aether init
   示例任务集：_inspect, _parser, …, utils（28 个文件，来自 …/aether/seeds/tasks）
$ aether synth --max 24
   "attempted": 10,  "valid": 5,  "yield_rate": 0.5
```

⚠️ `--max 24` 只跑出 10 次尝试：**受可变异点总数限制，不是坏了**。
`--max 2` 会给出 `yield=0`，看着像"示例跑不动"，其实是样本量不够。

**装完怎么知道自己没装坏（r61 修掉的「可信断层」）**

68 份契约是仓库资产、全量要 30+ 分钟，装出来的包里一份都没有 ⇒
`aether check` 在安装态只会说「0 份契约」。所以另有一条**自检子集**：

```bash
aether selfcheck              # 10 项 / ~1.5s / 预算 60s
aether selfcheck --only ledger,seed
aether selfcheck --json
```

| 项 | 守什么 |
|---|---|
| `root.priority` | 五支优先级 + 兜底不落包目录 |
| `root.not_pkg` | 安装态解析到 home，**包目录零写入** |
| `ledger.roundtrip` | 跨实例读回一致，hash/prev_hash 都在 |
| `ledger.chain` | 干净过、篡改被抓住 |
| `ledger.replay` | 两次重放逐条相同 |
| `gate.teeth` | 人审闸拒未知启动词 / `--force` / 缺复验；机器闸只认 `brew install` |
| `state.no_downgrade` | 已裁决状态不许被机器回退 |
| `backup.roundtrip` | 还原后 sha256 一致 |
| `seed.tasks` | **物化出来的示例真能跑**（不是"文件在"） |
| `deps.zero` | 除自己外没有第三方模块被加载 |

三态 `ok / broken / skip` **不许合并**：`skip` 是「这条没条件测」，
既不算过也不算坏事；而 `selfcheck` 红的时候你该相信它 —— 这一点由
`contract_selfcheck_test.py` 的 **10 个注入反证**逐项钉住（把每道闸的
背后机制打断，对应那一项必须红，一条不漏）。

**数据根怎么定（五支，顺序固定；`path_source` 可查）**：

| # | 判据 | 来源标签 | 语义 |
|---|---|---|---|
| ① | `--root X` | `flag` | 用户说了算 |
| ② | `$AETHER_ROOT` | `env` | 脚本 / CI 说了算 |
| ③ | 包位置是仓库 | `repo` | **开发态**（`pip install -e .` 也是这一支）；cwd 在**别的工作区**里时让位于 ④ |
| ④ | 向上找到 `.aether` | `workspace` | `aether init` 过的工作区 |
| ⑤ | `~/.local/share/aether` | `home` | 安装态兜底 |

⛔⛔ `paths.ROOT` 的语义是**「代码在哪」**，`resolve_root()` 才是「**数据在哪**」。
两者在仓库里恰好相等，装成 wheel 后就分开了 —— 实测（干净 venv）修前：

```
$ aether status
"path": "…/venv/lib/python3.13/site-packages/data/ledger.jsonl"
```

它**不是崩溃**：能读能写、`rc=0`、读数看着正常。三条后果没有一条会报错 ——
`pip install -U` 重装即丢账本、两个项目共用一个 venv 就混库、只读镜像第一次
写账本就崩。**「悄悄写错地方」比「崩」更坏**：崩了会有人查，写错了没人查。

⛔ ③ 的判据是「仓库资产在不在」，**不是「cwd 在不在仓库里」**：68 份契约都
在仓库根跑，而它们大半把子进程的 `cwd` 设成临时目录；若按 cwd 判，那些子进程
会掉到 ⑤（`~/.local/share/aether`）⇒ **测试写生产库**。

⛔⛔ 但 ③ 因此有个反直觉的副作用，r61 第二块修掉了：`pip install -e .` 装的
就是**仓库本身**，于是 `cd ~/my-project && aether evolve` 也落回仓库账本 ——
两个项目混库，而两边都「看着正常」（与修前 `site-packages/data/` 是同一个病，
换了件衣服）。修法是给 ③ 加一个**唯一的例外**：

```
cwd 在仓库**外** 且 那里确实是一个 `aether init` 过的工作区 ⇒ 工作区说了算
```

⛔ 例外只认**找得到的 ④**，不是「cwd 在仓库外就换根」—— 后者会让上面那批
在临时目录里跑的子进程集体掉到 ⑤。两条都钉在 `contract_root_resolve_test.py`：

| 断言 | 守什么 |
|---|---|
| `F1` | cwd 在仓库外的工作区里 ⇒ 工作区优先（`-e` 装不再混库） |
| `F1c` ⛔⛔ | 例外只认找得到的 `.aether`；临时目录里没有 ⇒ **仍然落仓库** |
| `F1d` ⛔ | 仓库内部的 `.aether` 不生效（根不许被拽出仓库） |
| `F1e` ⛔ | 反证：`_within` 恒 True（= 修前行为）⇒ `F1` 必须翻回仓库 |

---

## 3. 目录

```
V6/
├── aether/                 核心（Python，stdlib only）
│   ├── ledger.py           内容寻址追加账本（唯一事实源）
│   ├── verifier.py         RLVR 内核：奖励只来自可执行判据
│   ├── agent.py            确定性执行体：harness 5 层**都有后果**
│   ├── genome.py           harness 5 层 + 基因/胶囊 + 爆炸半径
│   ├── nongression.py      冻结非回归闸（准入，不是评估项）
│   ├── generalization.py   held-out 泛化闸（发展集涨 ≠ 变强）+ 难度分层
│   ├── repair.py           修法基线 + **可执行**难度分层（easy/hard）
│   ├── environment.py      环境优先 + 任务合成 + 执行验证（F2P）
│   ├── embeddings.py       可插拔嵌入 + dim 契约 + 显式降级（禁静默混库）
│   ├── retrieval.py        检索判别力基准 + 嵌入选型闸
│   ├── runtime.py          轨迹 + token 归属记账 + 信用分配
│   ├── attribution.py      反事实层归因（逐层消融 + 联合消融 ⇒ 冗余）
│   ├── memory.py           5 层记忆 OS + 持久化 + 装载污染闸 + 继承闸
│   ├── evolution.py        self-harness 循环（MINE/PROPOSE/VALIDATE/SELECT/COMMIT）
│   ├── store.py            SQLite 投影（可由账本重建 + 账本/投影对账）
│   ├── providers.py        可插拔 LLM + LLMProposer（模型输出当不可信输入）
│   ├── cli.py / serve.py   命令行 / HTTP API（共用同一份记忆读数）
│   ├── checkpoint.py       断点续跑（轮号接续 + 换环境拒绝）
│   ├── backup.py           备份/恢复（唯一事实源此前无退路）
│   ├── doctor.py           一条命令体检（三态：ok / fail / skipped）
│   ├── check.py            全量验收（一条命令、五态、**聚合退出码**）
│   ├── provenance.py       账本出处（谁写的、按哪版格式写）
│   ├── discover.py         从本机已有工具生成能力清单（**发现**，不下载不安装）
│   ├── _version.py         版本号/格式号的**唯一事实源**
│   ├── paths.py            目录布局的唯一事实源（cli/serve/doctor 共用）
│   ├── caps_candidate.py   能力候选：发现 → 闸 → 留痕 → **人批准**（引擎不装）
│   ├── judge.py            **判据集身份**：尺子有指纹，变异够不到它
│   ├── world_facts.py      **陈述性知识**：学到的事实可继承/可选/可回滚
│   ├── learner.py          外部知识摄入（复用记忆闸，不自搞一套）
│   ├── aging.py            跨轮退化检测（ALE 四类信号）
│   ├── interop.py          UCI 通用接入层（agent/skill/tool 挂得上叫得动）
│   └── ui.py               桌面窗口（同源托管，不引 Electron）
├── tasks/                  可验证环境（`--envs auto` 时全部纳入，见第 104/105 条）
│   ├── textscore/          数值归一化与打分（手写种子，4 个之一）
│   ├── eventflow/          事件流聚合（会话切分 / 滑动窗口 / 分位数）
│   ├── stateflow/          状态机（转移 / 合法性 / 可达性 / 路径计数）
│   ├── scheduler/          区间调度（冲突 / 最大并发 / 贪心 / 区间合并）
│   └── core/ token/ textwrap/ _inspect/ _parser/ _writer/
│       chaos/ encoder/ shlex/ utils/
│                           由 `scripts/worldgen.py` 从 **Python 标准库真实源码**
│                           切出（oracle 由执行得到，非人工编造）。
│                           ⛔ 入套件要过**题源强度闸**：有效变异体 < 2 ⇒ 弃
│                           （世界大小会撒谎，题量不会，见第 105 条）
├── tests/                  55 个契约测试（RED→GREEN + 反证组；`aether check` 一条命令跑全）
├── supervisor/             TypeScript 外部监督器（只读账本 + 异常检测）
├── console/                零构建的只读可视化控制台
├── data/seed/              **种子数据**（随仓库发布的最小现场：小账本 + 记忆）
├── scripts/demo_evolve.py  端到端 demo + 报告
├── scripts/worldgen.py     从真实 Python 源码切出可验证环境（三道硬闸，见第 104 条）
├── scripts/ab_generalization.py  泛化闸单变量对照实验（A/B/C/D 四组）
├── scripts/embedding_bench.py    嵌入判别力对照（中/英）+ 选型闸裁决
├── scripts/llm_e2e.py            真模型端到端：跑通 vs 赢过（可复现读数）
└── docs/                   ARCHITECTURE / FRONTIER_2026 / demo 报告
```

---

## 4. 语言选择与理由

| 语言 | 用在哪 | 为什么 |
|---|---|---|
| **Python 3.13** | 核心运行时 | 生态（AST 操作、sqlite3、subprocess 沙箱）最好；类型注解 + dataclass 让"产物可编辑可寻址"表达得很干净 |
| **TypeScript** | 外部监督器 + 控制台 | 监督器必须**独立于被监督系统**：不同语言 = 不同运行时 = 不可能被同一批 bug 带偏。Node 22 原生运行 TS，零构建 |
| **SQL（SQLite）** | 投影查询 | 只做索引视图，可由账本重建 |
| **JSON Lines** | 跨语言契约 | 账本格式。两端各自实现同一条判据，任一侧漂移都会被 `verify_chain` 抓到 |

没有引入 Rust/Go：本机无工具链，且它们能提供的（更强隔离/更快检索）
在当前规模不是瓶颈。**接口留好了**（`providers.py` 的 embedder/LLM、
`environment.py` 的沙箱 backend），要换就换。

---

## 5. 系统如何自证（判据清单）

这 54+18 条是 V6 的"宪法"（第 55–64 条见 §5-bis，第 65–68 条见 §5-ter，
第 69–72 条见 §5-quater）。
每条都有对应的契约测试守着：

1. **事实只有一份**：账本（hash 链）。SQLite 是投影，`rebuild_from_ledger()` 可重建。
   ⛔⛔ 实测（2026-10-13）：投影曾**丢掉 89.7% 的执行历史** —— 账本 495 条
   `eval.verdict`、库里只剩 51 条（`run_id` 不唯一 ⇒ `INSERT OR REPLACE`
   互相覆盖），而"库只是视图"这句话被一个**恒真断言**（`n >= 0`）绿了很久。
   修法三处：run_id 唯一化（锚在账本 seq）、账本带上 run_id、初始 harness
   也必须先进账本。现在 `rebuild` 是命令，`status` 每次都对账（见第 19 条）。
2. **奖励只来自执行判据**：`Verdict.reward` ∈ {0,1}，来自 `verify(env_state)`，
   不来自模型自述/打分（`SELF_REPORT_KEYS` 一出现即作废）。
3. **没有证据的判定不算判定**：check 缺 evidence ⇒ 判定无效、reward 归 0。
4. **先证没变坏，再谈变好**：非回归闸（冻结套件）是准入；闸不过 ⇒ 不评估发展集。
5. **发展集涨了 ≠ 变强了**：held-out 泛化闸 —— dev 涨而 held-out 不涨 ⇒
   判 overfit，不提交。held-out **不参与候选选择**（一参与就变第二张发展集）。
6. **held-out 自己也要有判别力**：难度分层（easy/hard，由"通用修法能否修好"
   **执行判定**）。分层裁决必须与发展集**同层对照**：发展集同层也涨不动 =
   能力边界（放行）；发展集同层涨了而 held-out 同层没涨 = 挑食（拦截）；
   拿不到同层数据 = 无从判别（判 inconclusive，同样拦截）。
   ⛔ 少了同层对照会**自指死锁**：`hard` 的定义就是"通用修法修不好" ⇒
   通用修法在 hard 层增益必然 0 ⇒ 唯一能泛化的修法被永久拦死（实测过）。
7. **harness 的 5 层都有后果**：改 L0/L1/L2/L4 都会改变 reward（单变量实测）。
   路由键按"任务类别"而非"环境名"—— 前者换环境仍可达，后者立刻失效。
8. **口径不可比就不比**：`check_caliber` fail-closed；改口径必须 supersede
   并留痕；绝对相似度跨 embedder 不可比（嵌入切换只认 recall@1 与 margin）。
9. **弱点必须有证据**：没有失败 run ⇒ 这一轮正确地什么都不做（并记账）。
10. **两种结果都算成功**：提交成功、正确地拒绝 —— 都进账本。
11. **模型输出是不可信输入**：语法闸（L0 双锁/白名单）→ 解析闸（不返回
    半成品）→ 语义闸（与模板提议器完全相同）。模型再差也只是少提变异。
12. **有机制 ≠ 这条路被走到**：因果链可达性要**计数**，不能靠"模块写好了"。
    实测普查抓到三条装饰链路（L4 记忆 0 次 / 信用分配 0 次 / 端到端只用 2 个
    环境）。绿测试证明机制存在，不证明机制被使用。
13. **记忆只能由执行填充，不能预置答案**：预置"基线/修法"会把 reward 顶到
    天花板 ⇒ 弱点被掩盖 ⇒ 进化永久空转（两种预置都实测翻车）。
    ⛔⛔ **跨运行继承的记忆同样不得进入因果链**：它把同一个种子 harness 的
    基线从 0.0 抬到 0.6 ⇒ 结果依赖历史（不可复现）⇒ 且记忆在**冒充能力**。
    继承的记忆只供提议器参考，reward 判据只依赖本轮执行。
14. **能力要能归因到层**：反事实层消融（去掉这一层，reward 掉多少）。
    先验证可重放，不可重放 ⇒ 不给数字；归因只在提交**之后**算，不参与选择。
    ⛔ 归因必须挑**提升真的发生**的任务：在恒 0 的任务上消融，答案必然全 0
    —— 那不是"层没贡献"，是在永远读 0 的尺子上量差值。
15. **缺的是采样还是能力，别搞混**：发展集没采到某个难度层 ⇒ 无从同层对照
    ⇒ 闸只能判"不可判别"。那是**采样配置**问题，不能让候选背锅 ——
    自动补采样补齐（合成任务与候选无关，不给任何优待）。
16. **观测侧不得有假仪表**：不随被测对象变化的读数等于没有读数。
    实测 `/api/status` 的 memory 段是硬编码的 `{"tiers": ["L0".."L4"]}`
    —— 库里 0 条也报五层、被污染也报正常 ⇒ 污染在账本里可见、在控制台
    不可见。读数判据必须与写入侧**同源**（词表不抄第二份）。
17. **一条闸配一条出口**：换 embedder ⇒ 整库拒载（正确），但拒载后若无
    恢复路径就是死胡同。`memory reindex` 是唯一出口，且失败**不落盘**。
18. **「跑通」≠「赢过」**：真模型能产出 9 个过闸候选（跑通），但泛化闸
    放行 0 次（没赢过）。为了让它赢去放宽闸 = 把"讨好判据"判成"泛化"。
    ⛔ 只能告诉模型**规则**，不能告诉它**答案**（讲了就是替它考试）。
19. **视图必须能与事实源对账**：`status` 每次都做「账本 vs 投影」比对
    （键集合 + 字段 + **条数**），对不上就明确报"基于投影的读数不可信"，
    且 `rebuild` 是它的出口（备份旧库 → 从账本重放 → 再对账）。
    ⛔ 条数比对是**丢历史**的唯一抓法：键比对只能发现"对不上"，发现不了
    "压根没写进来"（495 → 51 就是这么被抓到的，控制台当时只显示 51）。
    ⛔ 同键覆盖本身必须进账（`overwrite_count`）：静默正确是这里最大的风险。
20. **闸自己不能是假的**：冻结套件为空时，非回归闸原本恒绿
    （`passed = 无回归 and 无错误`）—— **准入闸在自己最该响的时候放行**。
    改成 fail-closed。
    ⛔⛔ 但"基线里没有一条通过"**不能**同样拦死：系统还没能力 ⇒ 基线全 0
    ⇒ 每个候选都被拦 ⇒ 永远无法进化 —— 与难度分层那个自指死锁同形态。
21. **跨轮/跨运行的判据必须有会话归属**：`round_no` 每个进程都从 1 重新
    数，只按它匹配会把跨小时的两次运行凑成"同一轮"。实测：监督器那条
    "泛化闸被绕过"的规则在真实账本上报了 **13 条 critical，逐条核对后
    8/8 全是误报**（被拦的是 `patch:textscore`，被点名的却是另一个候选
    的合法提交）。现在事件带 `sid`，匹配要同 capsule **且**同会话。
    ⛔ 永远在喊狼来了的规则 = 没有规则；归属未知时**不许**硬判，要报
    "不可判定"（`GATE_BYPASS_UNVERIFIABLE`）而不是判成"已证明绕过"。
22. **记忆也在因果链上，所以也要进账本**：记忆跨运行继承、直接喂给提议
    器。实测账本里 0 条写入事件、而 `data/memory.json` 躺着 11 条 ⇒
    谁写的、何时写的、被闸拒了多少都查不到。现在每次写入尝试（**含被拒
    的**）都记 `memory.write`，`status` 做「文件 vs 账本」对账。
    ⛔ 存量补票走 `memory backfill`，证据强度**低于**实时写入（只证明
    "此刻库里有它"）⇒ 单独计数，不混进 `written`。
23. **失败不许只写在内存里**：层归因整段包在 try/except 中，失败只进内存
    报告 ⇒ 账本上看不见 ⇒ 下一次仍不知道自己在盲改。现在记
    `attribution.unavailable`（带异常类型），控制台与监督器都可读。
    两者的分界是：**套件为空 = 无从判别（拦）**；
    **套件非空而基线全 0 = 确实没有可回归的东西（照跑，只标注判别力为零）**。

24. **"没提交"必须说清是哪一种**：被闸拦下（失败，值得重试）、发展集到顶、
    停滞（有候选但没人赢得过基线）、无失败证据 —— 四者原先合并成一句
    `no_candidate_passed`。实测 10 轮压力跑里 r2–r10 是同一轮重复 9 次，
    看起来像"努力过没成功"，实际是"没空间了"。现在后三者打 `idle`，
    **连续 2 轮**即停（记 `evolution.stopped`，带 `rounds_requested`）。
    ⛔ 根因是弱点挖到了**上一次运行**的失败（`harness_id` 由内容决定 ⇒
    两次运行的 seed harness 同 id），与第 21 条同形态 ⇒ 弱点改用**本轮
    base 评估的判定**当证据，串味在结构上不再可能。
25. **已知死路不许反复探测**：某候选实测 15 次探测 / 15 次 overfit / 0 次
    通过，仍被一遍遍提议。现在同一 `(候选, 环境对)` **连续**被拦 ≥3 次即
    冷却（连续而非累计，否则把"后来成了"的候选永久封死）；每 5 轮留一次
    试探出口。冷却依赖的 `env_pair` 原先根本没记账（15 条全是 None）。
26. **跨语言契约要在真实数据上对拍，不能只在合成用例上对拍**：监督器把一条
    完好的账本判成"被篡改 @788"，而 Python 侧说链完整。根因是
    `ts*1000` 恰好半整数时 Python 银行家舍入（…736）与 JS half-up（…737）
    不同 —— 1028 条命中 1 条，而 selfcheck 的 ts 全是整数，永远撞不到。
    修法：TS 侧 `roundHalfEven` 对齐 Python（不改写入端 ⇒ 历史 hash 不失效）。
27. **闸的判别力必须由闸自己检查（有属性 ≠ 进了判据）**：`HeldOutSuite.spread`
    早就存在、docstring 写了危害、CLI 也打 ⚠️，但 `probe()` 的判据里没读过它
    —— 实测同一挑食候选，held-out 采到 hard 层 ⇒ `partial`（拦），少采一层
    ⇒ `generalize`（**放行**），且放行输出照样带 `by_difficulty`，与真放行
    完全同形。⛔ 加闸前先做交叉表：`--max-tasks` ≥10 时 4 个环境全有跨度
    ⇒ 新闸命中 0 次，默认配置能跑通是**巧合**不是保证 ⇒ 所以修法必须是
    "补采样出口 + 兜底"两段，只加闸就会变成"永远不提交"。
    ⛔ 三态不能合并：`False`（只有一层，有证据的判别力不足，拦）/
    `True`（有跨度）/`None`（没打标签 = 没测过，**不拦** —— 不可判别 ≠ 有罪）。
    ⛔ 兜底只降级"放行"，**不许**盖掉 `overfit` 这类有硬证据的拦截。
28. **沙箱必须是实测过的隔离，不是"用了 subprocess 就叫沙箱"**：实测原实现
    7 项里 5 项没拦住 —— 宿主 **181 个环境变量全被继承**（含 `PYAUTOL_VAULT_KEY`、
    `TAVILY_API_KEY` 等真密钥）、能读 `/etc/hosts`、能写 `/tmp`、能 fork、
    20 MB 输出全量进内存。这里执行的是**不可信代码**。⛔ env 用**白名单**不用
    黑名单（黑名单拦不住没见过的名字）。⛔ **声明了意图 ≠ 生效了**：
    `RLIMIT_AS`/`DATA`/`RSS` 在本机全部 `ValueError` 却被 except 吞掉，
    结果里却写着"1 GB" ⇒ 必须把 `rlimits`（意图）与 `rlimits_applied`（实测）
    分开显示。    ⛔ OS 层（macOS `sandbox-exec`）**探测式**接入：实测 deny-default
    一律 `Operation not permitted` ⇒ 用不了就降级到 `process`，但
    `fs_isolated=false` 必须落进每个 Verdict 与控制台。⛔ **审计探针自己不许
    成为 DoS**（第一版把机器内存吃光，load 打到 9.3）。
28. **只读 ≠ 无隐私：对外暴露面必须默认关闭，且不得用前缀判断**。
    `/api/status` 上的 `/api/status_extra` 会误命中 ⇒ 端点按**路径边界**
    匹配；静态文件 `str(f).startswith(str(base))` 会把 `/app/console_bak/x`
    当成 console 子路径 ⇒ 按**路径分量**判断；硬编码
    `Access-Control-Allow-Origin: *` 让任意网页的 JS 能读本机账本（含 harness
    状态与记忆正文）⇒ CORS 默认不发、开了也回显 origin 而不回 `*`；
    `/api/ledger/raw` 无上限 ⇒ append-only 账本的内存峰值随历史线性增长。
    ⛔ **全绿的断言不等于有判别力**：把新测试对着旧代码跑一遍，F1/F2/F3
    两边都绿（旧版两个端点的键集合本就相同、`Event` 也不是 slots）⇒
    它们是护栏不是战果；真正能证伪的是"给序列化函数打标记看两端是否同时
    带上"这类反证。
    ⛔ **"无上限读取"有第二个人口 —— `limit` 参数**：修完 `/api/ledger/raw`
    不算完，`/api/status?limit=N` 与 `/api/events?limit=N` 的 `N` 此前
    **完全没有校验**。最阴的是**负数**：SQLite 里 `LIMIT -1` == **无限制**
    （实测 `runs(limit=-1)` 返回全表 810 行）⇒ `limit=-1` 不是"取 0 条"，
    是"全部吐出来"；而旧实现把它静默变成空列表，于是同一份响应里
    `events=[]` 而 `runs` 是全表 —— 两个列表语义相反。⇒ 明确 400，并且
    **数据层每个 limit 入口也要夹一道**（HTTP 闸能被绕过，`LIMIT -1` 不会）。
29. **只读请求不得把同一事实源读多遍；判据要用结构性计数而不是墙钟**。
    `/api/status` 曾把账本全量解析 **4.69 遍**（`_hydrate` / `events` /
    `stats` / `verify_chain` 各一遍）—— 更糟的是这四遍是**四个不同时刻的
    快照** ⇒ `count` / `chain_ok` / `consistency` 可能互相矛盾而不自知。
    append-only ⇒ 最新事件必在末尾，冷启动**只读尾部**（外加"全是坏行就退
    全扫"的保底）。⛔ 本机 load 常年在 10 以上 ⇒ 单次 wall time 会被噪声
    淹没 10 倍（同一函数实测 0.37 / 2.57 / 1.62 / 0.70s），必须换成
    "数 `json.loads` 次数"这类**与负载无关**的计数来决策。
30. **观测不得改变被观测对象的成本结构：读数只能来自一次遍历，且不
    许把整份事实源放进内存**。
    一次 `/api/status` 要同时给出统计 / 链校验 / 一致性 / 记忆对账 /
    尾部窗口五份读数 —— 它们**全都只是遍历一遍**，那就只准遍历一遍，
    且遍历时不许持有整份账本。
    ⛔ **只修一半等于没修**：账本侧流式化后峰值 8.27 → 0.65 MB，但生产
    （带投影库）实测仍有 **7.72 MB**，其中 **5.83 MB（76%）来自
    `runs()` 把每行的 payload 全量 `json.loads`** —— 而一致性判据只比
    `reward/passed/harness_id` 三个字段。改成 `run_digests()` 只取三列
    ⇒ 同口径（4000 条账本 + 1334 runs）**14.24 MB → 2.70 MB（5.3×）**。
    ⛔ **反证项会随实现翻转**：上一轮的反证注入在 `Ledger.stats`（"忽略
    传入的 events"），流式化后 `_collect` 根本不调 `stats()` ⇒ 注入点变
    成死点、H2 恒红却查不出任何问题。反证必须打在**当前咽喉**上。
    ⛔ **哪些断言是战果、哪些是护栏要明说**：把 `_collect` 退回物化实现
    后，29 项里只有 D 组（内存峰值）三条转红，A/B/C/E/F/G 全绿 ⇒ 等价性
    断言是护栏（防改坏），不是战果（证明改好了）。
    ⛔ **流式化要覆盖所有端点，且"测组件 ≠ 测端点"**：`/api/status` 改完
    后 `/api/events` 仍走 `led.replay()` 物化全量（为取尾部 200 条而解析
    1533 条**两遍** ⇒ 峰值 6.79 MB）。给 `/api/events` 补的 H1–H4 全是组件
    级断言 —— 把端点代码退回物化后 **34/34 依然全绿**，因为没人真的走到
    那条代码。⇒ 必须打真 HTTP + 计数"物化入口被调用几次"（H5），那才是
    "端点走的是哪条路"的可证伪形式。改完：6.79 → 1.19 MB（5.7×）。
31. **CLI 也是读数入口，热路径也要数遍数；判据语义不许"顺手改"**。
    ⛔ **同一个洞的第三个人口**：§16/§17/§18 全在 HTTP 侧排查，CLI 与热
    路径从没人去数过。`cmd_status` 一次问账本 **3.01 遍**（`stats()` /
    `consistency_report(led.events())` / `memory_report(led.events())`）
    ⇒ 三条判据来自三个**不同时刻**的快照，与 §16 同形。改：三个聚合器
    共享一次 `iter_events()`（`memory_report` 新增 `ledger_agg=` 流式入口，
    与 `ledger_events=` 共用同一个聚合器 ⇒ 判据仍只有一份）。
    ⛔ **战果是正确性不是内存，别拿小倍数冒充大倍数**：同口径下遍数
    3.01 → **1.00**，但峰值只降 1.4×（7.93 → 5.67 MB）、**常驻完全不变**
    （0.77 MB）—— tracemalloc 按行号定位显示峰值主体是 sqlite 连接与
    import，不是账本。⇒ 报 Δ 时要把"主指标/次要指标"分开说。
    ⛔ **热路径**：`_deadend_map` 在 `run_round` 里**每轮** `reversed(
    events())` 物化整份账本，为算 **7 个** key 花 **6.49 MB** ⇒ 正序流式
    **0.06 MB（108×）**。
    ⛔⛔ **改判据 ≠ 改语义（本轮最值钱）**：我第一版按"连续"语义重写，
    随机对拍 **26/40 不一致** ⇒ 查出旧实现其实是**二元值**（曾否 generalize
    ⇒ 0 或全部），与它自己的 docstring 不符 ⇒ **成功过又退化的候选永远
    不会进冷却**。这是判据 bug，本次**只换实现、不动语义**：用 `git show`
    出的旧代码当 oracle 对拍 40/40 同值（⛔ oracle 不许"顺手美化"——美化了
    它就不再证明同值），并加断言把当前语义钉死，注释写明"要修必须先做
    「成败 × 是否命中冷却」交叉表"。生产 7 个 key 新旧同值 ⇒ 当前误伤面 0。
    ⛔ **一条断言只对一种事故敏感**：注入三处事故版后 I2/I4/J3/J4/K2/K3
    转红而 **I1 仍绿** —— 那版事故没让解析遍数上升 ⇒ 必须给 I1 造它自己
    对应的那个事故（"各读一遍"）才能证明它有判别力。

    ⛔⛔ **已修（第 17 轮）**：那条"成功过 ⇒ 永不冷却"的二元判据，按上面
    那条纪律做完交叉表后修成了**连续**语义。修法是换**充分统计量**
    （`total`+`ever_gen` ⇒ `streak`），不是补条件分支 —— `streak` 正序扫
    一遍即可维护，顺带让增量路径与全量路径严格等价。
    依据是实测交叉表：生产 39 条 `gen.probe` / 7 个 key 中 **0 个**处在
    「曾成功 + 末尾连续被拦」形态 ⇒ 新旧逐键同值、**冷却决策翻转 0**；
    真正保证不永久封死的是 `deadend_probation_every` 出口，不是这份小样本。
    ⛔⛔ **oracle 不能照抄被测对象的实现结构**：我照抄旧实现的"遇 G 清零"
    写 oracle ⇒ oracle 自己也是二元的 ⇒ 对拍 24/40 假红。倒序回看的
    正确写法是**遇 G 停止、保留已数到的值**。照抄结构会把 bug 一起抄进
    基准，两边一起错，对拍还照样"有结果"。
    ⛔ **边界值反转的另一例**：`events()[-0:]` 在 Python 里返回**全部**
    （`-0 == 0`）⇒ `tail(0)` 写成旧形式会"取 0 条"变成"取全部"，与
    `LIMIT -1` 同形态。`Ledger.tail()` 改 `deque(maxlen=n)` 并由 K3 守着。
32. **判据不得有隐性上限：宁可慢，也不能悄悄少看**。
    `run_digests()` / `run_ids()` 原本默认 `limit=100000`，注释还写着"不传
    limit 即可全量" —— **注释与实现矛盾**（比没注释更危险，它会让人以为
    判据是全量的）。而一致性判据正是用**默认**调用的 ⇒ 表超过 10 万行后
    溢出部分不进比对，**两个方向同时失真**：不进 `run_ids` ⇒ 被算成
    "账本有、投影没有" ⇒ `missing` **假红**；不进 `run_digests` ⇒ 那些行
    根本不做字段比对 ⇒ `drift` **假绿**（L3/L4 两条反证分别钉死）。
    改：默认 `None` = 真全量，判据侧不自带上限。
    ⛔ **断言"调用时传了什么"是恒真断言**：我第一版给 `run_digests` 装
    spy 断言"判据调用时不传 limit"，注入"默认改回 100000"的事故版后
    **L 组 5 条全绿** —— 调用方本来就不传，spy 永远记到 None。
    ⇒ 想知道"默认有没有上限"，就必须去看**签名默认值本身**
    （`inspect.signature(...).parameters["limit"].default is None`），
    事故版下立刻转红。
33. **增量缓存必须能证明"前面没变"，不能靠"相信文件只会追加"**。
    `_deadend_map` 每轮全扫账本 ⇒ O(轮 × 账本)。改成记住文件偏移 + 链头，
    只解析新增部分；三条失效检查（偏移只停行边界 / 新增首条 `prev_hash`
    接得上 / 无新行但文件被写过 ⇒ 可疑）任一不成立就回退全量。
    ⛔⛔ **踩到的坑**：文本模式下 `for line in f` 里调 `f.tell()` 直接抛
    `OSError: telling position disabled by next() call`；第一版用
    `except: pass` 兜住 ⇒ 偏移永远是 0 ⇒ 每次都从头读，而 `stats` 里
    `full=6 / incremental=0` 一眼看穿。**吞掉失败 = 把降级伪装成成功**。
    ⛔ **失效必须可观测**（`_deadend_stats.invalidated`）：不记的话，
    "真增量"和"每轮全扫"在外部完全等价（假仪表）。
34. **rlimit 设不上就是设不上，不许靠记账假装生效**。
    实测 macOS 上 `RLIMIT_AS` / `RLIMIT_DATA` / `RLIMIT_RSS` **三条全抛**
    `ValueError: current limit exceeds maximum limit`。⇒ 改两条实测有效
    的路线：进程内看 `ru_maxrss` 自杀（⛔ 单位跨平台不同：macOS 字节 /
    Linux KB）+ 父进程 `ps` 看门狗（覆盖"守卫线程没机会跑"）。
    文件系统隔离补 audit hook 层（白名单 = 工作目录 + `sys.prefix`，
    ⛔ 少了 stdlib 冷 import 也会被拒），**探测式接入**（跑同一份 runner
    的 `--selftest`，不写第二份探测代码）。
    ⛔⛔ **拒绝事件必须与"代码有 bug"分开记账**（`sandbox.denied`）：
    混在一起，自演化会把"被沙箱拦下"当成 bug 去修一个不存在的 bug。
    ⛔ 字段也拆开：`os_isolated`（OS 层）≠ `fs_isolated`（能力，含 audit
    层）—— 合成的字段会把真生效的隔离判成谎报。
35. **断言的判别力必须靠注入事故版量，不许靠"我觉得它能抓到"**。
    本轮实测：M 组我以为 5 条是真判据，注入后只有 **M1/M2b/M6** 转红；
    M2 在"去掉链校验"下**值仍同值**（rebuild 前后 payload 一样），真正
    抓到"抱着旧缓存"的是 M2b；M4 被两条兜底路径救回，注入"offset 记在
    解析前"也照样绿 ⇒ 是护栏。E2 只查第一条时也不红（块边界没落到它身上）
    ⇒ 改成断言**每一条**。
    ⛔ 连带：**替身要透传 `*a, **k`**（J4 的 `lambda self:` 在新签名下
    TypeError —— 那是替身跟不上接口，不是被测代码错了）。
36. **改判据：拍板靠交叉表，对拍靠独立 oracle（不许照抄实现结构）**。
    `_deadend_map` 的二元语义（曾成功 ⇒ 永不冷却）第 14 轮故意不改、钉死
    在 J2 上；第 17 轮修成"连续"，拍板依据是**实测交叉表**而不是"看起来
    better"：生产 39 条 `gen.probe` / 7 个 key 里 **0 个**处在「曾成功 +
    末尾连续被拦」形态 ⇒ 新旧逐键同值、**冷却决策翻转 0**；阈值 3 的历史
    误伤率 0/12。⛔ 反面也要写：样本小 ⇒ 只证明**当前零回归**，不证明未来
    零影响；真正保证不永久封死的是 `deadend_probation_every` 出口。
    修法是换**充分统计量**（`total`+`ever_gen` ⇒ `streak`），不是补分支 ——
    `streak` 正序扫一遍即可维护，顺带让增量与全量严格等价。
    ⛔⛔ **oracle 只能照抄定义，不能照抄实现结构**：我照抄旧实现的控制流
    （倒序 + 遇 G 就 `out[key]=0`）当 oracle ⇒ oracle 自己也是二元的 ⇒
    对拍 **24/40 假红**。"连续"在倒序回看里的正确写法是**遇 G 停止但保留
    已数到的值**。照抄结构会把被测对象的 bug 一起抄进基准：两边一起错，
    对拍照样"有结果"。
    ⛔ 反证物（`_legacy_binary_deadend`）**可以**逐字照抄 —— 它守的是
    J2c「旧不冷却 / 新冷却」，用途是证明语义**变了**，不是证明同值。
37. **跨语言判据同源不能靠注释声称，必须逐条对拍**。
    监督器（`supervisor/`，TypeScript）的全部价值是**独立于 Python 实现**
    重算哈希链；而 Python `json.dumps` 与 JS `JSON.stringify` 的
    number→string 与键序规则**并不相同** ⇒ 实测 **4 类形态全部 drift**：
    指数补零（`1e-07` vs `1e-7`）、指数阈值（`1e-5`）、整数值大 float
    （`1e21` ⇒ 定点 22 位 vs `1e+21`）、非 BMP 键序（码位 vs UTF-16 码元）。
    ⛔ drift 方向一律是**监督器把完好的账本判成"payload 被篡改"** —— 假红，
    且真因是语言差异，排查时会一路查到"是不是有人改了账本"。
    生产账本 1533 条里四类**全部 0 命中** ⇒ **潜伏地雷，不是已爆的雷**
    （合成用例永远撞不到：合成 ts 都是整数、reward 都是"正常"量级）。
    修法：TS 侧手写序列化器（整数值走 `BigInt` 定点、非整数 `<1e-4` 走
    补零指数、键按**码位**排序）；Python 侧对 `|int| > 2^53` **抛错**
    （JS 精度限制，TS 侧救不回来 ⇒ 只能在写入侧 fail-closed）。
    ⛔ 硬约束：**生产账本 hash 不许变**（改完 1533 条仍 `chain_ok=true`）。
    ⛔ 验证必须含**随机对拍**（3014/3014 逐字一致）+ 真实账本整链 ——
    只有边界用例会被"我自己挑的值"骗过去。
38. **接入层：外部实现自称成功，在结构上必须变不成 reward**。
    通用接入层（`aether/interop.py`）让任意 agent/skill（函数 / 对象 /
    CLI / HTTP）挂上来被调用。三条硬约束：
    · **`InvocationResult` 故意没有 reward 字段**，只有 `checks` ——
      reward 只由 `Verdict` 产生。于是"外部自称 ok / self_reported"没有
      通路可走（不是被过滤掉，是**不存在**）。C4 钉这条。
    · **失败必须能分诊**：`unavailable`（未注册）/ `rejected`（输入不合规）
      / `failed`（实现抛错或契约未兑现）/ `timeout`。混成一类 ⇒ 调用方
      分不清"没调用成功"和"调用成功但没用"，那是假成功的温床。
    · **不可信实现不许 inproc**：inproc 适配器杀不掉一个跑飞的实现 ⇒
      `timeout_enforced` 只能是 `"none"`。声明了超时却做不到 = 假仪表。
      不可信实现走 CLI / HTTP（`timeout_enforced="forced"`，真能杀）。
    ⛔ 端点层面：`/api/invoke` **只接受已注册能力的引用**，请求体里出现
    `impl` / `argv` / `code` / `transport` 一律 400 —— 否则这个端点就是
    "远程执行任意命令"，能力清单沦为摆设（F5 钉这条）。
    ⛔ 接外部 Python 对象（`transport: python`）等同任意代码进本进程 ⇒
    清单里必须显式 `trusted: true`，默认 false（不是默认放行）。
39. **聚合型机制（巩固/归纳/压缩）：产物恒等于输入 ⇒ 被自己的去重闸吃掉**。
    睡眠期巩固 `consolidate()` 恒产出 0，表层看像"L4 内容没信息量"，真根因
    在**循环结构**：`for n in pool: summ([n])` 逐条调抽取式摘要，而抽取式
    摘要取的是首句 ⇒ 对单条 note 而言**摘要恒等于原文**（实测
    `摘要 == 原文` 为 True）⇒ 写回 L3 时内容指纹必然命中它自己 ⇒ 一律
    `deduped`。生产库 33 条 L4 ⇒ **0 条**；把摘要换成"够长且唯一"的文本
    ⇒ 立刻 **33 条**。⇒ 机制本身是通的，卡在「产物 == 输入」。
    修法是**换聚合形态**：一组同构 L4 → 一条跨条归纳（模板骨架 + 各槽位
    取值分布），产物文本必然不同于任何单条原文 ⇒ 不会自我去重；同样一组
    再巩固仍会 dedup —— 那是对的（没有新信息就不该产出新知识），**但必须有账**。
    ⛔⛔ 记账必须分开（made / deduped / skipped_*）：只报一个数字的话，
    "没新信息"与"机制坏了"在输出里长得一模一样 —— 这正是本 bug 藏了两轮、
    被误判成"内容问题"的原因。
    ⛔ 分组键 =（归一化 source，**槽位数**）：只按 source 分，会让新旧两代
    模板混成一组 ⇒ 整组不同构 ⇒ 历史脏数据把新机制一起拖死（实测
    `skipped_not_isomorphic=33`）。⛔ 槽位数相同但**文字骨架不同**也必须
    拒绝 —— 否则会拿第一条的骨架编造出一个两条都不成立的"模式"。
40. **触发信号必须实测，不能按语义想当然**。
    巩固"只在空闲时跑"是对的，但我把触发条件写成 `rep.idle` ⇒ 实测三轮
    **`idle_rounds=0`，一次都没触发** ⇒ 等于把刚修好的机制又关掉了。
    原因：round2/3 是 `no_candidate_passed` —— **有候选、全被闸拒**，这恰恰
    是最该沉淀教训的场景，而 `idle` 只在"压根没事可做"时才为真。
    ⇒ 正确语义是「这一轮没提交 ⇒ 有失败素材可反思」（`uncommitted_rounds`）。
    ⛔ 触发条件本身必须是**读数**（`trigger` / `idle_rounds` /
    `uncommitted_rounds` 都进输出），否则"没触发"和"触发了但产出 0"
    又是一对分不开的孪生故障。
41. **能力必须可**叠加**：单值路由会让两个通用维度互斥 ⇒ 闭环必然停滞**。
    加了第二维通用修法 `fix_literals` 之后闭环**仍然**停滞，只是原因从
    `saturated:stagnated` 变成 `no_candidate_passed`；实测它的
    `dev_by_difficulty = {hard: +1.0, easy: −1.0}` —— 修好了 hard，
    **却把 easy 打回 0**。根因不在修法，在 `L1.routing[repair]` 是**单值**：
    装一个新技能就把旧的顶掉 ⇒ 控制流与字面量两个维度互斥 ⇒ 加再多通用
    修法也叠不上。⇒ 路由值升级为**有序链**（`append` 到链尾，`parse_route`
    是唯一解释处）。取证：单技能各修一层（1.0/0.0 与 0.0/1.0），链两层
    都 1.0，**换序同分**，held-out 三个环境两层都不掉。
    ⛔⛔ 链的语义是**叠加**不是「依次尝试到通过」：后者要为每项各跑一次
    执行判据 ⇒ reward 变成"试出来的"，违反「reward 只来自一次执行」，
    且成本随链长线性增长（观测改变了被测成本）。叠加只在末尾跑一次判据。
    ⛔ 反证必须钉在"退化回单值"上（B4/C4/F3）：不钉的话，"链修好了"与
    "恰好这个技能就能修"根本分不开 —— 两者输出都是 1.0。
    ⛔ 归一化只在**读取侧**做（单元素仍存成 `str`）：一律转 list 会让既有
    harness_id、账本、断言一起漂 —— 那是把"兼容"和"整洁"搞反了。

42. **同一份数据只能有一个写入点和一个读取点**。
    路由曾有两个写入处：`apply_gene`（append）与 `interop.bind_capability`
    （`routing[kind] = key`，覆盖）⇒ 同一个 harness "能不能叠加"取决于
    技能是谁加的。修法不是"把那行也改成追加"，而是收敛成
    `genome.route_with(...)`，契约同时盯住两条路径（路由值逐字相同 +
    幂等 + 顺序无关）。
    ⛔ 更隐蔽的同源问题在**选点口径**：变异器用
    `isinstance(v,(int,float))` 选点（`bool` 是 `int` 子类 ⇒ `False` 被
    `+1` 成 `1`），修法收集器却排除 `bool` ⇒ 两边序列长度不同 ⇒
    按索引对齐时**整体错位** ⇒ 把没坏的常量改坏。这比"修不好"更糟。
    现在两边共用 `environment.numeric_literals(tree)`。
    ⛔ 入参必须是**已解析的树**不是源码字符串：内部重新 parse 会得到
    另一棵树的节点对象 ⇒ 赋值改不到调用方那棵树上 ⇒ 修法静默失效。

43. **结构对齐宁可不动，不可错半格**（fail-closed）。
    三个修法在 `len(候选节点) != len(基线节点)` 时一律原样返回，
    不再 `min(len)` 部分对齐 —— 错位一次污染一片，没有"部分修"这种折中。

44. **落点要兑现，不只是存在**（2026-10-14 兑现审计）。
    对 `docs/FRONTIER_2026.md` 每条"V6 落点"做**运行时取证 + 可达性计数**，
    而不是 grep 符号 —— grep 到 `def foo` 只证明写过，不证明被调用过。
    审计抓出：`runtime.Trajectory` / `masking_ratio` / `assign_credit`
    从未被生产链路 import ⇒ masking 在生产上是**空账**（旁证：
    `attribution.py` 自己就写着"evolve 里 assign_credit 被调用 0 次"）。
    已修：`HarnessAgent.run()` 产出真实轨迹账并挂到 `AgentResult`。
    ⛔ 判据脚本自身也要有反证组：注入事故版必须让原判据翻转，
       否则"全绿"只是断言恒真（判据没有判别力）。

45. **边界清单必须逐条实测，不能凭记忆挑条目来修**（2026-10-14 · §29）。
    "已知边界"清单会朝**两个**方向失效，且两个方向都让人白干：
    ① 边界已被修掉而文档没改 ⇒ 照清单重修一遍已修好的；
    ② 真缺口不在清单里 ⇒ 一直没人管。
    实测结果：§14 写的"文件系统未隔离 / 内存无限制"**均已不成立**
    （audit 层 / mem_guard 早就生效），而清单里**没写**的 `ctypes`
    才是真缺口 —— 三种加载方式全部成功，原生 syscall 通道敞开着。
    ⇒ 常驻 `scripts/probe_boundary_audit.py` 逐条问"今天还成立吗"。
    ⛔ **要断言"拦不住"，先证明它"能跑通"**：关掉 deny 后同一段代码
       必须成功（对照组）。少了这条，"没跑成"可能只是代码本身没编译
       —— 本轮审计自己先踩了一次（攻击代码缩进错 ⇒ 看着像被拦住了）。

46. **计数与 evidence 必须分开存**（改写扫描器时 5 处全栽在这）。
    把"detail 里的总数"和"展示用的 evidence"合成一个有界数组 ⇒
    总数被窗口截断（真实账本 37 组 ⇒ 显示 5 组）。那不是省内存，
    是**改了读数**。一律：`xxxCount++`（真计数）+ 有界 evidence 窗口。
    ⛔ 改写判据后的验收方式是**与旧版对拍**：从 git 取旧实现，
    合成场景 + 真实账本（2271 条）逐条 diff，不等价就要说清是哪一处、
    为什么是刻意的。

47. **消融必须留占位步**（step 级反事实重放的隐形陷阱）。
    leave-one-out 靠 `(layer, action, occ)` 定位"去掉了哪一步"。
    消融后少一步 ⇒ 后续 occ 整体前移 ⇒ 第二次消融就对不上号 ⇒
    归因**静默错位**。跳过时照样 append 一条 `ok=False` 的占位步。
    ⛔ 判据/结构步（L5 验证、L1/L2）**不参与**消融：去掉判据 reward
       就没有定义，对它们返回 baseline（贡献 0）是**定义**不是"测出来
       它没用"。

48. **拦不住的条目不许留在名单里**（2026-10-14 · §30.2）。
    `resource` 一度写进原生扩展模块黑名单，实测 `import resource`
    **仍然成功**（runner 自用在先 ⇒ 已在 `sys.modules` ⇒ CPython 不再发
    `import` 事件）⇒ 名单看着有防线，实际没有 = **假仪表**。
    处置两条：① 从名单移除；② 改拦**动作** `resource.setrlimit`
    （拦动作比拦模块更准，且 `getrlimit` 仍能读 ⇒ 零误伤）。
    ⛔ 拦模块与拦动作的选择标准：**能拦住哪个就记哪个**，不是哪个好看。
    ⛔ 连带记账要直白：`import subprocess` 会先撞 `import:signal`，
       若只记 signal 会让观测侧读成"想装信号处理器"（实际是"想 fork"）
       ⇒ 归因错位让排障方向全反 ⇒ `subprocess` 也单列进名单。

49. **每加一道闸，所有对照组都要重审一遍**（2026-10-14 · §30.5）。
    沙箱从一道闸（事件级）变两道（事件级 + 模块级）之后，4 个对照组
    **集体恒红** —— 它们只清 `_AUDIT_DENY_EVENTS`，没清
    `_AUDIT_DENY_MODULES` ⇒ `import ctypes` 仍被拦 ⇒ "关掉 deny"根本
    没关干净。红在对照组自己身上最误导：看着像"防线失效"，
    实际是"对照组没关干净"。⇒ 契约 A3/F1/G5 与探针 X4 全部改为两道都关。
    ⛔ **加闸不是只改判据，是把所有"关掉闸"的地方同步更新**。

50. **声明与实际的落差必须被记账**（2026-10-14 · §30.4）。
    UCI 调用记账里 `seatbelt_active` 原先**硬编码 `False`**。问题不在
    这个值当前对不对（本环境确实没有），而在**将来真套上了也永远报
    False** —— 与 `rlimits_applied` 同一个坑（假仪表）。
    改为适配器**自己探测**并写回值 + 原因（不许空串冒充"已确认没有"）。
    ⛔⛔ 新增 `declared_but_unenforced`：spec 声明 `sandbox="seatbelt"`
       而实际没套上，此前**没有任何读数**暴露 ⇒ 调用方以为声明生效了。
       这是"声明了但没兑现"，与第 44 条同一条纪律。
       （H6 守着它非恒真：声明 `process` ⇒ 必须 False。）

51. **「调得通」不等于「读数可信」**（2026-10-14 · §23.1）。
    UCI 端到端实测（skill / tool / agent × CLI / HTTP 两个入口全通）之后，
    仍抓到三处失真，共同点是**接口都正常，错的是读数**：
    ① 超时只有形态读数（`timeout_enforced`）没有本次结果读数 ⇒ 声明 0.5s
    的 inproc 技能实跑 1.50s 而 `status` 仍为 ok ⇒ 补 `timeout_declared_s`
    + `timeout_declared_but_unenforced`（判据排除 `status=="timeout"`，
    被中断正是兑现的样子）；
    ② JSON 清单写 `checker` 会被**静默忽略**（判据是代码、不可序列化）⇒
    改为注册时显式 rejected 并给两条出路；
    ③ `/api/capabilities?kind=X` 的 `n` 是注册表总数而非过滤后条数 ⇒
    `n` 跟随过滤、总数另给 `n_total`。
    ⛔ 判据类改动必须配**"放宽参数"对照组**：否则 `status=timeout` 可能只是
    "能力根本没跑起来"（F1b 钉住）。

52. **两个入口必须同源装载；热装载默认关闭**（2026-10-14 · §23.2）。
    CLI 与 HTTP 此前**各写一份**装载接线（`Registry→load_manifest→Gateway`）。
    底层判据同源，但入口接线两份 ⇒ "CLI 看得到被拒的能力、HTTP 一声不响"
    的幽灵差异 ⇒ 抽 `interop.mount_capabilities` 作为唯一接线，三处
    （CLI / HTTP 启动 / HTTP 热装载）都调它，契约用 fingerprint 对拍钉住。
    新增 `POST /api/capabilities/reload`，三道闸：**默认关闭**（须
    `--caps-hot`；热装载 = 运行时改变本进程能力集，比 invoke 更靠近信任
    边界）、**只接受清单路径**（不接受内联能力描述，否则 = 远程注入实现）、
    **装载 0 条不替换**（换空 = 能力凭空消失，比装载失败更难查）。
    ⛔ 有 skip 回 207、装载 0 条回 409 —— 只回 200 会让只看 HTTP 码的人
    漏掉 skipped（与第 51 条同源）；409 没替换 ⇒ **不计数**。
    ⛔ 热装载存在时**磁盘清单 ≠ 进程清单** ⇒ 必须暴露 `source` /
    `hot_reload` / `reload_count`，否则靠猜。

53. **进化循环必须能止损；摄入必须查往返**（2026-10-14 · §23.3 / §23.4）。
    ① 全局预算 `RunBudget`（rounds / seconds / propose_calls / eval_runs），
    任一耗尽即停并记账；**默认不限**（改默认口径会让旧基线不可比），
    生产接真 LLM 必须显式设，`budget.limited` 是"有没有止损"的读数。
    ⛔ 计量挂在**唯一咽喉**（`evaluate_dev` / `proposer.propose`），逐个
    调用点各记一次 ⇒ 迟早漏一处 ⇒ 止损形同虚设。⛔ 提议预算**在调用
    之前**查（真 LLM 时调用完再查钱已经花了）。⛔ 预算停止与"无事可做"
    是两个原因，混在一起会把"钱花完"记成"没得做"。
    ② 知识摄入 `aether/learner.py`：**不自己实现判据/去重/嵌入**，全复用
    `MemoryOS` 的闸（V5 事故正是 learner 自搞一套 ⇒ 39x 重复还报成功）；
    `channel` 固定 learner 不可改（否则写入权就成了调用方自己说了算）。
    ⛔⛔ **写入侧放行 ≠ 加载侧放行**：实测摄入 2 条短知识，进程内
    `written=2 / retrievable=True`，而 `save → load` 往返后 **2 条全被
    `rejected_unverified`（过短）拒载** ⇒ 知识根本没留下 ⇒ 报告加
    `n_below_min_content`、CLI 加 `persist_probe`（存盘后重新 load 数还在
    几条）、退出码把"丢了"算失败。
    ⛔ 取证探针必须用**完整内容**：拿截断的 preview 去比对库里的
    content ⇒ 恒不相等 ⇒ 取证永远 False（假故障）。

54. **并发先取证；UI 不做假按钮**（2026-10-14 · §23.5 / §23.6）。
    ① 并发评估**先取证再动手**（常驻 `scripts/probe_parallel_feasibility.py`）：
    单次 runner ~99ms（真子进程）、4 workers 加速 1.74–2.05x、结果逐条一致、
    账本并发 append 链仍完整。⇒ `parallel_workers` **默认 0=串行**（改默认
    口径会让历史账本不可比；且逼近 timeout 的任务在并行下可能被挤成
    timeout ⇒ 结果会变）。
    ⛔⛔ 并行**只包住 runner 计算**，run_id 分配 / `_runs` / `store` /
    `ledger.append` 一律串行：`_run_seq += 1` 非原子；事件顺序漂移 ⇒ 账本
    不可复现。⛔ 结果按输入序归位。⛔ 读数 `parallel.batches/runs` 记本轮
    增量且由 `run_round` 薄包装填写 —— 写在 `_run_round` 末尾会让 6 处提前
    return 的轮次读到 `None`（读数必须在**所有**返回路径上有值）。
    ⛔ 契约要断言**真并发**（探针测最大并发度>1）：只断言"走了并行分支"不够。
    ② 桌面控制台（§23.6）由 serve **同源托管**，`aether ui` 一键开 Chrome
    `--app` 窗口。⛔ 显式绕代理（HTTP_PROXY 会把 127.0.0.1 也代理掉 ⇒ 白屏）。
    ⛔ **没有端点的动作不做按钮**（进化/摄入只给 CLI 命令）；热装载未开时
    按钮禁用并写明会 403。⛔ 调用结果原样展示超时落差读数（只显示成功/失败
    会把它藏起来）。⛔ 端口被占**顺延**不复用（否则连到别人的服务上）。

---

## 5-bis. 第 55 条起：r33 收口（2026-10-14）

这一轮的形状与前几轮不同：工作区里躺着 **7 个核心文件、+1572/−369 行**的
修改，测试是红的，而**没有任何测试、账本或文档记录它**。收口它比继续找新
缺口更值钱 —— 因为"改到一半的代码 + 红的测试"是最危险的状态：它看起来像
新功能，实际是**未验证的破坏**。

### 55. **改到一半的改动必须按"结论"收口，而不是按"意图"**

14 组编号改动里，有 3 组是**方向错的**，而它们的注释都写得很自信：

- **舍入（ledger）**：注释说"Python `round()` 是银行家舍入，JS `Math.round`
  是 half-up，两端 hash 不同"，于是把 Python 改成 `floor(x+0.5)`。
  **前提是错的**：本仓库对拍的 TS 实现是 `roundHalfEven`（取偶），
  `supervisor/src/selfcheck.ts` 里就有 `...736.5 ⇒ ...736` 的断言。
  ⇒ 改动**制造**了它声称要消除的漂移（2026-10-13 已实测修好过一次）。
  撤回到 `round()`，并把这条契约钉进 Python 侧（`contract_ledger_test` I 组），
  这样"只在 Python 侧跑测试"也能发现它 —— 原来唯一的守护在 TS 侧。
  ⛔ 教训：**改跨语言契约前必须读对端实现**，不能按语言常识推断
  （JS `Math.round` 确实 half-up，但我们比对的不是它）。
- **`Capsule(genes=())` 不得为空**：新加的构造校验，理由是"胶囊不该没有基因"。
  但空 genes 是**良定义的生产哨兵** —— `TemplateProposer.propose` 在
  "无可用变异"时就返回它，而 `evolution._run_round` 对 `propose` 的调用
  **没有 try/except** ⇒ 技能全部接通时进化循环当场炸。
  ⇒ 撤回该校验，并补 C7 组把哨兵语义（恒等应用 / 零爆炸半径 / 两条可达
  路径）钉住。⛔ 构造期校验只能守**真的从不成立**的不变量。
- **`replay_fn` 3 元签名**：调用侧（`runtime.assign_credit`）改成
  `(task_id, harness_id, steps)`，生产者（`agent.replay_fn` 的闭包）没跟上
  ⇒ 每一步都 TypeError ⇒ 整份归因降级 `available=False`。改的是**代码**
  （生产者）而不是测试；同时把 `harness_id` 真正消费掉（与闭包捕获的 id
  不一致即拒绝：那是"换 harness 重考"，不是归因）。
  ⛔ 残留的同形态漂移（2 元 lambda）会让断言变成**空真**（`per_step=[]`
  时 `not any(...)` 恒真）—— 已一并修掉。

### 56. **"修了"不等于"生效"：假校验比缺校验更坏**

`verifier` 里三处校验**写了但永远不会触发**：

- `_coerce_pass(name, bool(p))` —— 调用点先把 `p` 转成 `bool`，
  `isinstance(p, bool)` 因此恒真 ⇒ 类型闸是死的。实测
  `all_of("n", [("c","false","ev")])` 不抛错且 `passed=True`，
  与它自己的 docstring 正好相反；
- `check_verdict` 对 `checks[*].passed` 严格、对**顶层 `passed`** 仍走
  `bool()` ⇒ 账本里一条 `{"passed": "false"}` 被读成 `reward=1.0`（双标）；
- `Verdict.__post_init__` 的 `evidence=None` 归一化分支写的是普通赋值，
  而 `Verdict` 是 `frozen=True` ⇒ 实测直接 `FrozenInstanceError`
  （同一个函数里其他字段都用了 `object.__setattr__`，只有这一行漏了）；
- `all_of/any_of` 不传 `caliber` 时指纹从 `env_fingerprint([names])` 退化成
  **空串** ⇒ 口径闸静默失效（而唯一生产调用点恰好不传）。

⇒ 四处全部补齐，并加 G 组：**每条校验都必须有一条"不抛就是死的"的反证**，
外加"合法输入照样通过"（闸不是恒红）。⛔ 缺代码会被发现，假校验不会 ——
它让"非 bool 的 passed 被静默翻成通过"这件事继续存在，而读数看起来很干净。

### 57. **并发正确性不做微优化交换**（实测数据说话）

`Ledger.append()` 里加过一个"文件没变就跳过重读尾巴"的快路径
（`(size, mtime_ns)` 缓存）。实测：重载下 24 轮 × 4 进程并发 **1 轮分叉**
（现场：两个进程都在 `seq=6` 写出指向同一个 `seq=5` 的 `prev_hash`，
链从那里断开），而它省下 **0.068 ms/条**（0.153 → 0.085 ms，2000 条账本）。
⇒ **撤掉快路径**，锁内无条件重读尾巴（仍是 O(尾巴) 而非 O(n)）。

⛔ 中间还试过"长度 + 本进程已写字节数"这个更严的判据：它**仍然分叉**
（同样的概率）。这排除了"时间戳粒度"这一种解释，说明问题在
"用一个可失真的快照去代替锁内的真实读"这个**形态**本身。
⛔ 契约侧同时补了三件事：并发组从 1 轮加到 4 轮（单轮绿证明不了并发）、
检查子进程退出码（原版不看 rc：子进程崩了会伪装成"链断了"）、
J 组用**反证**钉住"别的写者写过之后本次 `prev_hash` 必须指向它"
（对照物必须用对方 `append` 返回的 Event，回头再读会读到我们自己写的那条
⇒ 断言空真）。

### 58. **测试助手也要跟着契约走**（否则红的是判据、坏的是助手）

`contract_difficulty` 一次性红了 **13 项**，现场看起来像"泛化闸坏了"：
`by_difficulty` 全空、候选分恒为 0。真因是测试助手
`_ok(tid)` 把**整数**当 `Check.name` 传，而本轮新增的"name 必须是非空
字符串"校验让每个 verdict 在构造处抛 `ValueError` ⇒ 被 `evaluate` 记成
error verdict（reward=0）⇒ **候选分永远是 0**，而异常轨迹里只有一行
`error_verdict`，不显眼。
同形态还有：`MemNote` 冻结后测试里 `n.tags = ...` 抛
`FrozenInstanceError`；`prune` 的测试夹具漏了 CLI 有的 `attach_ledger`
⇒ 留痕前置条件挡住全部删除 ⇒ 真剪恒 0，**连带 A2/A5 变成空真**。
⇒ 助手与夹具一律改成与被测对象同形；`prune_dryrun` 也补上
`will_delete` / `blocked_by`，让"报的数 == 真剪会做的数"可被断言
（原版报 `n=2` 而真剪 0 条）。
⛔ 同族还抓到一处**静默归零**：`cli.py` 读 `prune_dryrun()["victims"]`
（当时根本不返回该键）⇒ `aging_events["pruned"]` **恒 0** ⇒ 老化读数对
"库在增殖"永久失明。

### 59. **节点不在 PATH 也不许静默变绿**

`contract_traceability` 的跨语言对拍直接 `node src/index.ts`，而本机
`node` **不在 PATH 上** ⇒ `FileNotFoundError` 把整份契约打死，
E2–E5（监督器误报、严重度统计）**一条都没跑**。⇒ 加 `_find_node()`：
PATH → 项目约定路径（`~/.workbuddy/binaries/node/versions/*/bin/node`，
与 `scripts/demo_evolve.py` 同源）→ 常见前缀；真找不到就**明确报红**
并说清原因。"跑不了"与"跑过了没问题"必须能分辨。

### 60. **运行的中间态必须可恢复 —— 中断的代价不是"浪费时间"**

`--rounds 20` 在第 17 轮崩了，重跑的后果比"再来一遍"严重：账本
append-only 且没有幂等键 ⇒ 前 16 轮事件被**再写一遍** ⇒ 账本里出现两个
"第 3 轮"；`_run_seq` 锚来自账本 seq ⇒ 前后两半的 run_id 不同 ⇒ 投影对账
时它们看着像两次独立实验，其实是**一次被劈成两半**。

⇒ `aether/checkpoint.py` + `evolve --checkpoint/--resume`。三条硬约束：
① **轮号接续**（否则账本自相矛盾）；② **换环境拒绝**（换尺子 / 换配置 /
账本回退，三类分开报 —— 合起来说"不一致"会让人去改 checkpoint，而正确
处置是"别恢复"）；③ **checkpoint 是派生量**：写失败不得中断进化，但必须
记账（`evolution.checkpoint_failed`），否则"我开了续跑"是假仪表。

### 61. **默认安全必须由启动期强制，不能靠隐式约定**

六个端点此前零鉴权，唯一保护是"默认绑 127.0.0.1"这条**隐式约定** ——
`--host` 一个开关就能拆掉它，且拆掉时没有任何提示。⇒ `serve --api-token`
（或 `V6_API_TOKEN`）：**监听非回环地址且无令牌 ⇒ 拒绝启动**（fail-closed）。
⛔ 比较用 `hmac.compare_digest`（`==` 会按字节提前退出 ⇒ 逐字节可还原令牌）；
⛔ 鉴权状态必须可读（`/api/status.auth`）—— 否则"服务上没上锁"事后无从查证。

### 62. **要保护的是不可重建的那个**

`rebuild` 能从账本重建 SQLite 投影 ⇒ 投影有退路；而唯一事实源
`ledger.jsonl` 自己**没有任何备份命令**。即：能重建的被保护了，不能重建的
没人管。⇒ `aether backup / restore`：自带 sha256 清单、**备份完立刻验副本
的链**（不验的话"拷成功"会被当成"备份可用"，半截拷贝要到恢复那一刻才暴露）、
恢复前先留当前状态（覆盖写不可逆）、校验不过一律拒绝。
⛔ `doctor` 把"没有备份"判为 **fail** 而不是 skipped —— 唯一事实源无退路
是坏消息，不是"没查"。

### 63. **"没查过" ≠ "查过没问题"**

诊断能力此前散在 `status` / `verify-chain` / `rebuild --check` 四个入口，
没有一条命令能回答"现在健康吗"；唯一的自检入口在 TS 侧，只跑 Python 的人
拿不到一次成型的结论。⇒ `aether doctor`：每项**三态**（ok / fail / skipped），
skipped 必须带原因与出路、**不计入通过**、且在汇总里被点名。
⛔ doctor **只读**，每项失败给 `action`（该跑哪条命令）但自己不动手 ——
体检恰恰是在数据可疑时跑的，自动修改 = 未告知就改数据。

### 64. **探活与体检是两个端点，不能拿重的那个顶替**

最轻的端点 `/api/status` 也要全量扫账本（4 个聚合器）⇒ 拿它当 liveness，
账本一大就把探活拖成超时 ⇒ 编排层会重启一个**其实是健康的**服务。
⇒ `/api/health`：只做 O(1) 的 stat（在不在 / 多大 / uptime / 有没有上锁），
**不返回事件列表**。契约里用"5 次探活 < 1 次 status"实测钉住它。

---

## 5-ter. 第 65–68 条：r35 收口（2026-10-14）

这一轮补的四项有一个共同点：它们**都不影响单次运行对不对**，只决定
"这套系统能不能被信任、被交接、被复盘"。

### 65. **判据/路径只能有一份；两处同形 = 两处都会漏**

`providers.TemplateProposer` 手搓 `Gene(target=f"L3.skills.{n}")`，而
`genome.gene_add_skill` 写了**同形的一份**。⇒ 收敛为 `genome._t_skill/
_t_route/_t_tools/_t_policy` 四个唯一构造点，提议器改为复用。
⛔⛔ 危险之处在于漏的那处**不报错**：`apply_gene` 对未知层抛错，但对
"已知层的错误子键"放行 ⇒ 产物落在没人看的地方。
⛔ `gene_route`(set) 与 `gene_route_append`(append) **不许互相替换**：路由是
链，set 覆盖 ⇒ 装一个新技能顶掉旧的 ⇒ 两个通用能力维度互斥 ⇒ dev 的 easy
从 +1.0 掉到 −1.0 ⇒ 候选永远过不了闸 ⇒ 闭环停滞。契约 D 组用"append 三条
都还在 / set 只剩最后一条"实测钉住。
⛔ 静态闸用 **AST 扫代码字符串**（跳过 docstring 与注释）—— 正则扫文本会把
注释里的说明当成实现（本项目已栽过："断言文案，不断言行为"）。
⛔ 验收用**旧版对拍**：从 `git archive` 取改动前的 aether，导出提议器产物逐字
diff（实测零变化）。

### 66. **诊断走 stderr 并可分级；结果走 stdout**

收口前 `aether/` 里 `import logging` **零次**，46 处诊断是 `print(...,
file=sys.stderr)`。⇒ `aether/logging_setup.py` + `--log-level` / `--log-json`。
⛔ **默认 INFO**：改造前这些诊断全部可见，默认 WARNING 会让它们凭空消失
⇒ 静默改了用户可见行为。
⛔ **库层不装 handler**（与 `checkpoint_path` 默认 None 同理）：装 handler 是
进程级副作用，不该由 import 触发；只由 cli/serve/ui 显式 `setup()`。
⛔ **`setup()` 幂等**：重复调用替换自己的 handler，不叠加（否则每条打两遍）。
⛔ **loggor 名显式传 `"aether.cli"`** 不用 `__name__` —— `python -m` 时
`__name__` 是 `"__main__"` ⇒ 三个进程的日志全叫 __main__（契约 C2 实测抓到）。
⛔ 判据：stdout 里**不能出现日志行**（带 ts+级别+`│`，或 JSON 的 `"level"`）。
注意 `status` 的人类可读摘要（"账本链：✅ 完整"）是**产物**不是污染 ——
第一版判据写成"stdout 必须是纯 JSON"⇒ 误红了既有设计。

### 67. **实验参数必须进账本，否则事后无法复现**

`evolve` 的命令行参数此前**只活在终端里**。账本能回答"改了什么"，却回答不了
"是用什么口径跑出来的" ⇒ 同一份代码跑出不同结果时，无从分辨是随机性还是参数
变了。⇒ 跑之前写 `evolution.run_config` 事件（含 seed/rounds/group/proposer/
dev_env/heldout/parallel/embedder/budget/checkpoint/resumed_from）。
⛔ `resumed_from` 记 `0` 而不是 `None`：None 分不清"不是续跑"和"忘了记"。
⛔ 契约断言记的是**实际传入值**（`--seed 7` 时不能记成默认的 0），否则记常量
也能让断言变绿。

### 68. **归档不重造判据；归档是数据不是代码**

`backup --archive` 打成单个 `.tar.gz`（便于传输），`restore --from x.tar.gz`
先解包再走**完全相同**的恢复流程。⇒ 不另写一份"归档校验"—— 打包格式对不对
与备份内容对不对是两件事，各一份判据就够（第 65 条同一条纪律）。
⛔ **防路径穿越**：归档里可能带 `../`，解压前逐条检查目标仍在 dest 之内。
⛔ manifest 补 `path` 字段：此前记了内容却没记位置 ⇒ 事后拿到 manifest 还要靠
人记得它拷到哪去了。

---

## 5-quater. 第 69–71 条：r36 收口（2026-10-14 · 统一参数与接口）

### 69. **入口参数只能有一份；三个入口各自声明 = 三个真相**

`cli` / `serve` / `ui` 三个入口共用一批参数（root / port / log-level / log-json /
caps / caps-hot / api-token / cors / console）。此前各写一遍，实测出四处漂移：
`--log-level` 的 choices 在 ui 里是**硬编码**的一份列表；`--port 8611` 三处各写
一遍；`--root` 三个入口各自 `Path(__file__).parent.parent`。⇒ 公共参数收进
`aether/entry.py`，三个入口只调 `add_root_arg / add_log_args / add_serve_args`。
⛔ 契约直接遍历三个 `build_parser()` 的 `_actions` 逐项比对（不是抓 `--help`
字符串 —— 那会把"改了 help 文案"误报成"参数不一致"）。

### 70. **透传清单不手写：以"接收方的 parser"为准动态导出**

⛔⛔ 收口前最坏的一条：`aether ui --log-level DEBUG` **静默无效** —— ui 起服务
的手写转发清单漏了 `--log-level / --log-json / --api-token`，命令行开关丢了却
一切正常。⇒ `entry.build_forward()` 遍历**接收方** parser 的选项导出清单：
以后给 serve 加参数，ui 要么自动跟着长出来，要么在这里**抛 ValueError**
（缺属性 ⇒ 抛错，绝不静默跳过 —— 静默跳过 = 开关失效却无人知晓）。
⛔ 三层包装（cli → ui → serve）每一层都只认**下一层**的参数：拿 serve 的 parser
去导出给 ui 的命令，会多出 ui 不认的 `--console` ⇒ rc=2（实测抓到过）。

### 71. **子 parser 的默认值会盖掉主 parser 已解析的值（argparse 陷阱）**

`argparse` 派发子命令时会把子 parser 的 namespace **整个拷回**主 namespace，
**包括它的默认值**。于是 `aether --log-level DEBUG ui` 里的 DEBUG 会被 ui 子
命令的默认值 INFO 悄悄盖掉；`aether --root /x ui` 同理。⇒ 子命令的参数一律用
`default=argparse.SUPPRESS`（没解析到的键不进 namespace）+ `normalize_log_args()`
兜底。契约 D13 用**事故版**（不用 SUPPRESS）证明这个坑真实存在 —— 反证不翻转，
就说明这条闸是恒真的空账。

### 72. **数据布局是声明式的，且只有一份**

`data/ledger.jsonl` 这组路径此前在 **4 处各自手拼**（cli._paths / doctor._paths /
serve 三处 / backup.BACKUP_TARGETS）。改布局要改四处，漏一处 ⇒ `status` 读的文件
与 `backup` 带走的文件**不是同一个**—— 备份报成功，恢复时才发现少东西。
⇒ `aether/paths.py`：`ROOT` / `paths()` / `data_dir()` / `flat_name()` /
`BACKUP_TARGETS` 唯一事实源，四处消费者全部引用它。
⛔ 静态闸只判**路径拼接**形态（`"data" / "ledger.jsonl"` 的 BinOp），不判所有字符串
常量 —— `"data"` 也是 HTTP 响应里的常见键名，按常量判会误伤；误伤一次就会有人
加白名单，白名单一开这条闸就废了。

### 73. **降级 / 失败读数必须带机器可读的 `reason`，不许只给泛泛的 message**

经桥调 REA 每次 `rc=1`、`code=cleanup_incomplete`，调用方只看得到
"Provider cleanup could not be fully confirmed"。真因埋在

```
details.diagnostics.primary_error.diagnostics.reason
  = "process table could not be inspected: spawn EPERM"
```

⇒ 为此花掉大量二分（env 净化 / stdin / cwd / `--format` / 管道 /
临时目录堆积 / 后台负载 **全部无差别复现**）才定位到：REA 收尾靠 `ps`
查进程表，而**沙箱拒 `ps`**。

⛔ 判据：任何 `degraded` / `error` / `timeout` 读数**都**必须带机器可读
reason；只有 message 的降级 = 让下一个人重做一遍二分。
   · reason 必须**下钻取** —— 顶层字段常常只是复述 message；
   · 契约钉一条「降级 ⇒ reason 非空」，否则这条读数会静默退回泛文案。
⛔ **超时不许混进 `degraded`**：一个是「跑完了但收尾没确认（结果可用）」，
   一个是「没跑完（结果没有）」，归因完全不同。

### 74. **一个布尔不许兼两职**

桥的 `ok` 只表示「**拿到结果了**」，但调用方极易读成「引擎都齐全」。
实测：`ok=true` 的同时 REA 自报 `healthy=false` / `environment_healthy=false`。

⇒ 拆成**两个独立读数**：`ok`（这步成没成）+ `rea_self_check.healthy`
（环境齐不齐）；且 `healthy` 为假时必须列出 `failing_checks`
（否则只知道坏了，不知道缺什么）。

⛔ 判据：一个布尔若可能被读成两种意思，就拆。同形态已栽三次 ——
   UI「面板写了 ≠ 渲染了」、桥「ok ≠ 引擎齐全」、闸「全 0 ≠ 失效」。

### 75. **外部工具的 remediation 文案只是建议，不许当诊断结论**

REA 报 `Decompiler executable may not be compatible with your system and may
need to be rebuilt`，看着像架构不对 ⇒ 顺着文案去折腾 `-arch` 是白费力气。
它实际是 Ghidra 原生二进制用 `FileManage::discoverGhidraRoot(argv[0])`
从**自己的可执行路径**上溯找 `Ghidra` 目录，而它被 `analyzeHeadless` 从
**项目临时目录**拉起 ⇒ 上溯必然失败。

⛔ 判据：`remediation` / 报错文案 = **给人类看的下一个动作**，不是根因。
   诊断必须来自**实测读数**（退出码 / stderr / reason 字段）。
   本例真正的修法：`SLEIGHHOME` 与 `GHIDRA_INSTALL_DIR` **设成同一个目录**。

### 76. **外部工具的隐式依赖要先取证：文档没写 ≠ 不存在**

REA 在关闭 provider 前会 exec 一次
`ps -axo pid=,ppid=,pgid=,uid=,stat=,command=`（见
`node_modules/rea-agents/dist/process/ProcessOwnershipObservation.js` 里的
`execFileOutput("ps", ["-axo", ...])`），用它扫进程表确认 worker 进程组已退出。
**这条依赖在任何文档里都没写**。它拿不到进程表时 fail-closed：把一次**分析成功**
的运行记成 `cleanup_incomplete`（rc=1）并丢弃结果 —— 看 `message` 是同一句泛泛的
话，看 `reason` 才知"读不到进程表"，再钻一层才是 `spawn EPERM`。

⇒ 接一个你控制不了的外部工具前，先去它的**产物**里 grep 它到底 exec 了什么，
   别信 README 的"Requirements"章节。
⇒ 同源：探测**必须**用与真实调用同形态的输入 —— 这里就是真的 exec 一次
   `ps -p 1`，而不是 `shutil.which("ps")`。`/bin/ps` 在本环境**存在**且权限位
   齐全，只是 exec 被沙箱拒（errno = EPERM，而 `pgrep` 可用）⇒ 只看
   `which` 会把"有文件"读成"能用"。

### 77. **兼容层要自报家门，且只在原生实现不可用时接管**

`scripts/shims/ps_shim.c` 用 libproc（`KERN_PROC_ALL` + `struct kinfo_proc`，
与 `ps` 同源）补上进程表。三条纪律：

⛔ **不编造字段**：某个进程读不到 ⇒ **整行跳过**，不填占位。宁可少一行，
   也不能让调用方拿"看起来齐但字段是编的"的表去判活。
⛔ **不追求与 ps 全等**：只实现消费者真正请求的 spec；不支持的参数组合
   一律 exit 64 + stderr。静默猜一个像样的输出 = 假仪表。
   STAT 只吐**首字符**：`+`/`s`/`X` 需要"控制终端前台进程组"信息，
   拿不到就不猜（且消费者的判活只看 `startsWith("Z")`，首字符足够）。
⛔ **只在原生不可用时接管**：系统 `ps` 能跑就让它跑 —— 那才是权威实现，
   无条件接管是自找麻烦。

⇒ 读数记账：`process_table_source ∈ {system:ps, shim:libproc, unavailable}`。
   调用方必须能看出这次的进程表**是谁给的**（与第 75 条同一条纪律：
   声明与实际的落差必须记账）。

**78. 外部工具的真实路径靠运行时取证，不靠文档或直觉猜。**
   接一个你控制不了的外部工具前，先 `pgrep -fl <工具名>` 读它**实际** exec 的
   argv[0]，再决定往哪装补丁 / 兼容层。
   ⛔ 本次差了一层 `build/os`：装在 `.../Decompiler/os/mac_arm_64/decompile`
   的兼容层**零调用**，真实路径是 `.../Decompiler/build/os/mac_arm_64/decompile`
   （REA 两个位置都认，其 remediation 文案明说 “or its build/os equivalent”）。
   ⛔ 「文档说在 X 目录」不构成证据；「按命名规律推出来应该在 X」更不构成。
   ⇒ 兼容层必须**自报家门**，让调用方能验证「改动是否真被走到」（第 77 条同纪律）。
   ⇒ 取证后**必须清理**：临时包装器、孤儿进程、`/tmp` 日志一律复位。

**79. 一个源码树有多个 `main()` 时，先确认哪个产物才是被调用方加载的那个。**
   ⛔ 「能编过」≠「编对了」。判据是**安装目标 / 入口契约**，不是编译成功。
   ⛔ 上游构建脚本可能**硬编码**平台分支（本次 Ghidra 12.1.4 的 Darwin 分支
   写死 `ARCH_TYPE=-arch x86_64` 与 `OSDIR=mac_x86_64`，上方还挂着原作者
   TODO 明说不支持 arm64）⇒ 跨平台构建必须显式覆盖，否则**静默**产出错架构产物。
   ⇒ 判定信号：**卡在 I/O（CPU≈0）而不是在算** ⇒ 先怀疑协议/形态对不上，
     别先去调超时、加机器（与第 76 条「文档没写 ≠ 不存在」成对使用）。

### 80. **子进程入口的 argv 必须严格：不认识的参数报错，不许静默忽略**

`scripts/rea_bridge.py` 的输入**只有 stdin**；argv 只负责钉死 `--command`。
旧实现只是在 argv 里找 `--command`，其余 token **一律丢弃**：

```
rea_bridge.py --command analyze --params '{"path":"/x"}'   # 看起来完全合理
```

⇒ `--params` 被吞掉，脚本照常走到 `sys.stdin.read()` 等 EOF
⇒ **表现为"桥挂住了"**，日志里没有任何异常
⇒ 归因时极易被引到"引擎慢 / 沙箱又禁了什么"上去（这两条都**查过**了）。

⛔ **静默忽略 = 把"参数没生效"伪装成"命令正在跑"**。本次排查绕了一大圈，
   真根因是**我自己传参的方式桥根本不支持**，而桥对此一声不吭。
   ⇒ 与第 69 条「入口参数只能有一份」同源：那一管的是**发送侧**
      （三个入口各自声明 = 三个真相），这一条管的是**接收侧**
      （契约明文写着"输入只在 stdin"，那就必须对 argv 里多余的东西报错）。

⇒ 现在未知 argv ⇒ **rc=2** 且在 stderr 点名那个参数（契约 I1–I3，
   I3 是反证：合法形态 `--command capabilities` 不被误伤）。

### 81. **拿外部工具做对拍前，先用对照组确认"那把尺子"自己怎么读数**

给 Ghidra 的原生通道找外部真值时，我用 `otool -l` 数 Mach-O 的段数：

```
segname __PAGEZERO        ← 段命令
cmd LC_SEGMENT_64
segname __TEXT            ← 段命令
sectname __text           ← 节
segname __TEXT            ← ⛔ 这是**节的所属段名**，不是新的一段
```

⇒ 按「segname 行数 + sectname 行数」数出 **14**，而真实段命令只有 **4**
⇒ 若直接拿 14 去对拍，会把**通道正常**误判成**通道输出错了**。

⛔ **对拍工具不是免检的** —— 它的输出格式也要先取证。与「判据必须与被测
   对象同源」「反证要跟着判据一起改」同源，但新的一面是：**外部权威工具
   同样会骗人**，而且骗得更像真的（因为它是权威）。
   ⇒ 判定信号：真值和上游读数对不上时，**先怀疑自己的尺子**；
     用一个结构已知的最小样本把尺子校准一遍，再回来判上游。

⇒ 契约 J 组的真值口径因此写成 `(LC_SEGMENT_64 数) + (sectname 数)`，
   并且**不钉段的绝对个数**（随工具链漂），只钉它与 otool 一致。

---

### 82. **词表/名单里的条目必须有"真实生产者"，否则是假仪表**

`evolution._ERROR_TO_KIND` 写着 7 条「失败信号 → 弱点类别」的映射。用被测
对象**自己的** `classify_error` 对 **649 条真实失败串 + 边界串**做全量对拍，
暴露出三个问题：

```
· 4 条（no_skill / skill_not_found / tool_not_allowed / primitive）
  在整个代码库里**只出现在词表自己**（各 1 处）⇒ 永远命中 0 次 —— 看着
  有 4 条分类规则，实际只有 1 条在跑；
· 真实生产者 `PermissionError: 缺工具 ['python_exec']`（agent.require_tools
  的 L2 闸）**没有任何 needle 覆盖** ⇒ L2 层**结构上不可达**：哪怕真的缺
  工具，也只会被归成"缺技能" ⇒ 去加一个不解决病因的技能（"看着在动"）；
· 宽泛词 `memory` 会把 `some memory error` 这类文本误判成 `recall_miss`。
```

⇒ 只保留有生产者的条目；对拍确认 **649 条真实串的分类零变化**，而**漏检
（缺工具）与误伤（memory）各修掉一处**。

⛔ 判据（契约 K 组，静态自证）：**每条 needle 必须在代码里有字符串生产者**。
   两处必须做对，否则判据恒真：① 用 AST 取**字符串字面量**（注释里提到
   needle 不算生产者 —— 生产者是"代码会产出这个串"）；② **排除词表自身
   所在的那些常量**（不排除 ⇒ needle 自己就是"生产者"）。K2 用注入假条目
   做反证，确认判据会红。

与「拦不住的条目不许留在名单里」是同一条纪律，只是这次落在**词表**上。

---

### 83. **默认关的记账开关 = 假仪表**（能力调用 `cap.invoke` 从 0 次说起）

```
账本里 `cap.invoke` 事件 0 次。查下来是**两层缺口叠在一起**：
  · `mount_capabilities()` **完全不收 ledger** ⇒ CLI / HTTP / doctor 三个
    入口造出来的 gateway 都没有账本；
  · `Gateway.invoke(..., write_ledger=False)` **默认关**，而全代码库
    **没有任何调用方传 True**（grep 只有定义与使用两处）。
```

单独修任何一层，读数都不会从 0 变成 1 —— 这正是它藏得久的原因。

⛔ 判定信号：**一个开关如果从来没有调用方打开过，它就不是开关，是装饰**。
   ⇒ 要么接线（这里改成"挂了 ledger 就写"，不想记的调用方须**显式**传
   `False`），要么删掉。
⛔ 与第 80 条同族：那条管「参数没生效伪装成命令在跑」，这条管
   「记账没生效伪装成系统在跑」。同族的还有：**写进 dict 却没人读的字段**
   （`aging_events["prune_candidates"]` 曾是这样）也算假仪表的一种。

---

### 84. **验证流程自己也要能被证伪：路径钉死 ⇒ "验过了"是假的**

「提交前验证干净检出可运行」这一步本轮**真的做了**，结果是它一直在骗人。

```
worktree @537dda9 全量契约：33 绿 / 1 红
扫 tests/contract_*_test.py 的 ROOT 解析方式：
  27 个写死 ROOT = Path("/Users/…/V6")   ← 导入主仓库、读主仓库 data/
   5 个用 Path(__file__).resolve().parents[1]     ← 真正测检出
   2 个无 ROOT
```

⇒ 在 worktree 里跑那 27 个契约，跑的是**主仓库的代码**：
把它们改成 `__file__` 相对后，同一个干净检出变成 **32 绿 / 2 红**，
且耗时整体上升（difficulty 42.6→89.6s / ops 116.6→172.8s / rea_bridge 30.5→58.0s）
—— 这才是"真的在跑检出"的代价。

⛔ **判据**：一条验证步骤如果在**被测对象不成立时照样绿**，它就是假仪表。
   这里的形态是**路径钉死**：验证跑了、输出很好看、但跑的根本不是待验对象。
   ⇒ 与「有机制 ≠ 这条路被走到」同源，只是这次发生在**验证流程自己**身上。
   ⇒ 顺带一条好用的性质：`__file__` 相对**在主仓库里路径等价**
     （解析出来就是同一个字符串）⇒ 这个修法对既有读数**零行为影响**，
     只改变检出里的行为 ⇒ 可以放心改。

### 85. **比值型判据的分母不许取自生产数据**

上面那 2 条红是同一形态：契约读 **git 不入库的运行时产物**。

```
· contract_boundary_test C 组：led = ROOT/"data"/"ledger.jsonl"；
  not led.exists() ⇒ 判红。主工作区里历次运行**恰好留下**它 ⇒ 长期假绿。
· contract_ledger_test H 组：_collect(ROOT, limit=200)，
  H1 判 json.loads 次数 / n_lines < 2.0 遍，H2 反证 ≥ 2.0 遍。
  ⇒ 分母 n_lines 来自**生产账本**：干净检出里分母 ≈ 0 ⇒ 比值失真
  ⇒ H1 假红，而 H2"反证"的是**一个假分母**（反证失效且看不出来）。
```

⇒ 三条处置：
1. **契约不得读 git 不入库的运行时产物**（账本/投影库/备份）。要读就把证据
   **自造到 temp root**，再对**自己的产物**下判据。
2. **"真实链路至今产出过 X"这类取证不属于契约**，属于 probe 脚本
   （`scripts/probe_boundary_audit.py` 那类"今天还成立吗"）——
   契约要**密闭可复现**，取证要**读真实状态**，两种判据的形态本来就不同。
3. **比值型判据的分母必须自造**；拿生产数据的规模当分母 ⇒ 判据随环境漂。
   ⛔ 且**不许凭空定阈值**：分母一换，`< 2.0` / `≥ 2.0` 很可能落到边界上
   ⇒ 必须先把真实比值跑出来再写判据（否则是把假红换成抖动红）。

⛔ 密闭版判据的**底座要先探针后改判据**（本轮实做）：临时账本 + 确定性
   "必然提交"的循环 + 带 `.agent` 的 runner 包装，实测得到
   `harness.commit 1 / attribution.layer 1 / attribution.step_unavailable 1`，
   且 `_unavailable.reason` **非空**（"环境不可重放…"）。
   ⇒ 判据要写**三态**：写 `step` / 写 `_unavailable`（带原因）/ 静默。
   只断言"必须有 step"会把**正确的降级**判红；只断言"不许静默"要配
   `attribute_layers=False ⇒ 0 条`的反证才不是恒真。

---

### 86. **断言辅助函数的参数错位 = 恒真断言（人眼抓不住，交给 AST）**

34 个 `contract_*_test.py` **各自**在文件顶部定义了一个 `ck(...)`，
签名**不统一**：33 个三参 `ck(name, cond, detail="")`、
1 个四参 `ck(group, name, ok, note="")`（`contract_boundary_test.py`）。

```
⇒ 在四参文件里照三参风格写 ⇒ ok 位上落进一个**非空 f-string**（truthy）
  ⇒ 断言恒真 ⇒ 全绿，一条都没测。而且：不报错、不警告。
```

⛔ 它长得和正常调用**一模一样**，只有逐条数实参个数才看得出 ⇒ review 抓不住。
   ⇒ 修法不是"下次小心"，而是**加一条机器闸**：

```
tests/contract_assert_wiring_test.py
  A 组：扫全部契约文件，ck() 调用的"条件位"上不许是字符串常量 / f-string
  B 组：每个契约都得有 FAILS.append（失败记账）+ return 1 if FAILS（退出码）
  X 组：反证（注入错位调用 ⇒ 必须红；干净版 ⇒ 不许误报）

⛔ 定位条件位必须按**形参名**（三参找 cond、四参找 ok），
   不许按"倒数第二个实参" —— 四参文件里漏传 group 的调用只剩 3 个实参，
   倒数第二位**恰好**还是条件位 ⇒ 抓不到（这条我自己踩过）。
```

⇒ 再往上一层：**验证流程自己也是一种"机制"**，
   同样要满足「有机制 ≠ 这条路被走到」。
   ⛔ 所以每加一条纪律，都要问：**这条纪律自己，谁来验证它失效？**

### 87. **改判据的时候，最容易把判据改没了**

本轮实况：重写 boundary C 组时把 4 条 `ck()` 的参数写错位 ⇒ 全绿但零判别力。

⛔ 衍生两条：
1. 动契约文件的每一处，都要确认**改完它还能红**（这正是反证组的用途）；
2. **同类错误不会只犯一次** ⇒ 别只修那 4 条调用，要修**产生它的条件**
   （这里是：签名不统一 + 没有机器校验）⇒ 于是有了第 86 条那条静态闸。

---

### 88. **判据只认增益 ⇒ 没有东西会在自己的产出上花力（努力分配）**

扫出来的自指负载：**零调用方接口 12 个、只写不读属性 10 个**（都是下界）。
它们不是"没人想起去做"，而是**结构上做不出来**：

```
删掉一个死条目 ⇒ reward 不变 ⇒ 按当时那套判据它永远提不出来：
  · 组内相对优势  —— 为**有噪声的 reward 采样**设计 ⇒ 清理恒 0
  · 能力地板      —— gain < 0.01 ⇒ 清理（gain=0）**必死在这条**
  · 增殖闸        —— 防膨胀；清理必然收缩 ⇒ 结构性不适用
  · 泛化闸        —— dev_gain <= 0 ⇒ no_gain ⇒ blocks ⇒ 又被拦一次
⇒ 四道闸三道拦不住它、一道必杀它 ⇒ 机制只增不减。
```

修法不是"加一个清理通道"，是**加第二根轴**（reward 轴 ∪ 减负轴）：

```
⛔ 两轴**取或、不加权求和**：reward 单位是分、load 单位是条，
   换算成同一个数 ⇒ 那个比例是编的 ⇒ 系统只是去讨好比例
   （与"held-out 参与选择 ⇒ 闸自我取消"同形态）。
⇒ 排序键 (gain, load_gain) ⇒ **能力优先**：有得涨就涨，没得涨才收拾。

⛔ 减负轴**不判组内优势**：组内相对优势是给有噪声的采样用的，
   死条目数是**确定性计数**，没有噪声要归一化。
⛔ 减负读数必须**在候选产物上现扫复核**，不许相信提案自报的数。
⛔ 清理是**常设提案器**（不看 weakness）：码健康是维护轴，不是失败信号
   —— 发展集全绿它也不会消失。放在弱点分支之后且不受其 return 影响。
```

⛔ 顺带修掉那个更大的机制缺陷：原先 `if not weaknesses: return rep`
   ⇒ 发展集一全绿这一轮就什么都不做（实测 10 轮里 r2–r10 全这个，空转 9 轮）。

---

### 89. **用错闸比没有闸更隐蔽：清理要问「变差没有」，不是「涨了没有」**

```
generalization.py:319  if dev_gain <= self.dev_floor: return no_gain
⇒ 清理的 dev_gain 恒 0 ⇒ 必得 no_gain ⇒ blocks=True ⇒ 永远提交不了。
```

看起来是"闸在工作"，实际是**把泛化闸装在了它不该管的量上**：
`overfit` 的定义是"发展集涨了但 held-out 没跟着涨"，而清理**根本不涨**，
谈不上讨好判据。

```
⇒ 对清理，held-out 的职责从「要涨」换成「不许掉」：
  · removal_safe   —— held-out 没变差 ⇒ 放行
  · removal_regress —— 删掉的东西在 held-out 上真被用到 ⇒ 拦
  同一套 held-out、同一个 min_tasks、同一条判别力降级，只是换了个读法。
```

⛔ 三条纪律：
1. **新裁决名必须登记进 `VERDICTS` / `PASS_VERDICTS` 封闭集合**。
   `blocks` 若写死 `!= "generalize"`，合法的放行会被判成拦截 ——
   那种失败**不报错**，只是清理永远提交不了，看起来像"清理没用"。
2. **反证必须能翻转**：删对 ⇒ 放行，删错 ⇒ 拦（E2/E3 两条裁决不同）。
   只有"放行"没有"拦截"的闸是橡皮图章。
3. ⛔ **不加"清理豁免"这种开关**：想删有用的东西，闸照样要响。
   清理走的不是旁路，是同一套闸的另一个职责面。

⇒ 更一般的一条：**新机制上线前，先问它落在现有哪一道闸上、
  那道闸管的是不是这个量**。答案是"没有一道管它" ⇒ 才需要新闸；
  答案是"有一道，但管的量不对" ⇒ 要换职责，不是加开关。

---

## 5-ter. 第 90 条：账本的出处（r38）

### 90. **唯一事实源必须能回答"我是谁、按哪版格式写的"**

r33 收口时发现：账本自称"唯一事实源"，但**它里面没有任何出处**。

- `Event.identity()` 只有 `seq/ts/kind/actor/payload/prev_hash`；
- `LEDGER_VERSION` **只参与算 hash**，全仓只有"定义一处、写入一处"两次
  命中，**没有任何读取** ⇒ 格式版本是惰性元数据；
- 账本里查不到"这份数据是哪个代码版本写的"。

⇒ 两种事故，而报错都指向**错误的方向**：

1. **格式漂移 ⇒ 报"链断了"**。读者按新规则复算 hash 与旧 hash 对不上，
   `verify_chain` 说 `hash 不一致`。现场看起来像"账本被篡改"，
   真相是"代码换了、数据没迁移"——排障方向完全错。
2. **跨版本比读数**。`status` 的投影对账、`evolution` 的历史对照、
   监督器的跨轮判据，都会拿"不同代码版本产出的事件"当同一口径比，
   而没有任何一处能发现这件事。

**修法**（`aether/provenance.py` + `aether/_version.py`）：

- 版本的**唯一事实源**收进 `_version.py`（依赖方向 `_version → provenance
  → ledger → __init__`，单向、无循环）；`--version` 是新的命令行入口。
  ⛔ 契约里有一条**反证式静态检查**：除 `_version.py` 外，源码里出现版本号
  字面量就转红（此前 `__init__.py` 与 `serve.py` 各写一份，实测漂移过：
  包报 0.1.0、端点报 0.2.0）。
- 出处**不改跨语言 hash 契约**：不新增事件字段，而是由写入侧在**自己的
  第一条事件**的 payload 里盖章（`src_version` / `format_version`）。
  `payload` 本就参与 hash ⇒ 历史事件不受影响，TS 侧不用改 `identity()`。
  这与当年 `sid`（会话归属）的做法同源。
- 兼容判据是**三态**，处置各不相同（合并成两态就是灾难）：

  | 状态 | 含义 | 处置 |
  |---|---|---|
  | `ok` | 有声明且兼容 | 放行 |
  | `unknown` | 没声明（升级前存量） | **放行**，但读数写明"出处不可判别" |
  | `incompatible` | 有声明但不兼容 | **拒绝**，报出两个版本 + 迁移动作 |

  ⛔ `unknown` 必须放行：升级前的账本不该被判成非法（"不可判别 ≠ 有罪"）。
  ⛔ 判据本身踩过一次坑：`is_compatible` 返回 `None` 有两种来源（没声明 /
  **声明了但形状非法**），一开始只判 `is False`，于是
  `{"src_version": "一句话不是版本"}` 被判成 **ok** —— "不能判定"被当成了
  "没问题"。现在形状非法 ⇒ 判 `incompatible`。
- 读数接线：`doctor` 新增 `ledger.provenance`（不兼容 ⇒ fail + 给动作），
  `Ledger.source()` / `source_compat()` 供 CLI / HTTP / 监督器取用。

**顺带发现的两个真实缺陷**（都如实记录，其中一个**未修**）：

1. ⛔ **REA 桥的"超时诊断"被适配层丢掉**（未修）：桥在超时时写了一份完整
   信封（`scripts/rea_bridge.py` 的 `env["timeout_reason"]`），但
   `CliAdapter.__call__`（`aether/interop.py`）对**非零退出码**直接抛
   `CapabilityError("failed", "CLI 退出码 …" + stderr[:300])` —— 而 REA 的
   输出在 **stdout**、stderr 是空的 ⇒ 信封被整个丢弃 ⇒ 调用方只看到
   `status=timeout` + 空 output，**看不到原因**。这与桥自己的注释
   （"超时单独开一个读数，不许混进 degraded"）直接矛盾。
   `contract_rea_bridge_test` 的 C2b **故意断言当前这个坏行为**：它是缺口的
   存在证明；修掉适配层后它会转红，提醒把断言改成"原因必须可见"。
2. ⛔ **REA 契约在并发下会假红**（已修）：实测"两份契约同时跑"时 REA 一律
   `status=timeout`（共享外部资源，不是代码错），而原断言把超时当失败
   ⇒ 同一份代码单独跑 3/3 绿、并发跑 4/4 红。现在超时**跳过该断言并写明
   未测**（跳过 ≠ 通过）。

---

## 5-quater-2. 第 91–93 条：r39 收尾（清理轴上线后的三个反噬）

cleanup 提案器落地之后，反噬全落在**测试自己身上**。三条同族：
每一次都是"机制本身是对的，但它让别人测到的不再是那件事"。

### 91. **加一根新轴 ⇒ 所有对照组必须逐个重审（红在对照组自己身上最误导）**

`CleanupProposer` 是**常设**的（不看 weakness，每轮都跑），
`EvolutionConfig.cleanup_enabled` 默认 **True**（默认关 = 假仪表，第 83 条）
⇒ **9 份契约 / 15 处 `EvolutionLoop(...)`** 的行为被悄悄改了。

```
contract_evolution_test D6 翻红：第二轮"已修好"仍提清理并提交
                        ⇒ "no_weakness" in revert_reason 为假
```

⛔ 那**不是回归，是新机制按设计在工作** —— 但它让这条断言测到的
   不再是它声称测的东西（"能力侧有没有在硬凑变异"）。

⇒ 处置一律**单变量对照**：只测本轴的契约显式 `cleanup_enabled=False`。
   ⛔ 只传 `cleanup=None` **不够** —— `__init__` 会**自动再造一个**；
      默认开的开关不能用"不传"来关。
   ⇒ 同时补**反证**证明"关掉"真在起作用（D7：打开清理 ⇒ 同一个
      "已修好"的轮次真的会提交；否则 D6 的"不提交"可能是恒不提交）。

⛔ 夹具要点：`genome_dead_entries` 按 **sorted** 扫、`cleanup_group_size=1`
   只取第一条 ⇒ 靶子名必须排在撑 reward 的技能**之前**，否则清掉的
   就是撑 reward 那条 ⇒ `cleanup_regresses` ⇒ 测不到想测的东西。

### 92. **契约的判据落点必须与被测对象同源（加载错目标 = 恒真 + 整组崩）**

`contract_self_reference_probe_test._load_probe()` 加载的是
`scripts/probe_self_reference.py`。而扫描判据 2026-10-15 已搬进
`aether/selfref.py`，脚本那边只剩 25 行 CLI 薄壳 —— **加载目标没跟着搬**：

```
· A1/A2 对着 25 行空壳扫"没有任何写动作" ⇒ 恒真（绿）；
· B/C/D 三组在第 93 行 AttributeError **整组崩掉**（红）。
⇒ 一份"看起来有 20 条断言"的契约，实际只有 2 条恒真的在跑。
```

⇒ 改对目标之后 B/C/D 三组第一次真正执行 —— 这就是修好假绿的代价：
   它们立刻暴露出自己的真问题（第 93 条）。

⛔ 同一趟搬迁还顺带把布局的**第五份**带进了 `aether/`：
   `selfref._main` 里手拼 `ROOT / "data" / "ledger.jsonl"`。
   它此前住在 `scripts/`（静态闸不扫那里），搬进 `aether/` 之后
   `contract_entrypoints_test` 的 E1 立刻响 —— **它是唯一发现这件事的东西**。
   ⇒ 修法不是加白名单，是改问 `paths.paths(ROOT)["ledger"]`
     （"布局只有一份"这条纪律，连搬家都会破）。

### 93. **契约不得押在生产状态上（形状会随运行漂移 ⇒ 断言看运气）**

修好加载目标后暴露出来的：D 组读 `ROOT / "data" / "ledger.jsonl"`
并对它的**形状**下断言（"增益数 > 0""按会话分组 ≥ 3 组"）。

```
· 契约变成非确定的 —— 生产账本的形状随每次 evolve 漂移；
· 更糟的是它**从未真正跑到过**（第 92 条）⇒ 这份耦合从未生效过，
  一旦修好加载目标，它立刻变成"看生产账本心情"的红灯。
⇒ 换成**形状已知的合成账本**：断言针对探针的判据，不针对数据的运气。
```

⛔ 顺带把三处"假通过"一起修掉：
   ① 账本不存在时原实现写 `ck(..., True, ...)`（**跳过 = 通过**）⇒ 现在
      `present=False` 必须被断言，且 `note` 非空；
   ② "没有增益 ⇒ 比值是 **None 而不是 0.0**" —— 0.0 会伪装成"有读数，
      只是很小"；
   ③ **无 sid 的事件单独成桶**，不许并进具名会话（并进去 ⇒ 那个会话的
      机制/增益比值被别人的事件污染，而输出上完全看不出来 ——
      与"缺会话归属 ⇒ 跨运行串味"是同一个坑，只是在读数侧）。
   ④ `_bare()` 归一化是**承重**的，不是装饰：反证直接断言
      `"eval.verdict" not in GAIN_KINDS`（不归一化就认不得）。

---

## 5-quater-3. 第 94 条：默认开的开关，契约必须直接断言"默认值本身"

r39 收尾的最后一格。**用显式参数构造的测试，只能证明"传了会生效"，
证明不了"生产默认就启用"。**

```
EvolutionLoop(..., config=EvolutionConfig(cleanup_enabled=False))   # 对照组
```

那条断言证明的是"关掉会怎样"。若某天 D 组的构造式被照抄成这种写法
（对照组喧宾夺主），把默认值翻成 `False` ⇒ **契约全绿，而生产里这根
轴是关的** —— 整轴空转，无人知晓。与第 83 条「默认关 = 假仪表」同族，
只是这次落在**测试侧**。

⇒ 每加一个"默认开的开关 / 阈值 / 配额"，必须另有一组**直接断言
`EvolutionConfig()` 的默认值本身**的条目：它不依赖任何传参路径。

**判别力是实测出来的，不是我以为的**（三个事故版，逐个翻、逐个跑）：

| 翻掉的默认值 | 转红的条目 | 条数 |
|---|---|---|
| `cleanup_enabled` True→False | D1 D2 D3 D4 **+ F1 F4** | 6 |
| `min_load_gain` 1.0→0.1 | **只有 F2** | 1 |
| `cleanup_group_size` 1→5 | **只有 F3** | 1 |

⇒ 两条结论，与我写下 F 组时的设想**相反**（别照旧注释改回去）：

① F1/F4 的价值**不是**"唯一能看见"，而是**直接命中根因**。翻
   `cleanup_enabled` 时 D1–D4 也会红，但那 4 条读起来是"这一轮无事可做"
   —— 与关掉清理之前的旧行为**同形**，只会把人引向"循环动不了"，
   而不是"开关默认就是关的"。
② F2/F3 才是**全文件唯一的读数**：把减负地板放松到 0.1 条、或一次清
   5 条，除它们之外 30 条断言一条都不响 —— 这两个旋钮改了没人知道。

⛔ E1–E5 在三个事故版下**都不红**（E 组直接构造 gate，不经
   `EvolutionConfig`）—— 预期之内：不该让不相干的组来盯默认值。

常驻探针：`scripts/probe_default_values_audit.py`
（**不进回归**：逐个翻 + 逐个复制仓库跑契约，实测 3 个 mutant 近 3 分钟）。
⛔ 探针自己也有反证 —— 它登记 `CANARY` 并断言它**必须**转红：
报 0 条 ⇒ 探针自己坏了，此时所有"无人盯"的结论作废。
（与"审计脚本自己也要有反证组"同一条纪律，这次防的是**"探针没跑起来"
被误读成"默认值没人盯"**。）

---

## 5-quater-4. 第 95 条：让系统能提议「改自己的源码」，但落点是证据不是写入

把清理轴从**基因组**推到**源码**。这是两种风险量级，边界必须画清楚：

```
改 harness —— 纯数据（frozen + replace）⇒ 回滚 = 指针回退，
              且判据住在 harness 之外 ⇒ 裁决独立于被测对象
改源码   —— 源码里**住着判据层**（judge.JUDGE_MODULES）。
              让循环改它自己的判据 ⇒ "非回归闸通过"不再独立于被测对象
              ⇒ **自证**；而且删错了**不可逆**（账本只能留痕）
```

⇒ 系统可以**提议**、可以**过闸**、可以**记账**；**执行**那一步由人完成，
   并且在**构造上**够不到生产源码（`apply_edits` 对生产根直接拒绝）。

**侦察先推翻了一个想当然**：系统其实**早就**能提议改自己的源码
（`cleanup.build()` 扫 `selfref`、过滤只留 `aether/`、排除判据模块）。
缺的不是"能提议"，是**提议之后没有闭环** —— 三个实测缺口：

| # | 缺口 | 实测 |
|---|---|---|
| ① | 循环里从没调过 `build()` | `evolution.py` 只调 `source_load()` 读个数 |
| ② | ⛔⛔ 「走同一套闸」是假的 | `validate()` 写 `if non_regression_ok is False` ⇒ 调用方不传就跳过；两个生产调用点**从来不传** ⇒ 四道闸里唯一会拦的那一道**没被喂过裁决** |
| ③ | 第三类死形态没人扫 | 36 行不可达代码既不是 dead_api 也不是 write_only ⇒ `build()` 扫不出来 |

**三类死形态的性质不同**（别加成一个"债有多少"的数）：

| 形态 | 判据 | 能撑住什么 |
|---|---|---|
| 零消费方接口 | **启发式**（名字没在别处出现过） | 只能**提案**（反射/框架回调静态不可见） |
| 只写不读属性 | **启发式**（读形态扫不全） | 只能**提案** |
| **不可达块** | **语法级确定**（终止语句之后的同级语句永不可达） | **证明** ⇒ 能过闸 |

⇒ 第三类才带**可执行的结构化编辑**（行区间 + 被删原文的 sha256）。
   行号会漂，指纹不会；漂了 ⇒ 拒绝对拍（证明过的不是这段代码了）。

**三条硬约束（构造上，不是"记得别这么做"）**：
① 生产根不可写；② 指纹不匹配 ⇒ 不许应用；③ 没有对拍裁决 ⇒ 不许放行
（`unverified` 就是红，不冒充"通过"）。

**本轮实测抓到的三个坑**（都不是洁癖，是会让闸空转的）：

① **排除面不同源**：`build()` 用 `judge ∪ SOURCE_PROTECTED`，
   `validate()` 只用 `judge` ⇒ 手工构造的 `aether/judge.py` 提案在第 ① 条
   **不触发**（`judge` 不在 `JUDGE_MODULES` 里）⇒ 收口到 `_protected_modules()`。
   ⛔ **闸自己（`srcmut`）也在排除名单里** —— 清理能删掉自己的闸 = 没有闸。
② **跑不起来 ≠ 删坏了**：环境缺 pytest 那次，before/after 都是 rc≠0
   ⇒ 按"两边一样"会得出"删掉没问题"这个**完全错误**的结论
   ⇒ `error` 字段只保留给"压根没跑起来"，契约红了只进 `failed`。
③ **用错工具**：V6 的 `tests/contract_*.py` 是**可执行脚本**（退出码 0 = 全绿），
   不是 pytest 用例。用 `pytest` 跑它 ⇒ `no tests ran` 且退出码 0
   ⇒ 对拍两边恒等 ⇒ 空闸。与 r39 里用错 `probe()` 而非 `probe_removal()` 同形态。

**成本实测 ⇒ 职责分离**：一次对拍 = 复制一份仓库 + 跑两遍冻结契约，
选中 8 份时真实耗时 **10 分钟级**。

```
循环 = 提议器   source_cleanup_enabled=True（默认开）
               扫描 → 提议 → 记账，max_source_probes=1 ⇒ 每轮对拍 1 条
CLI  = 验证器   aether caps cleanup validate ⇒ 花时间给出真裁决
```

⛔⛔ **本条已由第 98 条推翻，别照这里改回去**：r40 交付时 `max_source_probes`
   默认是 **0**（"循环只提议、不对拍，对拍交给 CLI"），依据是「一次对拍 ≈
   10 分钟」。实测那是一条**未跑完**的取证留下的依据，真实成本 **159.7s**。
   更关键的是：预算 0 ⇒ 唯一可证明的那类**永远**拿不到裁决 ⇒ 提议 127 次 /
   过闸 0 次 ⇒ 整条"过闸 → 等人执行"的流水线是**死的**。
   ⇒ 默认值现为 **1**；`contract_srcmut_test` 的 H2 钉住它。

常驻探针新增两个 mutant：`source_cleanup_enabled` True→False（整轴空转）、
`max_source_probes` 1→0（默认值朝便宜方向漂 ⇒ 死闸复现）。

---

## 5-quater-5. 第 96 条：**「跳过 / 不适用」是最会撒谎的那种通过**

r40 收口时，三个坑全不在新机制里，而在**验证装置自己身上**。
它们长得一模一样：报告说"通过/失败"，而那件事根本没发生。

**① 跳过分支自己会坏，且坏法最误导**

```
契约写了：外部工具跑不动 ⇒ 显式跳过、不算失败也不算通过
实际是：  `if nr is not None:` 只包住第一条断言，J3–J12 全在守卫外
⇒ 退化分支把 nr = subj = None 之后，下一条断言立刻 None.get() ⇒ AttributeError
⇒ **"机器忙"被报成"契约失败"**（rc=1 + traceback，而不是"我没跑起来"）
```

`contract_rea_bridge_test` 走 Ghidra（重资源 JVM 工具），并发时退化成
**空壳信封**（`ok=true` 但读数为空）。单独跑 18.9s 全绿，并发跑必崩
⇒ ⛔ **并发才红的契约，先单独跑一遍再定归属**。

修法必须两条一起做，缺一条就成假仪表：
① 退化分支**整段**进守卫（脚本重排缩进，先校验边界再动手）；
② 新增 `SKIPPED = []` 单独记账，末尾打
`⚠️ 断言 N 组被跳过，**未覆盖 ≠ 通过**`。

⛔ **不判红** —— 「跑不起来」≠「测不过」（与第 95 条的三态同纪律，但这里
选择不阻断回归：红会把"机器忙"报成"契约坏了"，让回归不可用）。
⛔ 但**必须**记：跳过混进 PASS ⇒ 工具哪天彻底跑不动了，这份契约会
**恒绿且零覆盖** —— 与「空冻结套件不得恒绿」同一个病。

反证方向是**反的**：这里要注入"空读数"，证明它**能干净跳过**（不是崩），
而不是证明它会红。实测：修前 rc=1 崩在 `None.get`；修后 rc=0 + 告警可见。

**② 一条 `SyntaxWarning` 底下埋着一条空转断言**

```python
not ({"\.git", "node_modules", "__pycache__"} & set(names))
```

`"\.git"` **不是** `".git"` —— 反斜杠被原样保留，集合里装的是长度 5 的
`\\.git` ⇒ **永远匹配不到任何真实目录名**。那条断言声称检查 `.git`，
实际只检查了后两个。

⛔ 它是被**顺出来的**：`scan_dead_api` 的扫描面含 `tests/`，用
`ast.parse(txt)`（无文件名）⇒ 那条 `invalid escape sequence '\.'`
报成 `<unknown>:652`。⇒ 把仓库里每个 `.py` 都 `compile()` 一遍并收集
SyntaxWarning，全仓库几秒钟 —— 这种警告几乎总指向"作者想写的是别的东西"。

⛔ 修完必须证明它有牙：摘掉 `serve.py` 里 `FILE_SKIP_DIRS` 的 `.git`
⇒ **修好后** J4 转红；**修好前**只有 J3 转红、J4 完全无感。

**③ 探针的"目标串"必须有词边界**

新增字段 `source_cleanup_enabled` **整串包含**旧 mutant 的目标串
`cleanup_enabled` ⇒ 裸 `re.escape(old)` 把它数成 2 次 ⇒ 注入守卫拒绝
⇒ 探针连同 `CANARY` 自检一起报废。

⛔ 好消息是它 **fail-closed** 了（没发布任何错误结论）。
⇒ **修机制不修条目**：匹配式两端夹 `(?<![A-Za-z0-9_])` / `(?![A-Za-z0-9_])`，
  否则下一个 `xxx_cleanup_enabled` 还会再废一次。

---

## 5-quater-6. 第 97 条：契约守护的路径 ≠ 生产走的路径

本轮"跑几轮看有没有进化"，结果跑出的缺陷**不在进化循环里，而在验证它的装置上**。

现象：进化运行都在第 3 轮撞上 `baseline_reward=1.0` 并空转停止。要判断这个
"到顶"可不可信，得先看泛化闸有没有判别力 —— 一查，它没有。

```python
# aether/repair.py · difficulty_report
spec = getattr(t, "spec", None)
if isinstance(spec, dict):                    # ⛔ 生产传的是 mappingproxy
    src = spec.get("broken_source")
if src is None:
    src = getattr(t, "broken_source", None)   # ⛔ FrozenTask 没这个属性
if not src:
    continue                                  # ⇒ 每个任务都被跳过
```

`FrozenTask.__post_init__` 为兑现"冻结基线"的承诺，把 `.spec` 包成了
`MappingProxyType` —— 它**不是** dict 子类。于是生产路径上 labels **恒为空**，
`spread` 恒为 `False`，泛化闸拿不到任何同层对照。

**为什么既有契约没抓到**（这才是最值得记的）：

`contract_difficulty_test.py` 的 A/B 组喂的是 `synthesize_tasks()` 直接返回的
**TaskInstance**：没有 `.spec`、有 `.broken_source` ⇒ 走兜底分支 ⇒ 正常工作
⇒ **契约全绿**。而生产 `cmd_evolve` 喂的是 **FrozenTask**，是**另一条路**。

⇒ 契约写的判据是对的，它只是**压根没扫到生产那个入口**。
   与第 92 条「契约的判据落点必须与被测对象同源」同形，但侧面不同：
   · 第 92 条：扫错了**文件/目标**（模块从 scripts 搬进包，扫描目标没跟着搬）；
   · 第 97 条：喂错了**输入类型**（契约用 TaskInstance，生产用 FrozenTask）。
   ⇒ **同源 = 同目标 + 同入参形态**，两头都要对。

修法：`isinstance(spec, Mapping)`（`collections.abc`）。修复前后对拍（同一批任务）：

| 路径 | 输入类型 | 修复前 | 修复后 |
|---|---|---|---|
| 契约 | `TaskInstance` | easy 3 / hard 2 ✅ | easy 3 / hard 2 ✅ |
| 生产 | `FrozenTask` | **labels = {}** ⛔ | easy 3 / hard 2 ✅ |

⇒ 修复后**两条路径一致**，泛化闸第一次真正拿到同层对照。
   代价真实：难度分层从"空转"变成"真跑"，每次运行多花约 2s。

⛔ 补契约 I 组 4 条（含反证 I3：复原旧写法 ⇒ labels 恒为空 ⇒ I1 必须转红，
   否则 I1 在新旧实现下都绿，是一条没有牙的断言）。

**顺带确认**：`contract_streaming_test.py` 在全量回归里 timeout=1（>600s），
单独跑 **66/66 全绿 / 2m15s**；已 grep 确认其完全不涉及 repair / difficulty /
evolve ⇒ 归因并发负载，非本次改动（与第 96 条① 同形）。

---

## 5-quater-7. 第 98 条：**默认关的「可选验证」比默认关的开关更隐蔽 —— 它让整条流水线恒红**

第 94 条钉的是"默认开的开关不许静默关掉"。这一条是它的**镜像**：

```
第 94 条   默认**开**的开关 ⇒ 不能用「不传」来关（会被 __init__ 再造）
第 98 条   默认**关**的验证 ⇒ 不能用「太贵」来关（会让下游恒红，且恒红看起来
                                                  跟「没有问题」一模一样）
```

⛔⛔ **而"太贵"还不是它真正承重的原因** —— 本轮把默认值放开后实测撞到了
     更硬的那一条：**跨进程无限递归**。详见下面「真正的承重原因」。

**实测经过**

r40 把源码清理的对拍预算默认设成 `max_source_probes=0`，依据是「一次对拍 ≈
10 分钟」。但真正的来源是一次**没跑完**的取证（11m54s 被 kill）—— 未完成的
耗时被当成了测得的耗时。本次实测：

| 项 | 实测 |
|---|---|
| 删前基线（8 份冻结契约） | **29.7s** |
| 端到端（复制仓库 + 删前 + 删后） | **159.7s**，裁决 `ok=True, applied_lines=36` |

⇒ 与"太贵"这条依据差 **4.5 倍**。而它的代价不是"慢一点"：

```
源码清理里**只有** unreachable 这一类带可执行编辑
（dead_api / write_only 是启发式，本就过不了闸）
        ↓ 预算 = 0
它永远拿不到裁决 ⇒ validate 第 ③ 条 fail-closed
        ↓
提议 127 次 / 过闸 0 次 / 执行 0 次
```

`cleanup.source_pass` 连续 3 次均为 `n_proposed 9 / n_probed 0 / n_passed 0`。
**它有事件、有读数、看起来很健康 —— 只是永远记 0。** 这比"默认关的开关"更
隐蔽：后者至少能被 `EvolutionConfig()` 直接戳穿。

**修法（三条）**

- **A ⛔⛔ 实测证伪，默认保持 0**：放开试过了，代价是**回归套件被拖垮**
  （`pass=50 fail=0 timeout=1` → `pass=46 fail=1 timeout=4`）。
  ⇒ r40 那个「循环 = 提议器 / CLI = 验证器」的切分由此从**约定**
     升级为**有实测支撑的设计**。详见 98-bis。
- **A′ 可重入守卫 + A″ 进程级一次性闩锁**：**这才是本轮的硬收获** ——
  放开预算之所以会失控，是因为没有守卫。现在有了 ⇒ 以后想开就开，
  不会再出现 108 个进程那种事故。
- **B**：「没跑」必须**可分辨** ——
  - 每条提案记 `reason_code`（受控集合：`verified_ok` / `verified_fail` /
    `probe_unverified` / `no_contracts` / `over_budget` / `heuristic_no_edits`）
  - `cleanup.source_pass` 新增 `probe_budget` / `n_provable` / `unverified_reasons`
  - 预算为 0 时 `note` 自带警告 ⇒ 外部能区分「闸被关着」与「没有债」

⛔ **注入点必须在类上，不能进 `EvolutionConfig`**：配置会被 `asdict()` →
   `fingerprint()` JSON 化，塞一个函数进去 ⇒ TypeError ⇒ 被 `except` 兜住
   ⇒ **指纹静默退成空串** ⇒ checkpoint 续跑的一致性校验从此恒过。
   ⇒ 机制（可注入）与事实源（可序列化）必须分开存放。

---

### 98-bis. ⛔⛔ **真正的承重原因是「可重入」，不是「太贵」**

放开默认值后，一次 `evolve --rounds 5` 跑了 **12 分钟仍未结束**，账本停在
`cleanup.proposal` 之后一动不动，`pgrep` 显示 **108 个** `tests/contract_*.py`
进程在增长。逐个隔离后定位到：

```
run()  →  _source_cleanup_pass()  →  srcmut.probe()
                                          ↓ 起**子进程**跑冻结契约
        contract_evolution_test / contract_checkpoint_test
              → 进程内构造 EvolutionLoop 并 run(...)   ← 回到第一行
```

⛔ **对拍是跨进程的**，所以"进程内旗子"挡不住：子进程的内存从 `os.environ`
复制，看到的是初始值 `False` ⇒ 第二层继续 probe ⇒ 继续起子进程 ⇒ 层数无上限。

⇒ 这也解释了为什么当初 `max_source_probes=0` 能一直"正常工作"：
   **它不是因为太贵被关掉，而是关掉它恰好把递归压住了。**
   一个成本参数在隐式承担安全性职责 —— 这两件事正交，不该由它兜底。

**修法**：把守卫做成**双份**，`_source_cleanup_pass`（外层）负责
"要不要做 + 记账"，`_source_cleanup_pass_inner`（内层）只管"怎么做"：

| 层 | 机制 | 挡住什么 |
|---|---|---|
| 进程内 | 类旗子 `_in_source_cleanup` | 同一进程里重入 |
| **跨进程** | **环境变量 `V6_SOURCE_CLEANUP_ACTIVE`** | **子进程里再跑一遍（真正的递归）** |

⛔ 拆成两个函数是必需的：守卫与业务逻辑写在一个函数里 ⇒ `return` 散落多处，
迟早漏掉 `finally` 复位（与「退化分支要整段进守卫」同族事故）。

⛔ **`contract_runner` 用 `env = dict(os.environ)` 生成子进程环境** ⇒ 这里设的
   环境变量会被子进程继承 ⇒ 这才让"跨进程守卫"成立（也是它当初清掉
   `PYTHONPATH` 的同一个机制，见 `srcmut.py` docstring）。

**A″ 进程级一次性闩锁**（同一进程只真对拍一次）：对拍的前提是"源码未变"，
而**同一进程内源码不会变** ⇒ 第二次及以后重跑**零信息量**，只是把分钟级
成本乘上调用次数。⛔ 守卫挡"嵌套"，闩锁挡"重复"，是两件事；跳过一律记
原因码 `already_probed`，不许记成通过。

**实测对照**（同一份 `contract_checkpoint_test.py`，单变量）：

| 配置 | 结果 |
|---|---|
| 改动前（`=0`） | **27s 全绿** |
| 无守卫放开 `=1` | **>7min 不终止**，108 进程失控 |
| 守卫 + 闩锁放开 `=1` | **2m26s 全绿** |

⚠️ 但**放开后的全量回归仍是 `pass=48 fail=1 timeout=2`**（基线 `pass=50
fail=0 timeout=1`）：`contract_ops_test` 单独跑 113s（改动前 58s），在全量
并发下仍超 600s ⇒ 循环里做分钟级验证的**边际代价会落在回归套件上**。
⇒ 所以默认回到 **0**：验证仍由 CLI 承担（`aether caps cleanup validate
--probe-limit N`），守卫与闩锁留在原地，等要给这条轴提速时再开。

**契约落点**：新增 **J 组 5 条**，其中 J5 是**运行时嵌套实验**——注入廉价
runner 在"删前基线"里再调一次 `_source_cleanup_pass`，断言嵌套那次**只记
`cleanup.source_skipped`、不 `cleanup.scan`**（即递归层数封顶为 2）。
⛔ 这个实验**只能**用廉价 runner 做：用真对拍做 ⇒ 子进程里再起子进程
   ⇒ 就是那 108 个进程。

⛔ 顺带修掉一条我自己刚写下的**恒真断言**：J1 第一版拿常量的**值**
   （`"V6_SOURCE_CLEANUP_ACTIVE"`）去源码里找，而源码里只有常量的**名** ⇒
   恒真、永远绿。改回按名检查后才对。（这正是第 92 / 97 条在契约侧的重演。）

---

⛔⛔ **附带结论（关于第 97 条的呼应）**：本轮"到顶"复跑与修复前**逐轮一致**
（0.0→0.6→1.0→1.0，第 4 轮空转停止）⇒ 泛化闸修复**不改变进化轨迹**，
只恢复了一个恒空读数。因为 weakness 只吃 `eval.verdict` 的**失败**证据，
不吃难度分层。⇒ **"到顶"是题面到顶，不是能力到顶**：每次 evolve 只在
`--dev-env textscore`（**10 条 test**）上跑，`--depth 1`、`--proposer
template`，第 3 轮把 10 条全解掉 ⇒ 无失败 ⇒ idle。要看更长的曲线，
得加题或换 proposer，不是修闸。

---

## 5-quater-8. 第 99 条：**测量型契约在并发套件里读数不可信 —— 超时只是症状**

第 98 条收口后，全量回归**连续两次独立运行**都是
`pass=49 fail=0 timeout=2`（rc=1）。两份红：`contract_ops_test` /
`contract_streaming_test`。

⛔ 第一反应是"并发负载抖动"，但**两次逐项一致 ⇒ 稳定可复现 ⇒ 按真缺陷处理**。

**往下挖，推翻了自己的假设**：

| 环节 | 实测 |
|---|---|
| 单次 `Ledger.append()` | **34.5 ms**，几乎全是 `os.fsync` |
| ops 契约放大账本 3000 条 | **103 s**（与实测 113s 吻合） |
| 再叠 4 路并发磁盘队列争抢 | **>600 s** ⇒ timeout |

⇒ 咽喉在 `ledger.py:391-394` 的 `f.flush(); os.fsync(f.fileno())` —— **每条事件都同步落盘**。

⛔ **超时只是最显眼的症状**。真正的病是：并发下的性能读数**根本不可信** ——
   即使没超时，量到的也是别的契约的负载。所以**不能靠提 timeout 糊过去**，
   那只是把失效藏进十分钟里。

**修法（两条，各自解决一层）**

- **① 批量写入**：新增 `Ledger.append_many(items, ...)` —— 整批**只在末尾
  fsync 一次**。语义与逐条 append **等价**（hash 链逐条串联不变，落盘文件
  **逐字节相同**），差别只在**中间态持久性**（批量中途崩溃丢整批，而非只丢
  最后一条）。⇒ **生产写入路径仍用 `append()`**；只有"构造基准账本 / 回填"
  这类**可重放**场景用批量。
  ⛔⛔ 这里踩过一个坑：**批次内绝不能再 `_hydrate`** —— 自己的行还在
  Python 缓冲区（可能只落盘一部分）⇒ 重读尾巴会读到**中间某行** ⇒
  `_seq` 被拉回旧值 ⇒ **hash 链错位**（实测 300 条时第 25 条起 seq 少 1）。
  批次期间锁全程持有 ⇒ 内存里推进的 `_seq` / `_last_hash` 才是权威值。
- **② 独占段**：契约可声明 `EXCLUSIVE = True`，`aether check` 把它们排进
  **串行段**（不与任何契约同时跑）。ops / streaming 已声明。
  ⛔ 串行化必须**可见** ⇒ 报告新增 `exclusive` 名单字段，否则"全绿"里
  藏着"这些其实没并发跑过"，与全量并发验收不同形却长得一样。

**收益**（同一套件，前后对比）

| 时点 | pass | fail | timeout | 墙钟 |
|---|---|---|---|---|
| 改动前（两次一致） | 49 | 0 | **2** | ~25 min |
| 改动后 | **51** | **0** | **0** | **8m14s** |

`contract_ops_test`：113s → **1s**（100x）；`contract_streaming_test`：135s → 82s。
批量写入本身：300 条 10.60s → 0.03s（**352x**）。

**契约落点**：`contract_check_test.py` 新增 **F 组 4 条**（F1 钉住两份必须声明
EXCLUSIVE、F2 防普通契约被误判、F3 反证 ⇒ 把 `is_exclusive` 换成恒 False 时
F1 必须转红，证明它有牙）。

---

## 5-quater-9. 第 100 条：**闸恒绿 ≠ 闸没牙 —— 先看判据集与变异空间相不相交**

机检死路清单里排第一的是：`gate.result` **234 条全 True**、`gate.blocked`
**0 次**、`deltas` **全 0**。第一反应是"闸形同虚设"。

⛔ **先反证，再下结论**：用生产同源的 envs / 种子 / runner 喂已知变坏的候选
（`scripts/probe_gate_discrimination.py`）：

| 反证组 | 裁决 |
|---|---|
| C0 恒等（基线自身） | 🟢 绿 |
| C1 砍掉全部工具 | 🔴 红（4 条回归） |
| C2 砍掉 `python_exec` | 🔴 红（4 条回归） |
| C3 口径漂移（换 seed） | 🔴 红（caliber_ok=False） |
| C4 口径多出字段 | 🔴 红 |

⇒ **4/5 转红 ⇒ 闸有牙**。恒绿的病不在闸，在**题面**。

**真根因（三段实测）**

1. 冻结任务用的是 `env.source` = **原始、未被破坏**的源码 ⇒ 种子 4/4 满分
   ⇒ 基线在**天花板**。
2. 种子是**裸**的（只有工具、没有修法）⇒ 它唯一修得好的题就是"本来就
   不需要修的题" ⇒ 通过集 = {原始源码那 4 条}。
3. 提案器只会装技能 / 改路由 / 改元规则 ⇒ **全部**不改变"已正确的源码
   仍然全绿" ⇒ 判据集与变异空间**不相交** ⇒ 闸在结构上恒绿。

```
基线停在种子  ⇒  守的永远是"种子能力"
种子没有修法  ⇒  通过集只含"不用修的题"
变异不改这类题 ⇒  delta 恒 0 ⇒ 234 条恒绿
```

**走过的弯路（实测证伪，别重复）**：给种子**预置**一条 `fix_control_flow`
链，判别力立刻出现（C2/C3/C4 由绿转红，各 6 条回归），但进化活动直接减半：

| 3 轮对照 | 基线 v1 | 种子预置 cf | **基线随 best 升级** |
|---|---|---|---|
| 账本事件 | 155 | **70** | **166** |
| 闸门裁决数 | 10 | **3** | **10** |
| `harness.commit` | 2 | **1** | **2** |
| `eval.verdict` | 65 | **30** | **65** |
| 基线通过集 | 4（恒定） | 7（恒定） | **4 → 7 → 12** |

⇒ 与"记忆预置修法 ⇒ 候选增益 0 ⇒ 空转"是同一条纪律：**外部预置的能力会
掩盖「系统还没有它」这个真实弱点**。

**修法（两条，缺一不可）**

- **① 冻结套件 v2** = 原始源码（防"读不到/跑不动"这类**粗**回归）
  + 真破坏题（防"已具备的修法被顶掉"这类**细**回归）。
  ⛔ 破坏题**不按种子筛**（种子现在修不好，best 装上修法后就修得好）；
  ⛔ `max_n` 必须给够（实测 `max_n=2` 时只有 scheduler 出得来题，会误判成
  "另外三个环境合成不出任务"）；
  ⛔ **每环境只取 1 条**（`FROZEN_BROKEN_PER_ENV`）—— 套件大小是**每个候选
  的付费项**，12 条时契约执行量翻倍而判别力只从 8 涨到 12 ⇒ 不划算。
- **② 基线随 best 升级**（`evolution._rebaseline`）：每次 `harness.commit`
  之后把基线 supersede 到新 best，并记 `baseline.superseded`
  （含 `n_passing_before/after`、`delta`、`shrank`）。
  ⛔ 被 supersede 的旧基线会**拒绝一切对比**（`check_caliber` 首行）⇒ 必须
  **同步替换** `gate.baseline`，不能只标记旧的。
  ⛔ `shrank=True`（通过集反而变小）= 有题从"必须守住"里掉出去 ⇒ 一次
  能力倒退被放行 ⇒ 记账时直接标红，不许混进正常升级里。

**契约落点**：新增 `tests/contract_gate_discrimination_test.py`
**A–E 组 13 条**，其中 **D 组是反证**：基线停在种子时，C2/C3 那两个候选
**是绿的** ⇒ 证明 B1「升级后通过集扩大」这条断言真的有牙，不是恒等断言。

⚠️ **代价真实**：冻结套件 4 → 8 条 ⇒ `evolve --rounds 3` 与相关契约的
执行量上升（全量回归 8m14s → **~39min**，机器负载同期偏高，取数需谨慎）。
判别力是用执行成本换的，不是白来的。

---

### 100-bis. ⛔⛔ **省成本不能省在"这条题要不要执行"上 —— 契约当场把我打回**

套件从 4 涨到 8/12 后第一反应是优化：基线**没通过**的题反正不参与回归判定
（`if base.reward <= 0: continue`），跳过不执行不就省了？

`contract_nongression_test` **两条立刻转红**：

| 断言 | 跳过后 | 为什么 |
|---|---|---|
| C2 崩溃被记账（3 条） | 只剩 2 条 | 基线红的 t3 被跳过 ⇒ 它的崩溃没人记 |
| **G5 基线全 0 时 runner 全崩 ⇒ 仍然拦** | **闸放行** | 一条都不跑 ⇒ `errors` 为空 ⇒ `passed=True` |

⇒ 第二条是**真 fail-open**：闸在自己最该响的时候（runner 全崩）变成绿灯，
而"跳过"看起来只是性能优化。**执行的意义不止产生 delta：崩溃必须可见。**

⛔ 结论写进代码注释：省成本只能省在**套件大小**（`FROZEN_BROKEN_PER_ENV`），
不能省在"这条题要不要跑"。读数里另加 `n_judged`（真正参与判定的题数）
与 `partial_discrimination` 警告 ⇒ "判别力上限"从此可读，不再被套件
大小冒充。

**归因纪律（本轮另外两份红，都不是我的改动）**

- `contract_rea_bridge_test` C2b/C2c：**改前的 HEAD 单独跑也是红的**
  ⇒ REA 是共享外部资源，超时时契约在 `status == "timeout"` 分支里仍硬断言
  ⇒ 契约自身缺陷（它自己注释里就写了"超时是假红"，但这两条没跟着跳过）。
- `contract_repro_test`：并发套件里被 timeout 杀掉，**单独跑 212s 全绿**
  ⇒ 负载，不是代码。

⛔ **"并发跑才红"的必须单独再跑一遍才能定归属**（第 6 条纪律）。

---

### 101. 「会学习」的真缺口：机制在跑，**账上看不见它跑没跑**

回答"还缺什么"时用的机器化差分（AST 扫 `aether/` 里所有 `append()` 事件名
− 4853 条账本实到）给出 14 个零次事件。按「会学习 / 会创造 / 会使用工具」
三条能力线归类后，`knowledge.ingested` 与 `world_fact.promoted` 落在"学习"上，
而它们的根因是**同一件事**：

`providers.MemoryAwareProposer` 的 docstring 写着"记忆进入因果链"，但它把
学习效果**只存在 Python 实例属性里**（`self.skipped` / `self.asked`）——
进程一退出就蒸发。于是账本给出的画像是：

| 读数 | 值 | 含义 |
|---|---|---|
| `evolution:reject` 写入（`source`） | **5 条** | 累计只记过 5 次失败 |
| `knowledge.ingested` | **0 条** | `KnowledgeLearner` 在循环里从未被构造 |
| "因学到而少提了几个候选" | **没有这个数** | 只能用 grep 代码推断，不能用账本读 |

⇒ **看不出这个系统到底有没有在学**。这同时犯了第 4 条（有机制 ≠ 这条路
被走到）和第 10 条（三态必须分开：`search` 抛异常时这里静默
`return []`，"检索崩了 ⇒ 本轮照提重复候选"和"查了、没有这条失败史"
在后续完全不可分辨）。

**修法：把闭环两端各自记账**（`experience.remembered` / `experience.propose`）

- 写入侧：`key / reason / disposition / deduped`。
  ⛔ `disposition` 必须留下来：第二条同样内容的失败会被记忆层判 `deduped`
  ⇒ **没有新增知识**，而事件照样写 ⇒ 不分开就会把「记了 1 条」读成
  「学了 N 次」（V5 的 39x 重复同族）。写入崩 ⇒ `write_failed`。
- 起效侧：`n_in / n_out / n_skipped / n_known_history / skipped_sample`
  + **`recall` 三态**：`ok` / `degraded`（读崩 ⇒ 放行，**必须可见**）/
  `no_memory`（压根没装记忆，**也必须有事件**，否则"没学"和"没装"都是
  "没有事件"，无法分辨 —— 这正是改动前的原状）。
- `cmd_evolve` 里 `MemoryAwareProposer(proposer, mem)` ⇒ 显式 `ledger=led`。
  ⛔ 不传就是 no-op ⇒ **有机制、没被走到**。

**同时把 `KnowledgeLearner` 接进循环**：`weakness` 那条写本来就是
`channel="learner"`，以前却是裸 `mem.write` ⇒ learner 的四道闸（去重 /
最短内容 / 配额截断 / 可达性取证）在生产上一次都没生效。改走 learner 后
`knowledge.ingested` 从 0 → 3，且立刻暴露一条以前看不见的事实：

```
round1 written  retrievable=True   # 真学到了
round2 deduped                     # ⛔ 与 round1 弱点完全相同 ⇒ 第二轮在同一条弱点上空转
round3 written  retrievable=True
```

⛔ `ingest()` 的返回值必须**用起来**：跨轮汇总（`learning_ingest`）才看得出
"这几轮到底学进去了多少"，只看单轮报告会把它读成"每轮都成功"。

**对照（同一 tmp 根、同 seed、4 轮）**：`memory.write` 11 条常数不变
（written 10 / deduped 1）⇒ **写入行为零改变**，只是多了一层可读账。

**契约落点**：新增 `tests/contract_experience_loop_test.py` **A–F 组 19 条**，
F 组为反证（把 `memory.search` 换成恒空 ⇒ A2「记之后不再提议它」必须转红，
否则它就是恒真断言）。探针 `scripts/probe_experience_loop.py` 同源 19/19。

---

### 102. ⛔⛔ **0 次没有一阶信息**：把零次事件分成三类，逐个注入验证

上一条的差分找出 14 个零次事件。**但它们 0 次的含义完全不同**，混在一起
就会误判 —— 上一次踩的坑正是把三者当成一类：

| 类别 | 含义 | 处置 |
|---|---|---|
| ① 参数驱动 | 没人传过参 | 传一次参就能区分好/坏 |
| ② 退避（fallback）分支 | 从没出错过 | **必须注入**：验不出来就是死代码 |
| ③ 功能路径 | 条件从未同时成立 | 用生产数据复算条件是否真的满足 |

②是最危险的：V5 的 `will_delete` 恒 0、`aging_events["pruned"]` 恒 0 都是
这一类 —— **一个静默归零的读数比没有读数更坏**，因为它持续冒充"没问题"。

**实测结果**（`scripts/audit_zero_events.py`，全部注入而非推断）：

| 事件 | 结论 |
|---|---|
| `evolution.checkpoint` / `budget_stop` | ✅ 传 `--checkpoint` / `--max-seconds` 立刻触发 ⇒ 健康，**0 次=没人用** |
| `evolution.checkpoint_failed` | ✅ 指向不可写路径 ⇒ 2 条、精确归因 `ENOENT` ⇒ **有牙** |
| `memory.pruned` | ✅ `prune --apply` ⇒ 68 条逐条留痕 ⇒ **有牙** |
| `baseline.supersede_failed` | ✅ 单元注入 ⇒ **有牙**（契约 A 组） |
| `experience.ledger_failed` | ⚠️ **结构上写不出**：用**同一条坏通道**记自己的失败 |
| `deadend.cooldown` / `world_fact.promoted` | ⚠️ 生产账本上 `_in_cooldown` 返回 `cooling=True`（streak=3 达标）⇒ **机制通**，只是没出现"达标且同轮仍被提议" |

⛔ **诚实未验证 8 个**（`world_fact.promote_failed` / `cleanup.propose_failed` /
`attribution.*` / `gate.blocked` 等）：它们的记账点都在 `_run_round` 内部，
单元级注入进不去。⛔ B 组的教训 —— 最初我在测试里替被测代码补写那条事件，
那是**测试伪造结果**。现已改回只验"异常会冒出这一层"，并在输出里标注
"此层验不到最终记账"。

**一条没修的真发现（属设计取舍，写在代码注释里了）**

同一个 capsule 的失败史被 key 的**默认值**劈开：

```
add_skill:patch:textscore|unknown              streak=15   ← 历史缺 env_pair
add_skill:patch:textscore|textscore->eventflow streak= 3   ← 读取侧只查这个
```

⇒ 15/18（**83%**）的死路证据**永久不可读**（写入点 evolution.py:1757 现在
已必带 `env_pair`，所以这是历史包袱，未来不会再产生）。
⛔ **不修**：把 `|unknown` 并入任意 env_pair = 退回注释 1755–1756 明确否决
过的设计（"缺了 env_pair ⇒ 冷却按候选全局生效 ⇒ 换环境后被误伤"）。
⇒ 取舍的代价是这批证据作废，换来的是**不会跨环境误伤**。这笔账要留下，
不要为了"数据看起来能用"把它改回去。

**契约落点**：新增 `tests/contract_fallback_reachability_test.py` A–E 组 7 条
（含 D 组反证：不注入时 failure 事件**不许**出现，否则是误报）。

**本轮两次自我纠错**（都写进记忆，别重犯）：

1. 续跑实验用 `tail[-40:]` 看 gen.probe ⇒ **把历史尾部当成本轮新增**，
   误判"streak 达标却没冷却"。精确按"续跑前行数"切分后，本轮 `gen.probe`
   只有 1 条，`patch:textscore` 本轮压根没被提议 ⇒ **没有矛盾**。
2. 看到 prune 剪掉的笔记 `access_count` 高达 1383 ⇒ 怀疑"剪枝剪掉了最有用
   的知识"。实测保留的 5 条是 1441–1604（最热），剪掉的中位数是 6 ⇒
   **策略正确，是我怀疑错了**。⛔ 可疑 ≠ 坏，先验再判。

---

## 103. 为什么「进化史上从未走过第 3 代」—— resume 的语义死锁

把生产账本 87 次 `harness.commit` 按 `parent_id` 重建血缘，分布是：

```
距种子 1 代：73 次        距种子 2 代：14 次        ★ 第 3 代及以上：0 次
```

一台自称「自演化」的系统，历史上**从未累积到第三代**。拆开是两个**彼此独立**
的原因，混在一起会看错方向：

### ① 参数语义死锁（ bug，已修 ）

旧代码 `cli.py` 里判断要不要续跑：

```python
rounds_left = cpx.rounds_total - cpx.round_no     # 两个数都来自 checkpoint
if cpx.rounds_left <= 0: return 0                 # 「已全部跑完」
```

上一次运行**必定**写到 `round_no == rounds_total` 才收尾 ⇒ `rounds_left` 恒为 0
⇒ **无论本次命令行传 `--rounds` 多少，都判「已跑完」**。
实测 `--rounds 2` 之后 `--rounds 4 --resume`、`--rounds 6 --resume`，
两次都直接 `return 0`，账本零新增。

生产侧佐证：34 次 `run_config` 里 `checkpoint` 全为 `None`、`resumed_from` 全 0
⇒ **34 次运行没有一次续跑过**，想续也续不动。

修法：抽成纯函数 `resume_window(target, done)`，语义改为
**「目标总轮数来自命令行（人的意图），checkpoint 只提供已完成到第几轮」**。
修复后实测 `resumed_from 0 → 2 → 4`，账本轮号跨进程连续。

### ② 能力饱和（**不是** bug，是设计取舍 ）

修完 resume 后重跑，代数**仍然只有 2**。因为：

```
轮1  reward 0.0 → 0.6   commit  fix_control_flow
轮2  reward 0.6 → 1.0   commit  fix_literals
轮3  no_weakness_evidence（无失败证据 ⇒ 不提议）  idle
轮4  idle_streak=2 ⇒ evolution.stopped「不是失败」
```

`tasks/` 下只有 4 个环境、每个一个 `task.py`（3–5 条 check），
两个胶囊就把 dev 集打满 ⇒ **没有失败 ⇒ 没有弱点 ⇒ 没有提议**。

⇒ **20793 行进化引擎的能力上限，被 4 个小函数锁死了。**
这条只能靠扩大任务源解决（见 `docs/VERDICT_2026-10-17.md` 的 P1），不是缺陷。

⛔ **① 和 ② 不许混为一谈**：修 ① 的价值不是让系统变强，而是让人第一次能
诚实看到 —— 天花板在世界，不在机器。在此之前，「只能进化两代」会被错读成
「机器只能消化两代」。

**契约落点**：新增 `tests/contract_resume_window_test.py` A–E 组 19 条 ——
语义 / 边界 / 脏输入 / **D 组反证**（换回事故版实现 ⇒ A 组必须转红）/
**E 组端到端**（真跑两次 CLI，断言第二次从第 2 轮开始跑）。

---

## 104. 「世界太小」不是比喻：把世界 4→10，然后被实证打脸

第 103 条的 ② 给出一句**推论**：天花板在任务世界，不在机器。推论不是事实，
r48 把它当成假设去**证伪** —— 判据是 r47 定的那一条：**账本里第一次出现第 3 代提交**。

### ① 先造世界：`scripts/worldgen.py`

手写环境写不出规模。做法是从 **Python 标准库的真实源码**里切函数，生成标准环境
（`task.py` + `tests.json`）。三道硬闸，缺一不可：

| 闸 | 判据 | 为什么必须有 |
|---|---|---|
| oracle 由**执行**得到 | 参数自动生成 → 起子进程真跑 → 记录返回值 | 人工编造的期望值会编出「永远对」的题 |
| JSON 无损 | `expect` 必须能 `json.dumps → loads` 往返且 `==` 原式 | 沙箱只传 JSON；float/bytes 会静默变形 |
| **F2P 必须能打破它** | 对源码做变异，至少 1 条 check 必须由绿转红 | 打不破的题是**恒绿题**，进套件只会稀释判别力 |

结果：**新增 6 个环境**（`doctest` / `editor` / `encoder` / `shlex` / `_writer` /
`chaos`），世界 **4 → 10**；54 次变异尝试只有 **15 个**通过 F2P ⇒ **39 个被诚实拒绝**
（拒绝是产出，不是失败 —— 留着它们就是往判据里掺水）。

⛔ 两个坑都是真踩过的：切片把 header 里的 `import fcntl` 一起留下 ⇒ 落在
`_AUDIT_DENY_MODULES` 里 ⇒ 沙箱 `PermissionError`，而探针单独跑是 8/8 全绿
（**两个证人不一致时，别急着判「不可用」，先找差异源**）；把**局部变量**当成外部
符号 ⇒ 11 个 stdlib 模块全被判「闭包不自包含」⇒ 加了 `_local_bound()` 才通。

### ② 顺手补了第 4 个变异维度，以及**它对称的修法**

`string`（交换字符串常量）是新的变异轴。⛔ 按第 43 条，**变异与修法必须成对出现**：
只加变异不加 `revert_strings` ⇒ 造出来的是「谁也修不好」的题 ⇒ Δ 恒 0 ⇒ 注水。
实测：`revert_strings` 3/3 修好，另外三个通用修法在同样的题上 **0.00**（正交）。

⛔⛔ `string` **默认关闭**：变异器的 `which` 是全局 DFS 序号，默认算子多一个 ⇒
编号整体漂移 ⇒ 历史基线不可比。显式 `--kinds …,string` 是**新实验口径**，
契约 A2 钉的就是这条边界（不许拿它和历史读数放一张表上比）。

### ③ 实验矩阵（同 seed 0、8 轮、group 3、max-tasks 4；只有最后一行改采样量）

| # | 口径 | envs | depth | kinds | commit | 距种子代数 | 停机 |
|---|---|---|---|---|---|---|---|
| 基线 | 第 103 条原状 | 4 | 1 | 默认 3 | 2 | 2 | `no_weakness_evidence` |
| **A** | **只扩世界** | **10** | 1 | 默认 3 | 2 | **2** | `no_weakness_evidence`（r4） |
| **B** | 只加 depth | 10 | **2** | 默认 3 | 2 | **2** | `no_weakness_evidence`（r4） |
| **C** | 只加全算子 | 10 | 1 | **6** | **1** | **1** | `saturated:stagnated`（dev 3/4、held 1） |
| **D** | depth + 全算子 | 10 | **2** | **6** | **1** | **1** | `saturated:stagnated`（dev **14/15**、held 1） |
| **E** | 上面全要 **+ 采样 12** | 10 | 1 | 6 | **3** | **★ 3** | `no_candidates`（r7） |

### ④ 假设被证伪：**光把世界变大，一代都没多**

A 组是最直接的那一刀：世界 4 → 10，代数**仍然只有 2**，round 4 就
`no_weakness_evidence` 停机。⇒ **「世界小 ⇒ 只有两代」这个因果不成立**，
或者说得更准：**世界小是必要条件，不是充分条件**。

C/D 组是反向证据，同样重要：只加算子（不加采样）反而**退到 1 代**，
D 组发展集 14/15 快满了、held-out 只过 1 ⇒ 判据自己报的是
「任务分布或合成器不够」，而不是「能力到顶」。⇒ 题变多变难，但**采不到**那些题，
等于没变。

### ⑤ 真配方：**世界 × 变异维度 × 采样量，三者同时到位**

只有 E 组走通。三次提交的 diff 是干净的证据 —— 三个**正交**维度靠第 41 条那条
**有序链**叠起来了：

```
r1  null                                     → fix_control_flow     reward 0     → 0.4286
r3  [fix_control_flow]                       → + fix_boolops        reward 0.4286 → 0.5714
r5  [fix_control_flow, fix_boolops]          → + fix_strings        reward 0.5714 → 0.7143
```

```
★ 代数分布（距种子）: {1: 1, 2: 1, 3: 1}
停机: evolution.stopped reason=no_candidates（能力侧与清理侧都没产出候选）@ round 7
      ⛔ 这是「没空间了」，不是失败（第 24 条的四态分得开）
```

⇒ **V6 历史上第一次出现第 3 代**。非回归闸 11 次裁决 `deltas` 全 0 ⇒ 三代叠加
没有打掉任何一条既有题 —— 是**叠上去**的，不是**换掉**的。

⛔ 但必须诚实标注：这条链只在 E 组口径下出现，**默认口径仍是 4 环境**。
所以 `run_config` 新增 `n_envs` / `envs` / `world` 三个字段，让每一次运行的
世界规模都**写在账本里** —— 否则「两代」这个读数会再次被错读成机器的问题。

### ⑥ 诚实未做 / 已知取舍

- **`expect` 是表征（characterization），不是规格**：oracle 来自被测函数**当前**的
  行为。若 stdlib 那个函数本身有错，我们把它固化成了「正确」。这是刻意的取舍 ——
  换规格就要有人写规格，那就回到手写环境的老路。
- **纯度是启发式**（IO 黑名单），不是证明。
- **6 个**来自 stdlib 全量扫描：绝大多数候选因跨模块引用 / 依赖 IO / 无法被 F2P
  打破而落选。**世界 10 仍然很小**，只是比 4 大。
- 第 102 条里那批「诚实未验证」的零次事件（`world_fact.promoted` /
  `attribution.*` / `gate.blocked` 等）**本轮仍未验证** —— 它们需要单元级注入
  进不去的路径，不因为世界变大就自动解决。

**契约落点**：新增 `tests/contract_worldgen_test.py` **A–F 组 14 条**
（A 默认算子不变号 / B 可修 / C 正交 / **D 反证** / E 切片纪律 / F 环境发现顺序稳定）。

---

## 105. ⛔⛔ **「世界大小」会撒谎：题源强度才是读数 —— 又两个假设被证伪**

第 104 条把世界 4 → 10。本轮（r49）去量**每个环境到底能贡献几条题**，
结果数字很难看，而且**连续推翻了我自己的两个假设**。

### ① 第一个被证伪的：我以为是「判据选得不好」

按算子逐个量下来（`scripts/worldgen.py` 的 F2P 阶段）：

| env | 变异成功 | **真能打红判据的变异体** | 候选判据 |
|---|---|---|---|
| doctest（637 行！） | 6/8 | **1** | 18 |
| editor | 8/8 | **0** | 12 |
| encoder | 8/8 | **0** | 12 |
| shlex | 7/8 | **1** | 12 |
| chaos（对照，人造） | 6/6 | **6** | 15 |

我断定是「判据没按杀伤力选过」，于是写了变异杀伤导向的选择器
（`--pick kill`：贪心选能杀死最多变异体的判据）。**方向错了。**

⛔ 打脸的证据很简单：把候选池从 6 条放宽到全部 18 条，有效变异体**还是 1**。
⇒ 多给判据没用，问题不在判据侧。

（这个选择器后来留下了 —— 它是对的，只是当时不是瓶颈。契约 H 组反证它有牙：
无矩阵时覆盖 0 个变异体，有矩阵时覆盖 3 个。）

### ② 真主杠杆：**变异采样量**（`which` 的上限）

变异体是按 `which=0,1,2…` 顺序取的，默认只取到 7。而这些变异点大多落在
**没有判据执行到的分支**上。把上限扩到 63：

| env | which 0..7 | **which 0..63** | 变异点总数 |
|---|---|---|---|
| doctest | 1 | **3** | 48 |
| encoder | 0 | **6** | 36 |
| shlex | 1 | **5** | 52 |
| editor | 0 | **0** ← 素材本身不合格 | 39 |

⇒ **有效变异体 0→6 / 1→5 / 1→3**。同时 `editor` 露馅了：39 个变异点、
0 个有杀伤力，它那「1/8 的产出」来自**变异后跑不完**（不是行为变了）。

于是加了 **题源强度闸**：`--min-lethal 2`，有效变异体不够的直接弃。
宁可世界小一点，也不要虚胖。

### ③ 落地结果：题量 3.6 倍，世界 10 → 14

用新口径（`--mutations 32 --pick kill --min-lethal 2`）重扫标准库：

| | 旧口径（6 env） | **新口径（10 env）** |
|---|---|---|
| 判据合计 | 44 | **107** |
| **有效变异体** | **15** / 54 次尝试 | **54** / 198 次尝试 |
| 单环境最弱 | 1 | **2**（全部过闸） |

淘汰 `doctest` / `editor`，新增 `core`(9) / `token`(4) / `textwrap`(4) /
`_inspect`(5) / `_parser`(4) / `utils`(2)。

### ④ 第二个被证伪的：**题源强度提上去，代数没变**

终极判据是「账本里第 3 代」。新世界（14 环境、题源强度 3.6×）重跑
r48 那个成功口径：

```
r1 fix_control_flow  0      → 0.4286
r3 + fix_boolops     0.4286 → 0.5714
r5 + fix_strings     0.5714 → 0.7143     ★ 3 代 —— 与旧世界**完全一样**
停机 no_candidates @ r7
```

**第 3 代重现了（不是偶然），但没有第 4 代。** ⇒ 题源强度**不是**当前瓶颈。

换 dev/held-out 配对（r47 判决书的 P2）更差：`--dev-env core --heldout chaos`
⇒ 只有 **2 代**，round 4 就 `no_weakness_evidence` 停机（core 的题被两个
修法就打满了）。⇒ 配对也不是瓶颈。

### ⑤ 那瓶颈在哪：提议空间的**正交维度数**

三个观察合起来指向同一处：

```
r5 之后 no_candidates（能力侧与清理侧都没产出候选）
⇒ 四个通用修法里装了三个，第四个（fix_literals）没赢过基线
⇒ 提议器没东西可提了
```

⛔ 顺手查了纪律 32 的**对称面**：有 6 个变异算子却只有 4 个修法，
`unaryop` 是孤儿 ⇒ 去验它 ⇒ **10 个环境里 unaryop 变异点 0 个，一条题都造不出**
⇒ 这条也死了（第三次证伪）。

⇒ **代数上限 = 提议器能产出的「有效且彼此正交」的候选数。**
真代码里的下一批候选维度（实测节点数）：下标/切片（core 9 / scheduler 13 /
utils 12 / eventflow 12）、调用（shlex 64 / scheduler 25）。
⛔ 按第 32 条，加维度必须**变异算子与对称修法成对**加，否则又是注水题源。

**契约落点**：`tests/contract_worldgen_test.py` 新增 **G/H 组 8 条**
（G1–G4 题源强度与主杠杆 / G5–G6 判据选择 / **H1–H2 反证**）。

---

### 106. 「题量」也会撒谎：打红原因三态分账 + 一个安静失效的算子（2026-10-17）

第 105 条把「世界大小」换成「题量」，第 106 条发现**题量自己也会撒谎**，顺带
挖出一个**安静失效了整整一轮**的算子。

#### ① `valid` 只数「测试红了」，不区分**为什么红**

给 runner 加了一个由**产出方**写死的字段 `why`（`mismatch` / `raise` /
`import`），下游归一成三态（⛔ 不许靠解析 evidence 文案去猜 —— 那是两套
逻辑，文案一改分类就静默错位，与 BFS/DFS 错位同一个病）：

| 态 | 含义 | 含金量 |
|---|---|---|
| `behavior` | 函数跑完了，但**返回值变了** | 真 bug |
| `crash` | 调用抛异常 / 源码导入就炸 | **崩了**，不是行为变化 |
| `unknown` | 装置自己出问题（超时 / rc≠0） | 单独记账，**不许并入** |

崩溃题任何「把源码改回接近基线」的修法都能顺手修好，甚至恒等变换都能在别的
维度上蒙对 ⇒ **账面多了题，reward 里看不见**。实测：

```
env           valid  behavior  crash  含金量
eventflow        19         9     10    47%   ← 默认 dev 环境之一
utils             2         0      2     0%
shlex             3         1      1     33%
合计             122        92     29    75%
```

#### ② 立竿见影的后果：**r48 那个「第 3 代」含崩溃题的贡献**

同口径（14 环境 / 全算子 / max-tasks 12 / seed 0）单变量对照：

| 口径 | 提交代数 | 能力链 | reward |
|---|---|---|---|
| 不过滤（含崩溃题） | **3 代** | control_flow → **boolops** → strings | 0.4286 → 0.5714 → 0.7143 |
| `--require-behavior` | **2 代** | control_flow → **literals** | 0.5 → **0.6667** |

⇒ 过滤后**退化成 2 代**，而且**能力链都换了**。崩溃题影响的不只是代数，
还有**系统学到的是什么**。⛔ 默认**不过滤**（`--require-behavior` 显式开
才是新口径），历史读数没被动过。

#### ③ 一个**安静失效**的算子：工具坏了被读成「世界里没有」

第 105 条判定「10 个环境里 unaryop 变异点 0 个 ⇒ 这条维度是死路」。**那是
误判。** 真因：

```
ast.UnaryOp._fields 在 Python 3.12 起从 ('op', 'value') 改成 ('op', 'operand')
⇒ 原代码 `return node.value` 在 3.13 上**必抛** AttributeError
⇒ 被 synthesize_tasks 的 note_error 记成「合成失败」
⇒ 账面看到的是「这个环境造不出 unaryop 题」
```

它不报错、不崩，只是让一个维度安静地消失，而所有下游读数看起来都像事实。
修好（兼容 `operand` / `value` 两个字段名）后，**单维度就能造出 14 条题**
（7 条真行为变化）。

> ⛔ **一个维度产出恒为 0 时，先怀疑工具，再怀疑世界。**
> 这类失效是最贵的一种：它不会红，只会让结论安静地错。

#### ④ 第五个正交维度 `revert_unaryops`（变异与修法成对）

⛔ 它**不能**沿用前四维修法的「按遍历序对齐常量」写法：`unaryop` 变异是
**删除节点**（`not x` → `x`）⇒ broken 树的 UnaryOp 少一个 ⇒ 按序号对齐会
**整体错位**（每删一个 not，后面全部前移）⇒ 修法把本来正确的节点改坏。
⇒ 改用**同位置递归**：baseline 在该位置是 UnaryOp 而 broken 不是 ⇒ 包回一层。

真实环境实测（14 条题）：**14/14 被它修好，其余四个修法 0/14**（连改动都没有）
⇒ 可逆 + 正交都成立。

#### ⑤ 但装上第五维，代数**仍是 3**

同口径单变量对照（唯一变量 = unaryop 修好 + `fix_unaryops` 入池）：

```
r49 口径（unaryop 坏）  ⇒ 3 代  control_flow → boolops → strings
r50 口径（第五维装上）  ⇒ 3 代  同一条链，fix_unaryops 没被选进去
```

账本里看得到它为什么没赢：`experience.propose` 第 5 次起
`skipped_sample=["add_skill:fix_literals", "add_skill:fix_unaryops"]`
⇒ **它被提名过，但没赢过闸**。根因取证：

```
实际 dev 采样（max_n=12）下，unaryop 题 = 0 条（每个环境都是 0）
```

`which` 是**全局 DFS 序号**，前 12 个位置被 compare/binop/constant/boolop/
string 占满 ⇒ unaryop 永远轮不到。（第 ③ 步那 14 条是 `--kinds unaryop`
**单独**跑出来的。）⇒ 与第 105 条那个「变异采样量」主杠杆是**同一个病**。

⇒ 下一步的方向因此是**按维度均衡采样**（而不是继续加维度）：
每个维度各采 n 条，而不是按全局序号取前 n 个。⛔ 这会改变 `which` 语义，
必须作为新口径显式开启。

**契约落点**：`tests/contract_task_quality_test.py`（新）**I–N 组 31 条** ——
I 组三态归一 / J 组分账闭合 / K 组 `require_behavior` / **L 组反证**（把分类
函数改成恒返回 behavior ⇒ 放行 6 条 vs 正常 1 条，闸有牙）/ M 组默认口径
不变 / **N 组钉住 unaryop 不再安静失效** + 第五维可逆与正交。

**验收**：见本轮提交说明。观测层改动（打红原因分账）已举证**业务行为零
影响**：8 个环境的 `task_id` 集合、`fail_to_pass`、各项计数**全部相同**。

---

### 107. 采样口径也会撒谎：按维度均衡采样（2026-10-17）

第 106 条结尾留下的缺口是：**第五维修好了、能单独造出 14 条题，但实际采样
里一条都进不来**。这一轮把采样修了，顺带**第三次踩到"量具自己撒谎"**，最后
**证伪了「题量涨 ⇒ 代数涨」这个假设**。

#### ① 根因：`which` 是全局 DFS 序号，不是「第 n 个某维度的点」

`_Mutator` 遍历时遇到的第 i 个可变异点（**不分种类**）就是 `which=i`。于是
AST 里数量最多的那种算子会把前 N 个序号**全部占满**，`max_n=12` 的采样窗口
里后加的维度永远轮不到。

按维度轮流取点（`balanced_which_order`，round-robin）后的实测（14 环境 /
全算子 / `max_n=12`，**尝试次数完全相同**）：

```
              题量   binop  compare  constant  string  boolop  unaryop
顺序采样        59       8       12        17      19       2        1
均衡采样        81      20       18        16       7       9       11
```

⇒ 题量 +37%，**最稀缺的两个维度翻了 5–11 倍**。dev 环境（textscore）从
「3 条全是 compare」变成「6 条 / 3 个维度」；顺序采样下 **0 题** 的 `utils`
也能出题了。

#### ② 量具自己也在撒谎（第 106 条第 ③ 点，第三次命中）

第一版探针用「逐个 `mutate_source(which=i)` 直到抛异常」来枚举点位。但那个
异常有**两种**完全不同的含义：

```
(a) which 超出点位总数            ⇒ 真结束了
(b) 点位存在但变不动              ⇒ 空串没有字符串变体 / `is`、`in`
                                     不在 _FLIP_OPS 里
```

一遇异常就 `break` ⇒ 把 (b) 读成 (a) ⇒ **unaryop 点位从 15 读成 2**、
boolop 从 17 读成 2 ⇒ 均衡采样的底数从一开始就是错的。

⇒ 修法：枚举走**被测对象的同一份遍历** —— `_Mutator(which=-1)` 探针模式
（永不命中 ⇒ 遍历完整棵树 ⇒ `site_kinds` 拿到全部点位）。契约 S1 组逐个
`which` 反查，证明它与真实变异**同源**。

#### ③ 落点（⛔ 默认关闭，且**不动冻结套件**）

| 位置 | 改动 |
|---|---|
| `aether/environment.py` | `mutation_sites()`（同源枚举）+ `balanced_which_order()`（轮流）+ `synthesize_tasks(balanced=)` |
| `SynthesisReport` | 新增 `sampling` / `sites_by_kind` / `chosen_by_kind`（题量读数必须带口径） |
| `aether/cli.py` | `evolve --balanced`、`synth --balanced`，`balanced` 进 `run_config` |
| `scripts/worldgen.py` | `--balanced`（影响 `--min-lethal` 的含义 ⇒ 新口径，不与旧表并排看） |

⛔ `balanced` **刻意不作用于冻结套件**：那是基线锚点，非回归闸的判据集不能
随采样实验漂移。本轮唯一变量是 dev / held-out 的取点顺序。

#### ④ 决定性实验：题量涨了，**代数反而降了**

四格交叉表（6 轮 / 14 环境 / 全算子 / `max-tasks 12` / seed 0；每组一个
独立 root，**初始状态完全相同** —— 含同一份 `memory.json`，否则记忆会
跨运行污染对照）：

| 口径 | dev 题 | easy/hard | 提交代数 | reward 轨迹 |
|---|---|---|---|---|
| depth1 / 顺序（现状） | 3 | 3 / 5 | **3 代** | 0 → 0.375 → 0.5 → 0.625 |
| depth1 / 均衡 | 6 | 3 / 3 | **2 代** | 0 → 0.5 → **0.8333** |
| depth2 / 顺序 | 11 | 18 / 5 | **3 代** | 0 → 0.78 → 0.83 → **0.87** |
| depth2 / 均衡（修前） | 11 | **0 / 26** | **0 代** | 恒 0（死锁） |
| depth2 / 均衡（修后） | 11+6 | 3 / 29 | 1 代 | 0 → 0.625 |

⇒ **「题量 ↑ ⇒ 代数 ↑」被证伪。** 一次提交能吃下更多题 ⇒ 剩余弱点更少 ⇒
更快撞到 `no_candidates`。代数由**剩余能力缺口的个数**决定，不由题量决定。

#### ⑤ 顺带撞到的下一个天花板：**难度层死锁**，以及它的出口

`depth2 + 均衡` 是四格里唯一真正产出**跨维度叠加题**的组合（26 条**全 hard**
—— 这正是 r48 起一直想要的"能检验叠加"的题）。但它立刻卡死：

```
dev 集 26 条全是 hard，held-out 有 easy 层
⇒ 泛化闸：「dev 没有该层 ⇒ 无从对照」⇒ inconclusive
⇒ 6 轮 0 提交，而 dev_gain 明明是 +0.69
```

⛔ 闸的行为是**对的**（fail-closed），但系统因此**没有任何出口**：
「明明有增益却永不提交」与「候选不好」长得一模一样。而当时的补采样
（`grow_for_difficulty`）只会加大 `max_n` —— 加大 n 补不出**这个口径根本
造不出**的层。

⇒ 出口：**换变异深度补层**（缺层且 `depth≥2` ⇒ 降级用单点题补 easy 层，
单点题 = easy）。修后 `n_added=6`、easy 层出现、`spread=True`，轮 1 即提交
`fix_boolops`（+0.625）。⛔ 只在「缺层 且 depth≥2」触发 ⇒ 默认口径零影响。

**契约落点**：`tests/contract_sampling_test.py`（新）**S1–S6 组 36 条** ——
S1 同源（逐 `which` 反查，另写枚举必错位）/ S2 轮流定义（长度不变、公平性、
确定性）/ **S3 默认路径零影响**（给 `mutation_sites` 装炸弹，默认调用不许
炸到）/ S4 真实环境有牙（**反证：把均衡退化成顺序 ⇒ 维度数回落**）/
S5 口径进报告与账本 / **S6 降级补层的出口不是空的**（实测 depth=1 能采到
easy 层）。

#### ⑥ 全量回归当场抓到的一条**真回归**（r50 引入，本轮修）

跑全量时监督器报 `REGRESSION_DETECTED`：

```
@5460 add_skill:fix_unaryops: frozen::_writer: 1→0
       (AttributeError: 'NoneType' object has no attribute '_fields')
```

r50 的 `revert_unaryops` 用"沿两棵树同一条路径递归对齐"，而 AST 的**列表
字段**里合法地含 `None`（实测 `ast.arguments.kw_defaults == [None]`）⇒
`gn._fields` 崩 ⇒ 修法抛异常 ⇒ 冻结任务从通过变不通过。

⛔ 这条值得一提的不是 bug 本身，而是**它是怎么被发现的**：全量回归 + 监督器
抓到的（闸在工作），不是人眼看到的。⇒ 修法（None 守卫，fail-closed）+
契约 N7/N8 钉住（触发条件真实存在 + 该环境每条题都不抛异常）。

⛔ 顺带修了契约 **E4 的"用错闸"**：它拿"绕过闸"这**一种** critical 的条数
去比统计里的**全部** critical ⇒ 只要出现别类型的 critical 就红 ⇒ 归错因。
改成逐条数所有 critical 行（第 9 条：用错闸和闸太严看起来一模一样）。

---

### 108. 「同层对照」的层没有同**样本量**：0/1 与 4/9 不可判别（2026-10-17）

承接第 107 条结尾留下的天花板：`depth2 + 均衡` 修完死锁之后，轮 2–5 **全部**
判 `partial`，理由一字不差：

```
总体 held-out +0.3000，但 ['hard+0.0000'] 未涨，
且发展集同层有增益（{'hard': 0.1379}）⇒ 挑食，不提交
```

#### ① 先证伪：是不是「dev 的 hard 与 held-out 的 hard 不是同一层」？

`hard` 的定义是「通用修法修不好」（`GENERIC_REPAIRS` 只含
`revert_control_flow`）⇒ `hard` 是个**大杂烩**，把五个互不相干的维度装进
同一个桶。于是假设：两个 hard 桶里装的**不是同一批维度** ⇒ "同层对照"
从根上就不可比。

新探针 `scripts/probe_level_alignment.py` 用**组合签名**（修好该题所需的
**最小**技能组合 —— 单修法签名会低估链条能力）实测：

```
dev hard（29 条）  20×boolops  4×boolops+control_flow  2×boolops+literals
                    1×boolops+strings  1×boolops+unaryops  1×unaryops
ho  hard（ 7 条）   6×boolops  1×unaryops
```

⇒ **假设被证伪**：两侧 hard 桶的维度是**对齐的**（ho 的 2 种签名 dev 全有）。
顺带也排除了"闸恒红"：31 个修法子集里 **28 个判 `generalize`**、3 个
`no_gain`，**没有一个是 `partial`**。

#### ② 真根因：分母不一样大

轮 1 提交 `fix_boolops` 之后，held-out 的 hard 层 **7 条里已被修好 6 条** ⇒
**只剩 1 条**还能涨；而发展集同层还剩 9 条。于是同一个候选：

```
dev hard  修好 4 / 9  ⇒ +0.1379
ho  hard  修好 0 / 1  ⇒ +0.0000
⇒ 判据："dev 涨了、ho 没涨 ⇒ 挑食"
```

**0/1 与 4/9 在统计上完全无法区分。** 分母是 1 的时候，"没涨"根本不是
证据 —— 那不是挑食，是**不可判别**（第 11 条：不可判别 ≠ 有罪）。

⇒ 修法：分层裁决新增**层内可提升空间**门槛（`min_level_headroom`，默认 3）。
某层基线未通过的题少于 3 ⇒ 该层**不进 `lagging`**（不作反证）。
⛔ 这不是放宽判据：有样本的层**一字未改**（契约 G2 守着"可提升空间 = 3
仍判 partial"）；⛔ 但放行的同时**必须点名**（契约 G5b），否则"样本不足就
跳过"会变成一条暗门。

#### ③ 决定性实验（同口径、同 seed、同初始状态，唯一变量 = 这个判据）

| 口径 | 提交代数 | reward 轨迹 | 轮 2 的裁决 |
|---|---|---|---|
| 修前 | 1 代 | 0 → 0.625 | `partial`（挑食，连判 4 轮） |
| 修后 | **2 代** | 0 → 0.625 → **0.8438** | `generalize`，并点名「hard 层只有 1 条可提升题 ⇒ 样本不足，未计入裁决（要补题，不是放宽判据）」 |

⇒ **代数 1 → 2**，reward 天花板 0.625 → 0.8438。连续 4 轮的假"挑食"消失。

#### ④ 下一个天花板（诚实）：held-out 太小

轮 4–6 判 `inconclusive`，理由是另一条新分支：

```
held-out **每层**的可提升空间都不足 3 条（['easy(可提升空间 0 条)']）
⇒ 这次裁决没有任何一层的证据可用 ⇒ 按拦截处理
```

轮 2 之后 held-out 基线已到 0.90（10 题里 9 题通过）⇒ **它已经没有判别力了**。
这是 fail-closed 的正确行为，出路是**加大 held-out**（`--max-tasks` 或换
环境配对），不是放宽判据。⛔ 与第 37 条同源：**规模会撒谎，要配"强度"
伴生读数** —— 这里"规模"是 held-out 题数，"强度"是每层还剩几条能涨。

#### ⑤ 顺带撞到：**候选也会挤压**（与第 43 条同构）

修 `gate_tries`（被拦 ⇒ 同轮按**发展集**排序试下一个，H1 一条没动）之后
实测：`--gate-tries 3` 与 `1` 的轮次**逐字相同**，因为队列恒为 1 ——

```
轮2 候选：control_flow 0.844(z=+1.67) | literals 0.688(z=-0.19) | strings 0.656(z=-0.56)
          ⇒ 只有 z>0 的那个过 advantage ⇒ 队列长度 1
```

⇒ 两把挤压叠在一起：`advantage` 的 z-score 把第二三名判成不合格，**加上**
提议器按固定顺序取「链上还没有的技能」（`fix_unaryops` 永远排第 5 ⇒ 6 轮里
一次都没被提过）。这与第 43 条那个「`which` 全局序号把后加维度挤掉」
**完全同构** —— 不是巧合，是"固定顺序 + 固定配额"这一类结构的通病。

⛔ `gate_tries` 的机制已落地且默认 1（与历史逐字同口径），但在当前口径下
是空转 —— 这一点如实记录，不宣称它带来了提升。

#### ⑥ 探针自己连栽 5 个跟头（同源纪律，值得单列）

同一个探针跑出全 0 时，原因**不是题太难**，是探针自己没跑起来：

1. `Harness(harness_id=...)` —— `harness_id` 是 **property**（内容寻址），不是构造参数；
2. 只给 `skills` ⇒ **L2 工具为空** ⇒ 修法不可达 ⇒ 全 0；
3. 不给 `routing` ⇒ **L1 报"没有可达路由"** ⇒ 全 0；
4. 定点技能写成 `patch::textscore`（生产是 `patch:<env>`，单冒号）⇒ 反证组根本没生效；
5. 漏了 `grow_for_difficulty` ⇒ 题数对不上（17 vs 32）。

⇒ 每一次都长得像"题太难 / 闸没牙"。**第 11 条（没跑起来 ≠ 没通过）在这里
命中了五次。**

**契约落点**：`tests/contract_generalization_test.py` 新增 **G 组 10 条 +
H 组 8 条** —— G1 样本不足不判挑食 / G2 反证（空间够 ⇒ 仍判挑食，证明不是
放宽）/ G3 门槛可回退 / G5 **r51 轮 2 的真实形态**（部分层不足 ⇒ 放行但点名）
/ H1–H8（默认=现状、同轮试下一个、提交的是真泛化那个、队列顺序来自发展集、
每个候选都记 `gen.probe`、反证）。

⛔ 改判据后**重审了对照组**（第 50 条）：默认门槛 3 让既有 E2
（`contract_generalization_test`）与 D1/H5（`contract_difficulty_test`）当场
转 `inconclusive` —— 那不是回归，是**对照组自己样本不足**（它们的 hard 层只有
2 条题）⇒ 把两处 fixture 的层都扩到 3 条（让它们继续考"挑食"），
「样本不足不判挑食」交给 G 组单独守。

**验收**：全量 **56 份契约 / 58 次执行，pass=58 fail=0**。

---

### 109. 闸给了正确的建议，但没人去执行（2026-10-18）

第 108 条修完「层内可提升空间不足 ⇒ 不作反证」之后，暴露出下一个天花板，
而且它长得很特别：**系统自己把出路写在了裁决理由里，却没有那条出路**。

#### ① 现象：三轮逐字重复

```
轮2/3/4（完全相同）提名 → fix_literals / fix_boolops / fix_strings
轮2/3/4（完全相同）裁决 → add_skill:fix_literals rew=1.0 adv=+1.73
                          inconclusive: held-out **每层**的可提升空间都不足
                          3 条（['easy(可提升空间 0 条)']）⇒ 按拦截处理。
                          出路：补 held-out 的题数，不是放宽判据
```

发展集上摆着 **+0.4 的增益**（0.6 → 1.0），三轮里系统做的事一模一样：
提名同三个候选、跑同一套评估、拿到同一个裁决。唯一的变化是账本多了三条
相同的事件。⛔ 这不是"闸在工作"，是**闸说对了但没人去做**。

#### ② 为什么补采样必须放在**循环内**，不能建卷时做一次

`headroom` 的定义是「**基线**还没修好几条」⇒ 它随能力提升而**缩小**
（实测：轮 1 装上 `fix_control_flow` 之后，held-out 的 easy 层空间立刻
从 N 变成 0）。建卷时用种子基线量 ⇒ 基线最弱 ⇒ headroom 最大 ⇒ 永远达标
⇒ 这个读数毫无意义。

⇒ **尺子要跟着被测对象长**。这与第 42 条「基线随 best 升级才有判别力」
是对称的两件事：那边长的是**基线**，这边长的是**卷子**。

#### ③ 落点

| 位置 | 改动 |
|---|---|
| `aether/generalization.py` | `ProbeResult.headroom` / `.thin` 升为**结构化字段**（此前只活在用 `reason` 文案里）；新增 `headroom_of()` / `ensure_headroom()` |
| `aether/evolution.py` | `EvolutionConfig.ho_grow`（**默认 False**）；第 1.5 步体检（在基线评估**之后**、提议**之前**）⇒ 记账 `heldout.grow` |
| `aether/cli.py` | `evolve --ho-grow` / `--ho-grow-max-n` / `--ho-grow-max-tasks`；`ho_grow` 进 `run_config` |
| `scripts/probe_candidate_squeeze.py` | 候选挤压 + 判别力体检，`--compare` 跑决定性对照 |
| `tests/contract_ho_growth_test.py` | **K 组 25 条**（默认关 / 结构化 / 同源 / 不优待 / 三种失败可见 / 有牙性） |

⛔ 补题的筛选判据是「**当前基线**做不对」⇒ 它是**基线**的属性，不是候选的
属性 ⇒ 不看候选 ⇒ **不给任何候选优待**（与 dev 侧 `grow_for_difficulty`
同形态：那边补的是"层"，这边补的是"空间"）。H1 一条没动：补出来的题不进
发展集、不进排序、不进 `group_relative`。

⛔ 两个函数（`grow_fn` / `difficulty_fn`）**由 CLI 注入**而不是闸自己 import：
合成口径（depth / kinds / balanced）是**实验变量**，只有命令行知道这次跑的是
什么口径。闸自己 import 一份 ⇒ 补出来的题与本次实验**不同源** ⇒ "补采样"
变成悄悄换了一把尺子。

#### ④ 决定性实验（同 seed / 同初始状态，唯一变量 = `--ho-grow`）

| 口径 | 提交代数 | reward 轨迹 |
|---|---|---|
| 关（现状） | 1 代 | 0 → 0.6 → 0.6 → 0.6（后三轮逐字重复） |
| **开** | **2 代** | 0 → 0.6 → **1.0** |

体检读数（开了之后第一次能看见"卷子还剩多少判别力"）：

```
轮1 headroom {'easy':3,'hard':2} → 补 4 条 → {'easy':3,'hard':6}
轮2 headroom {'easy':0,'hard':6}（easy 已穷尽，如实记「这是卷子的上限，
     不是候选的错」）⇒ hard 有 6 条空间 ⇒ generalize ⇒ 提交
```

#### ⑤ 顺带量到的另一件事：**候选挤压**（与第 43 条同构）

同一个探针还量出：提议器按 `dict` 固定顺序取「链上还没有的技能」的前 3 个
⇒ 6 轮里 `fix_unaryops` 与 `patch:textscore` **一次都没被提名**。这与第 43 条
那个「`which` 全局序号把后加维度挤掉」完全同构 —— 不是巧合，是
"**固定顺序 + 固定配额**"这一类结构的通病。

⛔ 这一条**本轮没修**：因为在当前口径下它并不造成损失（没被提名的两个技能
在 dev 上 gain=0）。它先如实记录，等提名真的成为瓶颈再动 —— 第 30 条说
"卡住时先怀疑采样维度"，而这里采样维度（提名）不是当前瓶颈，**判别力**才是。

> ⚠️ **r54 更正（2026-10-18）**：上面这段的**结论是错的**，它是口径产物。
> 该读数来自 3 维小口径（`compare,binop,constant`），其中根本没有 unaryop 题
> ⇒ `fix_unaryops` 无从涨起。换到全 5 维 + balanced 口径实测：**「从未被提名
> = 无」，6 个技能全部被提过名**（`fix_unaryops` 1 次、`patch:textscore` 2 次），
> 提交 3 代、reward 0 → 0.381 → 0.5714 → 0.6667。
> ⛔ 教训（第 24 条第五次命中）：「gain=0」与「**从没被测过**」在账本里长得
> 一模一样。判"它不是瓶颈"之前，先证明"它在有它题的口径下被测过"。

**验收**：全量 **57 份契约 / 59 次执行，pass=59 fail=0**。

⛔ 契约 K 组第一版自己抓到自己两条假绿灯（第 8 条「恒真断言是绿的」）：
① K6 原本写成 `ck(..., True)` ⇒ 改成进程内最小场景，**同一道闸 + 同一个
候选**，只变"卷子补没补" ⇒ 裁决必须从 `inconclusive` 翻成 `generalize`；
② K5.9 的反证 fixture 用了猜的 id（`new::8::k`，实际产出是 `new::12::k`）
⇒ 断言测的是"补进去了"而不是"被拒了"。而且补采样重试会**换一批 id**（n 翻倍）
⇒ 要测"被拒"必须用每次返回同一批 id 的 `grow_fn`。

---

### 110. 拦截必须可复核 —— overfit 不许在零信息下判决（2026-10-18）

第 109 条把"卷子随基线长"补上之后，全口径（14 环境 / depth2 / balanced /
ho-grow / 全 5 维 / 6 轮）跑到 3 代、reward 0 → 0.381 → 0.5714 → 0.6667。
轮 5 出现一次 `overfit` 拦截，它的裁决读数是：

```
轮5  overfit  ho={'easy': 0.0, 'hard': 0.0}
              dev={}                     ← 空
              headroom={}                ← 空（体检实测是 {'easy': 6, 'hard': 0}）
```

#### ① 判据在临界点**不连续**

同一个候选，如果 held-out 总体增益是 **+0.01** 而不是 **0.00**，就会走
`partial` 分支，那份裁决里 `ho` / `dev` / `headroom` / `thin` **四个字段全在**。

⇒ 差 0.01 的浮点，决定了这个候选是享受完整同层对照，还是被零信息判决。

#### ② 真根因：不是判据错，是**观测被丢弃**

`evolution.py` 明明把 `dev_by_difficulty` 一路传进了闸
（`probe(dev_by_difficulty=cand.dev_by_difficulty)`），而 `overfit` 分支构造
`ProbeResult` 时只带了 `by_difficulty`，**`headroom` / `thin` /
`dev_by_difficulty` 一个都没填** —— 因为它在任何分层逻辑**之前**就早退了。

#### ③ ⛔⛔ 补齐观测后，第一件事是**证伪自己的假设**

我原本准备改判据（把「ho 该层已饱和」的情况从 `overfit` 降级为
`inconclusive`）。字段补齐后重跑，轮 5 的真实读数是：

```
dev={'hard': 0.2222, 'easy': 1.0}    headroom={'easy': 6, 'hard': 0}
```

⇒ 发展集 easy 层**涨满 1.0**，held-out easy 层**有 6 条可提升空间却纹丝不动**
⇒ 确凿的挑食证据 ⇒ **闸判对了**（`patch:textscore` 是定点技能，只修
textscore 环境）。⇒ **判据一个字都不改**（改了就是把真挑食放过，第 33/34 条）。

这次交付的价值因此不是"闸更严或更松"，而是：**从这个版本起，"闸拦得对不对"
第一次可以被复核**。在此之前，这个问题的答案是"没有人能回答"。

#### ④ 落点

- `ProbeResult.saturated`（新字段）：**完全饱和层**（该层基线已全部修好 ⇒
  读数必然是 0）。⛔ 与 `thin` 是两件事，不许合并：thin = 还剩几条但太少
  （出路：补题），saturated = 一条都涨不了（出路：换更难的题/换环境）。
- 分层诊断（`headroom` / `lagging_all` / `thin` / `all_thin` / `saturated`）
  **上移到所有分支之前**，成为公共事实 ⇒ 两个分支不再各写一份（第 13 条）。
- `_downgrade_if_flat` 重建裁决时**继承**这三个读数（不继承 ⇒ 一次降级把读数
  全抹成空，与 `discriminative` 曾踩的坑同形）。

#### ⑤ 第 22 条取证：观测层改动对业务行为零影响

同 seed / 同初始状态，改动前后**逐字相同**：

```
队列长度 [0,1,0,0,0,0]  /  提交 3 代  /  reward [0, .381, .381, .5714, .6667, .6667]
```

#### ⑥ 契约：`tests/contract_overfit_provenance_test.py`（L 组 24 条）

L1 完整分层读数 / L2 saturated≠thin（门槛降到 0 ⇒ thin 变空而 saturated 不变）
/ L3 分层诊断在分支之前（`headroom` 只算一次）/ L4 **判据一字未改**（真挑食仍
被拦）/ L5 反证 / L6 与 `partial` 分支**对拍**（同源 ⇒ headroom 逐字相同）。

⛔ L 组第一版自己抓到自己一条假绿灯：L5 原本是「自己造一个不带字段的
`ProbeResult`，再断言它字段为空」—— 同义反复，**没有牙**。改成**跑生产代码**
再把读数抹掉 ⇒ 三条判据同时转红。改完发现最有价值的一条是 **L5.4：事故版的
verdict/reason 与正常版逐字相同** ⇒ 这解释了它为什么能藏这么久 —— 丢的只是
"怎么解释这次拦截"，拦截本身照旧，所以既有契约一条都不会红。

#### ⑦ 第二部分：被拒候选必须能**重审**（上游 skip 短路了下游的出口）

顺着"轮 6 只剩 1 个候选"追下去，触及一个**独立于观测**的根因。给探针
`_in_cooldown` 包一层记录后，冷却实录是：

```
13 次判定，streak **全部为 0** —— 冷却一次都没触发过
轮3–6  fix_control_flow 连 `_in_cooldown` 都没进（在更上游就被过滤了）
```

⇒ `deadend_probation_every=5`（"不永久封死"的出口）**一次都没被走到**
（第 4 条：明星机制 ≠ 这条路被走到）。

真凶是 `MemoryAwareProposer`：它按"试过并被闸拒的变异**不再重复提**"工作，
而 `partial` / `overfit` 都在它的永久名单里。**它没有出口**——下游的
probation 出口够不着上游，因为候选在到达冷却之前就消失了。

三条实测证据说明它必须能重审：

1. `partial` / `overfit` 的结论依赖**当时的 held-out 卷子**，而 r53 起卷子
   会随基线长（`--ho-grow`）⇒ 旧判定会失效，可这条 skip **没有失效机制**
   （与第 35c 条同构：随被测对象变化的量，不许只量一次）。
2. 损失可量化：轮 2 的 `fix_control_flow` rew=**0.7143**（基线 0.381，+0.33）
   被判 `partial` ⇒ 从第 3 轮起永久消失，4 轮里再没被评估过。
3. `deadend_probation_every` 的存在说明**设计者自己承认**"被拦 N 次后情况
   可能变化"—— 只是一套有出口、一套没有，而没有出口的那套**先触发**。

**落点**：`MemoryAwareProposer(retry_every=N)`（与 `deadend_probation_every`
同形）。每被跳过 N 轮放行一次让闸重审；**不清除记忆条目**（记的是"曾被拒"
这个事实，它没变，变的是"这张卷子还作不作数"）。`--retry-every` **默认 0**
= 现状，与历史逐字同口径；进 `run_config`。契约 G 组 10 条（含反证 G7）。

#### ⑧ 决定性实验（同 seed / 同初始状态，唯一变量 = `--retry-every`）

| | 提交代数 | reward 轨迹 |
|---|---|---|
| 关（现状） | 3 代 | 0 → .381 → .381 → .5714 → **.6667** → .6667 |
| **开（=2）** | 3 代 | 0 → .381 → .381 → .5714 → **.9048** → .9048 |

代数相同、终值差 **+0.238**。机制不是"多给一次机会碰运气"，看轮 4 就清楚：

```
轮2  fix_control_flow  rew=0.7143  裁决 partial（hard 层未涨、dev 同层有增益）
轮3  age=1 ⇒ 跳过
轮4  age=2 ⇒ probation 放行 ⇒ rew=0.9048，裁决 **generalize**
     （headroom 已从 {'easy':6,'hard':6} 变成 {'easy':6,'hard':1}
       ⇒ hard 层只剩 1 条可提升 ⇒ 统计上不可判别 ⇒ 不作反证）
```

⇒ **同一个候选在新基线下的正确裁决完全不同**，而永久 skip 让系统永远
看不到它。r52 的 `min_level_headroom` 与 r54 的 probation 在这里协同：
那边让"样本不足不作反证"，这边让"旧判定能被重审"。

⛔ 更正确的做法是「**卷子指纹变了就重审**」（因果维度），但需要跨层把卷子
身份传到提议器 —— 本轮先给时间维度的出口，缺口如实记录。

**验收**：全量 **58 份契约 / 60 次执行，pass=60 fail=0**。

⛔ **诚实未做 / 更正**：
- ⛔ **更正**（本轮取证推翻了上一版的推测）："轮 6 只剩 1 个候选是因为冷却"
  **是错的** —— G 表证明冷却一次都没触发。真因是**提议器层的永久 skip**。
- ① 即便开了 `--retry-every`，池子本身仍只有 6 个技能、3 个已上链 ⇒
  **世界太小**（第 39 条：必要条件与充分条件分开标定 —— 给机会是必要的，
  不等于机会一定兑现）。
- ② `gate_tries` 仍空转（准入队列恒 ≤1）。
- ③ 第 102 条零次事件：`world_fact.promoted` 实测 6 轮 **0 次**（本口径下
  没有任何"被拦"达到 `deadend_streak=3` 的晋升门槛）仍未验证。
- ④ 契约写作期间自己抓到一条**想错的理由**：起初把 `n_skipped` 改成
  `len(skipped) - before`，理由是"probation 放行会漏算"—— **那个理由是错的**
  （被放行的候选也在 `out` 里 ⇒ `len(caps) - len(out)` 恒等，既有契约 B6
  正是断言此式）。已撤回，不为一句想错的理由引入第二种算法。

---

### 111 · r55 · 补题撞的是**题源硬顶**，不是筛子太严 ⇒ 换采样口径

r53 给了「补 held-out 的题数」这个出口，r54 跑起来却发现它**补了 0 条**，
而且连续两轮逐字重复。在动手放宽任何判据之前，先把三个互斥假设分开标定
（第 39 条：必要条件与充分条件不许混着判）。新探针
`scripts/probe_headroom_source.py` 五段取证：

| 段 | 读数 | 判定 |
|---|---|---|
| A | `max_n` = 16/32/64/128/256 ⇒ 产出 13/26/**26/26/26** | H1 **成立**：单环境题源硬顶 **26 条** |
| E | `depth` = 2/3/4 ⇒ 产出恒定 **26** | 加深合成**出不来**新题 |
| C | 种子链 easy **11/11** 有空间 → 轮 5 链 easy **0/11** | H2 **证伪**：是基线变强，不是题变少 |
| D | easy 11 条：单修法修好 11、链修好 11、**不一致 0 条** | H3 **成立**：结构性饱和 |
| G | 均衡 26 条 vs 顺序 26 条 ⇒ **重叠 0** | 换采样口径 ⇒ 另一批题 |

**F 段拆开了「补了 0 条」这个黑箱** —— 它其实有两个完全不同的原因，被同一
句 note 盖住：

```
建卷 13 条   headroom={'easy': 0, 'hard': 6}   missing=['easy']
steps = [max_n=26 n_added=0, max_n=52 n_added=0, max_n=64 n_added=0]
题源 26 条 ⇒ 建卷外 13 条：easy 5（全做对）+ hard 8（其中 3 条做不对）
```

① easy 层**结构性**补不进（见下）；② 那 3 条本可以补进 hard 层空间的题，
因为当时 hard 不在 `deficit` 里，被 `lv not in deficit` 拒掉了。三档 `max_n`
全白跑，而输出只说「补到上限仍缺」—— **"题源没了" 与 "有题但那层不缺" 在
输出里完全同形**（第 10 条同形病）。

**⛔ H3 是一个设计级事实**：`GENERIC_REPAIRS` 实测**只有一个成员**
`revert_control_flow`。而 `easy` 的定义正是「这个修法能修好」⇒ 基线一装上
`fix_control_flow`（轮 1 就装了），easy 层的 headroom 就**结构性归零，且永远
补不回来**（D 段：单修法与链判定 0 条不一致，说明链没有引入任何新破坏）。
而 `all_thin` 仍把它算进分母 ⇒ 这就是 r54 轮 5/6 那两条 inconclusive 逐字
重复的根源。

**落点**：

· `GeneralizationGate.grow_variant_fns`（默认 `()` ⇒ 与 r53/r54 **逐字同
  口径**）；`ensure_headroom` 遍历口径序列，每个口径**重新起步**
  （`n = max(len(tasks), 4)`，不继承上一口径的进度）
· `rep["n_variants"]` / `rep["outside_deficit"]`：用了几个口径、有多少题是
  "有但那层不缺"
· note 分叉：「换采样口径」vs「单口径题源已到顶」⇒ `grew=0` 从此可归因
· CLI `--ho-grow-variants`（默认 **1**）；`_ho_synth_alt` = `balanced` 取反

⛔ 刻意**不换环境**：held-out 的"另一个环境"是这套闸的定义（H1），换环境等于
换尺子的**单位**；换取点顺序不换单位，与候选依旧无关（第 29 条同结构）。

**决定性实验**（同 seed / 同初始状态，唯一变量 = `--ho-grow-variants`）：

```
            提交代数  reward 轨迹                          held-out（轮5/6）
variants=1     3 代   0 → .381 → .381 → .5714 → .9048      hard 空间 1 条
variants=2     3 代   0 → .381 → .381 → .5714 → .9048      hard 空间 **2** 条
```

⛔⛔ **这是一个负结果，如实记录**：换口径**有牙**（轮 4 实测补进 1 条，
hard 空间 1 → 2），但**不足以改变任何一次裁决** —— 因为 `min_level_headroom=3`
要的是 ≥3，而换口径在这个世界上只能再挤出 1 条（与 G 段预测一致）。
两组的 reward 轨迹、提交代数、被吞候选、队列长度**逐字相同**。

所以本轮**真正的交付不是"多进化一代"，是把一句无法行动的文案换成带正确
出路的读数，并把这个天花板的高度量出来**。改之前轮 4 的体检写的是
「补到上限仍缺」（听起来该去调 `--max-tasks`），改之后写的是：

```
仍缺 hard：题源里还有 44 条建卷外的题，但它们不在缺空间的层里
⇒ 出路是**换采样口径**，加大 max_n 无效 —— 单口径题源已到顶
```

⛔ **副产品（意外但更硬的一条取证）**：对照组（`--ho-grow-variants 1`，
即 r55 改动后的默认路径）跑出的 reward 轨迹与 r54 的实验组**逐字相同**
（`0 → .381 → .381 → .5714 → .9048 → .9048`、队列 `[0,1,0,0,1,1]`、
被吞候选一致）⇒ 同时证明了两件事：观测层改动**对业务行为零影响**
（第 21/22 条），以及这套实验**跨进程可复现**（对照组可以跨运行复用）。

**契约**：新 `tests/contract_headroom_source_test.py`，M 组 22 条。
⛔ 反证是**真跑生产代码**的：M2.7（第二口径的题不在 deficit 层 ⇒ 不收）、
M4.1（第二口径的题基线做得对 ⇒ 不收）、M4.2（与发展集同 id ⇒ 不收）—— 换
口径**没有**绕过 `lv in deficit` / `reward < 1.0` / H2 中的任何一条。M6 用
真实环境钉死前提（均衡 13 条 / 顺序 14 条，重叠 **0**，并集 27）。

**验收**：全量 **59 份契约 / 61 次执行，pass=61 fail=0**。

⛔ **诚实未做**（其中第一条已在 r56 **被证伪**，见下）：
- `all_thin` 的分母**仍然包含结构性饱和层**（easy 永远 0）。本轮只把"结构性"
  这件事**测出来并写进文档**，没有改判据 —— 改它等于动 r52 那条判据的语义，
  需要单独一轮 + 单独的对照实验，不能夹在这次改动里。
- 换口径在 eventflow 上拿到的**有效空间有限**（G 段：新建卷 26 条里只有 1 条
  是"轮 5 链做不对"的）。它解决的是"补题静默失败"，不是"判别力不够"。
- 题源 26 条是**单环境**的硬顶；要再往上只能扩世界（第 39 条）。

---

### 112. r56 · 分母是对的，是我的量具错了 —— 两条怀疑都被证伪

r55 留了一条"待单独一轮"的怀疑：`all_thin` 的分母含结构性饱和层 ⇒ 疑似假
红灯。读源码时又发现第二处：`all_thin` 用 `by_diff`（全部层），而同一个函数
里 `thin` 用 `lagging_all`（只未涨层）—— 两处同形不同源。两条看起来都像 bug。

**两条都被证伪，判据一个字没改。** 新探针
`scripts/probe_allthin_denominator.py`（走真实 `cmd_evolve`，hook 闸本身，
三种分母只用闸自己的输出字段和常量重算 ⇒ 同源）：

```
     V0 现行（分母=全部层）    V1（只未涨层）   V2（全层剔除饱和）
轮1  0                        0                0
轮2  0                        0                0
轮3  0                        0                0
轮4  0                        1  ← 唯一差异     0
轮5  1                        1                1
轮6  1                        1                1        V0≡V2：6/6
```

**B 类（饱和层造成假红灯）—— 数学上就不可达。`V0 ≡ NOT any(headroom ≥ 3)`，
饱和层 `headroom=0` 永远不可能让 `any(...)` 成真 ⇒ 它既不能造成假放行，也不
能单独造成假拦截。实测 V0≡V2 恒等 6/6。**

**A 类（涨层进分母）—— 方向与我猜的相反。轮 4 是决定性反例：**

```
by_diff={'easy': 1.0, 'hard': 0.0}   headroom={'easy': 6, 'hard': 2}
V0=False ⇒ 放行    V1=True ⇒ 会拦截
```

easy 涨满 1.0 且空间 6（≥3）= **强正证**。改成"只算未涨层"会把"有强正证、
无有效反证"判成"没有任何一层的证据可用" ⇒ **假拦截**。现行是对的。

⛔⛔ **本轮最贵的一步：我的第一版量具把 V2 的分母写成 `lagging_all −
saturated`。** 轮 5/6 的未涨层全是饱和层 ⇒ 分母变空 ⇒ `bool([])`=False
⇒ 读出「剔除饱和后 all_thin 翻 False ⇒ 裁决被改变 2 次」。若信了它去改判据，
方向是**放宽** —— 正好放过"涨层空间 2 条、涨了 1 条"这种不可判别的证据。
正确分母是 `by_diff − saturated`（含涨层）。**第 24 条第六次命中：读数反常，
先怀疑量具，再怀疑世界。** 修正后"裁决被改变"从 2 次变成 **0 次**。

**本轮唯一的代码改动是文案，不是判据**（第 35b 条：闸写在 reason 里的"出路"，
系统必须真有那条路）。实测轮 5 的 `easy` 是饱和层，而 r55 F 段已证明对它
补题一条都补不进 ⇒ 旧文案对它写"补 held-out 的题数"是**装饰性出路**。现在
按层分叉：饱和层明说"补题无效，需换更难的题或换环境（当前系统无此出路）"；
只有非饱和的 thin 层才说补题。⛔ 顺带修掉一处失真：旧文案在所有未涨层都饱和
时说"所有层都结构性饱和"，而涨了的层**不是**饱和（它涨了），只是空间小 ——
说错会让下游去找错的原因。

**第 21/22 条取证**（文案改动对业务行为零影响）：改动前后同参数两次运行
**逐字相同** —— `V0/V1/V2` 序列 `000011 / 000111 / 000011`、baseline 轨迹
`0→.381→.381→.5714→.9048→.9048`、提交哈希四轮一致。（同时是第三次跨进程
可复现取证 ⇒ 对照组可跨运行复用。）

**契约**：新 `tests/contract_allthin_denominator_test.py`，N 组 24 条。它是
**负结果契约** —— 交付的是"不许改哪里、为什么"，不是"改了什么"：
- N2.4 真反证（跑生产代码）：门槛抬到 7 ⇒ 涨层也不达标 ⇒ 必须转拦截 ⇒ 证明
  分母含涨层**有牙**（不是死代码）；N2.1 与 N2.4 只差门槛、结论相反 ⇒ N2.1
  不是恒真断言。
- N3.4/N3.5/N3.6 钉住 V0≡V2，并断言"空分母不许被读成有判别力" —— 这条守的
  就是我自己的量具错误，防止它复发。
- N4 组守文案分叉；N4.3b 专门守"不许说所有层都结构性饱和"。

**验收**：全量 **60 份契约 / 62 次执行，pass=62 fail=0**。

⛔ **诚实未做**：
- 轮 5/6 的 `inconclusive` **是真实的天花板**，不是 bug：easy 饱和（零信息）、
  hard 空间 2 条且只涨 1 条（不可判别）⇒ 这套卷子对这道题确实没有判别力。
  要破它只能换更难的题或换环境 —— **而系统当前没有这条路**，这才是下一个真
  天花板（比"分母"这个伪问题硬得多）。
- 题源 26 条单环境硬顶、世界只有 4 个环境（第 39 条）。
- `gate_tries` 空转；`world_fact.promoted` 仍 0 次。

---

### 113. **"图里可达" ≠ "跑到了"：架构要用运行时取证，不能用依赖图**

起因：要回答「整个流程合不合理、架构整合得合不合理」。第一反应是画依赖图，
但依赖图只能回答**静态**问题（第 7 条：「有机制」≠「这条路被走到」）。
所以本轮把架构体检做成**可复跑的读数**：`scripts/arch_scan.py`
（AST 依赖图 + 入口可达性 BFS + 一次真实 evolve 的行级覆盖 + 账本零次事件差分），
自带反证组（`--self-test`：造孤岛模块 + 造零次事件，抓不到就退出码非 0）。

**静态结果是好的**（这部分别改）：无循环依赖、生产包不反向依赖 tests/scripts、
aether 40 个模块**静态不可达 0 个**；`paths` 作为布局唯一事实源零依赖。

**真正的问题全在运行时**，四条：

1. **系统当前自检是红的**：`doctor` 退出码 1，`judge.boundary` fail ——
   生产账本里有 **14 种判据身份**，分布在 905 条 `eval.verdict` 上。
   ⇒ 任何跨轮 reward 对比在严格意义上**不可采信**；而 doctor 给的出路
   「用同一把尺子重跑一组」**系统里没有这个工具** ⇒ 那条出路是装饰（第 35b 条）。
2. **五步里唯独 PROPOSE 没有账**。MINE/VALIDATE/SELECT/COMMIT 都有事件，
   提名这一步没有 —— 而 r52（挤压）与 r54（永久 skip）**两轮根因都在这一步**。
   最不可观测的地方最容易藏故障，而它恰好一次都没被观测。
3. **三条承诺过的路径从未走过**，逐条做了「有没有牙」的取证：
   `gate.blocked` **有牙**（构造 L0 胶囊 ⇒ `touches_protected=True`）但结构性不触发
   ⇒ 该加负结果契约钉住而不是改判据；`evolution.checkpoint` **默认关**
   ⇒ 第 60 条「中间态可恢复」在默认口径下不成立；`memory.pruned` 未取证、不下结论。
4. **死路冷却与陈述性知识：触发条件与提名策略互斥**。这条我一开始判错了两次，
   都被取证纠正：① 两处 key 拼法**同源**（不是我以为的不同源）；
   ② `world_facts` **有牙**（streak=3 晋升、1/2 不晋升）。
   真因是两层：历史 `env_pair` 从 `unknown` 变成具体值 ⇒ 旧 key 永久失配（无迁移机制）；
   且 `_in_cooldown` 只对**本轮被提名的**候选调用，被拦后不再提名 ⇒ streak 永远到不了 3。
   ❼ 决定性实验是**负结果**：`--retry-every 2` 对照两组都是 0、轨迹逐字相同
   ⇒ 它**不是**这条路的出口（第 56 条：负结果照样是交付，但要写清交付的是什么）。

**顺带记录两个规模读数**：自证机器（scripts 8880 + tests 20065 = 28945 行）
已经比被证系统（aether 22114 行）**大 1.31×**；两块巨石
`evolution.py` 2222 + `cli.py` 2086 行占 aether 的 **19.5%**，且 cli 扇出 28 个模块
⇒ 它是事实上的唯一总装点。

**交付**：`scripts/arch_scan.py`（可复跑 + 反证组）、`docs/ARCH_review_2026-10-18.md`
（依赖清单 + 正反论证 + P0/P1/P2 排序 + 负结果 + 诚实未做）。
⛔ 本轮**未改任何生产代码**。

---

### 114. **修完复查：r57 的三条结论里两条是量具错了（第 24 条第七、八次命中）**

起因：r58 把 r57 列的 P0/P1 全修了，然后**从头复查一遍**。复查先复查的是**量具**：

⛔ **r57 判「PROPOSE 一个事件都没有」是错的** —— 账本里 `experience.propose`
有 **21 条**。审计只扫字面量，扫不到 `self.EVENT_PROPOSE` 这种**常量别名**，
更扫不到 `_emit()` 的**包装函数中转**（第 24 条第七次命中）。
⇒ 量具从 1 层升级到 **3 层**（字面量 / 常量别名 / 函数中转），补反证 [3][4]。

⛔ **r57 判「死路冷却与提名策略互斥 ⇒ 结构性不可达」也是错的** ——
把实验从 4 轮加到 **6 轮**（门槛是 3，4 轮根本攒不够 streak）：
`deadend.cooldown=2` / `world_fact.promoted=2` / 最长 streak=4（第 24 条第八次命中）。
⇒ 机制**有牙且真被走到**；生产账本 0 次是**历史成因**（`env_pair` 取值域漂移
⇒ 旧 key 永久失配），不是结构缺陷。

**真修的东西**（逐项都有决定性实验 + 契约）：
① 尺子分区 `aether/caliber.py` + `aether caliber --seal`：给 doctor 一条**真有的**
出路（此前那条出路是装饰，第 35b 条）；封存**只追加不删**，边界取「最后一个旧
尺子段的末尾」（第一版取到账本末尾 ⇒ 把当前尺子段一起封了 ⇒ 可比归零，实测后修）；
封存被 `status` 真消费。`doctor` 现为 `healthy: true`。
② 提名名单进账：`experience.propose` 增 `proposed` / `accepted` ⇒ 被永久跳过的
候选第一次在账本里留下名字。
③ `evolution.checkpoint` **默认开**（配 `--no-checkpoint`），零影响取证：
开/关对照 reward 轨迹逐字相同。
④ 收敛 4 处第二份定义（`selfref.ROOT` 取 paths 默认值且**保留可注入性**、
删死常量 `caps_candidate.CANDIDATES_NAME`、`attribution.LAYERS` → `ABLATION_LAYERS`
（与 `genome.LAYERS` 同名不同物）、`check/doctor.FAIL` 点名**不合并**（五态 vs 三态）。
⑤ `gate.blocked` 与冷却都加**负结果契约**钉住「不许改」。

**明确不做的**：`cmd_evolve`（807 行）**不拆** —— 取证发现 `serve` 根本不 import
`cmd_evolve`（r57 担心的「第二份编排」不存在），而拆它**没有判据收益**、回归面最大
⇒ 改成 arch_scan **F 段**每次体检报「最大模块 / ≥150 行函数 / 入口层直接依赖判据层」，
配反证 [5]。这是用装置代替一次性重构。

**复查结论**：静态架构仍无环、无反向依赖、0 不可达；剩下的不合理是 5 条**已知读数**
（巨石 / 入口当编排层 / 自证机器 1.31× / 天花板 / 封存后可比只剩 12 条），没有新病。

交付：`docs/ARCH_review_2026-10-18.md`（含「改完之后哪里还不合理」与诚实未做）。

---

## 106. ⛔⛔ **「2 代天花板」是判据自锁，不是能力到顶**（r59 项 2）

r58 把「4 环境 / 26 题硬顶 / easy 层饱和 / 2 代」归成 P2 研究方向，暗示
「换世界才破」。r59 做了四组对照（**同 seed / 同 rounds / 同 max-tasks，
只差一个变量**），结果把那条结论**证伪**：

| 组 | 变量 | commit | revert | 冻结套件 | held-out | 单代 advantage |
|---|---|---|---|---|---|---|
| A | 基线 | 1 | **5** | 8 题 | 0.6 | 1.347 |
| B | `--envs auto`（14 环境） | 1 | **5** | **26 题** | 0.6 | 1.347 |
| C | `--depth 2` | 1 | **5** | 8 题 | **0.8** | **1.677** |
| D | 两者都开 | 1 | **5** | 26 题 | 0.8 | 1.677 |
| **E** | **`--ho-grow`** | **2** | **0** | 8 题 | — | 1.347 → **1.732** |

**B 组与 A 组逐字同形** —— 换世界把冻结套件从 8 题撑到 26 题（判别力
4 → 14），但对「能进化几代」**零影响**。r58 那个「26 题硬顶」的出处就是
这个冻结套件数，它和天花板**不是一回事**（第 39 条：必要 ≠ 充分 —— 换
世界增强的是**非回归闸**，卡点在**泛化闸**）。

**C/D 组有用但只抬单代**：题数 5→10、held-out 0.6→0.8、advantage
1.347→1.677。**第 2 代依然进不去。**

**E 组是决定性的一组**：只补 held-out 卷子（5→9 题，hard 层可提升空间
2→**6**）⇒ 同一个候选 `fix_literals` 从「连拦 5 次」变成「第 2 轮就提交」
（advantage **1.7321**），revert 5→**0**。

⇒ **「2 代天花板」是 `all_thin` 判据自锁的假象**，不是能力到顶。

### 根因 1（不改代码）：`all_thin` 把「已饱和的层」当成否决票

A 组 r2–r6 每次都是：

```
headroom   = {'easy': 0, 'hard': 2}     ← hard 层只剩 2 条空间（门槛是 3）
by_diff    = {'easy': 0, 'hard': 1.0}   ← hard 层其实**涨满了**
thin=['easy']  saturated=['easy']        ← easy 同时被判「样本不足」和「已饱和」
discriminative = true                    ← 系统自己算得出它有判别力
⇒ all_thin（每层空间都 < 3）⇒ inconclusive ⇒ 拦
```

⛔ 破法**早就存在**（r53 的 `--ho-grow`），系统自己在 r52 就知道这个卡点
（`generalization.py` 的注释写着「明知有 +0.4 的增益，也只能三轮逐字重复地
拦着」）。它**默认关**是**正确的**（换考卷 ⇒ 与历史基线不可比，第 33/34 条）
⇒ 不许改默认，改成**让它可见**：新增运行级事件 `evolution.no_evidence`
（拦截条数 / 被吃掉的 held-out 增益 / 最小 headroom / 真出路 `--ho-grow`）。
第 35b 条：reason 里写的出路必须真有 ⇒ 实测开了它 commit 1→2。

### 根因 2（已修）：`inconclusive`（不可判别）被当成「被拦」写进了知识层

`_deadend_accum` 原逻辑是「不是 `generalize` 就 +1」⇒ `inconclusive`
连 4 次 ⇒ streak=4 ⇒ 判成**死路** ⇒ 冷却 ⇒ **晋升成陈述性知识**写进基因组
（跨代继承、换运行也不掉）。

而 E 组证明那个候选**根本不是死路**（advantage 1.7321，第 2 轮就提交）。

⇒ 第 11 条（不可判别 ≠ 有罪）的实证命中：**把「尺子太短」写成了
「世界的事实」**。修法：

```python
NO_EVIDENCE_VERDICTS = frozenset({"inconclusive"})
# 不可判别 ⇒ 不计入、也不归零（它不是成功的证据，也不该给自己累加）
```

判据**没放松**：`overfit` / `partial`（有证据的讨好与挑食）一个字没改。
**零回归面**：生产账本 116 条 `gen.probe` 里 `inconclusive` **0 条**
⇒ 改这条口径在生产上**零决策翻转**（交叉表先做，再改）。

代价（如实记）：不再冷却 ⇒ 每轮会重新探测那些「看不清」的候选 ⇒ A 组
从拦 4 次变 5 次、多花一次探测预算。**宁可多探，不可误判死路。**

---

## 107. 「没有数据要迁移」也是一种结论（r59 项 3 的取证）

r58 说「`env_pair` 取值域漂移（`unknown` → 具体值）⇒ 旧 key 累积的 15 次
被拦永久失配，要加迁移机制」。r59 取证发现**那条前提不成立**：

- 生产账本 `env_pair` 89 条**全是具体值**，从来没有 `unknown`；
- 生产 **0 条** `deadend.cooldown` / `world_fact.promoted`；
- 18 个 harness 快照的 payload 恰好**只缺 `world_facts` 这一层**。

⇒ 根本不存在需要迁移的数据。那条「历史」来自 `world_facts.py` 的**文档
注释**，被当成了生产现状（第 24 条第十次命中）。真问题是：**陈述性知识层
在生产上零产出** —— 而 r59 项 2 给出了原因：生产 15 次运行里 **14 次是
`rounds=1` 的短跑**，死路门槛是连续 3 次，1 轮根本攒不到。

r59 项 2 的对照实验（6 轮）里 `deadend.cooldown` / `world_fact.promoted`
都真的产出了 ⇒ **机制有牙，是实验条件不够**（第 64 条同形）。

⇒ 项 3 **不做迁移机制**（没有可迁移的数据），改成把「key 形态多套」这个
真风险用契约钉住。

### 第 108 条（r59 项 4）：改了语义就要量代价，别只写「会慢一点」

把 `inconclusive` 摘出死路账 ⇒ 候选不再进冷却 ⇒ **每轮重探**。当时只留下
一句「多花探测预算」。补做 **ABBA 交替对照**（修前/修后各 2 次，同 seed，
唯一变量 = `evolution.py` 版本）：

| 读数 | 修前 | 修后 | 差 |
|---|---|---|---|
| 耗时 | 79.2s（89.6 / 68.9） | 81.7s（73.9 / 89.4） | **+3.0%**（组内方差 ±19% ⇒ 无意义） |
| `gen.probe` | 5 | 6 | +20%（零方差） |
| `eval.verdict` | 115 | 120 | +4.3% |
| commit / revert | 1 / 5 | 1 / 5 | **不变**（非回归） |
| cooldown / fact | 1 / 1 | **0 / 0** | 修对了 |

⇒ 未达预设判据（耗时 +20%）⇒ **不封顶**。但代价**无界**（正比于
「看不清的候选 × 轮数」）⇒ 把 `repeated_probes` / `repeated_capsules`
写进 `evolution.no_evidence`，并要求文案明说**当前没有封顶机制**
（契约 V2.4 —— 不许承诺一个不存在的出路，第 35b 条）。

⛔ 顺带一条方法：**单跑一次的耗时不能当对照** —— 这次两组组内极差都是
±20s，比组间差（2.5s）大一个量级。必须交替重复（ABBA）。

### 第 109 条（r59 项 5）：`gain=0` 之前先证明它「被测过」（第 51 条实证）

`--gate-tries 3` 与基线**逐字同形**，差点判它「没接线」。真相：

- 它**有牙**：r1 的 `gen.probe.queue_size=2 > 默认 1` ⇒ 开关确实生效；
- r2 起 `queue_size=1` ⇒ 每轮只有 1 个候选通过**准入判据**，无用武之地；
- ⛔ `gate.result` 每轮 **3 条**（3 个候选都过了准入闸）⇒ **过了 gate
  ≠ 进了泛化闸队列**，这是两套判据，别拿 `gate.result` 条数当队列长度。

而 `tests/` 里对它**零覆盖** ⇒ 它随时可能静默腐烂而没人报警。补 W 组契约
钉住：默认 1、`tries` 从 cfg 读（不许写死成常数）、`queue_size`/`try_index`
必须进账本。**不改判据**去给它更多候选（那等于为了让结论变绿调默认值）。

组合实测：`--ho-grow` 与 `--gate-tries 3` **不叠加**（第 29 条：加维度 ≠
能叠加）—— H 组与 G 组逐字同形，只多花 105s。

---

### 115. ⛔⛔ **「无收益」之前先证明它「被测过」：先量用武之地**（2026-10-18）

`--ho-grow` × `--retry-every` 组合实测：J 与 K **逐字同形**（commit 2/2、
revert 0/0、probe 2/2），看着就是「开关没用」。但这一形和「开关没接线」、
「记忆没装」在外部**完全无法区分**（第 51 / 72 条第二次命中）。

⇒ 定三个读数，**缺一不许下结论**：

| # | 读数 | 排除掉的误判 |
|---|---|---|
| ① | `experience.propose.retry_every` = 2 | 不是「没接线」 |
| ② | `recall` = `ok` | 不是「没装记忆」（`no_memory`/`degraded`） |
| ③ | `n_known_history` > 0 | 不是「零原料」 |

实测 ①=2、②=`ok`、③=**0** ⇒ 真结论是「**零原料**」：`remember()` 只在
reason 含 `gate_reject/overfit/partial/blocked/apply_failed` 时写失败史，
而 6 轮的裁决只有 `generalize` 与 `inconclusive`（后者**本来就不该**记，
第 11 条）⇒ 从来没有旧判定需要重审。

⇒ **开关留着（它有牙），结论写成「无用武之地」，不许据此删除**。补 X 组
契约：三读数进账本 + 各自配**反证组**（注入失败史后必须从 0 变 > 0；
`memory=None` 必须报 `no_memory` 不许冒充 `ok`）。

⛔ 单跑一次的**耗时**不能当对照：J 94s vs K 75s 看着慢 25%，而项 4 实测
组内极差 ±20s ≫ 组间差 ⇒ 不做判据。

---

### 116. ⛔⛔ **知识层「零产出」是假象，真病是「产出了一堆空壳」**（2026-10-18）

上一轮结论「陈述性知识层生产零产出，成因是短跑」**只对了一半**：短跑只
解释「写得少」，解释不了「写得空」。生产实测：

- `knowledge.ingested` **28 条**（不是 0），但只有 **2 个** `note_id`，
  **24/28** 条 `below_min_content=true`；
- `weakness.mined` 173 条里 **111 条（64%）`evidence` 为空**，
  `kind` **100% 是保守默认 `missing_skill`**；
- 库里 learner 通道只有 3 条：两条有内容的 `access_count` 是
  **1814 / 1602**，那条 19 字空壳的是 **1** ⇒ 空壳写了从未被用过
  （第 48 条：写入端成功 ≠ 可用）。

**根因是失败原因两处不同源**：`evaluate_dev` 写
`v.error or "checks_failed:"+失败名`（有 fallback），而 MINE 唯一入口
`_runs_from_verdicts` 写 `v.error or ""`（**没有** fallback）⇒ 挖掘侧
`error` 恒空 ⇒ 证据永不 append。取证：30 条 payload 的 `error`
**100% 为空**，但 15 条失败裁决的 `checks` 里**全都有失败项** ⇒ 可补 15/15。

修法 = 抽 `_verdict_error()` 单一实现，两处同源（第 13 条）。对照（同 seed，
唯一变量 = 代码版本）：弱点无证据 **6/6 → 0/6**、知识长度 **19 → 60/44 字**，
而 **commit/revert 1/5、裁决序列、总事件 231 全部不变**。

⛔ 诚实残留：修后库里两条真实长度 **63 / 44** 字（账本 `preview` 只截断显示
60 字，别拿它当全长），生产 `min_content_len=60` ⇒ **1/2 跨过、1/2 仍
`below_min`**（修前是 0/2）。这次修的是「**有没有证据**」，不是「**够不够
长**」；垫长度只能降闸（改判据，第 34 条）或塞信息（改语义，交给人定）
⇒ **都不做**，如实记录。（该残留在第 117 条被**顺带**解决 —— 不是靠垫
长度，而是修对了分桶口径。）

---

### 117. ⛔⛔ **读漏键名是一类病：同一个模式本轮命中两次**（2026-10-18）

`_runs_from_verdicts` 要 `evidence["topic"]` / `["env"]`，而判据层填的是
**`env_id`**。取证 30 条 evidence：`env_id` **30/30**（全为 `textscore`），
`topic` / `env` / `task_id` **0/30**。

⇒ topic 恒空 ⇒ 退化 `task_id`（也没有）⇒ 再退化序号 `t0`/`t3` ⇒ 弱点按
**任务序号**分桶（每桶 `n_failed=1`）而非按**环境**分桶。生产 173 个弱点里
111 个的 topic 就是 `t0`(77)/`t3`(33)/`t7`(1)。

⛔ 与第 116 条是**同一种病**（第 24 条第十二次）：要 `error` 而判据层填
`checks`；要 `env` 而判据层填 `env_id`。⇒ **凡从 dict 取值，先打印键名
再断言**（第 24 条的可操作形态）。

修法 = **往后追加不替换**（`topic or env or env_id`），原优先级一字未动
⇒ 已有数据不失配。对照（同 seed，唯一变量 = 本修复）：

| 读数 | 修前 | 修后 |
|---|---|---|
| topic | `{'t0':1,'t3':5}` | **`{'textscore':6}`** |
| `n_failed` | `{1:6}` | **`{2:5, 5:1}`** |
| 知识真实长度 | 63 / 44 | **106 / 79** |
| 跨过 60 字闸 | 1/2 | **2/2** ✅ |
| commit/revert | 1/5 | **1/5（不变）** |
| 裁决序列、总事件 | — | **逐字相同 / 231 不变** |

⛔ **形态自证**（第 45 条两个证人互相印证）：修后条目与生产里那两条
`access_count`=**1814/1602** 的化石**同形**（`环境名：…; …`）。那两条正是
topic 还没退化时留下的，而且是库里**唯一被真正用过**的知识 ⇒ 修复方向被
生产数据反向确认，不是我拍的。

⛔ 顺带解决 ≠ 目标：本项**没动** `min_content_len`（那仍是改判据）。按环境
分桶 ⇒ `n_failed` 变大 ⇒ `evidence[:2]` 有两条可拼 ⇒ 长度自然够。修的是
「分桶口径错了」，长度只是它的下游症状。

### 118. ⛔⛔ **「写入成功」之后还有第三道闸：检索侧长度闸**（2026-10-18）

知识/记忆的可用性有**三道互不抵消**的闸：
① **写入侧**（`learner`，短内容照收，只标 `below_min_content`）
② **加载侧**（save→load 往返，见 `contract_learner_test` G 组）
③ **检索侧**（`memory.py:430`：`len(content) < min_content_len ⇒ continue`）

⇒ 一条内容可以「写入 `written` + 往返还在」却**永远检索不到**。r59 实测：
19 字空壳 2 条，下一轮检索 24 次，`Δaccess = 0`；内容修成 79/106 字后，
同样 24 次检索，`ΣΔaccess = 102`（扣掉写入侧 dedup 后真消费 ≥ 96）。

⛔ **`access_count` 有两个增长点，读数上完全同形**：写入侧 dedup（304 行，
**假消费**）与检索侧命中（500 行，**真消费**）。判「真被消费」必须
**扣掉写入次数**，否则「写了 N 遍」会被读成「被读了 N 遍」（第 75 条）。

⛔ **追踪条目要按 `note_id`，不能按 `channel`**：`promote` 会用
`replace(n, tier="L2", channel="curated")` ⇒ note_id 不变而 channel 变
⇒ 只按 `channel=="learner"` 过滤会把**晋级**的条目读成「消失了」。

### 119. ⛔ **前提不成立就别建机制，改用读数钉住**（2026-10-18）

怀疑「被准入闸拦下的候选不在 `eligible` 里 ⇒ 永远拿不到试下一个的机会」，
看起来该收敛两套判据（代价大）。实测否决：**`gate.result` 18 条全部通过，
拦截率 0/18** ⇒ 这个洞在当前世界从未发生。

⇒ 不收敛（收敛 = 改判据，第 34 条）。真缺口是**观测**：`queue_size =
min(tries, len(eligible))`，默认 `tries=1` ⇒ 恒为 1 ⇒ `eligible` 到底有几个
**读不出来**。补 `n_eligible` 纯观测字段（不参与任何判据）即可。

⛔ 放宽到 `gate_tries=5` 后只有第 1 轮 `queue_size=2`、其余仍是 1，且
`try_index` 恒为 0（第 1 个就过闸，队列第 2 个从没被探测）⇒ **有牙但
无用武之地**，与项 6 的 `--retry-every` 同形：开关留着不许删。

### 120. ⛔ **修完要在生产读数里验收一次，别只信 /tmp 对照**（2026-10-19）

受控对照只能证明「改动有效」，证明不了「生产真的走到了这条路径」。
r59 收口时只读生产账本与生产库，得到三条独立印证：

- `knowledge.ingested` 时间线：`t0`(19 字, below) → `t0`(60) →
  **textscore**(60) ⇒ 与 /tmp 对照逐条吻合，且是**周期任务自己跑出来的**。
- `L3:9551c8fa`（63 字，项 7 产出）access=**26**、`L3:b1e31f93`（106 字，
  项 8 产出）access=**4 扣掉 1 次 dedup ⇒ 真消费 3** ⇒ 修完的产出
  **在生产里被真消费了**。
- 19 字空壳 `L3:93af6d24` 连写 3 次**每次都是 `written`**（从不是
  `deduped`）且**不在库里** ⇒ 加载侧把它拒了 ⇒ 下次又当新的写。
  这正好把三道闸（写入/加载/检索）串成一条完整闭环。

⛔ **归因「生产为什么是短跑」时先看是不是自己的锅**：生产 58 次运行里
46 次是 `rounds=1 / max_tasks=5`，而 CLI 默认是 `rounds=3 / max-tasks=12`
⇒ **短跑是调用方显式传的，不是系统默认值**（第 19 条：归因前先排除
fixture/自身调用）。⇒ 不动外部调度；且项 9 已证明消费可**跨运行**发生，
生产数据也证明消费确实发生了 ⇒ 前提不成立（第 69 条）。

### 121. ⛔ **默认参数可能是闸的旁路：验「闸有牙」要连默认一起验**（2026-10-19）

`memory.py:430` 的长度闸在主循环里 `continue`，但 `search()` 默认
`expand_links=True`，链接扩散会把被拦掉的短条目**加回来**：

| `min_content_len` | `expand_links` | 19 字是否被召回 |
|---|---|---|
| 60 | **True（默认）** | **是** |
| 60 | False | 否 ⇒ 闸有牙 |
| 0 | False | 是（且能抢到主循环名额） |

⇒ 这是**设计**不是 bug：`memory.py:186` 的意图是防「极短条目**霸占
top-k**」，而旁路带进来的只落在链接段、不占主循环名额 ⇒ 意图未违背
（第 58 条：看着像 bug 的正确设计要用负结果契约钉住）。

⛔ **方法论**：写「闸有牙」的反证组时，若没显式关掉默认开启的旁路，
断言可能**恒真**（设 0 和设 60 都能召回 ⇒ 什么都没证明）。契约要补
「默认参数下是什么行为」这一格，并把「不霸占」表达成
**位置 ≥ 主循环命中数**，而不是「排第 1」（后者取决于具体文本，会翻车
—— 我自己先写错了一次）。

⛔ 账本只能看 `top_note` 一个 ⇒ 判断「新知识有没有被消费」只能靠
`access_count` 间接推。补 `hit_channels`（召回列表按 channel **聚合计数**）
：channel 是条目自身属性、不经二次判断 ⇒ 不会像「手工定义哪些算知识」
那样把口径做坏（项 9 我自己做坏过两次）。

---

### 122. ⛔⛔ **状态名叫 "applied" 不等于"已经删了"：记账成功 ≠ 事实发生**（2026-10-19）

清理链的状态机停在 `APPLIED`（人已批准）就没有下一步了。而
`apply_patch()` 的文档明写「**不写任何文件**」—— 它的真实语义是
「人已批准，可以去改了」。名字骗人 ⇒ 账本上根本分辨不出：

| 读数 | 值 |
|---|---|
| `sandbox_detail` 状态 | `applied`（2026-10-15，`approved_by=linshaojie`） |
| `aether/interop.py` 里 `self.sandbox_detail =` | 10-19 实测**还有 4 处** |

⇒ 批准了、但补丁没被执行，而账本看不出来。三个后果同时发生：
① 账本会说谎；② 提案永远结不了案（30 个独立提案被提了 **509 次**）；
③ `load_after_expected` 算过「应该少 1」，从没有一次拿执行后的真相去对拍它。

⛔ **方法论**：状态机要有**终态**，且终态必须由**消费侧证据**授予
（第 75 条）。「人批准」是写入端成功，「目标真的不在原位了」才是消费侧。
修法是补 `EXECUTED` 终态 + `verify_executed()` 的**位置级复验**
（三态：通过 / 没通过 / 不可判别，不可判别按 fail-closed 保持 APPLIED）。

⛔ **我原以为该改的是"把对拍预算默认打开"，那条已被 r42 自己证伪**
（909b374 打开 → 7154e3d 实测回归退化 50→46 pass 后改回）。查历史提交
比重新做实验便宜 —— 本轮因此**没动默认值、没动判据**。

⛔ 两个判据都是**实测逼着改的**，不是设计时想到的：

1. 按「全文里还有没有出现过」判 ⇒ `sandbox_detail` 有 4 处赋值，
   只删其中一处就**永远结不了案** ⇒ 改成按**次数**（4→3 就判得出来）。
2. 只按 `prop_id` 去重 ⇒ 行号漂移（`uci_skill_id` 501→518）被当成新提案
   ⇒ 另加**语义键**（删哪个文件里的哪个东西，**不含行号**）。
   ⛔ 不要反过来改 `identity()`：那会让历史账本的 `prop_id` 全部失效。

---

### 123. ⛔⛔ **状态机有终态，不等于有"到达终态"的路**（2026-10-19）

r60 A 修的是「终态被冒充」（卡在 `applied` 不动）。r60 B 撞上的是**同族
但相反**的形态：**终态是空的，因为走到它的路不存在**。

能力候选链上，`installed` 这个态一直存在、`verify()` 也一直写着，但
实测（假 r2 放进 PATH，四步）：

| 步骤 | 读数 |
|---|---|
| 批准 radare2 | `approved` ✅ |
| 装好后再 propose | 打印「✅ **没有待办候选**」（**看着像问题解决了**） |
| 候选档案 | **0 条**（radare2 直接消失） |
| 账本 `installed` | **0 次** |

根因：`from_probe` 对「探到了且已包装」返回 `None` —— 那是**对的**
（A3 契约钉着：没有待办就不该提候选）。副作用是**工具一装好，它就连
记录一起从流水线上消失**。propose 打印「没有待办候选」这句，把这件事
伪装成了成功。

⇒ 判「某条链通不通」，别只看**状态有哪些**，要看**每个状态有没有
被真实到达过**：账本里 `installed = 0` 才是判据，`verify()` 存在不是。

⛔ 同族的两条教训要合起来看：

- A：状态**停在** approved 不动，冒充已经完成；
- B：状态**消失**了，连"待办"都不显示，看起来像根本不存在问题。

⇒ 两条都要靠**消费侧读数**验收，不是靠读代码。

⛔ 反过来还有一条更会骗人的：账本 170 条 `cap.candidate` **不是 170 个
候选**，是同一个 radare2 被记了 170 遍（独立 tool 数 = **1**）。把
「事件数」当成「对象数」读，会凭空多出 55 个"已批准候选"。
⛔ 其中 53 条署名 `tester` 是**契约测试直接跑在真仓库上**写进去的 ——
契约 F 组已改用临时数据根：测试不该是生产账本的并发写入者（第 90 条）。

### 124. ⛔⛔ **外部读数是给机器的，不许直接透传给人**（2026-10-20）

`radare2` 实际是 LGPL，而 GitHub 因为它有多个 LICENSE 文件报
`NOASSERTION`。照原样打印 ⇒ 读者看到的是「这工具许可有问题」，
而真相只是「SPDX 没认出来」。

⛔ 空串与 `NOASSERTION` 也是两件事：前者**真的没声明**，后者**声明了
但没被认出来**。合成一句会把一个有许可的项目说成没有许可。

⇒ 外部 API 的每个字段进显示层之前都要问：这个值**人读得懂吗**，
读不懂会被理解成什么。

### 125. ⛔ **判「默认零网络」要把默认目标也指向回环**（2026-10-20）

只数回环服务器的请求数**不够**：代码只要绕过 `api_base` 直接用
`API_BASE` 常量，请求就打到真外网，而回环数不到 ⇒ 断言假绿。
实测：`annotate` 被去掉 `net` 检查后，跨进程那条（D1）是绿的，
只有进程内那条（C1）红了。

⇒ 把**默认目标**也临时改成回环地址，任何意外请求都会被数到。
测的必须是「联网」这件事，不是「有没有打回环」。

### 126. ⛔ **收外来字符串按字符白名单，别数分隔符的个数**（2026-10-20）

`slug.count("/") != 1` 挡不住 `../b` —— 它正好一个斜杠 ⇒ 拼出
`…/repos/../b` = `…/b`（路径穿越）。

⛔ 改成字符白名单**也还没修掉**：`.` 是仓库名的合法字符，
`[A-Za-z0-9._-]+/[A-Za-z0-9._-]+` 照样放行 `../b`（owner 段被
匹配成 `..`）。⇒ 最终按**对方的命名规则**收：GitHub 用户名不含点，
于是 owner 段要求字母数字开头且不含点，`..` / `.hidden` 直接被拒。

⇒ 「看起来对」的白名单要拿**攻击串**去喂（契约 E 组 8 条），
不能只看它放不放行合法输入。

### 127. ⛔⛔ **「过闸」只许重算闸的结论，不许顺手重设状态**（2026-10-20）

两条链的 `validate()` 都写了同一行：

```python
state = VALIDATED if gate_passed else REJECTED   # 无条件覆写
```

⇒ 人批准过的候选，**重跑一次过闸就降级**：

```
人批准            approved
再跑 validate     approved → validated     ← 降级
再跑 propose      validated → pending      ← 冲回
```

生产账本上有完整的时间线（seq 6955 → 7021 → 7022，23:56 批的，
00:52 没了）。⛔ 它比「卡在 approved 不动」更隐蔽：那是**停住**，
看得见；这是**往后退**，而「退回 pending」在界面上与「从没提过」
**同形** —— 批准消失了，没有人会去问。

⇒ 修法是把不变式抽成一份（`aether/statem.py`）：

```
未裁决（秩 < 已裁决线）⇒ 机器可自由覆写；
已裁决（秩 ≥ 已裁决线）⇒ 只能前进，回退一律挡住。
```

⛔ 三条配套纪律，缺一条这个修法就变成另一种坑：

- **读数必须照常刷新**。保住 `state` 却把 `gate_passed` 一起保住，
  「人批了、闸后来变红」就再也看不见 ⇒ 两件事分开记账。
- **`rejected` 与 `pending` 同秩**。它不是"比 pending 更差"，而是
  "这一轮没过，重跑可以再判"；排在 pending 下面的话
  `validated → rejected` 会被当成回退挡住 ⇒ 闸失去牙。
- **复验不套这条保护**。`verify` / `verify_executed` 的本职就是
  回答「现在还成立吗」，而"装好的工具后来被卸了"必须能被看见。

⇒ 加这道保护后，**必须同时**补「闸还有牙」的反证组（H7–H9），
否则它跟"把状态机焊死"看起来一模一样。

### 128. ⛔ **同一个 bug 会同时在两条链上出现，修的时候要一起看**（2026-10-20）

`caps_candidate`（装工具）与 `cleanup`（删代码）的状态机是**同构**的：

```
pending/rejected → validated/proposed → approved/applied → installed/executed
```

⇒ 一处「无条件覆写 state」在另一处**必然**也有。只修看到的那一条，
下次就会以"另一条链上的新 bug"的形式再出一次。

⛔ 所以：**规则抽一份共用，序表各自持有**。规则抄两遍的话，
下次只改一处就会出现「一条链守住了、另一条没有」—— 而那正是
r60 A/B/D 三例共同的形态（都是"有机制，但那条路没被守住"）。

### 129. ⛔⛔ **一个 `None` 不许表示两件事**（2026-10-20）

`_mk()` 的三种返回：

```
(None, None)  —— 工具名不在清单里   ⇒ 真不认识
(None, pr)    —— 认识，但"没有待办" ⇒ 已装且已探到，候选从流水线上消失
(c,    pr)    —— 正常
```

调用方一律写 `if c is None: 报「不认识工具」`，把两义压成一义。
后果：工具一装好，`validate` / `approve` / `hint` **全部退出 2**，而报错是：

```
不认识工具 'radare2'；已知：['ghidra', 'radare2', …]
```

—— 同一句话里自证它认识。⛔ 这比报错更贵：读者会去查工具名写错没有，
而真正的问题是"装好之后没有退路"。

⇒ 判据要钉在**能区分两义的那个字段**上（这里是非空的 `pr` = 探针结果），
不是"看起来都是空"的那个。
⇒ 而且「没有待办」是**正常结论**不是错误：rc=0，并说清下一步该做什么
（⛔ 别说「先跑 propose」—— 已装且已探到的工具，propose 永远不会再提它，
那是个**死循环式建议**）。

⛔ 顺带：补上一处退路之后，**原来那处退路会变成死代码**（`_mk` 兜了
档案之后，`verify` 分支里那句 `c = saved.get(...)` 就永远走不到）。
同一条退路写两遍的害处不是重复，是"下次只改一处"（第 128 条同族）。

### 130. ⛔ **注入锚点必须唯一命中，否则「0 红」与「闸没牙」同形**（2026-10-20）

写事故版时，锚点 `if pr is None:` + 下一行在 `verify` 与 `validate`
两个分支里**一模一样**，`replace(..., 1)` 打到了另一个分支 ⇒ 读数是 0 红。

⛔ 0 红有两种解释：**闸没牙**，或者**注入根本没生效**。两者的读数
完全相同 —— 这和「`gain=0` 与『从没被测过』同形」是同一族病。

⇒ 注入器必须先 `count(anchor)`，**不是 1 就拒绝注入**，
不给出会读错的读数。锚点带上**上下文注释**即可唯一。

---

### 131. ⛔⛔ **契约的根必须从 `__file__` 推导，不许写死绝对路径**（2026-10-20）

13 份契约写着 `ROOT = Path("/Users/…/V6")`。在生产根上跑毫无问题，
但 `srcmut.probe` 的对拍方式是**在副本根上跑同一批契约**：写死路径 ⇒ 契约
永远 import 生产那份 ⇒ 删前删后跑的是**同一份代码** ⇒ 对拍恒绿。

⛔ 实测代价：在副本里删掉 `ghprobe._SLUG_RE` 的定义（一个必然 NameError 的
破坏），`contract_ghprobe_test.py` 仍然 **rc=0 全绿**。也就是说那条
「源码清理的非回归闸」对 13 个模块**一直是空闸** —— 它看起来在跑，实际在
拿生产跟自己比。

⇒ 契约里只许 `ROOT = Path(__file__).resolve().parents[1]`。这是**等价改动**
（生产根下解析出同一个路径），但副本场景下才**可能是错的**。

⛔ 一条推论：任何"在别的目录上跑一遍"的机制，都要先问
**「被跑的东西会不会自己找回家」**。

---

### 132. ⛔ **「机器自审」= 换裁决者，不是删闸**（2026-10-20）

用户要求「不要人审，机器自审」。正确的落地不是把 `--yes` 全拆掉，而是：

| 原来 | 现在 |
|---|---|
| 人点头 | **冻结契约对拍**（判决权仍在被测对象之外） |
| 人小心 | **快照 + 落盘后复验 + 失败原子回滚** |
| 人记得 | **默认接续**（`--rounds 1` 跑两次 ⇒ 轮号 1→2） |

⛔ 新增权限必须用**等强度的另一个约束**顶上（`apply_edits_privileged`
强制 `snapshot_dir`，缺了就拒绝写）。只给权限不给约束 = 不可逆；
只留约束不给权限 = 那条路永远是死的（第 60 条）。

⛔ 三态照旧：`ok` / `rejected` / **`unverified`**。「跑不起来」绝不许
并入「通过」——把没裁决当通过，是最贵的那类事故。

---

### 133. ⛔ **某维度恒为 0 时，先问「这个值在不在读数的定义域里」**（2026-10-20）

314 次 `gate.result` 里 313 次 `frozen deltas` 全 0。看起来是"没有泛化"，
实际是 `evaluate()` 里一句 `if base.reward <= 0: continue` —— **基线没通过的
题根本不进 `deltas`** ⇒ 每条 delta 只可能取 0 或负数 ⇒ **数学上永不为正**。
（第 24 条的第二次命中：恒为 0 先怀疑量具。）

⇒ 修法不是"让它变正"，而是**加一个只读读数**（`frozen_gain` / `frozen_open`），
并明确写死「不许进 `passed`」：一旦接进裁决，就等于让系统去优化那把尺子。
`frozen_gain` 只许流向「给人看的读数」。

⛔ 判据：`gain=0` 与「分母为 0」必须能分辨（第 51 条）。

---

### 134. ⛔ **判退出码时不许接管道**（2026-10-20）

`python3 x.py | tail -6; echo $?` 拿到的是 **`tail` 的退出码**，恒 0。
本轮我据此判「契约崩溃了还返回 0」，差点把一条正常的崩溃路径当成新缺陷。

⇒ 取 rc 一律重定向到文件再读：`cmd > out 2>&1; echo $?`。
⛔ 这一条和第 27 条同族：**读数来自哪个进程**必须先钉住。

---

### 135. ⛔⛔ **「换人审为机器自审」要逐件列出替代约束，缺一件就是拆闸**（2026-10-20）

人审挡住的从来不是"一个动作"，而是**一串判断**。拿掉人之前，先把那串
逐件写出来，再逐件给出替代 —— 少写一件，就等于悄悄少一道闸（第 132 条）。

r60 F/G 两轮的实际清单（装工具这条链）：

| 人审原来挡住的 | 机器换成什么 |
|---|---|
| 要不要装 | 四道闸**当场重跑**（不读档案旧读数） |
| 装的是什么命令 | 与清单**逐字比对** |
| 谁负责 | `approved_by="auto"`，事后可分 |
| 装错了怎么办 | 必能**推导**卸载命令 + 装后探不到就自动卸 |
| 会不会跑任意代码 | 执行白名单按**(启动词, 动词)二元组逐个点名** |

### 136. ⛔⛔ **「给人看的命令白名单」与「给机器跑的命令白名单」必须是两份**（2026-10-20）

`ALLOWED_LAUNCHERS` 有 23 个词，含 `curl` / `wget` / `git` / `python3` /
`pip` / `npm`。那份名单是给**人**看的（人不读源码、读命令），宽松无害。

一旦交给机器执行，它们全是**任意代码执行**：`curl … | sh`、`pip install`
会跑 `setup.py`、`npm install` 会跑 postinstall。

⇒ `AUTO_LAUNCHERS` 只留 `("brew", "install")` 一个二元组。
⛔ 逐个点名，不用全称量词（第 59 条）—— 写「包管理器都行」，
下一个人就会以为 `pip` 也在里面。

### 137. ⛔ **验证一道闸之前，先确认它前面没有别的闸把它短路掉**（2026-10-20）

r60 G 实测：我用「改档案里的 `install_argv`」来验证第 ② 道闸（清单逐字
比对），结果 CLI 走的是 `_mk()` —— 它对 missing 的工具**用清单重建候选**，
档案里的 argv 被整个丢掉 ⇒ 契约实际触发了**真的** `brew install radare2`
（被 120s 超时杀掉，复查环境零改动）。

⇒ 你测的可能是另一条路。判据要挑**只有那道闸能拦下**的形态
（改成同一个 `brew install` 但换包名，③④ 都会放它过去）。

### 138. ⛔ **「这次没装成」不是「提案被否决」**（2026-10-20）

批准说的是「**可以**装」，不是「**装得上**」。一次网络抖动就把它打成
`rejected`，等于吃掉批准 —— 与 r60 D（过闸降级）同族，只是凶手从
「过闸」换成了「复验」。

⇒ 失败时状态**退回 `approved`**（下次可再试），这一轮的失败由
`InstallVerdict.state=rejected` 单独记。**裁决结论与状态是两件事**。

### 139. ⛔ **演练必须一个字节都不落**（2026-10-20）

`--dry-run` 若把状态推进到 `validated`、把 `approved_by` 写上，
它与**真装**在档案里长得一模一样（第 51 条：`gain=0` 与「从没被测过」同形）。
E1b 实测抓到过一次。
⇒ 演练：不落盘、不记账里的 `cap.candidate`、不写批准人；
读数只进 `cap.install_auto` 且带 `dry_run=True`。

### 140. ⛔ **「零翻转」类断言的时间边界必须钉在改动落地那一刻**（2026-10-20）

`contract_ceiling_test.py` 的 T6.2 写的是「改这条口径在生产上零决策翻转」，
实现成 `n_inc == 0`（当前账本里 `inconclusive` 条数为 0）。

r60 G 全量验收时它红了。取证：生产在 **13:36 / 14:28** 连出 2 条
`inconclusive`，两条都走 `all_thin`（easy 层 headroom=0、hard 只剩 1 条）。
而那正是 r60 F **自动接续**生效之后 —— 轮 2/3 时 held-out 已被上一代修到
没得测。⇒ 判据本身是对的（fail-closed），错的是**断言的边界**：
它把"建卷那一刻的一次性事实"写成了永恒性质，而账本还在长。

⛔ 这不是"为了让老断言变绿去调默认值"（第 34 条）：被测口径一个字没改，
改的是「数哪一段」。判据要有牙，还得配一条反证 —— 把边界挪到"现在"，
同一批数据必须数出那 2 条。

⇒ 通用做法：`CUTOFF = <改动那次提交的时刻>`，只数 `ts < CUTOFF`；
再补一条「落地后数出 N>0 条」的反证，证明 0 是切分出来的，不是数据里没有。

### 141. ⛔⛔ **「执行失败」与「落点找不到」必须分叉，rc≠0 不许念成回滚失败**（2026-10-20）

r60 G 第一次**真跑**（生产，`brew install radare2`）：本机执行宿主拒绝
`brew` 内部的 `sandbox-exec`（`sandbox_apply: Operation not permitted`），
rc=1、一秒都没装上。而当时的文案写的是：

    装完仍探不到 ⇒ 这个工具装完本系统的探针找不到它

—— 把**执行失败**说成了**落点问题**。两条路的下一件事完全不同：
一条去查执行环境/权限/网络，一条去补 `discover` 的落点规则。混成一句，
等于让人去修错的地方。

同时：`brew uninstall` 对没装上的包返回非 0（`No such keg`），
把那个 rc 念成「回滚失败」会让一次**干净的回滚**看起来像事故。

⇒ 两条规矩：
· 原因按 `rc` 分叉 —— `rc≠0` ⇒ 说执行失败 + stderr 末行；
  `rc==0` 且探不到 ⇒ 才说落点问题。
· 回滚的判据是**探针**（回滚后再探一次是否 missing），rc 只作参照。

### 142. ⛔⛔ **「没被闸看过」不许与「被闸拦了」长得一样**（2026-10-21）

r65 第一次让**真模型提议器**（`--proposer llm`，本机 `Qwen3.5-4B`）跑完整
链路时出现。同一数据根三次同参数运行**逐字可复现**，一轮的结算是：

    add_textscore_skill  adv=+1.5882  reason="overfit: …"   ← 闯过闸，被拦
    tune_memory_recall   adv=-0.8552  reason="no_advantage" ← 准入淘汰
    fix_literals_skill   adv=+0.1222  reason=""             ← ？？

第三个过了准入闸、优势为正，只是**排第二**。7.5 只让 `eligible[:gate_tries]`
（默认 1）去闯泛化闸 ⇒ 它**从未被评估**，却与被拦的、被淘汰的共享同一个
`reason=""` + `accepted=False`（第 25 条：一个值两种含义）。

⛔ 这不是"可读性"问题：同一数据根加 `--gate-tries 2`，它判 `generalize`
**并被提交**（产出的 `harness_id` 与默认口径下那个候选逐字相同）。也就是说
空 reason 盖住的是一个**真实存在的提交**，而观测侧读到的是
"这条也试过了、也被拦了" —— 于是没人会想到去提升 `gate_tries`。

⇒ 未被评估的候选自报 `not_probed(rank=N/M, tries=T)` 并写明出路
（`--gate-tries`，或"本轮没装 held-out"）。

⛔ 只写读数，不碰任何判据：谁去闯闸仍由 7.5 决定；`not_probed` **不是**
裁决名，`VERDICTS` 封闭集合不动，也不许为它产出 `gen.probe`（否则死路账
会被虚构记录污染）。注入反证：删掉这段补丁 ⇒ 5 条契约转红，而「进闸 /
提交 / accepted」三项结算一条未变。

⛔ 两条连带教训：

1. 这条注释**早就在源码里写着**要区分二者（"否则观测侧会把它们读成
   『没探测』"），却只实现了 `accepted=False` 那一半
   ⇒ **注释不等于证据，读数才是**。
2. 它在模板提议器下八十多轮都不可见 —— 模板的第二名 advantage 恒为负，
   会被准入闸淘汰并写明理由 ⇒ **换一个提议器，会把一直都在的那类缺陷
   变成第一次看得见的缺陷**。判你觉得没问题的时候，先问是不是没人走过那条路。

---

### 143. ⛔⛔ **路径写死 = 把能力锁在一台机器上**（2026-10-22）

仓库第一次推到 GitHub，第一眼看过去是**别人的家目录**：44 行绝对路径散在
23 个跟踪文件里。⛔ 但"清掉 44 行"不是目标 —— 它们分三类，性质完全不同，
混为一谈就会改错地方：

| 类别 | 例子 | 写死的后果 |
|---|---|---|
| **运行时必需** | `capabilities.rea.json` 的 `argv`、桥的 node/REA/ghidra | 换台机器 ⇒ 每条 cli 能力都指向不存在的可执行文件，报错是 `unavailable: 可执行文件不存在` ⇒ **看起来像"这个能力没装"** |
| **溯源元数据** | `tasks/*/tests.json` 的 `source_origin` | 全仓 `grep` 只有 1 个写入点、**0 个消费者** ⇒ 不影响运行，但让人以为这库带着私人路径 |
| **文档示例** | `cd /Users/<某人>/V6` | 对任何人都没用 |

第一类最贵：REA 桥的契约 A–J 全绿，能力是**真验证过**的，但它只在一个人的
机器上成立。⇒ 判据要换问法：不是"有没有绝对路径"，而是**"换台机器解析得出吗"**。

**三个出口，三种修法：**

1. **清单 → 占位符**：`impl.argv` 认 `{python}`（当前解释器）与 `{repo}`
   （**代码根**，不是数据根 —— Y109）。未知占位符 **fail-closed**（`rejected`）：
   留成字面量会让"清单写错了"表现成"能力坏了"。展开后**每个 argv 指向的
   文件都要真的存在**，这条才是可移植性判据。
2. **脚本 → 发现**：node / REA / ghidra 按「显式 env → PATH → 受管目录 →
   常见前缀」查找，**且不许猜** —— 显式给了不存在的路径就返回空串、由调用方
   报错，不许 fallback 到别的路径凑合用。
3. **溯源 → 标签**：`stdlib/core.py` 这种可反推的标签，而不是删字段。

⛔ 三个当场踩到的坑：

- `~/tools/ghidra_*` 同时命中 `ghidra_12.1.4_PUBLIC` 与 `…PUBLIC.zip`，而
  **`.zip` 在字典序上更大** ⇒ 不按类型过滤就把压缩包当安装目录 ⇒ `isdir`
  失败 ⇒ 引擎**静默消失**（表现成"这台机器没装 ghidra"）。
- 契约第一版断言"REA 一定能被发现" ⇒ 在 Linux CI 上恒红：**把自己的机器
  当成世界**。改成"发现了就必须真的存在，没装就返回空串"。
- 把 `--command analyze` 的值当路径去查 ⇒ 5 条**假红**：判据写宽了，
  和写窄一样糟。

**契约** `contract_portability_test.py`（30 项：静态闸 / 占位符 / 发现 / 溯源 /
出口各一组）。核心断言是"零命中"，而零命中可能是扫描器坏了（第 133 条）
⇒ 每条闸都配一条**必须命中**的注入项；四条修复各撤一次，**4/4 转红**，
源码 sha 逐字还原。

---

### 144. ⛔⛔ **一个语法错误不许伪装成三种缺陷**（2026-10-22）

`contract_commit_verdict_test.py` 里有一行 f-string 的表达式部分带 `\"`：

```python
f"demo读commits={'get(\"commits\")' in demo_src}"
```

3.11 及以下是 **SyntaxError**（PEP 701 到 3.12 才放开）。在 3.9 上这一行让
**四份判据同时红**：

| 红项 | 它判的是什么 | 实情 |
|---|---|---|
| 该契约自己 | 提交裁决的形状 | 真（语法错误） |
| `assert_wiring` A2 | 定位不到 `ck` 的条件位 | **假** |
| `assert_wiring` A4 | 条件位上是字符串 ⇒ 恒真断言 | **假** |
| `assert_wiring` B1 | `ck` 只 print 不记账 | **假** |

根因在扫描器：`scan_file()` 遇到 `SyntaxError` 时返回
`kind="stringy"`（"条件位是字符串"）。于是**解析失败**被读成**判据写错**，
再被三条不同语义的断言各自认领一次。修法不是"把断言的判据放宽"，而是
**单列一种事实**：`kind="syntax"` + `parsed=False`，由 A0 一条专属断言报它，
其余组把它**从分母里排除并显式披露**（"85 份里 1 份因语法错误未参与"）。
实测：注入回真实标本后 3.9 上从 **4 红 → 1 红**，红项自己就说清了文件、行号
（L160）和报错原文。

⛔ 顺带查清一件容易想当然的事：`ast.parse(src, feature_version=(3, 9))`
**抓不到它**。`feature_version` 管的是"这个版本有没有这个语法特性"，覆盖不了
f-string 解析器本身的差异 ⇒ 这条判据唯一可靠的证据是**用真实的最低版本
解释器编译**，模拟不算。

### 145. ⛔⛔ **版本闸：`MIN_PYTHON` 由框架裁定，「全部跳过」是假绿的第二扇门**（2026-10-22）

`contract_packaging_test.py` 顶层 `import tomllib`（3.11+），而
`pyproject.toml` 自己声明 `requires-python = ">=3.9"` ⇒ 在 3.9 上这份契约整份
`ModuleNotFoundError`，**零覆盖**，报告里却只是一个"退出码 1"。

⛔ 修法有两条路，选错就滑向"讨好判据"：

1. **让契约自己 `try: import tomllib`** —— 每份需要高版本的契约各写一套 try
   边界，很容易写成"悄悄跳过"（用户只看到绿）。✗
2. **由框架统一裁定**：契约声明 `MIN_PYTHON = (3, 11)`，`check` 静态读它，
   低于该版本就记 **SKIP** 并把原因印进报告（`⏭ contract_x：声明
   MIN_PYTHON=3.11，当前 3.9 ⇒ 不适用（不是失败）`）。✓

⛔ 第二条自带一个新风险，必须同时堵：**全部契约都被跳过**时，`ok` 仍然是
`True` ⇒ 一个断言都没执行却报"全部通过"。这与"0 份契约 ⇒ fail-closed"
是同源假绿，所以 `all_skipped` 也 fail-closed，且摘要必须写
「全部契约都被跳过」而不是「全部通过」。

⛔ 覆盖缺口**写在契约头上而不是省略**：packaging 的 A 组（零第三方依赖）本来
不需要 `tomllib`，但它和 B–D 组同住一个文件；拆出去并不划算 ——
`_stdlib_names()` 取的是**当前解释器**的 stdlib 名单，3.9 的名单比 3.13 小，
同一个 import 在两个版本上会得出相反结论 ⇒ 那会把"环境差异"读成"代码缺陷"。
要拆就得先把口径改成"在所有支持版本里都存在"，那是另一件事。

### 146. ⛔ **判据不许问「证据从哪个文件描述符出来」**（2026-10-22）

`contract_sandbox_test.py` 的 I3 要证明"退回只放行 `prefix` ⇒ 冷 import 被拒"，
原判据是 `any("V6_SANDBOX_DENY" in ln for ln in stderr[-1:])`。3.13 绿，3.9 红，
读数 `rc=0 passed=0 tail=[]`。

真因不是沙箱没拒，**拒绝是真的发生了**，只是两个版本把它放在不同地方：

| 版本 | `PermissionError: V6_SANDBOX_DENY:open` 出现在 |
|---|---|
| 3.13 | 直接冒到 **stderr** |
| 3.9 | runner 捕获成结构化字段 **`stdout.import_error` 的 traceback**，stderr 是空的 |

⇒ 判据改问**证据在不在**（`stdout + stderr` 里有没有 `V6_SANDBOX_DENY`），
不问它走哪个通道。⛔ 但**不许**顺势退化成"`n_passed == 0` 就算被拒" ——
任务失败的原因有很多种（语法错、断言错、模块真不存在），必须点名 DENY 这个
身份。所以配一条反向对照 I3b：**正确白名单下那次输出里不许出现 DENY**，
否则 I3 只是"任何跑动都会印 DENY"的恒真断言。

### 147. ⛔ 诊断正则要覆盖契约**实际用的符号**，夹具要避开「无条件保留区」（2026-10-22）

`_summarize_out()` 的信号行正则里没有 `✗`，而 `contract_serve_test.py` 的
**全部**判据都用 `✗`。后果：那份契约红了以后尾部一条判据文字都没有，只剩
"退出码 1" —— CI 3.9 上就是这样，看得到 I7/I8/I9/I11 四个名字，**四个红点
零诊断**。⇒ 正则加 `✗` / `×`。

⛔ 而给它写夹具时踩了第二层：第一版把 `✗` 行放在输出的**第二行**，注入反证
（把 `✗` 从正则里删掉）时它**照样绿** —— 因为失败分支无条件保留**头 6 行 +
尾 12 行**，那一行本来就留在里面，跟"信号检测"毫无关系。⇒ 夹具必须把目标行
放在**中段**（第 19 行、共 44 行），注入后才 4 红 → 真转红。**"加了断言"和
"断言有牙"之间隔着一个夹具位置**（第 9 条的老形状，第 N 次）。

### 148. ⛔⛔ **环境缺口的范围要「最小必要」—— 拆组，不是把整份关掉**（2026-10-22）

第 145 条讲了"缺口要写在契约头上，不许省略"，但没说**缺口该有多大**。实测把它
逼了出来：`contract_release_test.py` 在 3.9 上红，原因是第 72 行 `import tomllib`
（3.11+）。而这条 import **只服务 A3 一条判据**，它却写在 `main()` 的顺序流里 ⇒
A3 之后的 B/C/D 组共 **7 条判据一条都没跑完**，报告里只剩"退出码 1"。

两种修法，差别在覆盖：

| 修法 | 3.9 上的实际覆盖 | 缺口 |
|---|---|---|
| 整份 `MIN_PYTHON = (3, 11)` | 10 条判据**全部消失** | 10 |
| 把需要高版本的那一条拆成独立契约 | 9 条照跑，1 条 SKIP 并点名 | **1** |

选后者。⇒ **缺口的大小 = 需要高版本的判据条数，不是契约文件数。** 判据是"同一份
文件里，有没有判据因为邻居的依赖而白丢"。

⛔ 拆完要三头验，只跑一遍不算：
1. 高版本上直跑新契约，全绿（本机 3.13 → 5 项 PASS）；
2. 低版本上 `--only <新契约>`：框架记 SKIP **并点名原因**，且"全部契约都被跳过
   ⇒ 按失败处理"要同时生效（这条路本身也得被验，第 145 条下半段）；
3. 低版本上 `--only <原契约>`：原契约 pass + 新契约 skip，份数对得上。
4. 外加**注入反证**：副本根里给 `pyproject.toml` 塞一个静态 `version = "9.9.9"`
   ⇒ 拆出去的那条判据必须红、且 detail 指名 `static='9.9.9'`。

⛔ 一个容易踩的读数陷阱：`--only contract_release` 是**子串匹配**，会把
`contract_release_toml` 一起捞进来。验证拆组时看的是**份数与每份的状态**，
不是"我指定了哪个名字"。

---

### 149. ⛔⛔ **判据要判「谁拉进来的」，不是「此刻内存里有没有」**（2026-10-22）

`selfcheck` 的 `deps.zero`（零第三方依赖）原先数的是「此刻 `sys.modules` 里
有多少模块的文件落在 site-packages 下」。它在本机恒绿、在 **python:3.10/3.11-slim
里恒红**，而红的那个模块是 `_distutils_hack` —— setuptools 的
`distutils-precedence.pth` 在**解释器启动阶段**就注入的，与本包一个字节的关系都没有。

同一条判据、四种环境的读数：

| 环境 | 启动时 `sys.modules` 里的第三方模块 |
|---|---|
| python:3.9-slim / 3.10-slim / 3.11-slim | `['_distutils_hack']` ⇒ 旧判据恒红 |
| python:3.12-slim / 3.13-slim | `[]` ⇒ 恒绿 |
| macOS `/usr/bin/python3` 3.9.6 | `[]` ⇒ 恒绿 |

分界线正是「3.12 起 `ensurepip` 不再带 setuptools」。⇒ **这条判据测的是
"镜像里装没装 setuptools"，不是"本包有没有依赖"。**

修法：`aether/__init__.py` 在**导入任何子模块之前**捕一份 `sys.modules` 快照
（`_boot_modules()`），只有**基线之后**新出现的第三方模块才算「被拉进来」。

⛔ **不要改成"白名单豁免 setuptools"**：那会把运行期真的 `import setuptools`
一起放过。按**时机**分与按**名字**分不是一回事 —— 名字法需要维护，且它假设
"永远不该用这个包"，而时机法只假设"启动前就有的不是我拉进来的"。

⛔ 豁免必须**点名**（detail 里写"环境自带 N 个：…"），否则读者看不出这条判据
在当前机器上少看了几个模块。契约 F 组 4 条：F0 正对照 / F1 注入基线之后的模块
⇒ 必须 BROKEN / **F2 同一次注入只挪进基线 ⇒ 必须 OK** / F3 真样本（有则断言，
没有就明说"这里没样本，未覆盖 ≠ 通过"）。
F2 是 F1 的另一半：只证明"会红"不证明"红的是基线这条路"，判据写成恒 BROKEN 也能过 F1。

### 150. ⛔⛔ **缺本机资产 ⇒ 点名跳过，不许判红**（2026-10-22）

同一个病在 CI/容器里第二次出现：`observability` 的 G3/G4、`portability` 的 C1
在**没有 node 的机器上判红**，而红的措辞是"控制台三态渲染错了""node 发现逻辑坏了"
—— 与真正的病因（这台机器没装 node）毫无关系。这和第 117 条（把"本机没装 radare2"
当夹具）是同一族，只是方向相反：那次是**依赖缺席**，这次是**把缺席读成故障**。

判据分两步，缺一不可：

1. **先独立探一次**这台机器上有没有这个资产（`shutil.which` + 受管目录 +
   真跑一次 `node -e 0`）。没有 ⇒ `sk()` 打印 `SKIP <判据> ⇒ <原因>` 并计入
   `SKIPPED`，**不进 FAILS**；
2. 结尾**不许只印「全部通过」** —— 有跳过时印 `⚠️ N 条判据被跳过（未覆盖 ≠ 通过）`。
   否则"没跑"与"通过了"在输出上完全一样（第 9/24 条）。

⛔ 必须两头验，只验一头等于没验：
- 有 node 的机器上，那条 `ck` **照旧真跑**（本机 3.13/3.9 全绿，说明它没被跳过路径吃掉）；
- 无 node 的机器上，它**印 SKIP 而不是 PASS**（python:3.9-slim 实测）。

⛔ 另一个同族坑（撞在复现过程里）：容器里复跑 portability 时 `A0 这是 git 检出`
和 `A2 扫描面 ≥200 个文本文件` 双红 —— 因为 `python:3.9-slim` **没装 git**，
`git ls-files` 输出为空。**先装 git 再怪契约**：用来复现环境的那个镜像本身
也是一个环境，它缺工具时给出的红同样是假红。

---

### 151. ⛔⛔ **溯源字段是「渲染」出来的，不是「记录」下来的**（2026-10-22）

r67 把 44 处本机绝对路径换成了"可读标签"（`stdlib/<x>.py`）。当时只验了
"不是绝对路径"，**没验标签是不是真的**。往下查一层，10 条生成环境里 **7 条
标签指向不存在的文件**：

| 环境 | 旧标签 | 真相 |
|---|---|---|
| `chaos` | `stdlib/chaos.py` | `stdlib/turtledemo/chaos.py` |
| `encoder` | `stdlib/encoder.py` | `stdlib/json/encoder.py` |
| `core` | `stdlib/core.py` | `pip/_vendor/idna/core.py` |
| `utils` | `stdlib/utils.py` | `pip/_vendor/requests/utils.py` |
| `_inspect` / `_writer` / `_parser` | 同样 | `pip/_vendor/rich|tomli_w|tomli/…` |

两层错，第二层比第一层坏：

1. **子路径被压平**：`_origin_label(mod)` 收的是 stem，用 `src_root/f"{mod}.py"`
   **重建**一个路径 —— 而主循环 `for mod, tree in trees.items()` 只按 stem 索引，
   真实路径早就丢了。
2. **vendor 被冒充成 stdlib**：`site-packages` 在 stdlib **里面**，所以
   `stdlib/` 前缀也能套到 pip 的 vendor 代码上。字段值"真"到能通过
   "不是绝对路径"的闸，但读的人第一眼看到的是"标准库"。

⛔ 还有一层同源病：`note` 写死 `由 aether/{mod}.py 切片自动生成…` ⇒
**10/10 与 `source_origin` 不同源**（一个说 `aether/utils.py`、一个说
`stdlib/utils.py`，两个文件都不存在）。同一件事渲染两遍就会漂，
而且两边都不知道自己错（第 46 条的老形状，换了个字段）。

**怎么证明哪条标签是错的**（可复用）：函数名不够（`utils` 全仓到处都是），
要拿**函数体的规范化 AST** 去反查：

```python
ast.dump(node, annotate_fields=False)     # 去掉位置信息
# 索引：全 stdlib 1034 个 .py 的每个 FunctionDef → {名字: [dump…]}
# 判据：task.py 里**所有**函数的 dump 都落在同一个文件里 ⇒ 唯一命中
```

`encoder` 三个函数全落 `json/encoder.py`、`core` 五个全落 `idna/core.py` ——
这种"全体一致"才是证据；单个函数撞上不说明任何事。

**修法与判据**：

- `origin_label(真实路径)` 四支：仓库内 / `site-packages` / 其余 stdlib / 其它。
  ⛔ 顺序不能反：先判 stdlib 就会产出 `stdlib/site-packages/pip/_vendor/…`
  （字段虽真，但读起来还是"标准库"，与要修的错法同形）。
- `note` 与 `source_origin` 用**同一个** label；扫描时 `paths_by_stem[p.stem] = p`
  把真实路径当场记下来。
- 契约旧 D2（「≥5 条以 `stdlib/` 开头」）和旧 D3（「worldgen 用了
  `_origin_label`」）**把错法写成了标准** —— 判据要跟着真相改，不能留着
  维持已实现的行为。新增 D4（note⊃source_origin）/ D5（`stdlib/` 里不许含
  `site-packages`、`_vendor`）/ D6a–e（合成树单测：子目录不许压平、同名不同
  目录必须给出**三个不同**标签）/ D7（反证：旧写法在顶层与子目录给出同一个
  标签 ⇒ 所以 D6c 有牙）。

⛔ 一条写法教训：别写「源码里不许出现 `f"{mod}.py"`」—— 修复说明的
docstring 里正引用着旧写法，这种断言会**逼人删掉解释**。判**接线**
（两处都走 `origin_label(paths_by_stem[mod]`），不判字面量。

---

## 108. ⛔⛔ 「代码在哪」与「数据在哪」是两件事 —— 仓库里它们恰好相等，于是没人发现

`paths.ROOT = Path(__file__).resolve().parent.parent`。在仓库里它等于仓库根，
**看起来**就是数据根 —— 于是 11 个模块直接拿它当数据根用，68 份契约也跟着它指。
这个等式只在**开发态**成立；`pip install` 之后同一个表达式指向 `site-packages`。

实测（干净 venv，修前）：`aether status` 给的账本路径是
`…/venv/lib/python3.13/site-packages/data/ledger.jsonl`，而且它**真的能跑**：
`rc=0`、账本 0 条、链完整 ✅、`site-packages/data` 被 `mkdir` 出来了。

⛔ 三条后果一条都不会报错：`pip install -U` 重装即丢账本、两个项目共用一个
venv 就混库、只读镜像第一次写账本就崩。⇒ **「悄悄写错地方」比「崩」更坏**：
崩了会有人查，写错了没人查（与第 97 条同族）。

修法**不是**把 `ROOT` 改成函数（11 个模块 import 它取**代码资产**：`console/`、
`arch_baseline` —— 那些跟着代码走才是对的），而是新增一个语义：

| | 含义 | 装成 wheel 后 |
|---|---|---|
| `ROOT` | 代码在哪（包位置） | `site-packages` —— **正确** |
| `resolve_root()` | 数据在哪（工作区根） | 五支解析，永不落包位置 |

## 109. ⛔⛔ 五支里「仓库态」必须排在「工作区」前面，且判据只能是**仓库资产在不在**

判据试过三种，只有一种成立：

| 判据 | 结果 |
|---|---|
| `(p/"aether"/"paths.py").is_file()` | ❌ `site-packages` 里也有它 |
| 路径里含 `site-packages` | ❌ `-e` 安装、vendor 到别处都不长这样 |
| **`tasks/` 与 `tests/` 都在** | ✅ 恰恰是**刻意不打进 wheel** 的那批 |

⛔ 顺序不能调：若让「工作区」先跑，`cd <仓库>/tasks && aether status` 会掉到
兜底目录 ⇒ **同一台机器两个库**，而两边都可能「看着正常」。

⛔ 代价要写明、不许隐藏：开发态下 `.aether` 被仓库支遮蔽（包位置=仓库时 ④
永远走不到），要用它必须显式 `--root`。这是**负结果契约**（`F1`）钉住的取舍，
不是「已知 bug 懒得修」。

## 110. ⛔ `--root` 的默认值只有一个收口点，改那一处就够

三个入口（cli / serve / ui）加全部子命令的 `--root`，都由
`entry.add_root_arg` / `normalize_log_args` / `build_forward` 三处决定，
而命令实现一律 `Path(args.root)`。所以**不用动那 11 个模块**，只要让这三处
从 `resolve_root()` 取值 —— 实测改完 `args.root == str(paths.ROOT)` 逐字不变，
7412 条生产账本照读。

⛔ 若改成「每个 `cmd_*` 各自解析」，第 46 条的老病立刻复发（布局有两份）。

## 111. ⛔ 安装态的失败必须是**人话**，且「没有燃料」≠「环境坏了」

装出来的包里 `tasks/` 原来是空的，`aether synth` 直接抛 `FileNotFoundError`
栈 —— 用户从中读不出「这个安装没有任务源」，也读不出该怎么办，而这两件事的
下一件事完全相反（补燃料 vs 查环境）。改成前置判断 + 三条出路，仍然 `rc=1`：
没有燃料**就是**失败，不是「这次跳过」。

⛔ 顺带被自己的静态闸抓了一次：`cmd_init` 里手拼 `root / "data" / "ledger.jsonl"`
⇒ `contract_entrypoints` 的 E1 立刻转红。**抓到了才说明那道闸有牙** ——
落点已改成从 `_paths()` 取（第 46 条）。

> ⚠️ 本条的**前提**已被第 112 条改掉：现在 wheel 里带示例任务集，
> `aether init` 会物化到 `<root>/tasks/`，新装的包不再是「没有燃料」。
> 这段前置判断仍然保留 —— 用户手动清空 `tasks/` 之后要走的正是这条路。

## 112. ⛔⛔ 「装得上」与「装完有活干」是两件事，而第二件没人测

第 108 条修完之后，安装态的命令都能跑、账本落在正确位置、`rc=0`。
**但那时链路上没有任何一件事可做**：`tasks/`（14 个任务）、`tests/`（68 份契约）、
`console/`、`supervisor/` 全都不进 wheel ⇒ 一个用户 `pip install` 完，
能建骨架、能看 `status`，然后**无事可做**。

⛔ 它不会被任何"安装测试"抓到：所有断言（能跑吗 / rc 是不是 0 / 文件在不在）
在「没事可做」的状态下**全绿**。判据必须钉在**产出**上：

```
$ aether init && aether synth --max 24
   "attempted": 10,  "valid": 5,  "yield_rate": 0.5
```

修法是**带一份示例任务集**进 wheel，用符号链接做到仓库零重复：

```
aether/seeds/tasks -> ../../tasks        # 仓库里只有一份源码
```

setuptools 构建时**跟随符号链接**把真实文件写进 wheel ⇒ 安装物是**真快照**
（不是指向仓库的指针，删掉仓库也照样能跑）。

⛔ `workspace.SEED_FILES = ("task.py", "tests.json")` 与 `pyproject.toml` 的
`package-data` 是两个地方，会漂 ⇒ `contract_seeds_test` 的 `Z0` 断言两者同源
（第 76 条：同一份数据两处消费，构造口径必须同源）。

## 113. ⛔⛔ `include-package-data = true` 会把 `__pycache__/*.pyc` 一起打进 wheel

符号链接带来一个反直觉的副作用：开了 `include-package-data` 之后，**链接目标下
的所有文件**都被当成包数据。实测三次读数：

| 配置 | wheel 内条目 | 脏文件 |
|---|---|---|
| `seeds/**/*` | 29 | 含 `_worldgen_report.json` |
| 点名两个 glob + `include-package-data=true` | 42 | 14 个 `__pycache__/*.pyc` |
| 点名两个 glob + **`false`** | 28 | 0 |

⇒ 判据是**数 wheel 里的条目**，不是看本地目录干不干净（本地 `find -name '*.pyc'`
看不见它们在不在包里）。

## 114. ⛔⛔ `pip install /path` 会复用 `~/.cache/pip` 里的同名旧 wheel

改完 `pyproject.toml`、重装、再数 —— **还是 42 条脏文件**。代码是新的，
包是旧的：`pip` 按 `名字-版本` 命中缓存就跳过重新构建。

⇒ 一律 `pip wheel --no-cache-dir` / `pip install --no-cache-dir`。
⇒ 更一般的纪律：**「改了没生效」先查缓存，再查代码**。它和第 24 条同族 ——
量具（这里是构建缓存）比被测对象更常说谎。

## 115. ⛔⛔ venv 里 stdlib 在 `sys.base_prefix` —— 这条缺陷**在仓库里永远测不出来**

安装态 `selfcheck` 报 `seed.tasks` 红：`_inspect` 这个示例任务跑不过。
而**同一份** `task.py` 在仓库里逐字节相同、在仓库解释器下 pass。

取证过程（值得记，因为前三次全错）：

| 假设 | 结果 |
|---|---|
| 文件内容不同 | ❌ `cmp` 逐字节相同 |
| 解释器版本不同 | ❌ 都是 3.13.12 |
| 是 `expect` 写错了 | ❌ 仓库里同一份通过 |
| **真实异常是什么** | 看不到 —— `traceback.format_exc()` 自己读源码行时又被同一条机制拒了 |

差异落在**有没有 import**：通过的 `textscore` 不 import，失败的 `_inspect` 有
`from typing import ...`（冷 import）。真根因：

```
_audit_allowed_paths() 只放行 sys.prefix / sys.exec_prefix
而 venv 里 stdlib 在 sys.base_prefix（解释器本体）
⇒ 安装态下任何冷 import 都 PermissionError: V6_SANDBOX_DENY:open
```

⛔⛔ 为什么仓库里测不出来：仓库直接用解释器本体跑，`prefix == base_prefix`
⇒ 漏掉那一项也看不出差别。**只有安装态暴露**。
⛔ 而"看出来"之前先看到的是**假象**：任务像是"代码写错了"，实际是沙箱配置
少了一个前缀 —— 与第 25 条（一个异常两种含义）同族。

修法：白名单补 `base_prefix` / `base_exec_prefix` 并去重（非 venv 时四个值
全是同一个目录，写四遍只会让白名单**看起来比实际更宽**）。

反证写在 `contract_sandbox_test.py` 的 **I 组**——它不建 venv，而是**伪造**
`sys.prefix` 指向空目录（白名单在父进程算好写进 cfg，所以与真 venv 同义）：

```
I2 venv 形态下冷 import 零误伤            → rc=0 passed=1
I3 ⛔ 退回「只放行 prefix」⇒ 必须红        → rc=1 PermissionError: V6_SANDBOX_DENY:open
```

没有 I3，I2 在本机是**恒真**的（`prefix==base_prefix` 时它永远绿）。

## 116. ⛔ 自检子集不能是「全量的缩水版」，它的价值在**能被打破**

68 份契约全量 30–37 分钟。想加个「快检」时最自然的做法是挑几份快的跑一遍 ——
那是**缩水版**：它红的时候你不知道是坏了还是没跑全，绿的时候也不知道它到底
测了什么。

`aether selfcheck` 换了个口径：不跑契约，**跑不变量**（10 项 / 1.5s）。
它与 `check` 的分工由契约钉住 —— 在没有 `tests/` 的根上，`check` 判失败、
`selfcheck` 照跑，而**这恰恰就是安装态的形态**（`contract_selfcheck_test` E 组）。

⛔ 关键不在"10 项全绿"，而在**每一项都能被打破**：
`contract_selfcheck_test` 的 C 组逐个注入破坏（拆掉链接校验 / 放宽人审白名单 /
机器白名单混进 `curl` / 拆掉「不许回退」…），断言**对应那一项必须红**。
没有这一组，`selfcheck` 的绿灯与"什么都没测"在输出上完全一样（第 9/24 条）。

## 117. ⛔ 契约夹具不许依赖「本机没装某个工具」

r60 G 把装工具的人审换成机器自审之后，它**真的装上了 radare2**。
于是三份契约集体转红 —— 不是回归，是它们把「本机没有 radare2」当成了夹具：

```
✅ radare2 已经装好（/opt/homebrew/bin/r2），档案里没有它的待办候选
   ⇒ 没有可 approve 的东西
```

`git stash -u` 后在 HEAD 上跑**同样红**（这就是"不是本轮引入"的取证方式，
第 96 条：代码不是本轮写的，但要说清是谁弄坏的）。

修法：夹具自造 —— 逻辑名仍是 `radare2`（判据要认的名字不变），但 exe 换成
私有文件 `r2_fixture`，由契约在临时目录里现造并注入时钟清单。
⇒ **夹具的可控性必须由契约自己持有**，不许借用"这台机器恰好没装"。

## 118. ⛔⛔ 「代码根」这条判据会让 `-e` 装变成另一种混库 —— 而它只在"站在别人家里"时暴露

第 109 条把 ③ 的判据定成「仓库资产在不在」，理由是 68 份契约都在仓库根跑、
不宜按 cwd 判。这个理由成立，但它顺带把**开发态装法**推进了同一个坑：

```
$ pip install -e .            # 装的就是仓库本身
$ cd ~/my-project && aether init && aether evolve
$ aether status
   "path": "/Users/…/V6/data/ledger.jsonl"     ← 仓库的库，7506 条
```

`~/my-project/data/` 空着，事件全追加到仓库账本上。它和修前的
`site-packages/data/` 是**同一个病**（p.109 的三条后果一条不少：重装即丢、
多项目混库、两边都"看着正常"），只是换成了 `-e` 这件衣服 —— 而 `-e` 恰恰是
"开发者工具"这个产品形态的**默认装法**。

⛔ 修法不能是"改成按 cwd 判"：那批把子进程 `cwd` 设成临时目录的契约会集体
掉到 ⑤（`~/.local/share/aether`）⇒ **测试写生产库**。所以例外必须窄：

| 情况 | 落点 | 为什么 |
|---|---|---|
| cwd 在仓库内 | ③ 仓库 | 契约、常驻进程都在这里 |
| cwd 在仓库外，没 `.aether` | ③ 仓库 | 同上（子进程 cwd 是临时目录） |
| **cwd 在仓库外，有 `.aether`** | **④ 工作区** | 用户明说过"这是工作区" |
| cwd 在仓库内的子目录且有 `.aether` | ③ 仓库 | 根不许被拽出仓库 |

⛔ 四条里后三条都是**负结果契约**（`F1c` / `F1d` / `F1e`）：只写"例外生效"
那条，等于给了一个能被滥用的开口 —— 而这种开口的代价是"测试写生产库"，
在读数上同样看不出来。


## 119. ⛔⛔ 「内容断层」不是修了一次就没了 —— 同族资产要**逐个点名**

第 112 条修了 `tasks/`（装完有活干），当时以为这一族收口了。**没有。**
同一类资产 `console/` 只会更晚暴露，因为它不在"开始工作"这条路上，在"看结果"那条路上：

```
$ pip install . && cd ws && aether init && aether ui
   ❌ 找不到控制台页面：site-packages/console/index.html     rc=1
```

而 `aether status` / `synth` / `evolve` 全都正常 —— API 也是好的，只是页面 404。
⛔ **它比 `tasks/` 那次更险**：`tasks/` 缺了立刻"无事可做"（一眼看出来），
`console/` 缺了只是"这个命令起不来"，用户会以为 UI 就是这样。

修法和 `seeds/tasks` 完全同构，这正说明它该被模式化：

| 资产 | 包内快照 | 读取侧收口 | 自检项 |
|---|---|---|---|
| `tasks/` | `aether/seeds/tasks`（symlink） | `paths.seeds_dir()` | `seed.tasks` |
| `console/` | `aether/seeds/console`（symlink） | `paths.console_dir()` | `console.page` |

⛔ `console_dir()` 的**顺序不许反**：仓库那份在就用仓库那份（改了就生效、
一个事实源），不在才落回快照。判据是"仓库那份在不在"，不是"包在不在"——
后者两边都成立，等于没判。反证在 `contract_seeds_test` **H4**：一棵假包里
**同时**放两份且内容不同 ⇒ 必须拿到仓库那份（顺序反了就红）。

⛔ 自检项只看"目录在不在"**不够**：真出过"目录在、页面是空的"（glob 点错 ⇒
只带进一个空目录条目）。所以 `console.page` 还要验文件非空（H7 用 1 字节页面
做反证：必须判 `broken`，否则白屏而自检全绿）。

⛔ 教训落到操作层：**凡是"仓库根下的目录、运行时要读"的东西，都进不了 wheel。**
新增一个就要同时加三样 —— 包内 symlink、`package-data` 点名（不许通配，
那会把 `.DS_Store` 一起发货）、`selfcheck` 一项。少一样，装完就是"看着装好了"。

用法与"用在哪"见 `docs/USAGE.md`。


---

## 120. ⛔⛔ 「打算用什么模型」与「实际跑没跑成」必须是两条事件

`evolution.run_config` 写在**跑之前**，它只能记意图：端点连不上时它照样写
`kind="llm"`、`fallback=""`（构造 `OllamaProvider` 不校验可达性，第一次
真发请求才失败）。于是「接了模型、跑了、失败了」与「接了模型、跑了、
成功了但没产出」在账本里**逐字相同**。

⇒ 补一条**运行后**的 `evolution.llm_result`，数据直接取自
`proposer.diagnostics()`（同源，不另算一遍）：`error` 非空就是"链路走到了
但失败了"，`raw_len>0` 就是"真拿到了模型输出"。

⛔ 顺带更正一个读错的数：全量账本 71 次 `run_config` 曾被读成
`provider=None×71`，实测 `"provider"` 这个键**命中 0 次** —— 是把"没有这个
键"当成了"值是 None"（第 24/133 条第八次命中）。真实读数是：
`proposer=template ×71`，且**没有任何字段记模型名**。

## 121. ⛔⛔ 存档要按 `blast_layers` 分层，层内做帕累托 —— 不是存 Top-K

每轮只留一个 best ⇒ 其余**通过准入闸**的候选随轮次回收：它们的 reward
与 blast 都算过了（评估成本已付），只因"这一轮不是第一名"被永久丢弃。
下一轮基线变了，同一个胶囊值不值得提交**要重测才知道**，而旧代码连重测的
机会都不给 ⇒ 单线爬坡。

三条缺一不可：
1. **分层键 = `blast_layers`**（改了哪几层）。同一层内的解才可比；
   `["skills"]` 与 `["skills","tools"]` 的 reward 差异里混着"改动面不同"。
2. **层内帕累托** `(reward, -size_delta)`。被支配的（两项都不差、至少一项
   更好）不入档。⛔ 刻意不做加权求和：`size_delta` 是字节、`reward` 是
   比例，加权等于给两者编一个汇率，而那个汇率是所有后续结论的隐含前提。
3. **存档不参与判据**：`resample` 取回来的每条都带 `stale=True`，必须在
   **当前**基线上重算 reward 才许进任何判据。默认 `--archive-resample 0`
   ⇒ 一条 `archive.*` 事件都没有（与历史逐字同口径）。

⛔ 还有一个只靠数值判不出来的坑：记 `baseline_reward`（数值）**不够** ——
"还没提交"的那些轮里它恒为 `0.0` ⇒ 靠数值判断"新旧"会把所有条目混成
同一个基线。必须记 `baseline_harness_id`（内容寻址，提交一次就变）。

## 122. ⛔⛔ 物化真实题源时，`task.py` 必须是**修复版**，不是 bug 版

V6 环境的语义是"**这段代码是对的**，变异它来造题"，合成器要的是 F2P
（变异**前**通过、变异**后**失败）。第一版把 patch **前**的源码写进
`task.py`（想的是"让 agent 去修 bug"），判据却来自 patch **后**的行为 ⇒
判据从一开始就 100% 失败 ⇒ 三个环境全部：

    attempted=12  valid=0  yield=0.0  behavior=0

—— 基线本来就红，就没有"可失去的东西"，任何改动都测不出差别。这与
"发展集基线 0/5 ⇒ `advantage` 全 0"是**同一个病**，只是发生在题源层。

⇒ 契约必须**同时**断言两件事：修复版 `yield > 0`、patch 前 `yield == 0`。
只断言前者 ⇒ 换回 bug 版也可能因为"变异点少了"碰巧过。

## 123. ⛔⛔ 产率由**判据覆盖率**决定，不由"源码真假"决定

把真实仓库的 22K 模块接进来，只配"那道 bug 的 2 条判据" ⇒ 合成器在整模块
上撒 12 个变异点，命中率 0：

    swb_django_10914（global_settings.py 22K / 2 条判据）→ yield=0.0
    同文件改配 136 条判据（自动枚举模块级常量）        → yield=1.0（12/12）

⇒ 换真源码**不解决**产率问题；补覆盖率才解决。这与 V5 的结论同源
（bench_gain 12 条判据只覆盖 32 个点位里的 3 个）。

⛔ 但两类判据**两套标准**，别用一把尺子卡：
- 手工探针（这道题的判据）：必须能区分 gold / patch 前两版。
- 覆盖率探针（同一模块的其它行为）：只需在当前版本为绿 ⇒ **不做**
  "必须区分两版"的反证（做了就会把 134/138 条全丢掉，覆盖率还是上不去）。

⛔ 纯类库模块（`OrderedSet` 那种）没法靠自动枚举拉起覆盖率：没有模块级
常量、也没有无参函数 ⇒ 只能人给问法。实测该模块 7 条判据、`yield=0.0`。

## 124. ⛔⛔ 「advantage 恒 0」是单次读数，不是结构必然 —— 提交后复验推翻了它

同一个 `--proposer llm`、同一份 HEAD 代码，只换了挖到的弱点，读数完全不同：

| 弱点 | 模型产出 | 读数 | 结局 |
|---|---|---|---|
| `fix_boolops` 一类 | 3 颗胶囊，全过语法闸 | `advantage` 全 `0.000` | 全被拦 |
| `textscore`（dev 0/5 全红） | 1 颗 `fix_textscore_skills` | `reward=advantage=1.0`，dev 0/5→**5/5** | 被泛化闸按 `overfit` 拦 |

⇒ 两条纪律：

1. **结论必须带前提。** 写"LLM 提议没用"之前先问"在哪个弱点上"。
   `advantage` 是 `候选 − 当前基线` 的差，基线红得多深、模型打没打中那个点，
   都能单独把它压成 0。
2. **不许拿旧临时目录当证据。** 复验时才发现：`/tmp/v6_arch_ws` 的存档行里
   **没有** `baseline_harness_id`（跑在加字段之前）、`/tmp/v6_llm_ws*` 的
   `run_config.llm` 是 `null`（跑在打补丁之前）。出数一律在当前 HEAD 上重跑。

## 125. ⛔⛔ `overfit` 拦的不是"假修复"，是"只修了发展集那一侧"

上面那颗胶囊的完整判据读数：

    baseline    dev 0/5 红，held-out 基线 0.0（3 题：easy 2 / hard 1，headroom 有）
    candidate   dev 5/5（easy 1.0 / hard 1.0），held-out 仍然 0.0 → 0.0
    verdict     overfit，held-out gain 0.0 ⇒ accepted=false，committed=null

⇒ **发展集侧的分辨率好得很**（0/5 → 5/5，不是"判据没分辨率"）。真正的问题是
发展集与 held-out 的**弱点不同源**：模型看到的是 textscore 的 7 个失效检查名，
它就逐字点名修那 7 个 —— 对 held-out 那些题目一点没动。

⇒ 下一步该动的是"候选生成时能不能看见 held-out 的弱点**类别**"，
而不是换更大的模型、也不是去修判据。⛔ 若把这道闸放宽（"dev 涨了就提交"），
得到的就是一颗把 7 个检查名硬编码进去、换个模块就归零的胶囊。

## 126. ⛔ 把检查名喂给模型 = 让它抄答案（假设被实测推翻了一半）

`weakness.evidence` 里带的是 `checks_failed:clamp_low,clamp_high,...` 这种
**具体检查名**。qwen2.5:7b 拿到这份名单后的行为极其一致：把 7 个名字
**逐字写进技能正文**（`L3.skills.patch:textscore` = "修复 clamp_low,
clamp_high, normalize_basic, ..."）⇒ 发展集 0/5 → 5/5 满血，held-out
0.0 → 0.0 ⇒ 判 `overfit`。

检查名是**发展集**的信息。把它当输入，等于让模型抄答案：它抄得越好，
越不可能给出跨环境的通用修法。于是加了 `--evidence coarse`：只给
`failure_modes`（behavior_mismatch / crash / import_failed / timeout /
unknown）与 `n_failing_checks`，**不出现任何检查名**；账本
`weakness.mined` 仍记原文（审计要能回答"它当时到底看到了什么"）。

⛔ **但它没解决问题** —— 2×2 实测（rounds=1 / group=2 / max-tasks=4）：

| 证据粒度 | 给不给推论 | 模型产出 | 结局 |
|---|---|---|---|
| exact | 不给 | `fix_textscore_skills` | dev +1.0 / ho 0 ⇒ **overfit** |
| coarse | 不给 | `fix_textscore`（dev +1.0）+ `fix_control_flow`（0.0） | overfit / no_advantage |
| exact | 给 | `fix_textscore_common`(0.0) + `fix_textscore_eventflow`(routing 语法错) | 全拦 |
| coarse | 给 | `fix_textscore_common`(0.0) | no_advantage |

⇒ 粗化**不改变**"修法只对点名环境生效"这个选择，反而让模型失去依据；
补一句逻辑推论（`--ho-implication`）也没用，它转头写出
`L1.routing.repair.patch:eventflow` 这种被 `apply` 闸（`routing target
需形如 routing.<kind>`）当场挡下的东西。**假设不成立，如实记在这里，
别重复试**。

## 127. ⛔⛔ `patch:<env>` 在别的环境上 0 增益是**构造必然** —— 不是"讨好判据"

上面那张表暴露的真问题不在模型，在判据：泛化闸把 `ho_gain <= floor`
一律判 `overfit`，可对一颗**只改定点技能**的胶囊来说，held-out 上必然是
0 —— 这不是"证据说明它没泛化"，这是**构造上不可能涨**。拿它判 overfit
⇒ 定点修法永久封死：实测 dev 0/5→5/5 也被拦，连续 6 轮 `committed=null`。

⇒ `--allow-scoped-commit`：这类候选判 `scoped`（放行，**不是** generalize）。

判定用 `capsule_scope()`，而它的判据是**内容承载，不是层名**：

· 只看层名（第一版）⇒ 把所有 LLM 胶囊判成 generic，因为模型为了让新技能
  **可达**，必然会顺手写 `L1.routing.<kind>` 与 `L2.tools`。可那两处写的
  值是 `patch:textscore` —— 一个只对某环境生效的技能名：路由指向它，
  别的环境走到也调不动；工具表挂它，它不是真工具。
  ⛔ 把层名当成能力，就会把"结构必需的陪衬"读成"通用能力"。
· 放宽只到"值本身是定点技能名"为止：路由指向 `fix_control_flow`（通用）
  ⇒ generic；工具表出现 `read_file`（真工具）⇒ generic；
  `L4.memory_policy` / `L5.world_facts` / `L0.*` ⇒ 一律 generic。
· 被当成"中性"的目标写进账本 `scope.neutral_targets`（放行必须可复核）。

实测（3 轮 / LLM / `--allow-scoped-commit`）：

    probe r1  fix_textscore_skills  verdict=scoped  dev +1.0  ho 0
              neutral = [L1.routing.repair=patch:textscore, L2.tools+=patch:textscore]
    ⇒ harness.commit 1 次，committed=258a11ba…，improved=True
    r2/r3    no_weakness_evidence（dev 5/5 全绿 ⇒ 没弱点了，不是失败）

⛔ 两条不许含糊的话：
1. **这是"发展集修好了"，不是"变强了"。** 账本的 `scoped` 与 `generalize`
   分开数；把两者相加去算"泛化了几次"就是自欺。
2. 它放宽了一道闸的**适用范围**，所以必须显式开（默认关）、必须进
   `run_config`、且新增放行态要过 `contract_generalization` 的 A3/A4
   （那两条是写死的"须人工确认"，这次是 2026-10-21 人工确认过的）。

## 128. ⛔ 契约里"固定时间戳 + 挂钟 now" = 定时炸弹

`contract_ghprobe_test` 的 B3 原本这么写：

```python
now = time.time()
G.stale_days("2026-10-19T16:16:32Z", now=now + 3 * _day) == 3
```

被减数是**写死的时间戳**，另一头却跟着挂钟走 ⇒ 写这条断言的那天刚好跨
3 天，能过；隔两天再跑就是 4 天。2026-10-21 的验收里它红了，而红的原因
与 `stale_days` 毫无关系。

⛔ 更贵的是它的**连带面**：`contract_autonomy` 把"消费该模块的契约"
当机器自审的对拍基线（`srcmut.select_contracts` 按 import 关系挑）——
基线一红，`auto_apply` 直接拒判（"删前基线就是红的 ⇒ 对拍无意义"）⇒
**6 条断言一起红**，而真正的根因只有一行 `time.time()`。
⇒ 读验收报告时，先看有没有"级联"：一处红会点亮它的所有下游。

修法：`now` 从**同一个固定时间戳**派生（`calendar.timegm(...) + 3*_day`）。
断言名原本就写着"不依赖跑的这一刻"，是实现没做到，不是判据改了。
另补两条反证：挪 7 天 ⇒ 天数 +7；`now` 早于 `pushed_at` ⇒ 0（不许负数）。

## 129. ⛔ 层名前缀只有一份 —— 新代码想"判层"就去用 `genome.split_target`

我写 `capsule_scope()` 时直接在 `generalization.py` 里写了
`"L3.skills." / "L1.routing." / "L2.tools"` 三个前缀字面量。
`contract_genome_source` 当场转红（A1/A2：target 字面量只许出现在
`genome.py` 的四个 `_t_*` 里）。

⛔ 这不是"契约太严"：层名有两份 ⇒ 改层名时必漏一处，而**漏的那处不会
报错** —— `capsule_scope` 会静默匹配不到，把所有定点技能判成 `generic`，
表现成"模型给的都是通用修法"，也就是**又回到"定点修法永远提交不了"**。
症状会被归因到模型/判据，真因是一处没同步的前缀。

修法：`genome.split_target(target) -> (层, 子键)`，前缀由 `_t_*` 现算
（`_t_skill("") == "L3.skills."`），所以"改层名"依旧只有四个落点。
`split_target` 不认得的一律 `("other", target)` ⇒ 保守算通用（收紧，不是放宽）。

## 130. ⛔ `n_envs` 是**世界**规模，不是**选择面**

`--envs auto` 把 `tasks/` 下全部合法目录读进来（当前 13 个），可
`--dev-env` / `--heldout-env` 的默认值仍是 `textscore` / `eventflow`
⇒ 另外 11 个环境**只以冻结题身份进入非回归闸**，既不进发展集也不进
held-out。原实现对这件事**完全静默**：读 `n_envs=13` 的人会以为
选择面也是 13。

⛔ 没有自动挑 —— 替用户挑 dev/heldout 是改实验语义（第 103 条）。
只把事实算清楚并写进账本：`run_config.envs_role = {dev, heldout,
n_world, n_selection, n_frozen_only, frozen_only[], note}`，
并在 `frozen_only` 非空时往 stderr 说一句（人能看见，不只账本能）。

实测（`--envs textscore,eventflow,scheduler`）：
`envs_role.frozen_only == ["scheduler"]`、`n_selection == 2`，
`n_envs` 与 `n_world` 都是 3（两个字段不许打架）。

## 131. ⛔⛔ `scoped` 的豁免理由只有一句，**负数不在其中**

`scoped` 放行的唯一依据是：「`patch:<env>` 在别的环境上 0 增益是**构造
必然**」（第 127 条）。可原实现写的是 `if ho_gain <= heldout_floor:`
（floor 默认 0.0）—— **负数一起放行**。负数不是必然：它恰恰是"那几处被记
成 `neutral_targets` 的陪衬**真的碰到了** held-out"的实据，等于把豁免的
前提自己证伪了 ⇒ 放行一次**真回归**。

可达路径（不是理论假设）：路由是**链**，`op="set"` 会把基线那条链**顶掉**
（`op="append"` 不会 —— r63 提交的 `258a11ba` 用的是 append，所以
ho_gain 恰好 0.0 没踩到）。`set L1.routing.repair=patch:A` ⇒ 在 held-out
里 `patch:A` 因 env 门控调不动 ⇒ 链上可用的只剩空 ⇒ 基线原本依赖的通用
兜底消失 ⇒ 掉分，而这颗胶囊的 `capsule_scope` 仍是 `env`。

⛔ 修法**不新增裁决名**：`VERDICTS` 是封闭集合（A3 守着），加名字要走人工
确认；而**收紧**不需要新状态 —— 负数落回既有的 `overfit`（拦截），差异由
`heldout_gain` 这个数值字段承载。容差 `< -1e-9` 与 `probe_removal` **同一个
数**（两处对同一个偏差必须给出同一裁决）。

⛔⛔ 契约 G 组的两次教训，第二次比第一次值钱：
1. **先只加断言、不修代码 ⇒ G2 必须红**（否则不知道断言是不是死的）。
   实测红：`scoped blocks=False ho=-0.667` ⇒ 洞复现。
2. 第一版夹具**打偏了**：held-out 基线给成 3/3 ⇒ 候选还没走到 scoped 分支，
   就先撞 `base_at_ceiling` 判 `inconclusive` —— G2 居然"绿"了（因为
   `blocks=True`），只有 G3（scope 为空）露了馅。
   ⇒ **"被拦"不等于"按我预期的那条规则被拦"**，夹具必须自证走的是那条路
   （G1 现在断言 `base_heldout < 1.0`）。

⛔ 同一族还剩一个**口径**问题（未动，先记着）：`RoundReport.improved`
的定义是 `committed is not None` ⇒ 一次 `scoped` 提交也算"变强了一次"。
裁决名在 `generalization.verdict` 里分得开，但全仓没有任何统计在数 `scoped`
⇒ 谁拿 `improved` 当计数，就会把"发展集修好了"读成"变强了"。
改它等于改历史口径，要单独拍板。

## 132. ⛔⛔ 「验收不写生产账本」要**每个会落盘的子命令各自钉一次**

第 129 轮修好 `contract_world_facts` 的 D6（`evolve` 落回仓库账本）之后，
我写下了"验收零写入"。**这个结论是错的**：第二轮全量验收期间
`data/ledger.jsonl` 的 mtime 变成了 13:31，末尾多出 4 条 `cap.invoke`
（`seq 7716–7719`，12:26 与 13:31 各一对）。

真因：`contract_rea_bridge_test.py` 的 C 组用
`cwd=ROOT` + 不传 `--root` 跑 `caps invoke` ⇒ 解析落回仓库 ⇒ **每跑一次
验收写 2 条**（C2 一次 + C4 一次，与账本逐字对上）。
同一个病、换了个契约 —— "上次修过了"不是理由，**收口点必须是"每个会写
盘的子命令"**。

⛔ 顺带做了一次穷举（16 处契约里的 `aether` 子进程调用）：5 处没传
`--root`，其中 4 处只读（`--version` ×2 / `caps list` / `discover`），
实测账本行数不变；**只有 rea_bridge 那 2 处真写**。⇒ 结论要这样得到，
不能靠"应该没事"。

⛔ 断言不许写成"我传了 `--root`"（那是抄答案），要写成**事件落在哪**：
C5 遍历临时目录里的 `ledger.jsonl` 数 `cap.invoke` ≥ 2。
反证时**用 `AETHER_ROOT` 当诱饵**验证它真会红 —— 这样反证本身也不写生产库。

## 133. ⛔⛔ 纯类库模块的覆盖率可以**模板化**，但模板只许碰协议

r62 的结论是「`OrderedSet` 那种模块没法自动拉覆盖率，只能人给问法」
（第 123 条）。本轮把它做成了模板，边界比预期清楚，也比预期窄。

**允许模板化的理由**：判据的真值从来不来自提议方 —— `auto_probes` 只枚举
**候选表达式**，真值一律由 `calibrate_coverage` 拿 gold 源码真跑得出，
求值失败的当场丢弃 ⇒ 模板给的夹具不合适只会被丢掉，**留不下假判据**。
模板扩大的是**候选集**，验收标准一点没松。这与「手写 expect」是两件事。

**模板长什么样**（`_CLASS_TEMPLATES` / `_CLASS_OBSERVERS`）：

    构造：C()  C([])  C([1, 2, 3])  C('ab')  C(0)  C('')
    观察：len(E)  list(E)  bool(E)  list(reversed(E))  E == E  E[0]  E[-1]

⛔ 这些**全是协议**（`__len__` / `__iter__` / `__bool__` / `__reversed__` /
`__eq__` / `__getitem__`）。**普通方法一个都不碰**（`last()` / `snapshot()` /
`count_if()`）—— 调用它们要传参，那就是猜。这条边界是实测出来的：

    196 行 / 整文件一个类：20 个点位，10 个变得动
      判据 2 条  ⇒ 撞到 1 个点位        yield=0.1
      判据 27 条 ⇒ 撞到 2 个点位        yield=0.2   ← 翻倍
      剩余 8 个变得动的点位**全在普通方法里** ⇒ 20% 是这条纪律下的天花板

⛔ 但**换一种形状就没收益**，同一套模板：

    292 行 shlex（一个类 + 一堆模块级函数）：2 条 vs 11 条判据 → yield 都是 0.1333
    30 行小夹具：2 条 vs 22 条 → yield 都是 0.5

⇒ 「类模板」补的是**类**，补不了散落在模块里的函数；模块小到变异点本来就
少时，多判据也没有增益。**同一个工具在三种形状上三种结果**，只报其中一种
就是在挑数据。

⛔⛔ 踩到的坑（比收益本身更值得记）：第一版观察器里有 `tuple(E)`。
`list(E)` 之外多了它"看起来更全"，但 `expect` 要落进 `tests.json`，而 JSON
没有 tuple —— `tuple([1,2,3])` 存成 `[1,2,3]`，执行器求回 `(1,2,3)` ⇒
**25 条自动探针里 5 条基线就是红的**（`got=(1, 2, 3) expect=[1, 2, 3]`）。

最刺眼的是：这 5 条在**我自己的求值器里全绿**，只有落盘后经生产执行器才红。
⇒ 判据「能生成」不等于「能落盘用」（同第 109 条），而"只测自己那条路径"
等于用我写的校验器验我写的生成器。契约因此加了 F 组：**物化成真环境后
基线必须 100% 绿**，走的是 `Environment.from_dir` + `verify_source`，
不是 `eval_in_ns`。

⛔ 另一个只测一个变异种类就会漏的：只测「缺 `__reversed__`」时 22 条判据
的 yield 与 2 条**完全相同** —— 因为唯一撞得到的变异点就在 `__reversed__`
上，多出来的 20 条一条都没碰上。补上 `E == E`（撞 `__eq__` 反转）之后
才对 0.1 → 0.2。**契约里必须有两种以上的变异类型**，否则"够用"是假的。

## 134. ⛔⛔ `str()` 会把「字段缺失」变成**合法字符串**

`evolution._deadend_accum` 的原写法：

```python
v = str(p.get("verdict"))
if v in self.NO_EVIDENCE_VERDICTS: ...   # {"inconclusive"}
if v == "generalize": streak[key] = 0
else: streak[key] = streak.get(key, 0) + 1
```

字段缺失时 `str(None)` == `"None"` —— 它既不是 `generalize`，也不在
`NO_EVIDENCE_VERDICTS` ⇒ **静默计入「被拦 +1」**。不报错、不告警，
只是冷却 streak 被污染物、某条候选被误判成死路。

⛔ 判据必须拿**原始值**判（`in 集合` / `is None`），不能先 `str()` 再比。
只有"要写进日志/拼接"时才 `str()`，那是格式化，不是判定。

**这个洞现实里真会踩**，因为同一条裁决在账本里有**两种形状**（实测
7719 条事件）：

| 事件 | 裁决字段 | 另一形状 |
|---|---|---|
| `gen.probe`（140 条） | `payload.verdict`（扁平） | `generalization` 键 **140/140 不存在** |
| `harness.commit`（120 条） | `payload.generalization.verdict`（嵌套） | 扁平 `verdict` **0/120** |

⇒ 消费方猜错键**不会报错**，只会拿到一整列 `None`。所以"同一个概念
在账本里只有一种形状"是必须显式维持的纪律，不是自然事实。

处置：**只让异常可见，不改判据** —— `unknown` 计数器 +1，`streak` 照旧
+1（fail-closed，历史决策可复现）。要改 streak 语义是另一件事。
契约 `contract_ceiling_test` 的 T11 组 4 条钉住（缺失 / 未知串 /
反证 `overfit` 不涨 / 生产读数 0/140）。T1–T5 原来只覆盖
`inconclusive`、`generalize`、键分离，**没有一条**测"读不懂"。

## 135. ⛔⛔ 可达条件是**合取**的代码，等于没被跑过 —— 存档「取回并装配」

r62 加的分层非支配存档（`aether/archive.py`）本意是打断单线爬坡。它的
零件测得很硬：J 组 7 条把 `resample()` 的三重排除与层间轮转钉住，G 组
把胶囊快照往返钉住。**但两者之间的那段装配，一次都没被执行过。**

| 读数 | 结果 |
|---|---|
| 生产账本 `archive.*` 事件 | **0 条**（默认关，从未开启） |
| `contract_archive_test` 的端到端轮数 | `--rounds 1` ⇒ 轮首存档必空 |
| 四次专门运行（template 2 轮 / llm 3 轮 / llm+`--allow-scoped-commit` 3 轮 / llm+`--group 4` 3 轮） | **11 次 resample 全部 `n_picked=0, n_restored=0`** |
| 测试里断言 `archive.resample` 的地方 | **0 处**（H3 只断言 `archive.offer`） |

⛔ 注意：那 11 次 `n_picked=0` **每一次都是设计正确**，不是坏了。三重排除
各管一件事，而且三次是三个不同原因：

| 情形 | 谁把它排除了 | 为什么正确 |
|---|---|---|
| 本轮没有提交（template 两轮） | `exclude_baseline` | 存档里每条都量在**当前**基线上 ⇒ 重测结果必然一样 |
| 本轮提交了，但存档里就那一条 | `exclude_harness` | 提交那条的 harness **已经**是当前 harness ⇒ 等价物 |
| 本轮提过同名胶囊 | `exclude_capsules` | 同胶囊 + 同基线 ⇒ 结果必然一样 |

⇒ 能真正取回的条件是**一个合取**：「同一轮里 ≥2 个够格候选」**且**
「其中一条被提交」。生产 81 轮里 **80 轮只有 1 个候选进闸**（均值 1.01，
只有 1 轮出现过 2 个）⇒ 这个合取在整个历史里几乎不成立，所以
**「取回 → 还原成 Capsule → 并进候选 → 参与评分」那段从没执行过**。

而装配恰恰是最容易坏的地方，且三种失败**都不报警**：名字撞车被
`continue`、`cap.genes` 空被跳过、`capsule_from_dict` 抛错记一条
`restore_failed` 后静默跳过（规则 74 的形态）。

处置：把装配从 `_run_round` 里抽成 `archive.reseed(archive, harness_id,
capsules, n_wanted, round_no) -> (restored, payload, errors)`。抽函数不是
为了好看 —— 内联时**契约构造不出那个合取**，只能靠运气；抽出后三重排除
各自可打。⛔ 函数**不碰 ledger**：失败以 `errors` 返回、由调用方落账 ⇒
单测不需要账本，账本里也不会出现单测伪造的事件。

契约 `contract_archive_reseed_test` 17 条（A 存在性 / B 真取回+往返逐字
相等 / C 三重排除**各配一个正对照** / D 取回≠装配 + 坏快照留痕 /
E 真接回循环）：

- ⛔ 排除类断言一律用**正对照**做反证，不用 monkeypatch：同一条目在换掉
  那个条件后**必须能取回**（C1b / C3b）。若换掉后仍是 0，说明 0 是夹具
  坏了，不是排除造成的。
- ⛔ D1 断言 `n_picked=1` 而 `n_restored=0` 两个数**不同** —— 空壳胶囊能
  被取回但装不回去，如果两个数永远相等，就说明"取回"与"装配"又混成了
  一件事。

口径顺带钉住：**`--archive-resample` 在没有提交的运行里按设计是空转的**
（已写进 `docs/USAGE.md`）。别把"开了开关没反应"读成开关坏了。

## 136. ⛔ `improved` 答的是「有没有提交」，不是「变强了」

`RoundReport.improved` 的定义是 `committed is not None`。r63 加了 `scoped`
之后，一次只改定点技能的提交（实测 `dev=+1.0 ho=0`，held-out 一动没动）
也算 `improved=True`。于是同一句话在三个消费方被读成三种意思：

| 位置 | 它印出来的 | 数据实际支持的 |
|---|---|---|
| `scripts/demo_evolve.py` | 「是否进化：✅ 是」 | 发展集修好了 |
| `scripts/llm_e2e.py` | 「赢过 = improved == True（必须同时过泛化闸）」 | 闸放行了，可能是构造必然的 0 增益 |
| `docs/USAGE.md` | 「有没有候选被接受」 | ✅ 这句是准的 |

⇒ 不是数据错，是**标签承诺了数据没有的东西**。

⛔ **不改 `improved` 的语义**。它是历史口径（生产 120 次提交：110 次
`generalize` / 10 次无裁决），改掉等于让新老读数不可比。处置是**加一层
聚合 + 修标签**：

- `RoundReport.commit_verdict` —— `""` = 没提交；`"no_gate"` = 提交了但闸
  没跑；否则是裁决名。⛔ `no_gate` 不许归空串：空串已经被"没提交"占用
  （第 134 条同族：缺字段不许变成合法值）。
- `evolution.summarize_commits(reports)` → `{total, by_verdict, generalized,
  scoped, no_gate}`，与 `improved` **同一份 reports**、进**同一个字典**。
- 两个脚本读拆开后的数；`demo_evolve` 的「是否进化」那一行删掉。

端到端实测（`--allow-scoped-commit`，qwen2.5:7b，1 轮）：
`improved=True` 而 `commits = {"total": 1, "scoped": 1, "generalized": 0}`
—— 正是旧标签会说成"进化了"的那种情况。

契约 `contract_commit_verdict_test` 15 条（A 缺口 / B 聚合分得开 /
C `no_gate` 与空串不同形 / D 真进输出且脚本改读 / E 生产读数）。
其中 **B3 主动断言 `scoped` 仍算 `improved=True`** —— 它不是实现细节，
是在**保护一个决定**：谁想把语义改成"只有 `generalize` 才算"，这条会先红，
逼出一次显式拍板，而不是悄悄改掉历史口径。

## 6. 与 V5 的关系

V6 不是 V5 的替代品，是它的**结构化重写**：

- 保留并升级的：冻结非回归（→ 准入闸）、红契约 + 反证组（→ `tests/contract_*`）、
  判据同源、写入端完整性检查（`has_embedding` → `Verdict.validate()`）、
  产物归属与去重（→ 内容指纹写入侧去重）。
- 新增的：self-harness 进化闭环、RLVR 奖励内核、内容寻址账本、
  环境优先的任务合成、5 层记忆 OS、外部监督器（跨语言）。
- 明确不做的：不训练权重（那是训练侧的事）、不接真 LLM 作为默认路径
  （默认 stub，保证判据可回归）、不做「允许少量回归换取大增益」的权衡开关。

详细取舍见 `docs/ARCHITECTURE.md`，前沿依据与出处见 `docs/FRONTIER_2026.md`。

## 137. ⛔⛔ 「超过上限 ⇒ 什么都不做」会自锁：契约越多，能验证的模块越少

源码清理的非回归闸要「删掉这段代码后，冻结契约还过不过」。选契约的规则是
`select_contracts`：按 import 关系扫出所有消费方，**超过 `max_contracts`
就返回空**（理由正当：跑前 12 份就宣称通过，等于拿断掉的尺子量东西）。

但契约份数**随项目增长单调上升**，而"被很多契约 import"的模块**恰恰是
核心模块** ⇒ 越核心越早撞线 ⇒ **永远得不到验证**。全仓实测：

| 模块 | 需要份数 | 结果 |
|---|---|---|
| `ledger.py` | 35 | 空 |
| `genome.py` | 31 | 空 |
| `environment.py` | 20 | 空 |
| `evolution.py` | 19 | 空 |
| `nongression.py` / `verifier.py` | 18 | 空 |
| `generalization.py` / `providers.py` | 13 | 空 |
| 其余 39 个模块 | ≤ 12 | 能跑 |

触发点很具体：`providers.py` 原本恰好 12 份，r63k 新增一份契约
（`contract_ghost_route_test`）把它推到 13 ⇒ 全仓唯一一条「可证明」的
提案当场从「能对拍」变成「未验证」。**加契约反而让验收能力下降。**

⇒ 解法不是调大上限（跑两遍，12 份 ≈ 十几分钟，调到 40 等于这道闸永不执行），
而是**把话说准**：拆成 `plan_contracts()`，分开回答「选哪些」与「够不够格」。

- `sampled=False` ⇒ 选全了，通过才是 `verified_ok`
- `sampled=True` ⇒ 只跑了子集，通过只能叫 `verified_sampled`（**仍 unverified**）
- `allow_sample` **默认关**：`autonomy.auto_apply` 会真的往根上写，
  抽样不足以授权落盘 —— 抽样只出现在出报告的路径

## 138. ⛔⛔ 计数只算「真跑过的」，不算「打算跑的」

同一处还有一条独立的谎：`probed += 1` 写在 `if sel:` **之前**，于是
「选不出契约」（跑不了）也记成"探过一条"。实测读数
`n_probed=1 / runner_calls=0` —— 外部读到的是意图，不是动作。

⛔ 这与第 85 条（状态名叫 `applied` ≠ 做了）、第 14 条（写入成功 ≠ 可用）
同族：**计数点必须落在动作之后的唯一那一支里**，不在分支入口。

配套：抽样读数（`n_contracts_run` / `n_contracts_total` / `sampled`）必须
落在 `evidence.nonregression` 里 —— 只写"未通过"会让「跑了但没过」与
「一份都没跑」不可分辨。

## 139. ⛔⛔ 净化子进程环境是对的，但**数据根不是秘密** —— 它会退回 `__file__`

`CliAdapter` 故意不继承宿主环境（`env_allow` 只有 PATH/HOME/LANG/TMPDIR），
这是对的。但外部实现（`scripts/rea_bridge.py`）需要知道「证据该写哪」，
而它唯一能拿到的是环境变量 ⇒ 不给就只能退回

    ROOT = Path(__file__).resolve().parent.parent

—— 这是**代码位置**，不是**数据位置**（Y109 换了个地方复发）。实测：
`aether caps --root /tmp/ws invoke rea.doctor` 把账写对了，却把 7 个证据
文件写进了**生产仓库**的 `data/rea/`；装成 wheel 后会写进
`site-packages/data/rea`。

修法三处，缺一不可：

1. 桥改用 `paths.resolve_root()`（① --root ② `$AETHER_ROOT` ③ 仓库
   ④ 向上找 `.aether` ⑤ 用户数据目录），**不另写一份顺序**；
2. `CliAdapter.env_extra` —— 显式注入，不走白名单（是我们算出来的，不是继承的）；
3. `mount_capabilities(..., root=)` —— **唯一接线点**，CLI / HTTP / doctor
   都经过这里；`root=None` ⇒ 走 `resolve_root()`，不许"什么都不给"。

契约 C6 判据是**两侧都数**：临时根下必须 ≥1、生产仓库必须**零增长**。
反证：桥退回 `paths(ROOT)` ⇒ C6 立刻红。

## 140. ⛔⛔ 「提交」不等于「变强」：同一个状态被记了 105 遍

`data/ledger.jsonl` 的纯诊断读数（`novelty.blocked_replay`，只读）：

| 读数 | 值 |
|---|---|
| `harness.commit` | **120** 条 |
| 不同 `(parent_id, capsule)` | **12** |
| 重复提交**已存在状态** | **105（87.5%）** |
| 去重后真实状态 | **18** |
| 单条最狠 | 同一父 + 同一胶囊 **57 遍** |

账本写"提交 120 次"，事实是"产生了 12 个新状态"。看账本的人会以为自己
变强了 120 次 —— 这是**读数撒谎**，与第 85 条（状态名叫 `applied` ≠ 做了）
同族，但更隐蔽：这一次**每一次都真的执行了**，只是执行出了同一个结果。

### 为什么三层都没拦住

| 层 | 为什么拦不住 |
|---|---|
| `archive.add` | 有重复检查，但在**闸之后**（浪费已发生），且只去重"已入档的" |
| `_in_cooldown` | 只管"**被拦过的**"；提交成功的恰恰不在它视野里 |
| 提议器 | 每个胶囊只在"不在路由上"时才提；提交后路由变了 ⇒ 它认为"这条已用完" ⇒ 换基线再跑又回到同一个起点 |

根因是**每一次运行都从同一个基线重爬**（`cli.py` 里那个裸种子
`Harness()`）。`--warm-start` 修的是"下次从哪开始"，但它是**默认关**的
实验口径；而且即便开了，同一轮内的重复也没有任何东西管。

### 判据：内容地址，不另算指纹

    harness_id = 基因组的内容哈希

同一份基因组 ⇒ 同一个 id ⇒ **同一个状态**。不另做"胶囊签名"，因为签名
必须回答"rationale 算不算""基因顺序算不算"，而这两个答案都会与内容寻址
不一致（第 99 条：唯一事实源）。白捡的收益：**两条不同名字、不同
rationale 的胶囊，只要落点相同就被同一个判据拦住**（契约 A6）。

三种判定，只有两种算重复：

- `no_change`（子状态 == 父状态）⇒ 拦。空变异不产生状态。
- `exists`（子状态在账本里）⇒ 拦。重试的结果由内容寻址定死。
- `apply_failed` ⇒ **不拦**，回原路径。那是"候选坏了"，另一个事实。

### 位置：必须在闸之前

`apply_capsule` 是纯函数（无 runner、无 IO）⇒ 在它之后立刻判是**免费**的；
一旦进了闸，非回归闸 + 发展集 + held-out 的成本已经付掉。契约 C3 的判据
是"被拦的候选不产生 `gate.result`"——不是"少写一条账"。

### 不许把两种"没做事"合并

全轮都被守卫拦下时，`revert_reason` 是 `no_novel_state(...)`、`idle=True`，
事件是 `evolution.no_novelty`。⛔ 不许写成 `no_candidate_passed`（那是
"试了但不够好"，值得换招）或 `generalization_gate`（那是"证据不足"）。
混在一起会把"没有新东西可做"读成"候选质量差"——两者修法完全相反。

### 契约

`contract_novelty_test` 23 条（A 判据 / B 事实源与增量等价 / C 真接线 +
开关有牙 / D 诊断只读 / E 纪律）。四条注入反证全部命中：判据恒空 ⇒
A3/A6/C2/C4/C5 红；不吃 `parent_id` ⇒ B1 红；`seen` 恒 None ⇒
C2/C4/C5 红；原因改写成 `no_candidate_passed` ⇒ C5 红。文件逐字还原。

## 141. ⛔⛔ 数据根与代码根分开之后，**读的一方**也要认同一个根

r61 把「代码在哪」与「数据在哪」拆成两件事（第 109 条），r63k 修了
**写**的一侧（桥把证据写进生产仓库）。r64 实测发现**读**的一侧还没修：

```
scripts/rea_bridge.py:  "path": str(fpath.relative_to(ROOT))
                                        ^^^^^^^^^^^^^^^^ 代码根
```

数据根一旦与代码根不同（`$AETHER_ROOT` / `--root` / 装成 wheel），这一行
直接抛 `ValueError: '.../data/rea/x.json' is not in the subpath of '/Users/…/V6'`
⇒ **整条能力 rc=1**，而报错只说"不在子路径下"，看不出是路径口径错了。

实测触发链：给契约的子进程注入 `$AETHER_ROOT=<临时目录>`（为了让验收
不写生产），`doctor` / `analyze` / `capabilities` 三条当场全崩。

⇒ 判据统一成「相对 `_data_root()`」，并且**必须带兜底**：

    try:    return str(Path(p).relative_to(_data_root()))
    except (ValueError, OSError): return str(p)

⛔ 兜底不是"和稀泥"：读数难看（绝对路径）比整条能力崩掉好（第 97 条：
   返回值语义要能区分"没读到"与"坏了"）。

⛔ 契约侧同样要认同一个根：`full_output.path` 是**相对数据根**的，
   用 `ROOT / path` 拼一律 `is_file()=False` ⇒ 六条假红（B4 / G5–G10）。
   ⇒ `_evidence_path()` 统一拼到 `$AETHER_ROOT` 上。

### 附带：验收写生产这件事，必须**整份契约**判一次

r63k 的 C6 只钉住「C 组那一次 `--root` 调用」，而 A 组是**直接调桥**、
不经 Gateway ⇒ 绕过 `--root` 注入 ⇒ 每次验收仍往生产 `data/rea/` 写
6 个文件（实测 2026-10-21 21:42：analyze / doctor / capabilities /
inspect_android×2 / analyze_javascript 各一个）。

⇒ 修法两件：
1. `run_bridge` 给子进程 `AETHER_ROOT=<临时目录>`（② 优先级高于 ③「仓库」）；
2. 契约末尾加 `Z1`：**整份跑完，生产仓库 `data/rea/` 零增长**。

判据必须在**所有组之后**：放在某一组里只能证明"那一次调用没写"。
反证：去掉 `AETHER_ROOT` 注入 ⇒ Z1 立刻红（B4/G5–G8/G10 一起红）。

---

### 152. ⛔⛔ **「能修自己出的题」与「能修真实 bug」之间隔着一整个判据形态**（2026-10-24）

这一天做了一件早该做的事：把**真实开源仓库的真实 bug** 喂给 V6，看它修不修得动。

═══ 实验怎么搭（关键：不用改任何产品代码）═══

`EvolutionLoop.dev_suite` 是**显式注入**的 `List[FrozenTask]`，而
`FrozenTask.spec` 有 `broken_source` 字段 ⇒ 直接把真实 bug 源码喂进去即可。
其余全用真实组件（真 runner / 真非回归闸 / 真提议器 / 真 loop）。
装置在 `scripts/realbug_{import,experiment,batch}.py`。

| | 来源 |
|---|---|
| bug | 真实仓库 git 历史里某个 bug fix commit 的**父提交**源码 |
| 参照修复 | 人类作者当时的真实修改（不告诉系统） |
| 判据 | 该仓库**真实 pytest** 里真实存在的断言，expect 由真实源码跑出来校准 |

═══ 读数 ═══

**12 个真实 bug fix（boltons），只有 1 个能被这套判据形态表达；那 1 个没修好。**

- 唯一进入评测的那个（`5eb6cc0`，`Bits` 负索引）：起跑 24/26，
  跑满 **10 轮**后仍是 **24/26**，失败的两条一字未变；
  5 个通用修法胶囊**全部 reward=0.0**，0 提交，2 轮后就 `saturated`。
- **对照组**（同装置、同胶囊，只换题源）：`synthesize_tasks` 自造的变异题
  ⇒ **第 1 轮 `fix_control_flow` reward=1.0 并提交**。
  ⇒ 装置是好的，差别只在"题是不是自己出的"。

⛔ **11/12 根本进不了评测**，这比"0/1"更根本：不是修不修得好的问题，
是这套机器能表达的题**本来就不是真实 bug**。三类原因逐条不同：

1. **判据形态吃不下"期望异常"**：`{"call","expect"}` 只能表达返回值比较。
   `c1c25da`（off-by-one `>`→`>=`）的测试是 `with raises(ValueError):` ⇒ 无解。
2. **真实断言依赖上下文**：`bits.as_bin()` 里的 `bits` 是循环变量、
   `clamp(INF)` 里的 `INF` 是模块级常量 ⇒ 单拎表达式出来必然 raise。
   判据要求"纯表达式可独立求值"，真实测试没这个约束。
3. **参照实现上就跑不通的探针要先剔除**：它们在两版上"一致地失败"
   ⇒ 会被误判成"无鉴别力" ⇒ 整个真 bug 被报成不可解。

═══ 途中抓到的四个真问题（都比结论本身更值钱）═══

1. **不可复现的判据**：返回值是对象时 got 是 `Bits('1')` 这种构造函数形式，
   `ast.literal_eval` 解不了。第一版 `_literal` 的 `except` 里 `return got`
   ⇒ **丢弃分支永远走不到** ⇒ 12 条随机判据被当成有效判据。
   修法：降级为 `repr(...)` 包装（先验过 `__repr__` 与 `__eq__` 同判），
   并**回头验一遍**参照实现全通过才放行。
   ⛔ 「同一源码跑两遍」**抓不到**这一层：repr/地址在同源下稳定，跨源码才变。
2. **`TemplateProposer(pool)` 会把整个技能 dict 当成 `name` 吃掉**
   （第一个位置参数是 `name: str`，字段名是 `skills`）⇒ skills 空 ⇒ 只提 `noop`
   ⇒ 表现得像"系统提不出修法"。`cli.py:1089` 用的就是关键字 ⇒ **产品是对的**。
   ⛔ 差点把自己的笔误写成产品缺陷 —— 下结论前先查产品那一侧怎么传的。
3. **`None == None` 为真**：批量汇总里运行失败的项三个字段全 `None` ⇒
   被判成"✅ 修好"。第 135 条的老毛病，加了 `_readable()` 闸。
4. **真实数据把账本的跨语言闸撞出来了**：`Bits.from_int` 系列产生 1e101 的
   expect ⇒ `ledger._norm` 拒绝写账本（TS 侧 `JSON.parse` 会丢精度 ⇒ 两端
   hash 不同 ⇒ 哈希链断）⇒ 整个 run 崩。⛔ **闸是对的**（它指名了路径、原因、
   修法），该做的是别把这种值当判据 —— 大整数相等比较在这个尺度上本就无意义。

═══ 结论（这条是给"做下去有没有意义"这个问题的最新读数）═══

V6 在自己造的世界里 121 次提交全部"成功"，而**进入真实任务域的第一天**，
样本就是 0。并且暴露的不是"能力不够"，而是**表达能力不够**：
真实 bug 的判据里有一半是"期望抛异常"，这套形态根本没有对应的槽位。

⇒ 下一步不该是继续加固验证机器（它已经过剩），而是一座桥：
让判据形态多一个"期望异常"的槽位，然后再谈修不修得好。

### 153. ⛔⛔ **修好了一个真实 bug —— 同时暴露出「判据看不见」的补丁噪声**（2026-10-25）

152 条的结论是「12 个真实 bug，0 个修好」。那一天留下的疑问是：这到底是
**V6 不行**，还是**我挑的样本恰好都不在它的射程内**。本条把它钉死。

═══ 一、形态普查：真实修复与 V6 修法族的射程几乎不相交 ═══

`scripts/realbug_shape_census.py`（新）。不猜，逐个 commit 取父版本与本版本的
同一源文件，**解析成 AST 逐节点比形状**，分成两类：

| 形态 | 含义 | V6 五个 `revert_*` 够得着吗 |
|---|---|---|
| `operator` | 树形同构，差异只在算子类型 / 常量值 / `not` 增删 | 够得着 |
| `structural` | 树形不同构（语句增删、改分支结构、换算法） | **够不着** |

⛔ 同一把尺子先量 V6 自己的出题器（对照组），否则无法判断是尺子错还是世界错：

| | 样本 | operator | structural | other | unparsed |
|---|---|---|---|---|---|
| **真实 bug fix**（boltons，73 个） | 73 | **7（9.6%）** | **62（84.9%）** | 3 | 1 |
| 其中真正改算子的（剔除只改消息文本的） | | **4（5.5%）** | | | |
| **V6 `synthesize_tasks` 自造题** | 21 | **21（100%）** | 0 | 0 | 0 |

⇒ **V6 的题源 100% 落在算子轨道上，真实 bug 修复只有 5.5% 落在那条轨道上。**
这不是采样偏差：修法族（`aether/repair.py` 的 5 个 `revert_*`）从一开始就是
V6 自己那批变异算子的**对称逆运算**（该文件注释逐字写着"加一个变异维度，
必须同时加它的对称修法"）⇒ 题源与修法族同源 ⇒ 在自己世界里必然自洽，
出了那个世界必然失配。**121 次成功提交是被这个同源性担保的。**

⛔ 量具自检救了这次结论：第一版 `_same_shape` 用 `ast.iter_child_nodes`，
而 `ast.Compare` 的比较符（`Gt()` / `GtE()`）**本身也是子节点** ⇒
`a > b` vs `a >= b` 被判成"结构级" ⇒ 算子级修复会被**系统性误判**成不可达
⇒ 结论会偏悲观而无人察觉（第 24 条：某维度恒为一个极端值，先怀疑量具）。
自检第 2 条就是为它准备的，跑出来后才修：比形状时剔除算子节点。

═══ 二、形态一旦对上，第 1 轮就修好了 ═══

普查筛出的算子级真实 bug 里，`93185b2`（boltons #302，`daterange` 在
start == stop 时无限递增）能被物化：

```
-    elif start < stop:
+    elif start <= stop:
```

⛔ 它的判据**不是自动提取的**：新增测试全是 `pytest.raises(StopIteration)`
（152 条记过的"期望异常"形态），自动抽取拿不到有鉴别力的断言 ⇒
给 `realbug_import.py` 加了 `--probe`（可重复）—— **expect 仍然由参照实现
真跑取**（第 1 条纪律没破），变的是"探针从哪来"。注入的那条：

    len(list(daterange(date(9999,12,25), date(9999,12,25), inclusive=True)))
      fixed=1    buggy=OverflowError（无限递增到 date 溢出）

物化结果：7 条判据，**1 条有鉴别力**。跑 `realbug_experiment.py --mode real`：

| | 起跑 | 轮 1 | 最终 |
|---|---|---|---|
| **真实 bug** | 6/7 | `add_skill:fix_control_flow` reward=1.0 **提交** | **7/7 ✅** |
| 对照组（自造变异题） | 2/7 | `add_skill:fix_literals` reward=1.0 提交 | 7/7 ✅ |

⇒ **V6 修好了一个真实开源 bug**，用的就是它自己那套闸（非回归闸 + 泛化闸 +
能力地板），没开任何后门。152 条那句"0 个修好"就此**更正**：真实原因是那
12 个样本里唯一能进判据的那个（`5eb6cc0`，新增两行语句）恰好是**结构级**。

⛔ 但这是 **n=1**，且判据有一条是人选的 ⇒ 不许说成"V6 能修真实 bug"。
准确说法是：**在形态匹配、判据可表达的真实 bug 上，截至目前 1/1。**

═══ 三、⛔⛔ 修法产出是 `ast.unparse` 全量重写 —— 判据永远看不见它 ═══

把修后源码与人类作者的真实修复逐字比（同一个 `93185b2`）：

    >>> revert_control_flow(buggy, fixed) == fixed
    False

逻辑**改对了**（`elif start < stop:` → `elif start <= stop:`），但同时：

| | 人类真实修复 | V6 产出 |
|---|---|---|
| 行数 | 581 | **468** |
| 文件头 license 注释（32 行） | 在 | **被删** |
| 所有空行 / 行内注释 | 在 | **被删** |
| 字符串引号、括号、`divmod((a+b), 12)` | 原样 | **被 `ast.unparse` 重写** |

根因：`aether/repair.py` 五个 `revert_*` 的**最后一行都是 `return ast.unparse(b)`**
—— 它们返回的是"修改后的 AST 重新打印"，不是"对原文本的最小编辑"。

⇒ 这个补丁在真实代码库上**不可提交**。而它的判据只看行为 ⇒ 7/7 全绿 ⇒
缺陷**完全隐形**。更糟的是：V6 自己的题源也是 `synthesize_tasks` 用 AST 往返
造出来的 ⇒ 题的源码本身就是 unparse 过的 ⇒ **格式一致，噪声无从显现**。
（这正是第 24 / 133 条的形状：量具看不见的缺陷，因为被测物与量具同构。）

⛔ 修它的方向（未做，需拍板）：改成"只替换目标节点的源码片段、其余保留原
文本"，或产出 unified diff 而非整份重写。⛔ 不要直接删 `unparse` —— 五个
`revert_*` 的"按遍历序对齐"依赖它输出的确定性，改法要配契约。

═══ 四、我自己又踩了一次量具坑（记下来，别再踩）═══

查"UCI 通道有没有接线"时用了 `grep -rn "register_capability\|Gateway("`
⇒ 空 ⇒ 差点写下"UCI 零接线"。**本机 grep 是 toybox 的 BRE，`\|` 不是"或"
而是字面竖线**，那条命令搜的是一整个不存在的字符串（第 133/134 条同一个坑，
第二次踩）。用 `grep -E` 或分两次查重测：

- ✅ `mount_capabilities` **有**接线：`cli.py:1682` / `serve.py:996` / `doctor.py:200`
- ❌ 但 `HarnessAgent(gateway=...)` 只在 `tests/` 与 `scripts/probe_uci_e2e.py`
  出现；生产构造点 `cli.py:650` **不传 gateway** ⇒ 外部能力（含
  `capabilities.example.json` 里的 `ext.repairer`）**进不了进化闭环**。
  ⇒ 与 REA 同形：协议 + 契约 + 清单齐全，缺的是把它接进主链路的那一行。

═══ 结论（对"做下去有没有意义"的最新读数）═══

152 条说"隔着一整个判据形态"，只对了一半。完整的是**三道串联的门**，
73 个真实 bug 逐道过滤下来，进入评测的期望数是它们的乘积：

1. **形态门**：84.9% 的真实修复是结构级 ⇒ 修法族够不着（剩 ~9.6%）
2. **判据门**：算子级里 F2P 大量是"期望异常"（`raises` / `pytest.raises`）
   ⇒ 判据形态没有槽位 ⇒ 再过滤（`c1c25da`、`93185b2` 都卡在这，后者靠手写探针绕过）
3. **上下文门**：断言依赖循环变量 / 模块级常量 ⇒ 单拎出来求值不了
   ⇒ 再过滤（`64e6430` 一次剔除 31 条）

三道都过去 ⇒ **第 1 轮修好**（本条实测）。所以它不是"行/不行"的二元问题，
而是**适用域**：真实且存在，但很窄（73 个里 4 个，5.5%），并且修出来的补丁
目前**在真实工程里不能用**（第三条）。

⇒ 想让它变宽，三个门的代价完全不同：①最贵（要引入能写任意代码的能力，
唯一合法入口是 UCI —— 而它还没接进闭环）；②最便宜（加个"期望异常"槽位）；
③中（spec 带 preamble）。别一上来挑最贵的那个。

### 154. ⛔⛔ **修法产出改成最小编辑：补丁终于能提交了**（2026-10-25）

153 条留下一个「判据看不见」的缺陷：五个 `revert_*` 以
`ast.unparse(整棵树)` 收尾 ⇒ 真实 bug `93185b2` 上逻辑改对了，产出却与人类
真实修复**逐字不一致**（581 → 468 行，license 头 / 注释 / 空行 / 引号全丢）
⇒ 补丁**不可提交**，而判据只看行为 ⇒ 7/7 全绿。本条把它修掉。

═══ 一、改法：渲染层只替换变了的那一小段 ═══

新增 `aether/repair.py::render_patch(broken, base, mutate)`，五个修法改成
「写变异逻辑 + 交给渲染层」。渲染层：

  1. 变异**之前**对原树拍快照（每个节点的浅层签名 `_sig`：自身字段 + 直接
     子节点的 **id** ⇒ 后代内部的改动不会污染祖先的签名）；
  2. 变异后找出**最深的**一批变了的节点；
  3. 每个只替换它在原文本里的那一段；未变的子节点一律用**原文本**；
  4. ⛔⛔ **渲染后自检**：`ast.dump(parse(结果))` 必须等于 `ast.dump(m)`，
     不等 ⇒ 立刻退回整份 unparse。**宁可丢格式，不可丢语义。**

⛔ 第 4 步不是可选项。渲染层写错 ⇒ 静默产出**语义不同**的补丁，这比格式
噪声坏得多；而它又不可能靠肉眼看出来 ⇒ 必须有内建的 fail-closed。

同一 `93185b2` 修后：

    revert_control_flow(buggy, human_fix) == human_fix   ⇒ True
    581 行 → 581 行，unified diff 只有：`- elif start < stop:` / `+ elif start <= stop:`

═══ 二、语义回归：**120 组对拍，0 分叉** ═══

`scripts/probe_render_mode.py`（新）。把 `render_patch` 换成旧行为，逐环境
（14）× 题 × 修法（5）跑同一批变异样本，对拍 **AST** 与 **`verify_source`
的 reward**（ABBA，第 71 条）：

    语义（AST）不一致：0      行为（reward）不一致：0
    新旧文本不同：0/120      ⇒ V6 自己的语料上两种渲染**逐字相同**
                              （合成题的源码本来就是 unparse 过的）
                              ⇒ 回归风险 ≈ 0，收益只在真实源码上显现

═══ 三、我自己踩的三个坑（都已被量具/自检抓到，记下来别再踩）═══

 1. **算子包装节点没有位置**。`ast.walk` 会走到 `cmpop` / `operator` /
    `boolop` / `unaryop`，它们也是 `ast.AST`，但**没有 lineno/col_offset**，
    且每次改 op 都是**新建对象** ⇒ 被当成"新增节点" ⇒ 成了"最小改动" ⇒
    定位不到 ⇒ **全部 fallback**。实测第一版：五个维度**一个都没真正生效**
    （表面全绿，因为 fallback 的输出仍然语义正确）。⇒ 可渲染单元必须是
    `expr` / `stmt`（parse 出来一定有位置）。**第 24 条**：五个维度同时
    "生效了却又没生效"，先怀疑量具。

 2. **量具的基准选错了**。第一版对拍测的是「离**缺陷版**源码多远」，而合成题
    的缺陷版本身就是 `mutate_source` 用 `ast.unparse` 造的 ⇒ 旧渲染与它天然
    逐字相同 ⇒ 这把尺子**恒偏向旧行为**，一量就是"新渲染更差 3 组"。正确的
    基准是**人类基线** `env.source`。⇒ 一把尺子恒站一边时，先怀疑尺子。

 3. **子节点的分组括号被吃掉**。节点的 `col_offset` 指向括号**里面**
    （`(not x)` 的 UnaryOp 从 `not` 起）⇒ 只按节点区间取原文本 ⇒
    `A and (not x)` 变成 `A and not x`。这里能丢、那里就可能丢出语义差别
    （`A and (B or C)` ⇒ `A and B or C`）。⇒ 渲染**中缀/前缀算子的子节点**
    时要把它紧邻的成对括号一起带上（那种位置的括号一定是分组括号，
    不像 `f(x)` 里属于父节点）。

═══ 四、契约 + 注入验证 ═══

`tests/contract_repair_render_test.py`（新，37 项）：

  A 五个修法在**非规范** fixture（license 头 / 行内注释 / 空行 / 双引号 /
    分组括号）上修完必须与基线**逐字一致**
  B ⛔ 反证：换回旧渲染 ⇒ A 必须转红（B1），且旧渲染真的会删 license 头、
    真的会改行数（B2/B3）⇒ A 组不是恒真断言
  C 新旧渲染的 AST 必须相等（渲染只许动格式）
  D fail-closed：mutate 拒绝 / 抛异常 ⇒ 原样返回；定位不到 ⇒ 回退整份
  E 补丁只允许落在 **1 行**上

⛔ **真注入验证（不是靠 B 组的 monkeypatch 推断）**：把产品代码临时改成
「强制旧行为」⇒ 契约**大面积转红**（A2–A5、E 全组）⇒ 复原 ⇒ 全绿。

═══ 五、残留（如实记录）═══

  · 认不出来的节点类型（模板表只覆盖 Compare / BinOp / BoolOp / UnaryOp /
    Constant）⇒ 退回 `ast.unparse(那一个节点)`：仍比整份重写好，但那一段
    的格式会变。
  · `ast.arguments` 之类的非 `expr`/`stmt` 改动 ⇒ 定位不到 ⇒ 回退整份
    （有对拍兜底：真变了就走 unparse，不会静默丢改动）。
  · 多行替换按 `col_offset` 补缩进；三引号 docstring 会被压成单行引号串
    （语义不变，自检会兜住）。
  · ⛔ **`mutate_source` 自己也在 unparse**（`environment.py:1324`）⇒ 合成题
    的源码仍是规范化的 ⇒ 题面本身不像真实代码。那是**题源**的问题，与本次
    渲染层改动无关，未动。

### 155. ⛔⛔ **出题器也改成最小编辑：题面终于像真实代码了**（2026-10-25）

154 条把**修法**的产出改成最小编辑，但留了一句残留：「`mutate_source` 自己也
在 unparse（`environment.py:1324`）⇒ 题面本身不像真实代码」。本条把它收掉。

⛔ 这不是"顺手美化"，而是一道**结构性的遮蔽**：题面与 `ast.unparse` 同构 ⇒
154 条那种"补丁把 license 头 / 注释 / 空行 / 引号全抹掉"的缺陷，在 V6 自己的
语料上**永远不显现**（第 24 / 133 条：量具与被测物同构 ⇒ 缺陷落在量具盲区）。

═══ 一、改法：出题器复用 154 条那个渲染层 ═══

    mutate_source(source, which)  →  render_patch(source, source, _mutate)

`base` 与 `broken` 传同一份（变异的"基线"就是原文自己）。五个变异维度
（compare / binop / constant）不变，变的只是**渲染**。

⛔ 保留 `ast.fix_missing_locations`：原实现在 `visit` 之后有这一步，渲染层
内部不做 ⇒ 少了它就与原行为不同。变异会新建节点（`ast.Not()`、新 `cmpop`），
补位置是原语义的一部分。

⛔ 只能**函数内** `from .repair import render_patch`：`repair` 依赖本模块，
模块级导入会成环。

实测（boltons `mathutils.py`，251 行）：

| | 行数 | license 头 | 注释 | 空行 | 双引号 |
|---|---|---|---|---|---|
| 人类源码 | 251 | 在 | 在 | 在 | 原样 |
| 旧题面 | **212** | **被删** | **被删** | **被删** | **被重写** |
| 新题面 | **251** | 在 | 在 | 在 | 原样 |

═══ 二、⛔⛔ 真正要防的是"题面变了 ⇒ 题还是不是题" ═══

判据是在题面上**真跑**出来的（`verify_source` 执行源码）。"只改渲染不动语义"
是推断，不是证据。新 `scripts/probe_mutate_render.py`：

    14 个环境 × which 0..11 = 116 组变异点对拍
      一边报错一边成功  0     AST 不一致  0     desc 不一致  0
      新题面离【人类基线】更近 116 / 持平 0 / 更远 0
    合成任务判据对拍 16 组：结果不一致 0，题面离基线更近 16 / 更远 0

⇒ 语义零分叉、鉴别力零分叉、格式 100% 改善。

═══ 三、我自己踩的两个坑（都被抓到，记下来别再踩）═══

 1. **恒真断言**：`verify_source` 的真实签名是 `verify_source(env, source=...)`，
    我写成 `verify_source(src, t)` ⇒ 每条都抛 `AttributeError` ⇒ 新旧签名都是
    一串 `ERR` ⇒ "结果一致" **恒真**，16 组全绿却什么都没测到。
    ⇒ 签名里必须带上 **checks 条数与通过数**，空了直接判失败（第 9 / 133 条）。

 2. **判据挑错了对象**：D 组第一版写"每个环境必须出题 > 0"，`_inspect` 红了。
    对拍后确认：**新旧出题器在 `_inspect` 上都出 0 道**（有变异点，但变异后
    判据无鉴别力 ⇒ 被 `synthesize_tasks` 滤掉）—— 那是环境本身的属性，
    **与本次改动无关**。写"必须 > 0"会对着一个既有事实报错。
    ⇒ 正确的判据是 **ABBA：出题数与旧出题器相等**（第 71 条），不是绝对值。

 3. ⛔⛔ **全量验收抓到一个真回归（我自己造的，本地契约一份都没红）**：
    `mutate_source` 现在要走 `source.splitlines()`，**只接受 str**；而旧实现
    的 `ast.parse(source)` 底层是 `compile()`，`compile()` **接受 AST** ⇒
    传 `ast.Module` 一直能用。`contract_aging_test.py:159` 与
    `contract_boundary_test.py` 的 group_b/c/f 就是这么调的 ⇒ 3 处全崩
    （`AttributeError: 'Module' object has no attribute 'splitlines'`）。

    ⛔ **不许为了迁就新实现去改那 3 处判据** —— 它们依赖的是既有行为，
    改判据等于把回归藏起来。修法是在入口处归一化：`not isinstance(source, str)`
    ⇒ `ast.unparse(source)`（AST 里本来就没有注释/空行/引号，这一步不存在
    "丢格式"）。并钉成契约 **F 组**（传 Module 不抛异常 / 产出与传 str 的
    AST 相等 / desc 一致），⛔ 真注入验证：去掉归一化 ⇒ F1 立刻转红。

    ⇒ 教训：一个函数**文档上写着 `source: str`**，不等于调用方都传 str。
    `compile()` 那类宽松兼容会养出一批"文档上说不通、实际能用"的调用点
    （第 144 条的形状：动手前先查是不是已有契约/既有行为钉死了这条）。

═══ 四、契约 + 真注入验证 ═══

`tests/contract_mutate_render_test.py`（新，58 项）：

  A 非规范 fixture 上变异 ⇒ license 头 / 注释 / 空行 / 双引号全在、行数不变
  B ⛔ 反证：旧行为**真的**会删 license 头、改行数、删注释、把双引号改单引号
    （B1–B4），且新旧产出确实不同（B5）、新行为满足 B1–B4 的反面（B6）
  C 新旧题面 AST 相等
  D ⛔ **鉴别力**：题面格式变了之后判据仍必须"缺陷版失败 / 基线通过"，
    且出题数与旧出题器一致（ABBA），且空分母判失败
  E 整份题面只允许一处改动
  F ⛔ **向下兼容**：`mutate_source` 必须同时接受 str 与 `ast.Module`
    （全量验收抓到的真回归，见上）

⛔ **真注入验证**：把 `mutate_source` 临时改成强制旧行为 ⇒ **20 项转红**
（A 全组 + E 全组）⇒ 复原 ⇒ 全绿。3.13 与 3.9 双版本全绿。

═══ 五、这条改动的真正意义 ═══

154 条让**补丁**能提交了；155 条让**题面**像真实代码了。两者合起来才把 153 条
那个盲区真正关掉：

- 之前：题面是规范化的 ⇒ 修法产出也是规范化的 ⇒ 两者**格式一致** ⇒
  "补丁噪声"无从显现 ⇒ 87 份契约一份都碰不到它。
- 现在：题面保留 license 头 / 注释 / 空行 / 引号 ⇒ 修法若再整份 unparse，
  判据视野里立刻出现一个 16 行 → 9 行的 diff。

⛔ 但要注意分寸：**这没有让 V6 变宽**。形态门（84.9% 的真实修复是结构级）
和判据门（`raises` 无槽位）都还在原位。这条做的是让"已经能修的那一类"产出
可用、且让缺陷**可见**。

═══ 六、收尾：重跑 154 条那个对拍（题源变了，旧结论必须重验）═══

154 条的 120 组对拍是在**旧题面**（规范化）上跑的。题源改了 ⇒ 那个结论
必须重跑，不能继承（第 70 条）。`scripts/probe_render_mode.py` 重跑：

| 读数 | 154 条时（旧题面） | 155 条后（新题面） |
|---|---|---|
| 语义（AST）不一致 | 0 | **0** |
| 行为（reward）不一致 | 0 | **0** |
| 新旧文本不同（**最小编辑真的生效**） | **0 / 120** | **120 / 120** |
| 新渲染离基线更近 / 更远 | — | **120 / 0** |

⇒ 语义结论**不变**（零分叉），但**最小编辑的生效面从 0 组变成 120 组**。
这正是 155 条论点的量化证据：之前题面与 `ast.unparse` 同构 ⇒ 修法的格式
噪声在 V6 自己的语料上**一组都显现不出来**；题面一保留真实格式，120 组
全部显现。

⛔ 另一个读数要如实记：`新渲染产出过改动 24/120` —— 只有 24 组修法真的动手
（其余 96 组因树形不匹配而拒绝，这是五个 `revert_*` 既有的 fail-closed 行为，
与本次改动无关）。

### 156. ⛔⛔ **判据门打开：加【期望异常】槽位 —— 一个此前完全不可解的真实 bug 变成第 1 轮修好**（2026-10-26）

153 条记了三道串联的门（形态 / 判据 / 上下文），155 条收尾时留了代价排序：
「判据门最便宜」。本条把它做掉，并给出**这道门值多少**的实测读数。

═══ 一、缺口：F2P 大量用异常表达，而判据只有两支 ═══

判据求值在 `aether/environment.py` 的沙箱 runner 里，原来只有两支：

    if "expect" in t:   ok = (got == t["expect"])     # 返回值相等
    else:               ok = bool(got)                # truthy

⇒ 没有"期望抛出指定异常"这一支。而**边界条件类的真实修复大量用异常表达**
（`pytest.raises` / `with raises(...)`）⇒ 这类 bug 根本进不了判据。

═══ 二、改法：加第三支 `raises`，⛔ 但 `why` 的归属才是关键 ═══

```json
{"name": "neg", "call": "Bits", "args": [4, 2], "raises": "ValueError"}
```

⛔⛔ **不新增第四类 `why`** —— 三类口径是**尺子**，为迁就新功能改尺子会让
既有读数不可比（第 83 条）。失败时映射进既有三类，而这个映射**决定这道题
是强题还是会吹胖读数的弱题**（`classify_failure` 注释明写：crash 类"任何
把源码改回基线的修法都能顺手修好 ⇒ reward 里完全看不见"）：

| 情形 | why | classify | 性质 |
|---|---|---|---|
| 抛对了期望的异常 | `behavior` | behavior | 通过 |
| **该抛没抛** | `mismatch` | **behavior** | ✅ **强题**（函数跑完了，只是"该抛没抛"，不是崩溃）|
| 抛了别种类型 | `raise` | crash | 弱题（崩溃）|

⇒ 关键设计：**"该抛没抛"必须归 `mismatch`**。若它被归成 crash，那用 raises
造出来的题全是弱题 —— 那还不如不加这一支。契约 B3 专门钉这一条。

⛔ 异常名走**受控词表**（`builtins` 里的 `BaseException` 子类），**绝不 eval**：
`raises: "__import__('os').system"` 只是查表失败（`bad raises spec`），
不会被当成表达式执行。

═══ 三、⛔ 实测：这道门值多少 ═══

`c1c25da`（boltons，`Bits` 长度检查 off-by-one，`val > 2**len_` → `val >= 2**len_`，
**纯算子级 ⇒ 形态门过得去**，之前卡在判据门）：

| | 加槽位前 | 加槽位后 |
|---|---|---|
| 有鉴别力的判据 | **0 条** ⇒ 完全不可解 | **2 条**（`Bits(4,2)` / `Bits(1,0)` ⇒ raises ValueError）|

闭环结果：

    起跑 23/25（失败的正是那 2 条 raises 判据）
    轮 1：add_skill:fix_control_flow  reward=1.0  **提交**
    最终 25/25 ✅

补丁与人类真实修复**逐字一致**（249 行不变，diff 只有 1 行）。
对照组（同装置、自造变异题）同样轮 1 修好 ⇒ 装置没变魔术。

⇒ 这是**第二个被修好的真实开源 bug**，也是第一个"靠打开一道门才变得可解"的。

═══ 四、⛔ 诚实读数：4 个里只成了 1 个，门是**串联**的 ═══

把形态普查筛出的 4 个算子级真实 bug 全部重跑物化：

| commit | 形态 | 结果 |
|---|---|---|
| `c1c25da` | op（Gt→GtE） | ✅ **2 条有鉴别力 ⇒ 物化成功 ⇒ 轮 1 修好** |
| `766b554` | const_str（只改消息文本） | ✗ 0 条 —— **形态门**：判据本就测不到文本差异 |
| `93185b2` | op（Lt→LtE） | ✗ 0 条 —— **上下文门**：测试写 `date_range = daterange(today, today)` 再 `next(date_range)` ⇒ 抽出的探针依赖局部变量，单拎出来是 `NameError` |
| `64e6430` | op | ✗ 0 条 —— **上下文门**：`cab.pop()` / `len(cab)` 依赖 fixture 构造的对象 |

⇒ 打开判据门**不等于**那些 bug 就能解：三道门串联，通过数是它们的乘积。
`93185b2` 之前是靠**手写探针**过的（README 153），自动抽取至今过不了上下文门。

⛔ 不许把"1/4"报成"判据门解决了" —— 准确说法是：**判据门这一段确实开了，
且 c1c25da 是它直接换来的；另外 3 个卡在别的门上。**

═══ 五、契约 + 真注入 ═══

`tests/contract_raises_criteria_test.py`（新，36 项）：

  A 三情形的 passed / why 各自正确（抛对 / 该抛没抛 / 抛错类型）
  B ⛔ why 归属：该抛没抛 ⇒ behavior（**强题**），抛错类型 ⇒ crash
  C ⛔ 受控词表：`eval` / `__import__('os').system` / 非字符串 ⇒ 判失败
    且**不执行**；不许静默降级成 truthy
  D ⛔ 反证：没有这一支时，同一个判据在**修复版上恒失败**、在缺陷版上通过
    ⇒ 判据方向是反的 ⇒ 证明"加这个槽位"是那道门本身，不是锦上添花
  E 回归：既有两支（expect / truthy）不受影响

⛔ **真注入**：把 `if "raises" in t:` 换成 `if False:` ⇒ **17 项转红**
（含"任意表达式没有被执行"那条）⇒ 复原 ⇒ 全绿。3.13 与 3.9 双版本全绿。

═══ 六、残留 ═══

  · `realbug_import.py` 的 `raise_probes` 只抽 `with raises(X): <单条表达式>`；
    多语句 body 只取 Expr 语句。
  · raises 与 expect 同时出现时**以 raises 为准**（未显式校验互斥）。
  · ⛔ 键名拼错（如写成单数 `raise`）会静默落进 truthy 分支 —— 既有形态必须
    保留（仓库内有 truthy 判据），所以没在产品里加"未知键报错"。代价是这类
    拼写错误**不会报错**。**未修**，如实记。

### 157. ⛔⛔ **上下文门量过了：它是三道门里最大的一道（81.1%），但打开它的收益是 0 —— 因为形态门没开**（2026-10-26）

═══ 一、为什么轮到它 ═══

153 条记了三道**串联**的门，154/155/156 分别动的是修法渲染、出题器渲染、
判据形态。剩下没动过的只有第三道 —— 上下文门。156 的诚实读数是
「4 个算子级真实 bug 里 2 个卡在上下文门」，n=4 太小，不够做决定，
所以先把它量成分布（`scripts/probe_context_gate.py`，新）。

═══ 二、量具：内联器 + 四条自限 + 三档判档 ═══

做法是把测试函数里的局部赋值**常量传播内联**进断言表达式
（`date_range = daterange(today, today)` ⇒ `next(daterange(...))`）。

⛔ 四条自限（每条都带反证，钉在契约里，不许为救回率放宽）：

  1. 只内联**所在函数内**的赋值 + 模块级（同名不同作用域不许混）
  2. 同作用域同名有两个不同 rhs ⇒ **整条剔除**（循环里重复赋值）
  3. 内联后出现 `today/now/random/uuid/time()` ⇒ **拒收**（不可复现 ≡ 随机）
  4. 内联后必须过三道验：能求值 + 跑两遍稳定 + **与测试写死的 expected 一致**

⛔ **第 4 条是整个量具的核心**：内联有没有改坏语义，裁判是 `chk(actual, expected)`
里那个作者亲手写的 expected，不是"能不能跑"。能跑但值不对 = **假鉴别力**
（在 fixed 上过、在 buggy 上挂，看起来完美无缺）。

═══ 三、读数（40 个 boltons 真实 bug fix，1882 条真实断言）═══

| 档 | 条数 | 占比 |
|---|---|---|
| **硬失败**：在参照实现上求值不了（**上下文门拦掉的**） | 1526 | **81.1%** |
| **软失败**：能求值，但与测试写死期望不符（**从未被记账的假鉴别力**） | 8 | 0.4% |
| ok（能求值且与写死期望一致） | 252 | 13.4% |
| ok_nogold（期望不是字面量 ⇒ **无法对拍，不算已验证**） | 96 | 5.1% |

分形态看（⛔ 两类探针**必须分开**：第一版只抽返回值断言，漏了整整一类）：

| 形态 | 总数 | 存活（ok） | 存活率 |
|---|---|---|---|
| 期望异常 `raises` | 190 | 60 | **31.6%** |
| 返回值 `expect` | 1692 | 192 | 11.3% |

内联救回（⛔ 分三档，不许只报总数）：

| 档 | 救回 | 其中**真有鉴别力** |
|---|---|---|
| 过了金标准对拍（返回值类） | 247 | **8** |
| 无金标准可对拍（返回值类，语义未证） | 293 | 4 |
| 期望异常类（语义由"抛对异常"保证） | 76 | 1 |
| **合计** | **616** | **13** |

拒收：时间/随机依赖 9、与金标准不符 123、两次运行不一致 10。

═══ 四、⛔⛔ 决定性交叉：三道门是串联的 ═══

commit 级（这才是决定能不能多修真实 bug 的量）：37 个候选里，
内联后从「0 条有鉴别力」变成「≥1 条」的只有 **4 个**：

| commit | 内联后鉴别力 | **形态门**（153 那把尺子） |
|---|---|---|
| `99dec84` | 0 → 5 | structural ✗ |
| `d0a284f` | 0 → 1 | structural ✗ |
| `4aa77cd` | 0 → 2 | structural ✗ |
| `8a2a93d` | 0 → 3 | structural ✗ |

⇒ **4 个全被形态门拦下**。形态门过得去的 5 个 operator commit 里，只有
`c1c25da` 三道门全过 —— 而它**不需要内联**（2→2，鉴别力本来就来自 raises
探针，156 条里已修好）。

⇒ **靠开上下文门才变可解的真实 bug：0 个。**

⛔ 结论不是"内联器没用"，是**串联门的性质**：开了收益最小的那道，等于没开。
81.1% 拦掉看着吓人，但那些探针救回来之后绝大多数是 **P2P（回归保护）**，
本来就在 fixed/buggy 上同值 —— 616 条里只有 13 条真能区分两版，
而这 13 条分散到的 commit 全部死在形态门上。

⇒ **下一步的方向因此改变：不是继续开后面的门，是攻形态门（84.9% 结构级
那道墙）。未动工，待拍板 —— 那是"新增修法族"级别的改动，不是本轮这种
量具活。**

═══ 五、过程中自己踩的两个量具坑（都在结论出来之前被抓到）═══

  1. **口径漏了一整个形态**：第一版只抽返回值断言 ⇒ `c1c25da`（明明已修好）
     显示「0 条鉴别力」⇒ 差点据此写下"内联增益全在形态门外"。
     ⛔ 一个「0」有两种含义（第 25 条）：**真的没有** vs **抽漏了**。
  2. **救回数从 247 直接归零**：改批量跑分时 `items_of` 传的是**原始表达式**
     而不是内联结果 ⇒ 跑的还是原表达式 ⇒ 恒失败。
     ⛔ 某维度恒为一个极端值，先怀疑量具（第 24 条）—— 两次都靠这条救回来。

═══ 六、契约 + 真注入 ═══

`tests/contract_context_gate_test.py`（新，21 项 + 9 项自检）：

  A 内联器基本正确性（绑定 / 内联 / 递归内联 / 无得可展返回 None）
  B ⛔ 四条自限各带**反证**：放宽②（歧义绑定）⇒ 必然产出与金标准不符的探针
  C 判档四档（none / mismatch / ok / ok_nogold）
  D ⛔⛔ **反证：能求值 ≠ 语义对；有判据 ≠ 有鉴别力** —— 这正是 616 vs 13
    的机制。谁把这两个数合并上报，谁就是重复本轮的误读
  E 量具自检可复现（`selftest()` 9 条全绿）

⛔ **不落地**：内联器**没有**接进 `realbug_import.py`。收益实测为 0，
接进去等于给导入器增加一层未获收益的复杂度。脚本与契约保留 —— 它们是
「这道门开不开、开了值多少」这问题的答案，不是产品代码。

═══ 七、残留 ═══

  · `n=40` 个 commit，且全部来自 boltons 单仓 ⇒ 分布是**这一个仓库**的。
  · 软失败 0.4% 是好消息（既有判据基本可信），但也只有 8 条样本；
    raises 类**无法**用金标准对拍（它比的是"抛没抛"，没有返回值可比）
    ⇒ 那 76 条救回的语义风险**没有**被排除，只是被标注。
  · 内联只处理 `name = <expr>`；fixture（`pytest.fixture` 注入的对象）、
    类属性、import 别名**都不在内联射程内** ⇒ 真实拦截率只会更高不会更低。

### 158. ⛔⛔ **「修好真实 bug」里的那一改是从基线抄来的 —— 拿掉答案后，模板提议器与真模型都是 0**（2026-10-26）

═══ 一、怎么撞出来的 ═══

上一轮（157）的方向是"下一步攻形态门"。动工前先回头质疑了一个**从没被
质疑过的前提**：真实任务域里 `env.source`（基线）用的是**修复后**的源码，
而五个 `revert_*` 的签名是 `(broken_src, base_src)` —— 它们把 broken
按位置对齐回 base。

    ⇒ base 里有什么，修法就能产出什么；base 里没有的，它一个字节也造不出来。

═══ 二、2×2 对照（同一道真实 bug boltons `c1c25da`，只改基线来源）═══

| 组 | 题源 | 基线 | 提议器 | 结果 |
|---|---|---|---|---|
| **A** | 真实 bug | 修复后源码 | 模板 | 轮 1 `fix_control_flow` reward=1.0 ⇒ **25/25 修好** |
| **B** | 真实 bug | **缺陷版本身** | 模板 | 3 轮 **0 提交**，23/25 依旧失败 |
| **C** | 真实 bug | **缺陷版本身** | **真模型** qwen2.5:7b | 3 轮 **0 提交**，23/25 依旧失败 |
| **D1** | V6 自造题 | 原实现（= 答案） | 模板 | 轮 1 修好 25/25（这就是 121 次提交的世界） |
| **D2** | V6 自造题 | **变异版本身** | 模板 | 3 轮 **0 提交**，23/25 依旧失败 |

⛔ C 组必须证明模型**真的被调用了**（否则"LLM 也不行"是个假证据）：
`last_error=(空)、重试=0、原始输出长度=371` ⇒ 模型确实输出了，提了
「修复布尔运算」胶囊 ⇒ reward 仍 0。
（第一次跑 C 组时拿到的其实是 **404 `model 'qwen2.5' not found`** ——
本机模型带 tag（`qwen2.5:7b`）。那一格我当时就标注为"读数不成立"，没拿它
当证据。⛔ 一个 404 有两种含义：端点挂了 vs 模型名没写全。）

⛔ B/D2 的失败形态是 `saturated:stagnated`（**无候选能超过基线**），不是
被闸拦下 ⇒ 是"修法没产出"，不是"闸挡住了"。这两种失败长得像，含义相反。

═══ 三、机制级证据（比实验更硬）═══

    base == broken  ⇒ 五个 revert_* **全部逐字返回输入**（恒等操作）
    base = fixed    ⇒ revert_control_flow 改 1 行：
                       `if val > 2 ** len_:` → `if val >= 2 ** len_:`
                       —— 正是人类修复的那一行，**值取自 base**
    base = 错的（`<=`）⇒ 修法跟着产出 `<=`（**盲从**）

第三条是刀刃：改动的来源**只能是 base**。若修法是在"修"，它不会把一个
raise 阈值从 `>` 改成 `<=`（方向完全相反）。它照做了 ⇒ 它在对齐，不在修复。

═══ 四、这条结论的分量 ═══

  · 153/156 记的"第 1 轮修好真实 bug"，其准确含义是：
    **系统自己贡献的是"定位到那一处"（靠判据，这是真能力）；
    "改成什么"来自基线（= 人类答案）。**
  · 121 次成功提交在自造题上**没有**这个问题（题就照基线变异而来，
    对齐基线即正确答案，同源性在 153 已记）—— 但机制是同一个：**对齐**。
  · ⇒ 谁要拿"修好了真实 bug"当能力证据，必须同时报这一条。

═══ 五、真正的缺口因此被重新定义 ═══

不是"形态门"（157 的推断方向需要修正），而是：

    **V6 没有「判据驱动生成补丁」这一层。它只有「对齐」，没有「合成」。**

`LLMProposer` 也填不上这个缺口：它提的是"**用哪个胶囊**"（技能选择），
不是"**改什么代码**"。所以即使模型提对胶囊，执行层仍是 `revert_*(broken, base)`
⇒ base 无答案 ⇒ 恒等。C 组就是这个结果。

⇒ 补这个缺口不是加一个 `revert_*` 能解决的，需要新的一层。未动工，待拍板。

═══ 六、契约 ═══

`tests/contract_baseline_leak_test.py`（新，20 项）：

  A 恒等：`base == broken` ⇒ 五个修法逐字返回输入
  B 有效：`base = fixed` ⇒ control_flow 产出改动（证明 A 不是"修法本就空转"）
  C ⛔⛔ **反证（盲从）**：base 写错 ⇒ 修法跟着产出那个错的值
  D 对照开关 `--baseline {fixed,buggy}` / `--proposer {template,llm}` 都在
    （否则这张表无从复现）

`scripts/realbug_experiment.py` 新增 `--baseline` 与 `--proposer`
（默认 `fixed` / `template` ⇒ **生产行为逐字不变**）。

═══ 七、残留（⛔ 全是削弱结论的方向，如实记）═══

  · **n=1**：真实 bug 那一格只跑了 `c1c25da` 一个。不是偷懒 ——
    boltons 里"能自动物化（过上下文门）**且**形态门过得去"的真实 bug
    **目前只有这一个**（`93185b2` 自动物化 0 条，766b554 卡上下文门，
    64e6430 卡上下文门）。这个"只剩 1 个样本"本身就是三道门串联的读数。
    ⛔ **更正（161 实测）**：这里原写「766b554 只改文本」**是错的** ——
    它的真实 diff 是 `abs_bytes <= next_size` → `<`，纯比较符翻转，
    形态**完全在合成层射程内**；它卡的是上下文门（71/71 条探针求值不了）。
    161 已把它**解锁**（判据给足后第 1 轮修好）。详见 161。
  · C 组只跑了 3 轮、1 个模型（qwen2.5:7b）。更强的模型未必 0 ——
    但**执行层恒等**这一条与模型无关：`revert_*(broken, broken) ≡ broken`。
  · D1/D2 用的是同一环境上的合成题（`::m0`），不是仓库 `tasks/` 里的标准题。

### 159. **补上了「判据驱动生成补丁」这一层：签名里没有 base —— 拿掉答案后它照样修好同一个真实 bug**（2026-10-26）

═══ 一、起因：158 留下的缺口 ═══

158 条取证出：`revert_*(broken, base)` 只会「按位置对齐回 base」，真实
任务域 `env.source` = 修复后源码 = **人类答案** ⇒ 「修好真实 bug」里
「改成什么」是抄来的。缺口被定义为：**V6 没有「判据驱动生成补丁」这一层
—— 只有对齐，没有合成。**

本轮把这一层做出来了：`aether/synthesize.py`（新模块）。

═══ 二、⛔⛔ 它的定义性特征：签名里没有 base ═══

    revert_*(broken_src, base_src)      ← 答案来自 base
    synthesize_patch(broken_src, tests) ← 答案来自**判据反馈**

这不是"换个写法"，是**信息源换了**：base 是答案，判据只是尺子。
把 base 从签名里拿掉，是为了让「有没有偷看答案」**结构上可判定** ——
契约用 AST 静态查：本模块不存在任何 `.source` 属性访问、任何 `base`
形参。想偷看都偷不到。

═══ 三、⛔ 它是**枚举式程序合成**，不是"模型凭空造代码"═══

做法：定位（失败判据 ⇒ 顶层定义）→ 枚举候选（比较算子翻转 / 整数常量
±1 / 加减翻转）→ 每个候选跑一遍判据 → 取严格优于基线者。

搜索空间由候选生成器给定 ⇒ **覆盖不到的形态它一个字节也造不出来**。
而 153 普查过：真实修复 **84.9% 是结构级**，真算子级只有 **5.5%**
⇒ 本层的射程上限就在这 5.5% 里。

═══ 四、决定性对照（同一道真实 bug boltons `c1c25da`）═══

| 修法 | 基线=修复后（有答案） | 基线=缺陷版（**拿掉答案**） |
|---|---|---|
| `revert_*`（对齐） | 轮 1 修好 25/25 | 3 轮 **0 提交**（158 的 B 格） |
| **`synth`（合成）** | 轮 1 修好 25/25 | 轮 1 **修好 25/25** |

⛔⛔ 最强的一条：两组 synth 实验的输出**逐字相同**，连 harness id 都是
`8bbe33a1` ⇒ **结果与基线无关**（这正是"不看基线"的可执行定义）。
而 `revert_*` 在同样两组上是「修好 / 0 提交」的**强依赖**。

产出的补丁与人类修复**逐字一致**（1 行 diff：`val > 2 ** len_` →
`val >= 2 ** len_`）。搜索统计：候选 60、实跑 60、跑挂 0、**全绿候选
只有 1 个** —— 那唯一解正是人类那一行。

═══ 五、机制反证：盲从**判据**（与 158 的"盲从基线"对称）═══

| | 158 的 `revert_*` | 159 的 `synth` |
|---|---|---|
| 把 **base** 写错（`<=`） | 跟着产出 `<=` | ——（它根本没有 base） |
| 把 **判据期望**改掉 | 不受影响 | **产出跟着判据变** |

⇒ 信息源确实换了：一个跟 base 走，一个跟判据走。契约 C 组钉的就是这条
（且带"反证不是空跑"的对照：原判据下**确实**能找到，改动后才找不到）。

═══ 六、⛔⛔ 分寸：它没有让 V6「更宽」═══

它把「能修的那一类」从"必须抄答案"变成"能自己搜出来"，但**没有扩大
"能修的那一类"的边界** —— 形态门（84.9% 结构级）仍在原位，合成层
结构上够不到。契约 D 组钉死了射程边界：结构级缺陷（缺一个分支）
⇒ `found=False`，但**必须记账搜过**（`n_cands>0`，不是"没开工"）。

⛔ 谁把「拿掉答案也修得好」读成「V6 会修 bug 了」，谁就漏了这一段。

═══ 七、⛔ 固有风险：它选出的补丁必然在发展集上更绿 ═══

筛选用的是**发展集判据** ⇒ 选出来的必然是"发展集上更绿"的那个
⇒ 这就是 overfit 的形状，held-out 闸照常要过。
（与 `revert_*` 的差别不是"更安全"，是 **overfit 的方式不同**：
revert 抄答案，synth 搜答案 —— 两者都要由闸裁决。）

═══ 八、代价（第 71 条：量代价）═══

  · 单个候选一次判据跑分 ⇒ 本例 **60 次沙箱 / 7 秒**
  · 接入 evolution loop 后一轮 **3m27s**（模板组是秒级）
  ⇒ 每一次调用都是真代价，所以**默认不在任何生产技能池里**。

═══ 九、⛔ 默认不上场（机制就绪 ≠ 接入生产）═══

`synth_operators` 进了 `KNOWN_STRATEGIES`（`_apply_one` 认得这个名字），
但 **`cli.py` 的生产技能池里没有它** ⇒ 没有任何生产调用点会提名它
⇒ 默认关。契约 H 组钉死这条（若哪天 cli.py 里出现了它，说明它已默认
上场，必须重新评估代价）。

═══ 十、过程中实踩的三个坑（都在结论之前被抓到）═══

  1. **`render_patch` 的回调是两个参数** `mutate(b, g)`。写成单参数 ⇒
     每次 TypeError 被**静默**吞掉 ⇒ 全部返回 `unchanged` ⇒ 看起来
     像"搜不出修复"。**"全部 unchanged" 是这个 bug 的唯一症状。**
  2. **`render_patch` 返回 `(源码, 渲染模式)` 元组**。当字符串用 ⇒ 每条
     候选都"跑不起来" ⇒ 又被 `if blew: continue` 静默跳过 ⇒ 假阴性。
  3. **定位器只看判据名会漏**：判据名常常是 `t1` / `p3` 这种编号，
     标识符只在 `call` 里（`f(10)` ⇒ `f`）⇒ 量具自检搜不出修复，
     看起来像"这一层不行"，实际是**定位没开工**。改为名 + call 拼接。

⛔ 三次都是同一个形状：**「0 / 全 unchanged / 搜不出」既是"世界没有"
也可能是"尺子没量"** —— 第 24 条，本轮第三次靠它救回。

═══ 十一、契约 ═══

`tests/contract_synthesize_test.py`（新，30 项）：

  A ⛔⛔ 结构性不偷看（AST 查：无 `.source` 属性访问、无 base 形参、
    签名必需参数只有 `(broken_src, tests)`）
  B 量具自检（已知算子级 bug 必须能搜出，且产物是最小编辑）
  C ⛔⛔ 刀刃反证：判据改向 ⇒ 产出跟着变（+ 反证不是空跑的对照）
  D 射程边界：结构级修不了，**但必须记账搜过**
  E 不劣化：基线已全绿 ⇒ 不动手
  F 记账：语法错误 / 非 str 源码 ⇒ `blew=True`，**不许**当 0 分
  G 定位与渲染（渲染模式 split/fallback 分得开，必须可见）
  H ⛔ 默认不上场（生产 cli.py 池里没有它）

═══ 十二、残留（⛔ 全是削弱结论的方向，如实记）═══

  · **n=1**：真实 bug 那一格只有 `c1c25da`。boltons 里"能自动物化
    （过上下文门）**且**形态门过得去"的真实 bug 目前就这一个。
  · ⛔ **闸没参与**：两轮实验的 `verdict` 都是 `no_gate`（装置本身没挂
    held-out 闸）⇒ 这个"修好"**未经泛化裁决**。E1/E2 同口径可比，
    但"它在 held-out 上会不会被拦"**本轮没量**。
  · **射程没在大样本上量**：5.5% 是 153 的形态普查推出来的上限，
    不是本层在 73 个真实 bug 上的实测命中率。要量得先解决物化率。
  · 定位器只认顶层 `def`/`class`；fixture、嵌套定义、import 别名都不在
    射程内 ⇒ 真实定位成功率只会更低。
  · 候选集只有三类（比较算子 / 整数常量 / 加减）。每加一类，搜索空间
    与 overfit 风险同步放大 —— 扩之前必须先量代价。

⛔⛔ **补记（160 条实测）**：本条"轮 1 修好 25/25"是在**判据最密**
（25 条全给）的条件下取得的。160 条量了判据稀疏度：只给 1 条判据时
本层 **5/5 全错**（未见判据通过率 0.25），k≥3 才收敛。
⇒ **引用本条读数时必须同时引用 160 条那张表。**

### 160. ⛔⛔ **159 那条"未验证的 overfit 风险"实测为真：只给 1 条判据时，合成层 5/5 全错**（2026-10-27）

═══ 一、起因：159 留下的一条声明，和一个陷阱 ═══

159 条补上合成层时写了：

    筛选用的是发展集判据 ⇒ 选出来的必然是"发展集上更绿"的那个
    ⇒ 这就是 overfit 的形状。

但那轮实验的 `verdict` 是 `no_gate`（闸没参与）—— 已确认是**实验装置
固有**（158 的 A 组同样是 `no_gate`）⇒ 两组同口径可比，但**风险没被测过**。

⛔⛔ 这里有个陷阱必须先避开：159 的合成补丁与人类修复**逐字一致** ⇒
拿去 held-out 上跑必然 100% 通过 ⇒ 那是**恒真验证，没有信息量**
（第 122 条：构造必然 ≠ 证据）。

═══ 二、改量「判据稀疏度」═══

只给合成层 k 条判据，看它搜出的补丁在**没给它看的那些判据**上还成不成立：

    判据给少了 ⇒ 它会搜出一个"满足你给的这些、但不满足其余"的补丁
    ⇒ 那不是修复，是**拟合判据**。

（`scripts/probe_synth_overfit.py`，新。子集必须含 ≥1 条在缺陷版上失败
的判据，否则缺陷版在子集上全绿 ⇒ 本层判定"无增益可图" ⇒ 不动手。）

═══ 三、读数（真实 bug boltons `c1c25da`，25 条判据，每档 5 个随机子集）═══

| 给的判据数 k | 搜出 | 与人类修复一致 | **未见判据**通过率 |
|---|---|---|---|
| **1** | 5/5 | **0/5** | **0.25** |
| 2 | 5/5 | 4/5 | 0.843 |
| **3** | 5/5 | 5/5 | **1.0** ← 收敛 |
| 5 / 10 / 25 | 5/5 | 5/5 | 1.0 |

k=1 时它搜出的是 `cmp@L160`，而人类修复在 `L164` ⇒ **满足给它那 1 条、
破坏其余 18 条**。这是"拟合判据"的教科书形态，不是理论担心。

═══ 四、⛔⛔ 两条必读推论 ═══

  1. **判据必须够密**：这条 bug 上 **k≥3 才收敛**。判据稀疏时本层产出的
     是凑数解 —— 过了给它的、挂了没给它的。
  2. ⛔ **159 报的"修好"是在 k=25（最宽松）条件下取得的。**
     谁引用那个读数，必须同时引用这张表。

⇒ 这两条已写进 `aether/synthesize.py` 模块头，且有契约盯着不许删
（文档即契约 —— 删掉警示 = 删掉这条风险的唯一入口）。

═══ 五、机制复现（契约，秒级，与真实 bug 同形）═══

`tests/contract_synth_overfit_test.py`（新，15 项）：

  O1 量具对照：人类修复在未见判据上必须全过（否则 O3 是恒真空判据）
  O2 判据够密（2 条）⇒ 搜出正确解，与人类修复逐字一致
  O3 ⛔⛔ 只给 1 条 ⇒ 补丁 ≠ 人类修复，且**在未见判据上挂**
  O4 反证不是空跑：只给 1 条时**确实**搜出了东西（否则 O3 恒真）
  O5 ⛔ 凑数补丁**确实满足**给它的那条判据 ⇒ 是拟合判据，不是修 bug
  O7 ⛔ 模块头的 overfit 警示 + 实测阈值不许被删

⛔ 玩具设计上有个坑（第一版白跑了）：**正确解必须排在枚举顺序后面**。
若正确的候选恰好排第一，它会先命中 ⇒ overfit 复现不出来。真实 bug 上
之所以复现了，是因为凑数解 `L160` 恰好排在正确解 `L164` 前面。

═══ 六、残留（⛔ 削弱结论的方向）═══

  · **这不是真正的 held-out 闸**。本实验用的是同一批真实判据的**随机子集**，
    量的是「判据稀疏度 → 泛化」；真正的闸（`NonRegressionGate` +
    `FrozenTask`）是另一回事，**仍然没跑过**。两者别混。
  · **n=1**：只有 `c1c25da` 一道题 ⇒ "k≥3 收敛"是**这一道题**的阈值，
    不是普适常数。别的 bug 可能需要更密的判据。
  · 每档只跑 5 个随机子集（seed 固定，可复现）。
  · k=1 的"全错"是在「必须含 1 条失败判据」的约束下取的；若那 1 条恰好
    鉴别力极强，结论未必成立 —— 本轮没测这种情形。

### 161. ⛔⛔ **重测「形态」那把尺子（假设被否决）+ 把 n=1 提到 n=3 —— 并在第 4 个上撞见「found ≠ 修好了」**（2026-10-27）

═══ 一、起因：一个自己的假设，和一个悬着的 n=1 ═══

160 留下的开口是 **n=1**（只有一道可物化的真实 bug）。开口之前，先去查
了一个**从未被质疑过的口径**：153 的形态普查判「可达」的条件是

    整个 Module 树同构 + 差异只在算子/常量

⇒ 一个 commit 只要顺手改了别处（重构、加 import、调类结构），整棵树就
不同构 ⇒ 被判不可达 —— **哪怕核心修复就是那个 `>` → `>=`**。

我的假设：**旧尺子偏悲观，放宽到「某个顶层 def/class 内部」应该能救回一批。**

═══ 二、新尺子：不问「整棵树同不像」，问「有没有一个单元不用 INSERT」═══

`scripts/probe_shape_ruler.py`（新）。三档，从宽到严全部报告：

    L1 整个文件的差异全是算子/常量级（= 旧口径）
    L2 至少一个顶层单元内部是纯算子/常量级
    L3 至少一个顶层单元内部的变化**全落在合成层实际候选集**里
       （cmp 翻转 / 整数 ±1 / Add↔Sub）—— 其余 UPDATE（字符串、and/or、
       not 增删）是 revert_* 够得着而 synth 够不着的

⛔ 8 条自检先跑，判错就停机。其中两条必须这样：
`c1c25da` ⇒ L3；`5eb6cc0`（新增两行 `if`）⇒ X（INSERT 语句谁都够不到）。

═══ 三、⛔⛔ 读数：**假设被否决** ═══

| | 数量 | 占比 |
|---|---|---|
| 旧口径 operator | 11/215 | **5.1%** |
| 新口径（单元级，剔除 docstring） | 13/215 | 6.0% |
| ⛔ 其中真落在 synth 候选集内（L3） | 4/215 | 1.9% |

153 报 5.5%（n=73），这里独立重测得 5.1%（n=215）⇒ **旧尺子没偏。**

放宽只多救回 2 个，而那 2 个的差异**全是 `const_str`**（改错误消息文本），
不是假设的"别处连坐"。

⛔⛔ 而且第一版的结果比这个糟得多：不剔除 docstring 时，8 个「旧判死、
新判活」的分歧里**无一例外**都是「核心是结构改动、顺手改了 docstring」
⇒ 新尺子被那个 docstring 骗成了"可达"。
**放宽口径 ≠ 更准。** 这条现在是自检 S4（契约盯着）。

═══ 四、形态墙的硬度：值不值得扩候选集 ═══

202 个当前不可达的修复里：

| 类型 | 数量 | 含义 |
|---|---|---|
| E | **7** | 结构差异全是「搬文件里**已有**的子树」⇒ 候选集扩到"用已有表达式替换"即够得着 |
| mix | 0 | 部分靠搬运 |
| N | **143** | ⛔ 必须凭空造新东西（新名字/新调用/新常量）⇒ 扩候选集也没用 |
| none | 52 | 顶层增删等 |

⇒ **扩候选集的天花板：7/150 = 4.7%。** 投入到产出比极差，不建议做。

═══ 五、端到端漏斗（形态 × 判据，157 的 37 个样本）═══

    有明确改动的 commit        37  ████████████████████████████████
    ≥1 条 F2P（判据关最低线）     11  ██████████      ← 掉 26
    ≥3 条 F2P（参考）            6  █████          ← 掉 5
    且形态 ≥ L2                1  █              ← 掉 5
    且形态 = L3（synth 射程）     1  █

⇒ **37 个里同时过两关的只有 1 个，就是 `c1c25da`** —— 与 n=1 完全吻合。

⛔ 口径校准：160 的「k≥3」是**给合成层的判据总数**（含回归保护），而这里
的 F2P 是**有鉴别力的判据数**。159 那次成功是「给全 25 条（23 条 P2P +
2 条 F2P）」⇒ 若拿 ≥3 当 F2P 门槛，连唯一成功案例都会被算掉。**P2P 是有
用的**——它们是"别破坏其余行为"的负约束。

═══ 六、⛔ 反向看：提高物化率能解锁的**全部**候选 ═══

形态 = L3 但 F2P = 0 的，一共 **3 个** ⇒ 这就是上界（1 → 最多 4）：

| commit | 位置 | 形态 | 卡在哪 |
|---|---|---|---|
| `766b554` | strutils.bytes2human | cmp（`<=`→`<`） | 上下文门 71/71 |
| `93185b2` | timeutils.daterange | cmp（`<`→`<=`） | 上下文门 12/18 |
| `64e6430` | setutils.IndexedSet | addsub（`+`→`-`） | 上下文门 37/39 |

机制是**同一个**：测试里用了局部别名 / fixture / 多步序列
（如 `b2h = strutils.bytes2human`，然后断言 `b2h(1024) == '1K'`）
⇒ 抽出来的探针脱离上下文是 `NameError`。

═══ 七、解锁实证：n=1 → n=3（⛔ 基线＝缺陷版，即**不看答案**）═══

| 真实 bug | 判据来源 | 结果 |
|---|---|---|
| **`766b554`** | 作者测试 `test_bytes2human` 的 12 条断言（照抄，只把别名换回顶层名） | 5/12 → **12/12**，补丁 `abs_bytes <= next_size` → `<`（人类那一行） |
| **`93185b2`** | 153 注入的那条（含 `inclusive=True`）+ 4 条回归保护 | 4/5 → **5/5**，补丁 `start < stop` → `<=`（人类那一行） |

⛔ 复现：`scripts/probe_unlock_candidates.py`（3 个候选全在里面，含那条
写坏的判据 —— 它是第八节现象的成因，不要"顺手修好"它）。

⛔ **判定口径**：看**改动的行**，不是整份文件。`766b554` 的作者在同一 commit
里顺手往 docstring 加了两行 doctest ⇒ 整份文件与人类版本**不相等**，但改动
的行完全相等。第一版脚本比的是整份文件，把它误判成了"改在别处"（还好在
写结论之前核对了 —— 第 24 条的又一次兑现）。
**不是**「系统能自动从仓库端到端修」。自动抽取至今过不了上下文门。
（分寸同 158：谁把这条读成"V6 会修 bug 了"，谁就漏了这一段。）

⇒ `93185b2` 还有一层特殊价值：它是**同一道题在两种机制下的对照** ——
153 那次是 revert_* + 有答案 ⇒ 修好；158 证明那条是抄答案；本轮改成
synth + 无答案 ⇒ **还是修好**。同一个 bug，换了机制，结论站住了。

═══ 八、⛔⛔ 第 4 个候选 `64e6430`：**found=True，但改错了地方** ═══

只有 2 条 F2P、且其中一条我写成了 SyntaxError（恒失败）⇒ 「全绿」**根本
不可能达到** ⇒ 正确答案（`+`→`-`，L155）与一个改在**不相干位置**的凑数解
（`len(ded) > 384` → `<`，L122）并列 6/7 ⇒ 按「通过数最多、先到先得」
选中了凑数解。

    found=True、gain>0、new_ok 6/7 —— 可它跟那个 bug 毫无关系。

⇒ **`found` 有两个含义**：真找到 vs 找到个凑数的。这是 160 那条 overfit
机制在**真实 bug 上的第二例**（第一例是随机判据子集实验）。

⇒ 产品侧加了 `SynthResult.full_pass`：**全绿是天然的分水岭**，现在显式可查，
调用方不必自己算 `new_ok == n_tests`。
⛔ 但它是**必要非充分**：契约 P3 证明了存在「另一种改法也能全绿」
（`>= 10` 与 `> 9` 在这套整数判据上不可区分）⇒ 全绿之后**仍要过 held-out**。

═══ 九、⛔ 对自己旧记载的一处**更正** ═══

156/158 里写的「766b554 ✗形态门（只改文本）」**是错的**（5964 行已就地更正）：
它的真实 diff 是 `abs_bytes <= next_size` → `<`，纯比较符翻转，形态完全
在射程内 —— 它卡的是上下文门，本轮已解锁。
⇒ 记载偏了一格，形态墙就会看起来比实际更厚，决策方向会被带偏
⇒ 就地更正而不是悄悄改，改动痕迹留着。

═══ 十、实踩的三处量具 bug（都在读数出来之前被自检抓到）═══

  1. **`diff_points` 先做 `type(a) is not type(b)` 检查** ⇒ `Gt` vs `GtE`
     还没轮到算子分类就被判 struct ⇒ 连纯 `>`→`>=` 都判不出来
     （症状：`c1c25da` 冒出 90 多处差异）。⇒ 原子节点必须先于类型检查。
  2. **常量没判「完全相同」** ⇒ `Constant(10)` vs `Constant(10)` 被记成
     一处改动 ⇒ 文件里每个字面量都变成"差异"。同上一条形状。
  3. **`_point_kind` 只处理「两边都是原子」** ⇒ `Constant(0)` vs `BinOp`
     （一边是原子一边不是）返回 None ⇒ **漏判**（偏乐观）。补齐后才有
     「搬运已有子树」与「凭空造新子树」的区分。

⛔ 三次都是同一形状：**「处处是差异」与「处处没差异」同等可疑**（第 24 条）。

═══ 十一、契约 ═══

`tests/contract_shape_ruler_test.py`（新，13 项）：
A 离线自检（**复用脚本自己的实现**，契约不抄第二份 ⇒ 不会漂移成两把尺子）
B 判档性质（docstring 不算变化 / 别处不连坐 / INSERT 一律不放过）
C ⛔⛔ 候选集映射不许漂移（`_SYNTH_DESC_MAP` ↔ `synth_candidates` 的产物，
  谁给合成层加一类而不登记，L3 就会静默低估射程）

`tests/contract_synth_overfit_test.py` 加 **P 组**（9 项）：found ≠ 修好了
（P2 恒失败判据 ⇒ found=True 而 full_pass=False；P3 另一种改法也能全绿）。

═══ 十二、残留（⛔ 全是削弱结论的方向）═══

  · ⛔ **判据是人工转写的**。三个候选里两个成功靠的是"人告诉它测什么"。
    自动抽取（别名绑定 / fixture / 多步序列）**一行没动**，仍是上下文门。
  · n=215 个 commit 全部来自 boltons **单仓**；且 37 个有判据读数的样本
    来自 157 的 limit=40。别的仓库分布未知。
  · `64e6430` 只试了两版判据就撞上 `found≠修好`；**没有**继续调判据去把它
    修对 ⇒ 它现在是"未解锁"，不是"不可能"。
  · 扩候选集的天花板（E 档 7 个）是**静态**推的：搬来的子树是否**真的**
    让判据通过，一次都没跑过 ⇒ 7 是乐观上界。
  · 三个成功案例都**没有**过 held-out 闸（装置是 `no_gate`，与 159 同口径）。

### 162. ⛔⛔ **上下文门的方向一直是反的 —— 判据抽取层落地，第一个「全自动端到端」的真实 bug**（2026-10-28）

═══ 一、起点：161 留的缺口，加一个从没被问过的量 ═══

161 收尾时白纸黑字写着：那三个"修好的真实 bug"，**判据全是人手写的**。
⇒ 端到端链路断在**第一公里**。而上下文门虽然被量成 81.1%，它一直是个
**没有成因分布的总数** —— 失败就是失败，没人问过「为什么失败」。

本轮先做了一个三行探针的最小验证（同一个真实 bug boltons `766b554`）：

| 探针 | 在 fixed 上 | 在 buggy 上 |
|---|---|---|
| `b2h(1024)`（原样抽出） | `NameError: b2h` | `NameError` |
| `strutils.bytes2human(1024)`（**157 内联器的产物**） | `NameError: strutils` | `NameError` |
| `bytes2human(1024)`（降回裸名） | `'1K'` | `'1024B'` ← **有鉴别力** |

═══ 二、⛔⛔ 结论：**157 的内联器方向反了** ═══

`run_in_sandbox(source, tests)` 的 source 是**被测模块源码本体** ⇒ 沙箱命名
空间里只有该模块**内部**的名字，**模块对象自己并不在那儿**。而 157 的
`inline_expr` 做的是「把局部别名展开成**更外层**的作用域名」：

    b2h  ⇒  strutils.bytes2human     ← 引进了一个沙箱里根本不存在的新自由变量

⇒ 它不是"没做"，是**朝着唯一错的方向做**。正确方向是**降回模块内裸名**。
这一类叫 **自指模块别名**。它是**纯 AST 可判定**的：不需要模型、不需要 pytest、
不需要联网。

═══ 三、⛔ 两种形态，缺一个就漏一大片 ═══

    A 直写前缀   assert strutils.strip_ansi(x) == y      ⇒  strip_ansi(x)
    B 局部别名   b2h = strutils.bytes2human; b2h(1024)   ⇒  bytes2human(1024)

⛔ **A 比 B 普遍得多**：`test_strutils.py` 里绝大多数断言是直写形态，用别名的
只有 `test_bytes2human` 一个函数。第一版只做了 B ⇒ 71 条里 **56 条落进
「other」** —— 一个维度全压在一档就该怀疑量具（第 24 条），这才补的 A。

═══ 四、读数（1882 条真实断言，与 157 同一批样本）═══

| | 数量 | 占比 |
|---|---|---|
| 能直接用的（含 gold 对拍） | 252 | 13.4% |
| 上下文门拦掉的 | 1630 | 86.6% |

⛔ 口径说明：这里的「拦掉」比 157 的 `none`（81.1%）**更严** —— 它把
`mismatch`（假鉴别力）和**期望值不是字面量、无法对拍**的也一并算作不可用。
多出来的 96 条就是后者。

**公平对照（⛔ 两个机制走完全同一套验收）**：

| | 尝试 | 变可求值 | 过金标准 | **有鉴别力** | 拒收 |
|---|---|---|---|---|---|
| 157 内联器（往外展） | 1139 | 616 | 248 | **13** | 9 |
| 162 降级（降回裸名） | 1233 | 748 | 370 | **20** | 17 |

⛔⛔ **这份对照第一版是不公平的**：给新机制走完整三验（含金标准对拍），
却只给老内联器量"能不能求值" ⇒ 两行数字口径不同，不能比。改成**候选按
去重后的表达式统一评测**（同一表达式只跑一次，标注来自 old / new / both）
才是这版。**能求值 ≠ 能用，相差 18 倍**（748 : 20）。

**剩下的按成因分**（908 条）：`other` 712 (43.7%) / `rebound` 171 (10.5%，
多步序列) / `fixture` 25 (1.5%，pytest 注入，静态不可解)。

**commit 级**（这才是决定性的）：40 个候选里 37 个有效，本来 ≥1 条鉴别力
判据的有 6 个 ⇒ **降级后新变成 ≥1 条的有 5 个**（`99dec84` / `d0a284f` /
`4aa77cd` / `766b554` / `8a2a93d`）。

═══ 五、⛔⛔ **本节这张表已作废 —— 见 163** ═══

⛔⛔ **不要用本节的数字。** 它是在 162 落地过程中、抽取层重构（`extract_criteria`
抽出来成为产品模块）**之前**的一次一次性脚本读数上取的；那版代码没有提交，
契约也没覆盖它 ⇒ **不可复现**。

163 用 `scripts/probe_auto_unlock.py --reach --out <file>`（已提交、契约已覆盖）
重跑，得到的是**另一个分布**（成功数 1 → **2**，found 未全绿 3 → 1）。差异来自口径，
不是随机波动。旧表留在这里只是为了让记载连续，**数字一律作废**。

    作废的行：   1 same_core_fix / 3 found 未全绿 / 13 no_fix / 12 no_f2p / 11 no_criteria
    163 的读数： 2（1 exact_file + 1 same_core_fix）/ 1 elsewhere / 14 no_fix
                 / 14 no_f2p / 9 no_criteria

⇒ 教训（第 49-52 条可复核性的一个具体反例）：**读数必须由「仓库里那份脚本」产出，
而且脚本必须能 `--out` 落盘**。跑在 `/tmp` 里的一次性脚本上、或跑在未提交的
中间态上的读数，口径一变就永远无法自证，只能整节作废。

链路：`git` → 自动抽断言 → 降级 → 沙箱验语义 → `synthesize_patch`（**不看答案**）
→ 与人类 diff 对拍。`scripts/probe_auto_unlock.py`。

 **`766b554`（boltons bytes2human rolls over at powers of 1024）**：

    71 条断言 → 60 条候选（7 条期望值是 bytes、不可序列化 ⇒ 显式丢弃）
    → 59 条过三验 ⇒ k=59、其中 F2P=7
    synthesize_patch: base_ok 52/59 → new_ok 59/59，full_pass=True
    机器产的一改：if abs_bytes <= next_size:  ⇒  if abs_bytes < next_size:
    人类产的一改：同上（逐字相同；人类还在 docstring 里多加了 2 行 doctest）

⛔ 判定口径：**比改动的行，且作者的顺手改动不算**（161 第七节）。第一版比
"改动集合相等" ⇒ 把这次成功案例判成了 `elsewhere`（同一个坑第三次踩）。

⛔ `k=59 ≥ 3` —— 按 160 的判据密度约束，这条读数才敢报。

**那 3 个凑数解值得一提**：`ec1ff9f`（人类修的是 typo `issupserset`）与
`d0a284f`（人类修的是负索引边界）**是两道完全不同的题，机器给出的是同一个
补丁**（`if index < 0` → `if index > 0`）。三者 `full_pass` 全 False
⇒ 161 第八节的「found ≠ 修好了」在这里得到**第三、四、五个实例**。

═══ 六、⛔ 一条新的静态限制：期望值必须能进沙箱 ═══

沙箱用 JSON 传参 ⇒ `bytes` / `bytearray` / `datetime` 类的期望值**序列化不了**
⇒ 这类判据**结构上进不了 V6**（`766b554` 有 7 条、`strutils` 尤其多，因为它
大量测 bytes）。第一版这个坑被踩了两次（探针崩溃、契约 H 组崩溃各一次）
⇒ 提到抽取层 `extract_criteria` 处理，并**记账**（`stats.n_unjsonable`），
不静默丢弃（跳过 ≠ 通过，第 149 条）。

═══ 七、落地：`aether/extract.py`，且**规则只有一份** ═══

新增产品模块 `aether/extract.py`（与 `synthesize.py` 同款处理：**可用性已验证、
但不自动进生产池**，接不接生产留给后续决策）。⛔ 同时把 157 脚本里的那七个
规则实现**迁出来**（`probe_context_gate.py` 现在是重导出，保留 `run_all` /
判档 / 报告）—— 规则的 duplicated copy 一旦各自演进，两把尺子就会漂移、读数
无法对拍（161 的 C 组盯的就是这类漂移）。迁移后 157 的自检与契约组**逐条重跑
通过**，读数未变。契约 F 组锁住这件事。

═══ 八、实踩的四处量具 bug（都在读数出来之前被自检抓到）═══

  1. **职责错位**：把"链式别名传播"塞进 `demote_binds` ⇒ 自检 E 失败。
     它属于 `inline_expr` 的递归展开 —— 拆开后 A4 契约盯着不许再合。
  2. **漏掉 A 形态** ⇒ 归因里 `other` 一档吸走 43.7%，读数是假的。
  3. **对照口径不一致**（见第四节那张表的注）——重做后才敢比。
  4. **对拍把作者的 docstring 算进去** ⇒ 唯一成功案例被判 `elsewhere`。

  四次形状一致：**读数一旦极化（全有 / 全无），先怀疑量具**（第 24/25 条）。

═══ 九、契约 ═══

`tests/contract_alias_demote_test.py`（新，A–H 组）。其中三条不许退化：

  · **C 组方向不变量**：降级产物的自由变量里**不许再出现被测模块的 import 别名**
    ⇒ 谁把它改回"往外展"都会在这里被抓住（这就是本轮最要紧的不变量）。
  · **B 组两条自限，各带反证**：他模块不降级（否则凭空造出不存在的名字）、
    时间/随机拒收。
  · **F 组规则唯一性**：157/162 两个脚本都不许自带第二份规则实现。

═══ 十、残留（⛔ 全是削弱结论的方向）═══

  · **40 个里只成 1 个**，且这 1 个的形态是 `cmp` 翻转 —— 合成层的射程
    **没有因此变宽**，变宽的是「能拿到判据」这件事。
  · 自动抽出的判据是在**参照实现**上验过的（P2P/F2P 的标准定义，
    SWE-bench 同口径）⇒ 它不代表"在从没见过的 bug 上也成立"。
  · `full_pass` 是**必要非充分**（160 的 P3：另一种改法也能全绿）⇒ 本轮
    三个凑数解都是未全绿的，侥幸没冒充成功；held-out 闸**仍然没跑过**。
  · 样本仍是 boltons **单仓**；137 个候选之外的分布未知。
  · 归因里的 `other` 712 条**没再细分** ⇒ 里面可能还有第二大类可救形态。
  · `93185b2` 自动抽取注定 0 条：它的 F2P 依赖 `date.today()` ⇒ 被自限 2 拒收
    （这是**正确的拒收**，谁为了救它去放宽那一条，谁就是引入了随机判据）。

### 163. ⛔⛔ **瓶颈定位完成 —— 形态是唯一的硬门槛，密度不是；以及一张作废的表**（2026-10-28）

═══ 一、起点：162 收尾时的推断，本轮被摊漏斗推翻了一半 ═══

162 收尾写下的下一步是「细分 `other` 712 条，找第二大类可救形态」。先摊开了
162 自己的漏斗才发现**最大的那道门已经挪位置了**：

    40 → 抽不到可用判据 29 → 抽不到有鉴别力的 17 → **有判据有鉴别力但修不好 16**
    → 真正修好 1（当时以为）或 2（真读数）

按第 157 条（串联门要先开最大的那道）：该投的**不再是上下文门**。于是改问一个
从没问过的问题 —— **那批已经拿到判据的，形态分布是什么？**

═══ 二、⛔ 第一次交叉：拿到判据 ≠ 形态够得着 ═══

161 那次形态普查是在**全部** bug 上做的。它没回答「已经过了抽取这一关的那些
长什么样」—— 而这两个分布可以完全不同。

| 分组 | n | X（够不着） | L3（射程内） |
|---|---|---|---|
| **有鉴别力判据** | 11 | 9 (82%) | 2 (18%) |
| 无鉴别力判据 | 29 | 26 (90%) | 2 (7%) + L2 1 |

⇒ **两件事基本独立**：抽取做到再多，也换不来「合成层够得着」。

⛔ 更硬的一行：有判据却够不着的 9 个里，**`extend=E`（扩候选集即可达）是 0 个**，
全是 `N`（必须凭空造新代码）。⇒ 161 说的「扩候选集天花板 4.7%」，在**已过抽取
那一关**的子样本上是 **0**。这条路堵死了。

═══ 三、⛔⛔ 正式读数（`--reach --out`，可复现）═══

`scripts/probe_auto_unlock.py --reach --out /tmp/auto_unlock_r85.json` —— 一次
运行同时输出 k / f2p / 形态档 / 结果，四个数不再需要两次脚本才能拼起来。

    40 个真实 commit → no_criteria 9 → no_f2p 14 → 进入合成 17
                     → found 3（其中 2 个全绿且落在人类那一行）→ **成功 2**

═══ 四、⛔⛔ **核心结论：形态是唯一硬门槛** ═══

| reach | 总 | 有鉴别力判据 | **成功** |
|---|---|---|---|
| **L3** | 4 | 2 | **2/2 (100%)** |
| L2 | 1 | 1 | 0/1 |
| X | 35 | 14 | 0/14 |

⇒ 在 40 个样本上，**形态档完全决定了成败**（L3 ∧ f2p≥1 ⇒ 100%；其余 ⇒ 0%）。

═══ 五、⛔ 反过来看：**密度 k 在这个样本上没有区分力**（修正 160）═══

160 量出「只给 k=1 条判据 ⇒ 5/5 全错，k≥3 才收敛」。那是在**同一个 bug 上人为
只喂 k 条**。真实自动抽取给的不是这个分布：

    成功者：k=16, k=59
    失败者：k=6 …… k=72（其中 k=70 / 72 / 62 三个全都失败）
    f2p 条数同样无区分力：成功的最小 f2p=2；失败的 f2p=22、19、19

⇒ **k≥3 在真实域是必要但 trivial 的条件**（只要有鉴别力判据，自动抽取天然给到
k≥6）。⇒ 160 的结论成立范围要收窄：**它约束的是人工喂判据的情形，不是瓶颈**。

═══ 六、⛔⛔ **最大的限制：`reach` 是事后 oracle** ═══

`reach` 由 `analyze(broken, fixed)` 算出 —— **它需要人类已经修好的那份源码**。

⇒ 上面的 100%/0% **不是**一个可用的事前信号，不能说"预测形态就能挑出可修的 bug"。
它只是一个**瓶颈定位**：告诉我们该在哪里投入，以及投入的天花板是多少。

⛔ 谁要把这个表读成「我们已经能用形态筛选题目」，谁就把 oracle 当成了 predictor。

═══ 七、⛔ 反过来量大门：**这台装置的天花板到底是多少** ═══

    形态 L3 的占比：4/40 = 10%
    其中能自动抽到鉴别力判据的：2/40 = 5%  ⇐ **这才是当前装置的天花板**
    落到这一档之后的命中率：2/2 = 100%

⇒ 这是一台「**命中率 100%、覆盖率 5%**」的装置。要提高覆盖率，**唯一**路径是
扩大「合成层射程」（让更多的形态变得够得着）；而 X 那一群里 `extend=E` 是 0
⇒ 扩候选集（GenProg 那类搬子树）无效 ⇒ 必须要真正的**结构化代码生成**能力。

═══ 八、⛔ 成功数从 1 变成 2，得先验它不是假的 —— 三对照反证 ═══

`synthesize_patch` 内部要是泄漏了基线，它也能"修好"，那样"修好"与"判据"之间
就没有因果关系。三组对照（同一 buggy，只改判据）：

| | `c1c25da` | `766b554` |
|---|---|---|
| A 真（原样判据） | `exact_file` ✅ | `same_core_fix` ✅ |
| B 抽掉 F2P | **no_fix** ✅ | **no_fix** ✅ |
| C 篡改判据期望 | **no_fix** ✅ | **no_fix** ✅ |

⇒ 抽掉失败信号就搜不到、把期望改了就不再给原答案 ⇒ **答案确实是搜出来的**。

⛔ **C 组第一版是恒真的**：只变异了 `expect` 字段，而 `c1c25da` 那两条 F2P
**恰巧全是 `raises` 类**（期望抛 `ValueError`）⇒ 一个字节都没改到，对照形同虚设。
补了 `raises` 类的变异才有用。第 131 条的形状：**一种变异测不出「够用」**。

 **`c1c25da`（boltons Bits 长度检查 off-by-one）**：k=16、F2P=2，
`base_ok 14/16 → new_ok 16/16`，`full_pass=True`，**整份产出与人类修复逐字相同**。

═══ 九、162 第五节那张表作废 ═══

`scripts/probe_auto_unlock.py` 的新增 `--out` / `--reach` 参数不是顺手加的：
162 那张分布表读自**未提交的一次性 /tmp 脚本**，口径一变就再也无法自证。现在读数
都由仓库里那份脚本产出，契约覆盖。作废原因与替代读数见 162 第五节抬头。

═══ 十、契约 ═══

`tests/contract_alias_demote_test.py` 增两组：

  · **I 组**：把第八节的三对照**离线化**（玩具 bug，`x > 3` → `x >= 3`）。三条都是
    负向断言（必须**无解**/必须**换答案**）⇒ 谁把合成层改成恒返回某个东西，
    这三条会同时红。
  · **J 组**：钉住**沙箱返回结构**这个坑 —— `run_in_sandbox(...).results` 的元素
    只有 `{name, passed, evidence, why}`，**没有 `got`**；而 `run_all()` 是另造的壳、
    它**有** `got`（从 evidence 字符串 split 出来）。同一个概念两套键名，按错的
    那套读恒得到 None（第 59 条）。本轮踩过一次。

═══ 十一、残留（⛔ 全是削弱结论的方向）═══

  · **单仓库样本**（boltons），137 个候选之外的分布未知；**n=2**。
  · **held-out 闸仍然没跑过**（`no_gate` 口径，与 159 同）；`full_pass` 是必要
    非充分（160 的 P3）—— 本轮那 1 个 `elsewhere`（`1e61524`）就是没全绿的。
  · **`reach` 是事后 oracle**（第六节），别当 predictor 用。
  · `other` 712 条的细分 **已否决**：第二节证明投这块换不到 L3。
  · `93185b2` / `64e6430` 形态明明是 L3，却因为抽不到鉴别力判据（`64e6430` 的
    F2P 依赖多步副作用、`93185b2` 依赖 `date.today()` ⇒ 被自限 2 正确拒收）
    ⇒ **天花板的另一半损失在抽取，不在形态**。

### 164. ⛔⛔ **装载门：换仓库后连门都进不去 —— 开门了，但收益是 0**（2026-10-28）

═══ 一、起点：用户拍板「换第 2 个仓库验证 5%」═══

163 在 boltons 上量出「覆盖率 5%」。要判断这个数是普遍规律还是 boltons 特有，
必须先做第 133 条要求的那一步：**零命中先证查询能命中**。结果不是「覆盖率低」，
是**根本读不到**：

| 仓库 | 取到源码 | 沙箱**装得起** | 抽得到判据 |
|---|---|---|---|
| boltons（对照） | 30/30 | 29/30 (97%) | 27/30 (90%) |
| more-itertools（同类） | 25/25 | **2/25 (8%)** | **0/25** |
| attrs（异类） | 25/25 | **2/25 (8%)** | 2/25 |

Root cause 只有一处，**与能力无关**：

    more_itertools/more.py:46
    ImportError: attempted relative import with no known parent package

沙箱把被测模块当 `task.py` **单独 exec** ⇒ 没有父包 ⇒ 任何包内相对导入都炸。
boltons 恰好不用相对导入 —— 当初选它的理由正是「113 文件零依赖」（第 30 条）
⇒ **5% 是选择偏差的产物**：我们挑了一个装置恰好能读的仓库，然后在它上面量出 5%。

═══ 二、⛔⛔ 门被重新排序：装载门拦掉 92%，它站在最前面 ═══

之前排的门是 抽取 → 鉴别力 → 形态。现在前面还站着一道，而且它拦掉 **92%**：

> **装载**：被测模块能不能被沙箱装起来。

═══ 三、落地：整包装载 `run_in_sandbox(pkg=...)` ═══

`pkg = {"name": 包名, "module": 模块名, "modules": {相对名: 源码}}`。装载顺序：
同包依赖模块（拓扑序）→ 被测模块（**先注册到 `sys.modules` 再 exec**）→ `__init__`。

⛔⛔ **隔离边界不因它而削弱**（这是本轮最要紧的一条）：源码仍**全部**来自调用方
传入的 dict，runner 一行文件系统都不读、不联网；变的只是"这批不可信源码内部能
否互相 import"。越界读/写、deny-modules、audit 记账照常 —— **契约 C 组逐条盯**。

═══ 四、读数（`scripts/probe_package_load.py`，可复现）═══

| 仓库 | n | 装得起·前 | 装得起·后 | 抽得到判据 |
|---|---|---|---|---|
| boltons | 25 | 24/25 (96%) | **24/25 (96%)** ← 无回退 | 24/25 |
| more-itertools | 25 | 2/25 (8%) | **25/25 (100%)** | 0/25 |
| attrs | 25 | 2/25 (8%) | **25/25 (100%)** | 25/25 |

⛔ boltons 唯一的失败是 `fcntl` 被 deny-modules 拦（**正确的拒收**），前后同一条。

═══ 五、⛔⛔ **开门之后，端到端收益是 0** ═══

`probe_auto_unlock.py --repo ... --subdir src/attr/`（整包装载已贯通到合成层）：

    attrs 25 个真实 commit → no_criteria 12 → no_f2p 13 → 修好 **0**

漏斗（25 个合计）：

    断言 1715 → 剔掉 1093 条（64%，**期望值不可序列化**）→ 候选 877
              → 过三验 58 → **F2P 0**

⇒ **装得起来了，但拿不到一条有鉴别力的判据。** 到手的 58 条在缺陷版上全通过。

原因很具体：attrs 的断言绝大多数是**对象相等**（`assert attrs.fields(C) == (...)`），
而沙箱走 JSON ⇒ 期望值必须是字面量 ⇒ 这类判据**结构上进不了 V6**（162 第六节
那条限制，在 attrs 上从「7 条」变成了「64%」）。

═══ 六、⛔ 第三道门：断言的**写法风格** ═══

more-itertools 装载 100% 了，却抽到 **0 条**判据。量出来的原因：

| 仓库 | 裸 `assert` | `self.assertX` | unittest 占比 |
|---|---|---|---|
| boltons | 549 | 7 | 1% |
| **more-itertools** | 20 | **10013** | **100%** |
| attrs | 1638 | 0 | 0% |

⇒ 抽取层只认裸 `assert` 与 `pytest.raises`；`unittest.TestCase` 那套
（`self.assertEqual(a, b)`）一个都不认。这对 more-itertools 是 **100% 的墙**。

═══ 七、⛔ 于是门又重新排了一次（第 157 条：开完一道就重新排序）═══

    装载门（拦 92%）  ──已开──►  **判据表达力门**  ──► 鉴别力 ──► 形态

现在最大的一道是**判据表达力**：① 期望值必须可序列化；② 只认裸 assert。
⛔ 注意这道门**不扩张判据形态**就能推进第二条 —— `self.assertEqual(a, b)` 可以
直接映射成已有的 `expect` 形态（`assertTrue` → truthy）；而 `assertNotEqual` /
`assertIn` 这类**映射不成**（我们没有"不等于"判据）⇒ 属于真扩张，**需用户拍板**。

═══ 八、实踩的三个 bug（都在读数出来之前被自检/契约抓住）═══

  1. **无关模块连坐**：第一版把**整个包**塞进沙箱 ⇒ boltons 从 **100% 掉到 0%**。
     `ecoutils.py` 会 `import getpass → termios`，而 `termios` 在 deny-modules 里
     ⇒ 一个八竿子打不着的模块让整批装载失败。⇒ **按依赖闭包裁剪**
     （`extract.needed_modules`）。契约 E3/E4 用同一份源码做反证。
  2. **`from . import a, b` 形态整个漏掉**：`ImportFrom` 的 `module` 是 **None**，
     依赖藏在 `names` 里 ⇒ attrs 25 个里 23 个报
     `cannot import name '_config' from 'attr'`。补识别 + 父包属性绑定。
  3. **排序误判**：为修循环依赖引入的 `pend = set(stack)` 把**同层兄弟节点**也
     当成"已满足" ⇒ `setters` 被排到它依赖的 `_config`/`exceptions` **前面**
     （实测 attrs `validators.py` 得到 `[_compat, setters, _make, _config, ...]`）。
     ⇒ 循环检测必须按 **DFS 路径**（`onpath`）判，不能按"在不在栈里"。契约 E5。

═══ 九、契约：`tests/contract_package_load_test.py`（A–G）═══

  · **C 组隔离不变性**（最要紧）：传了 `pkg` 之后，越界读 / 越界写 / deny-modules
    （termios）/ 沙箱记账字段 / "未在 modules 里的同包模块不去磁盘找" —— 五条全在。
    谁为了让装载率好看去放宽任何一条，C 组会红。
  · **A 组向后兼容**：不传 `pkg` ⇒ 单文件路径一字不变（boltons 的两个成功案例
    回归读数与 163 完全一致：k=16/f2p=2→14→16、k=59/f2p=7→52→59）。
  · **E 组依赖裁剪**：含"不裁剪 ⇒ 连坐失败"的反证，与"兄弟节点不算已满足"的
    顺序不变量（第 3 个 bug 的回归闸）。

═══ 十、残留（⛔ 全是削弱结论的方向）═══

  · **开门的收益是 0**（第五节）。装载率 8%→100% 是实测，但它**没有**转化成
    任何一个被修好的 bug —— 这是本轮最该被记住的一句。
  · attrs 判据的 64% 因不可序列化被丢弃 ⇒ 这个比例是**结构性**的（沙箱走 JSON），
    不是抽取层能修的；要动就得动判据/沙箱的**传参方式** ⇒ 属扩张，**未做**。
  · more-itertools 的 unittest 门 **未动**（第七节），做了它才谈得上"开门有收益"。
  · boltons 的 5% 仍然是**单仓库**读数；现在多了两个仓库，但它们的 0% 成因不同
    （attrs=判据表达力，more-itertools=断言风格）⇒ **仍没有第二个仓库的覆盖率**。
  · `reach`（形态档）依旧是**事后 oracle**（163 第六节），别当 predictor 用。
  · 依赖裁剪用的是 **AST 静态依赖**：`importlib.import_module` 那种动态导入、
    条件导入（`if sys.version_info`）都看不见 ⇒ 装载失败会**如实**报，不静默。

### 165. ⛔⛔ **unittest 抽取层落地：判据 0 → 544；以及一个被当场抓住的「假 F2P」——那 69 条有鉴别力的判据全是量具造的**（2026-10-29）

═══ 一、起点：164 留下的一道 100% 的墙 ═══

| 仓库 | 裸 `assert` | `self.assertX` | 抽取层能读 | 端到端判据 |
|---|---|---|---|---|
| boltons | 549 | 7 | ✅ | 59 / 16 条 |
| **more-itertools** | 20 | **10013** | ❌ | **0 条** |
| attrs | 1638 | 0 | ✅ | 58 条（F2P 0） |

⇒ 抽取层只认裸 `assert` 与 `pytest.raises`，`unittest.TestCase` 那套不认。
more-itertools 是 **100% unittest** ⇒ 装得起来（164 已开到 100%），但一条判据
都拿不到。这是当时排序后**最大的一道门**：判据表达力。

═══ 二、落地：只做**同形映射**，一步都不扩张 ═══

判据层只有两种形状：`expect`（探针 == 一个可 JSON 的值）与 `raises`。
所以只收**写法不同、形状相同**的：

    assertEqual(a, b)      ≡ assert a == b      ⇒ expect  ✅
    assertTupleEqual(a,b)  ≡ assert a == b      ⇒ expect  ✅（但见第五节）
    assertRaises(E)        ≡ with raises(E)     ⇒ raises  ✅（with 式 + 直接调用式）

⛔⛔ **需要新比较语义的一律不收**（`_UNITTEST_SAME` 上方的长注释是裁决依据）：

    assertNotEqual ⇒ ≠     assertTrue/False ⇒ truthy    assertIn ⇒ ∈
    assertIs ⇒ 身份        assertAlmostEqual ⇒ 容差      assertRaisesRegex ⇒ 匹配

把它们塞进 `expect` 是**造假判据**：形状一样、语义不同。契约 D 组用**注入反证**
证明这条拦得住（放开 `assertNotEqual` 立刻产出 `first([1]) == 2`，而原意是 ≠ 2）。
⇒ 要不要扩张是**形态决策**，需用户拍板（第 126 条），本轮不做。

配套三件（都在 `aether/extract.py`）：

  1. **期望侧也要内联**：`assertEqual(a, expected)` 里 `expected` 是局部变量
     ⇒ 第一版 `literal_eval` 拿不到值 ⇒ **整条丢弃**。more-itertools 的 921 条
     assertEqual 里 **293 条**长这样。新增 `gold_value`（值）与 `gold`（原文）
     两个字段 —— ⛔ 只留原文的话调用方会静默拿到 0 条。
  2. **父包降级（试探性）**：测试用 `mi.first(...)`（包的公开 API），而沙箱装的是
     `more.py` **本体**（里面没有 `mi`）⇒ 628 条一条都跑不起来。现在把它降成
     `first(...)`。⛔ 它与"按被测模块降级"**不是一个可信度**：后者静态可证，
     前者只证明"这名字是从包上取的" ⇒ **只能靠三验兜底**（名字不存在 ⇒
     NameError ⇒ 剔除），并且**单独记账**（`n_pkg_demote=729`）。
  3. **记账不静默**：`n_unmapped` + `unmapped_kinds` 分布、`n_tuple_gold`、
     `n_gold_resolved`、`n_pkg_demote` —— 每一条被丢的都有名字和理由。

═══ 三、读数（`tests/contract_unittest_extract_test.py` I 组，可复现）═══

    more-itertools/tests/test_more.py（870 条断言）
      n_out = 544       （改前：0）
      n_unjsonable 242  （期望值不可序列化，结构性的 —— 162 第六节那条）
      n_tuple_gold  84  （第五节：全是假判据）
      n_gold_resolved 208（期望侧内联救回）
      n_pkg_demote  729（父包降级救回，待三验收割）
      n_unmapped    128（拒收：assertTrue 39 / assertFalse 35 / assertIn 9 /
                         assertRaisesRegex 8 / assertNotIn 8 / …）

boltons **不退化**（A 组回归）：`c1c25da` k=16→18 f2p=2 `exact_file`、
`766b554` k=59→65 f2p=7 `same_core_fix`，两个都仍 `full_pass=True`。

═══ 四、⛔⛔ 端到端：修好仍然 0/6，而且第一次的读数是**假的** ═══

`probe_auto_unlock.py --repo more-itertools --subdir more_itertools/ --limit 6`：

| | 修前（第一版） | 修后（拦掉假判据） |
|---|---|---|
| 可用判据 | 383–393 | **250–255** |
| **F2P** | **68–70** | **0** |
| 修好 | 0/6 | **0/6** |

═══ 五、⛔⛔ **那 69 条"有鉴别力的判据"是量具自己造的** ═══

第一版跑出 F2P≈69 时，最自然的解读是"判据够密了、卡在合成层"。**错了**：

    minmax(2, 3, 1) || got=(1, 3) expect=[1, 3]

沙箱用 **JSON** 传 `expect` ⇒ **tuple 被降级成 list**，而 `got` 是真 tuple ⇒
`got == expect` **恒为 False** ⇒ 这类判据在**任何**版本上都失败 ⇒ 全被算成 F2P。

⛔⛔ 为什么三验没拦住（这是最该记住的一条）：

    三验比对的是  got 的 literal_eval  vs  gold        （两边都是 tuple ⇒ 相等 ✅）
    判据执行比的是 JSON 往返后的 expect vs got         （list vs tuple ⇒ False ❌）

**同一件事有两套比较口径** ⇒ 三验放行了它自己执行时会失败的东西。
修法是**两处都动**：抽取层 `_has_tuple` 显式丢弃并记账（`n_tuple_gold`），
`probe_auto_unlock` 的三验第 1 步**补上 `passed`**（`n_unpassed_on_fixed`）。
契约 J 组两头都盯（J5 是源码级检查：脚本里必须有 `a.get("passed")`）。

⇒ 如果只修一处，另一处会让它**以另一种形状回来**。

═══ 六、⛔ F2P=0 是**真的**，不是第二个量具 bug（n=1 证物）═══

按第 25 条，一个新出现的 0 必须先自证。取 `67fcf64`（"honour a falsey validator
in bucket"），人类新增的测试**恰好三条**，一条都进不来：

```python
class AllowedKeys(set):            # ← 测试函数**内部**定义的辅助类
    def __call__(self, key): return key in self
allowed = AllowedKeys()
self.assertFalse(allowed)                                  # ① truthy 形态 ⇒ 拒收
D = mi.bucket(iter([10, 20, 11, 21]), key=lambda x: x, validator=allowed)
self.assertEqual(list(D[10]), [])                          # ② 辅助类在沙箱里不存在 ⇒ 上下文门
self.assertNotIn(10, D)                                    # ③ 需要 ∈ 判据 ⇒ 拒收
self.assertEqual(set(D), set())                            # ④ set 不可序列化 ⇒ 丢
```

人类修的是 `validator or (...)` ⇒ `validator is None`。四条断言分别卡在
**truthy 形态 / 上下文（辅助类）/ ∈ 形态 / 不可序列化** —— 与 163 的三道门
完全同形，只是这次是**判据那一侧**的门。

⛔ n=1，且是手工归因。**下一步**要做成可复现的普查（按 commit 归因"PR 新增断言
各被哪道门拦掉"），现在不能说"more-itertools 的 F2P 恒为 0"。

═══ 七、契约：`tests/contract_unittest_extract_test.py`（A–J）═══

  · **C/D 组（最要紧）**：非同形断言不产出，且 D 组注入反证证明"0 条"是**拦的**
    不是没扫到。⛔ 第一版用 `assertTrue` 做反证是**恒假**的（它是单参断言，放进
    表也产不出）⇒ 改用双参的 `assertNotEqual`，顺带演示"放开就造出语义相反的判据"。
  · **F 组**：父包降级默认不开、多段属性（`mi.recipes.f`）不许降。
  · **J 组**：tuple 期望不产出 + 反证（list 期望**不**被误拦）。

═══ 八、实踩的四个 bug（都在读数之前被契约/自检抓住）═══

  1. **父包降级的兜底写法全漏**：第一版写成"strict 失败才试 pkg"，而
     `resolve_probe` 只要**动过**就返回非 None（内联一个变量也算）⇒
     `mi.last(iterable)` 早就在 strict 里"成功"了 ⇒ pkg 分支永不进入
     ⇒ 628 条只救回 159 条，剩下的全带着 `mi.` 进沙箱（那里没有 `mi`）。
     ⇒ 改成**两条都跑**，差额即为 `n_pkg_demote`。
  2. **属性链中段被误降**：`mi.recipes.f` 的内层 `mi.recipes` 会被自底向上的
     `generic_visit` 单独判一次（tail 恰好单段）⇒ 整条链变成 `recipes.f(1)`
     —— 一个被测模块里根本不存在的名字。⇒ `_Demote` 引入 `_in_chain`。
  3. **假 F2P**（第五节）：两套比较口径。
  4. **契约 A3 随第五节变了口径**：`assertTupleEqual` 形状同形但期望**必然是
     tuple** ⇒ 结构性不可达。⛔ 不放进映射表又会留下"表里能抽、实际抽不到"的
     假象 ⇒ 保留在表内，归因记在 `n_tuple_gold`。

═══ 九、残留（⛔ 全是削弱结论的方向）═══

  · **端到端修好仍是 0/6**。判据 0→544 是实测，但它**没有**换来任何一个修好的 bug
    —— 与 164「开门的收益是 0」是同一句，只是这次门开在判据侧。
  · F2P=0 的归因目前是 **n=1 手工**（第六节），未做普查。
  · 163 那张表里的 boltons 判据条数**已变**（16→18、59→65，因期望侧内联）；
    结论（修好 2/2）未变，但**数字不能与旧表混用**。
  · `truthy` / `∈` / `≠` 三种形态仍未做（第二节），more-itertools 有 128 条
    （单文件）被这道形态门挡在外面 ⇒ 这是**扩张**，需用户拍板。
  · attrs 的 64% 不可序列化、本次的 242 条，同为**结构性**限制（沙箱走 JSON），
    要动就得改判据传参方式 ⇒ 属扩张，未做。
  · `reach` 依旧是事后 oracle；held-out 闸仍未跑过（`no_gate` 口径）。

### 166. ⛔⛔ **门归因普查：more-itertools 的 F2P=0 是真的（10 commit / 43 断言）；顺带实测「解开 form 门最大的一格，收益是 0」**（2026-10-29）

═══ 一、起点：165 的两个 0 只能靠手工看一个 commit 解释 ═══

165 结束时写下的东西是**不可复现**的：为了证明 more-itertools 的 `F2P=0`
不是量具瞎了，手工打开 `67fcf64` 看了它新增的四条断言，逐条归因。**n=1，
且是人工的** ⇒ 165 自己白纸黑字写着「现在不能说 more-itertools 的 F2P 恒为 0」。

本轮把它做成普查：`scripts/probe_gate_attribution.py`。

═══ 二、口径：只统计 **PR 自己新增的断言** ═══

⛔ 对整个测试文件做门分布**毫无意义** —— 那测的是"这个仓库的测试长什么样"，
不是"修这个 bug 需要什么判据"。

    新增 = fixed 版测试文件里有、父提交里没有的 `(函数名, 语句)` **多重集差**

⛔ 两个必须：按 `(fn, stmt)` 而不是只按 `stmt`（重名率极高，只按语句会把
存量当增量）；用**多重集**不是集合（同一函数里写两条一样的断言是合法的）。

═══ 三、门：每条断言**恰好一格**（守恒）═══

    ── 抽取层（纯 AST，`aether/extract.py` 的 `attribute_statements`）──
    form            判据形态不支持    unserializable  期望值不可 JSON
    tuple           期望是 tuple      unstable        时间/随机依赖
    ── 沙箱层（真跑，**复用** `probe_auto_unlock.auto_extract` 的三验）──
    ctx             参照实现上就跑不过/跑不稳/与写死期望不符
    P2P             两版都过 ⇒ **无鉴别力**      F2P  参照过、缺陷挂 ⇒ **真有鉴别力**

⛔⛔ **三验不许自带第二份**（165 第五节）：`auto_extract(detail=...)` 现在会
吐出**逐条**裁决（`ok / no_result / unstable / unpassed_on_fixed /
gold_mismatch`），归因脚本只负责把它**对回**测试源码，不重新判一次。
契约 E 组盯着恒等式 `#{gate==criterion} == len(extract_criteria())`，
且**集合也要相同**（只比条数会漏掉"规则漂移但条数巧合"）。

═══ 四、⛔⛔ 读数：三个仓库，同一把尺 ═══

| 仓库 | commit | 新增断言 | form | unserial | tuple | unstable | ctx | P2P | **F2P** | 有 F2P 的 commit |
|---|---|---|---|---|---|---|---|---|---|---|
| **boltons** | 10 | 53 | 7 (13%) | 7 (13%) | 0 | 0 | 7 (13%) | 10 (19%) | **22 (41.5%)** | **6/10** |
| **more-itertools** | 10 | 43 | 10 (23%) | 11 (26%) | 0 | 0 | **16 (37%)** | 6 (14%) | **0** | **0/10** |
| **attrs** | 10 | 50 | **26 (52%)** | 21 (42%) | 0 | 0 | 3 (6%) | 0 | **0** | **0/10** |

（`--limit 10`，`n_skip=0`。落盘：`/tmp/gate_{boltons,mi,attrs}.json`）

═══ 五、⛔⛔ 结论一：那两个 0 是**真的**，不是量具瞎了 ═══

这是本轮唯一能回答 165 开放问题的证据，而且**必须靠对照才成立**：

    **同一把尺、同一个脚本、同一套口径，boltons 读出了 22/53 的 F2P、6/10
    个 commit 有鉴别力** ⇒ 尺子能读出 F2P ⇒ more-itertools / attrs 的 0
    不是"尺子恒 0"。

反过来看 more-itertools 也不是"沙箱根本没跑起来"：**6 条进了沙箱、两版都过
（P2P）** ⇒ 判据真的被执行了，只是那个改动不在这些断言覆盖的行为上。
attrs 则是另一回事：50 条里 **47 条倒在前两道结构性门**（form 26 + unserial
21），只有 3 条进过沙箱 ⇒ 它的 0 比 more-itertools 更"脆"。

═══ 六、⛔⛔ 结论二：**解开 form 门最大的一格，收益实测是 0** ═══

普查第一次跑出来时，form 门最大的一格不是 165 猜的 truthy/∈，而是
**`assertRaises` 10 条（占 form 的一半、总断言的 23%）**：

    self.assertRaises(FalsyError, lambda: mi.one(count(), too_long=too_long))

而它**是同形写法**（≡ `with raises(E): X`，不引入任何新比较语义）⇒ 165 的
实现只认 `Name/Attribute` 作 callee，**这是漏，不是扩张** ⇒ 补上（只收
**无参** lambda；带参的 lambda 参数无从求值，那才是扩张，不收）。

补完重跑，把这 10 条从 form 门里放出来：

| | form | ctx | P2P | **F2P** |
|---|---|---|---|---|
| 补之前 | 20 (46.5%) | 6 (14%) | 6 | **0** |
| 补之后 | **10 (23.3%)** | **16 (37.2%)** | 6 | **0** |

⇒ **10 条一条没变成 F2P，全部落在 ctx**（13 条 `unpassed_on_fixed`：在参照
实现上就抛不出那个异常 —— 探针里的 `too_long` 是测试函数内的对象，字面内联
不了 ⇒ 这正是 157 那道**上下文门**）。

⛔ 这条要记牢：**串联门不是"开最大那道就有收益"**。163 说"形态是唯一硬门槛"
是在 boltons 上量的；换到 more-itertools，形态门开了，上下文门立刻接住。

═══ 七、回答 r85 留下的问题：**5% 确实是 boltons 特有的，而且三个仓库的瓶颈各不相同** ═══

  · **boltons**：三道门各占 13% 左右，**41.5% 的新增断言真有鉴别力** ⇒ 它
    的瓶颈不在判据侧，在下游（合成层形态门，163 已量）。
  · **more-itertools**：**上下文门最大（37%）**，其次不可序列化（26%）、
    形态（23%）⇒ 三道各拦一块，**没有任何一道是"开它就能通"**。
  · **attrs**：**形态门 52% + 不可序列化 42% = 94%**，且 form 里 24 条是
    **裸 assert 的非 `==` 形态**（`assert x != y` / `assert not ...` /
    `assert x in y`）—— 与 more-itertools 的 truthy/∈ 不是同一个来源。

⛔ 所以"换个仓库能不能复现 5%"这个问题，答案不是"能不能"，而是
**"每个仓库的测试风格决定了它倒在哪道门上"** —— 覆盖率数字跨仓库不可比，
除非同时报门分布。

═══ 八、⛔ 口径修订（165 的数字**不能**与本轮混用）═══

  1. `n_out`：more-itertools/test_more.py **544 → 582**（lambda 补漏 +38）。
  2. `n_unmapped`：**165 → 127**。两个原因：① lambda 那批被收了；
     ② 修掉一个**双计数** —— `with self.assertRaises(E):` 的 context_expr
     本身也是个 Call，会被扫描器**再记一次**（单参 ⇒ 判为"形态不支持"）
     ⇒ 一条 with 变成两条记录，其中一条是凭空造的。
  3. 旧 `unmapped_unittest_calls` 把 `assertRaises` **一律**算"支持"（不管
     能不能映射）⇒ 低估了拒收。现在它是 `_iter_all_probes` 的投影，只算
     **真的没映射上**的那些。
  4. boltons 两个成功案例在**新增口径**下重测：`c1c25da` 3 条新增断言
     F2P=2、`766b554` 12 条 F2P=7 ⇒ 与 163 的 `f2p=2 / f2p=7` **完全吻合**
     （说明那两题上"全量判据"与"PR 新增"口径一致），且零 loss。

═══ 九、重构：判据形态只定义**一次** ═══

165 的假 F2P 是"两套口径"的产物。为免重演，本轮把三个 `scoped_*` 与
`unmapped_unittest_calls` 全部改成 `_iter_all_probes` 的**投影**：

    _iter_all_probes()  ← 唯一枚举（含被拒收的，带 stmt / attr / family）
      ├─ scoped_assertions        （bare 家族的同形部分）
      ├─ scoped_raise_probes      （pytest 家族）
      ├─ scoped_unittest_probes   （unittest 家族）
      └─ unmapped_unittest_calls  （unittest 家族里 mapped=False 的）

⛔ 改前先存了基线（五个真实测试文件的 a/b/c/u/out 全部逐条对拍），改后
**一字不变**。产出顺序用**稳定排序**保持与旧的三段拼接一致（否则只是换了
顺序，就会让"条数没变"掩盖"索引变了" ⇒ `auto{j}` 跟着变 ⇒ 跨轮不可比）。

═══ 十、契约 ═══

  · `tests/contract_gate_attribution_test.py`（新，A–H）：A 守恒（归因条数
    == 探针条数）；B **五格都有正例**（量具有区分力，不是"全落一格"）；
    **C 每一格的 0 都能反证**（放开 `assertNotEqual` ⇒ form 减少且确实产出
    ——⛔ 用单参的 `assertTrue` 做反证是**恒假**的，165 已踩过）；D 三个扫描器
    读数**写死**对拍；E 同源恒等式；F 沙箱侧的格不许在抽取层伪造；
    G 真实仓库读数；H 多重集差口径。
  · `tests/contract_unittest_extract_test.py` B5–B7：lambda 同形写法收、
    **带参 lambda 不收**。B5 第一版写错了期望（忘了父包降级会把
    `mi.first([])` 降成 `first([])`）⇒ 先红后绿的价值。

═══ 十一、残留（⛔ 全是削弱结论的方向）═══

  · 每仓库只跑 **10 个 commit**（43/53/50 条断言）。够证明"不是 n=1"，不够
    说"more-itertools 的 F2P 恒为 0" —— 要那个结论得跑全量（40+）。
  · **F2P ≠ 能修好**：boltons 有 22 条 F2P、6 个 commit，但 163 实测只修好
    2 个 ⇒ 判据有鉴别力之后还有**合成层形态门**。本轮没有重跑合成层。
  · `tuple` / `unstable` 两格在三仓库都是 0 ⇒ 165 记的那两条规则在这一批
    样本上**没被触发**，不能说"已验证有效"。
  · attrs 的 form 门 24 条裸 assert 非 `==`、more-itertools 的 truthy/∈/≠
    ⇒ 解它们需要**新的比较语义**（≠ / truthy / ∈），属扩张，未做。
  · 不可序列化（26% / 42%）是**结构性**的（沙箱走 JSON），要动就得改判据
    传参方式 ⇒ 属扩张，未做。
  · `ctx` 里 13 条 `unpassed_on_fixed` 是**上下文门**（157 那道），本轮只是
    归因，没做任何解锁。
  · 仍未跑 held-out 闸（`no_gate` 口径）；`reach` 依旧是事后 oracle。

### 167. ⛔⛔ **整条链条的门分布：头号门是形态（35/40 修好 0），不是判据——这解释了连续三轮「开门收益 0」；并更正 166 一个错误归因（「不可序列化」那格真不可 JSON 的是 0 条）**（2026-10-29）

═══ 一、起点：三轮开门收益都是 0，该怀疑的不是某一道门 ═══

| 轮次 | 开的那道门 | 门开到什么程度 | 端到端修好 |
|---|---|---|---|
| 164 | 装载（整包装载） | 8% → **100%** | **0** |
| 165 | 判据（unittest 抽取） | 0 → **544** 条 | **0** |
| 166 | 形态（form 最大格 `assertRaises`） | 拦 20 → 10 条 | **0** |

三轮都开在**判据侧**。166 结尾还留着一个没量的地方：

    boltons：40 commit → 6/10 个有 F2P → **只修好 2 个**

那 4 个失败在哪，**从没归因过**。⇒ 本轮不接着开第四道门，先把整条链条
（判据侧 + 合成层）量成一张表，找出真正的头号门。

═══ 二、合成层停靠点：六格（`SynthResult.gate`）═══

    S0_blew       缺陷版自己在沙箱里就跑挂 / 候选一条都没跑成
    S1_no_focus   定位器没定位到任何顶层 def/class
    S2_no_cands   定位到了，但该处没有任何可枚举的变异
    S3_no_gain    候选都跑了，没有一个严格优于基线
    S4_partial    找到了但没全绿 ⇒ **凑数解**（161 的 `64e6430`）
    S5_full       找到了且全绿（⛔ 只是**必要**条件）

⛔⛔ **顺序就是诊断顺序，不许重排**：基线跑挂时 `focus` **必然**是空的
⇒ 先判 focus 会把「量具炸了」记成「定位不到」（第 25 条）。契约 B 组用
一个**字段几乎相同、只差 `base_ok`** 的对照钉住它。

⛔ `S0` 收两种同形情形（基线炸 / 候选全炸）：它们不是同一处代码，但
**诊断动作相同**（都是"尺子没量"，得先修量具而不是"世界没有解"）。分开
记会让「修不好」看起来像「搜不到」—— 那正是 `S3` 的含义。

═══ 三、⛔⛔ 读数：整条链条（boltons 全量 40 commit，恰好一格）═══

| 门 | commit 数 | 占比 |
|---|---|---|
| 判据：无鉴别力（`no_f2p`） | 20 | **50%** |
| 判据：抽不到（`no_criteria`） | 9 | 22% |
| 合成：S3_no_gain | 6 | 15% |
| **合成：S5_full（修好）** | **2** | **5%** |
| 合成：S1_no_focus / S2_no_cands / S4_partial | 1 / 1 / 1 | 各 2% |

═══ 四、⛔⛔ 真正的头号门：形态（`reach`），而且它是**硬门** ═══

把事后形态档（166 的尺子：L3=合成层候选集够得到，X=需要 INSERT/DELETE）
铺到**全链条**，而不是只看进合成层的那 11 个：

| reach | commit 数 | **修好** | 明细 |
|---|---|---|---|
| **L3** | 4 | **2** | `c1c25da`、`766b554` 修好；`93185b2`、`64e6430` 卡 `no_f2p` |
| L2 | 1 | 0 | `f5f5cd8` 卡 `no_f2p` |
| **X** | **35** | **0** | 9 `no_criteria` + 17 `no_f2p` + 9 进合成层**全败** |

⇒ 三条结论，每一条都改变下一步：

  1. **形态不可达的 35 个（87.5%），判据侧再顺也是 0**。合成层只做
     「翻转已有节点」，`reach=X` 要 INSERT/DELETE ⇒ **结构上够不到**。
  2. **形态可达的命中率极高**：L3 里进到合成层的 2/2 全修好；把卡判据的
     算进去是 2/4。⇒ 合成层在它的射程内**没有病**。
  3. **判据侧的全部可挖空间 = 3/40**（L3 卡判据的 2 个 + L2 的 1 个）。
     就算判据完美，上限也只是 5% → **10%**。

⛔ 这就是为什么 164/165/166 三轮收益都是 0 —— **不是运气差，是结构性
必然**：那三轮开的门都在「形态不可达的那 35 个」的上游。

⛔ `reach` 是**事后 oracle**（要看 fixed 源码才知道）⇒ 本节是**归因**，
不是预测能力。部署时我们不知道哪个 commit 是 L3。

═══ 五、⛔⛔ 更正 166：那格「不可序列化」里，**真不可 JSON 的是 0 条** ═══

166 记了 attrs 42%、more-itertools 26% 是「不可序列化」，并断言：

    「结构性限制（沙箱走 JSON），要动就得改判据传参方式 ⇒ 属扩张」

**这句是错的**。拆开看那 39 条：

| 仓库 | 该格总数 | (a) 期望真不可 JSON | (b) 期望侧**根本没解出值** |
|---|---|---|---|
| boltons | 7 | **0** | 7 |
| more-itertools | 11 | **0** | 11 |
| attrs | 21 | **0** | 21 |

⇒ **全部是 (b)**。166 把两者记成同一个数 `n_unjsonable`，后果是把
「能修的」记成「不可修」，从而在结论里**永久放弃**了它们。

拆开后还暴露第三种成因：**探针与期望写反了** —— `assert 1 == C().value`
把常量写在左边是合法等价写法，但抽取层按「左探针、右期望」的约定 ⇒
抽成 `call=1`（**恒真**）、`gold=C().value`（解不出）⇒ 这条断言彻底失效。
attrs 一个文件里就有 **49 条**长这样。

修法（都**不扩张**判据形态）：
  · `n_unjsonable` 拆成 `n_gold_unresolved` / `n_gold_unjsonable`
  · 只在「期望侧真的解不出值、而探针侧是常量」时**交换**，记账
    `n_gold_swapped`（两边都能解 ⇒ 不动，否则破坏跨轮可比性）

**重测三仓库**（10 commit / 新增断言口径）：

| 仓库 | | form | unser | tuple | ctx | P2P | **F2P** |
|---|---|---|---|---|---|---|---|
| boltons | 166→167 | 7→7 | 7→7 | 0→0 | 7→7 | 10→10 | **22→22** |
| more-itertools | 166→167 | 10→10 | 11→10 | 0→0 | 16→**17** | 6→6 | **0→0** |
| attrs | 166→167 | 26→26 | 21→**11** | 0→**3** | 3→**10** | 0→0 | **0→0** |

⇒ 10 条从「结构性不可序列化」挪回了「上下文门」（可修的那一类）。
⛔ 但 **F2P 仍然是 0** —— 又一次「修对了量具、收益仍是 0」。
boltons 全量端到端重跑：门分布与交换前**一字不变**（仍是修好 2/40）。

═══ 六、⛔ r83 那个「人工转写后能修」究竟靠的是什么 ═══

`93185b2`（boltons #302）人类修的是 `start < stop` → `start <= stop`
（纯 cmp 翻转，L3）。它 PR 新增的三条断言是：

    assert next(date_range_inclusive) == today
    with pytest.raises(StopIteration): next(date_range)
    with pytest.raises(StopIteration): next(date_range_inclusive)

三条**全含 `date.today()`** ⇒ 被自限 2（不可复现）拒收；⛔ 就算解开，
期望值还是 `date` 对象 ⇒ 进下一道「不可序列化」。

⇒ **人工转写时用的是另一套判据**（固定日期），不是把已有断言物化。
⇒ 所谓「n=1→3」里这一例，价值不在"物化率"，而在**人替机器造了新判据**
（把 `date.today()` 换成 `date(2020,1,1)`）。那属于**判据生成**，不是
判据抽取 ⇒ 是比"提高物化率"大得多的扩张。

⛔ 这条反过来削弱了 161/163 里「人工转写后能修」的分量：它证明的是
「判据到位后合成层能修」，**不是**「自动端到端能修」。

═══ 七、契约 ═══

  · `tests/contract_synth_gate_test.py`（新，A–F）：六格各自可达；
    **顺序不许重排**（B 组用"只差 base_ok 的对照"钉住）；`n_ran==0`
    不许落 S3（C 组）；S5 只是必要条件（D 组，与 161 契约 P3 同款）；
    格名写死对拍（E 组）；真实落盘读数（F 组，缺失则跳过并披露）。
  · `tests/contract_unittest_extract_test.py` **K/L 组**：两格不许合并、
    `n_unjsonable` 已不存在；写反要换回来且**两边都能解时不换**。
  · ⛔ 两组都做了**注入反证**：故意把判定顺序改错 / 去掉交换 / 合并回
    一格 ⇒ 契约分别红 5 项、6 项，还原后全绿。**没这一步，契约是恒真的。**

═══ 八、残留（⛔ 全是削弱结论的方向）═══

  · `reach` 是**事后 oracle**，不能当 predictor ⇒ 第四节是归因不是能力。
  · 每仓库 10 个 commit 的门分布（43/53/50 条）；只有 boltons 跑了全量 40。
  · **合成层只跑了 boltons**。more-itertools / attrs 的 F2P 是 0 ⇒ 它们
    的合成层停靠点**根本没被量过**（本表的六格只在 boltons 上有读数）。
  · 交换救回的 10 条落到 ctx 后**没有**再往下游追（是不是能解锁未知）。
  · `S4_partial` 只有 1 例、`S1`/`S2` 各 1 例 ⇒ 这三格的结论是 n=1。
  · 仍未跑 held-out 闸（`no_gate` 口径）；`S5_full` 只是必要条件。
  · 三个待拍板的扩张项一个没动：`truthy`/`∈`/`≠` 形态、沙箱传参方式、
    **真结构化代码生成**（攻形态门唯一有效的路，r83 已量扩候选集天花板
    仅 4.7% ⇒ 不是扩候选集能解决的）。

═══ 九、下一步（以此为准）═══

判据侧**已经到顶**：可挖空间 3/40，且第三/第四节都证明收益上界有限。
继续在判据侧开门是明确的浪费。三条路，成本递增：

  1. **收口**：把 more-itertools / attrs 也跑全量 40，把「F2P 恒为 0」
     从 n=10 收口到 n=40（当前这两个仓库的合成层读数**完全没有**）。
  2. **量化上界**：对 L3 那 4 个 commit 做「判据侧完美」的上界实验
     （人工给足判据，看是否 4/4 全修好）⇒ 能钉死 10% 这个天花板。
  3. **换架构**（真代码生成）：唯一能越过形态门的路，但属大扩张，
     且 r83 已证明「扩候选集」无效 ⇒ 必须是**生成**而非**枚举**。

### 168. ⛔⛔ **CI 与本地不一致的取证：抓到一个真红，并修正一条被我自己信了很久的错误规则**（2026-10-29）

═══ 一、起因 ═══

搁置项「推 `.github/workflows/verify.yml` 需带 workflow scope 的 PAT」拿到了 token，
`ci-annotation` 分支 cherry-pick 到 main 之上推上去（`1cdfa65`）。顺手查 CI 历史，
发现**最近三次运行全是 failure**，而本地 `aether check` 是 101 份契约全绿。

按第 24 条（某维度恒 0 先怀疑量具）与第 25 条（一个异常两种含义），
「本地绿 / CI 红」这个差本身就是读数 —— 之前它被当背景噪音放过了三次。

═══ 二、取证 ═══

| 读数 | 结果 |
|---|---|
| CI 矩阵 | 3.9 / 3.12 / 3.13 三档 |
| 哪档红 | **只有 3.9 红**，3.12 / 3.13 全绿 |
| 红了几次 | 连续 3 次（`ba94841` / `cd9e90c` / `5ad4553`），无人处理 |
| 红项 | 唯一一条：`contract_pycompat_test.py` **A1b 无法解析的文件数=0** |
| 未解析文件 | `scripts/probe_synth_layer.py:193` `EOL while scanning string literal` |
| 全仓普查 | 220 个 `.py`，**只有这 1 个**在 3.9 下解析不了 |

最小复现（3.9 / 3.13 对拍）：

    print(f"a {x
     if x else 0}")        # 3.9: SyntaxError      3.13: OK

⇒ 根因是 **f-string 跨物理行**。这是 PEP 701（3.12）才放开的写法，
3.9 的 tokenizer 直接断在行尾。**与 V6 的能力无关，是脚本自身的语法。**

═══ 三、⛔⛔ 修正一条我自己信了很久的错误规则 ═══

长期规则里写着「**系统 3.9 会假失败**」。这句话被我用来给每次 3.9 的红背书，
于是连续三次 CI 红被自动归类成噪音。本次证明：**A1b 那条是真红。**

正确表述（两句话不许合并成一句）：

  · `aether check` **全套**在本机系统 3.9 上跑，确实会假失败（依赖 / pyc 之类）；
  · **pycompat 契约这一份**用 3.9 单独跑是有效的，抓的是真违规。

⇒ **不许拿前者的「假」去给后者的「红」背书。** 这两件事共用一个版本号而已。

═══ 四、⛔⛔ 新增规则：跨版本语法违规只能由「真·最低版本解释器」检出 ═══

静态检查很容易让人以为它跨版本通用。实测：

    ast.parse(src, feature_version=(3, 9))     # 用 3.13 跑 ⇒ 抓不到 f-string 跨行

`feature_version` 只管「这个版本有没有这个语法特性」，管不了 **tokenizer 层**
的差异，也不看注解的运行时求值。⇒ 这类违规**只能**靠真 3.9 解释器。

推论（这条比修复本身重要）：

    **CI 矩阵里的 3.9 job 是这条判据本身的一部分，不是多余的档位。**
    删掉它 ⇒ pycompat 的 A 组在剩下的档位上恒绿 ⇒ 判据恒真 ⇒ 契约白写。

═══ 五、落地 ═══

- 修 `scripts/probe_synth_layer.py`：把跨行的条件表达式先落到变量 `found`
  再 print（拼接后输出逐字等价），并把「别跨行」的原因写进注释。
- 验收：`/usr/bin/python3 tests/contract_pycompat_test.py` ⇒ **10/10 全过**
  （A1b 由红转绿）。
- `c24066f` 已推送 origin/main；CI 三档 **check (3.9) / (3.12) / (3.13) 全 success**
  ⇒ 这是三档矩阵**第一次全绿**。

═══ 六、⛔ 待办（安全）═══

PAT 明文出现在了对话里 ⇒ 应去 GitHub Settings 撤销 / 轮换该 token。

### 169. ⛔⛔ **取证基线被外部破坏：本地红了 2 项，但红的不是代码**（2026-10-29）

═══ 一、症状 ═══

推完 168 之后跑本地全量 `aether check` ⇒ **RC=1**，红 2 项，
都出在 `contract_alias_demote_test.py` 的 H 组（真实仓库读数）：

    FAIL H1 ⛔ 真实测试里能自动抽出 ≥12 条判据          0 条
    FAIL H3 ⛔ 其中真有鉴别力（F2P）≥1                  F2P=0

而同一份提交在 CI 上三档**全绿**。

═══ 二、先排除自己 ═══

  · 本轮只改了 `probe_synth_layer.py` 的一处 print 与 README，没碰 `extract.py`；
  · grep 全仓 `rmtree|rm -rf|unlink` ⇒ **没有任何 V6 代码会删 `/tmp/realrepo`**
    （现有的 rmtree 全部指向各自的临时目录）。

═══ 三、根因 ═══

| 读数 | 结果 |
|---|---|
| 三个仓库的 git 可用性 | **只有 boltons 坏**；more-itertools / attrs 完好 |
| `.git` 里剩什么 | `hooks info logs objects refs` |
| 缺什么 | **`HEAD`、`config`、`index`、`packed-refs`、`description`** |
| objects | `objects/pack/pack-a96e18….pack` **完好**（2.1M，1743 个 commit） |
| `refs/heads` | **空**（本地分支引用没了） |
| 工作区 | 缺若干点文件（`.github/…`、`.gitignore`、`.omp/…`） |

⇒ 不是清理工具：那会删整个目录，不会精准地只留骨架。
⇒ **来源仍未定位**，高度疑似 §1 记的那位并发编辑者。

═══ 四、恢复：不重新 clone ═══

⛔ 为什么不用 `git clone` 重来：探针按 **commit sha** 取源码，objects 在 ⇒ 读数本可复现；
   但 `select_commits()` 是 `git log --format=%H` **从 HEAD 往下遍历取前 40 个**，
   重新 clone 会让 HEAD 前移 ⇒ 那 40 个 commit 变了 ⇒ **跨轮不可比**。

  1. `cp -R` 备份到 `/tmp/boltons_broken_backup`（先备份再动）。
  2. 在副本上写回最小 `HEAD`（`ref: refs/heads/master`）与 `config`。
  3. `git cat-file --batch-all-objects --batch-check` 枚举 1743 个 commit，
     按 committer 时间戳取顶端 ⇒ `4e5faa3`（2026-10-22，与原快照一致）。
  4. `git branch -f master 4e5faa3` + `git read-tree HEAD` 重建 index。
  5. 验证：`git log -1` = 4e5faa3；`git show 766b554:tests/test_strutils.py` 可读；
     原先报红的那份契约 **H1/H2/H3 全 PASS**。

═══ 五、残留 ═══

  · `refs/heads` 只剩重建出来的 master（原快照是否还有别的本地分支无从得知）。
  · 工作区仍缺点文件 ⇒ 破坏**不只**动了 `.git`。探针 / 契约只读 objects，不受影响，
    但**任何依赖工作区的工具都要重新核**。
  · `/tmp` 上的东西不在版本控制里 ⇒ 同样的事还会再发生（见下条规则）。

═══ 六、⛔⛔ 新规则 ═══

**取证基线不在版本控制里 ⇒ 会被静默破坏，而且红的不是代码。**

症状是固定的一对：

    CI 绿（基线上游根本不存在 ⇒ H 组 SKIP，not covered ≠ passed）
    本地红（基线坏了 ⇒ 抽到 0 条 ⇒ H1/H3 红）

⇒ **每次跑普查之前，先验基线健康**（`git log -1` 出得来 + 关键 sha 能 `git show`），
   并把健康度本身当成一个读数报出来。否则「判据侧又归零了」和「基线没了」
   会长得一模一样，你又会去改不该改的代码。

### 170. ⛔⛔ **跨三仓库全量收口：119 个真实 commit，全自动端到端修好 0 例**（2026-10-30）

═══ 一、做了什么 ═══

167 只量了 boltons 的全量 40；more-itertools / attrs 停在 166 的 10 commit 样本，
且它们的**合成层停靠点完全没有读数**。本轮补齐：三仓库各跑全量 40。

    python scripts/probe_auto_unlock.py --repo /tmp/realrepo/more-itertools \
        --subdir more_itertools/ --limit 40 --reach --out /tmp/r91_mi.json
    python scripts/probe_auto_unlock.py --repo /tmp/realrepo/attrs \
        --subdir src/attr/ --limit 40 --reach --out /tmp/r91_attrs.json

读数已落盘存档：`scripts/census_mi_40.json`、`scripts/census_attrs_40.json`
（⛔ 169 的教训：读数原来只写在 /tmp，而 /tmp 已被证明会被清 ⇒ 存档进仓库）。

═══ 二、⛔⛔ 核心读数 ═══

| 仓库 | commit | reach=X | L2 | L3 | 判据抽不到 | 判据无鉴别力 | S1 | S2 | S3 | S5 | 端到端修好 |
|---|---|---|---|---|---|---|---|---|---|---|
| boltons | 40 | 35 | 1 | 4 | 9 | 20 | 1 | 1 | 6 | 2 | **0** |
| more-itertools | 39 | 38 | 0 | 1 | 0 | 32 | 1 | 0 | 5 | 1 | **0** |
| attrs | 40 | 37 | 2 | 1 | 22 | 17 | 0 | 1 | 0 | 0 | **0** |
| **合计** | **119** | **110** | **3** | **6** | **31** | **69** | — | — | — | — | **0** |

═══ 三、三条结论 ═══

  1. **形态门跨三仓库一致地是硬门。** L3 占比 boltons 10%（4/40）、
     more-itertools 2.6%（1/39）、attrs 2.5%（1/40）⇒ 不是 boltons
     特有的采样现象，**三个独立仓库都只有个位数**。
     ⇒ 167 的结论（头号门是形态）从 n=1 仓库变成**跨三仓库**。

  2. **判据侧已到顶，且这个"到顶"现在更彻底。** 167 说 boltons 还剩 3/40
     可挖；对 mi / attrs 而言，判据侧再挖出 F2P 也**没用** —— 它们的
     reach 是 X（结构级修复，需要 INSERT/DELETE），合成层在结构上够不到。
     ⇒ 判据侧不是"还剩一点"，而是**在有意义的那些题上等于零**。

  3. **在现有架构上继续投入，期望收益 ≈ 0。** 119 个 commit 里，
     69 个卡在判据无鉴别力、31 个判据抽不到、其余卡在合成层，
     而合成层能进入的前提（reach≥L2）本身只有 9/119。

═══ 四、⛔ 分寸（这条比数字重要）═══

  ⛔ 订正（r220 取证）：本段旧文把 boltons 那 2 个 `S5_full` 误记为
  **elsewhere**（"一个改在 L122，一个顺手改了 doctest"），两处证据都安错了对象：
  `c1c25da`=`exact_file`（`val > 2**len_`→`>=`，逐字落在人类那一行）、
  `766b554`=`same_core_fix`（`abs_bytes <= next_size`→`<`；人类顺手加的 2 行
  doctest 按 161「作者顺手改动不算」的口径恰被正确排除）。两者 `full_pass=True`，
  是 163 起就稳定复现的 2 个正例（L6776-6777、L7074 同证）。真正的
  `elsewhere` 只有 `1e61524`（S4_partial、`full_pass=False`、reach=X）。
  L122 那个凑数解属另一个 commit `64e6430`（L6255），与这 2 例无关。

  所以准确的说法是：**自动抽取判据 + 沙箱验证这一步已经跑通，实验态已有
  2 例（c1c25da/766b554）真正跨过形态门、落在人类那一行**；但这是合成层
  被喂到 F2P 判据后的能力，不是生产默认链（`--stateful-eval` off、`--repair`
  默认 false、补丁零出口，见 r213）——**生产链端到端真修复仍是 0**。
  把它说成"生产会自动修 bug"是不诚实的。

═══ 五、⛔ 170 的「下一步」已被本轮推翻 ═══

  170 写的是「判据侧到顶 ⇒ 只剩换架构做代码生成一条路，等拍板」。
  **本轮的实验把它的前提推翻了**：给足判据之后，形态可达的题**是能修好的**
  （A ⇒ `exact_file`）⇒ 合成层在 L3 上一步命中、形态门也不是拦路虎。

  ⇒ 170 那条推论不成立，**换架构（真代码生成）这个大扩张暂不需要批准开工。**
     换了架构解决的问题是「reach=X 够不到」，而 171 实测证明
     **即使在 reach=L3 上，决定成败的也是判据** ⇒ 收益依然会被判据吞掉。

### 171. ⛔⛔ **上界实验：给足 oracle 判据后能修好几个 —— 答案是「瓶颈在判据，不在代码生成」**（2026-10-30）

═══ 一、问的是什么 ═══

170 收口说「判据侧已到顶，只剩换架构」。这句隐含一个没验过的前提：

    **判据给足之后，形态可达的题还是修不好**
    （若是 ⇒ bug 在下游合成层 ⇒ 换架构才有意义）

本轮用一个便宜的实验（3 个案例、不写一行新能力）去证它。**结论反了**。

═══ 二、怎么做的（脚本：`scripts/probe_upper_bound.py`）═══

取 170 那批里 **reach ≥ L2 的** boltons 三个 commit，绕过自动抽取，
**手写 oracle 判据**喂给同一个合成层（`synthesize_patch` 的签名里依然
没有 `base` ⇒ runner 从未见过答案）。

    ⛔ oracle 判据的**语义来源**只允许三种：commit message、人类测试文件、
      被测函数的 **docstring doctest**。不许从 diff 反推 expect 再假装
      那是独立判据 —— 那等于把答案喂进去。

═══ 三、⛔⛔ 读数 ═══

| id | bug 形态 | reach | oracle 判据 | F2P | 合成结果 | 结论 |
|---|---|---|---|---|---|---|
| A `93185b2` | Compare `start < stop` → `<=` | L3 | 5 条，**5/5 在参照实现上绿** | 1 | `cmp@L385` full_pass | **exact_file** ✅ |
| B `64e6430` | BinOp `d_stop + d_start` → `-` | L3 | 10 条，10/10 绿 | 2 | `cmp@L122` full_pass | **elsewhere** ❌ |
| C `f5f5cd8` | 异常消息**字符串文案** | L2 | 现有形态下**写不出来** | 0 | — | **no_f2p_under_oracle** ❌ |

**A 是产品化以来第一个「机器补丁与人类逐字节相同」的真实 bug**
（此前 153 那批都是「人工转写判据后能搜出」，把 A 也算进去是不诚实的）。

═══ 四、三条相互独立的失败/成功原因 ═══

  **1（A）合成层没问题。** Compare 翻转这种形态，`synthesize_patch` 一步命中，
  改动落在人类那一行、逐字节相同 ⇒ 167 以来「合成层/形态是头号门」的说法
  要收窄：**那是在「判据不足」这个前提下的结论，不是无条件成立**。

  **2（B）`full_pass=True` 但改错地方 —— plausible patch 的实物证据。**
  机器把 `_cull()` 的分支条件 `len(ded) > 384` 改成 `< 384`：

      · 原路径：`d_stop + d_start` 算错 apparent_index（**这才是 bug**）
      · 改后：小集合也走 `_compact()`（重建索引）⇒ **把有 bug 的路径绕开**

  ⛔ 判据从 4 条（F2P 1）加密到 **10 条（F2P 2），它给出的仍是同一个答案**
   ⇒ **不是判据密度问题**（密度变了答案不变，说明卡点在别处）：
  在同一份源码上，**存在第二个改动也能让全部判据变绿**，而机器挑了后者。
  ⇒ 要排除它得断言「走了哪条路径」= **白盒判据**，而白盒判据本身不合法
    （会把实现钉死，换个合法实现就红）⇒ **这条鸿沟是原则性的**。

  **3（C）判据形态的表达力上限。** `f5f5cd8` 的改动 **100% 落在异常消息的
  字符串文案里**（`if size < 20 or size > 36` 那行没动 ⇒ **行为零变化**），
  人类靠 `pytest.raises(ValueError, match=r'20 <= size <= 36')` 断言它。
  现有判据只有 `expect`（返回值相等）与 `raises`（抛指定异常）两支
  ⇒ **这道题在现有形态下不存在**。它甚至拿不到 F2P=1。

═══ 五、⛔⛔ 一条方法论：oracle 判据必须先自证 ═══

第一版 A 的 5 条 oracle 判据里 **我写错了 2 条**（把 inclusive=False 写成
含 stop；以为 start>stop 会倒着走，实际 step 默认 +1 ⇒ 递增且无限）。

是脚本里那道「**oracle 判据必须在参照实现上全绿**」的闸拦下来的。
⛔ 不拦的后果：带着 2/5 错判据进合成层 ⇒ 看到 0 修复 ⇒ 归因成
「合成层修不好」⇒ **171 会写成一个完全相反的结论**（第 24 条）。

⇒ 订下的规矩：**期望值一律派生自 docstring doctest / 人类测试，
不许临场构造**；写不变量（`pop(index(i)) == i`）而不是猜具体返回值。

═══ 六、⛔ 分寸（这条比数字重要）═══

  · **n=3**，且都来自 boltons。它足以**推翻 170 那条推论**（那条推论是全称的，
    一个反例就够），**不足以**支持「瓶颈普遍在判据」这个全称结论。
  · 所谓「修好」仍是**在喂 oracle 判据的条件下**。全自动路径下 A 的 stage
    依然是 `no_f2p`（171 没改动自动抽取层一个字节）。说成「系统能自己找出
    边界用例」是不诚实的。

═══ 附：⛔ 顺手发现的一个**量具自身缺陷**（未修，先记录）═══

  `tests/contract_assert_wiring_test.py` 的 B2（"失败列表要传到退出码"）
  用 **`ck` 里第一个 `.append` 的变量名**推断"失败列表是谁"：

      def ck(...):
          if cond: PASSES.append(name)     # ← 第一个 append
          else:    FAILS.append(name)

  ⇒ 它把失败列表认成 `PASSES`，而退出码 `return 1 if FAILS else 0` 引用的是
  `FAILS` ⇒ **误报"失败没传到退出码"**（契约其实诚实，被判不诚实）。

  本轮先调整了自己契约里的 append 顺序让它绿 —— 但**这个启发式缺陷还在**：
  下一个写带 second counter 的契约的人会原样再踩一次。

  ⛔ 建议修法（口径放宽、不引入漏报，故**需拍板**）：
  `_fail_var` 改成返回 ck 里**全部** append 目标，B2 判据改成「**存在一个**
  被退出码引用」。不引入漏报的理由：只有当契约确实把某个累积列表传进了
  退出码时才判诚实，而"失败根本不记账"的形态由既有 B1 兜着。

═══ 七、下一步（按信息量排序）═══

  1. ⛔ **别再提「换架构做代码生成」** —— 它的前提已不成立。
  2. A 暴露了一个疑似可修的缺陷：那条边界探针 `test_daterange_with_
     same_start_stop` **就在测试文件里**，自动抽取却漏了 —— 因为它用
     `date.today()`（不可离线求值 ⇒ gold 解不出 ⇒ 被 `_has_unstable_call`
     丢掉）。⇒ 设想：**把「不稳定时间」参数化成固定值**。
     当时定性为"抽取层小修，不是扩张，不用拍板"。

     ⛔⛔ **订正（172 已实测，以此为准）**：这条定性**错了**，错两处 ——
       ① 它不是"小修"：170 第 7141–7147 行自己就写过「这属判据生成，
          是比提高物化率大得多的扩张」，我写完就忘了。
       ② 更要紧：172 实测它**收益为 0**（可用判据 8→9，F2P 仍是 0/0）。
     ⇒ **这条待办 cancel**，见 172。
  3. mi / attrs 那 4 个（reach≥L2）也做上界实验，验 A 的结论跨不跨仓库。
  4. C 类（判据写不出来）要解就得**扩张判据形态** —— 这条仍需拍板。

---

### 172. ⛔⛔ **「把 `date.today()` 参数化」这条待办的实测上界：收益 0，真门是「多步状态序列」**（2026-10-30）

═══ 一、设想 ═══

171 末尾把「把不稳定时间源参数化成固定值」列为**不用拍板的小修**。这个定性
本身就是错的（已在 171 第七节就地订正）—— 170 第 7141–7147 行**早就写过**
那属于「判据生成，是比提高物化率大得多的扩张」。

但更值钱的是第二条：**这条设想到底有没有收益？** 于是在动手改抽取层之前，
先做一个便宜的对照实验（`$PY scripts/probe_time_param.py`）。

  对照组 A  目标 commit **原样**（`today = date.today()`）
  实验组 B  同一个 commit，只把测试源码里那一行换成 `today = date(2020,1,1)`

⛔ 自变量只有那一行：**被测源码一字未改**（只 `--amend` 测试文件），两侧都走
`probe_auto_unlock.auto_extract`（产品层抽取 + 沙箱三验），本脚本不自带第二份
口径。⇒ `fixed` 取值完全一致。

═══ 二、读数（boltons `93185b2`）═══

    ┌────────────┬──────────┬────────┬──────────┬──────────────────┐
    │ 组         │ unstable │ 候选   │ 可用判据 │ 新增 unpassed    │
    ├────────────┼──────────┼────────┼──────────┼──────────────────┤
    │ A 原样     │    4     │   8    │    8     │        0         │
    │ B 参数化   │    0     │  10    │    9     │        1         │
    │ 差         │   −4     │   +2   │   +1     │       +1         │
    └────────────┴──────────┴────────┴──────────┴──────────────────┘

  **F2P：A=0，B=0。** 用 `probe_auto_unlock --limit 1` 跑完整端到端，两组都是
  `no_f2p`。⇒ **可用判据多了 1 条，鉴别力一条没多。**

═══ 三、为什么（这才是本轮真正的收获）═══

多出来的那条可用判据是 `next(daterange(x, x))`（非 inclusive）—— 它在
参照实现和缺陷版上**都**立即 StopIteration ⇒ **P2P**。

而**本来有鉴别力的那条**是 `next(daterange(x, x, inclusive=True))`，它不增反
减：从"被自限 2 拒收"变成了 `unpassed_on_fixed`。原因是结构性的人机语义差：

    人类测试                        V6 抽出来的單表达式探针
    ─────────────────────────────  ────────────────────────────────
    g2 = daterange(today, today,   next(daterange(x, x,
                   inclusive=True)              inclusive=True))
    assert next(g2) == today       ↑ 每次求值**都新建生成器**
    with raises(StopIteration):
        next(g2)      ← 第二次！

人类断言的 `StopIteration` 是**同一个生成器上的第二次 `next`**。而 V6 的探针
是一条**无状态表达式**，第一次 `next` 在修复后当然有值、**不抛** ⇒ 在参照实现
上就过不了 ⇒ `unpassed_on_fixed` ⇒ 显式丢弃。

⇒ **真正的门不是「时间不稳定」，而是：单表达式探针表达不了多步状态序列。**
⇒ 就算把自限 2 整条放宽，这条 bug 照样抽不到 F2P。

═══ 四、⇒ 结论 ═══

  **这条待办 cancel**：① 它是 170 已定性过的「判据生成/扩张」，不是小修；
  ② 实测收益为 0。省下了一次扩张 + 一次口径变更。

  ⛔ 值得注意的是**省在哪**：我原本准备真去改 `aether/extract.py`。按第 126 条
  （先看放行条件放行了谁）先做了这个实验 ⇒ 结论是「动也没用」。一个负结果，
  但它把一个假待办变成了确认不需要做的事。

═══ 五、本轮自己踩的两个坑（都已钉进契约）═══

  ① **健康度量具本身写错了**。`probe_time_param.py` 的 `health()` 用
     `_g(repo,"cat-file","-e",sha)` 的**输出非空**判定 ⇒ `cat-file -e` 成功时
     **什么都不输出** ⇒ 脚本对着一个好好的仓库报"基线损坏、本实验结果无意义"。

     ⛔ 手工 `git cat-file -e 93185b2` 明明 rc=0 —— 差点据此把
     **`/tmp/realrepo/boltons` 再背一次锅**（169 才刚重建过）。
     ⇒ 修法：加 `g_ok()` **只看返回码**（第 102 条：判退出码不接管道）。
     ⇒ 契约 C 组钉死它。

  ② **A3 第一版写成"拿空判据集算 F2P"**。对照组 k=0 ⇒ `_f2p([], buggy)` 恒为 0
     ⇒ 断言永远绿，但它什么都没测（第 57 条：不许拿空集合当分母）。
     ⇒ 改成只在**实验组**（k≥1）上算 F2P，并把 k≥1 写进同一个断言。

═══ 六、契约（`tests/contract_time_param_test.py`，12 项）═══

  · A 组（**离线** fixture，不依赖外部仓库，必跑）：忠实复刻 `93185b2` 的 bug
    形态（`elif start < stop:` → `<=`）与那个两步 next 的人类测试 ⇒ 复刻出
    「被拒收 / 救回来 / 但 F2P=0 / 有鉴别力那条 unpassed_on_fixed」四段。
  · B 组 ⛔⛔ 注入反证：
      B1 清空 `_UNSTABLE_CALLS` ⇒ A1 的拒收必须消失（证明 A1 测的确实是自限 2）
      B2 **单步可观测**的同类 bug ⇒ F2P 必须 >0
         ⇒ 证明 A3 的 0 不是"探针机制永远干不了活"（第 122 条）
  · C 组：量具自证（`g_ok` 只看返回码）。
  · D 组：真实存档读数对拍（缺失则跳过并披露，第 149 条）。

  ⛔ **已做注入反证**：删掉 fixture 里多步那一半 ⇒ A4 必须红；篡改存档 ⇒ D2
  必须红。两条都成立 ⇒ 契约不恒真。

═══ 七、下一步（按信息量排序）═══

  1. **「时间参数化」cancel** —— 连同 171 第七节第 2 条一并作废。
  2. **新候选：「多步状态序列」的量级普查**。172 只证明了它在 `93185b2` 上成立；
     它在 119 个真实 commit 里占多少不知道。⛔ 这需要新量具
     （一条"探针是否依赖跨语句状态"的尺子），属**新增证明性 instrumentation**
     不改产品代码 ⇒ 仍按第 126 条先估收益再动手。
  3. 171 的第 3 条（mi / attrs 那 4 个的上界实验）仍有效。
  4. 扩判据形态（`truthy` / `∈` / `≠` / **`match=`**）仍需拍板 —— 172 里那条
     `unpassed_on_fixed` 的探针，本质是要能表达"第 n 次调用"而不只是"一次"。

---

### 173. ⛔⛔ **跨仓库上界实验：形态门之外还有一道独立的「定位门」（focus 射程）**（2026-10-31）

═══ 一、为什么要做 ═══

171 的结论（"合成层没问题、形态不是拦路虎、瓶颈在判据"）最大的分寸问题是
**n=3 且全在 boltons**。172 第七节第 3 条留的活：把 mi / attrs 那 4 个
`reach≥L2` 也做一遍，看结论跨不跨仓库。

═══ 二、做法 ═══

对形态可达池里**没做过**的 4 个（mi `d992be0`、attrs `a819155`/`358c85e`/
`e2b02ec`），照样绕过自动抽取、手写 oracle 判据喂给同一个合成层
（`synthesize_patch` 签名里依然没有 base，runner 从没见过答案）。
`a819155` 判据写不出来（改动 100% 落在**生成代码的字符串模板**里，与
171 的 C 同类）⇒ 实际做了 3 个，加上 boltons 的 3 个共 **6 个**。

⛔ `oracle_bad` 闸**又拦下一次**：attrs 两个案例第一版全是 `import-failed`
—— `src/attr/*.py` 是**包内模块**，必须整包装载（`pkg_context`，164）。
不拦 ⇒ 我会看到 0 修复并归因成"attrs 的题就是修不好"。

═══ 三、读数（`scripts/focus_reach.json`）═══

| id | 仓库 | reach | 改动单元 | 自动 focus | ∈focus | 自动 gain | **强制 focus gain** | 判定 |
|---|---|---|---|---|---|---|---|---|
| A `93185b2` | boltons | L3 | `daterange` | `daterange` | 是 | +1 | +1 | fixable_if_focused |
| B `64e6430` | boltons | L3 | `IndexedSet` 内 | 命中 | 是 | +2 | +2 | fixable_if_focused |
| C `f5f5cd8` | boltons | L2 | — | — | 是 | 0 | 0 | shape_bound |
| **D `d992be0`** | **more-itertools** | **L3** | `_windowed_running_min/max` | `running_min/max` | **否** | **0** | **+1** | **unreachable_focus** |
| E `358c85e` | attrs | L2 | `define` | `define` | 是 | −2 | −2 | shape_bound |
| **F `e2b02ec`** | **attrs** | **L3** | `_ClassBuilder` | `attrib` | **否** | **0** | **+1（4/4 全绿）** | **unreachable_focus** |

**跨仓库 3/3 全是 no_fix** —— 与 171 在 boltons 上得到的乐观结论相反。

═══ 四、⛔⛔ 新发现：定位门 ≠ 形态门 ═══

根因在 `aether/synthesize.locate_focus`：

    focus 只从「判据文本里出现的标识符」映射到「源码的**顶层** def/class 名」，
    而 `synth_candidates` 的射程**严格**限定在 focus 内 ⇒ 两种漏法：

      · 修复在「被调函数的被调函数」里 —— 判据写 `running_min`，
        改动在 `_windowed_running_min`（D）
      · 修复在**类的方法**里 —— 判据写 `attrs(...)`，改动在
        `_ClassBuilder` 的某个方法（F）

⇒ **reach=L3 只保证「改动形态落在候选集的语法能力内」，不保证「改动单元在
  focus 射程内」。** 这是两道独立的门，此前（167/170/171）一直被当成一道。

⛔ **决定性证据**：D 与 F 在**强制 focus=改动单元**后，gain 从 0 变成 **+1**
（F 甚至 4/4 全绿）⇒ 失败的根因是**定位**，不是合成层能力、也不是形态。

═══ 五、这改变了 171 的哪句话 ═══

171 说"形态门不是拦路虎"。更准的说法是分层三句，**不许合并**：

  1. 在 **boltons 样本**上，形态可达 ⇒ 定位也对 ⇒ 合成层一步命中（A）。
  2. **跨仓库**时，形态可达的题里有 **2/4** 卡在定位门（D、F）⇒
     171 的乐观结论带**样本偏差**：boltons 那两道恰好都是"改动就在判据
     直接调用的函数里"。
  3. 剩下的 E（`eq=True`→`eq=None`）是**常量替换**，候选集只有 1 个点位
     ⇒ 这才是真·形态上限（与 reach=L2 的定义自洽，交叉验证了尺子）。

═══ 六、分寸（⛔ 这条比数字重要）═══

- **强制 focus 的 gain 不算修复。** 它绕过了 `locate_focus`，等于"告诉合成
  层去哪儿找"，是**诊断读数**，不是产品路径。读数文件里已单列字段。
- F 的 4/4 全绿是 **oracle 判据 + 强制 focus** 双条件下的；全自动路径下 F
  仍是 `no_criteria`（一条判据都没抽到）。
- D 强制 focus 只到 6/7：人类改了**两处**（min 与 max 各一处），合成层一次
  只改一处 ⇒ 这本身也是一道已知上限。
- n=6（其中跨仓库 4）。足以**推翻**"跨仓库也一样乐观"的外推，不足以给出
  定位门的总体占比。

═══ 七、下一步 ═══

  1. **定位门的量级普查**（最有价值）：在形态可达的 9 个上逐个判
     「改动单元 ∈ focus？」—— 本轮已做 6 个（剩 `a819155` 与 boltons 那 2 个
     已修好的）。⛔ 注意：多数 commit 抽不到判据（`no_criteria`）⇒ focus 为空
     ⇒ **定位门根本无从判定**，所以这个普查只能在"判据可写"的子集上做，
     分母不是 119。
  2. **修定位门**本身（`locate_focus` 扩到"调用闭包内的顶层单元"）是**产品
     代码改动 + 口径变更**，属扩张 ⇒ **需拍板**，不自己开工。
  3. 172 的第 2 条（多步状态序列普查）与 E 类（常量替换）的扩张都仍需拍板。

### 174. ⛔⛔ **取证基线第二次被静默破坏：这次连 objects 都没了；把尺子的零点钉进版本控制**（2026-11-05）

═══ 一、怎么撞上的 ═══

按 173 第七节准备做「定位门量级普查」，先执行 169 留下的规则「每次普查
先验基线健康并把健康度当读数报出来」⇒ 一验就是红的：

| 读数 | 169（10-29） | **174（11-05）** |
|---|---|---|
| 坏几个仓库 | 只有 boltons | **三个全坏** |
| `HEAD/config/index` | 缺 | **缺** |
| `objects` | pack 完好（2.1M / 1743 commit） | **boltons 还在；mi / attrs 全空** |
| 工作区文件 | 缺点文件 | **0 个** |
| 目录时间戳 | — | 11-02 00:00 / 11-04 00:12 / 11-05 00:00 |

⇒ 169 的「靠 objects 原地重建」对 mi / attrs **已不成立**。
⛔ 来源**仍未定位**：与 169 一样，全仓没有任何 V6 代码会删 `/tmp/realrepo`；
   目录骨架被保留、只剩文件被清 ⇒ 像周期性清理，但**不猜**。
   结论边界：观察到「被破坏」，**没有**观察到「谁破坏的」。

═══ 二、⛔⛔ 真正的病：HEAD 是尺子的零点，而零点不在版本控制里 ═══

`probe_alias_demote.select_commits` 用 `git log --format=%H`（**从 HEAD 往下**）
加固定词表筛前 40 个。所以：

    HEAD 变了 ⇒ 那 40 个 commit 全变 ⇒ 跨轮读数不可比，
    而且**不会报错**：照样出一份看起来很正常的分布表。

169 只钉了「每次先验健康」，没钉「健康的标准是什么」。这次暴露两处：

  · 旧自检 `_realrepo_ok()` 只查 `.git/HEAD` **存在**，objects 全空也放行；
  · 基线不存在时契约 H 组 **SKIP**，CI 显示全绿 ⇒ 未覆盖被读成通过。

⇒ 标准可读、不可被被测者改写。缺的不是备份，是**锚 + fail-closed**。

═══ 三、恢复（不重新 clone 到最新）═══

  · **boltons**：现存 pack 完好 ⇒ 按 169 原地写回 `HEAD/config`、
    `update-ref master 4e5faa3`、`read-tree`、`checkout -- .`（113 文件）。
  · **mi / attrs**：从远端完整 clone，然后
    **`git checkout --detach <钉死的 head>`**。⛔ 用远端最新 HEAD 会把
    `select_commits` 的前 40 个换掉 —— 169 那条「不许重 clone」真正要防的
    是**零点前移**，不是 clone 这个动作本身。
  · 旧骨架全部 `mv` 到 `/tmp/realrepo_backup_20261105/`，**不删**。

⛔ 判定恢复是否精确，不用「看起来能跑」，用**同源对拍**：跑同一份
   `select_commits` 与存档读数逐字比。boltons 40/40、attrs 40/40、
   mi 前 39/39 全等 ⇒ 零点与口径都复原。

═══ 四、⛔ 顺带发现：两本账被混了很久 ═══

mi 的 `census_mi_40.json` 只有 **39** 行，而 `select_commits` 给 **40** 个候选：
前者是**探针跑完的行数**（`probe_auto_unlock` 主循环在 `sha^:src` 读不到 /
`buggy==fixed` 时 `continue`），后者是**候选池**。

    实测：存档 39 条是 40 条候选的**保序子序列**，多出的是 `9f4f31f`
    （序列第 36 位，`Fix linter complaints`）。
    ⛔ 但直接复算它的 buggy / fixed：都非空且不等 ⇒ **主循环不会跳过它**。
       ⇒ 那一行为什么没进存档，**仍未定位**（标为未知，不编原因）。
       boltons / attrs 两本账都是 40/40，无差异。

⇒ 锚里 `commit_shas` 与 `census_shas` **分开存、分开验**：合并成一个布尔
   就分不清「候选池变了」和「探针跳过一条」，而这两者修法完全不同。

═══ 五、新设施 ═══

| 文件 | 作用 |
|---|---|
| `scripts/realrepo_baseline.json` | 锚：三仓库 `remote` / `head`(40 位) / `commit_shas` / `census_shas` / `smoke`(blob sha256) / `extractor_sha256` / 口径签名 |
| `scripts/realrepo_baseline.py` | `verify` / `snapshot` / `bootstrap`；`require_baseline()` 供普查入口 fail-closed |
| `tests/contract_realrepo_baseline_test.py` | 19 项契约，其中 **9 条注入反证** |

四条设计约束：

  1. **同源**：验签直接调 `probe_alias_demote.select_commits`，锚里
     **不另写一份词表**。
  2. **锁尺子本身**：`extractor_sha256` 钉住抽取器源码 hash。有人改
     `FIX_WORDS` 也会红 —— 否则改词表就能让「前 40 个」悄悄换一批。
  3. **缺键用哨兵 `__MISSING__` 并点名字段**，不合并成一个布尔；写锚前
     校验口径签名，换口径要 `--allow-supersede` 且旧值另存。
  4. **fail-closed**：`require_baseline()` 不健康时 `SystemExit(2)`，
     不是 SKIP。缺失不得被读作通过。

`bootstrap` 从远端 clone 后 checkout **锚里钉死的 head**，验签通过才替换
现网基线，旧基线另存 ⇒ 任何机器可复现同一把尺子。

═══ 六、读数 ═══

    $ python scripts/realrepo_baseline.py verify
    [boltons        ] PASS head=4e5faa3  select=40 census=40 smoke=3/3 tracked=113
    [more-itertools ] PASS head=67fcf64  select=40 census=39 smoke=3/3 tracked=39
    [attrs          ] PASS head=97f8d17  select=40 census=40 smoke=3/3 tracked=133
    baseline_health=OK  repos=3/3  diffs=0

契约 `contract_realrepo_baseline_test.py`：**19/19**，其中反证组
**B0**（健康 fixture 必须绿，证明闸不恒红）+ **B1–B8**（换 HEAD / 改候选
序列 / 删键 / 改抽取器 hash / 删 `.git/HEAD` / 弱自检同源对照 / 坏锚 /
缺锚）逐项转红且**点名预期字段**。CLI 层另做两次实操：篡改 head、删
`census_shas` 均 `rc=1` 并打印具体差异。

⛔ `head_evidence` 分寸：boltons 的 `4e5faa3` 是 169 从 objects 里读出的
   **观察**；mi / attrs 的 `67fcf64` / `97f8d17` 是「存档首个 sha + 同源
   对拍全等」的**推断**（原 `.git` 已毁，无从直接读 HEAD）。两者都由
   `select_commits` 40 条逐字对拍担保口径一致，但**不许写成观察**。

═══ 七、规则更新与残留 ═══

- 169 的「先验健康」**升级为「先验锚」**：不但要看仓库在不在，还要看
  **零点与候选序列是不是原来那把尺子**；健康度本身作为读数落盘。
- ⛔ 普查脚本的**默认行为本轮未改**（新口径默认关）。要启用就在入口显式
  调 `require_baseline()`，或先跑 `verify`；本轮**没有动 `aether/` 一个字节**。
- 残留 ①：`C` 组在 CI 上仍会 SKIP（CI 没有 /tmp/realrepo）⇒ 169 那对
  「CI 绿 / 本地红」的**结构性条件还在**，只是现在锚自身与闸的 17 项
  A/B 组在 CI 上真跑。彻底解法是 CI 里先 `bootstrap` 再跑 H 组，属
  workflow 改动（需带 workflow scope 的 PAT）⇒ **待拍板**。
- 残留 ②：`9f4f31f` 未进存档的原因未定位。
- 残留 ③：mi / attrs 的 head 是推断值（见上）。

═══ 八、下一步（173 主线未变）═══

本轮**没有做**定位门量级普查 —— 它是 173 第七节第 1 条，但基线坏了时
任何读数都不可信，先把前置条件补齐。现在可以开工：

  1. 定位门量级普查（仍只能在「判据可写」子集上做，**分母不是 119**）；
  2. 修 `locate_focus` = 改产品代码 + 口径变更 ⇒ **仍需拍板**；
  3. 判据形态扩张 / 多步状态序列普查 ⇒ 仍需拍板。

### 175. ⛔⛔ **定位门量级普查：全自动路径下「修 locate_focus」收益为 0；173 的定位门是 oracle 判据条件下的现象**（2026-11-05）

═══ 一、做了什么 ═══

173 第七节第 1 条留的活，174 把前置条件（基线锚 + fail-closed 验签）补齐后
本轮开工。三仓库各 40 个 `select_commits` 候选 = **120**（其中 119 与 census
读数对得上，多出的 `9f4f31f` 见 174 ⇒ **两本账分开报**）。

判据来自同源 `auto_extract`，**focus 来自产品自己的 `synthesize_patch`**，
改动单元来自 173 的 `changed_units`。每次跑先 `require_baseline()`
（174 的第一次实战；契约 B6 用行为反证它确属必经）。

═══ 二、⛔⛔ 先踩到一个能让结论反转的坑 ═══

第一版尺子自己拼 `texts` 再调 `locate_focus`（**全部判据 + 无空格拼接**）。
而产品 `aether/synthesize.py:359` 是

    texts = [f"{t['name']} {t['call']}" for t in tests if t["name"] in bad_set]

—— **有空格**，且**只取 F2P 判据**。两把尺子在真实案例上给出相反答案：

| sha | 第一版（错） | 产品实际 | 产品 gate |
|---|---|---|---|
| `93185b2`（173 的 A） | `['daterange']` | `[]` | `S1_no_focus` |
| `d992be0`（173 的 D） | `['Stats','running_statistics']` | `[]` | `S1_no_focus` |

⇒ 照第一版出读数，会把「**定位根本没开工**」写成「定位射程外」，整节结论反过来。
修法：把 `synth_candidates` 临时替身成空（跳过昂贵候选跑分），**其余路径一字不改**
地调 `synthesize_patch` 取 `res.focus`。替身版与正常版 focus 在 3 例上逐字相同
（契约 B0），B1 把「旧尺子」复现成离线反证钉死。

═══ 三、判定八格（互斥、覆盖）═══

    no_src            buggy/fixed 读不到
    no_criteria       一条判据都没抽到
    blew              沙箱基线跑挂（S0）
    no_f2p            判据全过 ⇒ texts 为空 ⇒ focus 必空
    f2p_but_no_focus  有 F2P、但标识符映射不到顶层 def/class（定位没开工）
    no_units          纯 INSERT ⇒ changed_units 为空 ⇒ 射程无从判定
    out_of_reach      focus 非空、units 非空、不相交（**173 定义的定位门**）
    in_reach          至少一个改动单元 ∈ focus

⛔ `no_f2p` 与 `f2p_but_no_focus` **必须分开**：前者该修判据、后者才该修定位。
   合并成一个「focus 空」会同时得出「扩射程没用」和「扩射程能救一大片」
   两种相反但都错的结论。契约 B4 逐格反证七格都能触发。

═══ 四、读数（`scripts/focus_census.json`）═══

| verdict | 全部 120 | boltons | more-itertools | attrs |
|---|---:|---:|---:|---:|
| `no_criteria` | 30 | 8 | 0 | 22 |
| `no_f2p` | **72** | 21 | 34 | 17 |
| `f2p_but_no_focus` | 2 | 1 | 1 | 0 |
| `no_units` | 2 | 1 | 1 | 0 |
| `out_of_reach` | **3** | 2 | 1 | 0 |
| `in_reach` | 11 | 7 | 3 | 1 |
| `blew` / `no_src` | 0 | 0 | 0 | 0 |

按 `reach` 分层（⛔ 166：跨仓库/跨层的覆盖率必须带门分布才可比）：

| reach | n | 门分布 |
|---|---:|---|
| X | 110 | no_criteria 27 / no_f2p 67 / f2p_but_no_focus 2 / no_units 2 / **out_of_reach 3** / in_reach 9 |
| L2 | 3 | no_criteria 2 / no_f2p 1 |
| L3 | 6 | no_criteria 1 / no_f2p 3 / **in_reach 2** |
| （不在 census） | 1 | no_f2p 1 |

可判定 in/out of reach 共 **14** 例，射程外 3 例（21.4%）。

═══ 五、⛔⛔ 结论 ═══

  1. **判据侧仍是唯一大头：102/120 = 85%**（`no_criteria` 30 + `no_f2p` 72）。
  2. 定位侧三格合计 **7 例，全部 `reach=X`** —— 形态门在下游挡着。
  3. **形态可达的 9 个里定位侧零拦截**：`no_criteria` 3 / `no_f2p` 4 /
     `in_reach` 2 / **`out_of_reach` 0**。
  4. 173 的两个定位门案例，在全自动路径下 **D `d992be0` 是 `no_f2p`、
     F `e2b02ec` 是 `no_criteria`** ⇒ 173 发现的定位门是**喂 oracle 判据的
     上界实验现象**，不是产品路径上正在拦人的门。173 第五节的判断要按前提收窄。

⛔ `reach` 是**事后 oracle**（要看 fixed 源码），不能当 predictor。
   「定位侧全在 X」是事后归因，不是预测规则。

═══ 六、强制 focus 对照（决定性证据，非抽样）═══

`out_of_reach` 全集恰好 3 例 ⇒ 对**全部 3 例**强制 `focus=改动单元`
（绕过 `locate_focus`，⛔ 诊断读数、不算修复），再加 2 个 L3 正例证明装置
没有把所有题判死。读数 `scripts/focus_forced_gain.json`：

| sha | reach | 自动 gate | 强制 gate | 判定 | 人类/机器改动行 |
|---|---|---|---|---|---|
| `ead236e` | X | `S3_no_gain` | `S3_no_gain` | `no_fix` | 10 / 0 |
| `4aa77cd` | X | `S2_no_cands` | `S5_full` | **`elsewhere`** | 2 / 2 |
| `ae37eb3` | X | `S3_no_gain` | `S3_no_gain` | `no_fix` | 4 / 0 |
| `c1c25da` | L3 | `S5_full` | `S5_full` | `exact_file`（正例） | 2 / 2 |
| `766b554` | L3 | `S5_full` | `S5_full` | `same_core_fix`（正例） | 4 / 2 |

⇒ **3 例真修复 0 个**：2 个仍 `no_fix`，1 个 `full_pass=True` 却是
   `elsewhere`（机器改了别处绕开有 bug 的路径，与 171 的 B 同类）。
   又一次印证 161：`full_pass` 只是**必要条件**。
⇒ 正例照常修好 ⇒ 「强制后全 no_fix」不是量具把题判死。
⇒ **把定位门开到位，收益仍被形态门吞掉。**

═══ 七、这改变了哪条待办 ═══

⛔ **173 第七节第 2 条「修 `locate_focus`（扩到调用闭包内的顶层单元）」
   在全自动路径下实测收益 0 ⇒ cancel**（与 172 的时间参数化同类：
   便宜的对照实验把一条待办变成「确认不用做」）。

   它解决的是「focus 非空但射程外」，而那 3 例全在 `reach=X`；
   真要让它有用，得先解决判据侧（102/120）与形态门（110/120）。

⛔ **别把这句读成「定位层没问题」**：在 oracle 判据的上界实验里它仍是真门
   （173 的 D/F 强制 focus 后 gain 0→+1）。两句分属**不同前提**，不许合并。

═══ 八、新规则与残留 ═══

- **量定位门之前，先拿被测对象自己的定位函数对拍**：另写一份 `texts`
  就足以让结论反转（本轮第一版实测）。
- 「分母不是 119」的准确说法：**120 个候选 / 119 个 census 读数**；
  173 说的「判据可写子集」实测 89 个，但普查按 120 全跑、把
  `no_criteria` 单列成格，比先筛掉更不容易丢信息。
- 残留 ①：CI 上骨架依赖型 C 组（C3/C4）仍设计性 SKIP（成因非「需 workflow scope PAT」——r214 证伪该归因：真实成因是易失骨架物证在 CI 干净 clone 不可复现，属未覆盖≠通过、已如实记账；「需 PAT」是另一件事——推 workflow 改动本身需该权限）。
- 残留 ②：`9f4f31f` 未进 census 的原因仍未定位（174）。
- 残留 ③：`changed_lines` 在 `probe_auto_unlock.py:68` 与
  `probe_upper_bound.py:78` **各有一份**（本轮核过逐字等价，口径无分歧，
  但属两处写入隐患）。本轮判定取 census 同源的那份。
- 残留 ④：n=3 仓库 / 120 候选，结论不外推到别的题源。

═══ 九、下一步 ═══

判据侧（`no_criteria` 30 / `no_f2p` 72）已是唯一大头，但
「扩张判据形态（truthy / ∈ / ≠ / match=）」与「多步状态序列」都属
**口径变更 ⇒ 仍需拍板**，本轮没有擅自开工。本轮也**没动 `aether/` 一个字节**。

### 176. ⛔⛔ **判据侧门量级普查：102/120 的 F2P 恒为 0，但「判据侧已到顶」要收窄——254 条断言的下游从未测过**（2026-11-06）

═══ 一、起点：175 只判了「判据集全过」，没判「人类那条断言倒在哪」 ═══

175 把定位门 cancel 后，唯一大头是判据侧 **102/120**（`no_criteria` 30 +
`no_f2p` 72）。但 175 的判据是「自动抽取的判据集在 buggy 版本上全过」——
这是**结果**，不是**成因**。要回答「扩张判据形态值不值」，得知道 PR 自己
新增的那条断言落在哪道门、那道门后面还有没有门。

⇒ 复用 166 的同源尺子 `probe_gate_attribution.attribute_commit`
（⛔ 不另写判据 / 三验 / 新增断言集合），对 **120 个候选全量**逐条归因，
并与 175 的八格交叉。新增 `scripts/probe_criteria_gate_census.py`，
读数落盘 `scripts/criteria_gate_census.json`。

**先验锚**（174 规则第二次实战）：`baseline_health=OK repos=3/3 diffs=0`。

═══ 二、⛔⛔ 验签：166 的历史表格是旧口径，不许拿来背书 ═══

复现 166 的 `--limit 10` 三仓库，读数对不上：boltons 从 `F2P 22/53`
变成 **`10/54`**，attrs 的 `unserializable 21→11`、`tuple 0→3`、`ctx 3→10`
（mi 基本稳：43 断言 / F2P 0）。逐项排除：

| 怀疑 | 取证 | 结论 |
|---|---|---|
| 基线又漂了 | 175 三例复跑与 `focus_census.json` **逐字一致**；锚验签 OK | **排除** |
| 抽取器被改过 | `git diff cd9e90c HEAD -- aether/extract.py` = 33+/5−（167 拆 `n_unjsonable` + 修写反） | **成立**：166 的 22 条里含假 F2P |
| 167 之后又改了 | `git log 5ad4553..HEAD --` 五个相关文件 = **空** | **排除** |

⛔ 剩下唯一解释：**166/167 当时 boltons 的 HEAD 零点没钉死**，
`--limit 10` 取的是另一批 commit。这正是 174 要根治的病，但那个零点
已不可考 ⇒ **标为未定位，不猜**（第 90 条：不许拿旧口径给新读数背书）。

⇒ 本轮把**口径签名**补进存档：174 的锚只钉了 `select_commits`
（候选零点），没钉抽取器；本存档额外记录 5 个相关源码的 sha256，
契约 A2 钉死「存档 hash == 磁盘 hash」，改了就标过期。

═══ 三、⛔ 量具自检：一次「假差异」和一处产品 bug ═══

普查第一版报出「两条调用链计数不一致」（`n_gold_unjsonable 6 vs 0`）。
按 `data-artifact-contract` 第 77 条**先打印键名**：`auto_extract`
返回的 stx 用 166 时代的合并键名 `n_unserializable`，
`attribute_statements` 的 stats 用 167 拆分后的 `n_gold_unjsonable`
⇒ 我用后者去取前者、`.get()` 默认 0，**自己造出假差异**。

修法（唯一字段事实源 + 别名表）：`EXPECT_ALIASES` +
纯函数 `stat_of()`（规范名优先、回退**可计数**），
契约 B9/B9b/B9c 三条离线反证钉死。全量 `alias_hits=111`。

顺带查出**现有产品脚本** `probe_auto_unlock.py:297` 读
`stx.get("n_gold_unjsonable", 0)`，但 stx 里根本没这个键 ⇒ `n_unjson`
**恒 0**。⛔ 它不进 census 存档、167 第五节也不是读它取证的
（167 数的是 39 条**新增断言**，手工拆的）⇒ **不影响任何既有结论**，
记为低优先级残留，本轮不改产品探针（属口径变更）。

另一个覆盖语义坑：`extract_criteria` 末尾 `stats.update(st)` 是**覆盖**
不是累加，多测试文件的 commit 只留最后一个文件。本轮新增
`expect_full()`：每个文件独立 `stats={}` 再累加（仍只调产品的
`extract_criteria`），结论只用这份全量数；166 的 stats 留作采样对照。

═══ 四、全量读数（120 commit / 459 条 PR 新增断言 / 132 测试文件 / 0 跳过）═══

| 门 | 条数 | 占比 | 性质 |
|---|---:|---:|---|
| `form` | **119** | 25.9% | 抽取层，下游**未知** |
| `unserializable` | **122** | 26.6% | 抽取层，下游**未知** |
| `tuple` / `unstable` | 6 / 3 | 2.0% | 抽取层，下游**未知** |
| `ctx` | **123** | 26.8% | 沙箱层，已测 |
| `P2P` | 37 | 8.1% | 沙箱层，已测（无鉴别力） |
| **`F2P`** | **45** | 9.8% | 沙箱层，真有鉴别力 |
| `unmatched` | 4 | 0.9% | ⛔ 单列，不许归 ctx |

`downstream`：**254 条 unknown / 205 条 measured**。
`form` 最大家族是**裸 `assert` 80 条**（非 `==`，需新比较语义），
其次 `assertTrue 9 / assertFalse 8 / assertCountEqual 6 / raises 4`。
`ctx` 裁决：`no_result 61 / unpassed_on_fixed 53 / gold_mismatch 9`。

**175 八格 × 166 门（判据侧两格）**：

| verdict175 | form | unser | tuple | unstab | P2P | ctx | unmatched | **F2P** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `no_criteria` (30 commit) | 30 | 40 | 0 | 0 | 0 | 43 | 4 | **0** |
| `no_f2p` (72 commit) | 70 | 65 | 4 | 3 | 14 | 59 | 0 | **0** |

45 条 F2P **全部**落在 `f2p_but_no_focus 7 / no_units 9 /
out_of_reach 6 / in_reach 23`，判据侧**一条都没有**。

═══ 五、结论：三句，每句都带分寸 ═══

1. ⛔ **同源恒等式成立**：175 判 `no_f2p` 的 commit，其 PR 新增断言里
   F2P 必为 0（过了三验的判据一定在 `auto_extract` 的 tests 里）。
   实测 0/332，两把尺子没漂移 ⇒ 契约 A8/A8b/A14 钉死。

2. ⛔⛔ **「判据侧已到顶」要收窄成「当前抽取口径下 F2P=0」**。
   判据侧 332 条新增断言里 **254 条倒在抽取层门、下游从未测过**，
   只有 205 条真跑进沙箱。把它们写成「被拦下的 F2P」是越界：
   166 唯一一次实测（解开 `assertRaises-lambda` 10 条）**全部落 ctx、
   F2P 仍 0**。⇒ 扩张判据形态的**候选池有 250 条，收益上界未知**。

3. **`ctx` 门 123 条是不需拍板就能动的工程缺口**（探针求不出值 61、
   参照实现上就挂 53），量级与 `form` 相当。⛔ 但别急着说它值钱：
   167 已证「三轮开门收益 0」是形态门（`reach=X` 110/120）上游的
   结构性必然。175 的「修 `locate_focus` cancel」本轮也得到独立佐证
   —— `out_of_reach` 那 3 例虽有 F2P 6 条，强制 focus 后真修复仍是 0。

**期望侧全量（⛔ 文件级全探针，132 文件 / 32701 原始探针）**：
`n_gold_unresolved 8172`（没解出值，可修）/ `n_gold_unjsonable 370`
（真不可 JSON，结构性）/ `n_gold_swapped 1291`（167 写反修复救回）。
采样对照 7927 / 370 / 1059。⛔ **与 459 条新增断言是两个口径，
不许把 8172:370 的比例套到 `unserializable` 门上**；167 说的
「39 条新增断言里真不可 JSON 0 条」与这里的 370 条不矛盾。

═══ 六、分寸与残留 ═══

- ⛔ 全程**没动 `aether/` 一个字节**，没扩张判据形态、没改产品探针；
  新口径默认走 `require_baseline()` fail-closed（174）。
- `downstream=unknown` 的行**不参与任何收益推断**；`reach` 仍是事后
  oracle；n=3 仓库 / 120 候选，结论不外推。
- 残留 ①：`9f4f31f` 未进 census —— 本轮复核 buggy/fixed 非空且不等
  （只差 1 个空行）、`select_commits` 的 src 正确、主循环三个 `continue`
  条件均不满足 ⇒ **来源仍未定位**，按「保留未知」记账。
- 残留 ②：`changed_lines` 两处写入（175）；③ `n_unjson` 恒 0（本轮发现）；
  ④ `unmatched` 4 条；⑤ CI 上骨架依赖型 C 组仍设计性 SKIP（成因非「需 PAT」，见 r214 订正）；
  ⑥ 166/167 的 boltons HEAD 零点未钉死。

═══ 七、下一步 ═══

「扩张判据形态（truthy / ∈ / ≠ / match=）」与「多步状态序列」仍属
**口径变更 ⇒ 需拍板**。本轮提供的拍板证据是：候选池 250 条、
唯一一次历史实测收益 0、下游未测、且形态门仍在下游等着。
⛔ 本轮**没有擅自开工，也没有据此宣布「扩张无用」**——那是把
「没测过」读成「测出来是 0」。

### 177. ⛔⛔ **抽取层门下游上界普查：254 条 unknown 变成 measured，但解开 truthy 门后端到端真修复仍是 0**（2026-11-06）

174 规则先验锚：`baseline_health=OK repos=3/3 diffs=0`。本轮**没动
`aether/` 一个字节**，没扩张判据形态，纯诊断取证。

═══ 一、要填的洞 ═══

176 留下 254 条 `downstream=unknown`（倒在抽取层门，下游从未测过），
并写明「没测过 ≠ 测出 0」。本轮把它变成 **measured**，测的是一条
**与判据形态无关的严格必要条件**：

    探针 `call` 在 buggy / fixed 两侧求值结果相同
      ⇒ 任何形态的判据（expect / truthy / ∈ / ≠ / match= / raises）
        都不可能区分两版 ⇒ 永远不可能 F2P

⛔⛔ **这给出的是收益上界，不是收益**。`diff` 后面还压着三验、
判据形态、定位门、形态门（`reach`）、合成层。

═══ 二、两本账分开（⛔ 不许合并成一张分布表）═══

| 账 | 条数 | 处理 |
|---|---:|---|
| 主账（产品已抽出 `call`） | **135** | 真跑同源 `run_all` 两侧求值 |
| form 门（产品**没有**探针表达式） | **119** | 一律 `unmeasurable`，不跑沙箱 |

⛔⛔ 第一版曾拿产品 `_iter_all_probes` 的原始 `expr`
（`self.assertTrue(stream._rolled)`）跑沙箱，7/7 全 `no_result_both`
—— 那是**构造必然**（原始 expr 依赖测试函数里的 `self` / 局部变量，
没经 `resolve_probe` 加工），不是证据（第 122 条），且会重演 175
第一版「不同源尺子 ⇒ 结论反转」。⇒ 改掉，form 账只记硬事实：
**要测它的下游，必须先扩张判据形态（需拍板）**。

⛔ 为什么不重演 165 的 tuple / JSON 假 F2P：`run_all` 不带 `expect`
⇒ 沙箱走 truthy 分支，比的是两侧 `got` 的 **repr**，不做 JSON 往返、
不与 `expect` 比较。fixed 侧跑两次做稳定性自检（172 教训），
`repr` 含内存地址一律剔为 `unstable`。

═══ 三、主账全量读数（135 条）═══

| verdict | 条数 | 含义 |
|---|---:|---|
| `no_result_both` | **94** | 两侧都求不出值 ⇒ ⛔ **保留未知**（含两侧都抛异常，`raises` 形态看不见），不参与排除/收益 |
| `same` | **22** | 两侧同值 ⇒ **结构性排除**：扩张判据形态也救不回来 |
| `diff` | **10** | 必要条件成立 ⇒ 上界候选，**不是收益** |
| `import_failed` | **9** | 装载层（boltons 2 / attrs 7）⇒ ⛔ 保留未知 |

抽查 evidence 确认 `no_result_both` 不是量具坏：
`NameError: name 'stream' is not defined` —— 探针依赖测试函数的
局部变量，正是 162–164 的上下文门。

按门：`unserializable 122 / tuple 6 / unstable 3 / unmatched 4`。
⛔⛔ **10 条 `diff` 全部 `reach=X`**（形态门在下游等着）；
按 175 八格：`no_f2p 7 / f2p_but_no_focus 2 / in_reach 1`。

═══ 四、决定性对照：解开 truthy 门 ═══

`run_all` 的 truthy 分支（`passed = bool(got)`）恰好等价于
「解开 truthy 判据形态」，**不改产品一个字节**即可测。
实测 `passed_fixed=True / passed_buggy=False` 的**真 F2P 判据 5 条**
（4 commit：`06f3181 / 073d234 / 37bb3ad / be5793a`），
⛔ 5 条**全部 `reach=X`**。这比 166 那次「解开 assertRaises-lambda
10 条全落 ctx、F2P 仍 0」更进一步：这次**真的拿到了 F2P 判据**。

再把这 5 条判据真喂进 `synthesize_patch`（175 `--forced-focus` 同类
诊断，`diagnostic_only=True`，判据来自产品自己的 `call` + 现有
truthy 形态，**不是手写 oracle** ⇒ 不触发 171 的 `oracle_bad` 闸）：

| sha | n_tests | gate | 161 口径 |
|---|---:|---|---|
| `37bb3ad` | 1 | `S3_no_gain` | `no_fix` |
| `be5793a` | 1 | `S3_no_gain` | `no_fix` |
| `073d234` | 2 | `S3_no_gain` | `no_fix` |
| `06f3181` | 1 | `S5_full / full_pass=True` | **`elsewhere`** |

⛔⛔ **真修复 0**（3 `no_fix` + 1 `elsewhere`）。`06f3181` 虽
`full_pass=True`，机器改的 2 行不是人类那 10 行 ⇒ 按 161 口径是
**绕开**，与 175 的 `4aa77cd` 同类。4 个 commit 都真跑了候选
（21–56 个），不是空跑。

⇒ **「扩张判据形态」在全自动路径下的收益，本轮实测仍被形态门
吞掉**。这与 172（时间参数化）、175（修 `locate_focus`）同类。

═══ 五、量具与反证 ═══

- ⛔ **零命中先证查询能命中**（第 133 条）：契约 C4 用真实沙箱
  正例证明已知 F2P 探针判 `diff`、恒真常量判 `same`；
  B0 系列再用离线合成正例覆盖六格。
- 契约 **61 项全绿、0 skip**，B 组 25 条离线注入反证（篡改 call、
  地址噪声、稳定性、双空不许读成排除、口径签名缺键、默认路径
  行为级验锚）。
- 一次**真红**：B9f 抓到 `truthy_f2p(a1=None, …)` 因
  `not bool(b.passed)` 恰好成立而把「缺结果」写成 F2P ⇒ 修成
  fail-closed 后重跑全量，**读数一字不变**。
- 一次 import 错：`changed_lines` 在 `probe_auto_unlock.py:68`
  （不在 `probe_alias_demote`）⇒ 合成层诊断首跑 ImportError，
  修正后重跑。
- 存档写 6 个相关源码 sha256 + 口径签名（补 174 锚只钉
  `select_commits` 的洞）；契约 A2/A27 钉死「存档 hash == 磁盘」。

═══ 六、分寸与残留 ═══

- ⛔ 全程**没动 `aether/`**、没扩张判据形态、没改产品探针；
  新口径默认 `require_baseline()` fail-closed（174 规则第三次实战）。
- ⛔ `no_result_both` / `import_failed` 共 103 条**保留未知**；
  form 账 119 条**不可测**。合起来 222 条仍未知
  ⇒ **不许宣布「扩张判据形态无用」**。本轮的结论只是
  「在能测的 135 条里，解开 truthy 门后端到端真修复为 0」。
- ⛔ `diff` 是必要条件上界；`reach` 是事后 oracle，不能当 predictor；
  truthy 合成对照是**诊断读数，不算修复**（等于替它开了门）。
  n=3 仓库 / 120 候选，不外推。
- ⛔ 166/167 的 boltons HEAD 零点未钉死（176 残留⑥）仍在；
  `9f4f31f` 未进 census、`changed_lines` 两处写入、`n_unjson` 恒 0、
  CI C 组 SKIP 均未动。

═══ 七、下一步 ═══

给拍板的证据已补齐：**254 条里能测的 135 条 → 22 条结构性排除、
10 条必要条件成立但全 `reach=X`、5 条真 F2P 判据端到端真修复 0、
222 条仍未知**。
⛔ 「扩张判据形态（truthy / ∈ / ≠ / match=）」「多步状态序列普查」
「CI 先 bootstrap 再跑 H 组」仍属口径变更，**需你拍板**。
本轮**没有擅自开工，也没有据此宣布扩张无用**。

**新设施**：`scripts/probe_extract_downstream.py`（含
`--truthy-synth` 诊断）、`scripts/extract_downstream.json`、
`scripts/truthy_synth.json`、
`tests/contract_extract_downstream_test.py`（61 项）。

═══ 八、全量验收的 1 次真红（收尾记录）═══

首次 `aether check --json -j 2`：**108 份契约 / 110 次执行
= 109 pass / 1 fail**。红的不是新契约本身，而是既有
`contract_static_hygiene_test.py` B3「所有 `noqa` 必须带具体码」：
全仓 615 条里唯一一条裸 `noqa` 出在本轮新契约第 352 行的函数内
动态 import 上（上一轮随手加的抑制；E402 对该位置本就不成立）。
修法 = **直接删掉抑制**，而不是编一个具体码糊过闸
（`select_commits` / `run_all` / `_git` 在 C4 中均真实使用）。
⛔ 抓到它的是**既有闸、不是本轮自写的反证** ⇒ 恰好证明这份闸有牙；
删掉后单跑两份契约转绿，再重跑全量。

### 178. ⛔⛔ **94 条「无结果」的结构化归因：94/94 两侧真的都抛异常，但「补上下文」不是一件事**（2026-11-06）

174 规则先验锚：`baseline_health=OK repos=3/3 diffs=0`。本轮**没动
`aether/` 一个字节**，没扩张判据形态、没改 176 的存档口径，纯诊断取证。

═══ 一、要填的洞 ═══

177 把 254 条 `downstream=unknown` 中 135 条测出必要条件上界，但主账里
**94 条 `no_result_both` 连「为什么没结果」都没记账**：存档里
`sandbox_verdict / got_buggy / got_fixed` 全是 `None`。根因是
`probe_context_gate.run_all` 在异常时丢掉 `evidence`、只留 `got=None`；
README 177 里那句 `NameError: stream is not defined` 只是抽查观察，
不是结构化读数 ⇒ 「上下文门」至今仍是一个大格。

═══ 二、两本账（⛔ 不许合并成一个布尔）═══

| 账 | 口径 | 来源 |
|---|---|---|
| ① 静态归因账 | 自由变量的**出身**分类，每条恰好一格 | 产品同源 `_iter_all_probes` / `collect_bindings` + AST |
| ② 运行时硬证据账 | 两侧 `why` + evidence 原文 | `aether.environment.run_in_sandbox` 本身 |

⛔ ② 一律取**产出方写死的 `why`**（`environment.py:302` 明令不许解析
evidence 文案猜分类）；evidence 只做留痕与计数，不参与分类。
⛔ 主格是「出身」，**不是「运行时失败原因」**，两本账交叉表单独报。

先做便宜对照（172/175 纪律）取 5 种形态，确认尺子能分格：
`stream.getvalue()`（with-as）、`Stats(data)`（产品内联过但残留循环变量）、
`typing.List[int]`（import 名）、`...slice(start, stop, step)`（3 个循环变量）、
`i`（裸循环变量）。

═══ 三、全量读数（94 条）═══

**运行时账封闭**：`sandbox_pair = both_raise 94/94`，
`why_fixed / why_buggy` 全 `raise`，evidence 无一条为空
⇒ 177 的「两侧都无结果」第一次有硬证据，不是推测。

**静态主格**（94 条，其中 5 条是量具格）：

| 主格 | 条数 | 真实缺失名样例 |
|---|---:|---|
| `unbound` | 23 | `n` / `m` / `A`（测试函数内定义的类） |
| `imported_name` | 22 | `typing` 12 / `copy` / `Fraction` / `pickle` |
| `loop_var` | 17 | `i` / `start` / `stop` / `step` |
| `param_or_fixture` | 13 | `cmp` 7 / `args` 7 |
| `with_binding` | 6 | `e` 4 / `stream` 2 |
| `ambiguous_rhs` | 4 | `roundtripped` / `dates` |
| `self_attr` | 4 | `self` 3 / `cls` 1 |
| `unparseable`（量具格） | 5 | `SyntaxError: '(' was never closed` |

⛔ **可归因分母是 89 条**（94 − 5 截断）。**`inlinable_rhs = 0`**
⇒ 产品内联器能做的都做完了，剩下的名字**本来就不在**
`collect_bindings` 里。

正交账 `inline_state`：`none 43 / partial 42 / unknown 4 /
unparseable 5`。`partial 42` 说明产品内联过但残留自由变量——
根因不是 `resolve_probe` 的 bug，而是残留名字本就没有绑定。

═══ 四、5 条截断是构造必然，不是上下文门 ═══

5 条 `unparseable` 的 `call` 长度**全部恰好 240**，尾部被切断
⇒ 176 的 `"call": (r.get("call") or "")[:240]` 把表达式截断了；
9 条 `probe_index miss` 同源于 `stmt` 被截断。按第 83 条
**不擅自改上游尺子**（改了会让 166/176/177 的历史读数不可比），
只如实记为残留。

═══ 五、出身格 ≠ 失败原因（2 条例外）═══

22 条 `imported_name` 里 20 条真缺名，但 2 条不是：
- `93185b2` `next(daterange(date.today(), date.today()))` → `StopIteration`
  （`date` / `daterange` 在沙箱里其实可解析）；
- `f560500` `Attribute(...)` → `AttributeError: 'function' object has no
  attribute 'Factory'`（`attr` 被同名对象遮蔽）。

⇒ 静态格只说「名字从哪来」，不能读成「22 条因 import 未装载而失败」。
契约 C5 用**精确计数 20/1/1** 钉死，C8 逐条点名这两个 sha，
不许用 `all(...)` 把两本账糊成全等。

═══ 六、结论与分寸 ═══

89 条可归因里 **67 条落在测试函数局部作用域**（self / fixture /
循环变量 / with-as / 同名多 rhs / 测试内定义的类），这是
`probe_context_gate.py:38-45` 四条自限**明确排除**的对象；
另 22 条含 import 出身名（其中 20 条真缺名）。
⇒ **「修内联器」不是修 bug，是放宽自限的产品口径变更**，需拍板；
而且 `inlinable_rhs=0` 说明现有口径内没有「能修却没修」的漏网。

⛔⛔ **只报归因、不报收益**：后面还压着三验 / 判据形态 / 定位门 /
形态门 / 合成层，177 已证 10 条 `diff` 全 `reach=X`。
⛔ 177 的「222 条仍未知」中，本轮把 94 条变成 **measured 的归因**，
**仍有 128 条未知**（9 `import_failed` + 119 form 不可测）
⇒ **不许宣布「扩张判据形态无用」**，也不许宣布「补上下文就能救」。

═══ 七、拍板边界（未开工）═══

「扩张判据形态（truthy / ∈ / ≠ / match=）」「多步状态序列普查」
「CI 先 bootstrap 再跑 H 组」「放宽内联器自限」仍属口径变更，
**需你拍板**。本轮没有擅自开工。

**新设施**：`scripts/probe_no_result_attribution.py`（`--no-sandbox`
仅供离线反证）、`scripts/no_result_attribution.json`、
`tests/contract_no_result_attribution_test.py`（75 项：A 组 24 条钉死读数、
B 组 43 条离线反证、C 组 8 条本机与真实沙箱正例）。存档写 8 个源码
sha256 口径签名（含尺子自身，补 174 只钉 `select_commits` 的洞）。

═══ 八、首次全量验收的 2 次 timeout：环境性假失败，不是逻辑红 ═══

首次 `aether check --json -j 2`：`109 份契约 / 111 次执行
= 109 pass + 2 timeout`，`ok=False / exit_code=1`，`subset/empty/
all_skipped=False`，`undeclared_modes=[]`，stderr 0 字节。
**红的只有既有 `contract_evolution_test.py` 的 default 与 e2e**，
两次都记「超过 600s 未结束」；本轮新增的
`contract_no_result_attribution_test.py` 是 pass。

⛔ 与 r98 的「静态卫生 B3 裸 noqa」不同，这次**没有一行判据失败**。
前后同源耗时对拍（同一份 `check.py`、同一 `-j 2`、同一批机器）：

| 契约 / mode | r98-2 | r99 首次 |
|---|---:|---:|
| `contract_evolution_test.py` default | 85.75s pass | 1467.54s timeout |
| 同 e2e | 81.52s pass | 1467.41s timeout |
| `contract_criteria_gate_census_test.py` | 149.86s | 280.73s |
| `contract_autonomy_test.py` | 100.43s | 215.40s |
| `contract_archive_test.py` | 85.32s | 186.78s |

**整份全量普遍慢约 2 倍**，不是某一格单独变慢。验收期间本机
15 分钟 load average **16.95**（收尾时回落到 3.82），且 V6 生产
`run.py --bench` 周期性短跑在整段窗口里 PID 轮换了 3 次。

**判别实验（不加任何并发）**：单跑 `contract_evolution_test.py`
default **rc=0 / 90s**、e2e **rc=0 / 94s**，两份全绿、零 FAIL，
与 r98-2 的 85.75s / 81.52s 同一量级 ⇒ 契约逻辑没坏，是**并发资源
竞争把墙钟放大到超过 600s**。

⛔ 编排侧根因（`check.py:371-395`）：分段调度只把声明
`EXCLUSIVE = True` 的测量型契约（`contract_ops_test` /
`contract_streaming_test`，见 `check.py:277-286` 的历史实测）放进
独占段；`contract_evolution_test.py` **未声明**，它的两个 mode
都落在 `-j 2` 并发段，与自身另一 mode 及其它契约争抢 CPU。

⛔⛔ **处置分寸（三条都不做）**：
① **不提 timeout** —— `check.py:286` 已写死「不能靠提 timeout 糊过去，
那会把失效藏进十分钟里」；
② **不擅自给既有契约加 `EXCLUSIVE`** —— 那是改验收编排口径，
会让后续所有读数与历史不可比，属需拍板项；
③ **不改 `aether/` 或任何既有契约一个字节**。
⇒ 按 r98 先例 **原参数重跑全量**，只有拿到 `ok=True` 且零
fail/timeout/error 的全绿读数才提交；若重跑仍超时，**不提交**，
把「本机全量验收在当前负载下不稳定」作为问题上报，而不是放宽判据。
（结果：重跑 `111/111` 全绿、两份契约 `159.76s / 158.29s` pass，
`40e7cc3` 已推送；`-j 1` 预案未启用。）

### 179. ⛔⛔ **119 条 form 账的「判据形态需求」：最大格 `is 27` 不在已宣布的四种形态里**（2026-11-07）

═══ 一、起点：178 之后最大的一块未知 ═══

178 把主账 94 条 `no_result_both` 变成 measured 归因，但**仍有 128 条未知**
= `9 import_failed` + **119 form 账**。这 119 条正是拍板项 ①
「扩张判据形态（`truthy / ∈ / ≠ / match=`）」要面对的对象，而 176 只统计到
`form_attrs`（断言方法名）这一层，**没有「需要哪种判据形态」的细分**。
⇒ 本轮**纯静态描述性分类**，把这块从「形态未描述」推进到「形态已知」，
为拍板补证据。⛔ **不跑沙箱、不产出判据、不报收益、不改 `aether/`**。

═══ 二、尺子：分母只认产品的 `mapped=False` ═══

⛔ 产品 `aether/extract.py:140` 已把 `_iter_all_probes` 的 `mapped=False`
钉成「**要不要扩张判据形态的唯一依据**」（第 149 条规则），且形态只在
`_UNITTEST_SAME` / `_bare_assert_parts` 定义一次。按 175 教训**不另写第二把
尺子**：分母与原始 `expr` 全部取自 177 的 `probe_index`（内部调产品
`_iter_all_probes`），并与 177 存档 `expr` **逐字对拍**。
分类只是给拒收集合贴**描述性标签**，不回写 `mapped`、不改变任何一条判据
能不能进来。`SHAPES` 是**封闭 19 格**（14 实格 + 5 量具格），出现集合外的格
⇒ fail-closed 报错，不许为迁就读数临时新增（166 纪律）。

═══ 三、全量读数（119 条）═══

**分母可靠**：`119/119` 同源 `expr` 零 mismatch、`probe_index` 零 miss、
`119/119` 确为 `mapped=False`；量具格 **0**；`baseline_health=OK 3/3 diffs=0`。
分出 **13 个实格**（三仓库 attrs 60 / more-itertools 34 / boltons 25）：

| 需要的形态 | 条数 | 例子 |
|---|---:|---|
| `is` | **27** | `OMD().popall('', None) is None` |
| `truthy` | 25 | `self.assertTrue(stream._rolled)` |
| `in` | 18 | `'fileutils.py' in basenames` |
| `chained_compare` | **15** | `f(21) == f_copy(21) == 42` |
| `order` / `multiset` / `ne` | 6 / 6 / 6 | `cab <= complement('a')` |
| `is_not` / `not_in` | 5 / 4 | `self.assertIsNot(prefix[0], ...)` |
| `raises_match` / `not_expr` | 3 / 2 | `pytest.raises(..., match='...')` |
| `isinstance` / `raises_other` | 1 / 1 | |

⛔ **两本账正交**：177 判这 119 条一律 `unmeasurable`（不同源、不跑沙箱）
**没有被推翻**；存档每行都保留 `verdict_177=unmeasurable`，179 只加一列
`shape`。`reach` 交叉 `X 116 / L2 3`、`v175` 交叉如实记账，但 `reach` 是
**事后 oracle，不能当 predictor**。

═══ 四、对拍板项 ① 的意义：只报形态，不报收益 ═══

按**字面**把 13 格对应到已宣布要扩张的四种形态：
`truthy 25` / `∈ 22`（`in 18 + not_in 4`）/ `≠ 6` / `match= 3`
⇒ **合计 56 / 119**；其余 **63 条**是
`is 27 / chained_compare 15 / order 6 / multiset 6 / is_not 5 /
not_expr 2 / isinstance 1 / raises_other 1`。

⛔⛔ **最大格 `is 27` 与 `chained_compare 15` 都不在这四种形态里**：
产品 `_bare_assert_parts` 只认 `a == b` 且 `len(test.ops) == 1`，
所以恒等比较与链式比较是**独立的两种扩张**，不在原四项清单内。
⇒ 拍板 ① 若只批四种形态，其覆盖面本来就不完整；这是**形态分布**，
不是「扩张能救几条」。

⛔ **绝不读成收益**：116/119 的 `reach=X` 是事后 oracle（要看 fixed 源码），
177 已证主账 10 条 `diff` 全 `reach=X`、解开 truthy 门拿到 5 条真 F2P 判据
却端到端真修复 0。本轮**没有**测下游、没有跑沙箱、没有喂合成层。

═══ 五、量具坑：`raises` 的 `expr` 是语句，不是表达式 ═══

4 条 `raises` 的 `expr` 是 `fd |= fd` / `frozen.x = 2` / `del frozen.x` /
`raise MyException()` —— 是 `with` 块**内部语句**；`match=` 在整条 `stmt`
的 `with pytest.raises(..., match=...)` 头里。第一版用
`ast.parse(expr, mode='eval')` 把前两条误判成 `unparseable`；改用 exec 模式
解析语句 + `has_match_kw(stmt)` 后，4 条正确落到
`raises_match 3 / raises_other 1`，量具格归零。

═══ 六、契约与注入反证 ═══

`tests/contract_form_shape_attribution_test.py` **69 项全绿 0 skip**
（A 组 23 条钉死全量读数与同源性、B 组 38 条离线反证、C 组 8 条本机健康
与真实正例，含「每种实格都能在真实读数里命中」，第 133 条）。
⛔ 跨轮规则「**契约首次全绿 ⇒ 必须注入反证**」已执行：在 `/tmp` 与内存里
注入三起事故，全部按预期转红 —— 篡改 `is 27→999` ⇒ `A3` 红；
把 `shape_of` 替身成恒真 ⇒ **26 项**红（含 `B27`）；
去掉 `require_baseline()` ⇒ `B33` 红。⇒ 闸有牙，V6 未被改动。
真 3.9（3.9.6）ast.parse 两个新文件通过；静态卫生 `629 条 noqa / 裸 0`。

═══ 七、分寸与拍板边界（未开工）═══

⛔ 128 条未知的**性质变了、条数不是简单减法**：119 条从「形态未描述」变成
「形态已描述、下游仍 `unmeasurable`」；`9 import_failed` 未动。
⇒ **不许宣布「扩张判据形态无用」**，也不许宣布「扩张有效」。
① 扩张判据形态（现在多了形态分布证据，但仍属口径变更）② 多步状态序列普查
③ CI 先 `bootstrap` 再跑 H 组 ④ 放宽内联器自限 —— **四项均需你拍板**，
本轮没有擅自开工。

**新设施**：`scripts/probe_form_shape_attribution.py`（`--no-baseline-gate`
仅供离线反证）、`scripts/form_shape_attribution.json`、
`tests/contract_form_shape_attribution_test.py`（69 项）。
存档写 8 个源码 sha256 口径签名（含尺子自身，补 174 只钉 `select_commits` 的洞）。

---

### 180. ⛔⛔ **9 条 `import_failed` 的运行时归因：8 条是沙箱安全边界正确拒收、1 条是题源年代错配**（2026-11-07）

═══ 一、起点：254 条 `unknown` 的最后一格 ═══

177 把 254 条抽取层门的下游分成两本账：主账 135 条真跑、form 账 119 条
`unmeasurable`。178 把主账里 94 条 `no_result_both` 变成 measured，179 把
form 账 119 条从「形态未描述」变成「形态已描述、下游仍 unmeasurable」。
**剩下的只有主账 9 条 `import_failed`**——它们连「为什么没结果」都没被记账：
存档里 `sandbox_verdict` / `got_buggy` / `got_fixed` 全是 `None`，
`downstream` 一律 `unknown`。

177 的判定来自 `probe_extract_downstream.py:380-388`：

```python
broke = any("__import_error__" in (x or {}) for x in (r1, r2, rb))
...
v = "import_failed" if broke else classify(...)
```

而 `probe_context_gate.run_all` 一见到 `ExecResult.import_error` 就直接返回
`{"__import_error__": err[:200]}` ⇒ **一个 commit 的所有探针连坐**，逐条
`got` 被写成 `None`。⇒ 这 9 条不是「探针求值失败」，是 **fixed / buggy 源码
根本没装起来**，探针一次都没执行。

═══ 二、⛔ 量具坑：只看前 220 字符会把归因带反 ═══

便宜对照第一版把 `import_error` 截到 220 字符，看到的**全是 traceback 开头**
（`File "runner.py", line 192, in <module>`），六组读数一模一样 ⇒ 差点得出
「同一个原因」的恒真表。改成取**最后一个非空行**之后立刻分出三类。
⛔ 归因必须看异常末行，不许拿 traceback 前缀推断。

═══ 三、全量读数（6 sha / 9 条，两侧真跑）═══

| 主格 | 条数 | detail | 运行时末行（观察） |
|---|---:|---|---|
| `sandbox_deny` | 8 | `ctypes 7` / `fcntl 1` | `PermissionError: V6_SANDBOX_DENY:import:<mod>` |
| `stdlib_incompat` | 1 | `collections.MutableSet` | `ImportError: cannot import name 'MutableSet' from 'collections'` |

- `9/9 both_import`（fixed 与 buggy **两侧**都装不起来）、`9/9` 两侧分类一致；
  `n_skipped=0`、`n_other_unknown=0`、基线 `OK 3/3 diffs=0`。
- `by_repo`：attrs **7** / boltons **2**；176 门交叉 `unserializable 5 / unmatched 4`；
  `reach` 全 **X**（⛔ 事后 oracle，只交叉、不当 predictor）。
- 词表**同源**：deny 名单取产品 `aether/environment.py:470`
  `_AUDIT_DENY_MODULES`（runner 的 `_hook` 就是拿它抛错）；stdlib 名单取
  `sys.stdlib_module_names`。**不另抄第二把尺子**；词表外末行一律
  `other_unknown`（fail-closed 保留未知）。

═══ 四、性质改写：不是「装载门没开」 ═══

164 曾记载整包装载把 attrs 从 8% 开到 **25/25**，本轮却在 40-commit
全集里遇到 4 个 attrs sha 装不起来——**不是回退，也不是样本偏差**：

- 其中 7 条（4 个 sha）的 `attr/_compat.py:95 import_ctypes` 触发
  `V6_SANDBOX_DENY:import:ctypes`；boltons 1 条触发 `fcntl`——164 明确写过
  「boltons 唯一的失败是 `fcntl` 被 deny-modules 拦（**正确的拒收**），前后同一条」。
  ⇒ **8/9 是隔离边界按设计主动拒收**，不是产品缺陷。
- 剩下 1 条 `collections.MutableSet` 是 Python **3.13 已移除**的旧 stdlib 名
  ⇒ **题源年代与解释器错配**，同样不是产品能力问题。

⇒ 「修装载就能救这 9 条」不成立；它们也**不属于** 162–164 的装载门缺口。

═══ 五、254 条账目闭合（可复算等式） ═══

```
主账 135 = no_result_both 94 + same 22 + diff 10 + import_failed 9 + unstable 0
254      = 主账 135 + form 账 119
178 rows 94 == no_result_both 94 ｜ 179 rows 119 == form 119 ｜ 180 rows 9 == import_failed 9
178 ∩ 179 = 0
```

六个等式全部 `true`，`closure` 逐条落盘，契约 A9.1–A9.6 各钉一条
（⛔ 不合并成单一布尔）。

═══ 六、⛔ 观察 / 分类 / 未知：三条不许越界的分寸 ═══

1. **观察**：`evidence_tail` 是产出方 `ExecResult.import_error` 的运行时末行。
2. **分类**：`main_gate` 只做同源词表的可复算归类，词表外 `other_unknown`。
3. **未知**：9 条 `downstream` 恒 `unknown`。⛔ **本轮没有跑「放宽
   deny-modules」的对照** —— 那会削弱沙箱隔离边界，属显式人工审批节点 /
   产品口径变更。⇒ 「放宽后能测几条」是**推断**、不是观察，绝不写成结论；
   「8 条 deny 命中」也不许读成「产品缺陷」。

⇒ 128 条未知里，**9 条性质变为「结构性不可测（安全边界 / 题源年代）」**，
**119 条仍是「形态已描述、下游 unmeasurable」**。⛔ 177 的 `unmeasurable`
没被推翻；**既不宣布扩张判据形态无用，也不宣布扩张有效**；
没测过 ≠ 测出 0。

═══ 七、契约与反证 ═══

`tests/contract_import_failure_attribution_test.py`：**58 项全绿 0 skip**。
A 组钉死读数与六个封闭性等式；B 组离线反证（词表外 fail-closed、
只认末行不许前缀冒充、恒真分类、篡改三条账、`pair_verdict` 四格、
AST 行为级断言「真的调了 `require_baseline` / `run_in_sandbox`」）；
C 组本机验锚 + **三个真实沙箱正例**（`import ctypes` 命中 deny、
`x = 1` 命中非 import 路径、`from collections import MutableSet` 命中
stdlib 错配）——第 133 条「零命中先证查询能命中」，且必须能命中反例。

按「首次全绿必须注入反证」，在 `/tmp` + 内存注入三起事故：篡改读数
（8→999）⇒ **恰好 A3 一项红**；分类函数恒真 ⇒ **B 组 11 项红**；
去掉验锚路径（脚本副本）⇒ **恰好 B26 一项红**。失败总数与预期清单一一
对应，V6 未被改动。真 3.9（3.9.6）语法通过，静态卫生
`640 条 noqa / 裸 0`。

═══ 八、拍板清单 ═══

① 扩张判据形态 ② 多步状态序列普查 ③ CI 先 `bootstrap` 再跑 H 组
④ 放宽内联器自限 —— 四项维持未开工。本轮**新增第 ⑤ 项**：
放宽 / 降级 deny-modules 隔离边界（⛔ 安全边界，需显式人工审批；
**本轮没有跑过、也没有证明它有效**）。五项均**需你拍板**，
本轮没有擅自开工，也没有据此宣布扩张无用。

**新设施**：`scripts/probe_import_failure_attribution.py`、
`scripts/import_failure_attribution.json`、
`tests/contract_import_failure_attribution_test.py`（58 项）。
存档写 10 个源码 sha256 口径签名（含尺子自身）。

---

### 181. ⛔⛔ **取证基线第三次被破坏：174 的锚与 bootstrap 第一次真跑到；但「实战拦截」没测到**（2026-11-10）

═══ 一、起点：有机制 ≠ 已跑到 ═══

174 建锚时写了 `require_baseline()` fail-closed 与 `bootstrap` 按钉死
sha 重建，并用 **19 项契约 / 9 条注入反证**验证它们有牙。但那时验证的
全是**离线构造的坏锚**：真实破坏来临时这套设施到底跑没跑到、
有没有按零点复原，从来没被观察过。

2026-11-10 00:01，三仓库 `.git` 骨架第三次被破坏。按 169 留下的规则
「每次普查先验锚并报读数」，一验就是红的：

```
baseline_health=UNHEALTHY  repos=0/3  diffs=3
  ⛔ boltons.path / more-itertools.path / attrs.path: .git/HEAD 缺失
```

⇒ **锚主动拒绝出读数，第一次在真实破坏下生效**；三次 `bootstrap` 也
第一次被真实触发。本轮是把这次事故做成端到端取证（纯只读，
**没改 `aether/`、没改 `realrepo_baseline.py`、没重建锚**）。

═══ 二、⛔⛔ 量具坑：我自己把 fail-closed 的实战窗口关掉了 ═══

发现破坏后立刻启动了三仓库 `bootstrap`，没有先在破坏态下跑一次
`require_baseline()` 并记下退出码。等想起来再抓，attrs 已复原：

```
REAL_BROKEN verify.ok = True   （窗口已关闭）
```

⇒ 存档里 `real_broken_require_baseline_exit` 恒 **`NOT_CAPTURED`**。
⛔ **绝不**把「离线坏锚反证 ⇒ `SystemExit(2)`」合并成
「这次事故里 fail-closed 实战拦截成功」。前者证明机制有牙，
后者需要事故当时的运行时读数，而它**没测到**。
事发时只观察到 `verify`（CLI）报 `UNHEALTHY 0/3`、恢复中途
`2/3`；这两条与「普查入口真的退出了」是三件不同的事。

**教训（跨轮）**：遇到真实事故，**先取运行时证据，再恢复**。
恢复动作会销毁现场；这次靠 `bootstrap` 把旧骨架 `mv` 到备份
（**不删**）才留下可复算物证。

═══ 三、三次破坏的对照（形态，不是归因）═══

| 轮次 | 时间 | 范围 | 骨架形态 |
|---|---|---|---|
| 169 | 10-29 | boltons 1 个 | `HEAD/config/index` 缺；objects pack 完好；工作区缺点文件 |
| 174 | 11-05 | 三个全坏 | `HEAD/config/index` 全缺；mi / attrs objects 全空；工作区 0 文件 |
| **181** | **11-10 00:01** | **三个全坏** | **`HEAD/config` 缺、`index` 仍在**；objects 全空（各剩 2 个占位）；工作区 0 文件 |

⛔ **破坏源仍未定位**（第三次）。00:0x 定点、目录骨架保留、只有
文件被清，像周期性清理，但**不猜**是系统 periodic / V6 任务 / 外部工具。
查过 crontab（本环境不允许）、`/etc/periodic/daily/`（不存在）、
全仓 V5/V6 代码（没有任何一处删 `/tmp/realrepo`）。
观察到「被破坏」，**没有**观察到「谁破坏的」。

═══ 四、全量读数（3 份物证 + 3 次重建 + 恢复态同源复算）═══

| 项 | 读数 |
|---|---|
| 真实破坏态骨架 | **3 份**（bootstrap `mv` 保留、未删） |
| 逐份喂产品同源 `verify_repo` | **3/3 `ok=False`**，全部点名 `.git/HEAD 缺失` |
| 破坏态封闭格 | `head_missing_early_exit 3 / other_diff 0 / healthy 0` |
| `bootstrap` | **3/3 `rc=0`**，各含 clone + 重建 + 旧骨架另存 |
| 重建 head | `4e5faa3 / 67fcf64 / 97f8d17`，**与锚逐字相同**（不是远端最新） |
| 恢复后 `verify` | **`OK repos=3/3 diffs=0`**，caliber 无漂移 |
| 逐仓库读数 | `n_commits 40`、`smoke 3/3`、`census 40/40 · 39/40 · 40/40` |
| 闸覆盖（AST 行为级） | **6/6** 尺子真调 `require_baseline()`、**6/6** 旁路默认关 |
| 旁路留痕 | **5/6**（见第五节） |
| 离线反证 | **4/4**（健康锚放行 / 坏 head / 坏路径 / 恒真 verify 放行） |
| 封闭等式 | **11/11 全 true** |

⛔ `verify_repo` 在 `.git/HEAD` 缺失时**第一条就早退** ⇒ objects、
head、`commit_shas` 等后续字段**没测过 ≠ 没问题**，存档逐条显式记下。

═══ 五、⛔ 首次真红是尺子口径错，不是迁就读数 ═══

第一版把「闸有牙」和「旁路可观测」合成一条等式，跑出 `closure 9/10`：
`probe_focus_census.py` 的 `bypass_marked=False`。查源码后判定：
它是 **173 时代**建的尺子，验锚是后来补的直接
`if not args.no_baseline_gate: require_baseline()`，**不落盘 `health`
读数通道**；另外五把才有 `health["diffs"] = ["BYPASS（仅反证）"]`。

⇒ **不是闸没牙**，是「旁路开过时读数里查不到」。按「两本账别合并成布尔」
拆成两条独立等式（6/6 与 5+1），重跑 `closure 11/11`。
⛔ 这个缺口是**真实的可观测性缺口**，本轮**只报不改**——改它属于
动既有普查尺子，不擅自开工。

═══ 六、⛔ 观察 / 反证 / 未知：不越界的分寸 ═══

1. **观察**：三份骨架形态、`verify_repo` 逐字段 diff、三次 `rc=0`、
   恢复后 `OK 3/3`、六把尺子的 AST 入口形态。
2. **离线反证**：坏 head / 坏路径 ⇒ `SystemExit(2)` 且 stderr 点名；
   恒真 `verify` ⇒ 放行（证明闸依赖真输出、不是恒真断言）。
   ⛔ 这些是**内存 / `/tmp` 构造的坏锚**，不是 11-10 那次事故的运行时读数。
3. **未知**：破坏源、`require_baseline()` 的真实退出码、早退后的
   后续字段、正式普查有没有人开过旁路、CI H 组仍 SKIP（需拍板 ③）。
4. **边界**：⛔ 存档是**快照不是可复跑普查**——破坏态骨架在系统临时
   目录，会被清理；契约 C 组缺失时**单列 SKIP，不读成通过**。
   ⛔ 只报设施是否真跑到、是否按零点复原、闸是否有牙，
   **不报真实任务域收益**。

═══ 七、契约与反证 ═══

`tests/contract_baseline_incident_test.py`：**56 项全绿 0 skip**。
A 组钉死快照读数、11 条封闭等式逐条钉（不合并成布尔）、
`NOT_CAPTURED` 与未知清单；B 组纯内存离线反证（篡改读数 / 恒真分类 /
AST 行为级「真的调了 `verify` / 真的 `raise SystemExit`」/ 两本账抹平 /
零命中先证查询能命中）；C 组本机验锚与易失骨架复算（缺失单列 SKIP）。

按「首次全绿必须注入反证」，在 `/tmp` + 内存注入三起事故：
篡改破坏态读数 `3→999` ⇒ **恰好 A5 一项红**；分类函数恒真 ⇒
**B4/B5 两项红**；把 `NOT_CAPTURED` 伪造成 `2` ⇒ **恰好 A21 一项红**；
基线无注入 `fail=0`。失败清单与预期一一对应，V6 未被改动。
真 3.9（3.9.6）`ast.parse` 两文件 OK，静态卫生裸 `noqa` 0。

═══ 八、拍板清单与边界 ═══

① 扩张判据形态 ② 多步状态序列普查 ③ CI 先 `bootstrap` 再跑 H 组
④ 放宽内联器自限 ⑤ 放宽 / 降级 deny-modules —— **五项维持未开工**；
第九节新增 **⑥ 验收扫描面覆盖 untracked**（改判据，同样需拍板）。
本轮**没有**改产品口径、没有跑任何「放宽」对照、没有动 `aether/`；
177 的 `unmeasurable`、179 的「119 条 form 下游未知」、
180 的「9 条结构性不可测」**都没被推翻**。
⛔ 既不宣布扩张判据形态无用，也不宣布有效；**没测过 ≠ 测出 0**。

**新设施**：`scripts/probe_baseline_incident.py`、
`scripts/baseline_incident.json`、
`tests/contract_baseline_incident_test.py`（56 项）。
存档写 5 个源码 sha256 口径签名（含尺子自身）。

═══ 九、⛔⛔ 首次全量验收真红 1 项：r101 的 113/113 全绿是「untracked 扫描面盲区」造成的假绿 ═══

首次 `aether check --json -j 2`：**112 份契约 / 114 次执行 /
113 pass / 1 fail / 0 skip / 0 timeout / 0 error**，25m51s。
唯一红项是 `contract_portability_test.py` 的 A1：

```
FAIL A1 ⛔ 跟踪文件里零真实家目录（44 → 0） 命中 4 处：
  scripts/import_failure_attribution.json:52 / :53 / :234 / :235
```

**根因分两层**（⛔ 不是本轮新文件的问题）：

1. **直接原因**：r101 存档把 3.13 的 `collections.MutableSet`
   运行时末行**逐字**写进 `evidence_tail`，末行括号里带解释器绝对路径
   `/Users/<本机用户名>/.workbuddy/binaries/python/versions/3.13.12/
   lib/python3.13/collections/__init__.py` ⇒ 4 处真实家目录。
2. **⛔⛔ 为什么 r101 全绿**：A1 的扫描面是 `git ls-files`
   （**只覆盖已跟踪文件**），而全量验收按纪律**跑在提交前**——
   那时 r101 新加的 4 个文件全是 `??`（untracked）⇒ A1 根本没看见。
   提交后变成 tracked，本轮才被扫到。⇒ r101 的 113/113 是
   **扫描面盲区造成的假绿**，不是「那时真的没有」。

**修法（不放宽判据、不改产品）**：A1 自己的反证 A2c 明确写了
「脱敏形式（省略号 / 尖括号占位）不命中 —— 历史读数可以保留」。
按这个**判据已经允许的形式**把 4 处路径改成 `/Users/…/lib/...`，
保留异常类型 / 模块名 / Python 版本 / 文件相对位置：

```
ImportError: cannot import name 'MutableSet' from 'collections'
  (/Users/…/lib/python3.13/collections/__init__.py)
```

⛔ 不是删读数、不是给存档开白名单、不是改 A1 正则。
影响面先查过：180 契约的分类只依赖 `MutableSet` /
`V6_SANDBOX_DENY:import:` 关键字，且有 `rows ↔ by_sha` 的
`evidence_tail` 逐字对拍 ⇒ 4 处同步改；**没有任何 caliber 引用这份
存档的 sha256**，改它不会破坏口径签名。

**验证**：`scan_text` 对脱敏后存档命中行 `[]`；
180 契约 **58 项全绿 0 skip**；`contract_portability_test.py` 全绿
（A2b 注入三条真实样式仍命中 3 行、A2c 脱敏仍零命中 ⇒ 判据有牙，
没被这次修复弄钝）。

**⛔ 仍未修的结构性盲区（本轮只报不改）**：
「全量验收跑在提交前」+「A1 只扫 tracked」⇒ **任何新引入的真实
家目录都要等下一轮才可能被抓到**。修它要改 A1 的扫描面
（把 untracked 也纳入）或调整验收与提交的先后，属**改判据 /
改验收口径**，需你拍板；本轮没动 `contract_portability_test.py`
一个字节，也没动 `aether/check.py`。
⇒ 拍板清单由 5 项增至 **6 项**（新增 ⑥：验收扫描面覆盖 untracked）。

按 r98 先例：README 只记「首次异常 + 修法 + 未修盲区」，
二次全绿读数写进 commit message。

---

### 182. ⛔⛔ **123 条 `ctx` 门的「门后第一格」：第一次在 buggy 侧真跑，现有 truthy 形态下真 F2P 判据 0 条 —— 但 0 不是「门没价值」**（2026-11-11）

═══ 一、起点：176 留下的那块「没测过」═══

176（README 7949）把 459 条 PR 新增断言逐条归到门，其中 **123 条落 `ctx`**
（`no_result 61 / unpassed_on_fixed 53 / gold_mismatch 9`），
并写下「`ctx` 门 123 条是不需拍板就能动的工程缺口」（8047）。
但它同时提醒别急着说它值钱，理由是 167 的「三轮开门收益 0」。

⛔⛔ 本轮先把这三个说法拆开，发现**没有一条真的测过这块**：

- 167 的三轮 = 164 装载 / 165 判据抽取 / 166 `form` 最大格
  `assertRaises`（README 7027–7031），**没有一轮开过 ctx**；167 的
  「结构性必然」是 commit 级 `reach=X` 归因（35/40），不是对 123 条
  逐条做开门对照。
- 176 的 `downstream=measured` 只表示「这行**跑到过沙箱三验**」，
  `downstream_of()` 把 `SAND_GATES` 一律标 measured；存档 123 行
  **没有任何 gain / f2p / fix / repair 字段**。
- 177 只处理 `downstream == "unknown"` 的 254 条
  （`probe_extract_downstream.py:305`），`ctx` 一条都没进主账。
- ⛔⛔ **最硬的洞**：`attribute_commit`（`probe_gate_attribution.py:139–151`）
  只在 **fixed 侧**做三验，`run_in_sandbox(buggy, sel_tests, ...)` 只对
  **过了三验**的 `sel_tests` 跑 ⇒ 这 123 条**从没在 buggy 侧跑过**。

⇒ 按「没测过 ≠ 测出 0」，本轮把这块从「没测过」推进到「测出来是多少」。
⛔ 这是**诊断读数**，不是修复，也没有动产品一个字节。

═══ 二、尺子：不许另写第二把 ═══

新设施 `scripts/probe_ctx_downstream.py`，`schema = ctx_downstream/v1`，
读数落 `scripts/ctx_downstream.json`。四条自律：

1. **分母只认 176 存档 `gate == "ctx"` 的 123 条**，并用产品自己的
   `attribute_commit` 重跑逐字对拍（对齐键 8 字段，`mismatch != 0`
   ⇒ `SystemExit(2)` fail-closed，不许出读数）。
2. ⛔ **不手写 oracle**：探针 `{"name", "call"}` **不带 `expect`**，
   走产品 `aether/environment.py:299` 的 `ok = bool(got)` truthy 分支；
   `call` 取 `attribute_commit` 的**未截断**值（176 存档 `call[:240]`
   是已知残留⑦）。⇒ 不触发 171 的 `oracle_bad` 闸，也不属于
   「扩张判据形态」。
3. **不另写第二把尺子**（175 教训）：沙箱用
   `aether.environment.run_in_sandbox` 本身，分类只看**产出方写死的
   `why` / `passed`**，不解析 `evidence` 文案猜分类（178 教训）。
4. **两本账分开**（181 教训）：176 的 `verdict3` 与本轮 `pair_verdict`
   只做交叉表，绝不合并成一个布尔；`reach = X/L2` 是事后 oracle，
   只记账、不当 predictor。

fixed 侧跑两次做稳定性自检；`f2p_criterion` 照抄 177 `truthy_f2p`
的 fail-closed（缺结果 / 异常 / import / 不稳定一律 False）。

═══ 三、便宜对照（172/175 纪律）═══

动全量前先用 4 个 commit（`4e5faa3 / eb65901 / ddbbea2 / 1f627dd`）
验证尺子有牙且同源：

- `28 条 ctx` 与 176 存档 **13 字段逐字对拍 `mismatch=0`**；
- 三格都非空（`no_result 18 / unpassed_on_fixed 9 / gold_mismatch 1`）；
- 篡改 `sandbox_verdict` / `call` / 删一行 ⇒ 对拍分别 `2 / 2 / 1` 翻红；
- 恒真判据 `always_equal` 在篡改下仍「绿」⇒ 排除；
- `caliber` 与磁盘零差异，篡改一个 hash ⇒ 恰好抓到
  `aether/environment.py`。

═══ 四、全量读数（120 commit / 123 条 / 0 跳过 / 4m02s）═══

| 账 | 读数 |
|---|---|
| 分母 | `saved_ctx 123 = live_ctx 123`，`align_mismatch = 0` |
| 176 三验裁决 `verdict3` | `no_result 61 / unpassed_on_fixed 53 / gold_mismatch 9`（逐字同源） |
| 本轮两侧运行时 `pair_verdict` | **`both_raise 86 / mixed_raise 14 / not_raise 23`** |
| `f2p_criterion` | **0** |
| `fixed_unstable` | 0 |
| 三仓库 | boltons 52 / attrs 37 / more-itertools 34 |
| `reach`（事后 oracle） | `X 121 / L2 2` |

交叉表（两本账，**不合并**）：`no_result/both_raise 61`、
`unpassed_on_fixed/both_raise 25`、`unpassed_on_fixed/mixed_raise 12`、
`unpassed_on_fixed/not_raise 16`、`gold_mismatch/mixed_raise 2`、
`gold_mismatch/not_raise 7`。

⛔⛔ **0 的结构原因**（不是「没跑到」）：`why` 全表
`fixed = raise 86 / mismatch 25 / behavior 12`、
`buggy = raise 100 / mismatch 12 / behavior 11`，
123/123 都有 `why` 与 `evidence`；其中 **23 条两侧都求值成功**，
它们的 `passed_fixed × passed_buggy` 是
`(False,False) 12 / (True,True) 10 / (False,True) 1`
⇒ **一条 `(True,False)` 都没有**，甚至有 1 条反向。
其余 100 条至少一侧抛异常（探针自由变量问题，与 178 同类）。
⇒ 现有 truthy 形态下，这 123 条给不出真 F2P 判据。

═══ 五、⛔ 零命中先证查询能命中（第 24 / 133 条）═══

`f2p_criterion` 恒 0 先怀疑量具。用 176 里**已知 `F2P` 的 45 条**
（取 6 个 commit / 23 条实跑）喂**同一把尺子**：
⇒ **`truthy_f2p_hits = 2 / 23`，`POSITIVE_CONTROL_OK = True`**。
契约 C 组把 `5eb6cc0` 固化成真实沙箱正例，要求 `hits > 0`、
且 `hits < n`（判据不是恒真）、同侧不许判 F2P。

⛔ 命中率低不是量具坏，是 177 已写明的分寸：
**truthy 只看真假、看不出值本身，它只是 `diff` 的一个子集**。
⇒ 本轮的 0 只是「**现有 truthy 判据形态下**这 123 条给不出 F2P 判据」，
不是「这 123 条不可能有鉴别力」。

═══ 六、分寸：哪些话本轮不许说 ═══

- ⛔ **不许宣布「扩张判据形态无用」**（177/179 纪律）。本轮没扩张任何
  形态、没放宽内联器（拍板 ④）、没喂 `synthesize_patch`、没改
  `aether/` 一个字节，也没动 176 标为「不需拍板」的 ctx 工程缺口本身。
- ⛔ **`f2p_criterion` 是判据条数，不是收益、不是修复**；
  `reach` 只记账不当 predictor；`elsewhere` 不算修复（161）。
- ⛔ **两本账不许合并**：`verdict3`（fixed 侧三验）与
  `pair_verdict`（两侧 truthy 运行时）是**两把不同尺子** ——
  23 条 `not_raise` **不等于**「三验过了」。
- ⛔ 本轮结论只在 **120 commit / 3 仓库 / 现有 truthy 形态**下成立，
  不外推。177 的 `unmeasurable`（119 条 form）、179 的「119 条 form
  下游未知」、180 的 9 条结构性不可测**均未被推翻**。

═══ 七、契约与反证 ═══

`tests/contract_ctx_downstream_test.py`：**67 项全绿 0 skip**。
A 组钉死 123 条读数与 9 条封闭等式（含 caliber 与磁盘逐字一致、
「改尺子必须重跑普查」）；B 组纯内存注入（分格 / fail-closed /
恒真恒假 / 篡改读数 / 两本账抹平 / AST 行为级确认探针不带 `expect`）；
C 组才碰本机锚与真实沙箱正例。

⛔ **首次全绿必须注入反证**（181 教训）：`/tmp/r103_falsify.py`
七起注入全部按预期翻红 —— `n_f2p 0→5` ⇒ 恰好 A7；
抹平 `by_pair` ⇒ 恰好 A5；篡改 caliber ⇒ 恰好 A18；删一行 ⇒ A2；
恒真分类 ⇒ B1 多项 + B10；恒假判据 ⇒ B2.01/B3/B9；
「改尺子未重跑普查」⇒ 恰好 A18。基线无注入 `fail=0`。

真 3.9（3.9.6）`ast.parse(feature_version=(3,9))` 两份新 `.py` OK；
裸 `noqa` 0；`diff --check` rc=0；
⛔ **按 181 教训主动用 `scan_text()` 扫三个新文件 ⇒ 零命中**，
避免 r101 那种「untracked ⇒ tracked-only 闸假绿」重演。

═══ 八、拍板清单：6 项维持未开工 ═══

① 扩张判据形态 ② 多步状态序列普查 ③ CI 先 `bootstrap` 再跑 H 组
④ 放宽内联器四条自限 ⑤ 放宽 / 降级 deny-modules（安全边界）
⑥ 验收扫描面覆盖 untracked —— **6 项一律未开工**。

本轮与 ④ 的关系要说清：100 条至少一侧抛异常，与 178 的
「`inlinable_rhs=0`、67/89 局部作用域」同类；要开这道门就得放宽
内联器自限，属**口径变更、需拍板**，本轮只报不修。

---

### 183. ⛔⛔ **176 的 `unmatched` 4 条是伪格：`import_error` 污染面全量普查；并纠偏 182 留下的候选方向**（2026-11-11）

═══ 一、起点：上一轮留的候选方向是判断偏差，先纠偏 ═══

182 收口时把「补 179 那 119 条 form 的下游归因」列为**不需拍板**的
候选方向。⛔ **这是判断偏差，本轮撤回**：
`scripts/probe_extract_downstream.py` 开头逐字写着，第一版曾拿产品
`_iter_all_probes` 的原始 `expr`（`self.assertTrue(stream._rolled)`）
跑沙箱，7/7 全 `no_result_both` —— 那是**构造必然**（原始 expr 依赖
测试函数里的 `self` / 局部变量，没经 `resolve_probe` 加工），
不是证据（第 122 条），且会重演 175「不同源尺子 ⇒ 结论反转」；
硬结论是「要测这 119 条下游，**必须先扩张判据形态 ⇒ 拍板 ①**」。
⇒ 179 的 119 条 form 下游**属拍板项 ①，不是纯取证空白**。
注入层已把这条钉成跨轮规则，避免下次再被当成「不需拍板」。

═══ 二、真实空白：176 存档里一直躺着一个没人查的字段 ═══

176 把 459 条 PR 新增断言逐条归到门，其中 `unmatched 4`，注释是
「判据在新增集合里，但三验没给它裁决 ⇒ 说明两边**对不上**」
（`scripts/probe_gate_attribution.py:162`）。177 把 4 条算进主账 135 条，
180 归因了 9 条 `import_failed` 的运行时成因，但**没人查过**
`criteria_gate_census.json` 的 `per_commit[].extract_stats` 里
本来就存着 `import_error`。

⛔ 这个键是**可选键**：120 个 commit 里只有 **8 个有且为 True**，
112 个**连键都没有**。看 `per_commit[0]` 的键集合会直接读漏
（data-artifact-contract 量具坑）。

═══ 三、根因：三验整体没跑，不是「键对不上」 ═══

8/8 的 `n_tests_total == 0`；对其中 3 个 commit 重跑 `auto_extract`，
`detail["rows"] = 0`、`tests = 0`（便宜对照实测），
`stx["import_error"] = True`。⇒ `attribute_commit` 拿不到任何三验裁决，
`verdict.get(key) is None` 把 `GATE_CRITERION` 的行一律落成 `unmatched`。
**所以「两边对不上」是推断，真相是上游装载失败、三验根本没跑到**：
第 146 条「没被闸看过 ≠ 被闸拦」＋第 25 条「一个异常两种含义」。

⛔⛔ **封闭证据**：4 条 `unmatched` **100%** 落在这 8 个 commit 里
（`9d441d7` / `f5b59a0` ×2 / `a84a36d`），其余 **112 个 commit 里 0 条**。
⇒ `unmatched` 是装载失败的**派生格**，不是独立门。本轮**只报不修**，
没有改 176 的归源代码。

═══ 四、全量读数（120 commit / 459 行 / 8 个 ie commit）═══

`import_error` 的 commit 分布：attrs 6 / boltons 2；
异常末行按 180 纪律**只看末行**、封闭 5 格分类
（无 `other`、8/8 产出方 `why=import`）：

| 末行归因 | commit 数 | 性质 |
|---|---:|---|
| `V6_SANDBOX_DENY:import:ctypes` | **6** | 安全边界正确拒收 |
| `V6_SANDBOX_DENY:import:fcntl` | 1 | 安全边界正确拒收 |
| `ImportError: cannot import name 'MutableSet' from 'collections'` | 1 | 题源与解释器 stdlib 年代错配 |

8 个 ie commit 共贡献 **14 行**，全部 `downstream=unknown`：
`form 5 / unserializable 5 / unmatched 4`（attrs 11 / boltons 3）。
⛔ **两本账分开**：`n_tests_total == 0` 的 commit 有 **30 个**，
其中只有 8 个是 `import_error` ⇒ 另外 22 个是别的原因，
**不许拿 `n_tests_total=0` 反推 `import_error`**。

═══ 五、与 177 / 180 的两本账对拍（只交叉、不合并）═══

| 账 | 粒度 | 读数 |
|---|---|---|
| 180 `import_failure_attribution.json` | 行级 | 9 条 `import_failed` / 6 sha |
| 177 `extract_downstream.json` | 行级 | 135 行 / 9 `import_failed` |
| 本轮 `criteria_gate_census.json` | **commit 级** | 8 个 `import_error` |

8 个 ie commit 里 **6 个**被 180 覆盖；**2 个从未归因过**：
`5ed8c4a`（`n_new=0`，0 新增行）与 `c1adf5c`（2 条 form 行），
末行均为 `deny_ctypes`。`5ed8c4a` 连新增断言都没有却照样
`import_error` ⇒ 更坐实这是**装载层的事，与判据无关**。

⛔ 180 的 9 条与本轮 8 个 commit **数不同、粒度不同**，只做交叉表，
绝不合并成布尔（181 教训）。

═══ 六、契约与注入反证 ═══

`tests/contract_import_error_census_test.py` **47 项全绿 0 skip**
（A 组 30 条钉死读数与 18 条封闭等式、B 组 12 条纯内存反证、
C 组 5 条本机验锚 + 真实沙箱正/反例）。C 组用真实末行证明
`classify` / `redact` 能命中（`55dfe50 → deny_fcntl`），
且非 ie commit `4e5faa3` **不产生** `import_error`（判据不是恒真）。

⛔ **首次全绿必须注入反证**（181 教训）：`/tmp/r104_falsify.py`
**11 起**注入全部**恰好**命中预期项（篡改 `ie_by_cat` ⇒ A6、
`unmatched_shas` ⇒ A11、伪造末行 ⇒ A22、note 删「属拍板 ①」⇒ A28、
`closure_eqs` ⇒ A16、尺子自身 caliber ⇒ A17、去验锚 ⇒ A29、
tail 注入真实家目录 ⇒ A23 …）；基线无注入 `fail=0`。
`d34e461` 的末行与 180 存档**逐字同形**（A22）。

真 3.9（3.9.6）`ast.parse` 两份新 `.py` OK；裸 `noqa` 0；
`diff --check` rc=0；按 181 教训主动 `scan_text()` 扫
README + 三个新文件 ⇒ 零命中。

═══ 七、分寸与拍板边界 ═══

⛔ **只报归因与账目，不报收益**。8/8 是安全边界正确拒收或
题源年代错配；⛔ **没跑「放宽 deny-modules」对照**
⇒ 不许宣称「放宽后能测几条」（180 纪律）。⑤ 仍属安全边界、
需显式审批，**未开工**。
⛔ **不推翻** 177 `unmeasurable`、179 的 119 条 form 下游、
182 的 truthy 0；也不改 `aether/` 一个字节、不扩张判据形态、
不放宽内联器（④）。
① 扩张判据形态 ② 多步状态序列普查 ③ CI 先 `bootstrap`
④ 放宽内联器四条自限 ⑤ 放宽 deny-modules
⑥ 验收扫描面覆盖 untracked —— **6 项一律未开工**。

**新设施**：`scripts/probe_import_error_census.py`、
`scripts/import_error_census.json`、
`tests/contract_import_error_census_test.py`（47 项）。
主账**纯离线同源**（读 176 / 177 / 180 存档），
只对 8 个 commit 跑极简控制探针（`call="1"`，只为触发装载、
取异常末行，⛔ 不产出判据、不手写 oracle）；
存档写 13 个源码 sha256 口径签名（含尺子自身）。

### 184. ⛔⛔ **178 的 5 条 `unparseable` 是 `call[:240]` 写盘截断造成的伪格：截断污染面全量普查**（2026-11-13）

═══ 一、选题：把残留 ⑦ 从「没测过」推到「测出来是多少」 ═══

183 收口后，注入层「不需拍板」的候选池已近空。本轮先把残留逐条
盘过：`n_unjson` 恒 0 属改产品探针（口径变更、需拍板）；`unmatched`
4 条已由 183 归因；166/167 的 boltons HEAD 零点 176 已判**不可考**
（复算只能拿「钉死 head + 当前抽取器」的差值、拿不到历史零点）；
`changed_lines` 175 已人工核过逐字等价；`9f4f31f` 来源未定位；
held-out `no_gate` / CI C 组 SKIP 需改判据或 workflow。
⇒ 唯一剩下的纯取证空白是 176 残留 ⑦：`call[:240]` / `stmt[:240]`
写盘截断及其在 177/178 的下游归因。

⛔ 一处假设已撤回：本轮先猜「178 的 5 条 `unparseable` 会不会就是
183 的 5 条 `unserializable` ie 派生行」，实测**不是同一批** —— 截断
5 条在 `862696a` / `33b6131`，183 的 8 个 `import_error` commit 里
没有这两个 sha；两条链互不重叠。与 183 撤回 182 候选同类，如实留痕。

═══ 二、伪格根因 ═══

176 写盘 `probe_criteria_gate_census.py:362-363`：
`"call": (r.get("call") or "")[:240]`、`"stmt": ...[:240]`。
177 直接读截断值 → 这两个 sha 的 5 条 `verdict=no_result_both`；
178 用 `ast.parse(call, mode="eval")` 对**断尾表达式**必然
`SyntaxError` ⇒ `main_gate="unparseable"` ⇒ 从 94 条里剔除 5 条，
得「可归因分母 89 条」（README 8270）。

⛔ 但便宜对照实测：用产品同源 `attribute_commit` 重取**未截断**
call，5 条长度 270 / 278 / 312 / 338 / 346，
**5/5 `ast.parse(mode="eval")` OK**、5/5 存档值逐字等于完整值前
240 字符（`prefix240=True`）。⇒ `unparseable` 是**写盘截断造成的
构造必然**（122 条：构造必然≠证据），不是探针本身不可解析。
182 已证这条同源通道可用（它用未截断 call 跑沙箱，但分母钉死
123 条 ctx 门，这 5 条不在内）。

═══ 三、全量读数（`scripts/truncation_census.json`） ═══

分母只认 176 存档 459 行里**恰好 240** 的行：
- `call` 截断 **5 条**：全 `gate=unserializable` / attrs / 2 个 sha /
  `downstream=unknown`；同批也是 `stmt` 截断。
- `stmt` 截断 **9 条**：`unserializable 5 + tuple 4`、
  3 个 sha（`862696a` 5 / `33b6131` 3 / `f560500` 1），
  全 `downstream=unknown`、`reach=X`；**`call5 ⊂ stmt9`**。

恢复与真跑（主账 5 条，用 182 同源 truthy 探针，⛔ 不带 `expect`、
不手写 oracle、不触发 171 的 `oracle_bad` 闸）：
- `prefix240 5/5`、`full_parseable 5/5`、`saved_unparseable 5/5`、
  `align_mismatch=0`（同源对齐用截断值，182 惯例）。
- 两侧运行时账 **`both_raise 3 / mixed_raise 2`**、
  **`f2p_criterion = 0`**、`fixed_unstable = 0`。
- 3 条 `both_raise` 的 fixed evidence 是 `NameError: name 'attr' /
  'name' is not defined`（自由变量）；2 条 `mixed_raise` 的 fixed 侧
  求值成功拿到 `got=(Attribute(...)` 值、buggy 侧 raise。
- ⛔ 恒 0 先证量具（规则 24）：复用 182 同源正例，45 条已知 `F2P`
  行（6 commit / 23 条实跑）喂同一把尺子**命中 2/23**；契约 C5
  真实沙箱正例 `5eb6cc0` 也命中 ≥1 ⇒ 不是量具恒假。

交叉账（四份存档，分母按 `sha/fn/call[:240]` 主键精确对齐）：
| 存档 | 主键命中 | 归因 | 未截断值重跑 |
|---|---|---|---|
| 177 `extract_downstream.json` | 5 | `no_result_both` 5 | 0 |
| 178 `no_result_attribution.json` | 5 | `unparseable` 5 | 0 |
| 182 `ctx_downstream.json` | 0 | 分母钉死 ctx 门 | 0 |
| 183 `import_error_census.json` | 0 | 不在 ie commit | 0 |

⇒ **这 5 条在 177/178/182/183 里用未截断值跑过 0 次**。
⛔ 零命中先证查询能命中（规则 133）：177/178 各命中 5 条，
且契约 B5 注入一条 `call_len=346` 的正例恰好命中 1 条
⇒ 182/183 的 0 是**分母排除**不是查询失效。
（另一条原假设「182 存档有 `call_len>240` 的行」被实测否定：
max=135、`n_gt240=0`，已改以上述证据替代。）

上游存档 `scripts/criteria_gate_census.json` 前后 `sha256`
`0e4b58ad…` 完全一致 ⇒ **一个字节都没改**。封闭 **18/18** 全 true。

═══ 四、两本账分开（181 教训） ═══

- 账 A（176 存档口径）：178 的 9 条 stmt 截断行 =
  **5 条 `unparseable` 剔除 + 4 条 `with_binding` 保留**；
  「可归因分母 89 = 94 − 5」在**当时存档口径下成立**。
- 账 B（完整值口径）：5 条恢复后仍 `3 both_raise / 2 mixed_raise`、
  truthy F2P **0**。
⛔ 两账绝不合并成布尔；4 条 `tuple` 行的 `stmt` 同样被截断，
但 178 没把它们判成 `unparseable`（`stmt` 截断只影响
`probe_index`，不影响 `ast.parse(call)`）⇒ 污染面按字段分账。

═══ 五、⛔ 分寸：只修归因，不推翻 178 ═══

完整值下这 5 条**仍全 raise、truthy F2P=0** ⇒ 178 的 89 条分母
结论方向不变；本轮只把「结构性不可解析」的**归因**改成
「写盘截断的构造必然」。⛔ 不宣布 178 被推翻、不宣布
「89 条分母错了」；177 `unmeasurable`、179 的 119 条 form 下游、
182 的 truthy 0、183 的伪格结论均未被推翻。
⛔ **完整值可解析 ≠ 能产生真 F2P**；`f2p=0` 只成立于现有
truthy 形态，**不许读成「扩张判据形态无用」**。
异常全是自由变量 `NameError`，与 178 的 `loop_var` /
`with_binding`、182 的 100 条至少一侧 raise 同类 ⇒ 要开它
需 ④ 放宽内联器四条自限（**拍板项**），本轮只报不修。
⛔ **不改上游尺子**：README 8283 已定「改了会让 166/176/177
历史读数不可比，属口径变更、需拍板」；恢复值只写本轮旁证存档，
不回写 `criteria_gate_census.json`，也不擅自新增第 7 项拍板。
没改 `aether/` 一个字节、不扩张判据形态、不喂 `synthesize_patch`、
不报「修好几个」。

═══ 六、契约与反证 ═══

`tests/contract_truncation_census_test.py` **50 项全绿 0 skip**
（A 30 条钉读数与 18 条封闭等式 / B 14 条纯内存反证 / C 6 条
本机验锚 + 真实正例）。`/tmp/r105_falsify.py` **15 起注入反证
全部恰好命中预期 A 项**、基线 `fail=0`（`FALSIFICATION_OK=True`），
含「篡改 caliber 尺子自身 hash ⇒ A4」「抹平两本账 ⇒ A20」
「177 命中数抹成 0 ⇒ A22」「上游改成已改动 ⇒ A24」。
⛔ 量具自身修正四处如实留痕：反证脚本首版把 `FAILS` 里的完整
断言名与短编号直接比 ⇒ 15 起全误报 `BAD`（修比较方式后全绿）；
契约首跑 C1 `rb.verify()` 缺 `baseline` ⇒ 改 `require_baseline()`；
C4 首版只查 `bool(full)` 无牙 ⇒ 改成真送沙箱对拍 `why`；
A14 首版假设 5 条全 `NameError` ⇒ 实测 3 `NameError` + 2 `got=`。
真 3.9.6 `ast.parse` 两个新 `.py` OK、裸 `noqa` 0、
`diff --check` rc=0、三个新文件 `scan_text()` 零命中
（按 181 教训提前避开 untracked 假绿）。

**新设施**：`scripts/probe_truncation_census.py`、
`scripts/truncation_census.json`、
`tests/contract_truncation_census_test.py`（50 项）。
主账**纯只读取证**：除 2 个 commit 的产品同源 `attribute_commit`
与极简 truthy 沙箱外全是离线存档交叉；存档写 14 个源码
sha256 口径签名（含尺子自身与四份交叉存档）。
① 扩张判据形态 ② 多步状态序列普查 ③ CI 先 `bootstrap`
④ 放宽内联器四条自限 ⑤ 放宽 deny-modules
⑥ 验收扫描面覆盖 untracked —— **6 项一律未开工**。

---

### 185. ⛔⛔ **拍板 ⑥ 落地：A1 静态闸的扫描面覆盖 untracked，r101 那种「提交前假绿」不再可能**（2026-11-13）

═══ 一、起点：纯取证候选池已空，由用户拍板 ⑥ ═══

184 收口后逐条盘过残留：「不需拍板」的纯取证方向**一个不剩**
（179 的 119 条 form 下游已由 183 撤回并归到拍板 ①；
`n_unjson` / `changed_lines` / `9f4f31f` / held-out `no_gate` /
CI C 组分别属改产品探针、人工核过、来源未定位、需改判据、
workflow 改动）。按 `eval-standard-anchoring` 的最小落地顺序
「口径闸优先、不要先优化引擎」，且 r101 有**实战假绿读数**，
建议先修量具。用户拍板 **⑥ 验收扫描面覆盖 untracked**，
其余 5 项维持未开工。

═══ 二、根因两层：盲区不在「执行面」，只在静态闸 ═══

⛔ 先证「执行面本来就能看到 untracked」：
`aether/check.py:220` 的 `discover()` 是
**`d.glob("contract_*_test.py")`**（磁盘 glob，不看 git）——
r105 的 117/117 里就有本轮新契约，它当时是 `??`。契约 C4
用临时目录复现：`discover()` 立刻看见刚写下的 `contract_*_test.py`。
⇒ ⑥ 不是「验收漏跑了新契约」，而是
**`contract_portability_test.py` 的 A1 用 `git ls-files` 只扫 tracked**。
全量验收按纪律跑在**提交前** ⇒ r101 新加的 4 个文件全是 `??`
⇒ A1 根本没看见 ⇒ 113/113 假绿（§181 有逐字读数：提交后
A1 立刻红 4 处）。

**修法选择：改闸，不改流程。** ⑥ 原始清单里还有一条
「调整验收与提交的先后」（先 `git add` 再跑）。本轮**不选**：
`git add` 只是把这个洞从「提交前」挪到「暂存前」，任何在 add
之后新建的文件仍会绕过；而且它把判据的正确性绑在人的操作顺序上，
正是契约①要防的「尺子可被流程改写」。扩扫描面是结构性修法。

═══ 三、改了什么（只动扫描面，判据语义一个字节没改） ═══

`tests/contract_portability_test.py`：

| 函数 | 作用 |
|---|---|
| `git_files(*args, root=None)` | `git ls-files -z <args>`；失败 ⇒ `None`（跑不了 ≠ 通过） |
| `tracked_files(root=None)` | 修前的旧扫描面，留给反证组当「旧尺子」 |
| `untracked_files(root=None)` | `--others --exclude-standard` |
| `candidate_files(root=None)` | tracked ∪ untracked，去重排序；任一命令失败 ⇒ `None` |
| `scan_surface(root=None)` | A1 的**实际扫描动作**，tracked / untracked **两本账分开** |

⛔ `--exclude-standard` 是**边界不是优化**：`.gitignore` 里有
`data/*.json`、`data/*.db`、`__pycache__/` 等运行产物，纳入扫描面
会把「生成物」读成「待提交文件」⇒ 每轮假红。
⛔ 不动：`scan_text()` 正则、A2 的 `≥200` 扫描面下限、
`aether/check.py`、验收与提交先后、任何判据形态、产品代码、
安全边界。A1 的 detail 现在分开报 `[tracked N / untracked N]`
（契约④：两本账绝不合并成布尔）。

误伤面取证：CI 在 `actions/checkout` 后直接跑
`python -m aether check -j 2`，没有生成 untracked 文件的步骤；
所有契约的写文件都落在 `tempfile.TemporaryDirectory()`
（历次全量验收后 `git status --porcelain` 为空即是实证）。

═══ 四、读数：干净仓库修前修后都是零命中 ⇒ 必须靠临时仓库正例 ═══

⛔ **这是本轮最容易误判的一格**：生产仓库 `tracked 324 /
untracked 0`，A1 修前修后都「零命中」。只看生产读数**证明不了
闸被修好**（第 133 条：零命中先要证明量具能命中）。

`scripts/probe_scan_surface.py` 在临时 git 仓库造 **6 类样本**
（tracked clean / tracked dirty / untracked dirty /
子目录 untracked dirty / ignored dirty / 脱敏 untracked），
判据全部复用被测对象自己的 `scan_text()` / `read_text()` /
`scan_surface()`（契约⑥：同源）。落盘
`scripts/scan_surface_census.json`：

| 扫描面 | 文件数 | hits |
|---|---|---|
| 旧（tracked-only） | 3 | `tracked_dirty.txt:1` |
| 新 · tracked 账 | — | `tracked_dirty.txt:1`（**不变**） |
| 新 · untracked 账 | 6 | `untracked_dirty.txt:1` + `nested/untracked_dirty.py:1` |

`checks` **10/10 全 true**、`closure_ok=true`：旧尺子同源自检
命中 1（量具没坏）、旧尺子漏掉根与子目录两条 untracked、
新尺子两条都抓到、tracked 账不变、ignored 被排除、脱敏与
干净文件零误伤、untracked 账里没有串账。
⛔ 样本里的真实家目录一律**拼**出来、JSON 只存文件名与计数：
本轮三个新文件自身都在 A1 扫描面里，`scan_text()` 零命中已复核。

═══ 五、契约与反证 ═══

`tests/contract_scan_surface_test.py` **27 项全绿 0 skip**
（A 11 条钉读数 + 同源重跑 `measure()` / B 10 条临时仓库反证 /
C 6 条本机实战与边界）。
`/tmp/r106_falsify.py` **27 起注入反证全部恰好命中预期项**
（`FALSIFICATION_OK=True`、基线 `FAILS=[]`）：逐条把 `ck` 的条件
改成 `False`、保留 body 与缩进，确认每条断言都真会转红。

B 组三个**事故版**各自钉住一个部件：

- ① `candidate_files` 退回 tracked-only ⇒ untracked 账归零
  （证明那 2 条命中确来自 ⑥ 的扩张，不是恒真）；
- ② 去掉 `--exclude-standard` ⇒ ignored 脏文件被扫到
  （证明它不是装饰，去掉就每轮假红）；
- ③ `scan_text` 恒返回空 ⇒ 两本账全空
  （证明「零命中」另有一种含义，A1 不是恒真）。

C 组：生产扫描面 `≥200` 且两本账空、`candidate ⊇ tracked`、
**本契约文件自身在候选面里**（提交前它正是 untracked）、
`discover()` 是磁盘 glob、非 git 目录 ⇒ `git_files` 返回 `None`。

量具自身的两处手滑如实留痕：`discover(d)` 首测返回 `[]`
是因为临时目录没建 `tests/` 子目录（补建后 `True`）；
反证脚本把事故版放 `/tmp` 后 `__file__` 推导会把 ROOT 指到 `/`，
改成由 argv 传 ROOT、并把 C3 的文件名替换回真契约名。

真 3.9.6 `ast.parse` 三个待提交 `.py` OK、裸 `noqa` 0、
`diff --check` rc=0、**五个待提交文件**（含 3 个 untracked）
`scan_text()` 零命中。

**新设施**：`scripts/probe_scan_surface.py`、
`scripts/scan_surface_census.json`、
`tests/contract_scan_surface_test.py`（27 项）。

═══ 六、⛔ 分寸 ═══

- ⑥ 是**改量具**，不是改判据形态、不是改产品、不是改安全边界；
  本轮不产出任何 F2P 读数，也不报「修好几个」。
- 不宣布历史读数作废：§181 当时如实记录了「113/113 是假绿」，
  本轮只是把那个洞**堵上**；166/176/177/178/182/183/184 的
  结论不受影响。
- ⛔ A1 现在扫 untracked ⇒ 提交前的新文件（含本轮 3 个
  untracked）都会进扫描面；所以「待提交文件 `scan_text()`
  零命中」仍是每轮静态四项里的一条，不能省。
- 拍板清单更新：**⑥ 已落地**；① 扩张判据形态 ② 多步状态序列普查
  ③ CI 先 `bootstrap` ④ 放宽内联器四条自限
  ⑤ 放宽 / 降级 deny-modules —— **5 项一律未开工**。

### 186. ⛔⛔ **拍板 ① 的最小切片：`is` 27 条收益上界测实 —— 判据层本就能判 `is`，门在装载门**（2026-11-13）

═══ 一、起点：用户拍板 ①，取「只加 `is` 一种形态」 ═══

179 把 177 遗留的 119 条 form 账做了**静态描述性分类**，`is` 是最大格
（27 条），判「需要身份判据、不在已宣布四种形态里」；183 的硬结论是
「要测这 119 条下游必须先扩张判据形态 ⇒ 归拍板 ①」。185 收口后剩余
5 项全属口径 / 产品 / workflow 权限 / 安全边界变更，用户拍板 **①**
并授权直接落地、不再二次确认。按第 34 条「改判据 = 最贵的操作」，
先建 #480–#484 任务链，**开工前 V6 保持零改动**，纯只读取证先行。

═══ 二、取证改写了 ① 的前提：形态表窄 ≠ 判据层窄 ═══

⛔ 产品 `aether/extract.py:61-84`：`_UNITTEST_SAME` 只收 `assertEqual`
系列、`_bare_assert_parts` 只认 `a == b` ⇒ `assert X is None` 被记成
`mapped=False`（`call=""`）。但**产品沙箱的 truthy 分支**
（`environment.py:295-299`，不带 `expect` ⇒ `bool(got)`）本来就能判
整条 bool 表达式。C 账同源真跑 **4/4 判对**：`X is None` 真绿、
`X is Y` 真红、`1 is True` 真红、`None is None` 真绿 —— 既非恒真
也非恒假。

⇒ 被拒收的是「拆成 (实际, 期望) 二元组」这个**装载动作**，不是判据
语义；「需要新增第三种比较语义」是把形态表窄读成了判据层窄
（第 66 条：判天花板先查判据自锁）。

**决策：不改 `aether/` 一个字节、不新增形态、不回写任何上游存档。**
两个理由：① 改 `extract.py` 形态表会让 179 / 177 / 182 / 184 / 185
五份存档 caliber 的第一项 sha256 全部失配（跨口径读数作废）；
② 实测自动路径收益本来就是 0（见下）。本轮把 ① 的**收益上界**测实。

═══ 三、三本账（绝不合并成布尔，契约④） ═══

| 账 | n | 做法 | 读数 |
|---|---|---|---|
| **A 自动路径** | 27 | 整条 bool 表达式当探针，`to_probe()` 只做**同形改写**（`assertIs(A, B)` → `A is B`，裸 assert 逐字原样），两侧真跑 | `26 raise/raise + 1 behavior/behavior`，**F2P = 0** |
| **B oracle** | 5 | 把作者测试里的局部状态展开成单表达式；每条逐字写明语义来源（171 教训）+ `oracle_bad` 反转 | 参照实现 **5/5 验绿**、bad **5/5 转红**、**真 F2P 4/5** |
| **C 形态事实** | 4 | 产品 truthy 分支合成样本，同源产品沙箱 | **4/4 判对** |

- A 账 27 条全部 `call_from_177 == ''`、`has_raw_expr_177=True`、
  `reach=X`、`verdict_177=unmeasurable`。26 条 `raise` 末行全是测试
  函数局部名字（`_config` / `f` / `attr` / `prefix` / `e_omd` /
  `alias` / `Child` / `ox` / `meth`）与 4 条
  `function object is not subscriptable` ⇒ 沙箱只装载单文件源码，
  这是 183 预警的**构造必然**（第 122 条），不是收益证据、不是证据。
- B 账 B2 两侧同值不是 F2P（该 commit 修复点在 `poplast` /
  `addlist` 而非 `popall`）；⛔ 4 条 F2P 的 buggy 侧**全是 `raise`**
  ⇒ crash 弱题，且判据是**人工转写** ⇒ 不是自动端到端修复。
- `closure` **16/16 全 true**（含 `eq_three_accounts`）；`caliber`
  11 个**只读**引用含尺子自身；验锚 `OK 3/3 diffs=0`。

═══ 四、⛔ 结论与分寸 ═══

**判据层本就能判 `is`；门在装载门（④ 内联器四条自限 / ② 多步状态
序列）而非判据形态。**

- 不宣布「扩张判据形态无用」，也不宣布「有效」：B 账确实测出 4 条
  判据；A 账的 0 是构造必然，**没测过 ≠ 测出 0**。
- ⛔ 本轮**没有真的扩张产品形态表**：用户拍板授权的是「开工 ①」，
  取证推翻了「必须先扩张形态」这个前提，故落为「收益上界测实 +
  纯只读取证」。未改产品、未改判据、未改安全边界、未产出自动
  端到端修复，也不报「修好几个」。
- `reach` 仍是事后 oracle，绝不当 predictor；179 的 119 条 form
  下游属 ① 的定性不变，183 撤回 182 候选不变。

═══ 五、契约与反证 ═══

`tests/contract_is_shape_test.py` **45 项全绿 0 skip**
（A 21 条钉读数 / B 18 条纯内存反证 / C 6 条本机同源实战）。
`/tmp/r107_falsify.py` **45 起注入反证全部恰好命中预期项**
（基线 `FAILS=[]`、`FALSIFICATION_OK=True`）：逐条把 `ck` 条件改成
`False`、保留 body 与缩进。C 组含真实产品沙箱重跑、一条手写
oracle 的 good/bad 真跑对照、真实验锚 fail-closed、以及
「本契约文件自身在 A1 扫描面里」（⑥ 之后 untracked 也扫）。

量具自身的手滑如实留痕：

- 首跑 **A12 红**：B2 语义来源只有 32 字、M3 写成「同上」不自足
  ⇒ 按 171「每条都要交代语义来源」补全，**不放宽阈值**；
- 反证脚本第一版 45 次完整契约串行（单次 45s ⇒ 34min）被
  SIGTERM(137) ⇒ 改分层：阶段 1 单进程同源缓存只验 `ck` 条件
  是否有牙，C 组 6 条另做**完整真跑**反证；
- 比较口径写错：`FAILS` 存完整断言名却拿短编号 `B17` 比对
  ⇒ 每条误判 BAD，修正后逐条恰好命中；
- `SyntaxWarning` 来自沙箱里执行的 attrs 源码 docstring，不是尺子
  自身（`py_compile -W error::SyntaxWarning` 通过）；
- 反证脚本放 `/tmp` 后 `__file__` 推导会把 ROOT 指到 `/`
  ⇒ 由 argv 传 ROOT（185 同族教训）。

静态四项：真 3.9.6 `ast.parse(feature_version=(3,9))` 两个待提交
`.py` OK、裸 `noqa` 0、`diff --check` rc=0、**全部待提交文件**
（含本段 README 与 3 个 untracked）`scan_text()` 零命中；并带一条
`scan_text` 正例反证，证明「零命中」不是量具恒空。

**新设施**：`scripts/probe_is_shape.py`、`scripts/is_shape_census.json`、
`tests/contract_is_shape_test.py`（45 项）。

═══ 六、拍板清单更新 ═══

- **① 已取证收口（未新增形态）**：收益上界测实，瓶颈改判到装载门；
  若仍要真扩张形态表，属于另一次需拍板的产品口径变更。
- ② 多步状态序列 ③ CI 先 `bootstrap` ④ 放宽内联器四条自限
  ⑤ 放宽 / 降级 deny-modules —— **4 项一律未开工**；⑤ 属安全边界，
  需显式审批。⑥ 已于 185 落地。

### 187. ⛔⛔ **186 结论的适用边界：「求值判对 ≠ 鉴别力」，13 实格里 4 条连表达式都不是**（2026-11-13）

═══ 一、起点：186 的核心结论只由 4 条合成样本撑着 ═══

186 用 C 账 4 条 `is` 合成样本证明产品沙箱 truthy 分支能判整条
bool 表达式，进而得出「判据层本就能判 `is`，门在装载门」。
⛔ 但这 4 条的期望值就是 Python 里同一表达式的真值，而 truthy
分支的语义正是 `bool(got)` ⇒ **「4/4 判对」是同义反复**：
它只证沙箱忠实求值，不证判据层能区分修复前后（第 122 条：
构造必然 ≠ 证据）。且 n=4、单一形态，按「单次读数 ≠ 结构必然」
不能外推到 179 的 13 个实格。

⛔⛔ **§183 的禁令原样有效**：179 的 119 条 form 下游属拍板项 ①，
原始 `expr` 依赖测试局部作用域，直接跑沙箱是构造必然
（183 已撤回过一次同族候选）。⇒ 本轮**不碰这 119 条真实
`expr` 的下游归因**，不跑任何真实 commit，不报 F2P / 收益。
B / C 两账全部是**自造合成样本**，与 119 条真实 expr 无交集。

═══ 二、四本账（绝不合并成布尔，契约④） ═══

| 账 | n | 做法 | 读数 |
|---|---|---|---|
| **A 静态形态** | 119 | 纯 AST + 179 尺子自己的 `UNITTEST` 映射分类，**一律不喂沙箱** | 13 实格；`80` 裸 assert 已是整条 bool 表达式 / `29` 需同形改写 / `6` `multiset` 集合等价 / `4` 语句；AST `115 expr + 4 stmt + 0 unparseable` |
| **B 合成求值** | 20 | 10 形态 × 2 条件，`passed == bool(eval)` | **20/20**（同义反复，只证忠实求值） |
| **C 合成鉴别** | 10 | 同一条表达式喂两段**自造**源码 | **f2p 10/10**（形态不构成结构性障碍） |
| **D 183 边界** | — | 真实 expr 沙箱次数、下游归因、收益读数 | **0 次 / False / False** |

四格封闭 `80 + 29 + 6 + 4 = 119`；AST 封闭 `115 + 4 = 119`；
4 条语句逐字就是 §179 点名的 `fd |= fd` / `frozen.x = 2` /
`del frozen.x` / `raise MyException()`（`raises_match 3 +
raises_other 1`）。`closure` **12/12 全 true**、`caliber` 10 项
只读含尺子自身、验锚 `OK 3/3 diffs=0`。

**三组反证把两本账彻底分开**：

- `R1` 两侧同源码 ⇒ 鉴别账 `f2p=0`；
- `R2` 表达式换常量 `True` ⇒ **求值账仍 10/10 全对，鉴别账 0**
  ⇒ 直接证伪「判对 = 有鉴别力」；
- `R3` 期望值全反转 ⇒ 「判对」归零（`want` 不是恒真对齐）。

═══ 三、⛔ 结论：收窄 186，不外推 ═══

**判据层对「能写成整条 bool 表达式且状态已展开」的 10 种形态
无结构性障碍；但 186 的 C 账 4/4 只是求值账，不是鉴别力证据。**

- 13 实格里 **`multiset 6` / `raises_match 3` / `raises_other 1`
  共 10 条**不属于整条 bool 表达式（集合等价语义 / `with` 块内
  语句）；`multiset` 若硬写成 bool 表达式还得引入 `Counter` 等额外
  名字 ⇒ 仍落回装载 / 展开问题，不是新的比较语义。
- `80` 条裸 assert 只是**形态上**已是 bool 表达式，仍依赖测试局部
  作用域，绝不等于能跑出 F2P；`29` 条需同形改写，本轮**只静态
  标记、不实现改写、不喂沙箱**（那会碰 ② / ④ 的产品口径）。
- ⇒ 186 的「门在装载门」方向不变，但适用范围收窄为
  「已展开的整条 bool 表达式」；**不外推到 119 条真实 expr**。
- 不宣布「扩张判据形态无用」，也不宣布「有效」；本轮零收益读数、
  零下游归因、`aether/` 一字节未改、上游 179/186 存档零回写。

═══ 四、契约与反证 ═══

`tests/contract_form_boundary_test.py` **45 项全绿 0 skip**
（A 21 钉读数 / B 18 纯内存反证 / C 6 本机同源实战）。
⛔ B 组**直接喂构造数据给尺子自己的** `derive()` /
`classify_static()`，不另写第二份判据（第 68 条）。

`/tmp/r108_falsify.py` **45 起注入反证全部恰好命中预期项**
（基线 `FAILS=[]`、`FALSIFICATION_OK=True`、n=45 bad=0）：
逐条把 `ck` 条件改成 `False`、保留 body 与缩进。单次完整契约
**54.74s** ⇒ 45 次串行 41min 会重演 r107 的 SIGTERM(137)，
故沿用分层：阶段 1 单进程用**同源真实缓存**（33 对 `(src, call)`
真跑一次）替换 C 组昂贵调用，验证 A/B 组 39 条；阶段 2 对 C 组
6 条做**完整真跑**反证，逐条 `rc=1` 且恰好命中。

⛔ **量具手滑如实留痕**：契约首跑 **B4 红** —— 尺子 `derive()`
虽声称「全部从 rows 派生」，四格计数却读预聚合的 `by_class`，
喂进过滤后的 rows 时数值不变。这是真红（契约抓到了不纯粹），
按第 34 条**修尺子本身、不放宽断言**：改为逐行
`Counter(x["class"])` 与 `Counter(x["ast_kind"])` 派生，重跑尺子
（存档 caliber 含自身，同步更新）与契约 ⇒ 45 项全绿。

静态四项：真 3.9.6 `ast.parse(feature_version=(3,9))` 两个待提交
`.py` OK、裸 `noqa` 0、`diff --check` rc=0、**全部待提交文件**
（含本段 README 与 3 个 untracked）`scan_text()` 零命中，并带
一条正例反证证明量具本身有牙。

**新设施**：`scripts/probe_form_boundary.py`、
`scripts/form_boundary_census.json`（新口径另存）、
`tests/contract_form_boundary_test.py`（45 项）。

═══ 五、拍板清单（未变） ═══

本轮是**纯只读取证**，不是 ① 的扩张、也不构成新拍板项。
① 已于 186 取证收口（未新增形态）；② 多步状态序列
③ CI 先 `bootstrap` ④ 放宽内联器四条自限
⑤ 放宽 / 降级 deny-modules —— **4 项一律未开工**；
⑤ 属安全边界，需显式审批。⑥ 已于 185 落地。

### 188. ⛔⛔ **「门在装载门」首次有 119 条封闭读数：80 裸 assert 形态表 / 35 unittest 词表 / 4 raises**（2026-11-14）

═══ 一、起点：187 说「纯取证面已收口」，其实是漏项 ═══

186 / 187 两轮都把瓶颈改判到「门在装载门（④/②）」，但那只是从
「`extract.py` 拒收 `assertIs`」这一条定性证据推断出来的 ——
**装载判据本身在 119 条 form 上放行 / 拒收的分布从未量化**。
187 末尾据此判「不需拍板的纯取证面已收口」；复核 179 存档发现
这是**漏项**，不是新拍板项：装载门内部还有一整层没测。

⛔ 更关键的是 186 的取样：179 存档 `shape=is` 有 **27** 条，产品断言名
却是**裸 `assert a is b` 24 条 + `assertIs` 3 条**。两者在
`extract.py` 里走的是**不同装载子层**：

  · 裸 assert → `_bare_assert_parts()`（只认 `a == b`）
  · `assertIs` → `_UNITTEST_SAME`（只收 3 个同形断言名）

⇒ 186 用 **3/27（11%）** 的少数形态代表整个 `is` 格。

⛔⛔ **§183 禁令原样有效**：179 的 119 条 form 下游属拍板项 ①，
本轮不喂任何真实 `expr` 给沙箱、不跑真实 commit、不报 F2P / 收益。
A 账逐条过的产品 `_iter_all_probes()` 只做 `ast.parse` + 静态遍历，
**不执行任何代码**（C 账源码级自检钉死）。

═══ 二、三本账（不合并成布尔，契约④） ═══

| 账 | n | 做法 | 读数 |
|---|---|---|---|
| **A 分层** | 119 | 逐条过**产品自己的** `_iter_all_probes()`，按拒收来源落恰好一层 | **80 裸 assert 形态表 / 35 unittest 同形词表 / 4 raises 层**；`80+35+4=119` 封闭；13 实格 `shape × layer` 交叉和 119；每条探针数恰 1；零异常；119 条里零 `LOADABLE` |
| **B 代表** | 27 | `is` 格按断言名 / 子层拆 | **裸 24 / `assertIs` 3**；186 的定性证据只覆盖 `unittest_table` 那 3 条 |
| **C 边界** | — | 尺子自身 AST 自检 | 未 import `aether.environment`、无 `run_in_sandbox` / `eval` / `exec` 调用；真实 expr 沙箱 **0 次**、真实 commit 0、F2P / 收益读数 0、下游归因 0、135 主账触碰 0；`aether/` 未改、上游零回写 |

**六组反证 + 五条正例**（`falsification` 全 true）：

- `R1` 抹掉 `mapped` ⇒ 119 条全变 `LOADABLE`（分层不是恒真）；
- `R2` 喂过滤 10 条 ⇒ 计数跟着变（`derive()` 真从 rows 派生，
  r108 首跑 B4 的同源反证）；
- `R3` 抹掉 `attr_product` / `shape` ⇒ 分层计数不变（不依赖预聚合字段）；
- `R4` 空 raises 词表 ⇒ `raises_layer` 归零（该层有牙）；
- `R5` 5 条同源正例（`assert a == b` / `assertEqual` / `chk` /
  `assertTupleEqual` / `assertListEqual`）全部命中 `LOADABLE`
  ⇒ 零命中格不是量具恒空；
- `R6` 尺子源码级零沙箱。

`closure` **16/16 全 true**、`caliber` 9 项只读含尺子自身、
验锚 `OK 3/3 diffs=0`。

═══ 三、`shape × layer` 交叉表（13 实格封闭） ═══

| shape | bare_form_table | unittest_table | raises_layer | 合计 |
|---|---|---|---|---|
| `is` | 24 | 3 | 0 | 27 |
| `truthy` | 8 | 17 | 0 | 25 |
| `in` | 17 | 1 | 0 | 18 |
| `chained_compare` | 15 | 0 | 0 | 15 |
| `order` | 5 | 1 | 0 | 6 |
| `multiset` | 0 | 6 | 0 | 6 |
| `ne` | 6 | 0 | 0 | 6 |
| `is_not` | 1 | 4 | 0 | 5 |
| `not_in` | 2 | 2 | 0 | 4 |
| `raises_match` | 0 | 0 | 3 | 3 |
| `not_expr` | 2 | 0 | 0 | 2 |
| `isinstance` | 0 | 1 | 0 | 1 |
| `raises_other` | 0 | 0 | 1 | 1 |
| **合计** | **80** | **35** | **4** | **119** |

⛔ 187 的 A 账「80 条裸 assert 已是整条 bool 表达式」与本轮
`bare_form_table=80` **同源吻合**（同一批语句，两把尺子）。

═══ 四、⛔ 结论：方向不变，内部主层改判 ═══

- **观察**：119 条 form 门的拒收，67.2% 落在 `_bare_assert_parts()`
  （裸 assert 只认 `a == b`），29.4% 落在 `_UNITTEST_SAME`
  （同形词表），3.4% 落在 raises 层。
- **推断**：两层都属**装载侧**，故 186「门在装载门」方向不变；
  但 186 取证用的 `assertIs` 属词表层（35/119），内部主层其实是
  形态表（80/119）⇒ **186 的取样代表性有边界（3/27）**。
  187 把 186 收窄到「已展开的整条 bool 表达式」，本轮再补上
  「到底是哪个装载动作拦的」。
- **未知 / 不测**：放宽任一子层能多出多少 F2P / 真修复，
  **本轮零读数**；§183 禁令面不触碰。
- ⛔⛔ **两本账分开**：本轮分母是 **119 条 form 门**（装载前就被拒），
  与 178–180 的 **135 主账真跑**（94 `no_result` / 67–89 局部作用域）
  是**不同分母**，绝不合并 ⇒ 本轮**不改判 ④/② 在 135 主账上的靶子**。
  ④ 的内联器自限作用于「`criterion` 之后能不能跑」，不在本轮分母内。
- 不宣布「扩张判据形态无用」也不宣布「有效」；`aether/` 一字节未改、
  上游 179/186/187 存档零回写、新口径另存。

═══ 五、契约、注入反证与静态四项 ═══

`tests/contract_loader_gate_test.py` **45 项全绿 0 skip**
（A 21 钉读数 / B 18 纯内存反证 / C 6 本机同源实战）。
⛔ B 组直接喂构造数据给尺子自己的 `derive()` / `classify_probe()` /
`static_account()`，不另写第二份判据（第 68 条）；C1 真跑产品
`_iter_all_probes()` 复现 80/35/4，C2 静态 AST 复现 115/4/0，
C5 用 sha256 对拍证明 `aether/extract.py` 未被改动。

`/tmp/r109_falsify.py` **45 起注入反证全部恰好命中预期项**
（基线 `FAILS=[]`、`FALSIFICATION_OK=True`、n=45 bad=0）：
逐条把 `ck` 条件改成 `False`、保留 body 与缩进。单次完整契约
**60.67s**（耗时全在 `require_baseline()` 的 3 仓库 census ≈59.45s）
⇒ 45 次串行 45min 会重演 r107 的 SIGTERM(137)，沿用分层：
阶段 1 单进程用**同源真实缓存**（真跑一次 `require_baseline()` /
`candidate_files()`）覆盖 45 条；阶段 2 对 C 组 6 条**完整真跑**
反证，逐条 `rc=1` 且恰好命中。

⛔ **路径坑如实留痕**：事故版放 `/tmp` 跑时 cwd 不再是 `tests/`，
`contract_portability_test` 导不进来（首次反证直接
`ModuleNotFoundError`）。按第 99 条把契约根显式从 `__file__` 推导
（`sys.path` 加 `ROOT/tests`），不依赖 cwd，复跑后 45 起全中。

静态四项：真 3.9.6 `ast.parse(feature_version=(3,9))` 两个待提交
`.py` OK、裸 `noqa` 0、`diff --check` rc=0、**全部待提交文件**
（含本段 README 与 3 个 untracked）`scan_text()` 零命中，并带
一条正例反证证明量具本身有牙。

**新设施**：`scripts/probe_loader_gate.py`、
`scripts/loader_gate_census.json`（新口径另存）、
`tests/contract_loader_gate_test.py`（45 项）。

═══ 六、拍板清单（未变） ═══

本轮是**纯只读取证**，不是 ① 的扩张、也不构成新拍板项。
① 已于 186 取证收口（未新增形态）；② 多步状态序列
③ CI 先 `bootstrap` ④ 放宽内联器四条自限
⑤ 放宽 / 降级 deny-modules —— **4 项一律未开工**；
⑤ 属安全边界，需显式审批。⑥ 已于 185 落地。

### 189. ⛔⛔ **用户拍板 ④：内联器四条自限全部放宽且默认生效 —— 判据语义变更，语义代价显式接受，两本账仍分开**（2026-11-14）

═══ 一、拍板经过与取证：四条不是同一类东西 ═══

`README.md:5750`（154）原文钉死「**每条都带反证，不许为救回率放宽**」。
用户 2026-11-14 先拍板「放宽内联器四条自限」；便宜对照
（`/tmp/r110_cheap.py`，纯内存、用产品自己的 `aether.extract` 函数 +
量具自己的 `classify_probe`）得出**推翻「四条同性质」前提**的结果，
于是做了第二次逐字对齐，用户明确选择「**四条全放宽且默认生效**」
（不是「做成开关、默认全关」，也不是「只放宽 ①②」）。

| 自限 | 性质 | 放宽后（便宜对照实测） |
|---|---|---|
| ① 作用域隔离 | 覆盖限制 | 跨作用域串名 ⇒ `'b'.upper()` 落到 gold `'A'` 上，假判据 |
| ② 同名多 rhs 剔除 | 覆盖限制 | 取首个 rhs=1 ⇒ 与 gold=2 `mismatch` |
| ③ 时间 / 随机拒收 | **判据正确性锚** | 3/3 时间族放行 ⇒ 不可复现判据 ≡ 随机判据 |
| ④ 金标准三道验 | **判据正确性锚** | `mismatch` 被算成救回 ⇒ 154 的 **616 vs 13** 假鉴别力 |

静态靶子（178 / 179 存档，只读）：94 条 `no_result` 里 **90 条是非
`Assign` 绑定格**（loop_var 17 / unbound 23 / imported_name 22 /
param_or_fixture 13 / with_binding 6 / unparseable 5 / self_attr 4），
放宽①也变不出 rhs；放宽②只触及 **4 条 `ambiguous_rhs`** 且历史全
`mismatch`。历史读数 `inlinable_rhs=0`、40 个 boltons bug 里「靠开
上下文门变可解的真实 bug **0 个**」。119 条 form 门是**另一个分母**。

⛔ **靶子极小 ≠ 语义代价小**。③④ 是判据正确性锚，放宽 ≡ 显式接受
不可复现判据与假鉴别力进入默认路径。用户已知这层代价仍拍板 ⇒
如实落地，不擅自降级成「开关默认全关」，也不宣布扩张有效 / 无效。

═══ 二、落地面：不是删规则，是把「是否采纳」做成策略 ═══

⛔ **影响面普查的一次自我纠正（如实留痕）**：起手误判「要改
`aether/extract.py` ⇒ 12 份历史存档的 caliber 全部失配、约 10 个契约
转红」。复核 `README.md:5835`（「内联器**没有**接进
`realbug_import.py`」）与 `scripts/probe_context_gate.py` 的结构后收敛：
四条自限的**定义与执行主体是量具**，产品 `aether/extract.py`
**一字节未改**（sha256 仍是 `97420318…`），12 份旧 caliber 里这一项
全部保住；真正被牵动的只有钉着量具 hash 的 **3 份存档**。

落地方式不是把四条规则从代码里删掉（那样 154/162 的历史读数永远
无法复现），而是新增 `RelaxPolicy`：四个布尔位，默认 `RELAXED`
（`1111`），`--strict` 逐字回到 `0000`。`resolve_policy()` 是**唯一**
默认入口（第 81 条：默认参数本身可能是闸的旁路）。

| 位 | 放宽动作 | 落点 |
|---|---|---|
| ① | `merge_bindings()` 全作用域按确定序合并（`<module>` 最前、其余按名排序、后写覆盖先写） | 量具 |
| ② | `bindings_for()` 把同作用域重复赋值删到**只剩首条**，再交给产品自己的 `collect_bindings()` | 量具；规则本体仍只有一份（F 组契约） |
| ③ | 不再因 `has_unstable_call()` 拒收，但**仍检测并单独记账** | 量具 |
| ④ | `adopt_probe()` 不再因「求值不了 / 两遍不稳 / 与 gold 不符」拒收，全部按 ledger 分流 | 量具 |

⛔ 低层规则函数（`collect_bindings` / `inline_expr` /
`has_unstable_call` / `classify_probe` / `gold_of`）**仍严格** ⇒
`--strict` 可逐字复算 154 读数；「低层绿」绝不能读成「默认仍严格」。
量具自检从 9 条扩到 **15 条（A–O）**，J–O 专门钉住策略与四条开关。

═══ 三、两本账：放宽多采纳的绝不进收益账 ═══

`adopt_probe()` 把每条探针分到互斥的 ledger：

| ledger | 语义 | 进 `rescued_gold` / `disc_gold`？ |
|---|---|---|
| `strict_rescue` / `relaxed_rescue` | 语义可信 | 是（按 154 三档分开） |
| `relaxed_no_value` | 连值都求不出 | **否** |
| `relaxed_mismatch` | 与作者写死 expected 不符 | **否**（假鉴别力） |
| `relaxed_unstable_runs` | 两遍不稳 / 时间依赖 | **否**（不可复现） |

`scripts/inliner_relax_census.json`（口径 **v2**）A 账 = 6 个策略 ×
6 个合成样本 = **36 行**，逐行可复算：

| 策略 | 采纳 | 语义可信 | `counts_disc` | `relaxed_*` 档 | 拒收 |
|---|---|---|---|---|---|
| `0000`（154 严格） | 1 | 1 | 1 | 0 | 5 |
| `1000` / `0100` / `0010` | 0 / 1 / 1 | 0 / 1 / 1 | 0 / 1 / 1 | 0 / 0 / 0 | 6 / 5 / 5 |
| `0001` | 4 | 1 | 1 | 4 | 2 |
| `1111`（189 默认） | **6** | **0** | **0** | **6** | **0** |

两本账读数：`strict_verified_adopted=1`、
`relaxed_adopted_total=6`、`relaxed_unverified=6`、
`relaxed_disc_blocked=5`、`fake_disc_leaked=0`。⇒ 放宽态多采纳的
**6 条全部语义未证**，其中 5 条即便 fixed/buggy 取值不同也被挡在收益账外。
四条开关逐条有牙（`1000`/`0100`/`0010`/`0001` 各自与 `0000` 至少一行
`outcome` 不同，`switch_teeth` 4/4 true）。

⛔⛔ **n=6 合成样本不可外推**（187 教训）：这组数只证「放宽会放行什么、
代价落在哪本账」，**不证 119 条真实 expr 上有任何收益**。

═══ 四、口径 v2 与 superseded 登记（契约①） ═══

量具 `scripts/probe_context_gate.py` 的 sha256 由 `f51908ab…` 变成
`e471cc6e…`。三份旧存档（`extract_downstream.json`、
`import_failure_attribution.json`、`truthy_synth.json`）的 `caliber`
钉着旧值，且它们的契约实时对拍磁盘 hash。按「标准可读不可写」：

- 旧存档**一个字节不改、不删除、不回写**，旧读数原样保留；
- 新增 `scripts/caliber_superseded.json`：登记 old / new / 原因 /
  归档章节，并钉住三份存档登记时的 sha256 与
  `aether/extract.py` 的 hash；
- `scripts/caliber_superseded.py::caliber_matches_superseded()` 只允许
  「**已登记** 且 `old_sha256 == 存档值` 且 `new_sha256 == 磁盘值`」
  的**那一处**差异豁免；未登记键、缺键、旧值被改、未登记存档一律
  照旧转红（fail-closed，闸仍有牙）；
- 三处受影响契约改用新闸并各带反证：
  `contract_extract_downstream_test.py` A2 / A27（+ A2b / A2c）、
  `contract_import_failure_attribution_test.py` A17；
- ⛔ **跨口径读数不可比**：新存档 `inliner_relax_census/v2` 另存，
  不与 154 / 177 / 180 的读数出现在同一张对比表里。

═══ 五、四本账、契约、注入反证与静态四项 ═══

| 账 | 内容 |
|---|---|
| A | 36 行策略矩阵（6 策略 × 6 合成样本，纯函数、零沙箱） |
| B | 178 的 94 / 90 / 4 静态靶子 + 179 的 119 分母（只读，两账分开） |
| C | 真跑 `run_all` **2 次**（纯合成源码 `f(3)` ⇒ 6 / 7），证明装置不是死代码；真实 expr **0 次** |
| D | superseded 登记、三份旧存档未回写、`aether/extract.py` 未改、跨口径不可比 |

`tests/contract_inliner_relax_test.py` **45 项全绿 0 skip**
（A 28 钉读数 / B 11 纯内存反证 / C 6 本机实战：真沙箱、真实验锚、
磁盘 hash 对拍、A1 扫描面、量具自检）。
`/tmp/r110_falsify.py` 注入反证**全中**：阶段 1 对 A/B 39 条逐条把
条件置 `False` ⇒ 恰好该项转红；阶段 2 **28 起**篡改存档字段 / 事故版
尺子函数（含 `derive()` 喂过滤 rows 的 B4 型反证）；阶段 3 对 C 组
6 条**完整真跑**逐条撤回条件，另有 1 次基线完整真跑 `FAILS=[]`。

`tests/contract_context_gate_test.py` 新增 **F 组 7 项**：默认 `1111`、
`--strict` `0000`、四条开关逐条有牙、⛔ `mismatch` 即便
`disc=True` 也 `counts_disc=False`。原 B 组的绿被明确标注为
「低层规则仍严格 / 旧口径可复算」，不是「默认仍严格」。

⛔ **量具手滑如实留痕**：`RelaxPolicy` 首版用 `@dataclass`，在
`module_from_spec` 按路径加载却没注册 `sys.modules` 时炸
（`probe_alias_demote.py` 与契约正是这么加载量具的）⇒ 改成
`NamedTuple`，同样不可变、同样支持默认值，且不依赖模块注册；
3.9 语法闸与 F 组同源契约复跑全绿。

`closure` **17/17 true**、验锚 `OK 3/3 diffs=0`、
真 3.9.6 `ast.parse(feature_version=(3,9))` 对 7 个改动 `.py` 全 OK、
裸 `noqa` 0、`diff --check` rc=0、待提交文件 `scan_text()` 零命中
并带正例反证（⑥ 的新扫描面覆盖 untracked）。

**新设施**：`scripts/caliber_superseded.py` /
`scripts/caliber_superseded.json` / `scripts/probe_inliner_relax.py` /
`scripts/inliner_relax_census.json` /
`tests/contract_inliner_relax_test.py`；改动 `scripts/probe_context_gate.py`
与 3 份历史契约。

═══ 六、分寸（⛔ 最重要） ═══

- 本轮**不报收益、不宣布扩张有效 / 无效**；§183 禁令面零触碰：
  119 条真实 expr 沙箱 **0 次**、真实 commit **0 个**、F2P **0 读数**。
- 放宽 ③④ 的语义代价是用户**显式接受**的，不是取证发现「其实没代价」。
  两本账分开只让代价**可观测**，不是把代价消掉。
- 178 的 94 / 179 的 119 / 177 的 135 是三个不同分母，绝不合并；
  186 / 187 / 188 的结论不被推翻，「门在装载门」方向不变。
- ④ 已从「未开工」改为「**已落地（带显式语义代价、两本账分开）**」；
  ② 多步状态序列 ③ CI 先 `bootstrap` ⑤ 放宽 / 降级 deny-modules
  —— **3 项一律未开工**，⑤ 属安全边界、需显式审批。⑥ 已于 185 落地。

### 190. ⛔⛔ **189 的两本账只测了 3/4 个 `k` 值：缺的 `ok_nogold` 恰是 135 主账上唯一非 `none` 的 `k`**（2026-11-14）

═══ 一、起点：189 说「有牙 / 可复算」，但只在合成样本上测过 ═══

189 把四条自限全放宽并默认生效，用 6 策略 × 6 合成样本 = 36 行
钉出 `fake_disc_leaked=0`、`switch_teeth 4/4`，并声明「低层规则仍严格
⇒ `--strict` 可逐字复算 154」。⛔ 本轮**纯只读取证**先查一个从未
量过的东西：产品 `classify_probe()` 到底有几个返回值、189 的反证组
覆盖了几个。

从**产品自己的 AST** 抽出（不手写词表，契约⑥同源）共 **4** 个 `k`：

| `k` | 语义 | 154 的对应档 |
|---|---|---|
| `none` | 求值不了 | 硬失败 |
| `ok_nogold` | 能求值、无法对拍 | **无金标准可对拍（语义未证）293 条** |
| `ok` | 与作者写死 expected 一致 | 过了金标准对拍 247 条 |
| `mismatch` | 与 expected 不符 | 拒收 123 条（假鉴别力） |

⛔ 189 的 36 行里只出现 `ok` / `mismatch` / `none` ⇒ **覆盖 3/4**，
`ok_nogold` 从未进过反证组。而 `adopt_probe()` 只把 `none` 与
`mismatch` 判为语义未证，`ok_nogold` 一律 `semantic_verified=True`
⇒ 与 154 三档里明写「**语义未证**」的那 293 条命名不自洽。

⛔⛔ **更关键的交叉**：把 177 主账 135 条逐条同源重放后，真实 `k`
分布是 `UNSPLITTABLE 41 / none 72 / ok_nogold 22` —— `ok` 与
`mismatch` **各 0 条**。即 189 合成反证组与真实主账在 `k` 值上
**唯一交集是 `none`**；真实数据里唯一非 `none` 的 `k` 恰好是
没被测过的那一格（187 教训：n=6 合成样本不可外推，第 115 条：
单次读数 ≠ 结构必然）。

═══ 二、四本账（⛔ 不合并成布尔）═══

| 账 | 做法 | 封闭读数 |
|---|---|---|
| **A 覆盖** | AST 抽 4 个 `k` × 189 A 账 36 行 × `0000`/`1111` × `disc` 两档 = 16 行全枚举；4/4 正例反证 | 覆盖 `3/4`、缺 `["ok_nogold"]`；该格两口径都 `verified=True`，`1111` 下 ledger = `relaxed_rescue` |
| **B 重放** | 135 条逐条走产品 `scoped_assertions()` → `classify_probe()` → `adopt_probe()`；`got` **只取存档已记录值**，零沙箱 | 可拆 94 / 不可拆 41（其中 9 条是 §184 的 `call[:240]` 截断伪格）；`got` 有记录 32；22 条 `ok_nogold` 全为 `gold_not_literal` |
| **C 主流程** | 源码级 AST + 事故版变体 | 主流程 `key = "gold" if k == "ok" else "nogold"` ⇒ `ok_nogold` 进 `rescued_nogold` / `disc_nogold`，**不进 `disc_gold`** |
| **D 边界** | 磁盘 hash 对拍、三分母、禁令面 | `aether/extract.py` 未改、189 存档零回写、135 / 119 / 94 三个分母分开、119 form 全 `unmeasurable`、真实 expr / commit / F2P / 收益全 0 |

**两口径逐行 ledger 对拍（B 账）**：

| 口径 | `rejected` / `relaxed_no_value` | `strict_rescue` / `relaxed_rescue` | `relaxed_unstable_runs` | verified 行数 |
|---|---|---|---|---|
| `0000` | 75 | 60 | 0 | **60** |
| `1111` | 72 | 60 | 3 | **60** |

⛔ **135 行的 ledger 名字全部变了，但那不是「新采纳」**：
`n_newly_verified_by_relax=0`、`n_row_counts_disc_changed=0`。
3 条 unstable 行（nogold 1 + 不可拆 2）在两口径下**都未证**，
与其余 `ok_nogold` 的「两口径都判 verified=True」是**两层**，
绝不合并成一个布尔（这正是本轮修尺子时抓到的 3 次真红）。

═══ 三、⛔ 分寸：这不是产品洞 ═══

`adopt_probe()` 的 `semantic_verified` 与 154 三档**命名冲突**，
但主流程随后按 `k` 分到 `nogold` 档 ⇒ 假鉴别力**没有**被报成
`disc_gold`。⇒ 准确结论是：

1. 189 的**离线反证组**少一格 `k` 值；`fake_disc_leaked=0` 只在那
   3 个合成 `k` 上成立，**不外推**到 135 主账的 `ok_nogold` 分布；
2. 189 的 `semantic_verified` 字段与 154 的「语义未证」档语义不自洽；
3. ⛔ **不是产品有 bug**，也不宣布「④ 放宽后收益变好 / 变坏」——
   本轮零 F2P、零收益读数。

⛔⛔ **本轮一个字节都没改 189 已拍板的语义**：`adopt_probe()` /
`probe_context_gate.py` / `inliner_relax_census.json` 全部未动。
给 `adopt_probe` 补 `ok_nogold` 分支、或给 189 反证组补样本，
都属于**改判据语义**（第 34 条）⇒ **另一次需拍板的产品口径变更**，
不擅自开工。

═══ 四、契约、反证与静态四项 ═══

`tests/contract_nogold_gap_test.py` **58 项 A/B + 6 项 C 全绿 0 skip**
（B39–B41 是同源实算：用产品函数重算 3 行存档并逐字段对拍，
使事故版补丁有牙）。`/tmp/r111_falsify.py` 注入反证全中：
阶段 1 `58/58` 逐条置 `False` 恰好该项转红、阶段 2 `55/55`
篡改存档字段、阶段 2b `4/4` 事故版产品函数（含 B4 型「喂过滤
rows」同源反证）、阶段 3 `6/6` C 组完整真跑逐条撤回，
基线 `FAILS=[]`、`FALSIFICATION_OK=True`。
⛔ 单次契约 52s 全耗在 `require_baseline()` 的 3 仓库 census ⇒
沿用 r109 分层反证（一次真实验锚读数缓存、同进程跑 C 组、不
spawn 子进程），不是把验锚跳过。

`closure` **23/23 true**、验锚 `OK 3/3 diffs=0`、真 3.9.6
`ast.parse(feature_version=(3,9))` 对 2 个新 `.py` 全 OK、
裸 `noqa` 0、`diff --check` rc=0、待提交文件 `scan_text()` 零命中
并带正例反证（C5 同时证明 3 个新文件都在 A1 候选面）。

**新设施**：`scripts/probe_nogold_gap.py`、
`scripts/nogold_gap_census.json`（口径 `v1` 另存）、
`tests/contract_nogold_gap_test.py`。

═══ 五、拍板清单（未变，另加一条）═══

本轮是**纯只读取证**，不构成新拍板项、不推翻 186 / 187 / 188 / 189。
② 多步状态序列 ③ CI 先 `bootstrap` ⑤ 放宽 / 降级 deny-modules
—— **3 项一律未开工**（⑤ 属安全边界、需显式审批）；
① 已取证收口、④ / ⑥ 已落地。
⛔ 新增一条需拍板候选：**修 `ok_nogold` 的 ledger 语义 / 补 189 反证组**
（改判据语义，未经拍板不动）。

### 191. ⛔⛔ **190 的「两口径」只切了 4 位 policy 中的 1 位；另 3 位所需的整段源码在 135 主账上 0/135 可得**（2026-11-14）

═══ 一、起点：189 说「四条开关逐条有牙 4/4」，190 报「两口径 verified 60→60」 ═══

189（r110）把四条自限做成 `RelaxPolicy` 四个布尔位，用
6 策略 × 6 合成样本 = 36 行钉出 `switch_teeth 4/4`，并声明
「低层规则仍严格 ⇒ `--strict` 逐字回 `0000`，旧读数可复算」。
190（r111）把 177 主账 135 条逐条同源重放，报两口径
`verified 60→60`、`counts_disc` 变化 0、`n_newly_verified=0`，
并写明「135 行 ledger 名字全变 ≠ 新采纳」。

⛔ 本轮**纯只读取证**只查一件从未量过的事：
**190 的「两口径」到底切了几位开关**。

从**产品自己的 AST** 抽四位字段与其读取函数（不手写词表）：

| 位 | 字段 | 产品源码里的读取点 | 190 B 账是否触达 |
|---|---|---|---|
| ① | `cross_scope` | `merge_bindings` | 否 |
| ② | `first_rhs` | `bindings_for` | 否 |
| ③ | `allow_unstable` | `main`（主流程）/ `probe_inliner_relax.py::evaluate_case` | 否 |
| ④ | `no_gold_gate` | `adopt_probe` | **是** |

190 B 账的调用链只有 `scoped_assertions` / `classify_probe` /
`adopt_probe`，其中**只有 `adopt_probe` 接 `policy`**，且该函数体里
只读 `policy.no_gold_gate` ⇒ **触达 1/4 位**。

⛔⛔ 分寸（本轮最要紧的一句）：**另三位在产品主流程里真的有读取点**，
只是 190 这把**离线重放尺子**没走到 ⇒ 这是**尺子的代表性边界**，
不是产品洞（与 190「不是产品洞」同向），也不推翻 189 的语义。

═══ 二、四本账（⛔ 不合并成布尔）═══

| 账 | 做法 | 封闭读数 |
|---|---|---|
| **A 作用点** | AST 从 `class RelaxPolicy` 抽 4 位、从两份产品/量具源码抽 `policy.<field>` 读取点、从 190 `account_b()` 抽 `CG.*` 调用链、用产品函数签名判谁接 `policy`；同一抽取器喂 4/4 正例 + 0 反例 | 4 位各有读取点；B 账 3 个调用、1 个接 policy；`fields_read_by_b190=["no_gold_gate"]`；**reach `1/4`**、unreachable 3 位；正例 `4/4` 命中 / 反例 `0` |
| **B 可得性** | 另三位所需输入键从**产品函数签名 AST 派生**（`test_src` / `envs` / `unstable_runs`），135 行逐行查；按 `k` / `verdict` 分层；189 的 `CASES` 从量具源码 `literal_eval` | `0/135` 行具备任一输入、三键各 `0`；`by_k = UNSPLITTABLE 41 / none 72 / ok_nogold 22`、`by_verdict` 和 135 封闭；189 的 6 个合成 case `6/6` 有 `src` + `unstable_runs`，但其完整 `src` **只在量具源码里**，189 存档只记 6 个 id、`0` 个 src |
| **C 逐行** | 135 行同源重放（`got` 只取存档已记录值，零沙箱），逐行对拍 `(ledger, verified, counts_disc)`；按 `(k, unstable, disc)` 分 6 组；与 190 B 账逐行对拍；4 类合成行注入证明翻转探测器不是死代码 | `ledger_changed 135` / `verified_flip 0` / `counts_disc_flip 0`；分组和 135；与 190 逐行一致 `135/135`；翻转探测器 `4/4` 有牙（事故版恒同 `adopt_probe` ⇒ `teeth=0`） |
| **D 边界** | 磁盘 hash、superseded 登记、三分母双源、尺子自身 AST 自检、验锚 | 默认 `1111` / `--strict` `0000`；3 份旧存档 sha 与登记逐字一致；`135 / 119 / 94` 分开且 `rows` 与 `summary.n_rows` 双源相等；尺子无 `eval/exec/环境模块`；验锚 `OK 3/3 diffs=0`；真实 expr / commit / F2P / 收益全 0 |

⛔ **C 账补的是 190 只报聚合的粒度**（r110 立的「聚合数相同 ≠
开关恒真，要按 case 逐行对拍 outcome」）：135 行逐行改名，
`verified` 与 `counts_disc` 逐行零翻转。但这**只说明「`no_gold_gate`
这一位 + 这批 `k` 分布」下构造必然**；反证组证明探测器能检出翻转，
⛔ 绝不外推到四位开关，也不读成「④ 在真实主账上没有新采纳」。

═══ 三、⛔ 分寸：不是产品洞，也不是「没差异」═══

1. **190 的结论方向不变，适用边界收窄**：`verified 60→60` /
   `n_newly_verified=0` 是**一位开关**在 177 主账上的读数；
   「两条口径覆盖四条自限」这个印象不成立。
2. **0/135 是输入不可得，不是差异为 0**（契约⑤：缺失不得被读作
   否定）。另三位要重放必须拿到整段 `test_src` 与两遍稳定性读数，
   而 177 主账存档只有抽好的单条 `stmt` + `gate` 字符串。
3. **189 的 `switch_teeth 4/4` 仍是真的，但只在 6 个合成 case 上**：
   那 6 个 case 是唯一具备完整 `src` 的输入，与 135 条真实主账
   **不同分母**（186 的取样代表性教训、187 的 n=6 不外推）。
4. ⛔ **不报收益、不宣布 ④ 有效 / 无效**；`RelaxPolicy` /
   `adopt_probe()` / `probe_context_gate.py` / 189 与 190 存档 /
   `aether/` 一个字节未改；§183 禁令面零触碰（真实 expr、
   真实 commit、F2P 全 0）。
5. 要在真实主账上补出四位开关的读数，属**改判据语义**（第 34 条）
   ⇒ 另一次需拍板，本轮不动。186–190 均不被推翻。

═══ 四、契约、反证与静态四项 ═══

`tests/contract_policy_reach_test.py` **A–G 59 项 + F 组 6 项
= 65 项全绿 0 skip**。⛔ G 组是同源实算（不读存档结论字段），
专供事故版补丁打红；F3 的 4 行实算取样**必须含「可拆 + `got`
有记录」的一行**（i=3，22 条 `ok_nogold` 之一）。

`/tmp/r112_falsify.py` 注入反证全中：阶段 1 `59/59` 逐条置
`False` 恰好该项转红、阶段 2 `51/51` 篡改存档字段、阶段 2b
`6/6` 事故版产品函数、阶段 3 `6/6` F 组同进程逐条撤回，
基线完整真跑 `FAILS=[]`、`FALSIFICATION_OK=True`。
⛔ 沿用 r109/r111 分层反证：一次真实验锚读数缓存 + 同进程跑
F 组，不 spawn 子进程（单次契约 50–60s 全耗在 3 仓库 census）。

⛔ 尺子自身 **2 次真红**如实留痕（第 34 条修尺子、不放宽断言）：
① F3 实算行少了 `unstable` / `disc` 两个字段 ⇒ 逐字段对拍不等，
补字段；② 反证组 3 个取样行 `got_fixed` 全为空、原本 `k` 就是
`none` ⇒ `classify_probe` 恒返 `"none"` 的事故版在构造上改不动
任何一行（假绿），补 i=3 后 `6/6`。两次都改尺子，没放宽断言。

静态四项：真 3.9.6 `ast.parse(feature_version=(3,9))` 对 2 个
新 `.py` 全 OK、裸 `noqa` 0、`diff --check` rc=0、A1 扫描面
`n_scanned=347`、3 个待提交文件全在候选面且 `scan_text()` 零命中
+ 正例反证命中。`closure 36/36`、尺子重跑幂等、验锚
`OK 3/3 diffs=0`。

**新设施**：`scripts/probe_policy_reach.py`、
`scripts/policy_reach_census.json`（口径 `v1` 另存）、
`tests/contract_policy_reach_test.py`。

═══ 五、拍板清单（未变，仍是 4 条）═══

本轮是**纯只读取证**，不构成新拍板项。② 多步状态序列
③ CI 先 `bootstrap` 再跑 H 组（需 workflow scope PAT）
⑤ 放宽 / 降级 deny-modules（安全边界、需显式审批）
—— **3 项一律未开工**；① 已取证收口、④ / ⑥ 已落地；
⛔ 另有 190 留下的「修 `ok_nogold` ledger 语义 / 补 189 反证组」
一条，合计 4 条待拍板。

### 192. ⛔⛔ **189 的「四条全放宽且默认生效」只有三类证据：静态 AST / 零沙箱合成 / 零沙箱离线；产品主流程运行证据 0 份**（2026-11-14）

═══ 一、起点：191 只证明「源码 AST 里四位各有读取点」 ═══

189（r110，用户二次逐字拍板）把四条自限做成 `RelaxPolicy` 四个
布尔位，默认 `RELAXED` 签名 `1111`、`--strict` 逐字回 `0000`，
并声明「四条全放宽且默认生效」。190 报两口径 `verified 60→60`；
191（r112）把 190 的 reach 量成 `1/4`，同时明确**四位在产品源码
里各有读取点**。

⛔ 契约⑤：**静态不得声称看到了运行**。191 的 `4/4` 是 AST
读取点，不是运行时走到；而 189 拍板里「**默认生效**」这半句，
从未被按**证据类型**分层量过。本轮**纯只读取证**只查这一件：
「默认生效」由哪几类证据支撑、产品主流程运行证据有几份。

便宜对照（零沙箱）先定方向：

| 证据面 | 实际读数 | 能不能算「主流程运行」 |
|---|---|---|
| 产品 AST | 四位 `policy.<field>` 各有读取点 `4/4` | 否（静态） |
| 189 C 账 | 真跑 `run_all` **2 次** | 否：`run_all(source, items, timeout, pkg)` 签名**没有 `policy`** ⇒ 对四位触达 `0/4` |
| 190 / 191 | 零沙箱离线重放 135 主账，reach `1/4` | 否（离线） |
| 产品主流程 | `main()` 唯一接 `resolve_policy(args.strict)`；`--repo` required、会遍历真实 commit / expr | 属 §183 禁令面，**189 / 190 / 191 三轮 0 次运行** |

`scripts/*.json` 共 29 份，排除本轮自身产物后 28 份里，
`main() --out` 产物形态（`policy + stats + per_commit`）**0 份**；
探测器先喂合成正例证明能命中（零命中先证查询能命中，第 133 条）。
⛔⛔ **`0` 是「运行证据 0 份」，不是「默认没生效」**。

═══ 二、四本账（⛔ 不合并成布尔）═══

| 账 | 做法 | 封闭读数 |
|---|---|---|
| **A 接入点** | AST 同源抽四位字段 / 读取函数 / `resolve_policy` 调用点；`is_call_to()` 同时认 `name(...)` 与 `mod.name(...)`；**显式排除自身量具 + 契约 2 个模块**（否则契约文件自己成第 7 个调用点 ⇒ 分母漂移、F3/F6 恒红），排除项写进 A 账与 closure `a16` | 4 位 / `readers`：`cross_scope→merge_bindings`、`first_rhs→bindings_for`、`allow_unstable→evaluate_case, main`、`no_gold_gate→adopt_probe`；`n_call_sites=5`（5 个文件）、`n_attribute_form_sites=4`、`production_entry_calls=["main"]`、`n_production_entry_files=1`；`run_all.args=["source","items","timeout","pkg"]`、`has_policy=false`；`main --repo` required、`__name__ == "__main__"` guard 在位 |
| **B 运行证据** | 扫描 `scripts/*.json`，按形态判 `main()` 产物；189 C 账源码级核对 | `n_all_json_in_scripts=29` → 排除自身产物 → `n_archives_scanned=28`（幂等）；22 份 dict 的 `has_main_product_keys` / `has_policy_field` 全 `false`、6 份顶层 list 记「**不适用**」（契约⑤：缺键不得读作零命中）；`n_archives_with_per_commit=1`（`criteria_gate_census.json`，无 `policy`）；探测器 `teeth=True`；189 C 账 2 次 `run_all` 全是合成 `f(3)`、真实 expr 0 / commit 0；**`n_main_runtime_evidence=0`** |
| **C 四层 reach** | 四条链各按**本链实际调用到的函数**对拍四位字段，calls 全从源码 AST 派生 | `static 4/4`（AST，非运行）/ `synthetic_189 4/4`（36 行 / 6 合成 case）/ `offline_190_191 1/4`（与 191 逐字一致）/ `production_main_runtime 0/4`；四层分母不同（静态源码 / 6 合成 case / 135 主账 / 真实主流程），`denominators_different=true`、`merged_into_bool=false`；`synthetic` 7 个 calls、`offline` 3 个 calls |
| **D 边界** | 策略签名、三分母双源、superseded、验锚、自身沙箱自检 | 默认 `1111` / `--strict` `0000` **只在纯函数层可复算**（F4 事故版恒返 `STRICT` ⇒ 同源实算 `resolve_default` 翻到 `0000`）；`135 / 119 / 94` 分开且 `rows` 与 `summary.n_rows` 双源相等；superseded `3/3` sha 对拍；验锚 `OK 3/3 diffs=0`；尺子零 `eval/exec/环境模块`；真实 expr / commit / F2P / 收益全 0 |

═══ 三、⛔ 分寸：证据类型边界，不是产品洞 ═══

1. 本轮量的是**证据类型**，不是开关状态。`resolve_policy(False)`
   返回 `RELAXED` 在纯函数层可复算；据此说「默认没生效」是越界推论。
2. 静态 `4/4` 只表示四位各有读取点；按契约⑤，不得声称看到了运行。
3. 189 C 账那 2 次真跑是**合成装置自检**，`run_all` 不接
   `policy` ⇒ 对四位触达 `0/4`；不能拿它当主流程运行证据。
4. `0/28` 是「没有该类产物」，不是「差异为 0」；6 份顶层 list
   的缺键按「不适用」记（190 的同源教训）。
5. 唯一能补出产品主流程运行证据的入口是 `main() --repo`，会碰
   真实 commit / expr ⇒ §183 禁令面，**本轮零触碰**。
6. ⛔ **不推翻 186–191、不改 189 语义、不报收益、不宣布 ④
   有效 / 无效**；`aether/`、`probe_context_gate.py`、
   189 / 190 / 191 存档一个字节未改。

═══ 四、契约、反证与静态四项 ═══

`tests/contract_default_effect_test.py` **A–E 100 项 + F 组 6 项
= 106 项全绿 0 skip**。⛔ F3 是同源实算（不读存档结论字段），
专供事故版补丁打红；F4 事故版恒返 `STRICT`；F5 探测器正例命中 /
真实存档全不命中（证明 `0` 不是恒空）；F6 一次真实验锚读数 +
尺子同源重算幂等 + `closure 49/49` + A1 三文件纳入。

`/tmp/r113_falsify.py` 注入反证全中：阶段 1 `100/100` 逐条置
`False` 恰好该项转红、阶段 2 `83/83` 篡改存档字段、阶段 2b
`6/6` 事故版产品 / 尺子函数（均打红 F3 同源实算）、阶段 3
`6/6` F 组同进程逐条撤回，基线完整真跑 `FAILS=[]`、
`FALSIFICATION_OK=True BAD=[]`。沿用 r109/r111/r112 分层反证：
一次真实验锚读数缓存 + 同进程跑 F 组，不 spawn 子进程。

⛔ 尺子 / 契约自身 **6 类真红**如实留痕（第 34 条：修尺子、
不放宽断言）：
① 首跑 `41/43`：`fields_reached_by()` 把量具 `evaluate_case`
硬编码进所有链 ⇒ 190/191 离线链误含 `allow_unstable`（`2/4`）；
改成本链实际调用集合 ⇒ 复跑 `43/43`、`offline 1/4`。
② `superseded` 首版把登记簿 `archives` 猜成 dict ⇒ 真红；改按
`archive_sha256_at_registration` 逐份对拍磁盘 sha ⇒ `3/3`。
③ `resolve_policy` 抽取器只认 `ast.Name`，漏
`CG.resolve_policy(...)` 属性形式 ⇒ 新增 `is_call_to()` 同时认
`ast.Name` / `ast.Attribute` + 属性正例 `attr_form_teeth` ⇒ `46/46`。
④ 契约文件自身成为第 7 个调用点，分母漂移使 F3/F6 恒红 ⇒
新增 `SELF_MEASURE_MODULES` 显式排除量具 + 契约 2 个模块，
排除项写进 A 账与 closure `a16` ⇒ `49/49`。
⑤ 契约首跑 A23 / F3 / F6 真红：A23 断言文案写成「非运行」而
boundary 逐字是「读取点存在 ≠ 运行时走到」；F3/F6 同上条分母。
⑥ 反证阶段 2 只有 `82/83`：B6 初版只断言 `len(shapes)==28`、
篡改内容打不红 ⇒ 加强为「22 份 dict 零命中 + 6 份非 dict 标
不适用」，复跑 `83/83`。另有一次契约进程被并发资源争用
SIGTERM(137)，单独重跑给足 timeout ⇒ 106 全绿（环境性，非产品）。

静态四项：真 3.9.6 `ast.parse(feature_version=(3,9))` 对 2 个
新 `.py` 全 OK、裸 `noqa` 0、`git diff --check` rc=0、A1 扫描面
`n_scanned=348` / 候选面 `n_candidates=350`、4 个待交付文件
（含 `README.md`）全在候选面且 `scan_text()` 零命中 +
正例反证命中 1。`closure 49/49`、尺子重跑 sha 幂等
（`c08618ed…`）、验锚 `OK 3/3 diffs=0`。

**新设施**：`scripts/probe_default_effect.py`、
`scripts/default_effect_census.json`（口径
`default_effect_census/v1` 另存）、
`tests/contract_default_effect_test.py`。

═══ 五、拍板清单（未变，仍是 4 条）═══

本轮是**纯只读取证**，不构成新拍板项。② 多步状态序列
③ CI 先 `bootstrap` 再跑 H 组（需 workflow scope PAT）
⑤ 放宽 / 降级 deny-modules（安全边界、需显式审批）
—— **3 项一律未开工**；① 已取证收口、④ / ⑥ 已落地；
⛔ 另有 190 留下的「修 `ok_nogold` ledger 语义 / 补 189 反证组」
一条，合计 4 条待拍板。⛔ 补产品主流程运行证据须跑
`main() --repo`、碰 §183 禁令面，属**取证面授权**而非改判据
语义；未经显式拍板一律不跑，不并入上述 4 条。

### 193. ⛔⛔ **192 的「运行证据 0 份」是判据自锁下的构造必然：`0/28` 不具鉴别力**（2026-11-14）

═══ 一、起点：192 的 B 账把「没跑过」操作化成了「磁盘上没找到」 ═══

192（r113）把 189「默认生效」拆成四层 reach，报「产品主流程运行
证据 0 份」。其中 **B 账**在 `scripts/*.json`（29 份排除自身产物
后 28 份）里找含 `per_commit / stats / policy` 三键的
`main() --out` 产物，读数 `0/28`，并用手写正例证明探测器「有牙」。

⛔ 本轮**纯只读取证**只量一件从未量过的事：
**那个 `0` 能不能区分「主流程没跑」与「主流程跑了但产物没落进扫描面」**。

便宜对照（全部 AST / 存档同源，零沙箱、零真实 commit）：

| 检查 | 产品源码实际 | 192 B 账隐含假设 |
|---|---|---|
| 写盘键 | `main()` 写 **5 键** `policy/tally/stats/per_commit/rows` | 探测器 3 键（**子集 ⇒ 形态能命中，不是错配**） |
| 是否写盘 | `--out` 默认 `""`，写盘包在 `if args.out:` 里 ⇒ **默认不写盘** | 隐含「跑过就会留 JSON」 |
| 写盘路径 | `Path(args.out)`，由调用者任意给定 | 只 glob `scripts/*.json` |
| 扫描面 | 全仓 `.json` **1280** 份 | `scripts/` **29** 份，覆盖 `2.27%` |

反事实：把产品真实 5 键产物放 `/tmp`，192 的 `archive_shape()`
**能识别**（`has_main_product_keys=True`），但 `scripts/*.json`
glob **看不到** ⇒ B 账仍报 0。

⛔⛔ 分寸：`0/28` 不是「没跑过」的独立证据，而是**判据自锁下的
构造必然**（第 122 条、第 66 条）。第 133 条「零命中先证查询能
命中」的深层版是——正例必须与**被测对象真实形态 + 真实可达路径**
同源，否则「有牙」只证明探测器认得自己造的字串。

═══ 二、四本账（⛔ 不合并成布尔）═══

| 账 | 做法 | 封闭读数 |
|---|---|---|
| **A 产品形态** | AST 从 `main()` 抽 `write_text(json.dumps({...}))` 的键、`--out` 默认、`if args.out` guard、`Path(args.out)` 目标；从 192 尺子源码 AST 抽 `MAIN_PRODUCT_KEYS` 与 `fake` 正例键（不手写词表） | 产品 5 键 / 探测器 3 键、覆盖 `3/5`、缺 `tally, rows`；`out_default=""`、guard True、target `args.out`；正例是**字面量**而非产品 AST 派生；抽取器 `4/4` 正例 + `0` 反例 + 属性形式有牙 |
| **B 扫描面** | 全仓 `*.json` 分层，显式排除 `.git/node_modules/__pycache__` 与**自身产物**（幂等）；glob 口径从 192 `account_b()` 函数体 AST 抽、排除项双源读 192 存档 | `1280 = scripts 29 + data/rea 1197 + 其他 54`；覆盖 `0.0227`；192 B 账扫 28 份；⛔ 54 份非 scripts 非 rea 的 JSON 全在 glob 之外 |
| **C 反事实** | 四世界喂**同一个 192 判据**（`archive_shape()` + `scripts/*.json` 路径谓词）；产物用产品 AST 抽的 5 键构造（值全 `None`，只看顶层键），W2 是**虚拟路径**、不真写 V6 | `W0 0 / W1 0 / W2 1 / W3 0`；3 个零世界里 **2 个是「已运行」** ⇒ `discriminates=False`；W2 命中 1 证明探测器有牙，但**牙只在路径落进 `scripts/` 时才咬得到** |
| **D 边界** | 策略签名、三分母双源、superseded、验锚、自身沙箱自检 | 默认 `1111` / `--strict` `0000` 只在纯函数层可复算；`135 / 119 / 94` 双源相等；superseded `3/3`；验锚 `OK 3/3 diffs=0`；尺子零 `eval/exec`；真实 expr / commit / F2P / 收益全 0 |

C 账四世界（⛔ 同一个 `0` 兼容多种真值）：

| 世界 | 真值 | B 账命中 |
|---|---|---|
| W0 未运行 | 没跑 | `0` |
| W1 已运行、`--out` 写到仓库外 | **已跑** | `0` |
| W2 已运行、`--out` 写到 `scripts/` | **已跑** | **`1`** |
| W3 已运行但没传 `--out`（默认不写盘） | **已跑** | `0` |

═══ 三、⛔ 分寸：收窄证据支撑，不推翻结论方向 ═══

1. **192 的结论方向不变**：「产品主流程运行证据 0 份」仍成立
   （189 / 190 / 191 三轮确实没跑 `main()`）。但撑住它的应是
   **A 账**（唯一入口 `main()` + `--repo` required + §183 禁令面）
   与 **C 账**（runtime 层无调用链），**不是 B 账的磁盘零命中**。
2. **不是产品洞**：`main()` 的 `--out` 设计本身无错；缺口在
   **量具的零命中判据**。也不是「默认没生效」。
3. **形态不是错配**：3 键是 5 键的子集，产品真实产物能被识别；
   问题在**可选写盘 + 路径自由度 + 扫描面**三者叠加。
4. `0/28` 是「该面内没有该类产物」，不是「运行证据为 0」的完备
   枚举；缺产物 / 缺键按契约⑤记「不适用」，不读成零命中。
5. ⛔ **不推翻 186–192、不改 189–192 语义 / 存档、不报收益、
   不宣布 ④ 有效 / 无效**；`aether/` 与 189–192 存档零回写，
   §183 禁令面零触碰。补主流程运行证据须跑 `main() --repo`，
   属**取证面授权**、需显式拍板。

═══ 四、契约、反证与静态四项 ═══

`tests/contract_zero_discrimination_test.py` **A–E 111 项 +
F 组 6 项 = 117 项全绿 0 skip**。⛔ F3 同源实算（不读存档结论
字段）专供事故版打红；F4 事故版恒 False 谓词 ⇒ W2 归零、探测器
牙齿翻转；F5 产品真实形态能识别但路径不在 glob（证明 `0` 不是
恒空）；F6 一次真实验锚读数 + 尺子同源重算 + `closure 47/47`
+ A1 四文件纳入。

`/tmp/r114_falsify.py` 分层反证全中：阶段 1 `111/111` 逐条置
`False` 恰好该项转红、阶段 2 `127/127` 篡改存档字段、阶段 2b
`8/8` 事故版产品 / 尺子函数（均打红 F3 同源实算）、阶段 3
`6/6` F 组同进程逐条撤回，基线完整真跑 `FAILS=[]`、
`FALSIFICATION_OK=True BAD=[]`。沿用一次真实验锚读数缓存 +
同进程 F 组，不 spawn 子进程。

⛔ 尺子 / 契约自身 **3 类真红**如实留痕（第 34 条：修尺子、
不放宽断言）：
① 首跑 `41/46`：`glob_pattern_in()` 全文件找第一个 `glob`，
抓到 192 **A 账**的 `glob("**/*.py")` ⇒ 路径谓词恒 False、
W2 误判 0；改限定在 192 `account_b()` 函数体，并新增
`glob_extractor_selfcheck()` 正例 / 反例 ⇒ 复跑 `47/47`。
② 反证首跑 `stage2=125/127`：W0/W3 的 `rel` 字段**无人断言**
⇒ 篡改打不红，补 `C32`；`stage2b=7/8`：契约与尺子各自
`_load` 了 `probe_default_effect.py`，是**两个模块实例**，
事故版 `archive_shape` 补丁打在错误实例上 ⇒ F3 恒绿；改为
复用 `pzd.PDE` 同一实例。
③ 反证 F4/F5 撤回补丁初版会连带打红相邻 F 项（不「恰好」）
⇒ F4 改计数器 wrapper（只让第 2 次 `account_c` 返回事故值）、
F5 改撤回 `scan_text`，`6/6` 恰好命中。

⛔ **首次全量验收 `125/126`（1 fail）与恢复**（如实留痕，
不是产品洞）：`contract_default_effect_test.py`（r113 契约）
F3/F6 真红、`same=False`。根因**不是环境**：本轮新尺子
`account_d()` 写了 `CG.resolve_policy(False/True).signature()`，
而 192 尺子 `resolve_policy_calls_all()` 按全仓 AST 数该函数
调用点、`SELF_MEASURE_MODULES` 只白名单排除自身 2 模块 ⇒
调用点文件数 `5→6` 漂移，192 A 账同源实算 / 幂等对拍双双转红。
按「⛔ 不改上游尺子（口径变更需拍板）」，**不改已提交的
192 尺子 / 存档 / 契约**，只把本轮 D 账改为直接取
`CG.RELAXED` / `CG.STRICT`（`resolve_policy()` 本就恒返这两个
常量，语义逐字等价）⇒ `len(rpc)` 回到 `5`、192 存档零回写，
单独重跑 r113 契约 `106/106`、F3/F6 恢复 PASS。
⛔ 另：验收后 `/tmp/realrepo` 三仓库 `.git/HEAD` 等文件缺失
（§181「基线三破」类已知环境事故，目录 mtime 与验收结束吻合；
非本轮产品改动），尺子 fail-closed **拒绝出读数** ⇒ 首轮
`closure / idem` 是旧存档的假读数，已作废；按「真实事故先
取证再恢复」用 `bootstrap --repo` 逐个重建（clone 后 checkout
到锚钉死 head、重建前验签、失败不替换现网），`verify` 恢复
`OK 3/3 diffs=0`、旧损坏基线另存备份，
`scripts/realrepo_baseline.json` 零回写。⛔ 本地恢复设施
≠ ③「CI 先 bootstrap 再跑 H 组」拍板项。恢复后尺子正式重跑
`rc=0` 写出新存档、`closure 47/47`、sha 幂等 `c9c528f8…`；
契约 117 项、反证四阶段、静态四项**全部重跑全绿** ⇒ 才第二次
启动全量验收。

⛔ **二次全量验收 `125/126`（1 fail）与环境恢复**（如实留痕）：
这次是 `contract_baseline_incident_test.py` 的 **C3/C4** 真红
（`54 pass / 2 fail`），C1/C2/C5 全绿、验锚仍 `OK 3/3`。
根因：本轮 3 次 `bootstrap` 把旧基线 `mv` 成新的
`*_broken_20261115_*` 骨架，而 §181 契约 C3 把「真实破坏态
骨架**恰好 3 份**」钉成快照判据，`find_broken_skeletons()`
扫 `<tempdir>/realrepo_bootstrap_*/*_broken_*` ⇒ 本机变 6 份
（3 份 `2026-11-10` 历史物证 + 3 份本轮新增）⇒ 判据对外部
残留敏感而转红。**不是产品洞、不是本轮取证结论有误**。
按「⛔ 不改上游尺子（口径变更需拍板）」不改该契约 / 存档，
只把本轮新增 3 份**改名归档**到
`r114_bootstrap_20261115_archive/`（零删除、原样保留、可逆），
扫描面恢复恰好 3 份历史物证；单独重跑该契约 `56/56` 全绿、
C3/C4 恢复 PASS、验锚 `OK 3/3 diffs=0`。
⛔ C3「恰好 N 份」对后续 bootstrap 残留**结构脆弱**，记为
已知开口（同 §181「骨架易失」），本轮**未改判据**。
⇒ 才第三次启动全量验收。

⛔ **三次全量验收 `103 pass / 23 fail` 与沙箱 shim 脱管**（如实
留痕，环境性、非产品洞）：这次是**大范围同时红**（前两次各 1
个 fail），23 个 fail 几乎全与 r114 无关，共同根因一条报错：
`PermissionError: Brokered host mkdir requires an available
runtime file rule`（`shim/sitecustomize.py::_brokered_os_mkdir`）。
后台验收进程树拿不到 broker runtime file rule ⇒ `os.mkdir` /
`tempfile.mkdtemp` 被 shim 接管后集体崩溃，依赖临时目录的契约
连带转红（`contract_agent_test.py` 那类 `reward=0` 是同一根因，
`undeclared_modes=7` 亦为崩溃连带）。**便宜对照**：当前交互会话
单独重跑 `contract_backup_test.py` / `contract_auth_test.py`
都 `rc=0` 全绿 ⇒ 不是代码退化、不是 r114 改动。
按 `longrunning-python-service-ops` §1「沙箱 shim 劫持子进程」
取**最小改动**脱管：只从 `PYTHONPATH` 摘掉 shim 路径（其余环境
变量 / PATH **原样保留**），实测 `sitecustomize_loaded=False`、
`mkdtemp` 原生成功、崩溃契约转绿、stderr 无 shim 栈；
`check.py:302` 用 `subprocess.run(...)` 不传 `env` ⇒ 清洗传导到
全部契约子进程。⛔ 不改产品 / 判据 / 存档；是否动了判据读数，
由下面的**同源对拍**实证，不靠声明。

⛔ **四次全量验收（脱管）全绿**：`126/126 pass`、
`ok=True`、`exit_code=0`、err 仅 `PROCESS_EXIT=0`；新契约真跑
`58.97s`、总 `1526.99s`。与 r113 同源对拍 **125 个共享脚本
status / rc 零差异**；共享耗时 `1468.02s` vs r113 `2378.78s`
（`0.617×`，脱管后 shim 不再逐子进程拦截 ⇒ 环境差异、**非产品
退化**）。`undeclared_modes` `6→7` 多出的 1 项就是新契约本身
（与历轮 is_shape / form_boundary / loader_gate 同理；
`check.py:443` 的 `ok` 只看 `FAIL==0 / not all_skipped`，
不受该项影响）。前三跑红产物 `/tmp/r114_check_first.json`、
`/tmp/r114_check.json`、`/tmp/r114_check_final.json` 均留证。
⛔ **四次才收口**：三次红依次是「上游尺子分母漂移」（本轮
新文件引入）、「bootstrap 残留污染快照判据」（环境恢复连带）、
「后台 spawn 的 shim 劫持」（环境），**没有一次是产品洞或
本轮取证结论有误**；每次都先取证、再最小可逆恢复、复验全绿
后才重跑。

静态四项：真 3.9.6 `ast.parse(feature_version=(3,9))` 对 2 个
新 `.py` 全 OK、裸 `noqa` 0、`git diff --check` rc=0、A1 扫描面
`n_scanned=351` / 候选面 `353`、4 个待交付文件（含 `README.md`）
全在候选面且 `scan_text()` 零命中 + 正例反证命中 1。
`closure 47/47`、尺子重跑 sha 幂等（`c9c528f8…`）、验锚
`OK 3/3 diffs=0`。

**新设施**：`scripts/probe_zero_discrimination.py`、
`scripts/zero_discrimination_census.json`（口径
`zero_discrimination_census/v1` 另存）、
`tests/contract_zero_discrimination_test.py`。

═══ 五、拍板清单（未变，仍是 4 条）═══

本轮是**纯只读取证**，不构成新拍板项。② 多步状态序列
③ CI 先 `bootstrap` 再跑 H 组（需 workflow scope PAT）
⑤ 放宽 / 降级 deny-modules（安全边界、需显式审批）
—— **3 项一律未开工**；① 已取证收口、④ / ⑥ 已落地；
⛔ 另有 190 留下的「修 `ok_nogold` ledger 语义 / 补 189 反证组」
一条，合计 4 条待拍板。⛔ 补产品主流程运行证据须跑
`main() --repo`、碰 §183 禁令面，需**取证面显式拍板**。

### 194. ⛔⛔ **192 的四类证据分层漏了第五类：验收契约每次全量都真跑 `resolve_policy`；但补上后仍不能证明「默认生效」**（2026-11-15）

═══ 一、起点：192 把 5 个调用点全归静态 A 账 ═══

192（r113）把 189「默认生效」拆成四层 reach：静态 AST
`4/4` / 零沙箱合成 `4/4` / 零沙箱离线 `1/4` /
**产品主流程运行 `0/4`（证据 0 份）**。A 账记了
`resolve_policy` 的 **5 个调用点文件**，boundary 逐字写
「A 账纯 AST，零沙箱、零真实 expr、零真实 commit；
**读取点存在 ≠ 运行时走到**」。193（r114）进一步把
「补主流程运行证据」判为须跑 `main() --repo`、碰 §183。

⛔ 本轮**纯只读取证**只量一件从未量过的事：
**那 5 个调用点里，有没有在每次全量验收里真实运行过的？**
若有，它属于哪一类证据、能证明什么、**不能**证明什么。

便宜对照（全部 AST / 存档同源，零沙箱、零真实 commit）：

| 检查 | 实测 | 192 隐含假设 |
|---|---|---|
| 契约发现 | `aether/check.py::discover()` 用 `glob("contract_*_test.py")` | 调用点一律按静态读取点处理 |
| 5 点分层 | **2 个就是 `tests/contract_*_test.py`** | 未区分「会被全量真跑」 |
| 验收读数 | `contract_context_gate_test.py` `0.22s pass`、`contract_inliner_relax_test.py` `57.46s pass`（r114 全量） | 「运行时没走到」 |
| 产品自检 | `contract_context_gate_test.py::E1` 真跑 `CG.selftest()`；`selftest()` 内 J/K 各真跑一次 `resolve_policy` | 未计入 |
| 每次全量 | `resolve_policy()` **至少 6 次真实运行**（selftest 2 + 两契约各 2） | 四层里没有这一格 |

⇒ 第 187 条「求值判对 ≠ 鉴别力」的自指版：
**补证据格之前，先问它有没有牙**。`selftest()` 的 J/K
只比 `signature()` 字符串，A–O **15 条里没有一条**调
`adopt_probe`；而 191 认定主流程里唯一接 policy 的那位
恰是 `adopt_probe`。

═══ 二、四本账（⛔ 不合并成布尔）═══

| 账 | 做法 | 封闭读数 |
|---|---|---|
| **A 调用点分层** | 双源：192 存档 `resolve_policy_calls` 5 文件 + `check.py::discover()` glob 从源码 AST 抽（正例 / 反例有牙）；产品 `main()` 里 `policy` 的实参去向、`selftest()` 覆盖的函数集合同源 AST 抽 | `2 验收契约真跑 / 2 离线尺子 / 1 产品`（`main` 未跑、`selftest` 被 E1 真跑）；`main()` 把 policy 传给 `adopt_probe` / `bindings_for` / `merge_bindings` **3 处**，`run_all` 签名无 policy；`selftest()` 覆盖集**不含 `adopt_probe`**；分母仍 `5`、本轮新模块不在内 |
| **B 运行读数** | AST 按函数数 `resolve_policy` 调用；F 组计数器 wrapper **真跑** `CG.selftest()` 与 AST 对拍 | 产品 `selftest` 2 / `main` 1（未跑）/ 两契约各 2 / 两离线尺子各 2；计数器实跑 `2 == AST 2`；求值账 `15/15` 全绿；**每次全量 ≥6 次真实运行**；求值账与鉴别账分开 |
| **C 鉴别力** | 4 类事故版用 `setattr` 挂到 `CG`，逐个真跑 `selftest()` 看是否打红 | `A --strict 失效` → K 打红｜`B 默认 0000` → J 打红（**正例有牙**）｜`D bindings_for 忽略 policy` → O 打红｜⛔ **`C adopt_probe 忽略 policy` → `selftest()` 仍 True、恒绿** ⇒ `3 打红 / 1 恒绿`，`discriminates_adoption_chain=False` |
| **D 边界** | 策略签名取常量、三分母双源、superseded、验锚、自身沙箱自检、分母漂移自检 | 默认 `1111` / `--strict` `0000` 只在纯函数层可复算；`135/119/94` 双源；superseded `3/3`；验锚 `OK 3/3 diffs=0`；尺子零 `eval/exec`、零 `resolve_policy` AST 调用点；真实 expr / commit / `main() --repo` / F2P / 收益全 0 |

⛔ **本轮新文件一个 `resolve_policy(...)` 调用点都不新增**：
192 尺子 `resolve_policy_calls_all()` 按全仓 AST 数该函数
调用点、`SELF_MEASURE_MODULES` 只白名单排除自身 2 模块；
r114 首跑红已证新文件多写一处就会令 192 契约 F3/F6 分母
漂移。故一律用 `getattr(CG, "RELAXED")` 常量与
`setattr(CG, "resolve_policy", ...)` 事故版挂载达成语义等价，
`closure` 里 `a12/a13/d10` 三条钉死分母仍 `5`。

═══ 三、⛔ 分寸：补一格，不翻案 ═══

1. **192 的结论方向不变**：「产品主流程 `main()` 运行证据
   0 份」仍成立（189–193 确实没跑 `main() --repo`）。
   第五类证据是「**验收契约真跑产品模块**」，不是主流程。
2. **收窄 192 A 账判词**：「读取点存在 ≠ 运行时走到」不能
   一概而论——5 个调用点里 2 个由 `check.py::discover()`
   发现、每次全量真跑；产品 `selftest()` 被 `E1` 间接真跑。
   静态判词只对未进验收面的 3 个成立。
3. **收窄 193 口径**：「补运行证据须碰 §183」应限定为
   「补 `main()` **采纳链**运行证据」；`resolve_policy` 层级的
   运行证据**已有**、不需要 `--repo`、不碰 §183。
4. ⛔ **第五类证据不能证明「默认生效」**（本轮核心）：
   求值账 `15/15` 全绿，但鉴别账唯一恒绿恰是
   `adopt_probe` 忽略 policy ⇒ 缺口精确定位在**采纳链**；
   `selftest()` 的 J/K 只验签名，契约 F 组用的是合成常量
   `STRICT`/`RELAXED`，都没有覆盖
   「`main()` 里 `resolve_policy(args.strict)` 的结果传到
   `adopt_probe`」这条链。
5. **不是产品洞**：`selftest()` / 契约的设计本身无错；
   缺口在**证据类型分层漏了一格**与**该格的鉴别力边界**。
   也不是「默认没生效」。
6. ⛔ **不推翻 186–193、不改 189–193 语义 / 存档、不报收益、
   不宣布 ④ 有效 / 无效**；`aether/` 与 189–193 存档零回写、
   §183 禁令面零触碰。补采纳链运行证据仍须拍板。

═══ 四、契约、反证与静态四项 ═══

`tests/contract_selftest_evidence_test.py` **A–E 100 项 +
F 组 6 项 = 106 项全绿 0 skip**。⛔ F3 同源实算
（`live_recompute()` 不读存档结论字段）专供事故版打红；
F4 真跑 `selftest()` 计数器 + 默认态事故版打红；
F6 一次真实验锚 + `closure 44/44` + 分母仍 5。

`/tmp/r115_falsify.py` 分层反证全中：阶段 1 `100/100`
逐条置 `False` 恰好该项转红、阶段 2 `105/105` 篡改存档字段、
阶段 2b `8/8` 事故版函数（均令 `live_recompute()` 有差异）、
阶段 3 `6/6` F 组同进程逐条撤回且**每项恰好只红自身**
（F2/F4 用计数器 wrapper 避免连带相邻项），基线完整真跑
`FAILS=[]`、`FALSIFICATION_OK=True BAD=[]`。沿用一次真实验锚
读数缓存 + 同进程 F 组，不 spawn 子进程。

⛔ 尺子 / 契约自身 **3 类真红**如实留痕（第 34 条：修尺子、
不放宽断言）：① 首跑 `40/43`：superseded 首版误拿本尺子
24 键 `caliber` 去对拍 192 存档 14 键 ⇒ 多出的 10 键全成假
diff，改按 r114 口径逐份对拍 `archive_sha256_at_registration`
⇒ `3/3`；② 事故个数写死 `2/2`，实测 `bindings_for` 忽略
policy 会打红 selftest 的 O ⇒ `3 打红 / 1 恒绿`，并把
`main_policy_sinks` 与运行次数钉成具体读数；③ 反证
`stage2 103/105`：B/D 事故的 `n_fail_marks` 无人断言 ⇒ 补
`C12b / C16b`（反证取样覆盖缺口），复跑 `105/105`。

静态四项：真 3.9.6 `ast.parse(feature_version=(3,9))` 对 2 个
新 `.py` 全 OK、裸 `noqa` 0、`git diff --check` rc=0、A1
候选面 `356`（`n_scanned=354`）、4 个待交付文件（含
`README.md`）全在候选面且 `scan_text()` 零命中 + 正例反证
命中 1。`closure 44/44`、尺子重跑 sha 幂等（`a4921a65…`）、
验锚 `OK 3/3 diffs=0`。⛔ 改名只令存档
`caliber/scripts/probe_selftest_evidence.py` 一项 hash 变化
（尺子源码只改了 `OUT`），**其余全部字段逐字不变** ⇒ 四本账
读数零改动。

⛔ **全量首跑真红 1 项（非产品洞）**：首跑
`126 pass / 1 fail`、`ok=False`、`exit_code=1`，唯一红是
上游 `contract_zero_discrimination_test.py::F3`；单跑复现
`rc=1` ⇒ 排除 shim / 环境性。逐字段对拍只有
`scan_coverage` 漂移：实测 `0.0234` vs 193 存档 `0.0227`。
根因：193 尺子 `json_inventory()` 用
`len(scripts/*.json) / len(全仓 *.json)` 算覆盖率却把它
钉成常量；本轮新增 `scripts/selftest_evidence_census.json`
令分母 `1280→1281`、分子 `29→30` ⇒ `30/1281 = 0.0234`。
⛔ 处置**不改 193 尺子 / 契约 / 存档**（口径变更需拍板）：
本轮存档改名 `selftest_evidence_census.jsonl`（内容仍是
单个 JSON 对象、与历轮存档逐字同构；`candidate_files()`
只取 `tracked ∪ untracked`、不按扩展名过滤 ⇒ A1 候选面
不变），分子分母恢复 `29/1280 = 0.0227`。本轮尺子 `OUT`、
契约 `ARCH / PENDING` 同步；`CALIBER_FILES` 本就不含自身
存档（D20）、反证脚本无路径字面量 ⇒ 零额外改动。记为
**已知开口**：「193 把动态扫描面覆盖率钉成常量 ⇒ 此后
每轮新增 `scripts/*.json` 都会触发 F3 红」，不并入 4 条
拍板清单、不改判据、不报收益。单跑复核：193 契约
`rc=0`（`F3` 由 FAIL 转 PASS、`A–E 111 + F 6` 全绿）、
本轮契约 `rc=0`（`106` 项全绿），`json_inventory()`
实测 `1280 / 29 / 0.0227` 与 193 存档一致。

**新设施**：`scripts/probe_selftest_evidence.py`、
`scripts/selftest_evidence_census.jsonl`（口径
`selftest_evidence_census/v1` 另存）、
`tests/contract_selftest_evidence_test.py`。

═══ 五、拍板清单（未变，仍是 4 条）═══

本轮是**纯只读取证**，不构成新拍板项。② 多步状态序列
③ CI 先 `bootstrap` 再跑 H 组（需 workflow scope PAT）
⑤ 放宽 / 降级 deny-modules（安全边界、需显式审批）
—— **3 项一律未开工**；① 已取证收口、④ / ⑥ 已落地；
⛔ 另有 190 留下的「修 `ok_nogold` ledger 语义 / 补 189 反证组」
一条，合计 4 条待拍板。⛔ 补**采纳链**运行证据须跑
`main() --repo`、碰 §183 禁令面，需**取证面显式拍板**。

### 195. ⛔⛔ **194 的「唯一恒绿」只在选中的 4 类事故内成立；第五类「≥6 次真跑」是求值账，`0 次流入` 是构造必然**（2026-11-15）

═══ 一、起点：194 的鉴别账没有报覆盖比 ═══

194（r115）补上第五类证据「验收契约每次全量真跑产品模块」：
`check.py::discover()` 的 `glob("contract_*_test.py")` 收进
2 个含 `resolve_policy` 调用点的契约，`E1` 真跑 `CG.selftest()`、
J/K 各真跑一次 ⇒ **每次全量 ≥6 次真实运行**。C 账用
**4 类事故版**真跑 `selftest()`，得 `3 打红 / 1 恒绿`，
唯一恒绿是 `adopt_probe` 忽略 policy ⇒ 判词「缺口精确定位在
采纳链」。

⛔ 本轮**纯只读取证**只量一件从未量过的事：
**那 4 类事故、以及那 ≥6 次真跑，到底覆盖了默认 policy 对象
的多少条消费链？**

便宜对照（纯 AST / 零沙箱同源重放，零真实 expr、零真实 commit）：

| 检查 | 实测 | 194 隐含假设 |
|---|---|---|
| 4 位开关读取点 | `cross_scope`→`merge_bindings`(189)、`first_rhs`→`bindings_for`(203)、`allow_unstable`→`main`(464)、`no_gold_gate`→`adopt_probe`(257) | 4 类事故等价于 4 位开关 |
| `main()` 的 policy sinks | **`adopt_probe` / `bindings_for` / `merge_bindings` 共 3 个** | 只 patch 了前 2 个 |
| 补第 3 个 sink | `merge_bindings` 忽略 policy ⇒ `selftest()` **打红 L/M 2 条** | 「唯一恒绿」被当作全局结论 |
| 默认对象去向 | `resolve_policy()` 2 个调用点的返回对象 **0 次**流入其它断言（J/K 只取 `.signature()`）；L/M/N/O 传 **4 处硬编码** `STRICT`/`RELAXED`（315/316/320/322） | ≥6 次真跑被当成「已消费」 |

⇒ 锚定契约④「暴露量 ≠ 使用量」的自指版：**真跑次数是曝光量，
不是「默认 policy 对象被消费」**。且按 193 的教训，
「0 次」必须先证伪它是不是判据自锁下的构造必然，才能下判。

═══ 二、四本账（⛔ 不合并成布尔）═══

| 账 | 做法 | 封闭读数 |
|---|---|---|
| **A 调用点分层** | 字段表从 `RelaxPolicy._fields` 同源取；`policy.<field>` 读取点、`main()` 里以 `policy` 为实参的调用点、`selftest()` 直接调用集、194 事故的 `_selftest_with("...")` 第一参数一律 AST 抽（正例 3 命中 / 反例 0 有牙） | 4 位 / 4 读取函数 / **3 sinks**；`selftest()` 只覆盖 `bindings_for` + `merge_bindings`（**2/4**），未覆盖 `adopt_probe` + `main`；194 事故覆盖 **2/3** sinks，本轮补 `merge_bindings` 后 **3/3**；192 分母仍 `5`，本轮 2 个新 `.py` 的 `resolve_policy` 调用点 **0** |
| **B 运行读数** | `setattr` 计数器 wrapper **真跑** `CG.selftest()`（不新增 AST 调用点）；5 类事故版逐个真跑；父节点类型判定返回对象去向 | 实跑 `2 == AST 2 == 194 存档 2`；求值账 `15/15` 全绿；`n_flowed_into_others = 0`（2 个 rp 的父节点都是 `ast.Attribute`）；硬编码常量 4 处；**4 打红 / 1 恒绿**，原 4 类逐字复现 194，新补 `E_merge_bindings` 打红 L/M ⇒ 唯一恒绿仍是 `adopt_probe` |
| **C 鉴别力** | 反事实四世界 × 「0 次流入」+ 事故正例 | `W0` 现状(0/完好/已跑)、`W1` 默认 0000(0/**破坏**/已跑)、`W2` 补绑定断言(**1**/完好/合成)、`W3` main 真跑(0/完好/合成)；**3 个零世界全部已运行、默认态既有完好又有破坏、零自然正例** ⇒ `discriminates=False`；正例有牙（W2=1 且 `B_default_0000` 打红） |
| **D 边界** | 策略签名取常量、三分母双源、superseded、验锚、`caliber` 与磁盘同源实算、自身沙箱自检 | 默认 `1111` / `--strict` `0000`；`135/119/94` 双源且互异；superseded `3/3`；验锚 `OK 3/3 diffs=0`；`caliber` 26 键逐键等于磁盘 sha；193 `json_inventory()` 实测 `1280/29/0.0227` 与存档一致；真实 expr / commit / `main() --repo` / F2P / 收益全 0 |

⛔ **本轮新文件一个 `resolve_policy(...)` 调用点都不新增**：
192 尺子 `resolve_policy_calls_all()` 按全仓 AST 数该函数
调用点、`SELF_MEASURE_MODULES` 只白名单排除自身 2 模块
（r114 首跑红已证多写一处即令 192 契约 F3/F6 分母漂移）。
故一律用 `getattr(CG, "RELAXED")` 常量与
`setattr(CG, "resolve_policy", ...)` 计数器 / 事故版挂载
达成语义等价，`D` 账自检 2 文件读数皆为 0、分母仍 `5`。

═══ 三、结论（收窄，不翻案）═══

1. **194「唯一恒绿」只是「被选中的 4 类事故」里的唯一**，
不是「3 个 policy sinks 里唯一」：补 `merge_bindings` 忽略
policy 会打红 L/M。反证组覆盖比须报 **2/3 → 3/3**；
`selftest()` 对 4 位开关读取函数也只覆盖 **2/4**
（`allow_unstable` 在 `main`、`no_gold_gate` 在 `adopt_probe`
均未被直接覆盖）。与 189「只测 3/4 个 k」同型：
⛔ 声称反证组有牙，先查覆盖了被测对象的几个返回值。
2. **第五类「每次全量 ≥6 次真实运行」是求值账**：J/K 只比
`signature()` 字符串，返回对象 0 次流入其它断言；L/M/N/O
传硬编码常量 ⇒ 默认 policy 对象从未流过 `selftest()` 的
4 条策略断言。按契约④，**真跑次数是曝光量，不是使用量**。
3. ⛔ **但「0 次流入」经反事实四世界检验是构造必然、不具
鉴别力**：3 个零世界全已运行、默认态既有完好又有被破坏，
唯一非零世界是人为补断言的合成世界（无自然正例）。
⇒ 既**不能**据此说「默认没生效」，也**不能**说「默认生效」；
不把 0 当证据（193 同款）。

⇒ 194 方向**不翻案**（`main()` 主流程运行证据 0 份仍成立、
缺口仍指向采纳链），只把判词从「缺口精确定位在采纳链」
收窄为「**缺口在默认 policy 对象 → 主流程消费链的绑定证据**」，
并补上覆盖比与证据类型边界。**不是产品洞、不报收益**；
`aether/` 与 189–194 尺子 / 存档 / 契约零回写、§183 零触碰。

═══ 四、设施 / 契约 / 反证 / 静态四项 ═══

**新设施**：`scripts/probe_policy_binding.py`、
`scripts/policy_binding_census.jsonl`（口径
`policy_binding_census/v1` 另存）、
`tests/contract_policy_binding_test.py`。
`closure 53/53`、尺子重跑 sha 幂等（`a18e88b5…`）、
验锚 `OK 3/3 diffs=0`。契约 **A–E 162 项 + F 组 6 项 = 168
全绿、0 skip**；F3 用 `live_recompute()` 不读存档结论字段、
19 项同源实算逐字段对拍，F5 A1 四文件纳入候选面。

注入反证 `FALSIFICATION_OK=True BAD=[]`：阶段 1
`162/162` 条 A–E 条件逐条置 `False` 恰好命中；阶段 2
全 **273** 个叶子字段逐一篡改，`264` 命中、`9` 个 MISS
全是事故 / 世界的 `description` 说明性留证文本，按契约⑥
「断言行为、不断言注释」**登记豁免**（`UNREG=0`）；
阶段 2b `8/8` 事故版函数补丁均令 `live_recompute()` 有差异；
阶段 3 `6/6` F 组同进程逐条撤回且**每项恰好只红自身**，
基线完整真跑 `FAILS=[]`。沿用一次真实验锚读数缓存 +
同进程分层反证，不 spawn 子进程。

⛔ 尺子 / 契约 / 反证自身 **4 类真红**如实留痕（第 34 条：
修尺子、不放宽断言）：① 尺子首跑 `47/53`——
`policy_object_flow()` 深搜把 `.signature()` 里的 rp 误判成
流入 `chk` 得 `2` 而非 `0`，改按**直接父节点**判定；
`denominators()` 误读顶层 `n_main`（实际在 `rows` /
`summary.n_main`），改 194 同源双源 ⇒ `52/53`
（余 `--no-anchor` 预期项）；② `anchor.repos` 首版存了
三仓库读数 dict，改成数量 `3/3` 与历轮同构；③ 契约首跑
2 红：`E10` 要求 verdict 含字面 `2/3` ⇒ 尺子把覆盖比写进
verdict；`F5` 用绝对路径比对 `candidate_files()` 返回的
相对路径 ⇒ 改 r115 同款；④ 反证首跑 `stage2 71 MISS`
（`caliber` 26 个只断言数量/格式、事故逐行 outcome 与
四世界逐字段无人断言）⇒ 补 `D37` caliber 与磁盘同源实算、
`A28–A32 / B36–B44 / C27–C31 / E16–E17` 共 23 条，
conditions `139→162`；`stage2b` 事故补丁返回空 dict 令
`live_recompute()` KeyError ⇒ 补保留 5 键真实形态；
`stage3` 只找到 `5/6`（F3 的 key 带 `%d` 是 `BinOp`，
AST 抽取器只认常量）⇒ 契约把数量移进断言值、key 固定
常量 ⇒ `6/6`。

静态四项：真 3.9.6 `ast.parse(feature_version=(3,9))`
对 2 个新 `.py` 全 OK、裸 `noqa` 0、`git diff --check`
rc=0、A1 候选面 `359`、4 个待交付文件（含 `README.md`）
全在候选面且 `scan_text()` 零命中 + 正例反证有牙。

⛔ **全量首跑真红 1 项（非产品洞、非判据洞）**：首跑
`127 pass / 1 fail`、`ok=False`、`exit_code=1`（128 runs），
唯一红是上游 `contract_assert_wiring_test.py`（`A2`
定位不到 `ck` 条件位 / `A4` 无法核条件位 / `B1`
失败不落地，3 红同源）；单跑复现 `rc=1` ⇒ 排除 shim /
环境性；与 r115 二次全量对拍 127 个共享脚本仅此 1 项
`status/rc` 有差异。根因：**本轮新契约漏了上游静态闸
要求的合规写法** —— 该闸扫全部 `contract_*_test.py`，
要求文件内可定位到 `def ck(name, cond, detail)`
（条件位按形参名 `ok` / `cond` 定位）、用
`fails.append(...)` 记账、且退出码路径引用该失败列表；
r115 契约以 `run_c()` 内嵌 `ck` + `return fails` 满足，
本轮首版写成 `C["F1 ..."] = expr` 字典收集 ⇒ 被判
「找不到 def ck(...)」。⛔ 处置**不改上游闸**：本轮契约
`run_c()` 改 r115 同构（内嵌 `ck` + `fails.append` +
`return fails`），`main()` 用 `allbad = bad + fbad`
决定退出码；反证阶段 3 抽取器同步从 Subscript 赋值
改为 `ck()` 调用（撤回第 2 个实参）。`CALIBER_FILES`
不含本轮契约 ⇒ 存档 sha `a18e88b5…` 逐字不变、
`closure 53/53`、验锚 `OK 3/3 diffs=0`；四本账读数
零改动。单跑复核：上游闸 `15/15` 全绿、本轮契约
`A–E 162 + F 6 = 168` 全绿、反证
`FALSIFICATION_OK=True BAD=[]`、静态四项全通过。
⛔ 新跨轮规则：**新契约必须先过
`contract_assert_wiring_test.py` 的 `ck` 合规形态**；
且本机 grep 是 toybox BRE、`\b` 不是词边界 ⇒ 判
「有没有 `ck`」要用 AST / `grep -E 'def ck\('`，
别用 `\bck\b`（本次首查即因此漏报 r115 契约的 `ck`）。

═══ 五、边界 / 开口 / 拍板清单 ═══

⛔ **r115 已登记开口本轮预防性绕开、未触发**：193
`coverage_scripts` 把动态量钉成常量 ⇒ 每轮新增
`scripts/*.json` 都会触发 F3 红。本轮新存档直接用
`.jsonl`（内容仍是单个 JSON 对象、与历轮存档逐字同构；
`candidate_files()` 不按扩展名过滤 ⇒ A1 候选面不变），
实测 `json_inventory()` `1280/29/0.0227` 与 193 存档一致，
193 契约单跑 `rc=0`（`A–E 111 + F 6` 全绿）。**不改 193
判据**，开口仍登记、不并入拍板清单。

⛔ 补**采纳链 / 默认对象消费链**的运行证据仍须跑
`main() --repo`、碰 §183 禁令面 ⇒ 需**取证面显式拍板**；
本轮零触碰。拍板清单未变，合计 **4 条**（② 多步状态序列
③ CI 先 `bootstrap` 再跑 H 组 ⑤ 放宽 / 降级 deny-modules
＋ 190 留下的 `ok_nogold` ledger 语义 / 189 反证组补样本），
一律未开工；① 已取证收口、④ / ⑥ 已落地。

### 196. ⛔⛔ **194/195 的第五类证据只验证 `signature()` 字符串：「签名对、4 位字段全错」的冒充对象仍 `15/15` 全绿**（2026-11-15）

═══ 一、起点：反证组从未覆盖过的事故形态 ═══

194（r115）补上第五类证据「验收契约每次全量真跑产品模块」：
每次全量 `resolve_policy` ≥6 次真实运行、`E1` 真跑 `CG.selftest()`；
195（r116）证明这 ≥6 次是**求值账**（J/K 只取 `.signature()`、
返回对象 0 次流入其它断言、L/M/N/O 传 4 处硬编码常量），
且「0 次流入」经反事实四世界检验是构造必然、不具鉴别力。

⛔ 本轮**纯只读取证**只量一件从未量过的事：
**那 15 条自检、以及全仓 `contract_*_test.py` 的断言面，
对「默认对象的 4 位字段语义」到底有没有牙？**
194/195 的 5 类事故全是「签名错」或「函数忽略 policy」；
从未注入过「**签名完全正确、字段语义完全错误**」的冒充对象。

便宜对照（纯 AST / 零沙箱同源重放，不碰真实 expr / commit / §183）：

| 检查 | 实测 | 隐含假设 |
|---|---|---|
| `selftest()` 15 条 `chk` 分形态 | 签名字符串 **2**（J/K）、硬编码常量驱动 **4**（L/M/N/O）、其它 **9**（A–I）、字段级 **0** | 「真跑 15 条」等于「验了 4 位开关」 |
| 全仓 **127** 份契约的 `ck/chk` 条件位 | 字段级断言 **1** 条（`contract_context_gate_test.py::F5` 的 2 处 `CG.STRICT` / `CG.RELAXED` 的 `allow_unstable`）、签名字符串 **2** 条、**指向默认对象的字段级断言 0 条** | 契约层存在默认态字段语义证据 |
| `Impostor` 事故 | `signature()` 逐字回 `"1111"` / `"0000"`，4 位字段**全 False** ⇒ `selftest()` **15/15 全绿**、签名条件 **2/2 全绿** | 第五类证据能证明「默认生效」 |
| 对照事故 | 签名恒返严格态 ⇒ 打红 **1** 条；`adopt_probe` 忽略 policy ⇒ **恒绿**（逐字复现 194） | 反证组本身有牙 |

⇒ 锚定契约④「暴露量 ≠ 使用量」与第 187 条「求值判对 ≠ 鉴别力」：
**签名字符串判对，与「4 位字段语义正确」是两件事**；
而按第 193 条，这个「零鉴别力」必须先证伪是不是
断言面结构造成的构造必然，才能下判。

⛔ 口径边界：断言面只扫 `ck/chk` 的**条件位**（AST 同源抽取，
字段表取自 `RelaxPolicy._fields`）。192 的 5 个 `resolve_policy`
调用点里，`contract_inliner_relax_test.py::W["C6"]` 与
`contract_default_effect_test.py::live_recompute()` 是
**字典 / 实算值**，不在 `ck/chk` 条件位 ⇒ 不计入断言面；
抽取器带 4 个合成正例 / 反例证明能分别命中「字段级 /
签名级 / 默认对象字段 / 常量字段」，不是恒空。

═══ 二、四本账（⛔ 不合并成布尔）═══

| 账 | 做法 | 封闭读数 |
|---|---|---|
| **A 断言面** | `selftest()` 15 条 `chk` 分形态（局部名 `bs/br` 溯源到 `STRICT`/`RELAXED` 赋值）、全仓 127 份契约 `ck/chk` 条件位分形态、字段 Attribute 再分「钉硬编码常量 / 钉默认对象 / 其它」、192 的 5 个调用点文件用 **192 尺子自带白名单**双源对拍 | `2 / 4 / 9 / 0`；契约字段级 1 条（2 处 Attribute 全钉常量）、默认对象字段级 **0**、签名 2；调用点 `live 5 == archive 5` |
| **B 运行读数** | 计数器 wrapper 真跑 `selftest()`（不新增 AST 调用点）；`setattr` 挂 `Impostor` 事故版真跑；签名条件在事故版作用域**内**动态重放；事故对象 4 位字段直读；两类对照事故 | 基线 `15/15` 绿、真跑 `2` 次；事故版 `15/15` 绿、打红 **0**、`signature "1111"`、4 位全 False；签名条件 `2/2` 绿；对照 `1` 红 / `0` 红（恒绿） |
| **C 鉴别力** | 反事实四世界 × 「默认对象字段语义」+ 正例有牙 | `W0` 现状(0/完好/已跑)、`W1` 冒充(0/**破坏**/已跑)、`W2` 签名破坏(1/已跑)、`W3` 合成补字段断言(1/合成)；**2 个零世界全已运行、默认态既有完好又有破坏、无自然字段正例** ⇒ `discriminates=False`、构造必然 |
| **D 边界** | 三分母双源、superseded、验锚、`caliber` 与磁盘同源实算、自身沙箱自检 | 默认 `1111` / `--strict` `0000`；`135/119/94` 双源且互异；superseded `3/3`；验锚 `OK 3/3 diffs=0`；`closure 52/52`、存档 sha `f92904a4…` 幂等；真实 expr / commit / `main() --repo` / F2P / 收益全 0 |

⛔ **本轮新文件一个 `resolve_policy(...)` AST 调用点都不新增**：
192 尺子 `resolve_policy_calls_all()` 按全仓 AST 数该函数调用点、
`SELF_MEASURE_MODULES` 只白名单排除历轮自身 2 模块
（r114 首跑红已证多写一处即令 F3/F6 分母漂移）。
一律用 `getattr` / `setattr` 动态调用与语义等价常量达成，
`D` 账自检 2 文件读数皆为 0、分母仍 `5`。

═══ 三、结论（收窄，不翻案）═══

1. **194/195 的第五类证据只能证明签名字符串，不能证明 4 位字段语义**：
   `Impostor` 令默认对象 4 位全关而签名逐字正确，
   `selftest()` 与两条契约签名条件仍全绿 ⇒ 这是比 187
   「R2 常量 `True`」更直接的同型盲区：**签名对而语义错，仍全绿**。
   反证组本身有牙（签名破坏打红 1 条），故不是量具恒绿。
2. ⛔ **但「零鉴别力」经反事实四世界检验是构造必然、不具鉴别力**：
   断言面里**指向默认对象的字段级断言 0 条**（唯一 1 条字段级
   断言钉的是硬编码常量），2 个零世界全已运行、默认态既有
   完好又有被破坏，唯一打红的正例是人为补断言的合成世界。
   ⇒ 既**不能**据此说「默认没生效」，也**不能**说「默认生效」；
   不把「全绿」当证据、也不把「全绿」翻成「产品洞」（193 同款）。
3. ⇒ 194/195 方向**不翻案**（`main()` 主流程运行证据 0 份仍成立、
   缺口仍指向「默认 policy 对象 → 主流程消费链的绑定证据」），
   只把第五类证据的**证据强度**钉死在签名字符串层，
   并补上「字段级断言 1 条但不指向默认对象」这一分层读数。
   **不是产品洞、不报收益**；`aether/` 与 189–195 尺子 /
   存档 / 契约零回写、§183 零触碰。

═══ 四、设施 / 契约 / 反证 / 静态四项 ═══

**新设施**：`scripts/probe_signature_impostor.py`、
`scripts/signature_impostor_census.jsonl`（口径
`signature_impostor_census/v1` 另存）、
`tests/contract_signature_impostor_test.py`。
`closure 52/52`、尺子重跑 sha 幂等（`f92904a4…`）、
验锚 `OK 3/3 diffs=0`。契约 **A–E 132 项 + F 组 6 项 = 138
全绿、0 skip**；F3 用 `live_recompute()` 不读存档结论字段、
25 项同源实算逐字段对拍 + `caliber` 逐键磁盘 hash 对拍，
F5 A1 四文件纳入候选面。

注入反证 `FALSIFICATION_OK=True BAD=[]`：阶段 1
`132/132` 条 A–E 条件逐条置 `False` 恰好命中；阶段 2
全 **1193** 个叶子字段逐一篡改，`1103` 命中、`90` 个
按契约⑥「断言行为、不断言注释」**登记豁免**（`labels` /
`local_const_names` / `fail_labels` / 世界 `description` /
`source` / 验锚与 `caliber` 单键等说明性或运行时细节，
`UNREG=0`）；阶段 2b `4/4` 事故版函数补丁均令
`live_recompute()` 有差异；阶段 3 `6/6` F 组同进程逐条
撤回且**每项恰好只红自身**，基线完整真跑 `FAILS=[]`。
沿用一次真实验锚读数缓存 + 同进程分层反证，不 spawn 子进程。

⛔ 尺子 / 契约 / 反证自身 **4 类真红**如实留痕（第 34 条：
修尺子、不放宽断言）：① 尺子首跑 `42/51` ——
`selftest()` 的 L/M 实参是局部名 `bs/br`，首版未溯源到
`bs, br = merge_bindings(..., STRICT/RELAXED)` 赋值 ⇒
硬编码类读成 `2/4`、其它 `11/9`；契约层字段级断言首版
预设为 0，实测 `contract_context_gate_test.py::F5` 有 **1 条**；
`rp_call_sites()` 自扫全仓得 **7** 而 192 存档是 **5**
（漏了 `SELF_MEASURE_MODULES` 排除的 2 个 192 自身模块）
⇒ 分别改为「局部常量同源溯源 + 字段来源分常量/默认对象 +
复用 192 尺子自带白名单」，`51/52`（余 `--no-anchor` 预期项）。
② 二跑 `49/52`：`CG.STRICT.allow_unstable` 里的 `STRICT`
是 `Attribute.attr` 而非 `Name.id` ⇒ 2 处字段 Attribute
全误归 `other`、合成常量正例也失效 ⇒ 同时认两种节点形态。
③ 反证首跑 `SIGTERM(137)`：阶段 2 对上千个叶子逐个重跑
`live_recompute()`（含真跑 `selftest` + 全仓 127 契约 AST）
⇒ 改**分层反证**，实算只算一次并缓存（r111/r115 同型）。
④ 反证阶段 2 首轮 **40 个 UNREG MISS**：全是行为读数
未被断言（`signature_replay.n`、对照事故 15 行、
`intact_values_in_zero`、三分母 `main` 双源、沙箱自检
逐值、`derived.impostor_fields` 等）⇒ 补 **13 条**条件 +
`F3` 加 `n_contract_hardcoded` / `positive_n` 两项同源实算
对拍（不把动态量钉成常量），`MISS→0`。
另：`replay_signature_conditions()` 首版在事故版作用域**外**
取函数对象，会让重放根本没经过事故版，编码时即改在作用域
内动态取值；`no_natural_field_positive` 一次编辑重复行
（语法错误）当场修回，两者均未进入运行读数。

静态四项：真 3.9.6 `ast.parse(feature_version=(3,9))`
对 2 个新 `.py` 全 OK、裸 `noqa` 0、`git diff --check`
rc=0、A1 候选面四文件（含 `README.md`）`scan_text()`
零命中 + 正例反证有牙。上游
`contract_assert_wiring_test.py` 单跑 `15/15` 全绿
（⛔ r116 教训：新契约先过 `ck` 合规形态，本轮 `run_c()`
用内嵌 `def ck(name, cond, detail)` + `fails.append` +
`return fails`、`main()` 用 `allbad = bad + fbad`）；
193 契约单跑 `A–E 111 + F 6` 全绿、`coverage_scripts`
`0.0227` 未漂移。

⛔ **全量验收首跑全绿（提交后按产物判）**：脱管 env
（只 unset `PYTHONPATH`）跑
`python3 -m aether.check --json -j 2` ⇒ `ok=True`、
`exit_code=0`、`counts pass=129 / fail=0 / skip=0 /
timeout=0 / error=0`、`n_scripts 127`、`n_runs 129`、
`jobs 2`；本轮新契约单跑 `46.95s` 全绿（`A–E 132 + F 6`）。
r116 对照 `128/128`、`n_scripts 126` ⇒ 分母 +1 仅来自
本轮新增的 1 份契约。⛔ 后台任务通知的 `exit code 0`
**不作通过判据**，一律按 `/tmp/r117_full.json` 产物判
（r114 已证通知可报 0 而实际收口三次红）。
提交后复核：验锚 `OK 3/3 diffs=0`、`HEAD == origin/main`、
工作区干净；拍板清单未变。

═══ 五、边界 / 开口 / 拍板清单 ═══

⛔ **r115 已登记开口本轮预防性绕开、未触发**：193
`coverage_scripts` 把动态量钉成常量 ⇒ 每轮新增
`scripts/*.json` 都会触发 F3 红。本轮新存档直接用
`.jsonl`（内容仍是单个 JSON 对象、与历轮存档逐字同构；
`candidate_files()` 不按扩展名过滤 ⇒ A1 候选面不变），
实测 `json_inventory()` 与 193 存档一致、193 契约单跑
`rc=0`。**不改 193 判据**，开口仍登记、不并入拍板清单。

⛔ 补**采纳链 / 默认对象消费链**的运行证据仍须跑
`main() --repo`、碰 §183 禁令面 ⇒ 需**取证面显式拍板**；
本轮零触碰。⛔ 本轮把「默认态字段语义」判为**不可由第五类
证据证明**，不等于判它「没有生效」（第 193 条）。
拍板清单未变，合计 **4 条**（② 多步状态序列
③ CI 先 `bootstrap` 再跑 H 组 ⑤ 放宽 / 降级 deny-modules
＋ 190 留下的 `ok_nogold` ledger 语义 / 189 反证组补样本），
一律未开工；① 已取证收口、④ / ⑥ 已落地。


### 197. ⛔⛔ **194 的「每次全量 ≥6 次真跑」是静态 AST 外推的曝光量：runner 运行时实算是 8 次，`selftest()` 第二入口被漏算**（2026-11-15）

═══ 一、起点：第五类证据的「次数」从未被运行时计数 ═══

194（§194）把「验收契约真跑产品模块」列为第五类证据，B 账写
「每次全量验收里 `resolve_policy()` 至少真实运行 6 次」。
逐字复现其公式（`scripts/probe_selftest_evidence.py::account_b()`）：

```
per_full = selftest AST 2 + contract_context_gate_test.py::main AST 2
           + contract_inliner_relax_test.py::group_c AST 2 = 6
```

三项全是**函数体内的 AST 调用点数**。194 只对其中的
`CG.selftest()` 做过一次运行时计数器对拍（`ast_runtime_match=True`，
同进程直接调），另 4 个调用点从未在 runner 上下文被计数；
`n_contract_runs_per_full_check = 2` 是 `account_b()` 里的
**字面常量**（同源 AST 实证）。195 沿用「≥6 次真跑」并判它是
求值账，196 判第五类证据只验签名字符串 —— 两轮针对的都是
真跑**内容**的鉴别力，没有回头量「次数」这个数本身。

⛔ 本轮纯只读取证：不跑真实 expr、不跑真实 commit、不跑
`main() --repo`、不报收益，§183 零触碰，产品与 189–196 的
尺子 / 存档 / 判据 / 契约一字节未改。

═══ 二、四本账（⛔ 不合并成布尔）═══

**A 静态外推面（同源复现）**：用 194 自己的
`ast_call_counts()` 抽取器得 6 项、公式三项逐字 2/2/2，
`recomputed 6 == 存档 6`。全仓 7 个 `resolve_policy` AST
调用点里 **2 个位于 `and` 短路链的非首元素**
（`contract_inliner_relax_test.py::group_c` 的 298 / 299 行，
C6 = `CG.selftest() is True and ...`）。两份契约各有 1 个
`selftest()` 真跑入口（195 / 297 行），**194 只算了 1 个**。
同源 AST 另证 `account_b()` 内 `setprofile` / `runpy` /
`subprocess` 计数全 0、只有 1 次 `run_selftest_counted()`
⇒ 194 的运行账是**单函数求值账**。

**B 运行时计数面（runner 同构）**：driver 用
`sys.executable -B -c <driver>`、`cwd=ROOT`、
`runpy.run_path(script, run_name="__main__")` +
`sys.setprofile` 逐帧抓 `probe_context_gate.py::resolve_policy`
的 `call` 事件，按 `caller_file / caller_name / caller_line`
归因；再与原样 `python3 -B <script>` 对拍 **rc 与 stdout
逐字一致**（两份契约 `rc_identical=True`、
`stdout_identical=True`）。实测：

| 契约 | 运行时次数 | 归因 |
|---|---|---|
| `contract_context_gate_test.py` | **4** | `selftest` 内 2（311/312）+ `main` 2（199/201） |
| `contract_inliner_relax_test.py` | **4** | `selftest` 内 2（311/312）+ `group_c` 2（298/299） |
| 合计 | **8** | 产品 `selftest` 帧 4、契约直接调用 4 |

`8 - 6 = 2`，差的 2 次正好是 `selftest()` 被**两份**契约各真跑
一次、而 194 只算一次（4 个 `selftest` 帧 vs 计入 2 个）。
`aether/check.py::declared_modes` 同源读数：两份契约都只声明
`("default",)`、`supports_e2e=False` ⇒ 各跑 1 次，与 194 的
硬编码 2 双源对拍一致（全量 `n_runs 129 = 127 default +
1 e2e + 1 cross-language`，这 2 个额外模式与本层无关）。

**C 鉴别力面（注入反证有牙）**：
① **短路事故**：在真实 `main()` 路径上把 `CG.selftest` 换成
「真跑原版但返回 `False`」的 wrapper（验锚用替身，避免重活），
C6 的 `and` 链短路 ⇒ 第二份契约 **4→2**（只剩 `selftest` 内
2 帧）、`FAILS=1`。AST 里 7 个调用点一个没少，运行时少了 2 次
⇒ 「AST 调用点存在 ≠ 运行到」是实测，不是推断。
② **签名事故**：把 `resolve_policy` 换成恒返 `STRICT` 的
包装，第一份契约打红 2 条、**次数仍 4** ⇒ 次数账与鉴别力账
可分离（包装后 caller 全成 `<lambda>`，故该事故只比次数、
不比归因，如实标注）。
③ **反事实四世界**：W0 现状 6/8、W1 只跑 C1 4/4、
W2 只跑 C2 4/4、W3 短路事故 6/6（前为静态、后为运行时）。
W0 与 W3 **静态同为 6 而运行时 8≠6** ⇒ 静态数对短路事故
零鉴别力；本轮无零次世界，「零世界全已运行」记**不适用**、
不拿空集合恒真当证据；8>6 是自然运行时读数，不是构造必然的 0。

**D 边界**：三分母 135 / 119 / 94 双源相等且不合并；
`superseded` 逐键磁盘 hash 零差异；`caliber` 28 份逐键
sha256；验锚 `OK 3/3 diffs=0`；192 的 5 个调用点文件
双源对拍 `5==5`，本轮两个新 `.py` 零 `resolve_policy`
AST 调用点；`coverage_scripts 0.0227` 未漂移（新存档用
`.jsonl` 绕开 r115 已登记开口）；§183 五项零。
`closure 47/47`，存档 sha `dfc751c37a735bfb` 幂等（改名后重生成）。

═══ 三、结论（收窄，不翻案）═══

⛔ **6 是保守下界、字面仍成立（8 ≥ 6）**，故 194 / 195 / 196
方向不翻案：它们质疑的是第五类证据的**内容**（求值账、只比
`signature()` 字符串），本轮质疑的是**次数口径**。
本轮把它从「静态 AST 调用点数外推的曝光量」收窄为
「runner 同构上下文里 `sys.setprofile` 实算的使用量 = 8」，
并给出短路事故证明这两者在异常态会分叉。

既不说「默认没生效」，也不说「默认生效」；不是产品洞、
不报收益。第五类证据的缺口仍是「默认 policy 对象 → 主流程
消费链的绑定证据」，补该证据须跑 `main() --repo` 碰 §183
⇒ 需取证面显式拍板。

═══ 四、设施 / 契约 / 反证 / 静态四项 ═══

三件套：`scripts/probe_truerun_count.py`、
`scripts/truerun_count_census.jsonl`（`truerun_count_census/v1`）、
`scripts/truerun_count_contract.py`（r116/r117 同构 `ck`
合规形态：`run_c()` 内嵌 `def ck(name, cond, detail)` +
`fails.append` + `return fails`，`main()` 用
`allbad = bad + fbad`）。⛔ 产物闸**有意放在 `scripts/`**，不进 `aether.check::discover()` 的 `contract_*_test.py` 扫描面，原因见第六段。

单跑复核：`closure 47/47`、存档 sha 幂等、验锚 `OK 3/3`；
契约 **A–E 154 条 + F 组 6 条**全绿（F1 20 对同源实算 +
caliber 逐键磁盘 hash、F2 契约进程内真跑 C1 driver 逐帧对拍、
F3 两类事故同源真跑、F4 反事实四世界逐值重算、F5 A1、
F6 验锚 / closure / 192 分母 / 存档后缀）；上游
`contract_assert_wiring_test.py` `15/15`、193 契约
`A–E 111 + F 6` 全绿、`coverage_scripts 0.0227` 未漂移。

注入反证（⛔ 拆两段独立进程，避免单进程 spawn 累积被宿主
回收）：阶段 1 `154/154` 条 A–E 条件逐条置 `False` 恰好
命中自身；阶段 2 全 **380** 个叶子逐一篡改，`366` 命中、
`14` 个说明性文本 / `caliber` 单键按契约⑥登记豁免、
**`UNREG=0`**；阶段 2b `6/6` 事故版函数补丁令
`live_recompute()` 有差异；阶段 3 `6/6` F 组同进程逐条撤回
且每项恰好只红自身；阶段 4 静态四项（真 3.9.6
`ast.parse(feature_version=(3,9))` 对 2 个新 `.py` 全 OK、
裸 `noqa` 0、`git diff --check rc=0`、A1 四文件
`scan_text` 零命中 + 正例有牙）全通过。
`FALSIFICATION_OK_A=True`、`FALSIFICATION_OK_B=True`。

⛔ 尺子 / 契约 / 反证自身 **5 类真红**如实留痕（第 34 条：
修尺子、不放宽断言）：① 尺子首跑 `43/46` —— 反事实判据误把
「不同契约子集的静态值」要求恒定（W1/W2 本就是 4）、
空集合 `all([])` 恒真被当成「零世界全已运行」的证据 ⇒
改为「存在静态同而运行时不同的世界对」+ 显式
`zero_worlds_not_applicable`；② 修后 `46/47`（余
`--no-anchor` 预期项）、带验锚 `47/47`；③ 契约首跑
`A16` / `E18` 红 —— 194 的 `account_b()` 里**零**直接
`selftest` 调用（只有 `run_selftest_counted()`）、verdict
文本没有「静态」二字 ⇒ 断言逐字对准真实读数
（`2+2+2=6` / `8 次` / `setprofile`）；④ 反证首跑
`SIGTERM(137)`：单进程里阶段 2b + 阶段 3 累计 spawn 数十次
driver ⇒ 拆 A/B 两段独立进程；⑤ 阶段 2 首轮 **52 个 UNREG
MISS** 全是行为读数未断言 ⇒ 补 **14 条** A–E 条件 +
F1 加 5 项同源实算对拍（不把动态量钉成常量），
`MISS→0`；阶段 2b 的事故假 dict 缺新键当场补齐形态。

═══ 五、边界 / 开口 / 拍板清单 ═══

⛔ r115 已登记开口本轮预防性绕开、未触发：193
`coverage_scripts` 把动态量钉成常量 ⇒ 每轮新增
`scripts/*.json` 都会触发 F3 红。本轮新存档直接用
`.jsonl`（内容仍是单个 JSON 对象；`candidate_files()`
不按扩展名过滤 ⇒ A1 候选面不变）。**不改 193 判据**，
开口仍登记、不并入拍板清单。

⛔ B 账的 driver 用 `runpy.run_path` 复现 runner 的
`subprocess` 执行；两份契约的 rc / stdout 与原样执行逐字
一致作为同构对拍，但**不等于**把 `aether.check` 整条
全量链路重跑了一遍。签名事故下 `caller` 归因退化为
`<lambda>`，已在 C 账标注「只比次数、不比归因」。
补**采纳链 / 默认对象消费链**的运行证据仍须跑
`main() --repo`、碰 §183 禁令面 ⇒ 需**取证面显式拍板**；
本轮零触碰。拍板清单未变，合计 **4 条**（② 多步状态序列
③ CI 先 `bootstrap` 再跑 H 组 ⑤ 放宽 / 降级 deny-modules
＋ 190 留下的 `ok_nogold` ledger 语义 / 189 反证组补样本），
一律未开工；① 已取证收口、④ / ⑥ 已落地。


═══ 六、全量首跑真红：r117 动态分母开口（不改判据，改名绕开）═══

提交 `ddbe46d` 后的全量首跑（脱管 env、只 unset `PYTHONPATH`）
为 **`129/130` 真红 1 项**：`contract_signature_impostor_test.py`
（r117 契约）`FAIL F3`，本轮新契约 `pass`。按产物逐字段定位：
F3 用 `probe_signature_impostor.py::contract_surface()` 对拍
全仓 `tests/contract_*_test.py` 的 `n_files` / `per_file`
快照，r117 存档钉的是当时的 **127 份**；本轮新增第 128 份
契约必然令两者漂移 ⇒ 与 r115 已登记的
「`coverage_scripts` 把动态量钉成常量」**同型**，是上游尺子的
**动态分母开口**，不是产品洞、不是本轮读数失真。

⛔ 按历轮「改名归档出扫描面（零删除可逆）而非改判据」
（r114 同型）处理：`git mv
tests/contract_truerun_count_test.py
scripts/truerun_count_contract.py`，同步 `SELF_CONTRACT` /
`PENDING` / 反证脚本 import；复核 `aether.check::discover()`
与 r117 `contract_surface()` **双双回到 127**、
`truerun` 均不在两者结果里，r117 契约 F3 转绿（单跑
`A–E 132 + F 6` 全绿）。**未改 189–197 任何判据 / 尺子 /
存档口径**；重生成 r118 存档 `closure 47/47`、sha
`dfc751c37a735bfb` 幂等，r118 契约 `A–E 154 + F 6` 全绿，
反证两段重跑 `FALSIFICATION_OK_A=True` /
`FALSIFICATION_OK_B=True`（`154/154` 条件撤回、
380 叶子 `UNREG=0`、`6/6` 事故补丁、`6/6` F 组撤回、
静态四项全通过）。

⛔ **代价如实登记**：r118 产物闸不在 `aether.check::discover()`
发现面 ⇒ 全量不再为它 +1 分母，它的运行时证据是**单跑复核**
而非全量链路。修 r117 F3 的「全仓契约快照」判据口径属
**另一次拍板**（改判据语义），本轮不擅自开工，记为**新开口**、
不并入原有 4 条待拍板清单。


═══ 七、第二次全量验收收口：按产物判定 `129/129` 全绿 ═══

改名收口提交 `c77dbb9` 后重跑全量（同样脱管 env、只 unset
`PYTHONPATH`、`jobs 2`）。⛔ 后台通知 `exit code 0` **不作判据**
（历轮纪律：通知不是验收读数，也不是用户批准），一律按
`/tmp/r118_full2.json` 产物判定：

| 项 | 读数 |
|---|---|
| `counts` | `pass 129 / fail 0 / skip 0 / timeout 0 / error 0` |
| `n_scripts` / `n_runs` / `jobs` | `127` / `129` / `2` |
| `ok` / `exit_code` | `True` / `0` |
| `status` / `rc` | `{'pass': 129}` / `{0: 129}` |
| 非 `pass` 项 | `0`（`n_bad 0`、`bad=[]`） |
| `/tmp/r118_full2.rc` | `exit=0` / `done` |

⛔ 首跑 `129/130` 的唯一红项
`contract_signature_impostor_test.py::F3` 已随改名转绿，二次全量
**129 项全 pass**；`undeclared_modes` 仍 **10 份且不含 `truerun`**
（产物闸在 `scripts/`，不进 `discover()` 面）⇒ 第六段登记的
代价在全量读数里得到确认，**不是「多跑出一个绿」**，也不是
r118 产物闸进入了全量链路。

该次全量对应的 `HEAD == origin/main == c77dbb9`、
`git status --porcelain` 空、`git diff --check rc=0`；提交后
验锚 `ok=True repos=3 diffs=[] caliber_diffs=[]`。本轮提交链
`e17c00d → ddbe46d → c77dbb9`（+ 本段归档提交）。⛔ 第六、七段
都只留痕全量读数，**未改动 189–197 任何判据 / 尺子 / 存档口径**，
也不构成「默认生效」的新证据；缺口仍是「默认 policy 对象 →
主流程消费链的绑定证据」，补该证据须跑 `main() --repo` 碰 §183
⇒ 需取证面显式拍板。

### 198. ⛔⛔ **第五类证据的「真跑产品模块」是量具自证：`resolve_policy` 定义唯一落在 `scripts/`，产品包 `aether/` 零定义零调用，8 帧里产品帧 0**（2026-11-17）

═══ 一、起点：段话里的「产品模块」从未按定义文件核过 ═══

194（§194）把第五类证据写成「验收契约真跑**产品模块**」，
195 / 197（r116/r118）沿用这一措辞，r118 更把 8 次真跑里
4 帧标成 `in_product=true` / `product_selftest`。
本轮只量一件从未量过的事：**这 4 帧的 caller 文件，按真实路径
到底落在哪一层？被真跑的 `resolve_policy` 定义在哪一层？**

便宜对照（AST + 存档同源、零沙箱）：

| 检查 | 实测 | §194 措辞隐含 |
|---|---|---|
| `resolve_policy` 定义点 | 全仓 **1** 处 = `scripts/probe_context_gate.py:170` | 「产品模块」 |
| `aether/` 产品包 | 定义 **0**、调用 **0**；`extract.py` sha 仍 `97420318…` | 未区分量具 / 产品 |
| §189 原文（9666 行） | 「定义与执行主体是**量具**，产品 `aether/extract.py` 一字节未改」 | 原文已明示，194 段话未回看 |
| r118 `in_product` 判据 | `CG_SRC in h["caller_file"]`（`probe_truerun_count.py:371`） | 被读成「产品帧」 |

⇒ 第 85 条「叫 applied ≠ 做了」的同型：**标签叫 product，
判的是量具文件名**。⛔ 本轮纯只读取证：零真实 expr / commit /
`main() --repo`、零 F2P / 收益，§183 零触碰。

═══ 二、四本账（⛔ 不合并成布尔）═══

**A 定义 / 调用点层**：复用 192 同源 `resolve_policy_calls_all()`
（不另写第二份判据）：定义点全仓 1、落在量具；调用点文件
`5 == 5` 双源对拍，`aether/` 命中 **0**；产品 `extract.py` sha
前缀 `97420318` 与 §189 一致，原文锚「定义与执行主体是量具」
在 README 9666 行仍在。⛔ 不把「有 5 个调用点」读成「产品被真跑」。

**B 帧真实归因层**：runner 同构 driver（`sys.executable -B -c` +
`runpy.run_path` + `sys.setprofile`，与原样执行 rc/stdout 逐字一致）
真跑两契约，各 4 帧，按 `caller_file` 的**真实路径**分三层：

| 层 | 帧数 | 来源 |
|---|---|---|
| `scripts/` 量具 | **4** | `probe_context_gate.py::selftest` 311/312 ×2 |
| `tests/` 契约 | **4** | C1 `main` 199/201、C2 `group_c` 298/299 |
| `aether/` 产品包 | **0** | 无定义可跑 |

r118 存档的 4 帧 `in_product=true` **逐帧就是那 4 个量具帧**
（`label_matches_saved=True`、`old_true_are_all_gauge=True`）；
若产品包真有帧，旧判据也一律判 false（`product_frame_never_labeled`）。

**C 鉴别力层（注入反例有牙）**：四世界按同一帧换 `caller_file`：
W0 量具路径 → `in_product=true`；W1 契约路径 → false；
W2 `aether/extract.py` → **false**（层=产品）；
W3 量具路径加 `.fake` 后缀 → **仍 true**。
⇒ 判据只认文件名子串、不认定义域：改后缀即翻转，换成真产品路径
反而识别不出（因为产品包本就无此函数）。W2 是**有牙正例非空集**，
不拿空集合恒真当证据（第 57 条：上一版把「零世界」误记不适用，
本次按第 34 条修尺子改为「产品世界零识别有牙」）。

**D 边界层**：三分母 `135/119/94` 双源（rows 长度 vs summary）相等；
superseded 逐键磁盘 hash 全匹配；验锚 `OK 3/3 diffs=0`；
192 分母仍 5、新文件零 `resolve_policy` AST 调用点、正例抽取器有牙；
193 `coverage_scripts 0.0227` 未漂移（新存档 `.jsonl` 绕开已登记开口）；
§183 五项（真实 expr / commit / `main() --repo` / F2P / 收益）全 0。

═══ 三、结论（收窄标签，不翻案）═══

⛔ **194–197 方向不变**：第五类证据确实存在；8 次次数账成立
（r118 已把 6 收窄为 8）；签名鉴别力有限、短路链会分叉（195/196/197）。
本轮只把其中一个**标签**收窄：「验收契约真跑产品模块」实测是
「验收契约真跑**量具模块的 self-test**」，产品包内真跑帧数 **0**。
这不是产品洞：量具自检跑自己的 policy 是设计使然，§189 早已明示
四条自限主体是量具、产品一字节未改；错的是段话用词，不是代码。

既不说默认生效，也不说默认没生效，**不报收益**。缺口不变：
「默认 policy 对象 → 主流程消费链」的绑定证据仍须跑 `main() --repo`
碰 §183 ⇒ 需取证面显式拍板。⛔ 不推翻 189–197、不改任何判据 /
尺子 / 存档口径、`aether/` 零回写。

═══ 四、设施 / 契约 / 反证 / 静态四项 ═══

三件套：`scripts/probe_product_label.py`、
`scripts/product_label_census.jsonl`（`product_label_census/v1`）、
`scripts/product_label_contract.py`（r116–r118 同构 `ck` 合规形态；
⛔ 有意放 `scripts/`、不进 `aether.check::discover()` 面，理由与代价
见 §197 第六段）。

单跑：`closure 33/33`、存档 sha `7658e921d57246fa`；契约
**A–E 24 条 + F 组**全绿；上游 `contract_assert_wiring_test.py`
`15/15` 确认形态合规。

注入反证（拆 A/B 两段独立进程，避免 spawn 累积 `SIGTERM(137)`）：
A 段 `24/24` 条件逐条撤回恰好命中自身、`24/24` 存档叶子篡改令
live 指纹有差异、`3/3` 事故补丁（`old_label` 恒 false / 恒 true /
`classify` 全判产品）打红、基线真跑 `fails=[]`；
B 段 `6/6` F 组逐条撤回、静态四项（真 3.9.6 parse、裸 `noqa` 0、
`git diff --check rc=0`、A1 四文件零命中 + 正例有牙）全通过。
`FALSIFICATION_OK_A=True` / `FALSIFICATION_OK_B=True`。

⛔ 尺子 / 契约自身 **4 类真红**如实留痕（第 34 条：修尺子、不放宽断言）：
① 尺子首跑 `137`：driver spawn 累积被宿主回收 ⇒ 后台按产物判定；
② 分母抽取器字段名猜错返回 `-1` ⇒ 改用 192 同源 `rows` 长度 +
`summary` 双源，并补 `d1b` 双源断言（原断言只比三个值、缺双源）；
③ 契约 F2 把排序写成 `311/312/311/312`，实测 `311/311/312/312`
⇒ 逐字对准；④ 契约 F3 把「产品世界零识别」误定义成「零世界不适用」
（把有牙正例当空集合）⇒ 改为 `product_world_is_positive_not_vacuous`
更严格的断言。`--no-anchor` 中间产物 `32/33`（仅 `d9` 预期红），
带验锚重生成 `33/33`。

═══ 五、边界 / 开口 / 拍板清单 ═══

⛔ r115 / r117 已登记的两个动态分母开口本轮预防性绕开、未触发：
193 `coverage_scripts` 钉常量（新存档 `.jsonl`）；r117
`contract_surface()` 全仓契约快照钉死 127 份（产物闸放 `scripts/`、
不进 discover 面）。代价与 §197 相同：**本产物闸不在全量发现面，
全量不为它 +1，运行时证据是单跑复核**；修这两处判据口径属
另一次拍板，不擅自开工。

拍板清单未变，合计 **4 条**（② 多步状态序列、③ CI 先 `bootstrap`
再跑 H 组、⑤ 放宽 / 降级 deny-modules、190 留下的 `ok_nogold`
ledger 语义 / 189 反证组补样本），一律未开工；r118 新开口「修 r117
F3 全仓契约快照判据口径」单列、不并入。① 已取证收口、④ / ⑥ 已落地。

═══ 六、全量验收收口（2026-11-18）═══

首跑即全绿，**无 r114–r118 那种首跑真红**：脱管 env（只 unset
`PYTHONPATH`）、`-j 2`、后台按产物判定（⛔ 通知 exit code 不作判据）。

`/tmp/r119_full.json` 产物读数：`counts pass=129 / fail=0 / skip=0 /
timeout=0 / error=0`、`n_scripts 127`、`n_runs 129`、`jobs 2`、
`ok=True`、`exit_code=0`、`status {'pass': 129}`、`rc {0: 129}`、
`n_bad 0`；`/tmp/r119_full.rc = exit=0 / done`、`stderr` 空。
零真红意味着本轮 ① 产物闸放 `scripts/`（不进 `discover()` 面，
127 分母不漂移）② 存档 `.jsonl`（不进 `coverage_scripts` 的
`scripts/*.json` 分母）两处预防性绕开**成立且未被触发**，
不必如 r118 那样改名移出扫描面。

`undeclared_modes` 仍 10 份、**不含** `truerun` / `product_label`：
证实本产物闸不进全量发现面，全量不为它 +1，运行时证据是
§198 第四段的**单跑复核**（`closure 33/33`、契约 A–E 24 + F、
反证 A/B 两段、静态四项）。代价如实登记，不冒充全量绿。

全量后复核：`ppl.anchor_report()` `ok=True repos=3 diffs=[] caliber_diffs=[]`；
A1 四文件 `in_surface 4/4`、`scan_hits 0`、正例有牙；
`git diff --check rc=0`；`HEAD == origin/main == 4902ed6`、
工作区干净（三件套已先于全量提交推送）。

拍板清单与边界未变，见第五段：本轮仍是纯只读取证 +
归档，§183 零触碰、未改 189–197 任何判据 / 尺子 / 存档口径、
不报收益、不构成「默认生效」的新证据。

### 199. ⛔⛔ **「每次全量真跑 ≥6/8 次 `resolve_policy`」是跨轮全称断言：四份全量产物零帧级字段，帧证据只在两份静态存档里，验帧契约不在发现面——「每次」从未被产物层核过**（2026-11-18）

═══ 一、起点：全称词「每次」的读数来源从未被核 ═══

194（r115）把「验收契约**每次全量**真跑 `resolve_policy` ≥6 次」
补成第五类证据；197（r118）把 6 收窄为 runner 实算 8
（`selftest()` 第二入口）；198（r119）把「真跑产品模块」收窄为
量具 self-test（产品帧 0）。⛔ 三处的读数都是**单轮**的：
194 引 r114 一次的 `0.22s / 57.46s pass`；197/198 是 driver
在 HEAD 源码上对拍一次。全称词「每次」从未跨轮产物核过。

便宜对照（全部只读存档 / JSON / AST，零沙箱、零 commit）：

| 检查 | 实测 |
|---|---|
| 四份全量产物 | `r117 / r118 / r118_full2 / r119` 的 `runs` 元素字段集合**完全一致** |
| 字段并集 | `script / mode / status / rc / seconds / reason / tail`——**零帧级字段** |
| 两契约读数 | `context_gate` / `inliner_relax` 四份全 `status=pass, rc=0`（只证退出码，不含调用帧） |
| 帧证据所在 | 只在 `truerun_count_census.jsonl`（8 帧 / 短路 4→2 / 签名事故）与 `product_label_census.jsonl`（产品帧 0）两份**静态存档** |
| 验帧契约发现面 | `truerun_count_contract.py` / `product_label_contract.py` 放 `scripts/`，**不在** `discover()` 127 面内 |
| 帧存档 mtime | 早于对应全量产物（存档在跑全量前生成） |

⇒ 契约⑦的「标准可读不可被被测改写」同型：`status=pass` 是**退出码证词**，
不是**帧数证词**；拿它当「每次真跑」的证据等于拿门铃响证明屋里有人。

═══ 二、四本账（⛔ 不合并成布尔）═══

**A 产物层字段普查**：四份产物 `runs` 元素逐份抽字段集合，
`field_union == [mode, rc, reason, script, seconds, status, tail]`；
帧词表 `frame/prof/hit/call/trace/resolve/selftest/caller/depth/payload`
命中 **0**；两契约四份全 `pass / rc=0` 且每份都在、tail 无帧词。
⛔ `status ∈ {pass,fail}` 是退出码语义，不是帧账。

**B 存档层归因**：帧级证据逐键定位到两份 `.jsonl` 静态存档
（都含 `closure` + `accounts` + 帧词）；mtime 早于对应全量产物
（`r118 < r118_full2`、`r119 < r119_full`）；`discover()` live 重算
127 面里**验帧契约 0 份**、`context_gate / inliner_relax /
selftest_evidence` 契约 3 份都在。`n_full_runs_sampled=4`。

**C 鉴别力（注入反例）**：复用 r118 已实测短路事故
（selftest 真跑但返回 False ⇒ 帧 **4→2**，`main_rc=1`、`n_fails=1`、
`short_circuit_teeth=True`），构造三世界按 `status` 对拍：
W0 真全量 `status=pass` / 静态帧 8、W1 换成不跑 policy 的替身
`status=pass` / 静态帧 **0**、W2 短路 `status=fail` / 静态帧 2。
W0/W1 **同 status 不同帧** ⇒ 产物层 `frame_from_artifact=None`
对三者皆然 ⇒ **零鉴别力**：若某轮契约被替换，产物 `pass` 认不出。
⛔ 静态帧存档才看得到帧数——次数账 / 鉴别账分开，不合并成布尔。

**D 边界**：三分母 `135/119/94` 双源（rows 长度 == summary）；
superseded 逐键磁盘 hash 全匹配；验锚 `OK 3/3 diffs=0`；
192 分母仍 5、新文件零 `resolve_policy` AST 调用点、正例抽取器有牙；
193 `coverage_scripts` 未漂移（新存档 `.jsonl` 绕开已登记开口）；
§183 五项（真实 expr / commit / `main() --repo` / F2P / 收益）全 0。

═══ 三、结论（收窄「每次」的证据来源，不翻案）═══

⛔ **194/197/198 方向不变**：第五类证据确实存在、8 次次数账成立、
签名鉴别力有限、产品帧 0 均保持。本轮只收窄「每次」这个全称词的
**证据来源**：产物层零帧证据 ⇒ 「每次全量 ≥6/8 次真跑」不是从
全量产物读出来的，而是**单轮 driver 对拍 + 静态存档外推**到所有轮次。

这不是产品洞：产物 JSON 的设计本就是记录 `status / rc / seconds`
（退出码与耗时），从未承诺记帧；把「每次真跑」当产物层已证事实
才是口径混淆。⛔ 也不等于「没真跑」——r117–r119 两契约确实每份
都 pass、静态存档确实记了 8 帧；只是**产物层不可核**，且对
「换无 policy 替身仍 pass」零鉴别力。

既不说默认生效，也不说默认没生效，**不报收益**。缺口不变：
「默认 policy 对象 → 主流程消费链」的绑定证据仍须跑 `main() --repo`
碰 §183 ⇒ 需取证面显式拍板。⛔ 不推翻 189–198、不改任何判据 /
尺子 / 存档口径、`aether/` 零回写。

═══ 四、设施 / 契约 / 反证 / 静态四项 ═══

三件套：`scripts/probe_full_run_ledger.py`、
`scripts/full_run_ledger_census.jsonl`（`full_run_ledger_census/v1`）、
`scripts/full_run_ledger_contract.py`（r116–r119 同构 `ck` 合规形态；
⛔ 有意放 `scripts/`、不进 `aether.check::discover()` 面，理由与代价
见 §198 第五段）。

单跑：`closure 29/29`、存档 sha `68d14bc9dda19ee2`；契约
**A–E 19 条 + F 组**全绿；上游 `contract_assert_wiring_test.py`
`15/15` 确认形态合规。

注入反证（拆 A/B 两段独立进程，避免 spawn 累积 `SIGTERM(137)`）：
A 段 `19/19` 条件逐条撤回恰好命中自身、`18/18` 定向叶子篡改令
条件翻转、`3/3` 事故补丁（A 账三结论 / C 账三结论 / discover 面
塞回验帧契约）多条件同时打红、基线真跑 `fails=[]`；
B 段 `6/6` F 组撤回、静态四项（真 3.9.6 parse、裸 `noqa` 0、
`git diff --check rc=0`、A1 四文件零命中 + 正例有牙）全通过、验锚同源。
`FALSIFICATION_OK_A=True` / `FALSIFICATION_OK_B=True`。

⛔ 尺子 / 契约自身 **3 类真红**如实留痕（第 34 条：修尺子、不放宽断言）：
① 契约 `CONDITIONS` 常数误写 25，实测条件 19（A6+B6+C6+SELF1）⇒ 改常量；
② F6 断言 closure 键名误写 `d1b_denominator_dual_source`，实测
`d1b_dual_source` ⇒ 逐字对准；
③ F4 caliber 逐键 hash 红：`CALIBER_FILES` 把 `truerun_count_census.jsonl`
写了两次（字面 + 变量），19 项去重后 18 ⇒ 删重复项，存档 18 键零漂移。
⛔ 反证 A 段事故补丁两度写错：先篡改深层叶子（conditions 读的是结论字段、
不传深层），再误用尺子 closure 键 `A7` 当契约条件名 ⇒ 改打结论字段组合、
用契约真实条件名，`FALSIFICATION_OK_A` 才转 True。

═══ 五、边界 / 开口 / 拍板清单 ═══

⛔ r115 / r117 已登记的两个动态分母开口本轮预防性绕开、未触发：
193 `coverage_scripts` 钉常量（新存档 `.jsonl`）；r117
`contract_surface()` 全仓契约快照钉死 127 份（产物闸放 `scripts/`、
不进 discover 面）。代价与 §197/198 相同：**本产物闸不在全量发现面，
全量不为它 +1，运行时证据是单跑复核**；修这两处判据口径属
另一次拍板，不擅自开工。

拍板清单未变，合计 **4 条**（② 多步状态序列、③ CI 先 `bootstrap`
再跑 H 组、⑤ 放宽 / 降级 deny-modules、190 留下的 `ok_nogold`
ledger 语义 / 189 反证组补样本），一律未开工；r118 新开口「修 r117
F3 全仓契约快照判据口径」单列、不并入。① 已取证收口、④ / ⑥ 已落地。

═══ 六、全量验收收口（2026-11-18）═══

首跑即全绿，**无 r114–r118 那种首跑真红**：脱管 env（只 unset
`PYTHONPATH`）、`-j 2`、后台按产物判定（⛔ 通知 exit code 不作判据）。

`/tmp/r120_full.json` 产物读数：`counts pass=129 / fail=0 / skip=0 /
timeout=0 / error=0`、`n_scripts 127`、`n_runs 129`、`jobs 2`、
`ok=True`、`exit_code=0`、`status {'pass': 129}`、`rc {0: 129}`、
`n_bad 0`；`/tmp/r120_full.rc = exit=0 / done`、`stderr` 空。
零真红印证本轮两处预防性绕开成立且未被触发：产物闸放 `scripts/`、
存档 `.jsonl`，127 分母与 `coverage_scripts` 常量均未漂移，不必如
r118 那样改名移出扫描面。

`undeclared_modes` 仍 10 份、**不含** `full_run_ledger` / `truerun` /
`product_label`：证实本产物闸不进全量发现面，全量不为它 +1，
运行时证据是 §199 第四段的**单跑复核**（`closure 29/29`、契约 A–E
19 + F、反证 A/B 两段、静态四项）。代价如实登记，不冒充全量绿。

全量后复核：`pfl.anchor_report()` `ok=True repos=3 diffs=[] caliber_diffs=[]`；
A1 四文件 `in_surface 4/4`、`scan_hits 0`、正例有牙；
`git diff --check rc=0`；`HEAD == origin/main == 6ab5dad`、
工作区干净（三件套已先于全量提交推送）。

拍板清单与边界未变，见第五段：本轮仍是纯只读取证 +
归档，§183 零触碰、未改 189–198 任何判据 / 尺子 / 存档口径、
不报收益、不构成「默认生效」的新证据。

### 200. ⛔⛔ **「产物零帧字段」是 `Run.to_dict()` 的结构必然、「替身仍 pass」是实测事实：§199 靠四份抽样、r120 的 W1 是手填假设，两条都升级为结构+实测证据**（2026-11-18）

═══ 一、起点：两条关键结论的证据来源都没被量过 ═══

199（r120）说「四份全量产物零帧级字段」、r120 的 W1「换无 policy
替身仍 `status=pass`」是产物层零鉴别力的依据。但两者都有**证据来源缺口**：

| 结论 | 现有证据 | 缺口 |
|---|---|---|
| 产物零帧字段 | §199 抽 4 份产物（r117/r118/r118b/r119）字段集合一致 | 抽样观察，未证是不是产品代码**结构必然** |
| 替身仍 pass | r120 存档 W1 `status="pass"` 是**手填** | 假设值，从未**实测**一个空壳契约过闸 |

便宜对照（全部只读源码 / 空壳临时脚本，零真实 expr / commit / `main() --repo`）：

| 检查 | 实测 |
|---|---|
| `Run.to_dict()`（check.py:104–107） | 字段集固定 7 项 = `script/mode/status/rc/seconds/reason/tail`，AST 静态 == live 实测 ⇒ 零帧字段是**结构必然**，不是抽样巧合 |
| `_one()`（check.py:298–321） | 唯一 pass 出口 = `p.returncode == 0`；函数体内 `setprofile`/`settrace` 计数 **0** |
| exit-0 空壳契约（零 policy 调用、零断言） | 实测 `status=pass, rc=0`，产物零帧字段 ⇒ 「替身仍 pass」**实测成立** |
| stdout self-report | sentinel 放末 4 行可见、放头部被 `_summarize_out` 成功态（留末 4 行 / 400 字）淹没 ⇒ 产物连文本留痕都可能看不到 |

⇒ 第 85 条「叫 applied ≠ 做了」、skill 契约⑤「静态不得声称看到了运行」的同型：
r120 的 W1 若只停在手填，就等于**静态声称了一个未实测的运行结果**。
⛔ 本轮纯只读取证：零真实 expr / commit / `main() --repo`、零 F2P / 收益，§183 零触碰。

═══ 二、四本账（⛔ 不合并成布尔）═══

**A 产物 schema 结构层**：`Run.to_dict()` 的返回 dict 键从 AST 静态抽 + live `Run(...).to_dict()`
逐字对拍，两边都是 7 字段、帧词表命中 **0**；`_one()` 的 pass 赋值唯一由
`returncode == 0` 给出，函数体内 profile/trace 调用点 **0**。
⇒ 零帧字段与「pass 只看退出码」都是**产品代码结构决定**，任何一次全量都不可能产生帧字段。

**B 实测空壳过闸层**：造三个 exit-0 空壳契约（零 policy 调用 / 零断言），
喂产品 `_one()`（与全量同一 runner，仅换被测脚本路径）：

| 空壳形态 | status/rc | 帧字段 | tail self-report |
|---|---|---|---|
| exit-0 + sentinel 末行 | `pass/0` | 0 | 可见 |
| exit-0 + sentinel 末行（同形态复测） | `pass/0` | 0 | 可见 |
| exit-0 + sentinel 头部 + 60 行填充 | `pass/0` | 0 | **淹没** |

三个全部 `pass`、零帧字段；`_summarize_out` 成功态合成输入与实测 stub 双源对拍一致
（可见形态 True、淹没形态 True）。⛔ 不把「空壳 pass」读成「产品有洞」——
契约是否跑 policy 是契约自己的责任，runner 只按退出码记账。

**C 鉴别力层（手填→实测升级）**：r120 存档 W1 `status="pass"`（手填）与本轮实测
空壳 `status="pass"`（live 重跑）方向一致 ⇒ 假设被实测确认。sentinel 可见/淹没
两种形态产物都零帧字段 ⇒ 连 stdout self-report 都被产物层抹平（尾部洪水可淹没）。
静态存档（r118/r119 两份 `.jsonl`）才看得到帧；产物账与静态账**分开记、分开报**，
不合并成单一布尔。⛔ 这是**证据来源升级**，不是新鉴别力：零鉴别力结论本身 r120 已成立。

**D 边界层**：三分母 `135/119/94` 双源（rows 长度 == summary）；superseded 逐键磁盘
hash 全匹配；验锚 `OK 3/3 diffs=0`；192 分母仍 5、新文件零 `resolve_policy` AST
调用点、正例抽取器有牙；193 `coverage_scripts` 未漂移（新存档 `.jsonl` 绕开已登记开口）；
r120 存档 W1 读数 live 对齐；§183 五项（真实 expr / commit / `main() --repo` / F2P / 收益）全 0。

═══ 三、结论（收窄证据来源，不翻案）═══

⛔ **194–199 方向不变**：第五类证据存在、8 次次数账成立、产品帧 0、四份产物
零帧字段、帧证据只在静态存档——全部保持。本轮只把其中两条结论的**证据来源**升级：

1. §199「四份产物零帧字段」：从**抽样观察**升级为**产品代码结构必然**
   （`Run.to_dict()` 固定 7 字段、AST==live、无 profile 出口）。
2. r120「替身仍 pass」：从**存档手填假设**升级为**实测事实**（三个 exit-0 空壳
   live 跑 `_one()` 全 pass、零帧字段）。

这不是产品洞：runner 按退出码记账是设计使然，§199 已明示「产物从未承诺记帧」；
把「手填假设」当「已实测的运行结果」才是口径混淆（skill 契约⑤）。
既不说默认生效，也不说默认没生效，**不报收益**。缺口不变：「默认 policy 对象 →
主流程消费链」的绑定证据仍须跑 `main() --repo` 碰 §183 ⇒ 需取证面显式拍板。
⛔ 不推翻 189–199、不改任何判据 / 尺子 / 存档口径、`aether/` 零回写。

═══ 四、设施 / 契约 / 反证 / 静态四项 ═══

三件套：`scripts/probe_stub_gate.py`、
`scripts/stub_gate_census.jsonl`（`stub_gate_census/v1`）、
`scripts/stub_gate_contract.py`（r116–r120 同构 `ck` 合规形态；
⛔ 有意放 `scripts/`、不进 `aether.check::discover()` 面，理由与代价
见 §198 第五段）。

单跑：`closure 28/28`、存档 sha `33fee8def401d77c`；契约
**A–E 18 条 + F 组**全绿；上游 `contract_assert_wiring_test.py`
`15/15` 确认形态合规。

注入反证（拆 A/B 两段独立进程，避免 spawn 累积 `SIGTERM(137)`）：
A 段 `18/18` 条件逐条撤回恰好命中自身、`17/17` 定向叶子篡改令条件翻转、
`3/3` 事故补丁（A 账结构三结论 / B 账实测四结论 / C 账 W1 确认）多条件同时打红；
B 段 `18/18` F 组撤回、静态四项（真 3.9.6 parse、裸 `noqa` 0、
`git diff --check rc=0`、A1 四文件零命中 + 正例有牙）全通过、验锚同源。
`FALSIFICATION_OK_A=True` / `FALSIFICATION_OK_B=True`。

⛔ 尺子自身 **1 类真红**如实留痕（第 34 条：修尺子、不放宽断言）：
首跑 `closure 26/28`，红 `b4_sentinel_visible_when_kept` /
`b5_sentinel_buried_when_flooded`——尺子把 `_summarize_out` 两个合成输入
（sentinel 在末行 vs 头部）写反；实测 stub 读数本身正确。修法：交换两输入、
并补「合成与实测双源一致」断言（`measured_*` 两字段），不放宽，重生成 `28/28`。

═══ 五、边界 / 开口 / 拍板清单 ═══

⛔ r115 / r117 已登记的两个动态分母开口本轮预防性绕开、未触发：
193 `coverage_scripts` 钉常量（新存档 `.jsonl`）；r117
`contract_surface()` 全仓契约快照钉死 127 份（产物闸放 `scripts/`、
不进 discover 面）。代价与 §197/198/199 相同：**本产物闸不在全量发现面，
全量不为它 +1，运行时证据是单跑复核**；修这两处判据口径属
另一次拍板，不擅自开工。

拍板清单未变，合计 **4 条**（② 多步状态序列、③ CI 先 `bootstrap`
再跑 H 组、⑤ 放宽 / 降级 deny-modules、190 留下的 `ok_nogold`
ledger 语义 / 189 反证组补样本），一律未开工；r118 新开口「修 r117
F3 全仓契约快照判据口径」单列、不并入。① 已取证收口、④ / ⑥ 已落地。

═══ 六、全量验收收口（2026-11-18）═══

首跑即全绿，**无 r114–r118 那种首跑真红**：脱管 env（只 unset
`PYTHONPATH`）、`-j 2`、后台按产物判定（⛔ 通知 exit code 不作判据）。

`/tmp/r121_full.json` 产物读数：`counts pass=129 / fail=0 / skip=0 /
timeout=0 / error=0`、`n_scripts 127`、`n_runs 129`、`jobs 2`、
`ok=True`、`exit_code=0`、`status {'pass': 129}`、`rc {0: 129}`、
`n_bad 0`（从 `runs` 派生：非 `pass` 项 0；顶层无 `n_bad` 字段，
与 r119/r120 同口径）；`/tmp/r121_full.rc = exit=0 / done`、`stderr` 空。
零真红印证两处预防性绕开成立且未被触发：产物闸放 `scripts/`、
存档 `.jsonl`，127 分母与 `coverage_scripts` 常量均未漂移，不必如
r118 那样改名移出扫描面。

`undeclared_modes` 仍 10 份、**不含** `stub_gate` / `full_run_ledger` /
`truerun` / `product_label`：证实本产物闸不进全量发现面，全量不为它 +1，
运行时证据是 §200 第四段的**单跑复核**（`closure 28/28`、契约 A–E
18 + F、反证 A/B 两段、静态四项）。代价如实登记，不冒充全量绿。

全量后复核：`pfl.anchor_report()` `ok=True repos=3 diffs=[] caliber_diffs=[]`；
`git diff --check rc=0`；`HEAD == origin/main == a0530fe`、工作区干净
（三件套已先于全量提交推送）。

拍板清单与边界未变，见第五段：本轮仍是纯只读取证 +
归档，§183 零触碰、未改 189–199 任何判据 / 尺子 / 存档口径、
不报收益、不构成「默认生效」的新证据。

### 201. ⛔ **§199「tail 帧词命中 0」的作用域只覆盖 C1/C2 两份验收契约（2/129），首次普查全体 129 份 tail 命中 3 条、全是契约 self-report 文案而非运行证据**（2026-11-18）

═══ 一、起点：一条无作用域限定的读数从没被推广到全体 ═══

199（r120）A 账写「帧词表 `frame/prof/hit/call/trace/resolve/selftest/
caller/depth/payload` 命中 **0**；两契约四份全 `pass/rc=0` 且每份都在、
tail 无帧词」。源码核对发现：`probe_full_run_ledger.py::account_a` 的
`tail_frame_word_zero` 断言只遍历 `if s in (C1, C2)`——**作用域是 2/129**，
后半句「两契约 tail 无帧词」明确，但前半句「帧词表命中 0」无作用域限定，
容易被读成「全量产物 tail 零帧词」。200（r121）把「产物零帧字段」升级为
`Run.to_dict()` 结构必然（7 字段），同样只做了 schema 结构侧 + 合成 sentinel
输入输出侧，**从未对真实全量产物的 tail 文本做过全体普查**。

本轮只量一件从未量过的事：**六份全量产物（r117–r121）的 129 份 `tail`
文本里，同源 FRAME_KEYS 到底命中几条？命中的是不是契约自报文案？**

便宜对照（全部只读产物 JSON / 源码 AST，零沙箱、零真实 expr / commit）：

| 检查 | 实测 |
|---|---|
| §199 断言作用域（AST 实证） | `account_a` 里 `if s in (C1, C2)` 唯一谓词，lineno 158，常量 C1=`contract_context_gate_test.py`、C2=`contract_inliner_relax_test.py` ⇒ 作用域 **2/129** |
| 六份产物 tail 字段 | 每份 runs=129（r118 首跑 130、fail=1 单列），tail 全为 str、长度 72–332 |
| 同源帧词表命中 | 复用 `probe_full_run_ledger.FRAME_KEYS`（不另写词表，skill 契约⑥同源），干净轮恒 **3 条**（r118 red 多 1 条 signature_impostor 的 selftest），跨 5 轮稳定 |
| 三条命中逐条对回源码 | `knowledge_consume`(hit)/`sampling`(depth)/`serve`(resolve) 命中词都在各自契约的 `PASS ...` 文案里 ⇒ self-report |

⇒ 第 85 条「叫 applied ≠ 做了」、skill 契约⑤「静态不得声称看到了运行」的
产物侧实例：tail 里的 `policy`/`resolve` 字样是契约**打印的文案**，
不是 runner 记的帧、不是「默认生效」的运行证据。
⛔ 本轮纯只读取证：零真实 expr / commit / `main() --repo`、零 F2P / 收益，§183 零触碰。

═══ 二、四本账（⛔ 不合并成布尔）═══

**A 作用域层**：从 `probe_full_run_ledger.py` 源码 AST 抽 `account_a` 的作用域谓词，
实证唯一 `if s in (C1, C2)`（lineno 158）、常量解析为两份验收契约 ⇒ §199 的
`tail_frame_word_zero` 覆盖 2/129。不是文本猜测，是 AST 结构实证。

**B 全体命中层**：六份产物逐份逐条扫 `runs[].tail`，用同源 FRAME_KEYS：

| 产物 | runs | 帧词命中 | signature |
|---|---|---|---|
| r117 / r118b / r119 / r120 / r121（干净轮） | 各 129 | 各 3 | knowledge_consume(hit) + sampling(depth) + serve(resolve) |
| r118 首跑（red，fail=1） | 130 | 4 | 上三条 + signature_impostor(selftest) |

干净轮命中 signature 跨 5 份**完全一致**；c1c2（两验收契约）命中 **0**，
非 c1c2 命中 19（六轮累计 6×3+1）。命中稳定可归因，不是动态分母。

**C 归因层（self-report，非运行证据）**：三条命中逐条对回契约源码，
命中词都在 `PASS ...` 文案里（`word_in_pass_text=True`）；runner 只按
`p.returncode == 0` 记账（§200 实测）、产物 `Run.to_dict()` 无帧字段（结构必然）。
⇒ tail 文本账与帧运行账**两本分开记、分开报**：命中 ≠ 运行证据，
若把 `policy`/`resolve` 字样当「默认生效的运行证据」，就重犯 §192 的类型混淆。
⛔ 这是作用域收窄 + 首次全体普查，不是新鉴别力、不是产品洞。

**D 边界层**：三分母 `135/119/94` 双源（rows 长度 == summary，复用 r121 同源）；
superseded 逐键磁盘 hash 全匹配；验锚 `OK 3/3 diffs=0`；192 分母闸——本轮两个
新文件 `resolve_policy(...)` AST 调用点均 **0**；193 `coverage_scripts` 未漂移
（新存档 `.jsonl`、不新增 `scripts/*.json`）；§183 五项（真实 expr / commit /
`main() --repo` / F2P / 收益）全 0。

═══ 三、结论（收窄作用域，不翻案）═══

⛔ **199/200 方向不变**：两验收契约 tail 无帧词成立（c1c2 命中 0）、
产物零帧字段结构必然成立（7 字段、无 profile 出口）。本轮只做两件事：

1. §199「帧词表命中 0」的**作用域显式化**：从无限定读数收窄为
   **2/129（仅 C1/C2 两验收契约）**，源码 AST 实证。
2. 首次给出**全体 129 份 tail 的帧词命中读数**：干净轮恒 **3 条**，
   逐条都是契约 self-report 文案，非运行证据。

这不是产品洞、不是新鉴别力，也不等于「帧词命中就说明 default 生效」——
恰恰相反：命中词是文案，拿它当运行证据就是口径混淆（skill 契约⑤）。
既不说默认生效，也不说默认没生效，**不报收益**。缺口不变：「默认 policy
对象 → 主流程消费链」的绑定证据仍须跑 `main() --repo` 碰 §183 ⇒ 需取证面显式拍板。
⛔ 不推翻 189–200、不改任何判据 / 尺子 / 存档口径、`aether/` 零回写。

═══ 四、设施 / 契约 / 反证 / 静态四项 ═══

三件套：`scripts/probe_tail_selfreport.py`、
`scripts/tail_selfreport_census.jsonl`（存档 sha `b02fcbb6…`）、
`scripts/tail_selfreport_contract.py`（r116–r121 同构 `ck` 合规形态；
⛔ 有意放 `scripts/`、不进 `aether.check::discover()` 面，理由与代价
见 §198 第五段）。

单跑：`closure 23/23`；契约 **A–E 17 条 + F 组**全绿（16 条 F 断言、
F2 逐份重扫六份产物）。

注入反证（拆 A/B 两段独立进程，避免 spawn 累积 `SIGTERM(137)`）：
A 段 `17/17` 条件逐条撤回恰好命中自身、`16/16` 定向叶子篡改令条件翻转、
`3/3` 事故补丁（A 作用域 / B 命中 / C 归因）多条件同时打红；
B 段 `16/16` F 组撤回、静态四项（真 3.9.6 parse、裸 `noqa` 0、
`git diff --check rc=0`、A1 四文件零命中 + 正例有牙）全通过、验锚同源。
`FALSIFICATION_OK_A=True` / `FALSIFICATION_OK_B=True`。

⛔ 尺子自身 **1 类真红**如实留痕（第 34 条：修尺子、不放宽断言）：
首跑 `closure 19/23`，红 `b2_all_runs_129` / `d1_denominator_dual_source` /
`d2_superseded_all_match` / `d5_no_dynamic_json_denominator`——前两项是
量具把 r118 首跑 130 runs 当全体 129、三分母口径猜错；后两项是 CALIBER_FILES
重复计 `probe_full_run_ledger.py` 两次（19 vs 18，r120 同型坑）。
修法：b2 改为「干净轮 129 + r118 red 130 单列」、三分母/superseded/selfcheck
复用 r121 同源实现、CALIBER 去重，**不放宽断言**，重生成 `23/23`。

═══ 五、边界 / 开口 / 拍板清单 ═══

⛔ r115 / r117 已登记的两个动态分母开口本轮预防性绕开、未触发：
193 `coverage_scripts` 钉常量（新存档 `.jsonl`、无新 `scripts/*.json`）；
r117 `contract_surface()` 全仓契约快照钉死 127 份（产物闸放 `scripts/`、
不进 discover 面；实测 discover 仍 127、不含 tail_selfreport）。
代价与 §197–200 相同：**本产物闸不在全量发现面，全量不为它 +1，
运行时证据是单跑复核**；修这两处判据口径属另一次拍板，不擅自开工。

拍板清单未变，合计 **4 条**（② 多步状态序列、③ CI 先 `bootstrap`
再跑 H 组、⑤ 放宽 / 降级 deny-modules、190 留下的 `ok_nogold`
ledger 语义 / 189 反证组补样本），一律未开工；r118 新开口「修 r117
F3 全仓契约快照判据口径」单列、不并入。① 已取证收口、④ / ⑥ 已落地。

═══ 六、全量验收收口（2026-11-18）═══

首跑即全绿，**无 r114–r118 那种首跑真红**：脱管 env（只 unset
`PYTHONPATH`）、`-j 2`、后台按产物判定（⛔ 通知 exit code 不作判据）。

`/tmp/r122_full.json` 产物读数：`counts pass=129 / fail=0 / skip=0 /
timeout=0 / error=0`、`n_scripts 127`、`n_runs 129`、`jobs 2`、
`ok=True`、`exit_code=0`、`status {'pass': 129}`、`rc {0: 129}`、
`n_bad 0`（从 `runs` 派生：非 `pass` 项 0；顶层无 `n_bad` 字段，
与 r119–r121 同口径）；`/tmp/r122_full.rc = exit=0 / done`、`stderr` 空。
零真红印证两处预防性绕开成立且未被触发：产物闸放 `scripts/`、
存档 `.jsonl`，127 分母与 `coverage_scripts` 常量均未漂移，不必如
r118 那样改名移出扫描面。

`undeclared_modes` 仍 10 份、**不含** `tail_selfreport` / `stub_gate` /
`full_run_ledger` / `truerun` / `product_label`：证实本产物闸不进全量发现面，
全量不为它 +1，运行时证据是 §201 第四段的**单跑复核**（`closure 23/23`、
契约 A–E 17 + F、反证 A/B 两段、静态四项）。代价如实登记，不冒充全量绿。

全量后复核：`pfl.anchor_report()` `ok=True repos=3 diffs=[] caliber_diffs=[]`；
`git diff --check rc=0`；`HEAD == origin/main == c170ec4`、工作区干净
（三件套 + 五段已先于全量提交推送）。

拍板清单与边界未变，见第五段：本轮仍是纯只读取证 +
归档，§183 零触碰、未改 189–200 任何判据 / 尺子 / 存档口径、
不报收益、不构成「默认生效」的新证据。

### 202. ⛔ **§199/§201「帧词表命中」用的是子串匹配：`hit` 只是 `hit_channels` 的子串，词边界严格匹配下干净轮命中从 3 条降到 2 条、差恒 1（跨七轮稳定）——「命中数」读数依赖匹配方式，子串命中 ≠ 词命中 ≠ 帧字段**（2026-11-18）

═══ 一、起点：一条被当成「词命中」的读数从没核过匹配方式 ═══

201（r122）量出「全体 129 份 tail 帧词命中 3 条」（knowledge_consume=hit /
sampling=depth / serve=resolve），归因都是契约 PASS 文案 self-report、非运行证据。
但两代量具的匹配实现从来没被核过：`probe_full_run_ledger._frame_keys` /
`tail_frame_word_zero` 与 `probe_tail_selfreport._frame_hits` 都是
`k in tail.lower()`——**子串包含**，没有词边界、没有 `re.search(r"\bk\b")`。

子串匹配会把业务术语里的字母组合算成「帧词命中」：`hit` 会命中
`hit_channels`（知识消费契约的字段名），`call` 会命中 `callable`，
`trace` 会命中 `traceback`。§199/§201 把这种读数叫「帧词表命中」，
等于把子串巧合当词命中用。本轮只量一件从未量过的事：
**同源 FRAME_KEYS 在「子串匹配 vs 词边界严格匹配」两个口径下，命中数差多少？**

便宜对照（只读产物 JSON / 源码 AST，零沙箱、零真实 expr / commit）：

| 检查 | 实测 |
|---|---|
| 匹配实现（AST 实证） | `_frame_keys`/`account_a`/`_frame_hits` 全为 `in` 比较、`re_call_count=0`、`\b` 字面 0 ⇒ 纯子串 |
| 干净轮子串命中 | 恒 3 条（hit + depth + resolve），跨 r117–r122 六份干净轮 signature 完全一致 |
| 干净轮词边界命中 | 恒 2 条（depth + resolve），`hit` 出局 |
| 差值 | 恒 **1**，六份干净轮一致；r118 red 那份 4→3 差也是 1 |

⇒ skill 契约④「暴露≠使用」+ 契约⑥「判据同源/反证」的产物侧实例：
「命中 3 条」这个读数本身依赖匹配口径，口径不同答案不同。
⛔ 本轮纯只读取证：零真实 expr / commit / `main() --repo`、零 F2P / 收益、§183 零触碰。

═══ 二、四本账（⛔ 不合并成布尔）═══

**A 匹配口径层**：AST 实证两代量具的匹配函数——`_frame_keys`（lineno 138）、
`account_a`（144）、`_frame_hits`（196）的 `in_compare_count>0`、`re_call_count=0`、
`\b` 字面 0；复用同源 `probe_full_run_ledger.FRAME_KEYS`（10 词、不另写词表，
caliber 21 键无重复，避开 r120/r122 的重复坑）。

**B 双口径对拍层**：七份产物逐份逐条扫 `runs[].tail`，两套口径都算：

| 产物 | runs | 子串命中 | 词边界命中 | 差 |
|---|---|---|---|---|
| r117 / r118b / r119 / r120 / r121 / r122（干净轮） | 各 129 | 各 3 | 各 2 | 各 1 |
| r118 首跑（red，fail=1） | 130 | 4 | 3 | 1 |

干净轮两套 signature 各自跨轮完全一致；子串 3 条、词边界 2 条、差恒 1。

**C 归因层（命中词性质）**：对干净轮逐命中定位——
`hit`（knowledge_consume）= **substring_only**：词边界严格匹配命中 0，
宿主词 `hit_channels` 在契约源码与产物 tail 都逐字存在（对回实测）；
`depth`（sampling）/ `resolve`（serve）= **word**：词边界仍命中，
但仍是契约 PASS 文案（`depth=1` / `先 resolve 再判`），非 runner 帧。
⇒ 子串命中账与词命中账**两本分开记**：命中 ≠ 运行证据，
3 条（或 2 条）无论哪套口径都是 self-report 文案。§201 方向不变。

**D 边界层**：三分母 `135/119/94` 双源（复用 r121 同源）；
superseded 逐键磁盘 hash 全匹配；验锚 `OK 3/3 diffs=0`；192 分母闸——本轮两个
新文件 `resolve_policy(...)` AST 调用点均 **0**；193 `coverage_scripts` 未漂移
（新存档 `.jsonl`、契约在 `scripts/`、无新 `scripts/*.json`）；§183 五项全 0。

═══ 三、结论（收窄口径，不翻案）═══

⛔ **199/200/201 方向不变**：3 条命中仍是 self-report 文案、非运行证据，
产物零帧字段结构必然，§199 断言作用域 2/129——本轮一条不改。只做一件事：
把「帧词表命中 3 条」的**口径显式化**——那是**子串命中数**；
词边界严格匹配下是 **2 条**，差的 1 条是 `hit_channels` 的子串巧合。
子串命中 ≠ 词命中 ≠ 帧字段；拿任一口径的命中当「默认生效运行证据」
仍是 §192 类型混淆（skill 契约⑤）。既不说默认生效也不说没生效，**不报收益**。
缺口不变：「默认 policy 对象 → 主流程消费链」绑定证据仍须跑 `main() --repo`
碰 §183 ⇒ 需取证面显式拍板。
⛔ 不推翻 189–201、不改任何判据 / 尺子 / 存档口径、`aether/` 零回写。

═══ 四、设施 / 契约 / 反证 / 静态四项 ═══

三件套：`scripts/probe_frameword_caliber.py`、
`scripts/frameword_caliber_census.jsonl`（存档 sha `41b3be2e…`）、
`scripts/frameword_caliber_contract.py`（r116–r122 同构 `ck` 合规形态；
⛔ 有意放 `scripts/`、不进 `aether.check::discover()` 面，理由与代价
见 §198 第五段）。

单跑：`closure 25/25`；契约 **A–E 21 条**全绿（A4+B8+C6+D2+SELF1）。

注入反证（拆 A/B 两段独立进程，避免 spawn 累积 `SIGTERM(137)`）：
A 段 `21/21` 条件逐条撤回恰好命中自身、`20/20` 定向叶子篡改令条件翻转、
`3/3` 事故补丁（A 口径 / B 读数 / C 归因）多条件同时打红；
B 段 `14/14` F 组撤回、静态四项（真 3.9.6 parse、裸 `noqa` 0、
`git diff --check rc=0`、A1 四文件零命中 + 正例有牙）全通过、验锚同源。
`FALSIFICATION_OK_A=True` / `FALSIFICATION_OK_B=True`。

⛔ 本轮量具首跑即 `25/25`（无 r120/r122 那种尺子自身真红）：写法上
主动避开三处已知坑——CALIBER_FILES 不重复（21 键）、归因宿主词逐字对回源码+
产物 tail 双源、匹配实现走 AST 而非文本猜；清理死代码后不放宽任何断言重跑仍绿。

═══ 五、边界 / 开口 / 拍板清单 ═══

⛔ r115 / r117 已登记的两个动态分母开口本轮预防性绕开、未触发：
193 `coverage_scripts` 钉常量（新存档 `.jsonl`、无新 `scripts/*.json`）；
r117 `contract_surface()` 全仓契约快照钉死 127 份（产物闸放 `scripts/`、
不进 discover 面；实测 discover 仍 127、不含 frameword）。
代价与 §197–201 相同：**本产物闸不在全量发现面，全量不为它 +1，
运行时证据是单跑复核**；修这两处判据口径属另一次拍板，不擅自开工。

拍板清单未变，合计 **4 条**（② 多步状态序列、③ CI 先 `bootstrap`
再跑 H 组、⑤ 放宽 / 降级 deny-modules、190 留下的 `ok_nogold`
ledger 语义 / 189 反证组补样本），一律未开工；r118 新开口「修 r117
F3 全仓契约快照判据口径」单列、不并入。① 已取证收口、④ / ⑥ 已落地。

═══ 六、全量验收收口（2026-11-18）═══

首跑即全绿，**无 r114–r118 那种首跑真红**：脱管 env（只 unset
`PYTHONPATH`）、`-j 2`、后台按产物判定（⛔ 通知 exit code 不作判据）。

`/tmp/r123_full.json` 产物读数：`counts pass=129 / fail=0 / skip=0 /
timeout=0 / error=0`、`n_scripts 127`、`n_runs 129`、`jobs 2`、
`ok=True`、`exit_code=0`、`status {'pass': 129}`、`rc {0: 129}`、
`n_bad 0`（从 `runs` 派生：非 `pass` 项 0；顶层无 `n_bad` 字段，
与 r119–r122 同口径）；`/tmp/r123_full.rc = exit=0 / done`、`stderr` 空。
零真红印证两处预防性绕开成立且未被触发：产物闸放 `scripts/`、
存档 `.jsonl`，127 分母与 `coverage_scripts` 常量均未漂移，不必如
r118 那样改名移出扫描面。

`undeclared_modes` 仍 10 份、**不含** `frameword` / `tail_selfreport` /
`stub_gate` / `full_run_ledger` / `truerun` / `product_label`：证实本产物闸
不进全量发现面，全量不为它 +1，运行时证据是第四段的**单跑复核**
（`closure 25/25`、契约 A–E 21 + F、反证 A/B 两段、静态四项）。
代价如实登记，不冒充全量绿。

全量后复核：`pfl.anchor_report()` `ok=True repos=3 diffs=[] caliber_diffs=[]`；
`git diff --check rc=0`；`HEAD == origin/main == d9aff79`、工作区干净
（三件套 + 五段已先于全量提交推送）。

拍板清单与边界未变，见第五段：本轮仍是纯只读取证 +
归档，§183 零触碰、未改 189–201 任何判据 / 尺子 / 存档口径、
不报收益、不构成「默认生效」的新证据。

### 203. ⛔ **「帧词命中数」依赖第三个正交口径——观测面：契约 stdout 全文 vs 产物 tail（`_summarize_out` 末4行/400字截断）。6 条契约实证 4 条全文命中严格多于 tail；C1 的 `selftest` 是词边界真词却被截断完全砍掉——§199「tail 无帧词」绿灯靠截断「看不见」挣来，不是真没有**（2026-11-18）

═══ 一、起点：命中数只在「产物 tail」一个观测面上量过 ═══

199/201/202/r123 一路把「帧词命中」收窄到可复现的读数：作用域 2/129、
全体 3 条 self-report、子串 vs 词边界差恒 1。但四轮的命中数**全部只在
产物 `runs[].tail` 一个观测面上量过**——而 tail 是
`aether.check._summarize_out` **成功分支** `lines[-4:][:400]` 的截断结果
（源码 AST 实证：`if ok` 分支含 `Slice(lower=-4)` 与 `Slice(upper=400)`；
失败分支另走「保留信号行」逻辑，两个观测面本就不同）。

于是「产物 tail 里看不到 X」被当成了「契约 stdout 里没有 X」。
本轮只量一件从未量过的事：**同一条契约，stdout 全文与产物 tail 两个
观测面上，同源 FRAME_KEYS 的命中数差多少？** 便宜对照（单跑 1 条）即见
`memory.recall` 的 `call` 在 stdout 全文命中、被末4行截断砍掉。

| 检查 | 实测 |
|---|---|
| 观测面定义（AST） | 成功分支末4行+400字截断、失败分支保留信号行 ⇒ 两面不同 |
| tail 保真度 | 6 条契约 tail 逐字 == stdout.strip() 末4行（成功分支口径） |
| 全文 vs tail 子串命中 | 6 条里 4 条全文严格多于 tail（差 1 词），2 条相等 |
| 与 r123 的关系 | 正交：r123 量「匹配方式」（子串/词边界），本轮量「观测面」（全文/tail） |

⇒ skill 契约⑤「静态不得声称看到了运行 / 局部观测不得声称全貌」的产物侧实例。
⛔ 本轮纯只读取证：契约单跑是原始证据采集（env 脱管、非真实 expr / commit /
`main() --repo`）、量具本体零 spawn、零 F2P / 收益、§183 零触碰。

═══ 二、四本账（⛔ 不合并成布尔）═══

**A 观测面定义层**：AST 实证 `_summarize_out` 的两个分支——成功 `lines[-4:][:400]`
截断、失败保留信号行（`_BAD_LINE_RE.search`）；产物 tail = 成功分支截断。
故「产物里没有」是**截断后的局部观测**，不等于「契约 stdout 里没有」。

**B 三口径对拍层**：6 条验收契约（含 C1/C2）单跑拿 stdout 全文存档，与 r123
产物 tail 对拍，逐条记子串全文 / 子串 tail / 词边界全文 / 词边界 tail：

| 契约 | stdout 全文(子串) | tail(子串) | 差 | 词边界(全文) |
|---|---|---|---|---|
| context_gate (C1) | selftest | — | **selftest** | selftest（真词） |
| default_effect | resolve | — | **resolve** | — |
| knowledge_consume | call, hit | hit | **call**(=recall 子串) | — |
| serve | payload, resolve | resolve | **payload** | payload, resolve |
| sampling | depth | depth | — | depth |
| inliner_relax (C2) | — | — | — | — |

4 条有差、2 条无差（sanity）；6 条 tail 全部逐字忠实末4行。

**C 归因层（差集性质）**：差词全部逐字存在于 stdout 全文（只是 tail 看不到）；
`call` 来自 `memory.recall` 子串；13 行命中词所在行都含 `PASS` / 账本 / ⛔ 字样
⇒ 差词仍全是契约 self-report 文案、非 runner 帧、非运行证据。
**关键**：C1 的 `selftest` 是词边界严格匹配下的真词（word_full 命中），
却被末4行截断完全砍掉（word_tail 无）⇒ §199「C1/C2 tail 无帧词」这个绿灯
是靠截断「看不见」挣来的。命中数三个观测面（全文子串 / tail 子串 /
词边界）**三本分开记**，不合并成布尔。

**D 边界层**：三分母 `135/119/94` 双源（复用 r121 同源）；superseded 逐键
磁盘 hash 全匹配；验锚 `OK 3/3 diffs=0`；192 分母闸——本轮两个新文件
`resolve_policy(...)` AST 调用点均 **0**；193 `coverage_scripts` 未漂移
（新存档 `.jsonl`、契约在 `scripts/`、无新 `scripts/*.json`）；§183 五项全 0。

═══ 三、结论（收窄口径，不翻案）═══

⛔ **199/200/201/202/r123 方向一条不改**：3 条命中仍是 self-report 文案、
非运行证据，产物零帧字段结构必然，§199 断言作用域 2/129，子串命中数 3、
词边界 2——本轮一条不翻。只增加一件事：
把「帧词命中数」显式化为**依赖观测面**的读数——stdout 全文与产物 tail
不是同一本账，tail 是截断后的局部观测；拿「tail 里没有」当「stdout 里没有」
是局部观测冒充全貌（skill 契约⑤）。C1 的 `selftest` 假绿灯只说明截断会
隐藏真词，不说明产品有帧证据——它仍是契约 PASS 文案。
既不说默认生效也不说没生效，**不报收益**。
缺口不变：「默认 policy 对象 → 主流程消费链」绑定证据仍须跑 `main() --repo`
碰 §183 ⇒ 需取证面显式拍板。
⛔ 不推翻 189–202、不改任何判据 / 尺子 / 存档口径、`aether/` 零回写。

═══ 四、设施 / 契约 / 反证 / 静态四项 ═══

四件：`scripts/probe_obs_surface.py`、`scripts/obs_surface_stdout.jsonl`
（原始证据：6 条契约 stdout 全文，Bash 独立进程采集避 spawn 累积 SIGTERM）、
`scripts/obs_surface_census.jsonl`（sha `84c02041…`，stdout sha `4457d828…`）、
`scripts/obs_surface_contract.py`（r116–r123 同构 `ck` 合规形态；
⛔ 有意放 `scripts/`、不进 `aether.check::discover()` 面）。
⛔ 量具本体纯只读、不 spawn；契约单跑是采集步骤，与 r118–r123「读现成
产物」同构，只是本轮的原始产物是 stdout 存档。

单跑：`closure 24/24`；契约 **A–E 24 条**全绿（A4+B6+C7+D7）。

注入反证（拆 A/B 两段独立进程，避免 spawn 累积 `SIGTERM(137)`）：
A 段 `24/24` 条件逐条撤回恰好命中自身、`24/24` 定向叶子篡改令条件翻转、
`3/3` 事故补丁（A 观测面 / B+C 对拍归因 / D 边界）多条件同时打红；
B 段 `12/12` F 组撤回、静态四项（真 3.9.6 parse、裸 `noqa` 0、
`git diff --check rc=0`、A1 扫描面本轮产物零命中 + 正例有牙）全通过、验锚同源。
`FALSIFICATION_OK_A=True` / `FALSIFICATION_OK_B=True`。

⛔ 本轮量具两次尺子真红均按「修尺子不放宽断言」处理：① 首版量具在
Python 进程内连续 spawn 6 契约触发 `SIGTERM(137)` ⇒ 改读预采集 stdout
存档（量具纯只读，与历史同构），断言不变；② A 账 AST 把 `lines[-4:]`
误判为 `Constant(-1)`（实为 `Slice(lower=UnaryOp(USub, 4))`）⇒ 精确重写
切片 AST 匹配，不放宽。corrigendum 后 24/24 稳定。

═══ 五、边界 / 开口 / 拍板清单 ═══

⛔ r115 / r117 已登记的两个动态分母开口本轮预防性绕开、未触发：
193 `coverage_scripts` 钉常量（新存档 `.jsonl`、无新 `scripts/*.json`）；
r117 `contract_surface()` 全仓契约快照钉死 127 份（产物闸放 `scripts/`、
不进 discover 面；实测 discover 仍 127、不含 obs_surface）。
代价与 §197–202 相同：**本产物闸不在全量发现面，全量不为它 +1，
运行时证据是单跑复核**；修这两处判据口径属另一次拍板，不擅自开工。

拍板清单未变，合计 **4 条**（② 多步状态序列、③ CI 先 `bootstrap`
再跑 H 组、⑤ 放宽 / 降级 deny-modules、190 留下的 `ok_nogold`
ledger 语义 / 189 反证组补样本），一律未开工；r118 新开口「修 r117
F3 全仓契约快照判据口径」单列、不并入。① 已取证收口、④ / ⑥ 已落地。

═══ 六、全量收口（r124，2026-11-18）═══

`a7d5ec8` 首跑即全绿：`ok=True`、`counts pass=129/fail=0/skip=0/
timeout=0/error=0`、`runs` 129 条 status 全 `pass`（派生 `n_bad=0`，
顶层无该字段）、`n_runs=129`、`n_scripts=127`、`jobs=2`、`exit_code=0`、
stderr 空。`undeclared_modes` 10 条（与 r119–r123 同一组，不含本轮
`obs_surface` 产物闸）。验锚同源 `ok=True repos=3 diffs=[]
caliber_diffs=[]`；`HEAD == origin/main == a7d5ec8`，工作区干净。
与 §197–202 同代价：产物闸放 `scripts/`、存档 `.jsonl`，不进
`discover()` 面、全量不为它 +1，运行时证据是单跑复核（§五）。
全量链 `…→d9aff79→9a2f6ff(r123)→a7d5ec8(r124)` 连续收口。

### 204. ⛔ **「帧词命中数」依赖第四个正交口径——字段选择面：产物 `runs[].tail` vs 元数据字段（`script` / `undeclared_modes` / `e2e_not_supported`）。九份全量产物实证：tail 面干净轮恒 3 条（r118 红轮 4 条），元数据三面跨 8 个干净轮恒定命中 7 条——且全部溯源到契约文件名常量（比 self-report 文案更弱的一类，连运行输出都不是）；两组命中脚本完全不重合**（2026-11-18）

═══ 一、起点：五轮命中数全在 `runs[].tail` 一个字段面上量过 ═══

199/201/202/203/r123/r124 一路把「帧词命中」收窄到可复现读数：作用域 2/129、
全体 3 条 self-report、子串 vs 词边界差恒 1、stdout 全文 vs tail 截断。但五轮
**全部只扫 `runs[].tail` 一个字段面**。产物 JSON 的 `Run.to_dict()` 固定 7 字段
（AST 实证 `script/mode/status/rc/seconds/reason/tail`）里，`script` 是字符串字段；
顶层还有 `undeclared_modes` / `e2e_not_supported` 两个契约名列表字段。
这些元数据字段面**从没对同源 FRAME_KEYS 做过命中扫描**。

本轮只量一件从未量过的事：**同一份产物，换一个字符串字段面扫，同源 FRAME_KEYS
的命中数和命中类别变不变？** 便宜对照（单跑预扫一份）即见 `runs[].script` 里
`contract_root_resolve_test.py` 命中 `resolve`、`contract_selftest_evidence_test.py`
命中 `selftest`、`contract_traceability_test.py` 命中 `trace`——这些是**文件名常量**，
不是契约 stdout 里的任何文案。

| 检查 | 实测 |
|---|---|
| 字段面定义（AST） | `Run.to_dict()` 7 字段，`tail` 只是其一；`script` 同为字符串面 |
| 四字段面 | tail / script / undeclared_modes / e2e_not_supported |
| tail 面命中 | 干净轮恒 3、r118 红轮 4（与前五轮一致） |
| 元数据面命中 | 跨 8 个干净轮恒定 7 条，全是契约文件名常量 |
| 与前三口径关系 | 正交：作用域 / 匹配方式 / 观测面 / 字段选择面，四本独立 |

⇒ skill 契约⑤「局部观测不得声称全貌」的产物侧第五个实例：
「产物里帧词命中数 3」只在 tail 面成立，换元数据面读数不同、类别更弱。
⛔ 本轮纯只读取证：读 /tmp 现成产物 JSON、零契约单跑 / spawn、零 F2P / 收益、§183 零触碰。

═══ 二、四本账（⛔ 不合并成布尔）═══

**A 字段面定义层**：AST 实证 `Run.to_dict()` 的 7 个 key 与 dataclass 字段；
`tail_not_only_surface = "tail" in keys and "script" in keys`。顶层两个列表面
由 B 账从产物实测（非 AST）。证明 tail 只是多个字符串面之一。

**B 四面对拍层**：9 份全量产物（r117–r124，含 r118 红轮）逐面扫同源 FRAME_KEYS：

| 字段面 | 干净轮(r124)命中 | 稳定性 |
|---|---|---|
| `runs[].tail` | knowledge_consume=hit / sampling=depth / serve=resolve（3 条） | 干净轮恒 3、r118 红轮 4（多 signature_impostor selftest） |
| `runs[].script` | root_resolve=resolve / selftest_evidence=selftest / traceability=trace（3 条） | 跨 8 干净轮恒定 |
| 顶层 `undeclared_modes` | selftest_evidence=selftest（1 条） | 跨 8 干净轮恒定 |
| 顶层 `e2e_not_supported` | root_resolve=resolve / selftest_evidence=selftest / traceability=trace（3 条） | 跨 8 干净轮恒定 |

元数据三面合计 7 条命中，跨 8 个干净轮签名逐字一致；`field_surface_matters=True`。

**C 归因层（命中类别）**：元数据面 7 条命中逐条溯源——全部是契约文件名子串
（`w in name.lower()` 且 `name` 形如 `contract_*.py`），`all_meta_hits_are_filename_constants=True`。
**关键**：tail 面命中脚本 {knowledge_consume, sampling, serve} 与元数据面命中脚本
{root_resolve, selftest_evidence, traceability} **完全不重合**（disjoint）——这是两组不同契约，
不是同一批契约的两种口径。元数据面命中是**文件名常量**，既非 runner 运行帧、
也非契约 stdout 的 self-report 文案，比 §201 的 self-report 更弱一类。
命中数四个面**四本分开记**，不合并成布尔。

**D 边界层**：三分母 `135/119/94` 双源（复用 r121 同源）；superseded 逐键磁盘
hash 全匹配；验锚 `OK 3/3 diffs=0`；192 分母闸——本轮两个新文件
`resolve_policy(...)` AST 调用点均 **0**；193 `coverage_scripts` 未漂移
（新存档 `.jsonl`、契约在 `scripts/`、无新 `scripts/*.json`）；§183 五项全 0。

═══ 三、结论（收窄口径，不翻案）═══

⛔ **199/200/201/202/203/r124 方向一条不改**：tail 面 3 条仍全是 self-report 文案、
非运行证据，产物零帧字段结构必然，作用域 2/129、子串命中 3、词边界 2、tail 截断
——本轮一条不翻。只增加一件事：把「帧词命中数」显式化为**依赖字段选择面**的读数
——tail 面与元数据面不是同一本账；元数据面命中是契约文件名常量，比 self-report
更弱，连运行输出都不是，两组命中脚本完全不重合。
既不说默认生效也不说没生效，**不报收益**。
缺口不变：「默认 policy 对象 → 主流程消费链」绑定证据仍须跑 `main() --repo`
碰 §183 ⇒ 需取证面显式拍板。
⛔ 不推翻 189–203、不改任何判据 / 尺子 / 存档口径、`aether/` 零回写。

═══ 四、设施 / 契约 / 反证 / 静态四项 ═══

两件新设施 + 一份存档：`scripts/probe_field_surface.py`（纯只读、读 9 份现成产物）、
`scripts/field_surface_census.jsonl`（存档，读现成产物无需原始证据副本）、
`scripts/field_surface_contract.py`（r116–r124 同构 `ck` 合规形态；
⛔ 有意放 `scripts/`、不进 `aether.check::discover()` 面）。

单跑：`closure 24/24`；契约 **A–D 24 条**（A4+B6+C7+D7）+ F 组全绿；
九份产物逐面 scan 与 8 干净轮元数据签名全复现。

反证（拆 A/B 两段独立进程，避免 spawn 累积 `SIGTERM(137)`）：
A 段 `24/24` 条件逐条撤回恰好命中自身、`24/24` 定向叶子篡改令条件翻转、
`3/3` 事故补丁（A 字段定义 / B 四面对拍 / C+D 归因边界）多条件同时打红；
B 段 `21/21` F 组撤回（注入 `R125_WITHDRAW=F` 得 `F_bad=21`）、
静态四项（真 3.9.6 parse 两文件、裸 `noqa` 0、`git diff --check rc=0`、
A1 扫描面 discover 仍 127 不含 field_surface + 正例 127 contract 可见）全通过、验锚同源。
`FALSIFICATION_OK_A=True` / `FALSIFICATION_OK_B=True`。

═══ 五、边界 / 开口 / 拍板清单 ═══

⛔ r115 / r117 已登记的两个动态分母开口本轮预防性绕开、未触发：
193 `coverage_scripts` 钉常量（新存档 `.jsonl`、无新 `scripts/*.json`）；
r117 `contract_surface()` 全仓契约快照钉死 127 份（产物闸放 `scripts/`、
不进 discover 面；实测 discover 仍 127、不含 field_surface）。
代价与 §197–203 相同：**本产物闸不在全量发现面，全量不为它 +1，
运行时证据是单跑复核**；修这两处判据口径属另一次拍板，不擅自开工。

拍板清单未变，合计 **4 条**（② 多步状态序列、③ CI 先 `bootstrap`
再跑 H 组、⑤ 放宽 / 降级 deny-modules、190 留下的 `ok_nogold`
ledger 语义 / 189 反证组补样本），一律未开工；r118 新开口「修 r117
F3 全仓契约快照判据口径」单列、不并入。① 已取证收口、④ / ⑥ 已落地。

═══ 六、全量收口（r125，2026-11-18）═══

`752add6` 首跑即全绿：`ok=True`、`counts pass=129/fail=0/skip=0/
timeout=0/error=0`、`runs` 129 条 status 全 `pass`（派生 `n_bad=0`，
顶层无该字段）、`n_runs=129`、`n_scripts=127`、`jobs=2`、`exit_code=0`、
stderr 空。`undeclared_modes` 10 条（与 r119–r124 同一组，不含本轮
`field_surface` 产物闸）。验锚同源 `ok=True repos=3 diffs=[]
caliber_diffs=[]`；读数取自 `752add6` 代码态，`HEAD==origin/main==752add6`，
工作区干净（第六段提交仅 README 文档、零代码变化）。
与 §197–203 同代价：产物闸放 `scripts/`、存档 `.jsonl`，不进
`discover()` 面、全量不为它 +1，运行时证据是单跑复核（§五）。
全量链 `…→9a2f6ff→a7d5ec8→7b38d90→752add6(r125)` 连续收口。

### 205. ⛔ **「帧词命中数」依赖第五个正交口径——run 状态面：pass 成功分支 tail（`_summarize_out(ok=True)` 末4行/400字截断）vs fail 失败分支 tail（`ok=False` 保留信号行+头尾+省略计数）。十份全量产物对拍同一条 `contract_signature_impostor`：9 个 pass 轮 tail 恒 200 字命中 0、唯一 fail 轮（r118）tail 801 字命中 selftest——同一契约、同一词表、同一匹配实现，命中数只随 run 状态面而变；命中的 selftest 仍是契约 self-report 文案、非运行帧**（2026-11-19）

═══ 一、起点：六轮命中数全在 status=pass 的成功分支 tail 上量过 ═══

199/201/202/203/r124/r125 一路把「帧词命中」收窄到四个正交口径：作用域 2/129、
子串 vs 词边界差恒 1、stdout 全文 vs tail 截断、tail vs 元数据字段面。但六轮
**全部只扫 `status=pass` 的成功分支 tail**——即 `aether.check._summarize_out(ok=True)`
的 `lines[-4:][:400]` 截断产物。源码里失败分支 `ok=False` 是另一套逻辑：保留信号行
（含 `❌`/`AssertionError`/`!=`）+ 上下各一行 + 头 6 行 + 尾 12 行 + 明确写出省略行数，
两个观测面本就不同（源码注释自己写明「失败时不能只取末4行」），却从没被当成独立口径量过。

本轮只量一件从未量过的事：**同一条契约、同一同源 FRAME_KEYS、同一子串匹配实现，
run 状态从 pass 变 fail 时，tail 帧词命中数变不变？** 便宜对照（扫 10 份现成产物的
`contract_signature_impostor`）即见：r118 首跑红轮它是唯一的 fail run，tail 801 字、
命中 `selftest`；其余 9 份它 pass，tail 恒 200 字、命中 0。

| 检查 | 实测 |
|---|---|
| 状态面定义（AST） | `_summarize_out` 有 `ok` 参数；成功分支 `[-4:]` + `[:400]` 两 Slice；失败分支 `keep.update` + `_BAD_LINE_RE` |
| 对拍对象 | 同一条 `contract_signature_impostor_test.py`，10 份产物各 1 条 run |
| pass 分支 tail | 9 轮恒 200 字、帧词命中 0 |
| fail 分支 tail | r118 唯一红轮 801 字、命中 `selftest` |
| 与前四口径关系 | 正交：作用域 / 匹配方式 / 观测面 / 字段面 / 状态面，五本独立 |

⇒ skill 契约⑤「局部观测不得声称全貌」的产物侧第六个实例：
「该契约 tail 帧词命中 0」只在 pass 成功分支成立，切到 fail 失败分支读数不同。
⛔ 本轮纯只读取证：读 /tmp 现成产物 JSON、零契约单跑 / spawn、零 F2P / 收益、§183 零触碰。

═══ 二、两本账（⛔ 不合并成布尔）═══

**A 状态面定义层**：AST 实证 `_summarize_out` 同时含 `ok` 参数、成功分支
`Slice(lower=UnaryOp(USub, 4))`（末4行）与 `Slice(upper=400)`（400字上限）、
失败分支 `keep.update(...)` 与 `_BAD_LINE_RE` 引用——两分支结构确实不同，
`two_branches_distinct=True`。证明 status 决定走哪个分支、也就决定 tail 观测面。

**B 跨状态对拍层**：10 份全量产物（r117–r125，含 r118 红轮）逐份定位同一条
`contract_signature_impostor_test.py`：

| run 状态 | 轮次 | tail 长度 | 帧词命中 |
|---|---|---|---|
| pass（成功分支截断） | 9 轮（r117/r118b/r119–r125） | 恒 200 字 | 0 |
| fail（失败分支保信号） | r118 唯一红轮 | 801 字 | `selftest` |

`status_surface_matters=True`：同契约同词表同匹配，命中数只随状态面变。
前四口径全是 pass 面内的口径，状态面是跨 pass/fail 的第五本账。

**C 归因层（命中类别）**：r118 fail tail 里 `selftest` 只出现在 1 行——
`PASS F4 ⛔ 真跑 Impostor：selftest 15/15 绿 + 签名 2/2 绿 + 4 位全 False + 对照打红`，
是契约自己的 self-report 文案（PASS/绿/⛔ 断言叙述），非 runner 运行帧、非帧字段赋值。
pass 轮的末 4 行里 `selftest` 完全缺席（`pass_selftest_absent_in_last4=True`）——
失败分支因「保信号行」而看得见、成功分支因「截断」而看不见。命中数两本账
（pass 面 / fail 面）分开记，不合并成布尔；唯一失败 run（n=1）**不外推统计规律**。

**D 边界层**：三分母 `135/119/94` 双源（复用 r121 同源）；superseded 逐键磁盘
hash 全匹配；验锚 `OK 3/3 diffs=0`；192 分母闸——本轮两个新文件
`resolve_policy(...)` AST 调用点均 **0**；193 `coverage_scripts` 未漂移
（新存档 `.jsonl`、契约在 `scripts/`、无新 `scripts/*.json`）；§183 五项全 0。

═══ 三、结论（收窄口径，不翻案）═══

⛔ **199/200/201/202/203/r124/r125 方向一条不改**：tail 面 3 条仍全是 self-report
文案、非运行证据，产物零帧字段结构必然，作用域 2/129、子串命中 3、词边界 2、
tail 截断、元数据面命中是文件名常量——本轮一条不翻。只增加一件事：把「帧词命中数」
显式化为**依赖 run 状态面**的读数——pass 面的 0 与 fail 面的 1 不是同一本账，
失败分支看得见只是因为它保留信号行，不是因为那里有运行帧证据。
既不说默认生效也不说没生效，**不报收益**。缺口不变：「默认 policy 对象 → 主流程消费链」
绑定证据仍须跑 `main() --repo` 碰 §183 ⇒ 需取证面显式拍板。
⛔ 不推翻 189–204、不改任何判据 / 尺子 / 存档口径、`aether/` 零回写。

═══ 四、设施 / 契约 / 反证 / 静态四项 ═══

两件新设施 + 一份存档：`scripts/probe_run_status_surface.py`（纯只读、读 10 份现成产物）、
`scripts/run_status_surface_census.jsonl`（存档，读现成产物无需原始证据副本）、
`scripts/run_status_surface_contract.py`（合规形态：conditions / verdict_from / run_c
内嵌 ck + fails.append + return fails）。

- 量具 closure **24/24**（A4+B6+C7+D7，全部实算、零手填）。
- 契约单跑 **24/24 + F 组全绿**；F 组：状态面 AST live 重算、r118/r124 跨状态
  live 重扫、pass/fail 命中签名差异反例、selftest self-report live 溯源、
  caliber 逐键 hash、验锚、A1 扫描面。
- A 反证（独立进程）：24/24 逐条撤回、24/24 定向叶子篡改、3/3 事故补丁全打红。
- B 反证（独立进程）：F 组撤回 14/14 全红（有牙）、真 3.9.6 parse OK、裸 noqa 0、
  `git diff --check` 干净、验锚 `ok=True repos=3 diffs=[] caliber_diffs=[]`；
  A1 扫描面 `discover()` 仍 127、不含 `run_status_surface`（正例有牙：127 个契约都在）。

═══ 五、边界 / 开口 / 拍板 ═══

本轮是纯只读收窄口径，**非产品洞、不报收益、不翻案 194–204、§183 零触碰**。
「帧词命中数」至此五个正交口径全部显式化（作用域 / 匹配方式 / 观测面 / 字段面 /
状态面），每一本都指向 self-report 或文件名常量、无一是运行帧证据——这是五轮的
共同结论，不是新鉴别力。缺口仍是「默认 policy 对象 → 主流程消费链」绑定证据
（须拍板、碰 §183）。
拍板清单未变，合计 **4 条**（② 多步状态序列、③ CI 先 `bootstrap`
再跑 H 组、⑤ 放宽 / 降级 deny-modules、190 留下的 `ok_nogold`
ledger 语义 / 189 反证组补样本），一律未开工；r118 新开口「修 r117
F3 全仓契约快照判据口径」单列、不并入。① 已取证收口、④ / ⑥ 已落地。

═══ 六、全量收口（r126，2026-11-19）═══

`e28efb8` 首跑即全绿：`ok=True`、`counts pass=129/fail=0/skip=0/
timeout=0/error=0`、`runs` 129 条 status 全 `pass`（派生 `n_bad=0`，
顶层无该字段）、`n_runs=129`、`n_scripts=127`、`jobs=2`、`exit_code=0`、
stderr 空。`undeclared_modes` 10 条（与 r119–r125 同一组，不含本轮
`run_status_surface` 产物闸）。验锚同源 `ok=True repos=3 diffs=[]
caliber_diffs=[]`；读数取自 `e28efb8` 代码态，`HEAD==origin/main==e28efb8`，
工作区干净（第六段提交仅 README 文档、零代码变化）。
与 §197–204 同代价：产物闸放 `scripts/`、存档 `.jsonl`，不进
`discover()` 面、全量不为它 +1，运行时证据是单跑复核（§五）。
全量链 `…→a7d5ec8→7b38d90→752add6(r125)→e28efb8(r126)` 连续收口。

### 206. ⛔ **「补完整闭环」命题被取证推翻：V6 判定层本来自洽（evidence 强制 + self-report 拦截 + reward 唯一派生），§192「运行证据 0/4」专指取证存档非判定层，§183 实跑帧来自取证尺子的链——闭环无需补；把 boltons 帧接进判定层 = 判据污染 / reward hacking**（2026-11-19）

═══ 一、起点：用户问「能补完整闭环吗」，四项授权逐层推翻前提 ═══

用户授权四项缺口（真实主流程绑定 / 判据语义三项 / 可观测性 / deny-modules）。
取证不是去「补」，而是先钉死「到底缺在哪、能不能补」，结果逐层推翻前提：

| 层 | 原以为的缺口 | 取证结论 |
|---|---|---|
| 缺口 2 判据语义 | 给 `adopt_probe` 的 `ok_nogold` 补分支 | `contract_nogold_gap` 的全部职责是记录「改动前状态」，改尺子 = 抹掉 §190 刚立的证据 ⇒ 改为 supersede 另立新判据 |
| 缺口 1/3/闭环 | aether/ 判定层没接主流程运行证据 | 判定层本来自洽；所有「缺口/证据」住在 `scripts/probe_*` 取证层，aether/ 判定层 0 消费 |
| §183 实跑 | 拿到帧就能补闭环 | 帧来自取证尺子跑 boltons 断言的链，与 V6 判定链是两条链；接进去 = 判据污染 |

⛔ 本轮纯只读取证：A/B 读源码 AST、C 读 /tmp 现成实跑产物 JSON；零契约单跑 /
spawn、零 F2P / 收益、不改判定层、不写判据结论。§183 实跑在**上游已按授权完成**，
本轮只读它的产物。

═══ 二、三本账 + 边界（⛔ 不合并成布尔）═══

**A 判定层闭环三证（源码 AST 实证）**：
1. `agent.as_runner()` 定义 `runner(h, spec) -> Verdict`（`agent.py:598`），是 Runner 协议入口。
2. 冻结闸 `aether/nongression.py:334` 对每个 verdict 调 `assert_verdict_sane(raw)`；
   该函数（`verifier.py:389`）先 `v.validate()` 强制 check 带 evidence，再
   `assert_no_self_report(v.evidence)` 拦截自述键，空 check 直接判 invalid（reward 归 0
   并留痕）。源码写明「绕过这一步，一个 `Verdict(passed=True, checks=())` 就能让任何
   任务通过 —— 闸变成假绿灯」。
3. `check_verdict()`（`verifier.py:402`）从账本读回 Verdict 时明确「忽略
   `payload["reward"]`：reward 只从 passed / error 派生」，构造 `Verdict(...)` 的关键字
   参数里没有 reward（AST 实证）；`evolution.py:1628` 的 `reward = self.runner(h, s).reward`
   是唯一奖励来源。

⇒ `decision_layer_closed_loop=True`。这套系统本来就拿真实运行证据判定、本来就拦
self-report、本来就防 reward 伪造。**闭环无需补**。

**B §192「0/4」作用域证伪**：`probe_default_effect.py` 的「产品主流程运行证据 0/4」
专指 189/190/191 三轮取证存档（零沙箱离线重放、`run_all(source, items, timeout, pkg)`
签名无 policy 参数），源码还明写「0 份产物是证据 0 次，不是『默认没生效』」。
它不是说 V6 判定层没跑真实验证。把取证存档的 0 读成判定层的 0 = 作用域漂移
（规则 201）。`run_all` 已带 `pkg` 参数 = 缺口 4 用户选的「整包装载替代」路径本就存在。

**C §183 实跑运行帧（只读上游产物）**：boltons 30 commit 全范围实跑，默认 `1111`
vs `strict 0000` 同源 A/B：

| relaxed 运行帧 | 默认 1111 | strict 0000 |
|---|---:|---:|
| `relaxed_adopted` | 946 | 0 |
| `relaxed_pruned_assign` | 112 | 0 |
| `relaxed_scopes_merged` | 29823 | 13 |
| `relaxed_rescue` | 443 | 0 |

4 个 commit 鉴别力 `0→≥1`（99dec84 +5、d0a284f +1、4aa77cd +2、8ba3a7f +2）；
more-itertools / attrs 是 0 候选，因尺子第 399 行硬编码 `f.startswith("boltons/")`
（量具限制，非仓库无 fix commit，规则 24）。这只证明**默认 policy 在取证尺子主流程里
真被消费**（取证存档运行证据 0→≥1），不是判定层运行证据，n=1 不外推。

**D 边界**：aether/ 源码对 `relaxed_*` 帧的读取点 **0 处**（`decision_layer_frame_reads=0`）；
把这四帧接进判定层 = 用 boltons 源码断言结果决定 V6 采纳哪个自我修改，违反
`verifier.py:16`「判据同源：复用被测对象自己的函数，不在验证器里重写一套」的
头号纪律 ⇒ reward hacking，不实施。本轮 `product_files_modified=0`、
`reward_definition_touched=0`、`gain_rows_reported_as_f2p=0`。

═══ 三、结论：闭环无需补，缺口是伪问题 ═══

⛔ **不翻案 192–205、非产品洞、不报收益、§183 在本轮零触碰**。真正的判定闭环
（`runner→Verdict→sane→reward`）从设计起就是自洽的，不需要「补」；用户追的
「主流程运行证据缺口」是取证尺子自己的口径问题（存档里没有 policy 帧字段），
不是 V6 判定层的缺陷。§183 实跑把取证存档的证据从 0 填到 ≥1，但它属于取证层，
不流进判定层，也不改变任何采纳决策——这正是规则 85「叫 applied ≠ 做了」的
反面：拿到帧 ≠ 闭环成立，因为闭环本来就成立、且这些帧不该进闭环。

诚实提示：4 条鉴别增益是取证尺子跑 boltons 题源的运行帧，与 §177 的 5 条真 F2P
**不是同一本账**（4 vs 5），不声称同源、不声称端到端真修复。

═══ 四、设施 / 契约 / 反证 ═══

产物四件套：`scripts/probe_mainflow_closure.py`（只读量具）、
`mainflow_closure_census.jsonl`（存档 `.jsonl` 避 193 F3）、
`mainflow_closure_contract.py`（28 条 = A7+B6+C8+D7 + F 组 12 条）。量具首跑
`closure 28/28`，契约 `conditions 28/28 verdict_bad=0 F_bad=0`。反证 A 段 28/28
撤回 + 28/28 定向篡改 + 3/3 事故补丁；B 段 12/12 F 组撤回全红 + 静态四项
（真 3.9.6 parse、裸 noqa 0、git diff --check、A1 扫描面 discover 仍 127 且不含
新产物闸）+ 验锚 `ok=True repos=3 diffs=[]`。首跑踩过一次量具断言误判
（`reward=` 出现在注释 `reward=1.0` 里被当构造参数），改用 AST 实证 `Verdict(...)`
调用的 keywords 不含 reward——修尺子不放宽断言。

═══ 五、边界 / 开口 / 拍板 ═══

本轮不构成新拍板项：闭环无需补 = 不动判定层、不动 reward 定义、不碰 §183、
不接 boltons 帧。若将来真要让「主流程运行帧」参与采纳判定，唯一合法形态是
让帧来自 **V6 自己的 harness / task 验证链**（`runner(h, spec)` 那条链、判据同源），
而不是取证尺子的 boltons 断言——那是独立的产品语义变更，须另一次拍板、逐字设计。

拍板清单变化：**原 4 条中缺口 2（判据语义三项）、缺口 1（主流程绑定）经本轮取证
判定为「前提不成立 / 伪缺口」，从待办中移除**；剩 ③ CI 先 `bootstrap` 再跑 H 组
（需 workflow scope PAT）、⑤ 放宽 / 降级 deny-modules（用户已选「不放宽、走整包装载
替代」⇒ 整包装载已由 `run_all(pkg=...)` 支持，无新改动）实为 0 条待开工。r118
新开口「修 r117 F3 全仓契约快照判据口径」单列、不并入。① 已取证收口、④ / ⑥ 已落地。

═══ 六、全量收口（r127，2026-11-19）═══

`7d30c9c` 首跑即全绿：`ok=True`、`counts pass=129/fail=0/skip=0/
timeout=0/error=0`、`runs` 129 条 status 全 `pass`（派生 `n_bad=0`，
顶层无该字段）、`n_runs=129`、`n_scripts=127`、`jobs=2`、`exit_code=0`、
stderr 空。`undeclared_modes` 10 条（与 r119–r126 同一组，不含本轮
`mainflow_closure` 产物闸）。验锚同源 `ok=True repos=3 diffs=[]
caliber_diffs=[]`；读数取自 `7d30c9c` 代码态，`HEAD==origin/main==7d30c9c`，
工作区干净（第六段提交仅 README 文档、零代码变化）。
与 §197–205 同代价：产物闸放 `scripts/`、存档 `.jsonl`，不进
`discover()` 面、全量不为它 +1，运行时证据是单跑复核（§四）。
全量链 `…→752add6(r125)→e28efb8(r126)→7d30c9c(r127)` 连续收口。

### 207. ⛔ **「多步状态序列」量级普查：§172 现象不是孤例，但量级小——4 个 fn / 319 组、诊断读数不报收益**（2026-11-19）

═══ 一、起点：用户拍板授权 ②「多步状态序列量级普查」 ═══

§172 只证明 boltons `93185b2`（daterange inclusive）1 个 commit 上「单表达式探针
表达不了多步状态序列」——人类测试在同一生成器上 `next(g2)` 两次（第二次期待
StopIteration），而探针每次求值新建生成器、表达不了「第 n 次」。§172-七-2 留下
量级普查为待办，多轮标「需拍板 / 非本判据域」。本轮经用户逐字拍板授权后开工，
先查重（30 轮记录确认从未量过）+ pre-check（三份存档都含 `stmt` vs `call` 两列，
数据 standing 足）才立题。

⛔ 纯只读取证：读 scripts/ 三份现成存档，零契约单跑 / spawn、零真仓访问、
零 F2P / 收益、§183 零触碰、不改产品代码 / 判据 / 任何已定存档口径。

═══ 二、口径（钉死在量具 CALIBER，契约 AST 核对防漂移）═══

以 `(repo, sha, fn)` 分组，对每条 `stmt` 做 AST 解析抽「消耗型调用」：
`next(x)/send(x)`（以第一实参源码为 receiver）或 `x.pop()/x.read()/x.seek()`
（以 receiver 源码为 key）。同一 `(kind, method, receiver_key, args_key)` 落在
≥2 条不同 stmt ⇒ 该 fn 命中。⛔ **args_key 是关键判别**：真多步是「对同一对象
重复**同一操作**观察状态演进」（next(it) 两次、pop(index) 两次）；而
`stream.write(b'abc')` vs `stream.write(b'')` 实参不同、后次返回 0 只因实参空串，
是两个独立断言——相同实参条件把它排除。不同实例（Stats([5,5]) vs Stats([0,0])）
亦不归并。这条真伪区分写进 selfcheck 与反证，口径漂移会被契约抓住。

═══ 三、读数（三本账 + 边界，⛔ 不合并成布尔）═══

| 存档 | rows | fn 组 | multistep 组 |
|---|---:|---:|---:|
| extract_downstream（135 主账） | 135 | 76 | 2 |
| criteria_gate_census（459 门普查） | 459 | 190 | 4 |
| no_result_attribution（94 归因） | 94 | 53 | 1 |

跨三存档 **7 次出现 / 4 个 distinct fn**：boltons `93185b2` daterange、
boltons `64e6430` iset、more-itertools `11c8280` lazy_consumption、
more-itertools `ddbbea2` infinite_iterables。§172 的 bug 在册（真阳性在）；
伪多步（write 异参 / Stats 异实例）不在（真阴性排除），selfcheck 10/10。

⛔ 边界：这是**已抽取判据存档内**的读数（4 fn），不是「119 commit 里所有潜在
多步 bug」的上界——没被抽取层物化出来的判据不在分母里。n=4 两个仓库，不外推。
读数是诊断性质，不是鉴别力增益、不是修复、不报收益。

═══ 四、设施 / 契约 / 反证 ═══

三件套：`scripts/probe_multistep_census.py`（只读量具，口径 CALIBER + discriminant
真伪判别）、`scripts/multistep_census_census.jsonl`（存档 `.jsonl` 避 193 F3）、
`scripts/multistep_census_contract.py`（35 项 = A6+B7+C6+D6+E5+F4+G1，放 scripts/
不进 discover）。量具 selfcheck 10/10、契约单跑 `conditions 25 total 35 fails 0`。
反证 A：25/25 前缀逐条精确打红；反证 B：4 组存档篡改命中对应 condition；
事故补丁：抹掉 args_key ⇒ write 伪多步混入（discriminant 转 False）、从 BARE_CONSUME
移除 next ⇒ 真多步检测失效（恢复后回绿）。验锚 `ok=True repos=3 diffs=[] caliber_diffs=[]`。
首跑踩过两次量具自身坑：① 连续 spawn 25 次触发 SIGTERM(137) ⇒ 改单进程内 import
反证；② anchor_report 误用不存在的入口 / discover 返回 Path 致 `in` 判断退化 ⇒
改量具自带 anchor_report + `str(p)` 判断——修尺子不放宽断言。

═══ 五、结论 ═══

⛔ **§172 现象不是孤例，但量级小**：4 个 fn、跨 2 仓库、诊断读数。这条口径是
「探针是否依赖跨语句状态」的只读量尺，把 §172 的个案变成可复现的普查读数，
但**不构成新拍板项、非产品洞、不报收益、不翻案 172–206、§183 零触碰**。
② 从「历史未开工的待拍板项」转为「已量级普查的诊断结论」，但它既不能让全量变绿、
也不改变任何采纳决策（unpassed_on_fixed 的多步判据仍需「支持第 n 次调用」的
判据形态扩张——那才是另一次拍板，本轮不并）。

═══ 六、全量收口 ═══

五段提交 `e97e3af`（README §207 前五段 + 三件套）已推送。全量两次原参数重跑
（`-m aether.check --json -j 2`，产物 `/tmp/r128_full.json`、`/tmp/r128_full2.json`）
读数**完全一致**：`ok=False`、`counts pass=128/fail=1/skip=0/timeout=0/error=0`、
`runs 129`（pass 128 / fail 1）、rc `{0:128, 1:1}`、`n_bad 1`（从 runs 派生、顶层无该字段）、
`n_runs 129`、`n_scripts 127`、`jobs 2`、`exit_code 1`、stderr 空、
`undeclared_modes 10` 不含 multistep。⛔ **不宣布 129/129**：唯一 fail 是
`contract_streaming_test.py` 的 I1/J3/K2 三条（217/200=1.08 遍、峰值 0.09 vs 0.51 MB、
0.09 vs 0.29 MB，67/70），与 r128 无关——五段提交零产品代码改动
（`git log 19cff76..HEAD -- aether/` 空）、r127 全量该契约曾 70/70 全绿、
**r127 干净 worktree（`19cff76`）在当前环境单跑同样红这三条同读数**、
验锚 `ok=True repos=3 diffs=[] caliber_diffs=[]`、工作区干净、无并发编辑、
同 Python 3.13.12 / 同参数。按纪律不改产品 / timeout / 判据凑绿，如实记 128/1。
通知 exit code 0 不作判据，按产物 JSON 判（首次误用 `python aether/check.py` 撞相对导入
零产物，已改 `-m` 入口）。

**补记（r129 根因钉死，修正「机器状态敏感」初判）**：I1 是对 `json.loads` 的
**确定性计数**（`_LG.json.loads` 被全局 monkeypatch，账本 200 条阈值 ≤210），机器负载
不可能多 17 次。轻量探针实测 **217 = 200 真实账本事件 + 17 次沙箱 broker handshake
的 JSON 解析**（样本参数 `{"command":"sandbox.broker.handshake",...}`，调用栈
`open→_brokered_builtin_open→_brokered_open→_broker_request_file_token→_broker_send_request`）；
J3/K2 的 tracemalloc 峰值同样被 broker IPC 内存污染。**脱管对拍铁证**：带 shim 单跑该
契约 67/70（三条全红），仅摘 `PYTHONPATH` 的 shim 项后同样单跑 **70/70 全绿**；
脱管全量（产物 `/tmp/r128_full_noshim.json`）**`ok=True` 129/129**（streaming 契约 70/70
ALL PASS），四元组完整（pass=129/fail=0、rc 全 0、`n_bad 0`、`n_scripts 127`、`jobs 2`、
`exit_code 0`、stderr 空）。全量 runner 的 `subprocess.run` 无 env 清洗、继承 `PYTHONPATH`
⇒ 每个契约子进程都被 shim 劫持。⇒ 真因是**当前会话的沙箱 shim 注入污染了全局
`json.loads` 计数器与内存峰值量具**，非产品回归、非 r128 引入、非机器负载。
⛔ 脱管读数仅用于根因诊断，不替代正式判据环境；按纪律不改产品 / timeout / 判据 /
全量命令。

**再补（r130 全量级污染面普查，纯读两份已有产物、零重跑）**：逐 run 对拍带 shim
`/tmp/r128_full.json` 与脱管 `/tmp/r128_full_noshim.json`（各 129 条、key 集合相同），
分三面量：① **状态/rc 面**：仅 1 条差异（`contract_streaming_test.py` fail/1 → pass/0），
其余 128 条逐条相同；② **断言读数面**（tail 归一化掉耗时行后逐字比）：同样仅这 1 条差异；
③ **耗时面**：82 条 >0.5s 差异、脱管普遍更快（如 `contract_srcmut_test.py` 79.65s→20.57s、
`contract_streaming_test.py` 23.53s→1.60s），是 shim broker IPC 每条文件操作的固定开销，
但**无一条因此 timeout 或改判定**。顶层 counts 唯一差异即这 1 条，undeclared_modes 完全相同。
⇒ shim 污染面在**判定层恰好 1 条、耗时层 82 条但不影响判定**，非系统性判据失效。
链 `…→19cff76→e97e3af→a22a1a2→cb53d4a`。第六段及两次补记均为纯文档提交（零代码），
详见当日日志。

---

## r175 · CI 真验证收口：判据口径改为可复现（用户拍板）

r174 把三真实 repo 的 bootstrap 接进 CI 后，3.12/3.13 全量仍各红同一组两项。
其中零契约 F3 的根因不是产品、也不是 bootstrap，而是**判据口径本身不可复现**：

- `probe_zero_discrimination.py::json_inventory()` 用 `ROOT.rglob("*.json")` 取分母，
  把本机被 `.gitignore` 忽略的 1197 份 `data/rea` 运行产物算进全仓 1280 份；
- 存档 `coverage_scripts = 29/1280 = 0.0227`；
- CI 是干净 checkout（版本控制内仅 56 份 JSON），实算 `29/56 = 0.5179`，
  同一份存档在两处读出不同覆盖率 ⇒ 本地绿、CI 红。

用户拍板「改为可复现口径」后：

- 分母改为 `git ls-files -z -- '*.json'` 的版本控制内源码面；git 失败 / 空集合
  fail-closed，不造占位快照、不把运行产物当证据（第 122 条）；
- 存档 B 账户与 `derived.scan_coverage` 改为 `0.5179`，`verdict` 文案同步为 29/56；
- closure 两条随口径同步：`b1` 阈值 `>=1000` → `>=50`（守的仍是第 57 条「空集合不能
  当分母」）、`b4_coverage_small` → `b4_coverage_strict_subset` 且条件 `0<coverage<1`
  （守的仍是「扫描面是真子集」）；189–192 存档、192 尺子、`aether/`、`§183` 一律不动；
- 五份互钉契约的硬编码断言同步（B1/B4/B5/B7、E10、D19），旁挂存档用各自生产脚本
  重算；互引用存档的循环 hash 链按 r137 既有归一机制登记合法旧值，**不做自豁免**；
- 结论方向不变：192 B 账的 0/28 仍是判据自锁下的构造必然，不报收益。

另一个红项是 `contract_spec_extract_test.py` 硬编码依赖人工留在临时目录的
`se_fix_src.txt` / `se_bug_src.txt`；改为从 bootstrap 锚 repo 的同一 commit 对现场
提取，CI 干净环境不再假红。3.9 job 在 `ubuntu-latest`（26.04）无 3.9 预编译，
单独钉 `ubuntu-22.04`，不删 job、不 `continue-on-error`。

### r176 · 声明下限 3.9 → 3.11：3.9 job 首次真跑全量暴露的存量兼容性红

commit `a957d0b` 推送后 CI run `46249773787`：3.12/3.13 全绿（r175 收口达成），
3.9 档首次越过 setup-python 与 bootstrap、真正跑到全量，暴露 **5 项红**
（pass=132 fail=5 skip=2）。逐项取证后确认：**全部是 r175 改动之外的存量 3.9
兼容性问题**，与判据口径/零契约重算无关。用户拍板「下沉声明到 3.11」。

| 根因 | 红项 | 3.11 实测 |
|---|---|---|
| 2 个 seed `task.py` 用 `match/case` + `zip(strict=True)`（r152 引入，均为 3.10+ 语法） | pycompat A1b、seeds B1/F3、truncation C4（部分） | 3.11 可解析可运行 |
| `scripts/swb_import.py:107` 用 `sys.stdlib_module_names`（3.10+），3.9 下为空 ⇒ 分类 fail-closed 落 `other_unknown` | import_failure B06/B24/C4 | 3.11 有该属性 |
| alias_demote H2/H3（CI 红、本地 3.9 不复现） | 随 CI bootstrap repo 状态/解释器差异 | 3.11 本机 rc=0 |

本机 3.11.15 对 5 份失败契约全部 rc=0（5/5 全绿）；核心包 61 模块在 3.11 下
全部 import 成功。⇒ 3.9 声明是**假绿**：CI 长期在 setup-python 阶段就红，从没真正
验过 3.9 全量。诚实做法是下沉声明，不是删 job / `continue-on-error` / 伪造兼容。

改动（3 文件，判据语义只在 pycompat 反证样本上随下限翻转）：
- `pyproject.toml`：`requires-python >=3.9` → `>=3.11`；
- `.github/workflows/verify.yml`：矩阵 3.9 → 3.11，去掉 22.04 特判（3.11 在
  ubuntu-latest 有预编译），仍用真下限档守声明、不删 job 不豁免；
- `tests/contract_pycompat_test.py`：`find_py39` → `find_py_min`（找真 3.11），
  B 组反证样本从 `dict | None`（3.11 已合法、会失效）改为 **f-string 表达式内
  反斜杠**（3.11 SyntaxError，PEP 701 到 3.12 才放开）——这是契约⑥「红测试
  反证项在版本变更后必须翻转」的直接应用，不降判据强度；A1 注解检查降级为
  卫生约束叙述（3.11 起 PEP 604 原生支持）。

⛔ `aether/check.py` 曾试着同步版本闸注释里的 requires-python 叙述，随即发现该
文件被三份互钉存档（policy_binding / selftest_evidence / signature_impostor，r137）
以 hash 钉死 ⇒ 全量 F1/F3/D37 红。为一行叙述去动三份存档 + 循环 hash 链不划算，
且那行注释讲的是**历史起因**（3.9 上 tomllib 缺失才立 MIN_PYTHON 闸），改写反而是
篡改史实 ⇒ 已回退，`check.py` 零改动。框架只读契约的 `MIN_PYTHON`，与 pyproject
无耦合，注释不同步不影响行为。

⛔ 不动：`contract_packaging_test.py` 的 `MIN_PYTHON=(3,11)` 本就是 3.11（tomllib），
与下沉后声明一致；`/tmp` fixture、零契约存档、r175 全部改动零触碰。
结论：这是**产品语义变更**（承认真实下限），不是判据自锁，也不报任何能力收益。

### r177 · 接线落地合成闭环：显式子命令 `repair-synthetic`（2026-11-30）

立项取证（只读取证报告 `V6-生产端到端立项取证-真正卡点-20261130.md`）确认：
「生产端到端真实修复 = 0」是**目标/能力结构性错配**，不是接线问题——`cmd_evolve`
是基因组/技能进化系统、判据是 characterization 行为快照，从设计上就不修真实 bug；
唯一端到端闭环 `synthetic_bug_pipeline.synthesize_and_repair` 此前生产零调用。
用户拍板方向 **A「接线落地闭环」**：把已有正证闭环从契约测试搬到生产可跑入口。

改动（2 文件，零判据语义变更）：
- `aether/cli.py`：新增显式子命令 `repair-synthetic`（`cmd_repair_synthetic`），
  入参 `--source`(健康源码路径，gold 唯一来源) / `--generator` / `--kinds` /
  `--which` / `--max-steps` / `--max-runs` / `--timeout` / `--out`；
  `bug_origin` 恒 `synthetic`，无任何参数可改写为 real；退出码只表示命令成败，
  「有没有修好」看产物 JSON 的 `n_f2p`/`n_found`/`n_repaired`。
  ⛔ 独立子命令，**不进 evolve 默认路径**（`cmd_evolve` 零引用）。
- `tests/contract_synthetic_bug_pipeline_test.py`：F1 从「cli.py 零引用」**升级**为
  「仅 `cmd_repair_synthetic` 引用、他处零引用」的 AST 强断言（删断言=降强度，不做）；
  新增 H 组——H0 分派表注册、H1 CLI 真跑有产出、H2 bug_origin 不可伪造、H3 非文件 fail-closed。
  只读取证证明 F1 非恒真（接线后 `ref_funcs=['cmd_repair_synthetic']`，模拟接线前为 `[]`）。

真跑冒烟（非契约自证）：真实 boltons `f1034b0:iterutils.py` 健康源、`lstrip_iter`
生成器 → `n_checked=2 / n_f2p=2 / n_found=2 / n_repaired=2`，逐 item 独立对拍
`independent_eq_healthy=True`，`bug_origin=synthetic`。

⛔ 口径诚实：这是**合成 bug 端到端修复机制**的生产可跑入口，证明「机制可从命令跑到」，
**不宣称**「自动修复真实历史 bug」（原料稀缺 r171 已证：99.4% fn_eq、F2P=0）。
端到端真实修复仍 0，不改变；不报能力收益。方向 B（攻判据侧 F2P）须另行拍板。

### r178 · B 方向取证 → C 目标边界钉死（2026-11-30）

用户拍板 B「攻判据侧 F2P」→ 选「1+3 组合」，按约定先只读取证、出行号级方案
（报告 `V6-B方向1加3组合行号级方案-20261130.md`）。两处反转：
① 切片 1（扩 `match=` 形态）的**执行侧早已就绪**（`environment.py:293-320`，blame
   `cf52f5e8`），缺口只在抽取器 `extract.py:230-249`（从不读 `cx.keywords` ⇒ match
   被静默剥掉）与 `:884-887`（row 无 match 键）；改它会触发 26 探针 / 27 存档逐键
   sha256 + ≈16 契约对拍红（r175 式重算 + 归一登记，不自豁免）。
② 切片 3（攻 `elsewhere`）经独立取证**无合法落点**：`elsewhere` 只在诊断脚本
   `probe_upper_bound.py:402-418` 事后判定，`aether/` 零命中；正确修法 `binop-flip`
   本在候选集（`synthesize.py:339-340`），是 `ok>best[0]` 同分先到先得 + AST 序
   `cmp@L122` 排在 `binop@L155` 前才输；全仓无 property/metamorphic/多健康实现对拍
   机制，held-out 只在 `generalization.py` 服务 `repair.py`（synthesize 层零引用）。

用户改拍「乙 = 切片 1 + 反例搜索」，先做成本最低的反例搜索（报告
`V6-反例搜索取证-绕开补丁黑盒可区分性-20261130.md`），得**负结果**：对
`64e6430` 的绕开补丁（`_cull:122` `>384`→`<384` 强制 compact 使 bug 分支永不执行）
做 16236 次随机序列 + n≤9 纯非负人类式操作穷举，合法输入空间内
**fix 与绕开补丁公开行为完全等价、0 分叉**；6 个随机分叉全依赖 `pop(负索引)`
边界怪异语义，不作合法判据。量具自证：真 F2P=b2/b3（吻合 §171 F2P=2）、
绕开补丁 10/10 全过（吻合 §171），首版假命中因 sanity `bug vs fix 差异=0` 被弃用。
⇒ §171「原则性鸿沟」成立，乙的前提（反例搜索打穿鸿沟）被证伪；切片 1 即使让
f5f5cd8 拿 F2P，按 §177 经验（5 条真 F2P→3 no_fix+1 elsewhere）端到端真修复仍极可能 0。

用户终拍 **C「目标边界钉死」**：新增 `tests/contract_capability_boundary_test.py`
（11 项全绿、0 SKIP），把「系统能做什么/不能做什么」钉成密闭可回归、有反证的断言：
- A 组 `cmd_evolve` + `evolution.py` 对 8 个 bug 修复/发现符号零引用（AST，含字符串
  常量防动态访问绕过）；B 组反证——注入 import/call/字符串三种形态必须转红（非恒真）；
- C 组全 cli.py 只有 `cmd_repair_synthetic` 引用闭环、`bug_origin` 不可伪造；
- D 组 README「真修复 0」口径段不可被改成能力宣称。

⛔ 本轮（r178）**零产品代码改动、零判据语义变更、零 hash 链触碰**：只新增 1 个契约文件
（+ 两份只读取证报告在 workspace）。端到端真实修复仍 0，不报能力收益。

### r179 · 放宽「离线可回归」宪法 → e-Otter++ 式 LLM 生成 F2P（2026-12-01）

用户拍板**放宽**「判据必须离线可回归、零第三方依赖」这条地基，按 e-Otter++
（IBM Research, alphaxiv 2508.06365，TDD-Bench 63% F2P）思路改一版。
⛔ 放宽的**精确射程**：宪法禁的从来不是"LLM 存在"，而是"判据随供给波动"。
所以 LLM 只放进**候选生成**侧，判据真伪裁定权一格不让：

- 新增 `aether/llm_f2p.py`（stdlib only、默认 off）：5 种 issue morph 提示 →
  LLM 生成 `assert fn(<字面量>) == <字面量>` → AST 提取成 V6 原生 `call/expect`
  判据（非字面量参数/目标不符/形态不对一律 fail-closed）→ critic 只留
  `classify_failure=="behavior"` 的红（crash/pass 丢弃）→ **纯规则 selector**
  在缺陷版/surrogate 上双跑，只有"缺陷红 + surrogate 绿"才标 `is_f2p`。
  surrogate 复用 `synthesize_patch(broken_src, tests)`（签名无 base，看不到答案）
  —— 对应 e-Otter++ "generated patch as imperfect stand-in"。selector 全程
  不调用 LLM，模型"自称 F2P"零效力（契约 D1 反证）。
- 新增 `tests/contract_llm_f2p_test.py`（27 项全绿、0 SKIP）：fail-closed、
  critic 分类、双跑四种组合、供给失败显式记账、端到端真跑、宪法边界 AST 钉死。
  契约开发过程自证伪抓到并修复两个真 bug（why 二次归一、非字面量参数）。
- `aether/cli.py` 新增显式子命令 `generate-f2p`（不进 evolve 默认路径）：
  `--source/--target/--issue/--surrogate/--model/--out`；surrogate 省略 ⇒
  fail-closed 记 `surrogate_missing`，**不算 F2P**。r177 F1 契约（cli 仅
  repair-synthetic 引用合成闭环）保持全绿，不冲突。

**宪法未放宽的部分**（逐条守住）：`pyproject dependencies=[]` 不变
（packaging A1-A3 全绿）；OllamaProvider 本就是 stdlib urllib、默认 off、
此前的 LLM 通道；新模块只 import `ast`/`typing`；供给异常显式入 report.errors，
绝不静默跳过；产物 `origin=llm_generated` 与手写/oracle 区分；`bug_origin`
口径不动。

**能力边界（诚实，不推翻 r178）**：本轮提升的是**拿到 F2P 判据**的能力
（卡点②信号源），**不等于**端到端真修复 > 0。判据消费链（3 no_fix + 1
elsewhere）与绕开补丁鸿沟（合法输入 0 分叉）未被触碰，r178「端到端真修复仍 0」
口径**继续成立**。本命令是 F2P 生成工具，不是"自动修真 bug 系统"。

**真跑读数**（本机 qwen2.5:14b，toy `add=a-b` 缺陷版 vs `add=a+b` surrogate）：
`generate-f2p` 5 morph 中 3 个产出可解析候选（2 个 `no_literal_assertion` 被
fail-closed 记入 errors），critic 3/3 保留行为红，selector 双跑 **3/3 F2P**
（`bug_red=True sur_green=True`），`origin=llm_generated`。这是"F2P 判据生成"
的真跑，⛔ 不是端到端真修复（consumer chain 未动）。

⛔ r179 只新增 1 个模块 + 1 个契约 + 1 个 CLI 子命令 + 本文档；不改任何 hash
钉死文件（内容寻址是固定清单制，新文件不入表），不改判据语义与 runner。

---

### 208. ⛔ **多步 F2P 的真正切口在生成器而非 runner：现有 prelude 通道已能承载真实 bug，接上后仍不产生端到端真修复**（2026-12-04）

═══ 一、过时结论修正 ═══

`V6-扩receiver方案与覆盖量取证-20261202.md` §4 曾写「多步需让 runner 支持
setup 序列，要动 runner 判据形态（`environment.py` hash 钉死），须专项拍板」——
已被实测证伪。`environment.py:245-255` 早把 `payload["prelude"]` 在被测源码
exec 后 exec 进**同一 ns**；`:897-947` 暴露 `run_in_sandbox(..., prelude=...)`
且仅非空才写 spec 键；`:1097-1110` 的 `verify_source` 从 test 汇总后透传；
`aether/multistep.py:62-94` 有同源结构型 setup 抽取；
`tests/multistep_form_check.py:171-239` 的 F 组已用 `IndexedSet` 的 add 循环
跑真实 runner。⇒ 不需要改 runner、不需要动 hash 钉死链、不需要该项拍板。

═══ 二、改动面 ═══

仅 `aether/llm_f2p.py` 与 `tests/contract_llm_f2p_test.py`：新增
`_parse_multistep`（复用 `extract_setup_prelude`，输出带 `prelude` 的 test dict）、
`_run_tests`（仅 prelude 非空才透传 `prelude=`），prompt 加一句 setup 提示；
单步分支逐字保留。`environment.py` / 判据尺子 / `classify_failure` / surrogate /
CLI / evolve 主链零改。多步**不按 target 匹配**（真实触发点常在 setup 方法内部，
如 `discard → _get_apparent_index`），真伪仍只由双跑裁定。

═══ 三、证据 ═══

真实 boltons `64e6430`（401 行最小源码）+ 同源抽取的
`{"setup_0":"s = IndexedSet(range(10))","setup_1":"s.discard(1)"}`：
带 prelude 缺陷版 `mismatch got=2 expect=4`、修复版 `pass got=4 expect=4`；
撤 prelude 两版 `NameError`；去掉 `discard(1)` 两版同为 `got=5`（非 F2P）。
同一源码经**新生成器路径**（prompt→parse→critic→双跑）端到端：
`n_generated=1 / n_kept_after_critic=1 / n_f2p=1 / errors=[]`；
`parse_tests` 从 `no_literal_assertion` 变为 `ok=true n=1`。

═══ 四、契约与反证 ═══

`contract_llm_f2p_test.py` 由 31 项扩到 **41 项**：红阶段 G1–G4 FAIL、
G6 因 `_parse_multistep` 不存在抛错；绿阶段全绿、0 SKIP。G5 四条拒收
（变量实参 / import setup / 星号参数 / `!=`）、G6 撤多步分支反证、
G7 老单步路径无 `prelude` 键逐字零漂移；`F1` 的第三方 import 闸仍全绿
（相对导入不计入）。验锚 `ok=true repos=3 diffs=[]`。

═══ 五、边界 ═══

⛔ `1/1` 是**有意选择的正样本存在性证明，不是命中率**；47 条多步静态命中
仍是上界，跨仓库多步可达率未测。扩 receiver 单步的 0 与多步的 1 是不同口径，
不可相减或合并。本轮只把多步 F2P 判据从不可达变为可达；判据消费链与绕开
补丁鸿沟未动，**端到端真实修复仍 0**。旧扩 receiver 报告 §4 今后必须连同
workspace 报告 `V6-多步prelude通道取证与生成器切口方案-20261204.md` §3 成对引用。

═══ 六、全量收口 ═══

原参数后台重跑 `python3 -m aether.check --json`（不提 `--timeout`、不并发改仓库），
33m09s：`n_scripts=139 n_runs=141 counts pass=141 fail=0 skip=0 timeout=0
error=0 ok=true exit_code=0`。提交 hash 以 git log 为准，不在文档内自指。
CI run `47348232799`（verify）三档 **check (3.11) / (3.12) / (3.13) 全 success**
（以 jobs API 为准，不取顶层缓存结论）。

---

### 209. ⛔ **r193 四项扩层落地：合法下标判据排除凑数解，`bounds-guard` 候选在真实 bug 上端到端选中真修复等价解 —— 但生产端到端真修复仍 0**（2026-12-06）

═══ 一、归档区间与前置 ═══

§208 对应 r180（多步 prelude 通道）。此后 **r181–r193 共 13 轮只读取证、零产品改动，未逐条入 README**；
逐字结论见 workspace 报告 `V6-*2026120{5,6}.md` 与项目记忆 §3 的逐轮索引，引用登记 `tools/v6_claim_check.py` X10–X22。
本轮 r194 由用户拍板「**完整落地实施 + 四项全做**」触发（判据扩层 / 生成器形态 / 候选池排序 / 无 oracle 新 bug 端到端复用），
是 §208 之后第一次有产品改动的前向章节。前置：r192（X21，零 oracle 参照物判据可行）、
r193（X22，零 oracle 判据可被凑数解骗过、语义坏解可被判据外判据揭穿、行为等价解单列）。
报告：`V6-r193四项扩层与候选闭环实施取证-合法下标判据排除凑数解-20261206.md`（X23）。

`verdict = guard_layer_and_bounds_operator_select_true_fix_when_legal_index_judge_added`

═══ 二、量具自证：先纠正我自己的探针 ═══

首轮复核探针出现三处**量具错误**，纠正前不采信任何读数：

1. `raises_index(seq, i)` 写成 `seq.index(i)`（查值语义）：fixed 抛 `ValueError: -10 is not in IndexedSet`
   是**合法行为**，不是越界契约被破坏；r192 原文是 `seq[i]`（取下标）。
2. 漏掉 r192 setup 的 `x.pop(2)`（造 dead slot）：无 dead slot 时 `-10 + len(x)` 落回 0，越界 bug 不进观察面。
3. 语义对照两段都 `EXEC_ERROR: KeyError '__name__'` 后判「相等」——**假相等**，补 `__name__` 后逐项打印真值。

纠正后逐字对齐 r192 口径：`x=IndexedSet(range(10))` → `x.pop(2)` → `ref=list(x)` →
`raises_index(seq,i)=try: seq[i] / except IndexError: True`。读数 `J2 broken=0/2 fixed=2/2`，
`why=mismatch` 非崩溃假红。⛔ 纠错前「三判据全过 0 个」的读数已作废。

═══ 三、三项产品改动（只追加，老路径逐字零漂移） ═══

- `aether/llm_f2p.py`：新增 `_GUARD_ORIGIN=llm_guard` / `_GUARD_KIND=guard`、
  `_guard_expr`（受控 AST 白名单）与 `parse_guard_asserts`；`generate_f2p` 追加 `guards` / `n_guards`。
  白名单：`Name`（须在 prelude bindings 内或 `list/len/tuple/set/sorted/abs`）、`Constant`、
  显式符号 `UnaryOp`（`x[-1]` 不写成 `x[1]`）、`Subscript`（`step=None` 不拼第三冒号）、
  `List/Tuple/Set`、`Call`（拒 `Starred` / `**kwargs`）；未绑定名/实参、`!=`、`Lambda`、`Import` 一律拒收。
  guard 是**未裁定候选**：`origin=llm_guard` / `kind=guard` / `validated=False`，不进 critic、selector、`n_f2p`；
  `parse_tests` 一字未改。
- `aether/synthesize.py`：`synth_candidates` 末尾只追加 `bounds-guard@{fn}@L{lineno}` 算子，
  对 focus 内 `_get_real_index` / `__getitem__` 且有 `index` 参数的方法，在**方法体首部**
  （负数归一化之前）插入 `if index < 0 or index >= len(self): raise IndexError(...)`；
  已有同类 guard 则跳过，插入后自检目标节点名防坐标漂移。`synthesize_patch` 的 `ok > best[0]` **未改**，
  老候选顺序/desc 不变。
- `tests/contract_llm_f2p_test.py`：新增 H1–H9 契约与反证，A–G 组逐字不动。

═══ 四、为什么不是改 tie-break ═══

r185（64e6430）的根因是同分严格大于让先到者占位；本轮先做判决实验：
改前 `synth_candidates(broken_neg, ['IndexedSet'])` 216 候选，按纠正口径的 J3 有 **2 个满分候选**
（`binop-flip@L123` 与一个 combo），但都是**虚假 dead 数的凑数解**，与真修复逐字等价的候选不在池中 ⇒
此时改 tie-break 无收益，故只扩算子。改后 218 候选，新增
`bounds-guard@_get_real_index@L158` 与 `bounds-guard@__getitem__@L411`：
前者 J3=3/3、EXTRA=4/4；后者只挡 `__getitem__`，J3=2/3、EXTRA=1/4（挡不住 `pop(-10)`）——
正好复现 r193 `b_alt1` 的语义坏，说明算子**不是恒真也不自动等于真修复**。

═══ 五、端到端消融（真实 bug `d0a284f`，单 setup） ═══

判据全部零 oracle，期望来自参照物/异常契约：
**J2**=r192 原两条 `raises_index(x,-10/-15)`；**J3**=J2 + `raises_pop(x,-10)`（r193 公开 API 面）；
**EXTRA**=`raises_real(x,-10)` + 合法下标 `x[i]==ref[i]` 三条。

| 阶梯 | broken | fixed | 说明 |
|---|---|---|---|
| J2 | 0/2 | 2/2 | 与 r192 一致 |
| J3 | 0/3 | 3/3 | dead slot 下真修复 `pop(-10)` 抛、broken 静默 |
| EXTRA | 3/4 | 4/4 | broken 只在 `raises_real` 分叉；合法下标相等 broken 也过 |

J3 全过候选 3 个，`binop-flip@L123` 把 `_dead_index_count` 的
`len(item_list) - len(item_index_map)` 改成 `+`，靠虚假 dead 数触发 compact 绕过错配；
**J3 全过但 EXTRA=0/4** —— r193 预言的「判据被语义坏凑数解骗过」在真实端到端复现。
`synthesize_patch` 只喂 J2 或 J3 都选中先到的 `binop-flip@L123`（`base_ok=0 new_ok=2/3 n_ran=209`）。

补第四条零 oracle 判据后（`J4 = J3 + (name, expr)`），`x[0]==ref[0]` / `x[-1]==ref[-1]` /
`x[-9]==ref[-9]` / `raises_real(x,-10)` **四条各自都使满分候选唯一**为
`bounds-guard@_get_real_index@L158`；以 `x[-1]` 为例：
`base_ok=0 new_ok=4 desc=bounds-guard@_get_real_index@L158 n_ran=209`，
选中补丁在 J2/J3/EXTRA 上 2/2、3/3、4/4 全过。⛔ **选择不是靠改排序规则**：
J4 下真修复候选独占最高分，`ok > best[0]` 原样不动即可；
r185 的 tie-break 结论只对 64e6430 /setup 成立，不外推到本 bug。

═══ 六、契约与反证 ═══

`PYTHONPATH="" python3 tests/contract_llm_f2p_test.py` A–H **全绿**：
H1/H2/H3/H9 覆盖 guard 解析、`Subscript`/负号逐字、老路径零漂移、F2P 不污染（同一文本 1 F2P + 1 guard，
`n_f2p=1 n_guards=1`）；H4 三条拒收反证；H5–H7 toy 端到端 broken 0/2、选中 `bounds-guard`、补丁 2/2；
**H8 撤掉 guard 算子后老算子池无一候选满 2/2 ⇒ 算子有牙、非死代码**。

═══ 七、边界与后续（⛔ 不外推） ═══

只测 `d0a284f` 一个真实 bug、一个 setup（10 元素 + `pop(2)`）、4 条候选第四判据；
不外推 slicing A、其他上游 bug、全量或生产。真实 bug 复核是**只读**跑在
`/tmp/v6-r192-candidates` 两份源码上，未把缺陷源码或 gold 写进产品；
选中的是**候选补丁，不是发布修复**。`bounds-guard` 目前只对两个具名方法生效，
其他形态（slicing / fresh 参照物）未扩；判据扩层只在 `generate_f2p` 产物里落地，
未接 `repair` 默认链，未改 `synthesize_patch` 排序，**生产端到端真修复仍 0**。
后续须拍板：① J4 式合法下标判据做成生成器默认输出；② slicing A 同类复核；
③ guard 候选接进 `repair` 消费链；④ 端到端新 bug 重新立项。

═══ 八、全量与 CI 收口 ═══

首跑 `RC=1`（`pass=140 fail=1`）：唯一红项 `contract_baseline_incident_test.py` C3/C4 是
重建三仓库基线时多出的 3 份 `*_broken_*` 骨架被物证计数（**环境 artifact，非产品红**）。
移到 `/tmp/v6_r194_parked_broken_skeletons/`（不删除、保留物证）后单跑 56/0；
原参数后台重跑 `RC=0`：`n_scripts=139 n_runs=141 pass=141 fail=0 skip=0 timeout=0 error=0 ok=true`
（产物 `/tmp/v6_r194_full_rerun.json`）。提交 `b1c6427`（`4f3e4c3..b1c6427`）已推 `origin/main`；
CI run `47622867809` 的 jobs API 三档 **check (3.11) / (3.12) / (3.13) 全 `success`**
（job id `145997658546` / `145997658269` / `145997658505`，不取顶层缓存结论）。

---

### 210. ⛔ **r194 经验不可外推：slicing 上合法下标判据无 F2P 分叉、真修复候选 0 个 —— 判据再扩也选不中不在池里的解**（2026-12-06）

═══ 一、前置与性质 ═══

用户「继续」授权推进 §209 留下的后续②（slicing A 同类复核）。
报告 `V6-r195-slicing同类复核-合法下标判据无F2P分叉与真修复候选缺席-20261206.md`（X24）。
`verdict = legal_index_judge_has_no_f2p_split_and_truefix_absent_from_candidate_pool`。
本轮**只读取证、零产品改动**；与 §209 成对引用，⛔ 不是 r194 的推广。

═══ 二、量具自证三错（纠正后才采信读数） ═══

1. **同名 desc 多实例取首个代表**：`cmp@L146` 在候选池有 idx 7/8/9 三个不同实例。
   二轮探针以 `setdefault(desc)` 取 idx=7 的 diff（`>384` → `>=384`）冒充端到端选中补丁；
   实际端到端选中实例的 diff 是 `>384` → `<384`。改为按候选下标核对并直接对 `res.patch` 出 diff。
2. **`truefix_like` 检测恒真**：用「源码含 `iter_slice` 文本」判断真修复候选得 186/202 假读数
   （所有候选本来就含该函数）；改为取函数体 L392–L404 与 `fixed_slice.py` 逐字对齐，真值 **0 个**。
3. **误判 prelude 敏感**：换大集合 prelude 后 `cmp@L146` 的 J4 从 4/4 变 0/4，
   曾归因于 prelude 改变行为；实为同名 desc 指到不同实例（idx=7 非满分、idx=8/9 满分），同一实例读数稳定。

═══ 三、复现 r192 判据 ═══

setup 逐字对齐 r192：`x=IndexedSet(range(10))` → `x.pop(2)` → `fresh=IndexedSet(list(x))` → `ref=list(x)`。
源码链核对：`fixed_slice.py` 逐字等于 `broken_neg.py`（commit 链 609cabe → d0a284f），
609cabe 真修复只在 `iter_slice`：apparent 边界不再误走 `_get_real_index`，负数才 `max(len+start,0)` 归一化。

| 判据面 | broken | fixed | 说明 |
|---|---|---|---|
| J4_A（r192 原 4 条 slicing 对照） | 0/4 | 4/4 | 与 r192 一致，`why=mismatch` 非崩溃假红 |
| EXTRA（5 条其他切片边界） | 2/5 | 5/5 | broken 在 `x[:]`、`x[::-1]` 上过，不能当 F2P |
| LEGAL（4 条合法单元素下标） | **4/4** | **4/4** | **无 F2P 分叉** |

⛔ §209 里 `x[-1]==ref[-1]` 是 broken 0/4、fixed 4/4 的真 F2P 判据；
同一表达式在本 bug 上恒真——**判据角色随 bug 改变，不能按名字外推**。

═══ 四、候选池判决：判据有牙，真修复缺席 ═══

`synth_candidates(broken_slice, ['IndexedSet'])`：**202 个候选**。
J4_A 满分 **13 个**（`cmp@L146`/`cmp@L148`/`cmp@L426`/`int-1@L187` 及 combo）——
r193「零 oracle 判据可被凑数解骗过」在第二个真实 bug 上复现，比其 3 个候选更严重。
逐字等于真修复 `iter_slice` 函数体的候选：**0 个**。与 §209 的 B bug 同构：
先扩候选算子才有资格谈排序或判据扩层。
端到端 `synthesize_patch(J4_A)`：`base_ok=0 new_ok=4 desc=cmp@L146 n_ran=193`，
选中补丁 diff 是 `len(ded) > 384` → `< 384`（改 compaction 阈值，**不在 `iter_slice`**）。

═══ 五、J4 式判据的第四种角色：候选侧过滤器 ═══

在 J4_A 上加一条 `LEGAL`（共 5 判据）：

| 第 5 判据 | broken/fixed 分叉 | 满分候选数 | 被剔除者 |
|---|---|---|---|
| `x[0]==ref[0]` | 无（两边 4/4） | 13（不变） | — |
| `x[5]==ref[5]` | 无 | **11** | `int-1@L187`、`combo:int+1@L115#0+int-1@L187#54` |
| `x[-1]==ref[-1]` / `x[-3]==ref[-3]` | 无 | 11 | 同上 |

`int-1@L187` 把 `_get_real_index` 的 `stop = start + 1` 改成 `start + 0`，
J4_A 4/4 但合法单元素下标 1/4（`pos5`/`neg1`/`neg3` 全红），是**真语义坏解**；
`pos0` 抓不到它（index 0 上 `+1`/`+0` 无差别）——同族判据也要看具体下标。
⛔ 这类判据在 broken/fixed 上恒真，**不能计入 F2P**，只在候选筛选时有区分度，
是 §209 未区分出的第四种角色。

═══ 六、端到端扩面：判据再多也选不中池外的解 ═══

大集合观察面 `xb=IndexedSet(range(400)); xb.pop(2); freshb=IndexedSet(list(xb))`，
两条零 oracle 判据 `list(xb[s])==list(freshb[s])`（s=`1:4`、`-3:`）：
broken 0/2、fixed 2/2，判据本身有牙；`cmp@L146` 的满分实例在此面仍 2/2（骗过）。
端到端 `J4_A+BIG`：`base_ok=0 new_ok=6 desc=cmp@L146 n_ran=193`，仍选中同一非真修复候选。
`small+LEGAL`：`base_ok=1 new_ok=5 desc=cmp@L146 n_ran=193`（base 由 0 变 1 是恒真判据入账的直接后果）。
四种 setup/判据组合下，选中补丁 `truefix_body` 全 `False`。
根因不是判据不够多，而是**候选池里没有真修复级候选**（§四）。

═══ 七、边界与后续 ═══

⛔ 只测 `609cabe` 一个 bug、一个主 setup（+ 一个大集合扩面）、一个候选池口径；
不外推其他上游 bug、其他 setup、§209 的 `d0a284f` 结论、全量或生产。
全程只读跑在 `/tmp/v6-r192-candidates` 两份源码上，零产品改动；
选中的候选补丁不是发布修复，未接 `repair` 默认链，**生产端到端真修复仍 0**。
对 §209 后续项的影响：
① J4 式合法下标判据默认输出 **证据不足、不拍板**（第二个 bug 上无 F2P 分叉）；
② slicing 同类复核 **已完成，结论为否定外推**；
③ guard 候选接 `repair` 链 **不动**（池里没真修复，接线只送凑数解）；
④ 端到端新 bug 重新立项 **须先补 slicing 类算子**（负边界归一化改写），否则重复本轮 0/202。

═══ 八、全量与 CI 收口 ═══

本轮零产品改动，全量前 `realrepo_baseline.py verify --json` 后台重跑 `ok=true`
（三仓库 census 40/39/40；骨架仅 11-10 历史 3 份，与 r194 通过时一致）。
原参数后台 `python3 -m aether.check --json` 27m35s：
`n_scripts=139 n_runs=141 pass=141 fail=0 skip=0 timeout=0 error=0 ok=true`，`nonpass=[]`，
**首跑即绿、无环境 artifact**（产物 `/tmp/v6_r195_full.json`）。
README 提交 `f607a15`（`dfb9833..f607a15`）已推 `origin/main`；CI run `47643212495`
的 jobs API 三档 **check (3.11) / (3.12) / (3.13) 全 `success`**
（job id `146062105103` / `146062104904` / `146062105078`，不取顶层缓存结论）。
逐字读数见报告 §9 与 X24；全量与 CI 只证明零产品改动未引入回归，
不推翻本轮否定外推结论，也不改变生产端到端真修复仍 0。

### 211. ⛔ **真修复候选前置即被选中、追加末尾即选不中 —— slicing 瓶颈从判据区分度细化为进池与同分顺序**（2026-12-07）

═══ 一、归档区间与前置 ═══

承接 §210（r195）留下的后续④前置取证。r195 已证两件事：合法下标判据在
slicing 上无 F2P 分叉（只能当候选侧过滤器），真修复级候选逐字 0 个。
本节归档 r196：**候选侧 oracle 可达性上界实验**——不新增算子、不改排序，
只在探针进程内 monkey-patch 候选序列，问一个问题：假如真修复体进了池，
现有零 oracle 判据能否把它从凑数解里选出来？
逐字正文见 workspace 报告 `V6-r196-slicing真修复候选可达性上界-同分先到决定选中-20261207.md`
与 X25；本节只留结论与读数。

═══ 二、实验设计与 oracle 分寸 ═══

- 注入候选 = `fixed_slice.py`（609cabe 修复后）全文，描述
  `oracle_truefix@iter_slice`，mode=`injected`；已核注入体与上游源码逐字相等。
- 仅探针内替换 `aether.synthesize.synth_candidates`：
  `front` = `[注入] + 原候选`，`back` = `原候选 + [注入]`。
  产品文件零改动；候选池 202 → 203，`n_ran=194`。
- ⛔ **候选侧用了答案**：真修复体来自上游 fix commit，只用于测「进池后能否被选中」
  的上界，不是产品能力。判据侧仍是零 oracle：独立参照物 `fresh=IndexedSet(list(x))`
  与合法性契约，没有任何断言读 fixed 的输出。
  上界可达 ≠ 系统能自动修 slicing bug；上界不可达才能证伪「补算子足够」。

═══ 三、sanity：判据侧与 r195 一致 ═══

| 判据面 | broken | fixed |
|---|---|---|
| J4_A（r192 原 4 条 slicing 对照） | 0/4 | 4/4 |
| LEGAL（`x[5]==ref[5]` 单条） | 1/1 | 1/1 |
| BIG（大集合两条） | 0/2 | 2/2 |

注入候选在三面均满分、与 fixed 逐字一致，确认判据侧没有被注入污染。

═══ 四、front / back 决定性读数 ═══

| 判据组 | 注入位置 | base / new | 选中 desc | 是否真修复 |
|---|---|---|---|---|
| J4_A | front | 0 / 4 | `oracle_truefix@iter_slice` | **是** |
| J4_A | back | 0 / 4 | `cmp@L146` | 否 |
| J4_A+LEGAL | front | 1 / 5 | `oracle_truefix@iter_slice` | **是** |
| J4_A+LEGAL | back | 1 / 5 | `cmp@L146` | 否 |
| J4_A+BIG | front | 0 / 6 | `oracle_truefix@iter_slice` | **是** |
| J4_A+BIG | back | 0 / 6 | `cmp@L146` | 否 |

back 组选中补丁在三面分别 4/4、1/1、2/2——**判据全过却不是真修复**，
正是 r193/r195 的凑数解。机制在 `synthesize_patch:763` 的 `ok > best[0]`
严格大于：同分满分时先到者占位，与候选内容无关。

═══ 五、与既有结论的关系 ═══

- **r185（64e6430）**：同分严格大于让 L63 占位、四种 tie-break 全失败。
  本轮在同一机制上补了新证据：触发面从「老算子占位」变为「注入位置决定胜负」。
- **r194（d0a284f）**：判据扩层让真修复候选独占最高分，追加式算子也够用。
  ⛔ 本 bug 不行：J4_A+LEGAL / J4_A+BIG 都没拉开真修复与 `cmp@L146` 的分差。
- **r195**：真修复候选 0、合法下标判据无 F2P 分叉。本节补「若进池会怎样」，
  两轮成对引用才完整。

═══ 六、后续项（须拍板，本节不实施） ═══

④ 端到端新 bug 立项**不能只补一个追加式 slicing 算子**——那会精确复现 back 组。
可行方向须择一：
(a) slicing 算子前置产出，使真修复形态先于老候选入池（front 组直接验证可达）；
(b) 重设 `synthesize_patch` 同分排序信号（r185 四种 tie-break 曾全失败，须重新设计而非照搬）；
(c) 找一条能区分真修复与 `cmp@L146` 的零 oracle 判据（r195 LEGAL/BIG 均未能做到）。
① J4 式判据默认输出仍不拍板（无 F2P 分叉未改变）；
③ 接 `repair` 链仍不动（back 组是同分先到把凑数解送进生产链的直接证据）。

═══ 七、分寸 ═══

- 只测 `609cabe` 一个 bug、一个主 setup（+ 大集合扩面）、一个注入位置对照；
  不外推其他 bug、其他算子形态、其他候选顺序、全量或生产。
- 选中的真修复体是上游已知修复的逐字副本，**不是系统自动生成的发布修复**；
  未接 `repair` 默认链，**生产端到端真修复仍 0**。

═══ 八、全量与 CI 收口 ═══

本节归档为纯文档改动，全量/CI 读数已回填在报告 §8 与 X25：
全量前 `realrepo_baseline.py verify --json` 后台 `ok=true`
（三仓库 census 40/39/40；骨架仅 11-10 历史 3 份，无需 park）。
原参数后台 `python3 -m aether.check --json` **25m27s 首跑即绿**：
`n_scripts=139 n_runs=141 pass=141 fail=0 skip=0 timeout=0 error=0 ok=true`、`nonpass=[]`
（产物 `/tmp/v6_r196_full.json`）。
README 提交 `ca807fb`（`5e21755..ca807fb`）已推 `origin/main`；CI run `47763197859`
的 jobs API 三档 **check (3.11) / (3.12) / (3.13) 全 `success`**
（job id `146442274493` / `146442274349` / `146442274175`，不取顶层缓存结论）。
全量与 CI 只证明零产品改动未引入回归，不推翻本节结论，
也不改变生产端到端真修复仍 0。

### 212. ✅ **通用 slicing 算子前置产出即端到端选中真修复级候选 —— 不改排序、老 bug 不回归**（2026-12-07）

═══ 一、归档区间与前置 ═══

承接 §211（r196）的后续④与 r197 取证。r197 已证三件事：通用 AST 算子
（只读 broken、不读 fixed）能产出判据满分且语义与 fixed 逐点一致的候选；
front 入池即被选中、back 追加仍被 `cmp@L146` 抢占；方向 (c) 判据扩层
无法区分凑数解。本节归档 r198：**把该算子前置落地到产品代码**。
逐字正文见 workspace 报告
`V6-r198-slicing前置算子产品落地-端到端选中真修复级候选-20261207.md`
与 X27；本节只留结论与读数。

═══ 二、产品改动（两文件，不改判据/排序） ═══

- `aether/synthesize.py:synth_candidates()` 在 `return out` 前新增通用 AST 算子：
  `iter_slice` 内恰好两处 `if X is not None: X = self._get_real_index(X)`
  ⇒ `if X is not None and X < 0: X = max(len(self) + X, 0)`；
  以 `out[0:0] = slice_cands` **前置**插入（与 §209 的 bounds-guard 追加末尾相反）。
- 三处防误伤：函数名限定 `iter_slice`、命中数恰好 2、`_find_node` 坐标重定位 +
  `name` 自检（对已归一化源码产出 0 候选）。
- ⛔ **未改**判据口径/阈值、`synthesize_patch:763` 的 `ok > best[0]` 排序、
  r193 bounds-guard 算子、老候选相对顺序与描述、F2P 主链。
- `tests/contract_llm_f2p_test.py` 新增 I1–I6，用自包含 `Bag` toy 复现
  dead-slot apparent/real 索引错位（不依赖 /tmp 真实源码）。

═══ 三、真实 bug 609cabe 端到端读数 ═══

| 判据组 | base / new | 选中 desc | n_cands | n_ran | 判据外 SEM |
|---|---|---|---|---|---|
| J4_A | 0 / 4 | `slice-normalize@iter_slice@L392` | 203 | 194 | 4/5 |
| J4_A+LEGAL | 1 / 5 | `slice-normalize@iter_slice@L392` | 203 | 194 | 4/5 |
| J4_A+BIG | 0 / 6 | `slice-normalize@iter_slice@L392` | 203 | 194 | 4/5 |

三组判据**全部选中前置算子候选**；选中补丁 SEM 4/5 与 fixed 逐点一致
（broken 1/5），是语义等价真修复级解而非凑数解。算子对 broken/fixed/
negative-index 源码分别产出 1 / 0 / 0 候选（非恒产、不误伤）。

═══ 四、老 bug d0a284f 不回归 ═══

按 r194 原文口径（三条 `raises_*` helper + 第四判据 `x[-1] == ref[-1]`）：

```text
base=0 new=4 desc=bounds-guard@_get_real_index@L158 n_cands=218 n_ran=209 focus=('IndexedSet',)
```

与 r194 实施时逐字一致；前置算子未改变老 bug 的候选数与选中项。

═══ 五、契约与量具自证 ═══

- 契约 A–I 全绿：I1 产出、I2 首位置（前置非追加）、I3 fixed 反证 0、
  I4 broken 0/2 + 算子 2/2、I5 端到端选中、I6 撤算子反证。
- 量具自证两处：验证探针漏放 `raises_*` helper ⇒ 假回归 `base=1 new=0`
  （按 r194 原文补齐后消除）；I6 初版误要求「撤算子后无满分候选」，
  toy 上 5+ 个凑数解满分（r193/r195 的现象复现），改为与 r196/r197 同款的
  「撤算子后端到端选不中归一化候选」后通过。满分凑数解读数不掩盖。

═══ 六、边界与分寸 ═══

- ⛔ 单 bug（609cabe）/ 单一主 setup + 1 扩面（J4_A+LEGAL/BIG）；不外推其他 bug、
  其他 setup、全量结论之外的生产行为。
- ⛔ 规则由取证者依据 bug 语义设计，**不是系统从 issue 自动生成的修复**；
  候选补丁非发布修复、**未接 `repair` 默认链**；契约 toy 是对真实机制的最小复现。
- ⛔ **生产端到端真修复仍 0**；全量与 CI 只证明改动未引入回归。

═══ 七、后续 ═══

- ①「默认输出」仍不拍板（r195 否定外推、r197 方向 (c) 反证）；
  ③ 接 repair 链仍不动（须另行拍板，且本轮候选只在 slicing 单 bug 上验证）。
- 本节是 r181 以来第一次把只读取证结论真正落到产品候选算子，但仍是**单 bug
  证据**，不是通用自动修复能力。

═══ 八、全量与 CI 收口 ═══

全量前 `realrepo_baseline.py verify --json` 后台 `ok=true`（三仓库 census 40/39/40，
head `4e5faa3`/`67fcf64`/`97f8d17`；骨架仅 11-10 历史 3 份，无需 park）。
原参数 `python3 -m aether.check --json` 后台 **27m03s 首跑即绿**：
`139 scripts / 141 runs / pass=141 fail=0 skip=0 timeout=0 error=0 ok=true`、
`nonpass=[]`（产物 `/tmp/v6_r198_full.json`）。
产品改动提交 `e20d193`（`0ac865a..e20d193`）已推 `origin/main`；CI run `47778164901`
的 jobs API 三档 **check (3.11) / (3.12) / (3.13) 全 `success`**
（job id `146490349784` / `146490350078` / `146490350248`，不取顶层缓存结论）。
全量与 CI 只证明产品改动未引入回归，不把单 bug 成功外推为通用修复能力，
也不改变生产端到端真修复仍 0。

### 213. ⛔ **r198 前置 slicing 算子外推复核：同名 iter_slice 的第二 bug 上射程为零 —— 进池瓶颈非排序**（2026-12-07）

═══ 一、归档区间与前置 ═══

承接 §212（r198）的边界声明「单 bug、不外推」。本节归档 r199：**纯只读取证、
零产品改动**（HEAD `aed4411` 未动），检验 r198 前置算子能否外推到第二个
同类真实 bug。逐字正文见 workspace 报告
`V6-r199-slicing前置算子外推复核-同名iter_slice第二bug射程为零-20261207.md`
与 X28；本节只留结论与读数。

═══ 二、第二 bug 与判据自证 ═══

- 上游 boltons `448b1db`（"Normalize BarrelList slice bounds and reverse steps"）：
  `BarrelList.iter_slice` 的 forward/reverse 边界未归一化，与 609cabe
  **同函数名、同 bug 类**，但 broken 源码无 `self._get_real_index(X)` 守卫。
- 判据取上游回归 `list(value[key]) == reference[key]` 形态，fresh 参照物
  `list(range(8))`，**判据侧零 oracle**。F2P 五条 reverse-step
  broken **0/5** / fixed **5/5**；CONTROL 五条双 5/5；SEM broken 0/5 / fixed 5/5。
  ⇒ 有牙，排除判据没牙导致的假阴性。

═══ 三、算子射程与端到端 ═══

| 面 | 读数 |
|---|---|
| `slice-normalize@` 候选数 | broken **0** / fixed **0** |
| F2P5 端到端 | `base=0 new=0 desc=（空） n_cands=213 n_ran=211 focus=('BarrelList',)` |
| F2P5+CTRL5 | `base=5 new=0`（同 n_cands/n_ran） |

r198 算子的「通用」实际射程是**特定 AST 模式**：函数名 `iter_slice` 不够，
必须恰好两处 `if X is not None: X = self._get_real_index(X)`。前置只解决
同分先到抢占（r196/r197），**不解决池里没有真修复级候选**。

═══ 四、两个正对照（排除假阴性） ═══

- **候选侧 oracle 注入**：把 `fixed_barrel.py` 全文前置插入候选池
  （判据侧仍零 oracle），得
  `base=0 new=5 desc=oracle_truefix@iter_slice n_cands=214 n_ran=212`
  ⇒ 链路完全能选中真修复，`new=0` 不是判据/排序/量具坏。
- **同源对拍 r198**：同一环境跑 J4_A 逐字复现
  `base=0 new=4 desc=slice-normalize@iter_slice@L392 n_cands=203 n_ran=194 operator_selected=True`
  ⇒ 量具未退化。

═══ 五、结论与边界 ═══

- ⇒ `new=0` 唯一原因是**候选池缺席（进池瓶颈）**，与 r195 同构；
  r198 端到端成功不外推到第二个 slicing bug，即使同函数名同类 bug。
- ⛔ §212「通用 slicing 算子」措辞应收窄为「特定 AST 模式算子」；
  本轮**不回改产品**、不翻案 r198 读数。① 默认输出仍不拍板、
  ③ 接 repair 链仍不动。
- ⛔ 只测一个 bug / 一个主 setup / 一个候选池口径；不外推其他 bug、
  其他 setup、全量之外的生产行为；规则非系统自动生成、候选补丁非发布修复、
  **生产端到端真修复仍 0**。

═══ 六、全量与 CI 收口 ═══

全量前 `realrepo_baseline.py verify --json` `ok=true`（三仓库 census 40/39/40，
head `4e5faa3`/`67fcf64`/`97f8d17`，diffs 空）。原参数
`python3 -m aether.check --json` 后台 **36m23s**、EXIT=0 首跑即绿：
`139 scripts / 141 runs / pass=141 fail=0 skip=0 timeout=0 error=0 ok=true`
（产物 `/tmp/v6_r199_full.json`）。README §213 提交 `b87c405` 已推 `origin/main`；
CI run `47795252330` 的 jobs API 三档 **check (3.11) / (3.12) / (3.13) 全 `success`**
（job id `146547279029` / `146547279167` / `146547278713`）。
⛔ 纯文档改动 + 零产品改动，全量与 CI 只证明未引入回归，
不推翻外推复核结论、不改变生产端到端真修复仍 0。

### 214. ✅ **通用 slice-indices 前置算子让第二 bug 真修复候选进池 —— 三 bug 互不抢占**（2026-12-07）

═══ 一、归档区间与前置 ═══

承接 §213（r199）「下一步只能扩候选生成算子」与用户「继续」。本节归档 r200：
**有产品改动**，仅 `aether/synthesize.py`（新前置算子）与
`tests/contract_llm_f2p_test.py`（契约 J 组，115 行）；写本节前 HEAD `9d1c664`。
逐字正文见 workspace 报告
`V6-r200-通用slice-indices算子产品落地-第二bug进池端到端选中-20261207.md`
与 X29；本节只留结论与读数。

═══ 二、新算子与互斥 ═══

- 识别**另一类**手写切片边界归一化（只读 broken AST）：
  `iter_slice` + `(step is not None and step < 0)` + `(X += len(self))` +
  `reversed` 翻转 ⇒ 用 Python 标准库 `slice(...).indices(length)` 归一化。
  ⛔ 语义来自标准库、不是抄 fixed；规则由取证者设计，非系统自动生成。
- 与 r198 `slice-normalize` **严格互斥**：

| 源码 | slice-indices | slice-normalize |
|---|---|---|
| barrel-broken (`448b1db^`) | 1 | 0 |
| barrel-fixed (`448b1db`) | 0（反证） | 0 |
| slice-broken (`609cabe`) | 0 | 1 |

═══ 三、三 bug 端到端（产品代码，零 oracle） ═══

| bug | base / new | 选中 desc | n_cands | n_ran |
|---|---|---|---|---|
| 448b1db BarrelList（F2P5） | 0 / **5** | `slice-indices@iter_slice@L170` | 214 | 212 |
| 609cabe IndexedSet（J4_A） | 0 / 4 | `slice-normalize@iter_slice@L392` | 203 | 194 |
| d0a284f negative-index（NEG_J） | 0 / 4 | `bounds-guard@_get_real_index@L158` | 218 | 209 |

后两组与 §212 逐字一致；`448b1db` 选中补丁 `iter_slice` 函数体与上游 fixed
逐字一致、SEM 5/5 与 fixed 逐点一致（broken 0/5）。判据/阈值/排序/bounds-guard/
老候选顺序**全部未改**。

═══ 四、契约 J 组与量具自证 ═══

J1–J6 全绿（产出/互斥/fixed 反证/broken0-3+算子3-3/端到端选中/撤算子反证），
H/I/J 全绿。量具自证三处：toy 用 `list(...)[...]` 与产品 `islice` 形态不对齐
致 J4/J5 假失败（按 r74 先证被测过，改玩具与真实 BarrelList 同构后消除）；
判据 `b[:-2:-2]` 在 toy broken 上恰好通过，换成 `b[::-2]`；
`render_patch` 去注释空行致全文 ≠ fixed，按函数体逐字对齐。

═══ 五、边界 ═══

⛔ 仍是单 bug（448b1db）+ 两个老 bug 不回归验证，不外推其他 bug/setup/生产；
规则非系统自动生成、候选补丁非发布修复、未接 `repair` 默认链；
①默认输出 / ③接 repair 链仍须另行拍板；**生产端到端真修复仍 0**。
全量与 CI 只证明未引入回归。

═══ 六、全量与 CI 收口 ═══

产品提交 `f0f195a`、README §214 提交 `0f71de8` 均已推 `origin/main`。
全量前 verify `ok=true`（census 40/39/40、head `4e5faa3`/`67fcf64`/`97f8d17`、
diffs 空）；原参数 `python3 -m aether.check --json` 后台 **35m00s**、EXIT=0
首跑即绿 `139 scripts / 141 runs / pass=141 fail=0 skip=0 timeout=0 error=0 ok=true`
（产物 `/tmp/v6_r200_full.json`；权威判据是顶层 `counts`+`ok`，不用自算 nonpass）。
产品 CI run `47806048005`、README CI run `47806149128` 的 jobs API 三档
**check (3.11)/(3.12)/(3.13) 全 `success`**（job `146584121939`/`146584121458`/
`146584121854` 与 `146584479419`/`146584479514`/`146584478815`）。
⛔ 全量与 CI 只证明产品改动未引入回归，不把单 bug 进池成功外推为通用修复能力，
也不改变生产端到端真修复仍 0。回填读数不再改 README，避免无限回填循环。

### 215. r201 三前置算子合射程复核 —— 第三类负索引 bug 射程为零（2026-12-07）

承接 r198/r200「通用 slicing 算子」的射程问题，做对称复核（纯只读取证、零产品改动）：

═══ 一、范围 ═══
- 第三类 bug 选 boltons `5eb6cc0`（`mathutils.Bits.__getitem__` 负索引修复），
  修复形态 `k += self.len` + 下界检查，与三个已覆盖 bug 的 AST 落点均不同：
  - 609cabe `IndexedSet.iter_slice`（`_get_real_index` 守卫）→ `slice-normalize`
  - d0a284f `IndexedSet._get_real_index`（负索引归一化+下界）→ `bounds-guard`
  - 448b1db `BarrelList.iter_slice`（`step<0` 翻转 + `X += len(self)`）→ `slice-indices`
  - 5eb6cc0 `Bits.__getitem__`（`k += self.len` + 下界）→ **待测**
- 修复提交信息明说「the way IndexedSet._get_real_index does (d0a284f)」——语义同源、
  AST 落点完全不同，是检验「特定 AST 模式 vs 通用能力」的干净对照。
- ⛔ 未改产品代码/判据/阈值/排序；不碰默认输出与接 repair 链两项待拍板。

═══ 二、判据与端到端 ═══
- 零 oracle 判据 7 条（fresh 参照语义）：4 条 F2P（`b[-1]`/`b[-4]`/`raises_index(b,-5/-10)`）、
  3 条 control。筛选自证 BROKEN 3/7（F2P 全 FAIL）、FIXED 7/7，import_error 空。
- 产品端到端：`base/new = 3 0`、desc 空、`n_cands = 120 n_ran = 96`、patch 无 `k += self.len`；
  候选池三个前置算子产出全 0，只剩老算子 cmp/int±1/binop-flip/combo。

═══ 三、正对照（r74：判无收益先证被测过） ═══
- 候选侧 oracle 注入：`base=3 new=7 desc=oracle_truefix@__getitem__ n_cands=121 n_ran=97`
  ⇒ 端到端链路能选中真修复，判据/排序没坏。
- 同源对拍 r200：`base=0 new=5 desc=slice-indices@iter_slice@L170 n_cands=214 n_ran=212`
  逐字复现 ⇒ 量具没退化。
- ⇒ `new=0` 唯一根因是候选池缺席（进池瓶颈），与 r199 同类结论。

═══ 四、结论与边界 ═══
- 三个前置算子合起来在第三类负索引 bug 上射程为零；r198/r200 的「通用」应理解为
  **针对特定 AST 模式的前置算子**，不是通用 slicing/索引修复能力。
- `bounds-guard` 虽与 5eb6cc0 语义同源，但限定 `_get_real_index` 方法名，此 bug 上同样 0
  ⇒ 语义同源 ≠ AST 射程覆盖。
- ⛔ 纯只读取证、零产品改动；不回改产品、不翻案 r198/r199/r200；
  单 bug/单 setup、不外推其他 bug/setup/生产；规则非系统自动生成、候选补丁非发布修复
  未接 repair 默认链；默认输出与接 repair 链须另行拍板；**生产端到端真修复仍 0**。
- 报告：`V6-r201-三前置算子合射程复核-第三类负索引bug射程为零-20261207.md`；X30 登记全表 OK。

═══ 六、全量与 CI 收口 ═══

- 原参数全量 35m26s EXIT=0 首跑即绿：`139 scripts/141 runs`、
  `counts={pass:141, fail:0, skip:0, timeout:0, error:0}`、`ok=true`（`/tmp/v6_r201_full.json`；
  ⛔ 权威判据顶层 counts+ok，不用 runs[].ok 自算）。verify `ok=true` census 40/40、39/40、40/40。
- README §215 提交 `1a1aa77` CI run `47816514433` jobs API 三档全 `success`
  （`146619951993`/`146619952512`/`146619952450`）。
- ⛔ 全量与 CI 只证明零产品改动无回归、不推翻射程结论；回填后不再改 README 避免无限循环。

### 216. r202 第三类负索引归一化算子产品落地 —— 第三 bug 进池端到端选中（2026-12-07）

承接 r201 §4「扩候选生成算子覆盖第三类负索引形态」与用户「继续」（同 r200 先例）：

═══ 一、新算子 index-normalize（与三算子严格互斥） ═══
- 识别 `__getitem__` 内父 If（如 `if type(k) is int:`）+ 内层
  `if k >= <len-expr>: raise IndexError(k)`（有上界、无 `var +=` 归一化）。
- 改写为 `if k < 0: k += <len-expr>` + `if k < 0 or k >= <len-expr>: raise`
  （标准 Python 负索引语义，非抄 fixed）；只读 broken AST；参数名任意。
- 互斥逐字依据：bounds-guard 认参数名 `index`+`Lt/LtE`+`len()` guard；
  slice-normalize/slice-indices 只认 `iter_slice`；本算子只认 `__getitem__` 上界 `Gt/GtE`。
- 候选产出实测：bits-broken 1 / bits-fixed 0 / neg 0 / slice 0 / barrel 0（严格互斥 + fixed 反证）。
- ⛔ 有产品改动两文件：`aether/synthesize.py`（+101 行）、`tests/contract_llm_f2p_test.py`（+93 行 K1–K6）；
  未改判据/阈值/排序/三老算子/老候选顺序。规则由取证者设计、非系统自动生成。

═══ 二、真实 bug 端到端（产品代码，四个零 oracle） ═══
- 5eb6cc0 Bits：`base=3 new=7 desc=index-normalize@__getitem__@L169 n_cands=121 n_ran=97`，
  SEM 7/7 = fixed 7/7（broken 3/7）。
- d0a284f `base=0 new=4 desc=bounds-guard@_get_real_index@L158 n_cands=218 n_ran=209`；
  609cabe `base=0 new=4 desc=slice-normalize@iter_slice@L392 n_cands=203 n_ran=194`；
  448b1db `base=0 new=5 desc=slice-indices@iter_slice@L170 n_cands=214 n_ran=212`。
- 后三组与 r198/r200 逐字一致、三算子互不抢占、老 bug 不回归。

═══ 三、契约 K 组与量具自证 ═══
- K1 产出 / K2 三算子互斥 / K3 fixed 反证 / K4 broken 3/7+算子 7/7 / K5 端到端选中 / K6 撤算子反证，全绿。
- 量具坑：toy 初版把 `if k >= self.len` 放函数体顶层，与上界父 If 定位不对齐致算子产出 0
  （r74「先证被测过」）；补外层 `if type(k) is int:` 与真实 Bits 同构后消除。

═══ 四、结论与边界 ═══
- ⛔ 单 bug（5eb6cc0）+ 三老 bug 不回归，不外推其他 bug/setup/全量之外的生产；
  「通用」仍指特定 AST 模式前置算子、非通用负索引修复能力；规则非系统自动生成、
  候选补丁非发布修复未接 repair 默认链；默认输出与接 repair 链须另行拍板；
  **生产端到端真修复仍 0**。
- 报告：`V6-r202-第三类负索引归一化算子产品落地-第三bug进池端到端选中-20261207.md`；X31 登记全表 OK。

═══ 六、全量与 CI 收口 ═══

- 原参数全量 38m33s EXIT=0 首跑即绿：`139 scripts/141 runs`、
  `counts={pass:141, fail:0, skip:0, timeout:0, error:0}`、`ok=true`（`/tmp/v6_r202_full.json`；
  ⛔ 权威判据顶层 counts+ok，不用 runs[].ok 自算）。verify `ok=true` census 40/40、39/40、40/40。
- CI：产品 run `47825871125`（`a8dad03`）、README run `47826020206`（`e173549`）三档全 `success`
  （产品 job `146651949292`/`146651949370`/`146651948807`；
  README job `146652436220`/`146652436726`/`146652437114`；期间 403 限流重试取全）。
- ⛔ 全量与 CI 只证明产品改动无回归、不把单 bug 进池外推为通用能力；回填后不再改 README 避免无限循环。

### 217. r203 四算子真实 bug 射程上界普查 —— 11 个未见 bug 真实覆盖为零（2026-12-08）

承接 r202 §4「规则由取证者设计、非系统自动生成」的疑问。上一轮指出「再加算子边际收益递减」，
本轮不机械加第五个算子，而是回答决策级问题：**四个算子到底覆盖多少真实 bug 形态？**

═══ 一、口径（射程必要条件 / 保守上界） ═══
- 扫描 boltons/more-itertools/attrs 三仓库 ~1200 提交，筛 slicing/索引/边界类修复；
  对 broken 源码跑产品 `synth_candidates` 统计四前置算子候选产出。
- ⛔ 口径是「候选产出 > 0」= 端到端可修的**必要条件**：连候选都不产出必然修不了；
  产出≠真修复级。故统计数字是射程**上界**。

═══ 二、结果 ═══
- 已覆盖对照 4 bug：各产出 1（与 r198–r202 逐字一致）。
- 未见候选 11 bug：**9 个产出全 0 + 2 个误伤 ⇒ 真实覆盖 0**。
  - 9 个全 0：a51da82(numeric_range 负步)、81088a5(clamp)、f89d7a3(ichunked n<0)、
    958990e(sliced n<0)、f1034b0(JSONLIterator seek)、0e6acdf(chunked n<0)、
    d64a7d6(tail n<0)、0a3084e(daterange step)、43decdd(iter_index 负起止)。
  - 2 个误伤：4457dec（真实修复=新增 `_get_apparent_index`+改 `index()` 调用）、
    a180020（`update` flatten 输入）——算子产物改的是无关方法，修不了目标 bug。

═══ 三、代表对照 a51da82（语义同源但 AST 不同） ═══
- 用 `slice.indices()` 修，与 r200 `slice-indices` 语义同源，但 AST 是 `numeric_range.__getitem__`
  手写 if/elif 边界判断（非 `iter_slice`）。
- 量具坑：全文 more.py 有 relative import 致 sandbox base=-1；按 r200 提取同构最小 toy 后重做。
- 判据零 oracle：BROKEN 3/6、FIXED 5/6（rev_all/rev_step2 干净 F2P；rev_mid toy 期望值算错双 FAIL 已留痕）。
- 四算子产出 []；端到端 `base=3 new=0 n_cands=76 n_ran=76`；
  oracle 注入 `base=3 new=5 desc=oracle_truefix@__getitem__` ⇒ 进池瓶颈（与 r199/r201 同类）。

═══ 四、结论与边界 ═══
- 四算子为四个特定 AST 形态手工设计；11 个未见真实 bug 真实覆盖 0，语义同源的 a51da82
  也因 AST 落点不同射程为零。**继续加算子是打地鼠**：每新形态需人工设计专用算子+全量+双 CI，
  而真实形态空间开放（guard/新增方法/flatten/不同 `__getitem__`…）。印证「通用」只是特定 AST 模式、
  规则非系统自动生成。
- ⛔ 纯只读取证、零产品改动；单仓库快照+手工筛选非系统抽样，上界≠精确覆盖率；
  不外推其他 bug/setup/生产；不回改产品、不翻案 r198–r202；
  默认输出与接 repair 链须另行拍板；**生产端到端真修复仍 0**。
- 报告：`V6-r203-四算子真实bug射程上界普查-11个未见bug真实覆盖为零-20261208.md`；X32 全表 OK。

═══ 六、全量与 CI 收口 ═══

- 原参数全量 35m52s EXIT=0 首跑即绿：`139 scripts/141 runs`、
  `counts={pass:141, fail:0, skip:0, timeout:0, error:0}`、`ok=true`（`/tmp/v6_r203_full.json`；
  ⛔ 权威判据顶层 counts+ok，不用 runs[].ok 自算）。verify `ok=true` census 40/40、39/40、40/40。
- README §217 提交 `12348c7` CI run `48062144829` jobs API 三档全 `success`
  （`147462693000`/`147462692390`/`147462693166`）。
- ⛔ 全量与 CI 只证明零产品改动无回归、不推翻上界结论；回填后不再改 README 避免无限循环。

---

### 218. r204：修复结构同质语义异质取证 —— AST 模板归纳无判别力（2026-12-09）

承接 r203 §4「继续加算子是打地鼠 / 规则非系统自动生成」，用户「继续」授权自主推进方向①
（从 broken/fixed 自动生成改写规则攻根因）；方向②投产（默认输出 / 接 repair 链）涉及生产、
真修复仍 0，不自主开工。**纯只读取证、零产品改动**：不写归纳器、不改产品/判据/排序。

`verdict=repair_ast_shape_homogeneous_but_semantics_heterogeneous_cond_carries_no_discriminative_power_ast_template_induction_infeasible`

- 方法：对 r203 的 15 个真实 bug 取 broken/fixed 源码做 AST 级 diff（不执行源码），三脚本
  `/tmp/v6_r204_{diffshape,ifdetail,cross}.py`。规避 rule 122：不写归纳器再声称能归纳（必然构造成功），
  而是先测「归纳依赖的 AST 结构层有没有判别力」。区分观察(AST 签名)/推断(归类)、静态不声称运行。
- 观察一（结构同质）：15 中 10 个是「函数体内插入 If」；covered 3/4 LOCAL、unseen 7/11 LOCAL。
- 观察二（语义异质，决定性）：cond×body 交叉表（`cross.out`）——`BOOL_OP` 形态对应 4 类 body 动作
  （归一化 MAX / raise IndexError / raise ValueError / return），`VARLt0` 对应 3 类（+= / ValueError / return）
  ⇒ 同一 cond 形态映射多动作、**cond 无判别力**。反例：同名 `iter_slice` 的 `start<0`→归一化、
  `step<0`→翻转（语义不同）；异函数同参 `n` 全→`raise ValueError`（语义相同）⇒ 判别信息在参数语义角色层。
- 四算子能覆盖 4 bug 靠的是取证者逐 bug 手工挑的上下文锚点（`iter_slice`/`_get_real_index` 方法名、
  `step<0` 翻转、`__getitem__` 上界），非 AST 结构自动学到；换 bug 锚点失效（r203 a51da82 即归零）。
- 推断（非运行证实）：纯 AST 结构归纳**无判别力**，与 r171「喂 oracle 仍 no_f2p、L3 决定成败在判据」同构；
  方向① no-go（仅限纯 AST 归纳），攻之须先有参数语义角色表示层，属另一量级研究。
  ⛔ 静态测量不证明任何表示下都不可能，换语义层属未探索空间（unknown 不得读作否定）。
- ⛔ 量具坑两处已修：`methods()` 首版只处理 ClassDef 致 7 个模块级函数误判 UNCHANGED（补 FunctionDef 后消除）；
  d64a7d6/43decdd focus 名未匹配如实留痕、不纳入统计。
- 报告 `V6-r204-修复结构同质语义异质取证-AST模板归纳无判别力-20261209.md` §0–§7；X33 登记，X1–X33 全 `[OK]`。
- ⛔ 不碰默认输出/接 repair 链（须拍板）；15 bug 手工筛选非系统抽样、cond 分类是结构近似不外推严格分布；
  生产端到端真修复仍 0，全量与 CI 只证明零产品改动无回归。

═══ 六、全量与 CI 收口 ═══

- 全量前 `realrepo_baseline.py verify --json` `ok=true`、census 40/40、39/40、40/40（head 未变、diffs 空）。
- 原参数 `python3 -m aether.check --json` 后台 33m04s EXIT=0 首跑即绿：139 scripts/141 runs、
  `counts=pass 141 / fail 0 / skip 0 / timeout 0 / error 0`、`ok=true`（⛔ 权威判据顶层 counts+ok）。
- README §218 提交 `2455a4a` CI run `48231386993` jobs API 三档全 `success`
  （`148055827486`/`148055827918`/`148055827910`）。
- ⛔ 全量与 CI 只证明零产品改动无回归、不推翻结构/语义观察与 no-go 推断；回填后不再改 README 避免无限循环。

### 219. r205 语义角色层立项取证：客观特征判别力触顶，语义路径需重开 r179（2026-12-09）

用户拍板「立项语义角色层」攻规则非自动生成根因后，先做 go/no-go 只读取证（零产品改动、不写表示层）。
判据锚定 skill 守住基线不可改写、观察/推断/未知三分、反证组三契约。

═══ 一、推翻 r204 一个分句 ═══
- r204 说「判别信息在参数语义角色层、非参数名字符串」——过度收窄。其自身反例恰是反证：
  同函数不同参(start/step)语义不同、异函数同参 n 全 raise ValueError，都说明参数名携带判别信息。
- 客观读数 VARLt0 三样本：step→RETURN、k→NORM:AUG+=、n→RAISE:ValueError，三参数名三动作。
  ⛔ 只更正这一个分句，不翻案 r204 结构同质/cond 形态歧义主结论。

═══ 二、但参数名跨样本撞车 ═══
- stop→NORM:MAX(609cabe)/RETURN(0a3084e)；k→3 动作；n→RAISE/RETURN；others→ASSIGN/RETURN。
- 加类名仅拆开 stop，k/n/others 仍撞；加「类名+参数名+cond形态」仍撞 1 组 stop/BOOL_OP：
  609cabe stop<0→max(len+stop,0)（序列边界归一化）vs 0a3084e start!=stop and 方向判定→return（迭代终点），
  分清需理解「stop 在数据结构里是切片边界还是迭代终点」= 数据结构语义，非任一客观特征。
- 固定角色词表覆盖 20/20，但 SLICE_BOUND 仍对应两动作——撞车原样继承到角色层。

═══ 三、go/no-go ═══
- 客观特征路径（AST/命名/类名/cond形态/角色词表）：no-go（判别力触顶 + r203 人工锚点 11 未见 bug 覆盖 0）。
- 语义标注路径：unknown 不得读作否定；唯一规模化语义源是 LLM，但 r179 拍板 LLM 不进 evolve ⇒ 撞边界、须用户重新拍板、不擅自开工。
- 关键是把立项决策拆两条子路径分别判定，不是对立项的翻案式否决。

═══ 四、量具自证 ═══
- v1→v2 三坑：cond_names 收录内建 int/isinstance/len、统计纯度反证恒真（改确定性单值判据）、一名多角色扩行污染。
- 反证组：参数名各出现一次时随机重排 200/200 单值=平凡单值不可采信；OBS-1 只采正向拆歧义观察、不采反向单值=判别力。

═══ 五、边界 ═══
- ⛔ 纯只读取证零产品改动；不写表示层/不改判据/不碰投产；20 样本手工筛选非系统抽样；
  单值判据是必要非充分条件；生产端到端真修复仍 0；全量与 CI 只证明零产品改动无回归。
- 报告 `V6-r205-语义角色层立项取证-客观特征判别力触顶-语义路径需重开r179-20261209.md` §0–§7；X34 登记。

═══ 六、全量与 CI 收口 ═══

- 全量前 verify `ok=true` census 40/40、39/40、40/40（head `4e5faa3`/`67fcf64`/`97f8d17`、diffs 空）。
- 原参数全量 **32m39s EXIT=0 首跑即绿** `139 scripts/141 runs`、`counts=pass 141 fail 0 ok=true`（`/tmp/v6_r205_full.json`，权威判据顶层 counts+ok）。
- CI run `48239693782`（`fe7a6bb`）jobs API 三档 check (3.11)/(3.12)/(3.13) 全 `success`（job `148083415755`/`148083415472`/`148083415533`）。
- ⛔ 全量与 CI 只证明零产品改动无回归、不推翻客观特征触顶与条件 no-go 结论；回填后不再改 README 避免循环。

---

### 220. r206 重开 r179 语义标注取证：BOOL_OP 撞车被 LLM 语义角色拆开，可行性正面但边界未验（2026-12-09）

用户拍板「重开 r179 语义取证」后的只读取证、零产品改动、LLM 只在生成侧。判据裁定纯规则不调 LLM（守 r179「判据裁定权不让」宪法红线）。verdict=semantic_labeling_feasibility_positive_boolop_collision_broken_but_full_sample_and_supply_boundary_unverified。

═══ 一、判据设计（先钉尺子，同源复用 r205 量具）═══

- 命题：LLM 仅凭缺陷版源码 + 参数名（无 diff / 无修复 / 无动作标签）标注数据结构语义角色，能否拆开 r205 客观特征拆不开的 stop/BOOL_OP 撞车（609cabe stop→NORM:MAX vs 0a3084e stop→RETURN）。
- 直接 import r205 v2 量具的 BUGS/cond_shape/cond_params/body_actions/seg，抽同 20 条样本（判据与被测对象同源）。中性标签空间 9 角色事先定义、非针对本批拟合；判据只看「不同动作是否得到不同标签」，不猜哪标签对应哪动作。
- 反证组：P 处理组（给源码应 True）、B2 遮蔽（只给参数名应转红）、B1 随机打乱 200 次（应低）、F 固定标注（应转红）、S 稳定性（stop 两条 ×3 次不同 seed）。

═══ 二、观察（决定性正向 + 反证全转红）═══

- OBS-1：P 处理组 BOOL_OP 组 n=7 单值=True：SEQUENCE_SLICE_BOUND→NORM:MAX、ELEMENT_INDEX→RAISE:IndexError、CHUNK_SIZE→RAISE:ValueError、ITERATION_END→RETURN。r205 残余撞车 stop 被拆开：609cabe stop(iter_slice 切片边界)→SEQUENCE_SLICE_BOUND；0a3084e stop(daterange 迭代终点)→ITERATION_END。对照 r205 固定命名词表同组单值=False。⇒ 客观特征触顶处，LLM 语义标注首次拿到判别力。
- OBS-2（判据有牙，区别于 r205 恒真单值）：B2 遮蔽源码只给参数名→BOOL_OP 单值=False（标签塌缩，判别力非参数名字符串）；B1 随机重排 200 次达单值 0 次、P 真标签=True（判别力来自真实语义标注）；F 全标同角色→False。r205「随机 200/200 单值」是平凡单值不可采信，r206「真 True / 遮蔽随机固定全 False」判据有区分度可采信。
- OBS-3（负向不可略）：P 全样本 20 条单值=False。0a3084e now 误标 ITERATION_END 与 stop→RETURN 撞；a180020 others 两动作同标 OTHER_ARGUMENT 撞；5eb6cc0 k 三样本同标 ELEMENT_INDEX 但三动作撞。⇒ 只解决 BOOL_OP 组 7 条，非全局解。
- OBS-4（稳定性受控）：stop 两条 ×3 次 seed 9000/9001/9002 标签全一致。⚠️ temperature=0+固定 seed 的受控稳定，不等于真实供给不波动（r179 宪法红线未验：未测换模型/非固定 seed/长程并发）。

═══ 三、推断与 go/no-go ═══

- INF-1：r205「语义路径 unknown」部分收窄——语义标注在受限 BOOL_OP 组有可观测判别力（非纯未知），但属「可行性正面」非「路径已通」。
- INF-2 不能据此放开 r179 进 evolve：三关未验——① 全样本单值仍 False（只 7/20）；② 供给稳定性仅受控 seed 成立（r179 明令防的宪法红线）；③ 语义标签能否被下游消费产出端到端真修复零触碰，生产端到端真修复仍 0。
- go/no-go：语义标注可行性 unknown→正面（限 BOOL_OP 组）；重开 r179 边界（LLM 进 evolve/判据链）no-go、维持现有边界。不是翻案 r205（客观 no-go 与需拍板继续成立），也不是否定 r179（本轮守其生成/裁定分界才拿到干净证据）。定性：证明「LLM 能看懂数据结构语义到足以拆开那组撞车」，但「看懂」≠「系统能用它修 bug」，r171 判别力≠端到端修复的同构警告仍有效。
- 报告 `V6-r206-重开r179语义标注取证-LLM语义角色拆开BOOLOP撞车-可行性正面但边界未验-20261209.md` §0–§6；X35 登记。

═══ 四、全量与 CI 收口 ═══

- 全量前 `realrepo_baseline.py verify --json`：`ok=true`、三仓库 boltons/more-itertools/attrs 齐备。
- 原参数 `python3 -m aether.check --json` 后台 **28m03s EXIT=0 首跑即绿**：`139 scripts / 141 runs`，`counts=pass 141 / fail 0 / skip 0 / timeout 0 / error 0`，`ok=true`（`/tmp/v6_r206_full.json`、stderr 0 字节；⛔ 权威判据顶层 counts+ok，不用 runs[].ok 自算）。
- CI run `48290271090`（HEAD `7819517`）页面 + 逐 job 取证三档 check **全 succeeded**：3.11 `148255615197` 13m54s / 3.12 `148255615084` 13m26s / 3.13 `148255614677` 20m24s，顶层 `Success` 总时长 20m28s（3 条 Node 20 deprecated 警告非失败；jobs API 曾 403 限流⇒改页面取证）。回填后不再改 README 避免循环。
- ⛔ 全量与 CI 只证明零产品改动未引入回归，不推翻 §2 观察与 §3 推断（可行性正面但边界未验、维持 r179 现状）。

---

### 221. r207 语义标注供给稳定性取证：换模型判别力 1/3 崩塌，维持 r179 现状坐实（2026-12-09）

承接 r206 挂起的第②条边界（供给稳定性仅受控 seed 成立），用户「继续」授权按证据链攻之。只读取证、零产品改动、LLM 只在生成侧、判据裁定纯规则不调 LLM。verdict=semantic_labeling_discriminative_power_collapses_across_models_1of3_supply_redline_confirmed_maintain_r179_status_quo。

═══ 一、判据设计（先钉尺子）═══

- ⚠️ 量具决策：判「判别力保持」不判「标签字符串跨模型一致」——后者被标签体系差异污染（7b 用 NUMERIC_BOUND、14b 用 SEQUENCE_SLICE_BOUND），是量具噪声。每模型独立看三要素：BOOL_OP 组(n=7) role→action 单值、stop 拆歧义(609cabe 与 0a3084e 标签不同，不要求跨模型同名)、B2 遮蔽应转红。
- 供给两维度：M 跨模型(qwen2.5:14b/7b/Qwen3.5-4B 同跑 20 条)、T 非固定供给(14b temperature=0.7 + seed 3001/3002/3003)。复用 r206 的 collect_rows/parse_role/build_prompt(同源)。

═══ 二、观察（决定性负向 + 反证全转红）═══

- OBS-1 换模型判别力 1/3 崩塌：14b BOOL_OP 单值=True 且 stop 拆歧义=True(SEQUENCE_SLICE_BOUND / ITERATION_END)；7b 单值=False、两 stop 同标 NUMERIC_BOUND(退化到 r205 撞车态)、且 ELEMENT_INDEX 跨两动作撞；Qwen3.5-4B 全 <UNPARSED> 连输出格式都不守。⇒ r206 在 14b 拆开的 stop 撞车，换模型即失效。
- OBS-2 非固定温度对 14b 不构成问题：temp=0.7 三 seed 3/3 满足单值+拆歧义、标签稳定。⇒ r206「受控稳定」的局限精确落在模型维度而非 seed/温度维度；r179 红线具体表现为「换模型即失效、调温度不变」。
- OBS-3 反证全转红：B2 遮蔽三模型全 False(14b/7b 两 stop 塌到 ITERATION_END、4B 全 UNPARSED)⇒ 判据有牙，判别力非靠背参数名。

═══ 三、推断与 go/no-go ═══

- INF-1 r206 挂起的第②条已验、结论负向：判别力不跨模型保持(1/3)，模型维度是硬边界，r179 宪法红线被坐实并精确定位。
- INF-2 r206 go/no-go 依据强化而非松动：维持 r179 现状从「防御性保守」升级为「有跨模型崩塌实证支撑」——语义标签接进判据则换模型/版本升级即改变裁定，正是「判据随供给波动」。
- INF-3 工程可用唯一出路是钉死供给(绑定模型版本+升级全量重验)或让判别力对模型不敏感(未探索)，二者都撞 r179 默认 off 不进 evolve，须拍板不自作主张。
- go/no-go：维持 r206——语义可行性正面(限 14b+BOOL_OP)；重开 r179 仍 no-go。本轮坐实非翻案，r206/r205/r179 全部继续成立。定性：r206 证「14b 能看懂」、r207 证「换模型就看不懂」——这是可回归性问题，一个只在特定模型成立的判据等于没有判据。
- 报告 `V6-r207-语义标注供给稳定性取证-换模型判别力1of3崩塌-维持r179现状坐实-20261209.md` §0–§6；X36 登记。

═══ 四、全量与 CI 收口 ═══

- 全量前 verify 隐含在基线（本轮零产品改动、仅 README 归档）。
- 原参数 `python3 -m aether.check --json` 后台 **33m42s EXIT=0 首跑即绿**：`139 scripts / 141 runs`，`counts=pass 141 / fail 0 / skip 0 / timeout 0 / error 0`，`ok=true`（`/tmp/v6_r207_full.json`、stderr 0 字节；⛔ 权威判据顶层 counts+ok）。
- CI run `48312697002`（HEAD `1e32b8a`）页面 + 逐 job 取证三档 check **全 succeeded**：3.11 `148333777021` 12m43s / 3.12 `148333776415` 14m58s / 3.13 `148333776709` 16m37s，顶层 `Success` 总时长 16m41s（3 条 Node 20 deprecated 警告非失败；低频 60s 轮询未触发 API 限流）。回填后不再改 README 避免循环。
- ⛔ 全量与 CI 只证明零产品改动未引入回归，不推翻 §2 观察与 §3 推断（跨模型判别力崩塌、维持 r179 现状坐实）；回填后不再改 README 避免循环。

---

### 222. r208 全样本残余撞车可分性取证：标签粒度细化反噬，语义角色表示能力上界坐实（2026-12-10）

承接 r206 挂起的第①条边界（全样本 role→action 单值仍 False、只 7/20），用户「继续」授权攻之。只读取证、零产品改动、LLM 只在生成侧、判据裁定纯规则。verdict=semantic_role_capacity_ceiling_confirmed_label_granularity_refinement_backfires_boolop_lost_maintain_r179_status_quo。

═══ 一、判据设计（先钉尺子）═══

- 命题：残余撞车是「标签粒度问题（标签对象从参数细化到 (cond,param) 分支即可拆）」还是「语义角色表示能力上界（cond 语义也不足以决定动作）」。
- ⚠️ 量具纪律：固定 9 中性角色词表防平凡单值；C2 有 confounder（同时改标签粒度+信息量）⇒ 补 C2b 固定信息量=r206 完整源码、只改标签粒度 = 干净对照；C2 隐藏 body 防 LLM 抄动作答案。r179 生成侧/裁定侧分界守住。
- 对照矩阵：r206 P(参数+完整源码,基线 False/BOOL_OP True) / C1 归因(确定性) / C2(分支+cond-only,有 confounder) / C2b(分支+完整源码,★干净) / C3 无 cond + C4 错 cond + C5 随机(反证)。

═══ 二、观察（决定性负向 + 反证全转红）═══

- OBS-1 C1 归因：5 个多值角色两类来源——条件依赖(f89d7a3 n / 5eb6cc0 k / a180020 others 同参数多 cond 多动作)、跨样本角色撞(ITERATION_END 的 now vs stop、STEP_SIZE 的 m_step vs step、a51da82 key)。
- OBS-2 C2(cond-only)：全样本 False、stop 从 ITERATION_END 塌成 NUMERIC_BOUND（丢完整源码即失判别力）；有 confounder 仅参考。
- OBS-3 C2b(干净对照，决定性)：完整源码+分支细分标签，全样本仍 False；**r206 拆开的 BOOL_OP 组从 True 退化为 False**——609cabe start 从 SEQUENCE_SLICE_BOUND 漂到 ITERATION_END 与 stop→RETURN 撞。⇒ 细化标签粒度不但没拆残余撞车，反破坏已得判别力。
- OBS-4 反证全转红：C3 无 cond / C4 错 cond / C5 随机 200 次 0 命中 / C2b 随机 200 次 0 命中 ⇒ 判据有牙（非恒真），但处理组也转红 ⇒ 判别力不来自标签设计、细化提示脆弱。

═══ 三、推断与 go/no-go ═══

- INF-1 第①条已验负向：残余撞车非标签粒度问题（C2b 干净对照既没拆 k/n/others 又把 BOOL_OP 打回 False），瓶颈在语义角色表示本身，与 r204 cond×body 语义异质、r205 客观触顶深层同构。
- INF-2 r206「可行性正面」需限定语：其 BOOL_OP 判别力是「完整源码+参数整体角色提示」这一特定问法下的脆弱产物（C2b 改问法即崩），与 r207「换模型即崩」并列为提示维/模型维双不稳。
- INF-3 三条边界收口：①全样本(本轮负向)、②供给(r207 负向)、③消费链(涉及产品改动须拍板未动)。前两条实证负向，维持 r179 no-go 从防御性保守升级为提示/供给双维实证支撑。
- go/no-go：维持 r206/r207，语义可行性正面严格限「14b+参数整体角色提示+BOOL_OP 组」；重开 r179 仍 no-go。补证坐实非翻案，r205/r206/r207/r179 全继续成立。定性：r206「14b 按某种问法懂」/r207「换模型不懂」/r208「换问法也不懂且丢掉原来懂的」= 只在特定模型+特定提示成立的判据等于没有判据。生产端到端真修复仍 0。
- 报告 `V6-r208-全样本残余撞车可分性取证-标签粒度细化反噬-语义角色能力上界坐实-20261210.md` §0–§5；X37 登记。

═══ 四、全量与 CI 收口 ═══

- 全量前 `realrepo_baseline.py verify --json` ok=true。原参数 `python3 -m aether.check --json` 后台 **29m36s EXIT=0 首跑即绿**：`139 scripts / 141 runs`，`counts=pass 141 / fail 0 / skip 0 / timeout 0 / error 0`，`ok=true`（`/tmp/v6_r208_full.json`、stderr 0 字节；⛔ 权威判据顶层 counts+ok）。README §222 提交 `71befad` 推 origin/main。
- CI run `48365666247`（HEAD `71befad`）页面 + jobs API + 逐 job 取证三档 check **全 succeeded**：3.11 `148523823714` 12m18s / 3.12 `148523824426` 20m03s / 3.13 `148523824286` 21m53s，顶层 `Success`（3 条 Node 20 deprecated 警告非失败；本次 CI 明显偏慢 3.13 耗 21m53s，低频 60s 轮询未触发限流，第二个等待窗口捕获 completed）。
- ⛔ 全量与 CI 只证明零产品改动未引入回归，不推翻 §2 观察与 §3 推断（语义角色表示能力上界坐实、维持 r179 no-go）；回填后不再改 README 避免循环。

---

### 223. r209 语义标签消费链只读取证：下游零消费点、注入不改候选，第③条验讫（2026-12-10）

承接 r206 挂起的第③条（语义标签能否被下游消费），用户「继续」授权攻之。只读取证、零产品改动、不调 LLM、不越 r179。verdict=semantic_blind_consumption_chain_confirmed_third_boundary_closed_r179_fully_substantiated。

═══ 一、判据设计（先钉尺子）═══

- ⚠️ 判「语义信息能否改变候选/裁定」，不判「代码里有没有字段」（字段存在=曝光，跑出改变=消费，eval-standard-anchoring 契约④）。
- G1 消费点普查(静态)：63 个 aether/*.py grep 语义标签关键字 + 逐字列消费链入参。G2 语义盲反证(真跑)：同一 broken_src 注入 globals 语义字典/环境变量/random seed/重复调用，synth_candidates 候选集须逐字不变。G3 接入接缝清单(只读列举)。G4 正对照：改 focus 候选集必须变(反证 G2 判据非死代码，契约⑥)。契约⑤：G1 静态不声称运行、G2/G4 真跑。

═══ 二、观察（决定性）═══

- OBS-1 G1：63 个 aether/*.py 里 8 个语义标签关键字全部 0 命中；消费链入参 = 源码 AST + 判据文本 + 数值预算 + 装载 dict，无语义标签位(synth_candidates:295 / synthesize_patch:941 / score_source:190 / locate_focus:1004)。
- OBS-2 G2(真跑)：基准 609cabe^ IndexedSet 203 候选；注入 globals 字典/环境变量/random.seed(999)/重复调用四场景候选集全部逐字不变=True。
- OBS-3 G4 正对照：focus=IndexedSet→203 候选，focus=complement→3 候选，候选集改变=True ⇒ G4 变而 G2 不变 = 判据有牙、非恒真死判据。
- OBS-4 G3 接入接缝 4 处：① synth_candidates 签名(:295)+按角色选算子分支；② synthesize_patch 签名(:941)+透传(:1009)；③ agent.py:508-509 调用点；④ score_source(:190) 若也用则判据随供给漂移=撞 r179 红线。

═══ 三、推断与收口结论 ═══

- INF-1 第③条已验负向：语义标签下游零消费点——不是「有插入点没用」，而是入参空间根本无此维度、注入也不改候选。r206 第③条从「未验」升级为「实证零消费且语义盲」。
- INF-2 r206 三条边界全验讫：①全样本(r208 负向/能力上界)、②供给(r207 负向/换模型 1/3 崩)、③消费(本轮负向/零消费点)。语义路径完整裁决=判别力不稳(提示维+模型维双不稳)+表示触顶+下游无消费位；r171「判别力≠端到端修复」端点印证。
- INF-3 r179 三条维度全坐实：提示维(r208)/模型维(r207)/消费维(本轮)独立取证同指「接进判据则裁定随供给漂移」=r179 默认 off 不进 evolve 要防的。维持 r179 现状 no-go，依据从防御性保守升级为三维实证支撑。
- go/no-go：r206/r207/r208 继续成立非翻案；语义路径证据链闭合、无需再在语义角色层做只读取证(继续挖=打地鼠)。生产端到端真修复仍 0。第③条落地须改 4 处接缝+拍板放开 r179，本轮只列举不实施。定性：r206「14b 按某问法能拆一组撞车」→r207「换模型崩」→r208「换问法崩且丢原来懂的」→r209「标签再完美下游也无消费位」=既不稳又无处可用的信号不构成修 bug 路径。
- 报告 `V6-r209-语义标签消费链只读取证-下游零消费点注入不改候选-第3条验讫r179三条全坐实-20261210.md` §0–§5；X38 登记。

═══ 四、全量与 CI 收口 ═══

- 全量前 `realrepo_baseline.py verify --json` ok=true。原参数 `python3 -m aether.check --json` 后台 **25m19s EXIT=0 首跑即绿**：`139 scripts / 141 runs`、`counts=pass 141 / fail 0 / skip 0 / timeout 0 / error 0`、`ok=true`（`/tmp/v6_r209_full.json`、stderr 0 字节；⛔ 权威判据顶层 counts+ok）。README §223 提交 `41e7dc4` 推 origin/main。
- CI run `48468483392`（HEAD `41e7dc4`）jobs API + 顶层取证三档 check **全 `completed success`**：3.11 `148886461332` / 3.13 `148886461613` / 3.12 `148886461654`，顶层 `completed/success` 总时长约 19m50s（低频 60s 轮询未限流；等待窗口 20 次耗尽后 jobs API 单次查询直接取到三档结论）。
- ⛔ 全量与 CI 只证明零产品改动未引入回归，不推翻 §2 观察与 §3 推断（第③条验讫、r179 三维坐实）；回填后不再改 README 避免循环。

---

### 224. r210 `n_unjson` 恒 0 量具取证：双返回路径字段名不一致的假 0，真值非零 42.5%，改探针须拍板（2026-12-10）

转向 §4 残留开口 `n_unjson` 恒 0，用户「继续」授权只读取证。零产品改动、不调 LLM、不碰判据。verdict=N_UNJSON_ZERO_IS_TOOL_FALSE_ZERO_DUAL_RETURN_FIELD_MISMATCH。

═══ 一、判据设计（先钉尺子）═══

- 高频规则 24「恒 0 先怀疑量具」。二选一：H1 真 0（改键无收益可关开口）vs H2 量具假 0（改键有收益须拍板）。
- 同源：直接 import 产品 auto_extract/select_commits，不自带第二份抽取。消费面优先：判「有没有人用」看读取点不看写入（契约④）。反证组必须自证能转红：167 EXPECT_ALIASES 同款 stat_of（规范名优先、回退可计数）须能从恒 0 恢复非零真值。
- 量具坑两处已修并留痕：① 采样重命名正确键致读空；② dict.get 的 default 因两键都在永不触发。改「规范名>0 才用，否则回退」后转绿。

═══ 二、观察（决定性）═══

- OBS-1 成因：auto_extract 双返回路径字段名不一致——早退路径(L119/L127)返回内部 stx 含 `n_gold_unjsonable`；正常路径(L182-188)返回别名 dict 只有 `n_unserializable`(L184 已搬真值)。40 commit 真跑：早退 3 个全含该键=True、正常 37 个全不含=True，键集合完全可分辨。
- OBS-2 H1 被证伪：正确键 n_unserializable 17/40 非零(42.5%，值 [1×5,2×3,3×7,6,19])；line297 错键读法仅 2/40 非零(=1)且全落早退路径=偶然命中。⇒ 恒 0 是取错键的假 0(H2)。
- OBS-3 反证转绿：正常路径 37 个经别名回退 recovered 17 个非零(对照原读法 0/37)⇒恒 0 纯因键名不对、非无值。
- OBS-4 影响面零：全仓 n_unjson 命中 2 处、读取点 0 处(只写不读)，无判据/契约消费⇒不影响既有结论(实证 README 8000)。真值在另一链 criteria_gate_census.json 的 n_unserializable 112 处/62 非零被正确记录(167 别名表+A18 契约已钉成因)。

═══ 三、推断与 go/no-go ═══

- 根因=字段名契约不一致(双路径两名)+读取端写死规范名+.get 静默吞缺失，与 166/167 同族。H2 成立：量具假 0 非产品缺陷，不进判据/不改结论，端到端真修复仍 0。
- 三个 census 存档 n_unjson 读数不可信(恒 0)但无消费方；真值可从 criteria_gate_census.json 读取。
- go/no-go：本轮只读取证结论有牙、可裁定。⛔ 修产品探针(L297/L182 统一字段名)+加契约测试=改产品口径须拍板，不自作主张。最小改法(待拍板)：L297 直读 n_unserializable 或统一双路径同名 + 契约钉「双路径读法一致」。不修亦无碍(消费面为零)，关闭开口还是修键由用户定。
- 不翻案 166/167/184(其记载本轮实证成立)。报告 `V6-r210-n_unjson恒0量具取证-双返回路径字段名不一致假0-真值非零42pct-改探针须拍板-20261210.md` §0–§4；X39 登记。

═══ 四、全量与 CI 收口 ═══

- 报告 `V6-r210-n_unjson恒0量具取证-双返回路径字段名不一致假0-真值非零42pct-改探针须拍板-20261210.md` §0–§4；X39 逐字命中 verdict 行 L6、X1–X39 全 OK(39 条)。
- 全量前 `verify ok=true`；原参数后台 **27m26s EXIT=0 首跑即绿** `139 scripts / 141 runs pass=141 fail=0 skip=0 timeout=0 error=0 ok=true`（`/tmp/v6_r210_full.json`、stderr 0，权威判据顶层 counts+ok）。全量只证明零产品改动无回归、不推翻 §2/§3 根因与须拍板结论。
- CI run `48555081488`（HEAD `8f61091`）三档全 `completed success`（jobs API 单次直取）：3.11 `149182039504` / 3.12 `149182039988` / 3.13 `149182040083`，顶层 `completed/success` 约 17m16s（低频轮询 17 attempts 捕获，未触发限流）。


### 225. r211 `changed_lines` 第三处实现只读取证：产品两处同源、测试 helper autojunk 分歧但零判据影响，开口可关（2026-12-10）

承接 §4 残留开口「`changed_lines` 两处写入」；r175 只核过产品两处逐字等价、从未核第三处独立实现。用户「继续」授权只读取证。零产品改动、不调 LLM、不碰判据。verdict=CHANGED_LINES_THIRD_IMPL_DIVERGENT_BUT_ZERO_VERDICT_IMPACT。

═══ 一、判据设计（先钉尺子）═══

- 规则 25「一个异常两种含义」：`getsource` 字面不等 ≠ 算法不等，去 docstring 后比函数体。规则 203「假相等两边同错不算相等」：判语义等价看改动行集合、不看返回类型字面（同 r207 口径纪律）。
- 契约路由 `data-artifact-contract` 第 76 条：同一语义多处构造必须同源；验第三处是否同源、分歧是否进判据。同源 import 产品 `changed_lines`，不自带第二份抽取。
- 二选一：H1 三处同源可关开口 vs H2 第三处不同源且有判据影响须拍板。反证组须自证有牙（高重复 >200 行输入证 autojunk 差异能分叉）；干净对照换显式 `autojunk=False` 看分叉是否消失（同 r208 C2b）。

═══ 二、观察（决定性）═══

- 三处定义：`probe_upper_bound.py:78` 与 `probe_auto_unlock.py:68` 均 `SequenceMatcher(autojunk=False).get_opcodes()`→`list[(tag,line)]`；`contract_mutate_render_test.py:109` 用 `unified_diff(n=0)`+去头→`list[str]`。
- OBS-1：产品两处 getsource 字面 false、去 docstring 函数体 true ⇒ r175 函数体结论成立、字面 false 仅因 docstring 多一个 ⛔。
- OBS-2：两仓库 80 真实 commit 源码对归一化后改动行集合 equal 76 / 不等 4，4 处分叉全落 >200 行文件（gt200=79）。样本 `boltons/6505c6b ioutils.py`(536 行)、`2d7f4a1 dictutils.py`(1052)、`more-itertools/4bd0bd8 more.py`(4857)、`bff7cbe more.py`(4183)。
- OBS-3 反证有牙：构造 220 行高重复输入，产品 2 行 / 测试 4 行 divergent=true，测试多出 `+same = 1`/`-same = 1`。
- OBS-4 分叉形态：3 处仅差空行 tag（`-`/`+`）、1 处（6505c6b）差 4 行真实内容归属（diff 对齐漂移），非整块随机不一致。
- OBS-5 C2 干净对照决定性：5 样本（4 分叉+1 对照 93185b2）`test_vs_ctlTrue_equal` 5/5 true、`test_vs_ctlFalse_equal` 4/5 false（唯一 true 是对照）、`prod_vs_ctlFalse_equal` 5/5 true ⇒ 测试口径≡autojunk=True、产品≡autojunk=False，根因锁定 autojunk 默认值差异（unified_diff 内部默认 True vs 产品显式 False）、非分组算法本质差异。
- OBS-6 影响面：产品两处进 verdict（upper_bound:403-409 h_set/m_set → same_core_fix/elsewhere/partial_overlap；auto_unlock:266-279 human_del/patch_del → 同款），两者同源。测试 helper 消费点仅 `contract_mutate_render_test.py:151-152`(A 组)与 `:248`(E 组)变异算子自检，输入 FIXTURE 16 行（autojunk 阈值 200，永不触发）⇒ 输入域免疫、不进任何 verdict。

═══ 三、推断与 go/no-go ═══

- H2 成立但零判据影响：第三处不同源、但分歧只在测试 helper 与产品口径之间、两者从不互相消费；产品判据两处同源同 autojunk=False。根因是默认值未钉死的契约问题（与 r210 字段名未钉死同家族），落测试自检侧、非产品缺陷。
- 三处分层裁定：产品两处=同源进判据无分歧；测试 helper=不同源不进判据输入域免疫。开口从「两处写入待核」收窄为「已核讫、测试侧分歧无害」。
- go/no-go：⛔ 统一第三处口径（`_changed_lines` 改显式 `autojunk=False` 或加契约钉死）=改测试口径须拍板不自作主张，且 16 行 FIXTURE 上无收益；不修亦无碍，关闭开口还是修 helper 由用户定。生产端到端真修复仍 0；零产品改动、不翻案 r175/r210、不外推 80 对以外样本。
- 量具坑两处已修留痕：P1 getsource 字面误判（补去 docstring）、P2 停在「有分叉」误报产品口径不一致（补 C2 双向受控对照才锁定根因）。

═══ 四、全量与 CI 收口 ═══

- 报告 `V6-r211-changed_lines第三处实现只读取证-产品两处同源测试helper分歧零判据影响-开口可关-20261210.md` §0–§4；X40 逐字命中 verdict 行 L6。
- 全量前 `realrepo_baseline.py verify --json` ok=true。原参数 `python3 -m aether.check --json` 后台 **28m30s EXIT=0 首跑即绿**：`139 scripts / 141 runs`、`counts=pass 141 / fail 0 / skip 0 / timeout 0 / error 0`、`ok=true`（`/tmp/v6_r211_full.json`、stderr 0 字节；⛔ 权威判据顶层 counts+ok）。README §225 提交 `2298698` 推 origin/main。
- CI run `48563440492`（HEAD `2298698`）顶层 `completed success`（jobs API 单次直取、未轮询未限流）：3.11 `149211658952` / 3.12 `149211659511` / 3.13 `149211659582`，三档全 `completed success`。
- ⛔ 全量与 CI 只证明零产品改动无回归，不推翻 §2 根因与「开口可关、统一 helper 须拍板」结论；生产端到端真修复仍 0。


### 226. r212 `9f4f31f` 来源未定位只读取证：当前代码零复现、历史归因被证伪，成因不可考不编原因（2026-12-10）

§4 残留开口「`9f4f31f` 来源未定位」，README §174/§170 与 `realrepo_baseline.py:95-97` 均标未知。用户「继续」授权只读取证。零产品改动、不调 LLM、不碰判据、不改任何存档。verdict=9F4F31F_NOT_SKIPPED_BY_CURRENT_CODE_HISTORICAL_GAP_UNREPRODUCIBLE。

═══ 一、判据设计（先钉尺子）═══

- 三假设：H1 当前代码会跳过（旧归因成立）vs H2 `--reach` 阶段丢行 vs H3 当前不复现、历史生成态差异成因不可考。
- 规则「不编原因」：历史不可考时明确标未知，旁证不足以定因时否决而非立因（attrs 同为 inferred head 却 40/40，直接否掉「`.git` 重建单独致因」）。
- 同源 import 产品 `select_commits/_git` 与 `probe_shape_ruler.analyze`，不自带第二份实现。证据优先级：40 候选复算 L223 > 单跑 stage > reach analyze > 历史注释核对 > 旁证。反证纪律：旧归因须能被证伪。

═══ 二、观察（决定性）═══

- OBS-1 两本账差集唯一：mi `commit_shas` 40 / `census_shas` 39，仅多 `9f4f31f`（idx36，`fix linter complaints`），`skipped_shas` 单列它、保序子序列。
- OBS-2 H1 证伪：当前 `select_commits(40)` 40 候选逐条复算 L223 三条件 ⇒ `n_L223_continue=0`、`skipped=[]`；目标 `n_testfs=1/n_buggy=128805/n_fixed=128806` 不等、有父 `395bdfc`。
- OBS-3 `--only 9f4f31f` 单跑（不写 out）产出 `stage=no_f2p, k=218` 完整一行（断言 577 → 可用判据 218、F2P=0）⇒ 当前代码会 append。`criteria_gate_census.json` 里该 sha `v175=no_f2p, in_census=false, census_stage=null`。
- OBS-4 H2 排除：`shape_ruler.analyze` 正常返 `reach=X, extend=none`；`--reach`（L308-320）只写 `r["reach"]/r["extend"]`、异常也只写 `err:` 不删行。
- OBS-5 旧归因被证伪：`realrepo_baseline.py:95-97` 与 README §174 L7739-7747 归给「`sha^:src` 读不到 / `buggy==fixed` continue」，OBS-2/3/4 三路独立推翻。README §174 尾部已自标未知、基线注释未同步=文档内部不一致。
- OBS-6 旁证不足：boltons `recovered_from_pack` 40/40、mi `inferred` 40/39、attrs `inferred` 40/40 ⇒「`.git` 重建/head 推断」不能单独解释 mi 缺 1；FIX_WORDS 生成时代（3343551）与今天字面相同（`fix` 命中）、非词表变化。

═══ 三、推断与裁决 ═══

- H3 成立：当前零复现（40 候选零跳过+目标正常 stage+reach 正常），缺口只能来自 census 生成时代（10-30，`3343551`）工作区态；mi 原 `.git` 已毁、head=`inferred_from_census_first_sha`、骨架从 objects 恢复 ⇒ 生成时代快照不可复原 ⇒ **成因不可考、标未知、不编原因**。
- 旧归因是被数据推翻的推测，不应继续作解释流传。已知事实（差集唯一=9f4f31f）+ 未知成因干净收口：非产品缺陷、不影响判据（存档 hash 已钉、契约 A6b 单列 `in_census=False`、两本账分开验），生产端到端真修复仍 0。
- ⛔ 订正 `realrepo_baseline.py:95-97` 注释（错误归因改为「成因未定位、当前零复现」）会触及基线锚文件及 `extractor_sha256`/census 契约语义，虽只注释但属基线设施变更、**须拍板**，不自作主张。本轮不改任何存档。不外推当前 .git 态到生成时代；attrs 旁证仅否决「`.git` 重建单独致因」不建立新因果。不翻案 174/176/211。
- 量具纪律：未把「buggy/fixed 非空」单条当结论（先复验三路）；未把「mi head 推断」写成致因（attrs 反例否决）；`--only` 单跑不指定 `--out` 保持只读。

═══ 四、全量与 CI 收口 ═══

- 报告 `V6-r212-9f4f31f来源未定位只读取证-当前代码零复现历史归因被证伪-成因不可考不编原因-20261210.md` §0–§4；X41 逐字命中 verdict 行 L6。
- 全量前 `realrepo_baseline.py verify --json` ok=true。原参数 `python3 -m aether.check --json` 后台 **25m17s EXIT=0 首跑即绿**：`139 scripts / 141 runs`、`counts=pass 141 / fail 0 / skip 0 / timeout 0 / error 0`、`ok=true`（`/tmp/v6_r212_full.json`、stderr 0 字节；⛔ 权威判据顶层 counts+ok）。README §226 提交 `e056adf` 推 origin/main。
- CI run `48574229815`（HEAD `e056adf`）顶层 `completed success`（jobs API 单次直取、未轮询未限流）：3.11 `149250262651` / 3.12 `149250262264` / 3.13 `149250261798`，三档全 `completed success`。
- ⛔ 全量与 CI 只证明零产品改动无回归、不推翻 §226 的「历史成因不可考/旧归因证伪」裁决；订正基线注释仍须拍板。


### 227. r213 投产两开口只读取证：默认链零调用、零落盘出口、机制就绪无用武之地，go/no-go 待拍板（2026-12-11）

MEMORY §4「投产两开口（反复挂起须拍板）」：①默认输出候选补丁、③接 `repair` 默认链。用户「继续」授权只读取证 + go/no-go 方案。零产品改动、不调 LLM、不改判据、不改存档。verdict=PRODUCTION_GATES_READY_BUT_NO_DEFAULT_USE_NO_GO_PENDING_USER。

═══ 一、判据设计（先钉尺子）═══

- `closed-loop-feedback-attribution` 第74条「用武之地三读数」（开关传到吗/依赖装了吗/有原料吗，缺一不许下结论）、第51条「`gain=0` 与从没被测过同形」、以及「接线类改动查调用点不查方法定义」「生产默认是否启用要读字面量不能靠显式构造测试」。
- 三假设：H1 两开口已具备开启条件 vs H2 机制就绪但默认不上场、开了也只送凑数解 vs H3 产品缺陷须修。判据只看运行时/源码字面调用点，不采信注释声明。

═══ 二、观察（三读数，决定性）═══

- 量具 `/tmp/v6_r213_production_gates_probe.py`（AST + 源码字面量 + 全仓 sink 扫描），`env PYTHONPATH=""` 脱管跑 EXIT=0，输出 `/tmp/v6_r213_probe.out`。
- R1 默认值（源码字面量）：`--stateful-eval` default `"off"`（cli.py:3186）、`--capsules` default `"both"`（3157）、`--repair`（discover 子命令）`action="store_true"`⇒False（2967）。
- R2 有原料吗：`cmd_evolve` pool 三次赋值——L1359 base **6 项**（5 `fix_*`+`patch:{dev_name}`）、L1376 `capsules` 过滤 DictComp、**L1379 `if _stateful:` 才前插 `synth_operators`**（唯一用判据反馈搜补丁的策略）。`synth_operators` 不在 base pool、受 off 默认门控 ⇒ 生产默认链不跑 `synthesize_patch`、无补丁产出。`agent.py:77-87` 注释逐字「默认没有调用点……机制就绪、默认不上场（与 REA 同形：有牙、没用武之地，待拍板）」。
- R3 有出口吗：`r.patch` 全仓唯一消费点 `agent.py:521 return (r.patch, True)`——进 trajectory 记账字符串、不落盘；`aether/` patch 相关 `write_text`/`write`/`dump` 调用 **0 个**；CLI `--out` 写的是报告 JSON（verdict/n_found）非补丁本体。`discover`/`evolve` 独立子命令（3383/3387），`--repair` 只属 discover，`evolve` 默认链零调用 synth/repair。
- R4 依赖装了吗：机制全就位（`synth_candidates/synthesize_patch`+r194–r202 四前置算子、`repair.render_patch`、`run_discover_and_repair`、`repair-synthetic` r177），依赖非空。

═══ 三、推断与 go/no-go ═══

- H3 排除：无产品缺陷证据，机制在 `--stateful-eval on`/`discover --repair` 下可用（历史 r171/r177/r198–r202 正面读数）。
- H1 排除：三读数证两开口默认态「用武之地」均不成立——①默认池不产补丁且补丁无落盘出口；③默认链零调用、开关默认 off。开了不等于有端到端收益。
- H2 成立：两开口都是「机制就绪、默认不上场、有牙没用武之地」。历史裁决（r195/r197，12-06/07）给出不开③的直接证据：池里没真修复、同分先到 `cmp@L146` 会把凑数解送进链；r203 四算子 11 未见 bug 真实覆盖 0（继续加算子=打地鼠）。本轮静态证据补上另一半：即便要开，默认链也没有调用点，得先开 `--stateful-eval on` 或另接 `discover --repair`。
- go/no-go：⛔ 两开口均**不建议现在开启**，维持挂起、须用户拍板。理由不是机制没做，而是开启前提（默认链有原料+真修复进池+补丁有落盘出口）三项全不具备。若拍板开启须同时明确：①是否接受 `--stateful-eval on` 前置 ②补丁落盘到哪/谁消费（当前零 sink）③怎么解决同分先到送凑数解（否则接了也是假闭环）。
- 生产端到端真修复仍 0；零产品改动、不翻案 r179/r195/r197/r203、不外推 `--stateful-eval on` 实验态。

═══ 四、量具坑与全量 CI ═══

- 坑1（规则24/159）：首版 AST 只取 pool 第一次 Dict 且用 `ast.Constant` 取 key，漏 `patch:{dev_name}` f-string 与 L1379 前插⇒假读 size=5/inserts=false；修法枚举全部 pool 赋值+`ast.unparse` 取 key。坑2：verdict 残留旧变量 `pool_keys`⇒NameError；改 `base_keys` 重跑 EXIT=0。两处均量具自身缺陷、已修后读数为准。
- 报告 `V6-r213-投产两开口只读取证-...-20261211.md` §0–§4；X42 逐字命中 verdict 行。
- 全量前 `realrepo_baseline.py verify --json` ok=true（三 repo head `4e5faa3`/`67fcf64`/`97f8d17`、diffs 空；重建详见下）。**首跑 140/1 红=环境性假失败**：`/tmp/v6_r213_full.json` `counts pass 140 / fail 1 / ok=false`（1495s），唯一失败 `contract_baseline_incident_test.py` C3/C4——C3「破坏态骨架恰好 3 份」实测 6 份、C4 逐份报 6 个 HEAD 缺失。规则 119 抓调用栈定位 `probe_baseline_incident.py:109 find_broken_skeletons()` 扫 `realrepo_bootstrap_*/*_broken_*`，6 份=r174 原始 3 份(11-10)+本轮 bootstrap 重建新增 3 份(12-11)叠加；零产品改动轮、非产品回归、纯环境修复副作用。修复：按 r114 先例把本轮新增 3 目录移到 `r213_bootstrap_20261211_archive/`（改父目录名使不匹配 glob，可逆不删），剩余 3 份原始物证；单跑 `--only contract_baseline_incident_test` 复验 `1 pass/0 fail ok=true`（规则 93）。
- **原参数重跑 `python3 -m aether.check --json` 28m15s EXIT=0 首跑即绿**：`/tmp/v6_r213_full_rerun.json` `139 scripts / 141 runs`、`counts=pass 141 / fail 0 / skip 0 / timeout 0 / error 0`、`ok=true`、stderr 0 字节（⛔ 权威判据顶层 counts+ok，非逐条 runs[].ok）。README §227 提交 `d8d0b08` 推 origin/main。
- CI run `48595392587`（HEAD `d8d0b08`）顶层 `completed success`（jobs API 单次直取、三档全绿、未轮询未限流）：3.11 `149326481236` / 3.12 `149326481941` / 3.13 `149326481944`。CI 为干净 clone 不受本机骨架叠加影响。
- ⛔ 全量/CI 只证明零产品改动无回归、不推翻 §2 go/no-go 裁决；首跑红已归因环境假失败并排除，未改任何判据/产品。


### 228. r214 CI 的 C 组 SKIP 开口只读取证：§176 归因已过时、真实成因是骨架物证不可在 CI 复现、设计性未覆盖非缺陷，去掉须拍板（2026-12-11）

MEMORY §4 残留「CI C 组 SKIP（§184 已归因 §176 截断）」；§176 README L122 原文归因「需 workflow scope 的 PAT」。用户「继续」授权只读取证。零产品改动、不调 LLM、不改判据/workflow、不改任何存档。verdict=CI_C_GROUP_SKIP_CLAIM_STALE_ROOT_CAUSE_IS_UNREPRODUCIBLE_SKELETON_EVIDENCE_DESIGNED_UNCOVERED_NOT_DEFECT_REMOVAL_NEEDS_APPROVAL。

═══ 一、判据设计（先钉尺子）═══

- `eval-standard-anchoring` 契约⑤「区分观察/推断/未知」「静态不得声称看到了运行」「缺失不得被读作否定」；配套「先钉时间归属再动手，文档现状常已过期」；契约③「判定从严、归位从宽」。规则 133「零命中先证查询能命中」。
- 三假设：H1 §176 归因仍成立（需补 workflow scope PAT）vs H2 归因过时、真实成因是易失骨架物证在 CI 干净 clone 不可复现、属设计性未覆盖 vs H3 产品/判据缺陷须修。
- 判据只看源码字面 + 可公开读的 CI 元数据 + 本地只读；不采信注释声明、不把「annotations 无 SKIP 明细」读成「没 SKIP」。

═══ 二、观察（决定性）═══

- OBS-1 时间归属：§176（2026-11-06）L122 写「需 PAT」，但 bootstrap 步骤 `ed467ea`（r174，2026-11-29）晚三周才加入⇒旧归因针对 bootstrap 前旧 CI，不可套用当前。
- OBS-2 bootstrap 不依赖 token：`verify.yml` L56-75 逐字「不依赖任何 token、也不取远端最新」，三 repo `bootstrap --repo` + fail-closed 检查 `.git` 就绪（否则 `::error::` 退出 1）。
- OBS-3 C 组 SKIP 两类：①依赖三 repo 基线（`focus_census:253`/`extract_downstream:364`/`upper_bound:163`/`import_failure_attribution`/`form_shape_attribution:258`/`ctx_downstream:257`）——bootstrap 已覆盖、CI 真跑（r213 全量 141/0 佐证）；②依赖易失骨架物证——`baseline_incident_test:322-330` `find_broken_skeletons()` 空则 `skip("C3/C4 ...","系统临时目录已清理 3 份 broken 骨架（本轮存档是快照）")`，注释逐字「易失，缺失单列 SKIP ≠ 通过」。
- OBS-4 决定性静态：`realrepo_baseline.py:442-446` 只在 `dest.exists()` 时 `shutil.move(dest, backup)` 造 `_broken_` 骨架。CI 干净 clone 首次 bootstrap 时 `/tmp/realrepo/*` 不存在⇒不造骨架⇒`find_broken_skeletons()`（glob `realrepo_bootstrap_*/*_broken_*`，`probe_baseline_incident.py:109-112`）空⇒C3/C4 必 SKIP。
- OBS-5 本机双向印证：r213 首跑 140/1 红即 C3「骨架恰好 3 份」实测 6 份（r174 原始 3 + 本机 bootstrap `mv` 新增 3）；归档新骨架后剩 3 份、单跑转绿。同一 `dest.exists()→mv` 机制：本机有旧目录⇒多造（红），CI 无旧目录⇒不造（SKIP），两向同一根因。
- OBS-6 CI 元数据读不到 SKIP 但不等于没 SKIP：run `48595392587`（HEAD `d8d0b08`）顶层+jobs 三档全 `completed success`；check_run `149326481236` annotations 仅 1 条 Node 20 弃用警告、无 SKIP 行——annotation 步骤 `if: failure()`（workflow L110-129）成功 run 不打印明细。⇒「CI 全绿」「annotations 无 SKIP」都不能证明 C 组真跑，正是契约⑤实例。

═══ 三、推断与裁决 ═══

- H3 排除：无产品/判据缺陷；C 组 SKIP 是显式「未覆盖≠通过」记账、非静默假绿；骨架是本机历史事故不可再生证据、刻意不在 CI 伪造。
- H1 排除：§176「需 PAT」针对 bootstrap 前旧 CI（OBS-1/2），当前 bootstrap 不解 token。
- H2 成立：真实成因=骨架物证不可在 CI 干净 clone 复现（OBS-4/5），属设计性未覆盖、非缺陷非假绿。开口收窄为「§176 归因已过时；当前仅骨架依赖型 C 组在 CI 设计性 SKIP、已如实记账」。
- ⛔ go/no-go：不建议改 workflow 消除这类 SKIP——CI 伪造骨架=造假物证、违契约⑤；要「C3/C4 在 CI 真跑」须先在 CI 确定性重建破坏态骨架，属改 CI 判据设施、须拍板。若拍板须明确：造骨架时机、如何不污染本机判据、CI 物证与本机物证是否分账。
- ⛔ 订正 §176/README 归因（「需 PAT」→「骨架物证不可在 CI 复现」）涉及判据历史口径、须拍板，本轮不改任何存档/README 既有章节。零产品改动、不翻案 174/176/184/213、不外推未扫的其他契约 C 组、生产端到端真修复仍 0。
- 量具纪律：未把「annotations 无 SKIP」误读为「C 组真跑」；未套用 §176 旧归因（先钉时间归属）；未并发探针、未碰 V6 仓库任何文件（纯只读）。

═══ 四、全量与 CI 收口 ═══

- 报告 `V6-r214-CI的C组SKIP开口只读取证-...-20261211.md` §0–§2；X43 逐字命中 verdict 行 L10。
- 全量前 `realrepo_baseline.py verify --json` ok=true、骨架 3 份（C3 期望值，环境健康）；全量原参数 `141 pass / 0 fail / ok=true`（139 scripts/141 runs，1612s≈26m52s，stderr 0、零 non-pass，权威顶层 counts+ok）。CI run `48754904026`（HEAD `0fd6bad`）`completed success`，3.11 `149879729874` / 3.12 `149879729346` / 3.13 `149879729947` 三档全绿。全量首跑无红（本机骨架已归档至 3 份原始物证，未重演 r213 的 6 份叠加）。
- ⛔ 全量与 CI 只证明零产品改动无回归、不推翻 §2 裁决：CI 全绿≠C 组真跑（骨架依赖型 C3/C4 在 CI 设计性 SKIP、annotation `if: failure()` 无 SKIP 明细，见 OBS-6）。
- ⛔ 全量与 CI 只证明零产品改动无回归、不推翻 §2 裁决。


### 229. r215 §4 最后两开口「193 动态分母钉常量 / r117 contract_surface 同源」只读取证：同根=判据规模量可被新增文件改写，三道防线已收紧且实测稳定，真正改判据口径须另拍板（2026-12-11）

MEMORY §4 残留最后两项，最终收口报告 `:114` 原文并列登记。用户「继续」授权只读取证。零产品改动、不调 LLM、不改判据/存档/README 既有章节。verdict=DYNAMIC_DENOMINATOR_AND_CONTRACT_SURFACE_SAME_ROOT_SCALE_QUANTITY_REWRITABLE_BY_NEW_FILES_THREE_GUARDS_TIGHTENED_STABLE_REAL_RECALC_NO_LIVE_DEFECT_REAL_CALIBER_CHANGE_NEEDS_APPROVAL。

═══ 一、判据设计（先钉尺子）═══

- `eval-standard-anchoring` 契约①「尺子不能随被测者下移」、契约⑤「区分观察/推断/未知、静态不得声称看到了运行、缺失不得读作否定」+「先钉时间归属、文档现状常已过期」；项目规则 68「判据必须与被测对象同源」、24「恒定先怀疑量具」、122「构造必然≠证据」。
- 三假设：H1 活缺陷（分母被钉死常量、快照读不全）须修 vs H2 同根（规模量可被新增文件改写）但三道防线已收紧、实测稳定，改判据口径是另一件事须另拍板 vs H3 现状仍恒真假绿须立即修。
- 判据：只看源码字面 + 纯函数只读实算 + 现成存档读数；注释只作线索、实算才作证据；不把「判据写 >0」读成「钉死常量」。

═══ 二、观察（决定性）═══

- OBS-1 同根=判据规模量可被新增文件改写：① `probe_default_effect.py:228` `resolve_policy_calls_all()` 全仓 AST 数 `CG.resolve_policy(...)` 调用点当 A 账分母（新加调用点 5→6 致对拍红，§193 L100-108）；② `probe_signature_impostor.py:311` `contract_surface()` 扫全仓 `tests/contract_*_test.py` 的 ck/chk 形态（新加契约改 n_files）。命中契约①。
- OBS-2 防线一同源化：`probe_signature_impostor.py:338-346` `rp_call_sites()` 复用 192 白名单不另写词表（首版自扫得 7 漏白名单→改调 192 抽取器）；`probe_default_effect.py:222-240` `SELF_MEASURE_MODULES` 排除自身 2 模块并把清单写进读数「不隐藏」。规则 68 同源。
- OBS-3 防线二不进 discover 面：`probe_multistep_census.py:13`/`probe_field_surface.py:13`/`probe_mainflow_closure.py:26` 逐字「放 scripts/ 存 .jsonl 避 193 F3 动态分母」；`full_run_ledger_contract.py:4-7`/`contract_selftest_evidence_test.py:4-8` 逐字「不出现 resolve_policy 调用点、用 getattr/setattr 等价」。r214 全量 runs 实测这 6 个量具/契约 **0 命中**（discover 仅 `contract_*_test.py`，`aether/check.py:220-225`）——绕行真生效非空话。
- OBS-4 防线三只判下限：`contract_signature_impostor_test.py:110` `A16 = cs["n_files"] > 0`（非空不判==127）、`:322-361` r137「合法漂移归一」+ `DIAGNOSTIC_contract_surface`「只记录不判定」、F3 判据体 `:364-368` 只判 `not diffs and not cal_diffs and len(pairs)==18 and len(caliber)==len(psi.CALIBER_FILES)`。README「快照钉死 127 份」指 caliber 逐键磁盘 hash 锁的那份存档，非把 n_files 钉成常量阈值。
- OBS-5 分母实算（决定性纯只读）：`pde.resolve_policy_calls_all()` 实测 `n_live=5`，文件集 `{probe_context_gate, probe_inliner_relax, probe_policy_reach, contract_context_gate_test, contract_inliner_relax_test}`；`default_effect_census.json` A 账 `n_archive=5` 同集，`match=True`。历史 5→6 漂移是当年新量具真加调用点，现状两道防线后锁回 5。
- OBS-6 恒定≠假绿（证伪 H3）：分母 5 是 `live==archive` 双源对拍结果、非写死单值；`probe_default_effect.py:611` `n_call_sites>=5` 与 `probe_signature_impostor.py:678-679` `rp.match and n_live==5 and n_archive==5` 皆「下限+双源一致」，一边运行时全仓 AST 重扫、一边存档快照，来源独立；§193 反证四阶段 `127/127` 篡改字段全打红。非规则 195「两边同错」。

═══ 三、推断与裁决 ═══

- H3 排除（双源对拍、只判下限、绕行 0 命中，无恒真假绿）；H1 部分成立但三防线已处置、实测稳定；H2 成立（开口收窄为同根风险已实质解决、现状稳定，「改判据口径」是另一次变更须另拍板）。
- 裁定：两开口不翻案、不报收益、生产端到端真修复仍 0；零产品改动，不改 192/193/r117 任何判据/契约/存档/README 既有章节。
- ⛔ go/no-go：不建议现在改判据口径——①三防线已收紧、实测稳定（OBS-5）改无收益；②「让判据规模随被测面增长」重新打开契约①尺子下移口子，须先有新外部锚；③须全量题面对拍 + 反证四阶段全绿才敢合（§193 四次才收口先例）。若拍板要开须明确：规模量权威来源、双源改几源、白名单扩缩规则、对拍/反证方案。
- 量具纪律：注释只当线索、实算才当证据（契约⑤）；未重跑 §193 反证组（不重复取证）；不外推未扫的其他「规模量入判据」契约。

═══ 四、全量与 CI 收口 ═══

- 报告 `V6-r215-动态分母与快照口径两开口只读取证-...-20261211.md` §0–§2；X44 逐字命中 verdict 行 L10。
- 全量前 `realrepo_baseline.py verify --json` ok=true、三 repo 全绿、骨架 3 份（11-10 原始物证，C3 期望值）；全量原参数 `141 pass / 0 fail / ok=true`（139 scripts/141 runs，1848s≈30m48s，stderr 0、零 non-pass，权威顶层 counts+ok）。CI run `48793522018`（HEAD `1156070`）`completed success`，3.11 `150012525292` / 3.12 `150012525397` / 3.13 `150012524989` 三档全绿。全量首跑无红（本机骨架仍是 3 原始物证，未重演 r213 的 6 份叠加）。
- ⛔ 全量与 CI 只证明零产品改动无回归、不推翻 §2 裁决：本轮纯只读取证，未改任何判据/存档（三道防线为既有设施，非本轮新增）。
- ⛔ 全量与 CI 只证明零产品改动无回归、不推翻 §2 裁决。


### 230. r216 用户拍板改 193/r117 判据口径：`==5` 规模钉死改「锚集合包含 + 下限」，外部锚=存档成员清单，caliber 联动，真函数级反证 8/8（2026-12-11）

用户拍板「投产两开口先挂起，继续把 193/r117 改判据口径」；经确认选「包含式对拍 + 规模转诊断」。连续六轮只读取证后**首次真正改判据**。零产品改动、不改 agent.py/synthesize_patch/§183、不报收益、不翻案 r179/r193/r215。verdict=CALIBER_SCALE_PINNED_TO_5_CHANGED_TO_ANCHOR_CONTAINMENT_PLUS_FLOOR_STABLE_WITH_TEETH_REAL_FALSIFICATION_8OF8。

═══ 一、判据设计（先钉尺子）═══

- `eval-standard-anchoring` 契约①「尺子不能随被测者下移」+「标准不可被被测者改写」、契约⑥「反证证明断言非死代码」+「判据必须与被测对象同源」、配套「改判据=最贵操作，能不改就不改」。
- 三假设：H1 规模全等 `==5` 是活缺陷（误伤合法新增）须改 vs H2 现状已稳、改无收益 vs H3 改口径会丢牙齿（放宽=假绿）。
- 判据：改动只针对「规模量表述」，被测对象（抽取器牙齿）一处不放宽；改后必须真函数级反证有牙且无误伤，否则回退。

═══ 二、观察（决定性）═══

- OBS-1 进程内 monkeypatch 实测：新增一个合法调用点 ⇒ `live n_call_sites=6` vs `archive=5` ⇒ `F3 equality False`（误伤点）；同场景 `archive keys ⊆ live keys True`、`n_live>=n_archive True`（包含式绿）。症结=规模全等判定，非牙齿断言。
- OBS-2 `==5` 钉死点：default_effect A9(`:92`)/F3(`:289`)、signature_impostor A18/A19/A20(`:113-115`)/F6(`:392`)。
- OBS-3 外部锚：存档 `default_effect_census.json` 的 `resolve_policy_calls` 与 `signature_impostor_census.jsonl` 的 `rp_call_sites` 各记 5 文件成员清单=事实读数（非结论字段），且两存档在 `psi.CALIBER_FILES` 被逐键 sha256 钉死⇒篡改锚被 caliber 拦截。
- OBS-4 规模已是诊断：F3 `DIAGNOSTIC_contract_surface` 已把 `n_files` 等降为只记录不判定（r137），实测 `(139,137)` 差异不判定；本轮补齐分子/分母最后两处 `==5` 到同一口径。
- OBS-5 牙齿清单（保留不放宽）：`n_attribute_form_sites==4`、A10-A12 逐文件逐形态、`denominator_stable_by_explicit_exclusion`、F3 抽取器 teeth + 事故版恒返 STRICT。

═══ 三、改动与裁决 ═══

- 五处判定改动：default_effect A9 `>=5 + len(archive)==n_call_sites`（+牙齿保留）、`live_recompute` 增 `call_site_files`、F3 `anchor⊆live + >=`；signature_impostor A18/A19/A20 + F6 包含式。
- 联动第 6 处：改 default_effect 契约文件⇒`psi.CALIBER_FILES:116` 钉的 hash 变⇒存档 caliber `529a101d→66aaccec`（登记新口径磁盘 hash，非放宽判定；旧值备份 `/tmp/r216_signature_impostor_census.bak`）。自身契约不入 caliber，无自指红。
- 规模：3 文件、31 增 8 删、`git diff --check` rc=0、未碰 agent.py/synthesize_patch。
- 裁决：H1 成立并已改、H2 部分（现状稳但口径确有可改写口子）、H3 排除（反证证牙齿未丢）。包含式对拍=「被测面成员集合的单调扩张不触发判据，但已知成员被删触发」——符合契约①且保留牙齿。

═══ 四、反证与全量对拍 ═══

- 轻量 `/tmp/r216_falsify.py` 9/9 PASS、`FALSIFICATION_OK=True`。
- **真函数级 `/tmp/r216_falsify_real.py`（决定性）**：monkeypatch `pde.resolve_policy_calls_all` 后调契约真判定函数 `cdt.live_recompute()`/`csi.conditions(D)`，8/8 PASS、`REAL_FALSIFICATION_OK=True`：baseline 绿、合法+1 绿（无误伤）、删已知红（牙齿，`A18=False A20=False`）、删+增红（防绕过）。⇒ 改后判据有牙且无误伤，非恒真假绿。
- 全量对拍（skill 要求动判据须全量题面对拍）：`git worktree add /tmp/v6_r216_baseline HEAD` 取改前独立树 `be49a76`，两树各跑原参数全量：改前 `YW6SXy` / 改后 `gejKA4`；判据=逐 run `status/rc` 零差异、判定层 FAIL 零新增、两份 ok=true fail=0。
- ⚠️ 第一次全量红（如实留痕）：改前基线 worktree `be49a76` 141/0 绿，改后首跑 `139/2 fail`（`contract_policy_binding_test.py` D37 / `contract_selftest_evidence_test.py` F1）——改前绿改后红=真实连锁非环境假失败（规则 119）。根因：改 default_effect 契约后磁盘 hash=`66aaccec…`，该文件被 11 份存档钉 caliber，其中 3 份钉 `529a101d…` 历史值未登记进 `TEST_DRIFT_LEGACY`（只登记了 `83e15d7…`）⇒ 归一失效。修复=正规通道非放宽：`registry_identity.py` 的 `TEST_DRIFT_LEGACY` 值扩为 frozenset（同构 `ENV_LEGAL_HASHES`）、登记第二合法历史 hash `529a101d…`、`normalize_pair` 判断改 `in`；判定强度不变（未登记第三值仍红，归一反证 5/5 `NORMALIZATION_TEETH_OK`）；该文件未被任何存档钉死、改它零签名漂移。
- **最终全量绿**：改前基线 worktree `be49a76` `141 pass/0 fail ok=true`；改后最终（含连带归一修复）`141 pass/0 fail ok=true exit=0`（1476s≈24m36s，stderr 0，零 non-pass）。逐 run 对拍 140 脚本 `status/rc` **零差异**、判定层零新增 FAIL ⇒ 改判据口径无回归。**CI** run `48817787039`（HEAD `07735c6`）`completed success`，3.11 `150098080406` / 3.12 `150098080740` / 3.13 `150098080687` 三档全绿。
- ⛔ 全量与 CI 只证明改口径无回归、不推翻 §1–§4 裁决。

### 231. r217 落盘级反证只读取证：r216「包含式对拍+下限」实施缺口——存档快照判据恒真、两处实时精确对拍漏改仍误伤合法新增（2026-12-12）

- 授权与边界：用户「继续」；承 r216（方向裁决正确、8/8 合成反证、全量 141/0、CI 三档绿）。本轮**只读取证**，主仓库零产品/判据改动；落盘变更全在临时 worktree `8932ca9`，用完即删。skill `eval-standard-anchoring` 契约⑤⑥ + 第34条。
- 动机（反证路径与落盘路径不同源）：r216 的 `run_a()` 反证直接改存档 dict `dd[...]["rp_call_sites"]["live"]` 后喂 `csi.conditions(dd)`，而 `conditions()` 的 `rp = A["rp_call_sites"]` 来自存档、不调实时抽取器 `psi.rp_call_sites()` ⇒ 那是「改存档喂条件」，非「改磁盘喂尺子」（契约⑥判据须同源）。F3 入口 monkeypatch `pde.resolve_policy_calls_all` 才是真路径。
- 三场景落盘实测（临时 worktree）：A 合法新增 `aether/_r217_live_site.py`（if False 内 direct 调用、零副作用、未被 caliber 钉）⇒ `n_live 5→6`：default_effect A9/F3 PASS 但 **F6 FAIL**（`same=False`）；sig A9/A18–A20/F6 PASS 但 **F3 FAIL**（`diffs=['rp_live']`）。B 删 `scripts/probe_inliner_relax.py` 两处锚调用⇒`n_live=4`：**A18/A19/A20 仍 PASS**；C 删+增⇒`n_live=5`：**A18/A19/A20 仍 PASS**。
- 根因（只读取证逐行）：①存档快照判据恒真——`contract_signature_impostor_test.py:76/81` `rp=A["rp_call_sites"]` 来自 `csi.load()` 存档，`:119-121` A18–A20 与 `:390-398` F6、default_effect `:92` A9 全读存档快照，落盘增删无感⇒恒 PASS（死代码/恒真断言，契约⑥）。②两处漏改的实时精确对拍——`contract_default_effect_test.py:345` `A2["n_call_sites"]==A["n_call_sites"]`（`A2=pde.account_a():341`→`account_a():316` 实时扫盘）与 `contract_signature_impostor_test.py:336` `rp_live` 对拍（`live_recompute():246` `psi.rp_call_sites()` 实时 vs 存档）；r216 的 OBS-2「==5 全库枚举」只列 A9/F3/A18–A20/F6，未列这两处「实时值 vs 存档值全等」⇒漏改。
- 结论分层：观察=A 场景两处转红无 caliber 干扰、B/C 场景 A18–A20 恒 PASS、r216 反证靠改存档 dict 制造红；推断=r216 方向裁决正确但实施未覆盖全部判据路径、反证与被测不同源；未知=改后牙齿是否足够须拍板后另做落盘反证，不声称产品洞、不推翻 r216 全量/CI 事实。
- 修复三案（须拍板，本轮不实施）：A 最小对齐——两处实时对拍改「锚⊆实时+下限」、补成员清单读数、重做 caliber 联动、落盘 A/B/C 真喂磁盘；B 不改代码只收窄声明（F3 真路径、A 组仅自洽）；C 搁置登记已知缺口。推荐 A 但**须先拍板**，改后重跑落盘反证+全量逐 run 对拍+CI。
- 报告：workspace `V6-r217-落盘级反证取证-...-20261212.md`；X46 逐字命中 verdict 行。零产品改动、不报收益、不翻案、生产端到端真修复仍 0。

- **收口读数（2026-12-12 回填）**：归档提交 `1148a01`（docs §231）已推、工作树干净。全量前 verify ok=true；全量原参数 `141 pass/0 fail ok=true exit=0`（stderr 0、顶层 counts+ok、耗时约 30 分钟），与 r216 最终态基线逐 run 对拍 140 脚本 `status/rc` 零差异（基线尾部 shell 回显用 raw_decode 绕开）。CI run `48833155233`（HEAD `1148a016`）`completed success`，3.11 `150152704327`/3.13 `150152704916`/3.12 `150152705123` 三档全绿。⛔ 全量/CI 只证明零产品改动无回归，不推翻 §231 只读取证裁决、不报收益、不翻案 r216，生产端到端真修复仍 0。

### 232. r218 调用点规模判据全判据面普查（只读取证）：语义级「==5 钉死」来源分类，r216 字面枚举漏第三处实时钉死 selftest F6（2026-12-12）

- 授权与边界：用户「继续」；承 r217（落盘反证揭 r216 实施缺口），本轮推广为全判据面系统普查。只读，主仓库零产品/判据改动；落盘变更全在临时 worktree `756aea5`、用完即删。skill `eval-standard-anchoring` 契约①⑤⑥ + 第24/133条（恒命中先怀疑量具）。
- 量具口径修正：初查 `_load(` 命中 138/139 ⇒ 假阳性（加载存档通用入口）；改语义级 AST 分类（调用点规模族 token + `Eq` 常量 5，按来源分 live_pin/archive_pin/floor）。量具 `tools/v6_r218_callsite_pin_audit.py`（workspace，非产品），注入反证 passed=true；中途修正模块级 ast.walk 把函数内实时调用串入模块表的一处假阳性。
- 全量读数（210 文件=139 契约+71 探针）：调用点规模族 `==5` 钉死 12 处——实时钉死 1 处 `contract_selftest_evidence_test.py:314` `len(rpc)==5`（`pse.resolve_call_sites_all()`→`PDE.resolve_policy_calls_all()` 同源实时扫盘，**r216 OBS-2 与 r217 均漏列**）；存档恒真 11 处（policy_binding:111/256/434、selftest_evidence:72/73/102、sig:198、probe_policy_binding:652、probe_selftest_evidence:522、sig probe:678/679 人工核对）。r216 已改包含式（default:98、sig:119/120/401、default:302、sig:401、probe_default:611）不计入钉死。加 r217 两处非字面全等对拍（default:345/sig:336），**实时路径完整图景=3 处**。
- 落盘反证（临时 worktree 真喂磁盘）：A 合法新增 `aether/_r218_live_site.py` 令 n_live 5→6 ⇒ default F6 FAIL(same=False)、sig F3 FAIL(diffs=['rp_live'])、**selftest_evidence F3+F6 FAIL（F6 即新发现的 len(rpc)==5）**、policy_binding rc=0 全绿（只读存档恒真）。B 删锚⇒n_live=4，selftest F6 FAIL 但 A2/A3/A29 仍 PASS（存档恒真分裂）。
- 结论分层：观察=12 处钉死（实时1/存档11）、三处实时路径均误伤合法新增；推断=r216 按字面 `==5` 枚举，漏非字面全等对拍（r217）与另一契约的实时 `len(rpc)==5`（本轮）；未知=改后牙齿与同构非规模族漏网须另立题。修复三案 A 扩覆盖合并三处同口径 / B 收窄声明 / C 搁置登记，推荐 A 但**须拍板**，本轮不实施。
- 报告：workspace `V6-r218-调用点规模判据全判据面普查-...-20261212.md`；X47 逐字命中 verdict 行。零产品改动、不报收益、不翻案 r216/r217、生产端到端真修复仍 0。

- **收口读数（回填）**：归档提交见下（docs §232）。全量前 verify ok=true（三 repo boltons/more-itertools/attrs）；全量原参数 `141 pass/0 fail ok=true exit=0`、stderr 0、顶层 counts+ok，与 r217 最终态基线逐 run 对拍 140 脚本 `status/rc` **零差异**、`counts` 一致 ⇒ 零产品/判据改动无回归。CI run 与三档 job 读数见下方回填。⛔ 全量/CI 只证明无回归，不推翻 §232 只读取证裁决、不报收益、不翻案 r216/r217、生产端到端真修复仍 0。

- **CI 读数（回填）**：CI run `49106011862`（HEAD `068d29d5`）`completed success`，3.13 `151054666708`/3.11 `151054666954`/3.12 `151054667000` 三档全绿。归档提交 `068d29d` 已推、工作树干净。至此 r218 全链路（取证报告/量具/§232/X47/全量/两处读数回填）收口。

### 233. r219 方案 A 实施：四处实时调用点判据统一「包含式对拍 + 下限」（用户拍板，2026-12-13/14）

- 授权与边界：用户明确拍板「方案 A，三处实时路径统一改」；承 r216（改判据口径）→ r217（落盘反证揭实施缺口）→ r218（全判据面普查）。skill `eval-standard-anchoring` 契约①⑤⑥（尺子不可被被测改写 / 结论分层 / 反证组）＋第34/68条（判据与被测同源）。改的是**判据口径**（3 契约 + 1 登记簿），零产品源码改动、零存档改动；落盘反证全在临时 worktree `4a2c75e`、用完即删；不报收益、不翻案 r216/r217/r218 只读取证裁决，生产端到端真修复仍 0。
- 四处改动（diff 见 workspace `r219_judgment_diff.patch`）：`contract_default_effect_test.py:345` F6 `same`（实时规模全等 → 锚集合⊆实时集合且规模≥锚）；`contract_signature_impostor_test.py:336` F3 `rp_live`（裸列表全等 → 包含式布尔对、成员清单降为 detail 诊断）；`contract_selftest_evidence_test.py:314` F6 `len(rpc)==5` → 包含式；**实施中真喂磁盘反证暴露第 4 处** `contract_selftest_evidence_test.py:264` F3 `denominator`（实时成员集 vs 存档规模全等 → 包含式；与第 3 处同契约/同锚/同调用点族/同目的，显式标注纳入、不扩大到其他族）。锚全部取自存档成员清单（不可被被测改写），实时值由尺子自己的抽取器真扫盘（`pde.account_a()` / `psi.rp_call_sites()` / `pse.resolve_call_sites_all()`）；删任一已知锚 ⇒ 转红（牙齿）、合法新增 ⇒ 不误伤。逐形态牙齿（`n_attribute_form_sites==4`）、抽取器 teeth、自身模块排除、结构性断言（`pairs` 仍 18 项等）全部保留；sig F6 / A18–A20 存档快照恒真族不在实时路径范围、保持不动。
- caliber 联动：改测试文件后磁盘 hash 变化，按 r216 先例把存档已钉的历史 hash 登记进 `registry_identity.TEST_DRIFT_LEGACY`（default +`66aaccec…`；sig 新建 entry +`2a2a3827…`/`76e3452a…`；selftest +`b9cdf1d…`），不改任何存档文件、非放宽判定；归一牙齿反证 8/8 `NORMALIZATION_TEETH_OK=True`（未登记第三值仍逐字转红）。
- 真喂磁盘落盘反证（临时 worktree，调用真实判定函数 `live_recompute()`/`conditions()`/F6，非 r216 的改存档 dict）：A 合法新增 `aether/_r219_live_site.py` 令 `n_live 5→6` ⇒ 四处全绿（改前 r217/r218 三处在此场景全红）；B 删 `scripts/probe_inliner_relax.py` 两处锚调用令 `n_live=4` ⇒ 四处全红；C 删锚+增新令规模仍 5 ⇒ 四处全红（包含靠成员集合而非规模，无法「删一增一」绕过）。契约⑥「判据与被测同源」达成。
- 结论分层：观察=四处 A 绿/B 红/C 红、归一牙齿 8/8、三份契约单跑 rc=0；推断=方案 A 在四处实时路径达成「合法扩张不误伤、删锚/绕过被拦」，第 4 处是 r218 字面量具（只扫 `==5`）的结构性盲区——「实时值 vs 存档值全等」不限字面 5；未知=sig F6/A18–A20 存档快照恒真族不在范围、非调用点规模族同构待另立题。
- 报告：workspace `V6-r219-方案A实施-四处实时调用点判据统一包含式对拍-真喂磁盘反证A绿B红C红-caliber联动登记-20261213.md`；X48 逐字命中 verdict 行。
- **收口读数（回填）**：全量前 verify 三 repo（boltons/more-itertools/attrs）ok=true；全量原参数 `141 pass/0 fail ok=true`（stderr 0、顶层 counts+ok）、与 r218 最终态基线 `/tmp/r218_full.json` 逐 run 对拍 140 脚本 `status/rc` **零差异**（`/tmp/r219_full.json`，141 runs/140 unique scripts、diff count=0）、`counts` 一致 ⇒ 改判据口径无回归。CI 读数见下方回填。⛔ 全量/CI 只证明无回归，不推翻 r216–r218 取证裁决、不报收益、生产端到端真修复仍 0。

- **CI 读数（回填）**：CI run `49132657605`（HEAD `9f6e9d0f`）`completed success`，3.11 `151139156023`/3.13 `151139156310`/3.12 `151139156339` 三档全绿。归档提交 `9f6e9d0` 已推。

### 234. r275 生产端 B 通道正式接入：glm-4.5-flash 显式候选生成（默认 off、判据零改，2026-12-25）

- 用户拍板「接 B，正式把 glm-4.5-flash 纳入生产端」。严格按 r179/r271/r273 对 B 的原定义落地：外部模型**只进候选生成侧**，默认 off、**不进 evolve / discover 默认链、不进 CI 真跑**；判据裁定权一格不让。
- 新增 `aether/providers.py::B_CANDIDATE_PROFILE` + `HttpThinkingProvider` + `make_candidate_provider`：钉端点与模型（`https://open.bigmodel.cn/api/paas/v4` / `glm-4.5-flash`）、thinking enabled、min_max_tokens 4096、429 有限退避（8 次）、墙钟预算 4800s；**不钉 api_key**，密钥仅从 `V6_LLM_API_KEY` 内存读，不落盘/打印/进仓；非 429 立即显式抛错、供给失败显式分账 `SUPPLY_FAILURE_NOT_COVERAGE_ZERO` / `BUDGET_STOP_NOT_COVERAGE_ZERO`。
- 新增 `aether/b_candidate.py` + CLI 显式子命令 `aether b-repair`（`--repo/--sha/--src/--test/--runner` 必填，无机器路径默认值；`--model` 默认 `glm-4.5-flash`）：多定位采样 × 差分验证，判据完全复用 r246 `_classify_pair` + 外部 pytest 与 r272 `score_and_rank`/`summarize`，零另写裁判、不喂 oracle、`origin` 恒 `r275_b_external_candidate`、不报生产收益。
- 新增 `tests/contract_b_http_provider_test.py`（26 项原生 ck + 5 处落盘篡改反证全真转红并逐字节还原）；`agent.py` `81dd4c40`、packaging `dependencies=[]`、evolve 默认 template 与既有判据/caliber/r250 三锁零改。
- 生产命令真跑 more-itertools `f51a53b`（r274 同口径）：`ruler_ok=True`、`oracle_fed_to_generator=False`、覆盖 **3/15 `fail_to_pass`**、`top1=fail_to_pass(L49)`、`selected_true_fix=True`、控制臂 `control_valid=True`，26/26 调用零 429、2343.6s。单 bug/setup 不外推全称（规则199）；生产端到端真修复仍 0、两本账分开。

### 235. r278 ① 执行反馈迭代：pytest 失败信号回灌生成器（默认 off、判据零改、两例无增量如实记账，2026-12-26）

- 按 r277 补点顺序 ① 落地（PhoenixRepair 式迭代反思的最小安全切口）：`aether/b_candidate.py` 新增 `sanitize_feedback` / `run_pytest_feedback` / `build_refine_prompt` / `_refine_one` / `refine_ranked`，`aether/cli.py::b-repair` 新增 `--refine-rounds`（0..2，默认 0）与 `--refine-top-k`（默认 2）。
- ⛔ 严格隔离：`refine_rounds=0` 与 r275/r276 逐字段同口径；反馈只含同源 pytest 失败信号（抹机器路径/家目录、截断 1200 字），**只进生成 prompt，绝不参与裁决**；每轮合并后仍走 `M.score_and_rank` → `M.differential_score` → r246 `_classify_pair`；不喂 gold/测试源码/正对照，`origin` 恒 `r275_b_external_candidate`，不接 evolve/discover 默认链与 CI，不报生产收益。
- 新增 `tests/contract_b_refine_test.py`（26 项原生 ck，含合成有牙臂 0→1 f2p、反馈污染不改裁决、无反馈 fail-closed、默认 off 与 `81dd4c40` 零改；5 处落盘篡改反证全真转红并逐字节还原）。
- 两真 bug 生产命令对拍（`ruler_ok=True`、`oracle_fed_to_generator=False`、21–24 次调用零非 429 错误）：`boltons 1cdc0e9` 0/15→0/17（2 条反思候选均 `empty` 空输出）；`more-itertools 67fcf64` 4/15→5/16（5 条 f2p 全在首轮 round=0，唯一反思候选 `not_f2p:fix_also_fail`）。**反思贡献 0/3 条 f2p**，总数 5 vs 4 属 temperature=0.7 抽样方差、不归功于 ①。已补 `prompt_len`/`out_len`/`n_empty_out` 取证以分辨供给空输出与形态失败；两样本不外推全称（规则199），生产端到端真修复仍 0。

### 236. r279 ② 独立差分 verifier：候选补丁落盘 + 全测试套件行为等价抽检（只产重排信号，默认 off，2026-12-26）

- 按 r277 补点顺序 ② 落地。前置可观测性缺口（r278 §4）：b-repair 产物过滤 `cand_full` ⇒ 历史 14 条 f2p 不可回溯。本轮新增 `--save-patches DIR`（默认 off，不进判据/生成器 prompt），在裁决之后把形状合法候选全文与 `HUMAN_FIX.py`/`BUG_SRC.py` 独立落盘，产物仅记路径清单 `patches.files`。
- 新增 `scripts/verify_patch_equivalence.py`（独立通道）：同一真仓全测试套件上跑「候选树 vs human-fix 树」A/B，`compare_runs` 产出 `behavioral_match`/`extra_failures`，`equivalence_adjustment` 仅产 `rank_adjustment` 与 `suspects`（过闸却行为偏离名单）；⛔ 不做裁决（`verdict_is_judgment=False`、`rows_unchanged=True`），不改 `n_f2p`/`verdict`/`differential_ok`、不接默认链/CI。
- 新增 `tests/contract_patch_equivalence_test.py`（16 项原生 ck + 3 处落盘篡改全真转红并逐字节还原）。
- 真跑抽检 more-itertools `67fcf64`（b-repair 27/27 调用零 429、4/15 f2p、top1=L40；全测试套件基线 767 passed，verifier 63.6s）：6 份落盘候选中 **4/4 f2p 与 human fix 行为等价**（`extra_failures=0`），2 份 `not_f2p` 行为偏离（各 9 个新增失败），`suspects=[]`。单 bug 不外推全称（规则199）；判据/caliber/`81dd4c40`/r250 三锁零改，生产端到端真修复仍 0。

### 237. r280 ③ 自适应 TTS：按定位不确定性追加互异位置（默认 fixed、只扩 N 不扩 M，2026-12-26）

- 按 r277 补点顺序 ③ 落地：`aether/b_candidate.py` 新增 `adaptive_extra_locations`（不确定性代理 `n_rejected + max(0, n_rounds - n_target)`，受目录剩余与 `max_candidates` 双重约束）与 `sample_more_locations`（复用 r272 同源位置 prompt/解析，禁已选位置）；`aether/cli.py::b-repair` 新增 `--tts-mode fixed|adaptive`（默认 `fixed`，与 r275–r279 逐字段一致）。
- ⛔ **只扩互异位置 N，绝不扩同点 M**（r256 实测同点重采样不增覆盖）；非熵门控的粗粒度代理，如实标注；`adaptive` 模式产物增加 `tts` 段（`extra_locations`/`same_location_resampling=False`/`extra_trace`），全部候选仍走同一 `_runner` + `M.score_and_rank` 裁决，判据/caliber/`81dd4c40`/r250 三锁零改，不接 evolve/discover 默认链与 CI。
- 新增 `tests/contract_adaptive_tts_test.py`（16 项原生 ck + 3 处落盘篡改全真转红并逐字节还原）。
- 真跑 A/B 对拍（boltons `4e5faa3`，r276 fixed 基线 0/15、`n_rejected=3` 高不确定性）：首跑 11/12 调用后撞智谱 HTTP 500 `操作失败`（`SUPPLY_FAILURE_NOT_COVERAGE_ZERO`）；有限补跑 36/36 ok、429=1，但在第 37 次调用前撞 4800s 墙钟预算（`BUDGET_STOP_NOT_COVERAGE_ZERO`）。**两次均未获干净覆盖读数、不冒充覆盖 0**；已观测到自适应扩展成本上升（fixed 约 21–27 调用 / 2500–2900s → adaptive ≥36 调用 / 4820s）。收益对拍待稳定供给或更高预算后重跑；生产端到端真修复仍 0。

### 238. r281 B 候选池接入人工审阅：推翻 r179 审阅封存红线，判据锚守恒（2026-12-27）

- 用户拍板「③ 把 B 候选池接入人工审阅，推翻 r179 红线」。**推翻的精确射程**：r179/r275/r277 派生出的「B 候选产物只许停在取证侧、不得进入人工审阅/签核消费链」这道封存红线；B 候选池现可入审阅队列、由人逐份签核。**守恒**：r179 §1 的判据裁定权与「判据随供给波动」宪法红线（双版本执行验证、显式记账、身份留痕）、`origin` 恒 `r275_b_external_candidate` 不升 `real_auto_fix`、不自动合入、不接 evolve/discover 默认链与 CI、不改判据/caliber/`81dd4c40`/r250 三锁。r231③a「接默认链 no-go」与 r206–r209 三维证伪未被推翻，本轮不实施。
- 新增 `aether/b_review.py`：内容寻址 `packet_id`（只由身份字段决定，时间戳/审阅者/决定不进 ID；审阅包自含身份字段以便下游独立重算）、`build_review_packet`（只接受 B 通道 origin；`ruler_ok != True` 或声明的补丁物证缺失 ⇒ fail-closed 拒入队；不泄漏 provider 密钥）、`sign_decision`（`approve|reject|defer` + 非空签核人 + 可选 `expected_packet_id` 防审 A 签 B；回执恒 `auto_merge=False`/`origin_promoted=False`/`judgment_changed=False`）、`ReviewQueue`（显式路径、原子写、append-only 签核日志、入队≠签核两本账分开）。新增 `aether/cli.py::b-review` 显式子命令（`--queue` 必填无默认落盘位置，`--packet-from|--decide|--stats`，默认 off）。
- 新增 `tests/contract_b_human_review_test.py` **30 项原生 ck 全绿** + 3 处落盘篡改全真转红并逐字节还原（推翻标记置 False → D1 红；队列去掉 `reviewable` 闸 → Q4/Q6 红；CLI `--queue` 改非必填 → D3 红）。开发过程自证伪抓到并修一个真 bug：审阅包未自含 `ranking`/`refine` 身份字段致下游无法重算 ID，已补 I6 钉死。
- 真产物入队：r279 more-itertools `67fcf64` 真实 b-repair 产物（`/tmp/v6_r279_mi67.json` + 6 份真实补丁）生成审阅包 `c8e78501aa388688463d06195b7e2280e5f8f3d07314bd9471652bcefd521309`，工作区队列保持 `pending / n_decided=0`（未代替人类签核）；`/tmp` 副本完成签核回执链路烟测，不冒充真实人工决定。生产端到端真修复仍 0，两本账分开；X70 登记。

### 239. r282 把审阅做成自动化（别靠人）：确定性规则、零 LLM、判据锚守恒（2026-12-27）

- 用户拍板「把 B 候选池接入人工审阅做成自动化，别靠人」。推翻 r281「审阅决定必须由人给出」的临时兜底（`human_in_the_loop_required=False`、`auto_review_enabled=True`），按 eval-standard-anchoring 目标态改为「标准 = 外部权威知识 + 真实世界结果」的确定性自动裁决 `auto_review_policy_v1`；r179 判据裁定权、供给失败显式记账、`origin` 恒 `r275_b_external_candidate`、不自动合入、不接 evolve/discover 默认链与 CI、判据/caliber/`81dd4c40`/r250 三锁**全部守恒**。
- `aether/b_review.py` 新增 `auto_review_packet` / `ReviewQueue.auto_decide`：只读两类真实世界结果——r246 `_classify_pair` + 外部 pytest 的 `verdict`，与 r279 `verify_patch_equivalence` 全测试套件行为等价（`origin=r279_equivalence_rerank_only`、`verdict_is_judgment=False`）。硬闸不健康（`reviewable != True` / `ruler_ok != True` / `oracle_fed_to_generator=True` / 锚不守恒）⇒ 包级与逐候选一律 fail-closed `reject`；非同源或自称裁判的 verifier 产物拒采信；无独立等价证据至多 `defer`；`suspects` 非空必 `reject`；`fail_to_pass` + `behavioral_match=True` + `extra_failures=0` + `collect_error=False` + 非 suspect 才 `auto_approved`。**零 LLM**（模块无 provider/HTTP 调用）。
- `aether/cli.py::b-review` 新增 `--auto-decide`、`--equivalence-from`；`--stats` 增加 `n_auto_decided` / `n_human_decided`，入队与审阅两本账继续分开；自动 `approve` 回执恒 `auto_merge=False` / `origin_promoted=False` / `judgment_changed=False` / `human_required=False` / `review_origin=r282_auto_review`。
- `tests/contract_auto_review_test.py` **30 项原生 ck 全绿** + 3 处落盘篡改全真转红并逐字节还原（默认人工必需置 True → B1 红；判据锚硬闸放宽 → H4 红；CLI 入队后调用点撤成注释 → Q5 红）。开发期自证伪抓到并修一个真 bug：硬闸不健康时包级已 reject 但逐候选仍标 `auto_approved`，已改为逐候选同步 fail-closed。
- 真产物自动审阅：r281 入队的 r279 `67fcf64` 审阅包 `c8e78501…` 按真实 verifier 结果自动裁决 `approve`（`n_auto_approved=4 / n_auto_rejected=2 / suspects=0`，零人工决定），队列 `n_enqueued=1 / n_decided=1 / n_auto_decided=1 / n_auto_merged=0 / n_origin_promoted=0`。自动 `approve` 只代表审阅账本放行，**不是自动合入或生产自动修复**；生产端到端真修复仍 0、两本账分开；X71 登记。

### 240. r283 放行结果自动合入 + origin 升级（promote-after-proof，2026-12-28）

- 用户拍板「继续把放行结果自动合入，origin 也升上」。**推翻精确射程**：r282「自动 approve 不合入、origin 恒 `r275_b_external_candidate` 不升 `real_auto_fix`」两条守恒（`BOUNDARY` 作为 r282 墓碑原样保留，r283 在 `MERGE_BOUNDARY` 单独登记推翻）。**守恒**：r179 判据裁定权、r246 `_classify_pair` + 外部 pytest 同源真跑、r279 行为等价证据、LLM 不进判据、不喂 oracle、不接 evolve/discover 默认链与 CI、判据/caliber/`81dd4c40`/r250 三锁零改。
- `aether/b_review.py` 新增 `merge_approved_packet` / `ReviewQueue.auto_merge`（`auto_merge_after_proof_v1`）：只合入 `auto_rule` 的 `approve`；绑定 `packet_id` 内容寻址、目标仓库 HEAD 与 `sample.sha`、目标源字节与 `BUG_SRC.py`、候选字节与登记 `sha256`；显式备份 + 原子写；合入前后各真跑一次同源 `_classify_pair` + 外部 pytest，须 `fail_to_pass` 且 `n_fail/n_error/collect_err` 全零才写 `auto_merge=True`、`origin_promoted=True`、`origin=real_auto_fix`；验真失败立即原子回滚原字节、记 `MERGE_PROOF_FAILED`、不升 origin；重复合入幂等。
- `aether/cli.py::b-review` 新增 `--auto-merge` / `--backup-dir`（默认 off、显式队列路径不变）；`--stats` 增加 `n_auto_merged` / `n_origin_promoted` / `n_merge_proof_failed`，入队/审阅/合入三本账分开。
- `tests/contract_auto_merge_test.py` **23 项原生 ck 全绿** + 3 处落盘篡改全真转红并逐字节还原（升 origin 边界置 False → C1 红；真跑验真硬闸篡改 → A2/A3/A5/A6 红；CLI `q.auto_merge` 调用点撤成注释 → C6 红）。开发期自证伪抓到并修 3 处真问题：幂等重放被 `BUG_SRC` 闸挡住；`--decide + --auto-merge` 误走人工签核分支致 `out` 未赋值；跨口径误拿全套件 `ref_n_pass=767` 与单文件 `620` 比下限（已改为同源 `_classify_pair` 判定，`ref_n_pass` 仅留读数）。
- 真产物自动合入：按 `BUG_SRC.py` 逐字节重建审阅样本 bug 态（HEAD `67fcf64` 不变），对 r282 自动放行的包 `c8e78501…` 自动合入 top1 候选 `r01_L40_s0_round0.py`；真跑 before `619 passed / 1 failed` → after `620 passed / 0 failed`、`verdict=fail_to_pass`、`proof_ok=true`；回执 `before_origin=r275_b_external_candidate → origin=real_auto_fix`、`auto_merge=true`、`origin_promoted=true`、`judgment_changed=false`、`default_chain_connected=false`、`ci_connected=false`；备份 `v6_b_merge_backups/<pid>/SRC_BEFORE_MERGE.py`；队列 `n_auto_merged=1 / n_origin_promoted=1 / n_merge_proof_failed=0`。
- **两本账订正**：B 显式通道（授权 provider + 自动审阅 + 自动合入 + 真跑验真）现有 1 例 `real_auto_fix`；V6 evolve/discover 默认链与 CI 的生产端到端真修复仍 0，r220/r250/r282 的历史时点读数不追改；X72 登记。

### 241. r284 下一批自动合入包按 r283 流程跑（2026-12-28）

- 用户拍板「继续，下一批自动合入的包也按这个流程跑」。零 V6 产品代码与判据改动：逐例执行生产 `b-repair --save-patches`（glm-4.5-flash）→ r279 独立行为等价 verifier → `b-review --auto-decide --auto-merge` promote-after-proof 真跑验真；每例结束恢复真仓基线锚（`attrs=97f8d17`/`boltons=4e5faa3`/`more-itertools=67fcf64`），`realrepo_baseline.py verify ok=true`。
- 三例读数：`attrs_af9c510` 27/27 HTTP ok 但仅 1/15 shape_ok、0/15 f2p、唯一候选等价 `collect_error` ⇒ 自动 `reject`（`NO_CANDIDATE_PASSED_ALL_GATES`，生成侧单次波动不外推）；`boltons_f5f5cd8` 首跑 HTTP 500 `操作失败` 记 `SUPPLY_FAILURE_NOT_COVERAGE_ZERO`，原参数补跑 20/20 ok、4/15 f2p、4/4 行为等价 ⇒ 自动 `approve` 并合入 `r01_L58_s0_round0.py`（before 50/1 → after 51/0，`fail_to_pass`/`proof_ok=true`）；`more-itertools_edb3346` 23/23 ok、3/15 f2p、3/3 行为等价 ⇒ 自动 `approve` 并合入 `r01_L73_s0_round0.py`（before 575/1 → after 576/0，`fail_to_pass`/`proof_ok=true`）。
- 队列 `v6_b_review_queue.json` 共 4 份审阅包（r283 1 + r284 3）：`n_auto_approved=3 / n_auto_rejected=1 / n_auto_merge_proven=3 / n_proof_failed=0`；三份新增合入均 `auto_merge=true`、`origin_promoted=true`、`origin=real_auto_fix`、`judgment_changed=false`、`default_chain_connected=false`、`ci_connected=false`、`llm_used=false`，合入字节与 bug 态原字节存 `v6_b_merge_backups/<pid>/`。
- **两本账**：B 显式通道累计 4 例 `AUTO_MERGE_PROVEN`；V6 evolve/discover 默认链与 CI 生产端到端真修复仍 0；判据/caliber/`81dd4c40`/r250 三锁零改；X73 登记。

### 242. r285 默认链和 CI 生产端到端真修复补跑（2026-12-28）

- 用户「V6 默认链和 CI 生产端到端真修复也补跑一遍」。零产品/判据/caliber/`81dd4c40`/r250 三锁改动，V6 HEAD `84d5801` 与三真仓基线锚 `4e5faa3`/`67fcf64`/`97f8d17` 不变；所有读数落 `/tmp/v6_r285_*` 与隔离 root。
- **CI 生产判据链**（逐字按 `.github/workflows/verify.yml` 原参数）：`verify_real_test_pair` 三仓 boltons `6/6`、`attrs` `7/10`、`more-itertools` `11/12` 共 **24/28 f2p**；`gate_real_test_pair` `GATE PASS`、`F2P_MIN=1 ERR_MAX=2 origin=real_test_pair` 恒不升、每份 verdict 明示「真实测试 fail→pass 判据验证；非 V6 自动修复；不报生产端到端收益」。判据面健康 ≠ V6 自动修好。
- **默认链**：`discover` 默认三仓 `n_f2p=1/0/0`（形态门 fail-closed `data_not_literal` 430/0/85）；`discover --repair` boltons `n_found=1`（`eof-guard@181`，无真仓全测试套件验真、无 origin 升级，`found` 不算真修复）；`evolve` 默认隔离 root `rc=0`、`commits.total=1 generalize`（合成 `textscore`/`eventflow` harness、`stateful_eval=False`、模板 proposer、零补丁落盘出口）。
- **实验态对拍（r220 原参数）**：`probe_auto_unlock --reach` 三仓 40 ⇒ 严格修好仍 **2/120**（`c1c25da` exact_file、`766b554` same_core_fix；`5eb6cc0` partial_overlap/S5_full 不算修好），对拍 `census_*_40.json` 仅 1+2+0 处预期差异、与 r220 逐字一致；`probe_upper_bound` **1/6**（`A-93185b2`）。
- **两本账**：V6 默认链与 CI 的生产端到端真修复仍 **0**（判据从严 + 生产链不启用的正确读数）；B 显式通道累计 4 例 `AUTO_MERGE_PROVEN` 分账不合并；全量 `159/0 ok=true`、claim `74/74`；X74 登记。

### 243. r286 把 B 四例 AUTO_MERGE_PROVEN 合并进默认链：接线不追认，判据锚守恒（2026-12-29）

- 用户「把 B 那 4 例 AUTO_MERGE_PROVEN 合并进默认链」，澄清后拍板「接线进默认链（推荐）」。**接线，不追认**：r281–r284 既有 4 例 `AUTO_MERGE_PROVEN` 仍归属 B 显式通道，不重标、不追认进默认链账本；默认链自己真跑出多少算多少。**推翻精确射程**（`DEFAULT_CHAIN_BOUNDARY` 墓碑独立登记）：r234 ③a 接默认链 no-go 仅就真仓默认链 `discover --repair` 推翻、r281–r284 `default_chain_connected=False` 仅本模块回执置 True；r250 三锁、判据/caliber/`81dd4c40`、evolve 合成 harness 账、CI 真跑闸、`BOUNDARY`/`MERGE_BOUNDARY` 历史墓碑逐字守恒，不喂 oracle、LLM 不进判据。
- 新增 `aether/default_chain_repair.py`（`run_default_chain_repair` / `run_discover_b_repair`）：严格复用 r275 B 生成 → r279 独立等价 verifier（`verdict_is_judgment=False`）→ r282 自动审阅 → r283 自动合入 + 同源真跑验真，绝不另写裁判；只取发现候选的 `sha`/`src`/`test_file`，不读 `gold`/`spec` 进生成 prompt；自动审阅未放行 fail-closed 不调 `auto_merge`；显式 runner/queue/backup/patches 路径必填，供给/量具/路径失败显式记账 `*_NOT_COVERAGE_ZERO` 不冒充覆盖 0。
- `aether/cli.py::cmd_discover` 新增 `--b-repair-mode on|off`（默认 on）与 `--runner/--queue/--backup-dir/--patches-dir/--suite/--model/--n-locations/--m-per-location/--max-bugs`，原字段逐字不变、只追加 `b_default_chain` 段；`cmd_evolve` 零引用、CI 零接触。新增 `tests/contract_default_chain_b_test.py` 22 项原生 ck + 3 处落盘篡改反证全真转红并逐字节还原。
- 默认链入口真跑复现 4 个既有 setup（隔离队列 `/tmp/v6_r286_live_queue.json`，每例恢复真仓锚）：`more-itertools 67fcf64` **1/4 自己 proven**（2544.9s、23/23 调用零 429、6/15 f2p、6/6 行为等价、auto approve、619/1→620/0 `fail_to_pass`、`origin=real_auto_fix`）；其余 3 例两轮均撞智谱 HTTP 500 记 `SUPPLY_FAILURE_NOT_COVERAGE_ZERO`，非覆盖 0、单 setup 不外推。B 显式通道 4 例不追认；全量 `160/0 ok=true`、claim 75/75；X75 登记。

### 244. r289 ③ 自适应 TTS 逐次调用展开与干净 A/B 收口（2026-12-29）

- 用户「把 ③自适应 TTS 那 36 次调用展开，看能不能补上」，拍板 **A 收口 no-go**。先证实 r280 只落聚合 `provider.stats`（36 calls / 36 ok / 1 429 / 4820.2s），历史逐次调用不可逐条还原；用不进仓的 traced harness（逐次 jsonl + harness 进程内墙钟预算 12000s）按原参数同 setup `boltons 4e5faa3` 补跑 `adaptive`，并补同日同供给 `fixed` 对照。零产品代码/判据/caliber/`81dd4c40`/r250 三锁改动，`--tts-mode` 默认仍 `fixed`，`B_CANDIDATE_PROFILE` 逐字不变。
- 干净 A/B：`adaptive` 26 calls / 26 ok / 0 429 / 3809.2s、6 位置（追加互异 `L50`，不扩同点 M）/ 18 候选 / `n_shape_ok=0` / `n_f2p=0` / `top1=NO_GO`；`fixed` 20 calls / 20 ok / 0 429 / 2243.1s、5 位置 / 15 候选 / `n_shape_ok=2` / `n_f2p=0` / `top1=NO_GO`（与 r276 历史 fixed 一致）。Δ = +6 调用（+30%）、+1566.1s（+70%）、合法形态 2→0、覆盖 0→0；adaptive 86% 墙钟耗在 `patch_gen`（18 次 / 3274.2s，17 次空文本）。单 setup 不外推全称。
- 根因：同 patch prompt、`thinking=enabled` 下 `max_tokens=4096` 与 `8192` 均 `finish_reason=length`、`completion_tokens=max_tokens`、`reasoning_content` 18–19K 字符、`content_len=0`（12288 读取超时）；r259 已证伪 `thinking=disabled`（原样抄回 snippet）。⇒ 扩 N 或抬预算只放大空文本空转，补不上覆盖；③ 在 `boltons 4e5faa3` 上登记 **no-go 收口**，维持默认 `fixed`，供给/模型换档后可另立烟测。
- 逐次留痕 `/tmp/v6_r289_tts_trace_{adaptive,fixed}.labeled.jsonl`；报告 `V6-r289-自适应TTS-36次调用展开与干净AB补跑-空文本根因-20261229.md` §0–§6；claim 76/76，X76 登记。

### 245. r290 补跑 r287 遗留 2 个 setup，默认真仓链 4/4 干净覆盖率（2026-12-30）

- 用户「继续」（承接 r287 §5 唯一未知：`attrs_af9c510`、`more-itertools_edb3346`）。首启两例各在 0.5s 被 `RULER_UNHEALTHY_NOT_COVERAGE` 前置闸拦下（0 LLM 调用）：`/tmp` 00:00 清理抹掉 `/tmp/v6_r255_runner_venv/pyvenv.cfg` 与 site-packages 内 `.py`；在 `/tmp/v6_r290_runner_venv` 重建隔离 runner（pytest 9.2.0 / hypothesis 6.179.0），两 setup 量具自证恢复 `human=fail_to_pass / noop=not_f2p`，其余参数逐字不变重跑，V6 产品/判据/caliber/`81dd4c40`/r250 三锁零改。
- 干净读数：`more-itertools_edb3346` 2799.2s、24/24 ok、0 429 → **`DEFAULT_CHAIN_AUTO_MERGE_PROVEN`**（5 定位/15 候选/1 f2p @ `L73`/`selected_true_fix=true`、r279 等价 1/1 `suspects=[]`、r282 `auto_rule approve` 1/0、r283 合入 575/1→576/0 `fail_to_pass`、`origin=real_auto_fix`）；`attrs_af9c510` 3095.8s、25/25 ok、0 429 → **`NO_PATCH_EVIDENCE_NOT_COVERAGE_ZERO`**（5 定位/15 候选/`n_shape_ok=0`/`n_f2p=0`/`top1=NO_GO`，供给健康无合法形态补丁，与 r289 `thinking=enabled` 空文本根因同族）。
- 合并 r286 + r287 后，4 个既有 setup 上默认真仓链形成 **4/4 干净读数 = 3/4 自己 proven（`67fcf64`、`f5f5cd8`、`edb3346`）+ 1/4 干净零补丁证据（`af9c510`）**；r287 两例 `SUPPLY_FAILURE_NOT_COVERAGE_ZERO` 仅作历史供给波动留痕。B 显式通道 4 例 `AUTO_MERGE_PROVEN` 不追认，`ci_connected=false`，evolve 合成链/CI 生产端到端真修复仍 0；三真仓锚 `verify ok=true`，单 setup 不外推全称。报告 `V6-r290-补跑两setup默认链干净覆盖率-3of4自己proven-1of4零补丁证据-20261230.md` §0–§7；claim 77/77，X77 登记。

### 246. r291 B 显式通道那 4 例补跑（2026-12-30）

- 用户「继续，把 B 显式通道那 4 例也跑完」。以 r281–r284 同源 B 显式通道原流程（`b-repair --save-patches` → r279 独立等价 → `b-review --auto-decide --auto-merge`）对同样 4 个既有 setup 各跑一次，队列/备份/补丁隔离到 `/tmp/v6_r291_*`，不覆盖历史审阅队列；4 例量具自证均 `human=fail_to_pass / noop=not_f2p`，产品/判据/caliber/`81dd4c40`/r250 三锁零改。
- 首轮 **1/4 自己 `AUTO_MERGE_PROVEN`**：`more-itertools 67fcf64` 2665.2s、22/22 ok（429_hits=10 但退避成功）、4/15 f2p @ `L40`、`selected_true_fix=true`、r279 等价 4/4 `suspects=[]`、r282 `auto_rule approve` 4/0、r283 合入 619/1→620/0 `fail_to_pass` `origin=real_auto_fix`。其余 3 例（`attrs af9c510`、`boltons f5f5cd8`、`more-itertools edb3346`）撞智谱 HTTP 429 code1305 记 `SUPPLY_FAILURE_NOT_COVERAGE_ZERO`；原参数各补跑一次仍全部 429（有限退避即停），不记覆盖 0、不外推全称。
- 与 r290 对照属**下午供给窗口限流**而非通道能力退化：凌晨 00:24–02:02 默认链同 4 setup 为 4/4 干净读数且 0 次 429；B 显式通道历史累计 4 例 proven 归属不变、本轮隔离队列 1 例另计，evolve 合成链/CI 生产端到端真修复仍 0；三真仓锚 `verify ok=true`。另订正不进仓批跑脚本 `/tmp/v6_r291_batch.py` 对 `auto_decision.decision` / `auto_merge_result.merge` 的嵌套读取层级（真实合入已成功、仅日志聚合曾读浅一层）。报告 `V6-r291-B显式通道四例补跑-1of4自己proven-3of4智谱429供给中断-20261230.md` §0–§8；claim 78/78，X78 登记。

### 247. r292 B 显式通道遗留 3 例原参数补跑：三轮 429 持续限流，供给失败非覆盖 0（2026-12-30）

- 用户「继续，把 B 显式通道那 3 例也跑完」。承接 r291 §4/§8 遗留的 `attrs_af9c510` / `boltons_f5f5cd8` / `more-itertools_edb3346`，沿用 r291 完全相同命令与原参数（`b-repair --save-patches` → r279 独立等价 → `b-review --auto-decide --equivalence-from --auto-merge`），队列/备份/补丁隔离到 `/tmp/v6_r292_*`，每例恢复真仓基线锚；V6 产品/判据/caliber/`81dd4c40`/r250 三锁零改。
- 3/3 仍撞智谱 HTTP 429 code1305「请求模型超过访问频率上限」，CLI stdout 明确 `SUPPLY_FAILURE_NOT_COVERAGE_ZERO`（`attrs` 287.8s / 1 call / 7 次 429；`boltons` 334.6s / 2 calls / 9 次 429；`edb3346` 330.2s / 3 calls / 8 次 429），有限退避 8 次即停，不记覆盖 0、不外推全称。连同 r291 首轮与补跑已连续三轮 429 且本轮首调用即受限；对照 r290 凌晨同 4 setup 4/4 干净且 0 次 429，归因为账户级供给窗口限流而非 B 通道能力退化。
- 批跑聚合标签在 `--out` 未落盘时记 `SUPPLY_OR_RUNNER_FAIL_NO_OUT`，按 CLI 回执订正为 `SUPPLY_FAILURE_NOT_COVERAGE_ZERO`（仅 /tmp 脚本层读数，零产品改动）。两本账守恒：B 显式通道 r281–r284 历史 4 例 proven 不追认、r291 隔离队列 1 例另计、本轮 0 新增 proven；默认链 r286/r287/r290 的 3/4 proven + 1/4 干净零补丁证据不变；evolve 合成链/CI 生产端到端真修复仍 0；三真仓锚 `verify ok=true`。3 例干净覆盖率仍未知，须等配额回稳或经拍板换供给通道后同口径补跑。报告 `V6-r292-B显式通道3例原参数补跑-三轮429持续限流-供给失败非覆盖0-20261230.md` §0–§6；claim 79/79，X79 登记。

### 248. r293 智谱供给窗口有界等待 6 轮全 429：原参数补跑未启动，供给受限终态取证（2026-12-30）

- 用户「继续」（承接 r292 §6 遗留 3 例的干净覆盖率）。不改供给、不换模型、不动判据/caliber：对 `glm-4.5-flash` 端点做有界窗口探测（每 10 分钟 1 次最小请求、最多 6 轮 / 1 小时），仅 HTTP 200 才按 r291/r292 完全相同原参数启动补跑。
- 6/6 均 HTTP 429 `code 1305`「该模型当前访问量过大，请您稍后再试」（19:57–20:47，50m 01s），窗口未回稳 ⇒ **未启动 3 例批跑**（0 次 b-repair 调用、0 次新 proven），记 `SUPPLY_FAILURE_NOT_COVERAGE_ZERO`，3 例干净覆盖率仍未知。连同 r291/r292，限流已从下午持续到晚间近 6 小时；错误文案自 19:57 由「超过访问频率上限」转为「该模型当前访问量过大」，属模型侧持续繁忙/配额受限，非 B 通道能力退化、非覆盖 0。
- Vault 顶层键名普查仅 `ZHIPU_API_KEY`/`TAVILY_API_KEY` 两类服务凭据，无第二套 LLM key；本地 Ollama 曾 r272 0/15 且换供给会改动 B 通道口径，不擅自替换、须拍板。对照 r290 凌晨 00:24–02:02 同 4 setup 4/4 干净且 0 次 429，窗口有明显时段差，建议配额回稳窗口（优先凌晨）原参数补跑或经拍板另立异源取证。两本账守恒：B 显式历史 4 例 proven 不追认、r291 隔离队列 1 例另计、默认链 3/4 proven + 1/4 干净零补丁证据不变、evolve/CI 仍 0；三真仓锚 `verify ok=true`，产品/判据/caliber/`81dd4c40`/r250 三锁零改。报告 `V6-r293-智谱窗口有界等待6轮全429-原参数补跑未启动-供给受限终态取证-20261230.md` §0–§4；claim 80/80，X80 登记。

### 249. r294 V1 强项必迁三项全实现：114 精确撤回锚 + 噪声地板 0 + 三臂 1.0000/0.5000/0.0000（2026-12-31）

- 用户「全部实现」（承接三层迁移评审 §3 与逐行号实施计划；阶段 0 发现 B3 救回 15 条会使 r270 冻结 20 锚复算漂移 20 中 15 条，停下拍板后用户选「重冻结并救回」）。仅 `scripts/` + `tests/` 改动，落脚本层独立通道、不接默认链/CI；`aether/` 零改、`agent.py` `81dd4c40`、判据/caliber/r250 三锁与三真仓锚守恒。按规则 25 订正旧口径：撤回态由 X57 的 99/15/33 → **114/0/33**（33 条 `NON_WITHDRAWABLE` 一条未强凑）。
- **B3 撤回锚**：15 条 `UNVERIFIED_REPLAY` 逐条取证归因（10 汇总句式未识别 / 1 契约缺汇总行 / 3 动态值硬编码 / 1 真实哨兵误伤，无一条判据恒真），扩 `summary_rx` 并排除空汇总与 `❌ N 项失败：` 汇总行误计、补稳定关键词、W041 补汇总行、W126 换 `contract_caliber_test.py`；固定 114 全集为派生基准并确定性重冻结 r270 20 锚与 P2 随机 10 锚（零重叠）。隔离 worktree 串行真跑 **15/15 + 114/114 精确转红**，改前 99 条基线锚逐字 0 差异；新增 X1f–X1j/X6c 反证。
- **B1 噪声地板**：新增 `scripts/withdraw_noise_floor.py` + 契约；caliber 四键 `60610fbcebce7ebc/0/4/true`，20 冻结锚 × 4 次 = 80 读数；修正 `is_clean_reading` 误把全绿汇总（`24/24 passed`、`pass=56 fail=0`）当失败信号的量具口径错配，新增 N4b 反证；修正后两次独立真跑均 `noise_floor=0.0`（0/80）、事故版 `W001` 精确检红并逐字节还原、`compare_identical=true`。
- **B2 三臂数值参照点**：新增 `scripts/measurement_three_arm.py` + 契约，复用 r270 P1/P2/P3 与冻结 20 锚、权威全量读数带 HEAD 绑定；两次独立真跑逐位一致 `oracle 1.0000 (20/20) > partial 0.5000 (5/10) > null 0.0000`，`strict_order=true`、`consistency_ok=true`，不照抄 V1 的 `0.6194`、不外推其余锚。
- 两本账守恒：B 显式通道历史 4 例 proven 不追认、r291–r293 智谱 429 遗留 3 例干净覆盖率仍未知；默认链 3/4 proven + 1/4 干净零补丁证据不变；evolve 合成链/CI 生产端到端真修复仍 0。报告 `V6-r294-V1强项必迁三项全实现-114撤回锚噪声地板0三臂1of0.5of0-20261231.md` §0–§7；claim 81/81，X81 登记。

### 250. r295 B 显式通道 3 例窗口回稳后原参数补跑：单请求 200 但预算期 429 累积中断，供给失败非覆盖 0（2026-12-31）

- 用户「继续」（承接 r293 §4 等配额回稳后原参数补跑）。13:51 单次最小探测 `glm-4.5-flash` HTTP 200 / 9.6s，遂按 r291/r292 完全相同命令与原参数逐例补跑 `attrs_af9c510` / `boltons_f5f5cd8` / `more-itertools_edb3346`，队列/备份/补丁隔离 `/tmp/v6_r295_*`、每例恢复真仓锚；V6 产品/判据/caliber/`81dd4c40`/r250 三锁与 r294 的 114/0/33 撤回态账零改。
- **3/3 仍在 `b-repair` 阶段撞智谱 HTTP 429 code1305「该模型当前访问量过大」**，CLI stdout 明确 `SUPPLY_FAILURE_NOT_COVERAGE_ZERO`（`origin=r275_b_external_candidate`），均未产出 `--out`，未进入 r279 等价验真与 `b-review` 审阅/合入；有限退避即停，不记覆盖 0。`attrs` 2934.1s / 18 calls / 17 ok / 35 次 429；`boltons` 419.1s / 4 / 3 / 13；`edb3346` 298.9s / 1 / 0 / 7（批跑聚合标签 `SUPPLY_OR_RUNNER_FAIL_NO_OUT` 按 CLI 真值订正，仅 /tmp 脚本层）。
- 定量归因：与 r291–r293「首调用即受限」不同，`attrs` 实际成功 17/18 调用后累积触发 429 耗尽退避，共 20 ok / 55 次 429 ⇒ **最小探测 200 ≠ 能支撑完整 b-repair 多调用预算**，为按量/时段波动的账户级限流，非端点永久封禁、非 B 通道能力退化；最小探测过闸只是启动批跑的必要非充分条件。两本账守恒：B 显式历史 4 例 proven 不追认、r291 隔离 1 例另计、本轮 0 新增 proven；默认链 3/4 proven + 1/4 干净零补丁证据不变；evolve/CI 生产端到端真修复仍 0；三真仓锚 `verify ok=true`。3 例干净覆盖率仍未知，须在配额充裕窗口（对照 r290 凌晨 4/4 干净 0 次 429）原参数补跑，或经拍板另立异源取证账。报告 `V6-r295-B显式通道3例窗口回稳后原参数补跑-单请求200但预算期429累积中断-供给失败非覆盖0-20261231.md` §0–§7；claim 82/82，X82 登记。

### 251. r296 B 真实请求形态 8 连发预算可行性探测：1/8 成功、预算准入失败、未启批跑（2026-12-31）

- 用户「继续」（承接 r295 §3「最小探测 200 ≠ 能支撑完整 b-repair 多调用预算」）。按 `retry-path-diversity-pattern` 先钉死准入规则：**8 次连续真实请求形态（glm-4.5-flash / thinking=enabled / max_tokens=4096 / temperature=0，同 B 通道 patch prompt 参数形态、间隔 1s）须 8/8 HTTP 200 才启动遗留 3 例批跑；任一 429 即预算准入失败、整批不启动**。只读探测 `/tmp/v6_r296_budget_probe.py`，不产补丁、不碰真仓/产品/判据/caliber/`81dd4c40`/r250 三锁与 r294 114/0/33 撤回态账；密钥仅 Vault 内存读。
- 读数 `ts=2026-12-31T15:54:42+0800`、28s：**7/8 HTTP 429 `code 1305`「该模型当前访问量过大，请您稍后再试」（0.2–0.3s 速败），仅 #8 HTTP 200（20.0s、`finish_reason=stop`、`content_len=2115`、`reasoning_len=733`、`total_tokens=682`）**，`budget_window_ok=false` ⇒ 预算准入失败，**未启动 r291/r292/r295 原参数 3 例批跑**（0 次 `b-repair` 调用、0 次新 proven），记 `SUPPLY_FAILURE_NOT_COVERAGE_ZERO`；`attrs_af9c510` / `boltons_f5f5cd8` / `more-itertools_edb3346` 干净覆盖率仍未知，不外推、不折算覆盖 0。
- 与 r295 对照明确失败路径已分化：r295 单请求 ping（`max_tokens=16`）200 后启批跑、在预算期累积 429（20 ok / 55 次 429）中断；r296 用真实形态 8 连发在准入前即以 1/8（12.5%）暴露限流，证实最小 ping 200 不是真实形态准入的有效代理、限流与请求形态/连续调用密度相关。后续须在配额充裕窗口（对照 r290 凌晨 4/4 干净 0 次 429）按原参数补跑，或经拍板另立异源取证账；不换供给、不无限重试、不动尺子。
- 两本账守恒：B 显式历史 4 例 proven 不追认、r291 隔离 1 例另计、本轮 0 新增 proven；默认链 3/4 proven + 1/4 干净零补丁证据不变；evolve 合成链/CI 生产端到端真修复仍 0；三真仓锚 `verify ok=true`、`agent.py` `81dd4c40`。报告 `V6-r296-B真实请求形态8连发预算可行性探测-1of8成功预算准入失败-未启批跑-20261231.md` §0–§6；claim 83/83，X83 登记。

### 252. r297 真实形态 8 连发复测：4/8 成功、配额回稳但仍未过 8/8 准入闸，未启批跑；顺带订正重冻结注释（2026-12-31）

- 用户「继续」（承接 r296 §5 配额回稳窗口开口）。沿用 r296 **完全相同准入规则与真实请求形态**（`glm-4.5-flash` / `thinking=enabled` / `max_tokens=4096` / `temperature=0`，间隔 1s，8/8 HTTP 200 才启动遗留 3 例原参数批跑、任一 429 即准入失败整批不启）；只读探测 `/tmp/v6_r297_budget_probe.py`，不产补丁、不碰真仓/产品/判据/caliber/`81dd4c40`/r250 三锁与 r294 114/0/33 撤回态账；密钥仅 Vault 内存读。
- 读数 `ts=2026-12-31T21:00:35+0800`、118s：**4/8 HTTP 200（#1 19.6s、#2 24.8s、#3 31.1s、#7 34.5s，均 `finish_reason=stop`、`content_len≈2108–2173`、`total_tokens≈682–691`）、4/8 HTTP 429 `code 1305`（#4–#6、#8，0.2–0.3s 速败）**，`budget_window_ok=false` ⇒ 按预设规则**未启动 r291/r292/r295 原参数 3 例批跑**（0 次 `b-repair` 调用、0 次新 proven），记 `SUPPLY_FAILURE_NOT_COVERAGE_ZERO`；`attrs_af9c510` / `boltons_f5f5cd8` / `more-itertools_edb3346` 干净覆盖率仍未知，不折算覆盖 0。
- 定量趋势（仅同一探测形态下两次读数，不外推）：r296 15:54 `1/8`（12.5%）→ r297 21:00 `4/8`（50%），账户级限流确有明显时段回稳，且出现连续 3 次 200 的短窗口；但后段仍反复 429，无法保证单 setup 上限 18 calls 的完整 b-repair 预算，故准入闸不放行。规则 74/199 守界：0 次 `b-repair` 调用，不对遗留 3 例或 B 通道能力下结论；不擅改准入闸、不换供给、不再自动重试，后续须等配额充分充裕窗口或经用户拍板另立异源取证账/调整准入策略。
- 顺带订正查缺补漏发现的纯注释残留：`scripts/probe_consistency.py` docstring 示例路径（r270→r294 权威读数）与 `:55` 冻结清单说明（旧「93 条步长 5」→现行「114 全集内其余 108 条步长 6 取 18 + P2 步长 9 取 10、零重叠」）；**零逻辑/判据/caliber 改动**，`--static` 与三个 B1/B2/B3 契约复验全绿。
- 两本账守恒：B 显式历史 4 例 proven 不追认、r291 隔离 1 例另计；默认链 3/4 proven + 1/4 干净零补丁证据不变；evolve 合成链/CI 生产端到端真修复仍 0；三真仓锚 `verify ok=true`、`agent.py` `81dd4c40`。报告 `V6-r297-真实形态8连发4of8成功配额回稳但仍未过8of8准入闸-未启批跑-20261231.md` §0–§7；claim 84/84，X84 登记。

### 253. r298 立异源取证账（不等智谱配额）：本地 Ollama qwen2.5:14b 首轮 3 例，1/3 干净覆盖、2/3 超时供给失败非覆盖 0（2026-12-31）

- 用户拍板「先立异源取证账，别等配额」。盘点本机凭据：Vault 仅 `ZHIPU_API_KEY`/`TAVILY_API_KEY`、无第二套云端 LLM key；Ollama 本机 4 模型（`qwen2.5:14b`/`qwen2.5:7b`/`Qwen3.5-4B:latest`/`nomic-embed-text`）。故异源账 `ALT_SOURCE_OLLAMA_QWEN25_14B` 以本地 `qwen2.5:14b` 为供给，经 loopback-only OpenAI 兼容桥 `/tmp/v6_r298_ollama_bridge.py`（`127.0.0.1:18765`→`11434/api/chat`，无密钥、不落盘）复用 `b-repair` 既有 `--base-url`/`--model` 入口；**零产品/判据/caliber/`81dd4c40`/r250 三锁与 r294 114/0/33 改动**，不接默认链/CI/evolve。
- **分账契约**：与 B 显式智谱通道严格分开——`origin` 恒 `r275_b_external_candidate` 不升 `real_auto_fix`、`auto_merge_disabled=True`（禁用 `--auto-merge`、不备份合入、不追认 B 通道历史 4 例 proven 与 3 例遗留）、产物/审阅队列隔离 `/tmp/v6_r298_alt_*`；判据复用 r246 同源 `_classify_pair` + 外部 pytest、r279 `verify_patch_equivalence.py`、r281/282 `b-review --auto-decide --equivalence-from` 全部零改；每例恢复真仓基线锚。
- 前置量具自证：bridge `/health` 200、真实请求形态（`max_tokens=4096`、`temperature=0.7`、`thinking=enabled`）200 / 23.2s / `finish_reason=stop` / 450B diff 输出，0 次限流。
- 首轮 3 例逐字读数（`n_locations=5, m_per_location=3, temperature=0.7` 与 B 通道同参数，仅换供给）：
  - `attrs_af9c510`：**干净覆盖 `coverage=true`、`n_shape_ok=15/15`、`n_candidates=15`、`n_differential_positive=2`、`n_f2p=2`（`f2p_indices=[0,1]`）、`top1_verdict=fail_to_pass`、`top1_location=L02`、`selected_true_fix=true`**；21 calls / 21 ok / 0 次 429 / 351.4s。**这是本地异源正面覆盖读数**，推翻「本地模型覆盖 0」的跨 setup 外推（r272 仅单 setup 0/15、规则 199 不外推）。r279 等价验真量具自身不健康：`ref_run.collect_err=True`（`n_error=60`），15/15 候选 `collect_error_in_equivalence_run` ⇒ `n_behavioral_match=0`、`suspects=[]` 属量具收集失败**非候选全错**；`b-review` 自动规则 `reject`（`NO_CANDIDATE_PASSED_ALL_GATES`，0 approve / 15 reject、零 LLM），按设计不合入、不升 origin。
  - `boltons_f5f5cd8`：12 calls / 11 ok / 1 次非 429 `LLM TimeoutError: timed out`（`B_CANDIDATE_PROFILE.timeout=300s`）⇒ `SUPPLY_FAILURE_NOT_COVERAGE_ZERO`，干净覆盖仍未知，不折算覆盖 0。
  - `more-itertools_edb3346`：1 call / 0 ok / 1 次非 429 `LLM TimeoutError: timed out` ⇒ `SUPPLY_FAILURE_NOT_COVERAGE_ZERO`，干净覆盖仍未知，不折算覆盖 0。
- 口径边界：本账 1/3 干净覆盖正面 + 2/3 本地单次 300s 超时供给失败，只对这 3 个既有 setup 与 `qwen2.5:14b` 本轮窗口；`attrs` 的 f2p 覆盖不等于可合入修复（等价门量具 `collect_err` 未获健康读数，已如实记账）；不把异源结果并入 B 显式智谱账或默认真仓链，evolve/CI 生产端到端真修复仍 0。后续账内开口须拍板：① 换更快本地模型臂（7B/4B）或抬单次 timeout 避开超时；② 修 `verify_patch_equivalence.py` 在 attrs 全测试套件的 `collect_err`（量具侧，非判据）；③ 维持纯取证不合入。报告 `V6-r298-异源取证账立项与本地Ollama首轮取证-1of3覆盖2of3超时供给失败-不合入不升origin-20261231.md` §0–§8；claim 85/85，X85 登记。

### 254. r299 异源账①②一起做：量具严格 parser 修 `collect_err` 假阳 + 换 7B 快臂 3/3 干净读数（不合入不升 origin）（2027-01-01）

- 用户拍板「①②一起做，修 `verify_patch_equivalence.py`」。**② 量具侧修法**（仅 `scripts/verify_patch_equivalence.py` + `tests/contract_patch_equivalence_test.py`，判据/`_parse_pytest`/`_classify_pair`/caliber/`81dd4c40`/r250 三锁/r294 `114/0/33` 零改）：真因是 r246 `_parse_pytest` 用裸子串 `No module named`/`ModuleNotFoundError`/`ImportError` 判 `collect_err`，而 attrs 全套 pytest 输出里 `SKIPPED [1] ... could not import 'cloudpickle': No module named 'cloudpickle'` 触发假阳（实际 `5 failed, 1207 passed, 6 skipped, 1 xfailed, 60 errors in 5.39s` 已跑完，60 errors 是 `--noconftest` 屏蔽 `tests/conftest.py` 致 `slots` fixture 缺失）。新增 `parse_equivalence_run` + `_run_suite`（与 `_run_pytest` 同 env/timeout/suite，仅以最终汇总行计数、`ERROR collecting` 行与 pytest 收集/用法码严格判 `collect_err`），`compare_runs` 不变；契约新增 P1–P5 反证（SKIPPED import 词不误判 / 跑完等价候选能判 match / 真 `ERROR collecting` 与无汇总行错误码仍 fail-closed / 判据脚本零改）。
- **② 实证 A/B**：用 r298 attrs 同一 15 份补丁集复跑，修前 `ref_run.collect_err=True` 致 15/15 `unverified`、`n_behavioral_match=0`，修后 `collect_err=False`（`1207 passed/5 failed/60 errors`）、`n_behavioral_match=4/15`（含 rank1/2 两个 `fail_to_pass` 等价）、`suspects=[]`、`rows_unchanged=True`。
- **① 换臂取证**：本地同形态探测 `qwen2.5:7b` 9.5s、`Qwen3.5-4B:latest` 360s 超时 ⇒ 选 `qwen2.5:7b`（不改产品 `B_CANDIDATE_PROFILE.timeout=300s`）。新异源账 `ALT_SOURCE_OLLAMA_QWEN25_7B` 经同一 loopback 桥、同样禁用 `--auto-merge`、不升 `real_auto_fix`、产物隔离 `/tmp/v6_r299_alt_*`；3 例全部干净跑完（0 次 300s 超时、0 次 429，共 61 calls/61 ok）：
  - `attrs_af9c510`：`coverage=false`（`n_shape_ok=13/15`、`n_f2p=0`），21 calls/311.3s；等价 5/13 match、`suspects=[]`；审阅 `reject`。对比 r298 14B `coverage=true`（`n_f2p=2`）⇒ 换臂后质量下降，单臂读数不外推（规则 115/199）。
  - `boltons_f5f5cd8`：`coverage=false`（`n_shape_ok=13/15`、`n_f2p=0`），20 calls/278.2s；等价 13/13 match、`suspects=[]`；审阅 `reject`。由 r298 14B `SUPPLY_FAILURE_NOT_COVERAGE_ZERO` 转为**干净零覆盖读数**。
  - `more-itertools_edb3346`：**`coverage=true`、`n_shape_ok=12/15`、`n_differential_positive=1`、`n_f2p=1`、`f2p_indices=[0]`、`top1_verdict=fail_to_pass`、`top1_location=L73`、`selected_true_fix=true`**，20 calls/852.3s；等价 7/12 match、`suspects=[]`；审阅 `approve`（`AUTO_POLICY_PASS:n_approved=1/n_rejected=11`），按异源账设计 `auto_merge_disabled=True` ⇒ **不合入、不升 origin、不追认 B 显式智谱历史 4 例 proven**。
- 多账守恒：B 显式智谱通道历史 4 例 proven 不追认、3 例遗留干净覆盖仍未知；默认真仓链 3/4 自己 proven + 1/4 干净零补丁证据不变；evolve/CI 生产端到端真修复仍 0；三真仓锚 `verify ok=true`、`agent.py` `81dd4c40`。报告 `V6-r299-量具收集错假阳修复与7B快臂异源取证-3of3干净读数-不合入不升origin-20270101.md` §0–§8；claim 86/86，X86 登记。

### 255. r300 异源账 14B 心跳保活臂复核 `attrs` 覆盖：3/3 f2p + 健康等价 + 自动审阅 approve（不合入不升 origin）（2027-01-01）

- 目的：按 r299 §6 开口 2，用健康量具复核 r298 唯一 14B 覆盖正面读数是否可复现（规则 115「单次读数≠结构必然」），不追求刷正收益。仅 `/tmp` 侧新增 loopback-only 心跳桥 `/tmp/v6_r300_ollama_bridge.py`（18766，等待 Ollama 期间每 30s 发 1 个 JSON 合法空白空格作为 chunked 心跳，重置客户端 300s socket 读超时）；**零产品/判据/caliber/`81dd4c40`/r250 三锁改动**，模型 `qwen2.5:14b`、提示、`max_tokens=4096`、`temperature=0.7`、预算与 B 显式通道原参数全不变。桥自证 `/health` 200、真实形态 200 / 11.9s / finish=stop。
- 新异源子账 `ALT_SOURCE_OLLAMA_QWEN25_14B_HB`（与 B 显式智谱账、r298/r299 异源子账严格分开）：`attrs_af9c510` 20 calls / 20 ok / 0 次 300s Timeout / 0 次 429 / 691.1s，`coverage=true`、`n_shape_ok=15/15`、`n_differential_positive=3`、`n_f2p=3`、`f2p_indices=[0,1,2]`、`top1_verdict=fail_to_pass`、`top1_location=L02`、`selected_true_fix=true`；对比 r298 14B `n_f2p=2` 与 r299 7B `n_f2p=0`，证明覆盖可复现且单臂读数不外推。
- 健康等价验真（复用 r299 严格 parser）：`ref_run.collect_err=False`（`5 failed, 1207 passed, 6 skipped, 1 xfailed, 60 errors in 6.19s`），`n_behavioral_match=3/15`（rank 1/2/3 三个 `fail_to_pass` 全 `behavioral_match=true`、`extra_failures=0`、`same_suite_counts_match`），`suspects=[]`、`rows_unchanged=True`、`verdict_is_judgment=False`；`b-review --auto-decide` 自动 `approve`（`AUTO_POLICY_PASS:n_approved=3/n_rejected=12`、`llm_used=false`）。按异源账设计 `auto_merge_disabled=True` ⇒ **不合入、不升 `real_auto_fix`、不接默认链/CI/evolve、不追认 B 显式智谱历史 proven**。
- 判据层同族风险只读取证：`scripts/verify_real_test_pair.py:103-104` `_parse_pytest` 仍有裸子串 `collect_err` 判据语义；核查 r285 三仓真跑对拍产物仅 attrs item 7 `rc=2 / n_pass=0` 真收集失败，未见 SKIPPED 行假阳。该行属判据层（`W100` 撤回锚钉死相邻分支），不自动扩散、不擅改；若后续需严格化须单独拍板。
- 多账守恒：B 显式智谱 4 例 proven 不追认、3 例遗留干净覆盖仍未知；默认真仓链 3/4 自 proven + 1/4 干净零补丁证据；evolve/CI 生产端到端真修复仍 0；三真仓锚 `verify ok=true`、`agent.py` `81dd4c40`。报告 `V6-r300-14B心跳保活臂复核attrs覆盖-3of3f2p健康等价自动审阅approve-不合入不升origin-20270101.md` §0–§8；claim 87/87，X87 登记。

### 256. r302 14B 预启心跳修传输层：异源账另 2 例干净覆盖，补齐 3/3 对照（不合入不升 origin）（2027-01-02）

- r301 根因与换路径：r301 沿用 r300「响应后才发心跳」的桥补跑另 2 例，`boltons_f5f5cd8` 12 calls/11 ok/1 次 300s `LLM TimeoutError`、`more-itertools_edb3346` 1 call/0 ok 撞 Ollama HTTP 503「server is shutting down」，均记 `SUPPLY_FAILURE_NOT_COVERAGE_ZERO`、覆盖仍未知。根因实测：r300 桥先阻塞等 Ollama 完整响应才发 200/chunked 心跳，单次生成 >300s 时客户端 `urllib(timeout=300)` 在等响应头阶段即超时，心跳尚未启动；Ollama 中途停服致 503（现已恢复）。故仅 `/tmp` 新增响应前预启心跳桥 `/tmp/v6_r302_ollama_bridge.py`（18767，先发 200+chunked 与 30s JSON 合法空格心跳，再并发请求 Ollama 3600s），**零产品/判据/caliber/`81dd4c40`/r250 三锁改动**。自证：328.5s（>300s）真实 14B 请求 HTTP 200、finish=stop、期间发出 10 次心跳，直接反证 r301 超时根因；同参数在 r300 桥必然 300s 超时。
- 新异源子账 `ALT_SOURCE_OLLAMA_QWEN25_14B_HB2`（与 B 显式智谱账、r298/r299/r300 子账严格分开）：`boltons_f5f5cd8` 20 calls/20 ok/0×300s Timeout/0×429/626.1s，`coverage=true`、`n_shape_ok=15/15`、`n_differential_positive=5`、`n_f2p=5`、`f2p_indices=[0,1,2,3,4]`、`top1_verdict=fail_to_pass`@L58、`selected_true_fix=true`，等价 `ref_run.collect_err=False`（484 passed in 1.88s）、`n_behavioral_match=13/15`、`suspects=[]`，`b-review` 自动 `approve`（5/15）；`more-itertools_edb3346` 20 calls/20 ok/0×Timeout/0×429/1543.7s，`coverage=true`、`n_shape_ok=15/15`、`n_differential_positive=2`、`n_f2p=2`、`f2p_indices=[0,1]`、`top1_verdict=fail_to_pass`@L73、`selected_true_fix=true`，等价健康（715 passed, 19896 subtests passed in 7.56s）、`n_behavioral_match=5/15`、`suspects=[]`，自动 `approve`（2/15）。合并 r300 `attrs_af9c510` ⇒ 14B 心跳系列 **3/3 干净覆盖 + 3/3 approve + 0 超时/429**；仅对这 3 个既有 setup 与本轮本地供给有效，不外推模型能力或结构必然（规则 115/199）。
- 分账守恒：`auto_merge_disabled=True` ⇒ 不合入、不升 `real_auto_fix`、不接默认链/CI/evolve、不追认 B 显式智谱历史 4 例 proven；B 显式智谱 3 例遗留干净覆盖仍未知，默认真仓链 3/4 自 proven + 1/4 干净零补丁证据；evolve/CI 生产端到端真修复仍 0；三真仓锚 `verify ok=true`、`agent.py` `81dd4c40`。报告 `V6-r302-14B预启心跳修传输层-另2例干净覆盖补齐3of3对照-不合入不升origin-20270102.md` §0–§8；claim 88/88，X88 登记。

### 257. r303 14B 心跳臂扩样 r276 其余 6 真 bug：异源账 9/9 全样本对照，跨供给覆盖集合完全一致（不合入不升 origin）（2027-01-02）

- 扩样与换路径：在已自证的 14B 预启心跳桥（`/tmp/v6_r302_ollama_bridge.py` 18767）上，用同参数（5 互异位置 × M=3、20 calls/setup、`auto_merge_disabled=True`）跑 r276 尚未测的 6 真 bug；`more-itertools_d992be0` 首跑因 setup 测试文件误填 `tests/test_recipes.py` 触 `RULER_UNHEALTHY_NOT_COVERAGE`（human=not_f2p noop=not_f2p，0 LLM 调用），按真值 `git show --stat d992be0` 订正为 `tests/test_more.py` 后单独补跑获干净读数，不重走同路径、不折算覆盖 0。子账 `ALT_SOURCE_OLLAMA_QWEN25_14B_HB2_EXPAND` / `..._FIXSETUP`，零产品/判据/caliber/`81dd4c40`/r250 三锁改动。
- 逐例读数（合并 r300/r302 三例）：`boltons_4e5faa3` 0/15（15 shape、0 f2p、等价 14/15、reject）；`boltons_1cdc0e9` 0/15（11 shape、0 f2p、6/11、reject）；`more-itertools_def2dab` 0/15（14 shape、0 f2p、14/14、reject）；`more-itertools_d992be0` 0/15（14 shape、0 f2p、8/14、reject）；`boltons_f5f5cd8` 5 f2p（15/15 shape、top1 fail_to_pass@L58、13/15、approve）；`attrs_af9c510` 3 f2p（15/15、@L02、3/15、approve）；`more-itertools_67fcf64` 6 f2p（15/15、@L40、15/15、approve）；`more-itertools_edb3346` 2 f2p（15/15、@L73、5/15、approve）；`more-itertools_f51a53b` 3 f2p（15/15、@L49、13/15、approve）。**9/9 干净读数、180/180 calls ok、0×429、0×300s Timeout、9/9 等价量具健康（`collect_err=False`、`suspects=[]`、`rows_unchanged=True`）**。
- 跨供给对照结论：异源 14B 心跳臂与 B 显式智谱通道 r276 在同一 9 真 bug 上的**覆盖集合完全一致（5/9 覆盖 + 4/4 零覆盖逐例相同）**；异源臂 19 条 f2p（vs 智谱 14/132），5/5 `top1=fail_to_pass` 且 `selected_true_fix=true`、5/5 自动 `approve`（`llm_used=false`）。仅对这 9 个既有 setup、两条供给与本轮窗口成立，不外推模型能力序或结构必然（规则 115/199/240）。
- 分账守恒：`auto_merge_disabled=True` ⇒ 不合入、不升 `real_auto_fix`、不接默认链/CI/evolve、不追认 B 显式智谱历史 4 例 proven；B 显式智谱 3 例遗留干净覆盖仍未知，默认真仓链 3/4 自 proven + 1/4 干净零补丁证据；evolve/CI 生产端到端真修复仍 0；三真仓锚 `verify ok=true`、`agent.py` `81dd4c40`。报告 `V6-r303-14B心跳臂扩样9真bug全样本对照-跨供给覆盖集合5of9完全一致-不合入不升origin-20270102.md` §0–§8；claim 89/89，X89 登记。

### 258. r304 异源臂原参数重复性复核：2/2 覆盖复现但 f2p 计数有漂移，①②③ 全维持（不合入不升 origin）（2027-01-02）

- 用户拍板「①②③都维持，继续」：维持异源账纯取证不合入、不另立独立合入通道、r299 严格 parser 不改判据层 `_parse_pytest`（`verify_real_test_pair.py:103` 裸子串仍只读取证）。零产品/判据/caliber/`81dd4c40`/r250 三锁改动。
- 智谱配额只读取证：`/tmp/v6_r304_zhipu_probe.py` 按 B 真实形态 3 连发得 `1×200`（20.4s）/ `2×429 code1305`，未达 r296 8/8 窗口准入与单 setup ~20 calls 预算，账② 3 遗留例干净覆盖仍未知，不折算覆盖 0。
- 按规则 115「单次读数≠结构必然」，在 14B 预启心跳桥 18767 上同参数独立重跑 2 例（`attrs_af9c510` 与 `more-itertools_67fcf64`），新子账 `ALT_SOURCE_OLLAMA_QWEN25_14B_HB2_REPEAT`，`auto_merge_disabled=True`：**40/40 calls ok、0×429、0×300s Timeout、2/2 等价量具健康（`suspects=[]`、`rows_unchanged=True`、`verdict_is_judgment=False`）、2/2 `coverage=true`、2/2 top1=`fail_to_pass` 且 `selected_true_fix=true`、2/2 自动 `approve`（`llm_used=false`）**；但 `attrs_af9c510` `n_f2p=2 [0,1]`（原 r300/r303 `3 [0,1,2]`，等价 3/15 不变），`more-itertools_67fcf64` `n_f2p=6 [0..5]` 与 r303 逐项一致（等价 15/15）。⇒ 覆盖/top1 在这 2 例复现，**精确 f2p 条数不可当稳定量**，不外推其余 7 例或结构必然（规则 115/199/240）。
- 证据卫生：r304 批跑脚本继承 r303 的 f-string 输出文件名致 2 例 `/tmp/v6_r303_alt_*.json` 被覆盖；r303 权威读数完整保存在 README §257、r303 报告、`/tmp/v6_r303_alt_batch.jsonl` 与 `/tmp/v6_r303_alt_review_queue.json`，r304 产物另存 `/tmp/v6_r304_alt_*.json`；V6 仓与三真仓零受影响。
- 分账守恒：不合入、不升 `real_auto_fix`、不接默认链/CI/evolve、不追认 B 显式智谱历史 4 例 proven；四本账与 r294 `114/0/33` 撤回态账零改；evolve/CI 生产端到端真修复仍 0；三真仓锚 `verify ok=true`、`agent.py` `81dd4c40`。报告 `V6-r304-异源臂原参数重复性复核-2of2覆盖复现但f2p计数有漂移-①②③维持不合入-20270102.md` §0–§8；claim 90/90，X90 登记。
