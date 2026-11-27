#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""契约：sideeffect 轻量 CLI 接线（r161，用户拍板「轻量接线+契约+全量」）。

把 r156 的副作用观察形态接成独立子命令 `aether sideeffect`，不进 evolve
默认路径。守八条：

  A 端到端 found   —— 自包含 toy 从缺陷源码搜出补丁，四元组全绿
  B 补丁行为等价   —— 独立 exec 对比产出，排除判据自证（规则 198）
  C spec fail-closed —— 非 JSON / 非 object / 缺字段 / 无 BoundedIO 全拒
  D gold 不可注入  —— spec 含 gold/reads 字段被拒（第 0 条契约①）
  E 健康源唯一来源 —— 用缺陷源当 healthy 时 probe_failed（不拿被测源取金）
  F 事故版反证     —— 健康源已无缺陷时搜不出补丁（不是恒 found）
  G 默认零漂移     —— cmd_evolve AST 函数体零引用、老 producer 无 sideeffect
  H 退出码不作判据 —— cmd_sideeffect 对 no_fix 仍返回 0，判据看产物 JSON

⛔ 自包含内存 toy（构造期无限 read 由 BoundedIO 兜底），不依赖真实 repo，
   离线可回归，3.9 起。真实 repo 读数写在报告 §22。
"""
import ast
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SUPPORTED_MODES = ("default",)
MIN_PYTHON = (3, 9)

FAILS = []


def ck(name, cond, detail=""):
    print(("  PASS " if cond else "  FAIL ") + name
          + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


HEALTHY = """class Tail:
    def __init__(self, reader):
        self.items = []
        cur = reader(1)
        while '\\n' not in cur:
            cur = reader(1)
            if not cur:
                return
            self.items.append(cur)
