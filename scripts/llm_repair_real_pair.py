#!/usr/bin/env python3
"""r248（用户拍板：独立脚本 + 脚本层取证 + 一次做多样本）：LLM 候选生成器。

⛔ 定位（口径②）：**换候选生成器**——LLM 生成真仓 bug commit 的修复补丁，
   复用 r246 外部 pytest 闸裁定 fail→pass。归属恒 `llm_search_on_real_pair`，
   不升 `real_auto_fix`、不叫「V6 自动修复」、不报生产端到端收益、不接 evolve
   默认链、不碰产品 aether/、不放宽 spec_extract 形态门。

⛔ 为什么独立脚本（不接 r179 generate-f2p）：r179 是**判据生成器**（产出测试，
   origin=llm_generated，内嵌 runner 吃 dict，与真仓 pytest 不兼容，r243 已证），
   本脚本是**修复生成器**（产出源码补丁）；两者正交。对称 r242/r246 脚本层落地。

⛔ 判据同源：全部 import `verify_real_test_pair` 的 _export_tree/_run_pytest/
   _classify_pair/_env_extra_for（skill 契约⑥，不另写判据）。测试文件恒取自真实
   commit（git show <sha>:<test>），LLM 只改源码片段 ⇒ 尺子不被被测者改写（契约①）。

用法（单样本）：
    python3 scripts/llm_repair_real_pair.py --repo /tmp/realrepo/boltons \
      --sha f5f5cd8 --src boltons/iterutils.py --test tests/test_iterutils.py \
      --runner "/abs/python -m pytest" --out /tmp/llmrepair_f5f5cd8.json
用法（多样本 manifest，JSON list of {repo,sha,src,test}）：
    python3 scripts/llm_repair_real_pair.py --manifest /tmp/samples.json \
      --runner "/abs/python -m pytest" --out /tmp/llmrepair_batch.json

provider 由 --model 构造 OllamaProvider；契约测试注入 StubProvider 不真调 LLM。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


#: ⛔ 同源 import r246 判据（不复制、不重写）
vrp = _load("vrp_llmrepair", "scripts/verify_real_test_pair.py")
_export_tree = vrp._export_tree
_run_pytest = vrp._run_pytest
_classify_pair = vrp._classify_pair
_env_extra_for = vrp._env_extra_for

ORIGIN = "llm_search_on_real_pair"          # ⛔ 硬编码，不可升 real_auto_fix
FORBIDDEN_ORIGINS = ("real_auto_fix", "synthetic", "human")
SYSTEM = "你是资深 Python 工程师。只输出修复后的 Python 代码，不输出解释、markdown 或代码块标记。"


def git(repo: Path, *args: str) -> str:
    import subprocess
    p = subprocess.run(["git", "-C", str(repo), *args],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {p.stderr[:200]}")
    return p.stdout


def is_merge(repo: Path, sha: str) -> bool:
    return len(git(repo, "show", "-s", "--format=%P", sha).strip().split()) > 1


def issue_of(repo: Path, sha: str) -> str:
    """真实 commit message（人类 issue，不泄漏 fix diff）。merge 无描述 ⇒ 空。"""
    return git(repo, "show", "-s", "--format=%B", sha).strip()


def locate_target(bug_src: str, fix_src: str, sha_src_hint: str = "") -> str:
    """从 bug/fix 首个差异行向上找最近的 def/class，返回其完整定义片段。

    ⛔ 保守：定位不到（差异在模块级/多函数）⇒ 返回空串，调用方标记片段不可用
       （归位从宽、判据从严：不伪造片段、不外推边界外形态）。
    """
    bl, fl = bug_src.splitlines(), fix_src.splitlines()
    idx = -1
    for i in range(min(len(bl), len(fl))):
        if bl[i] != fl[i]:
            idx = i
            break
    if idx < 0:
        return ""
    # 从差异行向上找最近的 def/class 定义行（含 async def）
    pat = re.compile(r"^(\s*)(?:async\s+)?(def|class)\s+\w+")
    start = -1
    for j in range(idx, -1, -1):
        if pat.match(bl[j]):
            start = j
            break
    if start < 0:
        return ""
    # 向下找同缩进或更浅的非空非注释行 = 定义结束
    indent = len(bl[start]) - len(bl[start].lstrip())
    end = len(bl)
    for j in range(start + 1, len(bl)):
        line = bl[j]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        cur = len(line) - len(line.lstrip())
        if cur <= indent:
            end = j
            break
    snippet = "\n".join(bl[start:end])
    return snippet if ("def " in snippet or "class " in snippet) else ""


def build_prompt(issue: str, snippet: str) -> str:
    return f"""下面是一个 Python 函数/类定义，存在一个 bug。请修复它。