"""
BUG = HEALTHY.replace("            if not cur:\n                return\n", "")


def _write_tmp(d, name, text):
    p = Path(d) / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def main():
    from aether.sideeffect_cli import (SPEC_FIELDS, load_spec, run_sideeffect)
    from aether.sideeffect_worldgen import _BOUNDED_IO_SRC

    print("=" * 74)
    spec_json = json.dumps({"setup": "__fo = BoundedIO('abc')\n"
                                     "__it = Tail(__fo.read)",
                            "call": "len(__it.items)",
                            "expect": 2, "reads_limit": 50},
                           ensure_ascii=False)

    with tempfile.TemporaryDirectory() as d:
        spec_p = _write_tmp(d, "spec.json", spec_json)
        healthy_p = _write_tmp(d, "healthy.py", HEALTHY)
        bug_p = _write_tmp(d, "bug.py", BUG)
        out_p = str(Path(d) / "report.json")

        print("A 组：端到端 found + 四元组")
        rep = run_sideeffect(spec_path=spec_p, healthy_path=healthy_p,
                             broken_path=bug_p, out_path=out_p, timeout=6)
        ck("A1 端到端 found", rep["found"] and rep["desc"].startswith("eof-guard"),
           str((rep["found"], rep["desc"])))
        ck("A2 四元组全绿",
           rep["ok"] and rep["verdict"] == "found" and rep["n_bad"] == 0
           and rep["counts"]["pass"] == rep["n_tasks"]
           and rep["counts"]["fail"] == 0)
        ck("A3 gold 来自健康源实跑、不是调用方给的数",
           rep["gold"] and rep["gold"]["reads"] == 4 and rep["gold"]["n_tests"] == 2,
           str(rep["gold"]))
        ck("A4 基线 blew=True 但被 r160 窄豁免（n_blew>0）",
           rep["base"]["blown"] and rep["synth"]["n_blew"] > 0)
        ck("A5 产物 JSON 落盘且与返回值一致",
           Path(out_p).is_file() and json.loads(Path(out_p).read_text())["found"] is True)

        print("B 组：补丁行为等价（独立 exec，排除判据自证）")
        import types
        io_m = types.ModuleType("io_m")
        exec(compile(_BOUNDED_IO_SRC, "io_m", "exec"), io_m.__dict__)
        BoundedIO = io_m.BoundedIO

        def observe(src):
            m = types.ModuleType("m")
            exec(compile(src, "m", "exec"), m.__dict__)
            fo = BoundedIO("abc", max_reads=50)  # 无换行 ⇒ bug 读到 EOF 必炸
            it = m.Tail(fo.read)
            return (list(it.items), fo.reads, fo.tell())

        obs_bug = None
        try:
            observe(BUG)
        except RuntimeError:
            obs_bug = "BOUNDED_IO_EXHAUSTED"
        obs_fix = observe(HEALTHY)
        obs_patch = observe(rep["patch_source"])
        ck("B1 bug 构造期爆炸", obs_bug == "BOUNDED_IO_EXHAUSTED", str(obs_bug))
        ck("B2 patch 与 fix 独立行为一致（不经 sideeffect 判据）",
           obs_patch == obs_fix, str((obs_patch, obs_fix)))

        print("C 组：spec fail-closed")
        for label, payload in (
            ("非 JSON", "{not json"),
            ("非 object", "[1,2]"),
            ("缺字段", json.dumps({"setup": "__fo=BoundedIO('a')",
                                   "call": "1"})),
            ("无 BoundedIO 观察面", json.dumps(
                {"setup": "__it=Tail(None)", "call": "len(__it.items)",
                 "expect": 2, "reads_limit": 50})),
            ("reads_limit=0", json.dumps(
                {"setup": "__fo=BoundedIO('a')\n__it=Tail(__fo.read)",
                 "call": "len(__it.items)", "expect": 2, "reads_limit": 0})),
        ):
            p = _write_tmp(d, "bad_%s.json" % abs(hash(label)), payload)
            try:
                load_spec(p)
                ck("C reject %s" % label, False, "未拒绝")
            except (ValueError, TypeError):
                ck("C reject %s" % label, True)
        ck("C6 SPEC_FIELDS 白名单只含四字段",
           set(SPEC_FIELDS) == {"setup", "call", "expect", "reads_limit"})

        print("D 组：gold 不可注入（第 0 条契约①）")
        injected = json.loads(spec_json)
        injected["gold"] = {"reads": 0, "expect": 999}
        p_inj = _write_tmp(d, "inject_gold.json", json.dumps(injected))
        try:
            load_spec(p_inj)
            ck("D1 spec 含 gold 字段被拒", False, "未拒绝——标准可被被测者改写")
        except ValueError as exc:
            ck("D1 spec 含 gold 字段被拒", "gold" in str(exc))
        try:
            run_sideeffect(spec_path=p_inj, healthy_path=healthy_p,
                           broken_path=bug_p, timeout=6)
            ck("D2 run_sideeffect 入口也拒注入", False, "未拒绝")
        except ValueError:
            ck("D2 run_sideeffect 入口也拒注入", True)

        print("E 组：健康源唯一来源（不拿被测源取金）")
        bad_healthy = run_sideeffect(spec_path=spec_p, healthy_path=bug_p,
                                     broken_path=bug_p, out_path="", timeout=6)
        ck("E1 缺陷源当健康源 ⇒ probe_failed",
           not bad_healthy["found"] and bad_healthy["verdict"] == "probe_failed"
           and bad_healthy["n_bad"] == 1, str(bad_healthy["verdict"]))

        print("F 组：事故版反证（健康源已无缺陷 ⇒ 搜不出补丁）")
        # 把 healthy 与 broken 都换成健康源 ⇒ 基线本就全绿 ⇒ 不会 found。
        no_bug = run_sideeffect(spec_path=spec_p, healthy_path=healthy_p,
                                broken_path=healthy_p, out_path="", timeout=6)
        ck("F1 无缺陷时 found=False（不是恒 found）",
           not no_bug["found"] and no_bug["verdict"] == "no_fix",
           str(no_bug["verdict"]))

        print("G 组：默认零漂移")
        cli_src = (ROOT / "aether" / "cli.py").read_text()
        tree = ast.parse(cli_src)
        evolve = ""
        for n in tree.body:
            if isinstance(n, ast.FunctionDef) and n.name == "cmd_evolve":
                evolve = ast.get_source_segment(cli_src, n) or ""
                break
        ck("G1 cmd_evolve AST 函数体零 sideeffect",
           bool(evolve) and "sideeffect" not in evolve.lower())
        import inspect
        import aether.multistep_worldgen as old
        ck("G2 老 producer 无 sideeffect",
           "sideeffect" not in inspect.getsource(old.build_multistep))

        print("H 组：退出码不作判据（第 102 条）")
        from aether.cli import cmd_sideeffect
        from types import SimpleNamespace
        args = SimpleNamespace(spec=spec_p, healthy=healthy_p,
                               broken=healthy_p, out="", timeout="6",
                               max_cands="400", max_runs="200")
        rc = cmd_sideeffect(args)
        ck("H1 no_fix 时退出码仍为 0", rc == 0, str(rc))

    print("=" * 74)
    if FAILS:
        print("❌ 失败 %d 项：%s" % (len(FAILS), "；".join(FAILS)))
        raise SystemExit(1)
    print("✅ r161 sideeffect 轻量接线契约全通过")


if __name__ == "__main__":
    main()