=== issue 描述 ===
{issue}

=== 有 bug 的代码片段 ===
{snippet}

只输出修复后的完整代码片段（从 def/class 行到该定义末尾），其余逐字保持不变。
不要输出解释、markdown 或代码块标记。"""


def _pass_at_k(trials: List[Dict[str, Any]]) -> Tuple[bool, int]:
    """r255 pass@k 聚合纯函数：任一 trial fail_to_pass 即命中。

    ⛔ 判据同源：只认 r246 `_classify_pair` 产出的 verdict 字面量
    `fail_to_pass`；不另写判据、不认 GO/NO_GO 等派生态。契约 R 组可独立
    反证（合成事故版令其恒真/恒假须转红）。
    """
    for i, t in enumerate(trials):
        if t.get("verdict") == "fail_to_pass":
            return True, i
    return False, -1


def repair_one(repo: Path, sha: str, src: str, test: str, runner: str,
               provider: Any, *, timeout_s: float = 300.0,
               n_samples: int = 1, temperature: float = 0.0) -> Dict[str, Any]:
    """单样本：取真仓 → LLM 生成 → 同源判据对拍 → verdict（含反证）。

    r255 参数化：n_samples>1 时同一 prompt 采样 k 次，各自独立过同源判据，
    命中任一即 pass@k=真（正对照/noop 反证只跑一次，尺子不变）。默认
    n_samples=1/temperature=0 与 r248 基线逐字段一致（基线臂可复现）。
    """
    rec: Dict[str, Any] = {"repo": str(repo), "sha": sha, "src": src,
                           "test": test, "origin": ORIGIN,
                           "claim": "LLM生成补丁+外部pytest闸裁定；非V6自动修复；不报生产收益"}
    try:
        if is_merge(repo, sha):
            rec.update(verdict="unavailable", reason="merge_commit_no_issue")
            return rec
        bug_src = git(repo, "show", f"{sha}^:{src}")
        fix_src = git(repo, "show", f"{sha}:{src}")
        test_src = git(repo, "show", f"{sha}:{test}")     # ⛔ 尺子：真实测试，LLM 永不碰
        issue = issue_of(repo, sha)
        if not issue:
            rec.update(verdict="unavailable", reason="no_issue_description")
            return rec
        snippet = locate_target(bug_src, fix_src)
        rec["snippet_lines"] = len(snippet.splitlines()) if snippet else 0
        if not snippet:
            rec.update(verdict="unavailable", reason="target_unlocalized")
            return rec
    except Exception as exc:                                # noqa: BLE001
        rec.update(verdict="unavailable", reason="source_error:" + type(exc).__name__)
        return rec

    # ① LLM 供给（异常显式记账，不静默吞）
    # r255: n_samples>1 多采样；温度由参数给（基线 0 保持逐字一致）
    n = max(1, int(n_samples))
    outs: List[str] = []
    try:
        for _i in range(n):
            outs.append(provider.complete(build_prompt(issue, snippet),
                        system=SYSTEM, max_tokens=1200, temperature=temperature))
    except Exception as exc:                                # noqa: BLE001
        rec.update(verdict="NO_GO", reason="llm_supply_failed:" + type(exc).__name__,
                   llm_supply_error=str(exc)[:200])
        return rec
    rec["llm_chars"] = len(outs[0])
    rec["n_samples"] = n
    rec["temperature"] = temperature

    # ② 逐采样 fail-closed 形态校验 + ③ 同源判据（各自独立，取 pass@k）
    trials: List[Dict[str, Any]] = []
    for out in outs:
        t: Dict[str, Any] = {}
        shape_ok = ("def " in out or "class " in out) and out.strip() != snippet.strip()
        t["llm_shape_ok"] = bool(shape_ok)
        if not shape_ok:
            t["verdict"], t["reason"] = "NO_GO", "llm_shape_failed"
            trials.append(t)
            continue
        candidate_src = bug_src.replace(snippet, out)
        t["llm_full_replaced"] = (candidate_src != bug_src)
        if not t["llm_full_replaced"]:
            t["verdict"], t["reason"] = "NO_GO", "no_source_change"
            trials.append(t)
            continue
        v, r = _pair_verdict(repo, sha, src, test, bug_src, candidate_src,
                             test_src, runner)
        t["verdict"], t["reason"] = v, r
        trials.append(t)
    rec["trials"] = trials
    # 基线兼容字段：取首个 trial 的读数（n=1 时与 r248 逐字段一致）
    t0 = trials[0]
    rec["llm_shape_ok"] = t0["llm_shape_ok"]
    rec["llm_full_replaced"] = t0.get("llm_full_replaced", False)
    verdict, reason = t0.get("verdict", "NO_GO"), t0.get("reason", "")
    rec["llm_candidate"] = {"verdict": verdict, "reason": reason}
    # pass@k：任一采样 fail_to_pass 即命中（k=1 时等价原 verdict）
    pak, pak_idx = _pass_at_k(trials)
    rec["pass_at_k"] = bool(pak)
    rec["pass_at_k_index"] = pak_idx
    if pak:
        verdict, reason = trials[pak_idx]["verdict"], trials[pak_idx]["reason"]

    # ④ 正对照：人类 fix 必须 f2p（只跑一次，尺子与采样数无关）
    pos_v, pos_r = _pair_verdict(repo, sha, src, test, bug_src, fix_src,
                                 test_src, runner)
    rec["positive_human_fix"] = {"verdict": pos_v, "reason": pos_r}
    # ⑤ 反证1 恒等补丁必须 not_f2p（只跑一次）
    noop_v, noop_r = _pair_verdict(repo, sha, src, test, bug_src, bug_src,
                                   test_src, runner)
    rec["falsifications"] = {
        "noop_patch": noop_v,
        "noop_rejected": noop_v != "fail_to_pass",
        "test_from_real_commit": True,      # test_src 恒 git show，LLM 只改 src
        "origin_locked": ORIGIN == "llm_search_on_real_pair",
    }
    ok = (pos_v == "fail_to_pass" and verdict == "fail_to_pass"
          and rec["falsifications"]["noop_rejected"])
    rec.update(verdict="GO" if ok else "NO_GO",
               reason=("LLM修复经r246闸fail→pass" if ok else
                       ("正对照失败=判据/环境无效" if pos_v != "fail_to_pass" else
                        f"LLM候选={verdict}:{reason}")))
    return rec


def _pair_verdict(repo: Path, sha: str, src: str, test: str,
                  bug_src: str, cand_src: str, test_src: str,
                  runner: str) -> Tuple[str, str]:
    """复用 r246 同源：完整树 + 绝对 runner + env 隔离 + _classify_pair。"""
    with tempfile.TemporaryDirectory(prefix="r248_pair_") as td:
        work = Path(td)
        bug_tree, fix_tree = work / "bug", work / "fix"
        if not _export_tree(repo, f"{sha}^", bug_tree):
            return "source_unavailable", "bug_tree_export_failed"
        if not _export_tree(repo, sha, fix_tree):
            return "source_unavailable", "fix_tree_export_failed"
        for tree, code in ((bug_tree, bug_src), (fix_tree, cand_src)):
            (tree / src).write_text(code, encoding="utf-8")
            (tree / test).write_text(test_src, encoding="utf-8")
        # ⛔ subdir 必须传完整 src 路径（如 src/attr/_make.py）：_env_extra_for
        #    判 startswith("src/")，只传首段 "src" 会漏 PYTHONPATH ⇒ attrs 假
        #    collect_error（r248 多样本实测 4 样本踩坑，r242 D5 同族）。
        subdir = src if src.startswith("src/") else ""
        eb = _env_extra_for(subdir, bug_tree)
        ef = _env_extra_for(subdir, fix_tree)
        b = _run_pytest(runner, bug_tree, test, env_extra=eb)
        f = _run_pytest(runner, fix_tree, test, env_extra=ef)
        return _classify_pair(b, f,
                              bug_src_ok=not b.get("collect_err"),
                              fix_src_ok=not f.get("collect_err"))


class HttpThinkingProvider:
    """r258：外部 OpenAI 兼容端点（如智谱 glm-4.7-flash）的供给适配器。

    ⛔ **thinking 必须 enabled + max_tokens 给足**：r258 实测（12-21）强制
    disabled 时模型把 snippet 原样抄回（changed=False，假失败）；enabled 时
    正确改出 `<=`（changed=True，reasoning_len≈3650）——混合思考模型需要思考
    才能真正修 bug。关思考=人为削弱被测生成器（规则24 量具坑），不是判据问题。
    ⛔ 429 退避有限：zhipu code1305 是波动限流（20s~160s 恢复不定），给有限
    次数+总时长上限，绝不无限重试（用户记忆：zhipu 曾被无限重试拖垮）。
    ⛔ key 只从环境变量 `V6_LLM_API_KEY` 读，**从不**打印/落盘/进 report。
    ⛔ 供给方角色：只产补丁文本，不碰判据（判据仍 r246 同源 `_pair_verdict`）。
    """

    MAX_RETRIES = 5
    BACKOFF_S = (0, 10, 30, 60, 60)     # 总上限 160s
    MIN_MAX_TOKENS = 4096               # 给足 reasoning+content 空间

    def __init__(self, model: str, base_url: str = "", api_key: str = "",
                 timeout: float = 300.0):
        import os
        self.model = model
        self.base_url = base_url or os.environ.get("V6_LLM_BASE_URL", "")
        self.api_key = api_key or os.environ.get("V6_LLM_API_KEY", "")
        self.timeout = timeout
        if not (self.base_url and self.model):
            raise ValueError("HttpThinkingProvider 需要 base_url 与 model")

    def complete(self, prompt: str, *, system: str = "", max_tokens: int = 1200,
                 temperature: float = 0.0, **_kw: Any) -> str:
        import json
        import urllib.error
        import urllib.request
        messages = ([{"role": "system", "content": system}] if system else [])
        messages.append({"role": "user", "content": prompt})
        # reasoning 吃预算 ⇒ max_tokens 给足（不改判据，只给生成器足够输出空间）
        out_budget = max(int(max_tokens), self.MIN_MAX_TOKENS)
        body = {"model": self.model, "messages": messages,
                "max_tokens": out_budget, "temperature": temperature,
                "thinking": {"type": "enabled"}}
        req = urllib.request.Request(
            self.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {self.api_key}"}
                        if self.api_key else {})})
        # ⛔ 只对 429 做有限退避；其余错误立即显式抛（不静默吞、不无限重试）
        last_429: Optional[str] = None
        for attempt in range(self.MAX_RETRIES):
            wait = self.BACKOFF_S[min(attempt, len(self.BACKOFF_S) - 1)]
            if wait:
                import time
                time.sleep(wait)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    data = json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < self.MAX_RETRIES - 1:
                    last_429 = f"429 {e.read()[:120]!r}"
                    continue
                raise RuntimeError(f"LLM HTTP {e.code}: {e.read()[:200]!r}") from e
            try:
                return data["choices"][0]["message"]["content"] or ""
            except Exception as e:  # noqa: BLE001
                raise RuntimeError(f"LLM 响应结构异常：{str(data)[:200]}") from e
        raise RuntimeError(f"LLM 429 重试耗尽({self.MAX_RETRIES}次): {last_429}")


def make_provider(model: str, provider_kind: str = "ollama") -> Any:
    """r258：provider_kind=http 走外部端点；默认 ollama 与 r248 基线逐字一致。"""
    if provider_kind == "http":
        return HttpThinkingProvider(model)
    from aether.providers import OllamaProvider
    return OllamaProvider(model=model or "qwen2.5:14b", think=False, timeout=300)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="")
    ap.add_argument("--sha", default="")
    ap.add_argument("--src", default="")
    ap.add_argument("--test", default="")
    ap.add_argument("--manifest", default="", help="JSON list: [{repo,sha,src,test},...]")
    ap.add_argument("--model", default="qwen2.5:14b")
    ap.add_argument("--provider", choices=["ollama", "http"], default="ollama",
                    help="r258: http=外部OpenAI兼容端点(V6_LLM_BASE_URL/API_KEY)，默认ollama=r248基线")
    ap.add_argument("--runner", default="python3 -m pytest")
    ap.add_argument("--samples", type=int, default=1,
                    help="r255: 同一 prompt 采样次数(pass@k)，默认1=基线口径")
    ap.add_argument("--temperature", type=float, default=0.0,
                    help="r255: 采样温度，默认0=基线口径")
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)

    if args.manifest:
        samples = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    elif args.repo and args.sha and args.src and args.test:
        samples = [{"repo": args.repo, "sha": args.sha,
                    "src": args.src, "test": args.test}]
    else:
        ap.error("need either --manifest or --repo/--sha/--src/--test")

    provider = make_provider(args.model, args.provider)
    results: List[Dict[str, Any]] = []
    for s in samples:
        rec = repair_one(Path(s["repo"]), s["sha"], s["src"], s["test"],
                         args.runner, provider, n_samples=args.samples,
                         temperature=args.temperature)
        rec["sample"] = s
        results.append(rec)
        print(f"[{s['sha'][:8]}] {rec['verdict']}: {rec.get('reason','')}", flush=True)

    n_go = sum(1 for r in results if r["verdict"] == "GO")
    n_pak = sum(1 for r in results if r.get("pass_at_k"))
    report = {"tool": "llm_repair_real_pair", "origin": ORIGIN,
              "model": args.model, "provider": args.provider,
              "n_samples": len(results), "n_go": n_go,
              "samples_per_prompt": args.samples, "temperature": args.temperature,
              "n_pass_at_k": n_pak,
              "claim": "LLM生成补丁+外部pytest闸裁定；非V6自动修复；不报生产收益",
              "results": results}
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        print(text)
    print(f"\n=== {n_go}/{len(results)} GO ===", flush=True)
    return 0            # ⛔ 取证工具：退出码不参与判据（同 r242）


if __name__ == "__main__":
    raise SystemExit(main())
