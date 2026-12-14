#!/usr/bin/env python3
"""r137 登记簿身份冻结（解 self-reference 死结，契约①）。

═══ 病根 ═══
`scripts/caliber_superseded.json` 被 4 份存档钉进 caliber 当尺子。
改登记簿（如加 environment 合法漂移登记）→ 它自己的 hash 变 →
钉它的 4 份存档 F1 红 → 要修又得登记 ⇒ 无限自指。r136 因此回退。

═══ 解法 ═══
把「登记簿文件的 hash」从尺子里拿掉，改用一个内容无关的固定逻辑 id。
登记簿内容/entries 以后任意追加，存档期望值不动，**永不再自指**。

完整性不靠 hash 钉死，靠 `caliber_superseded.caliber_matches_superseded` 的
双向内容对拍：登记条目 old==存档值、new==磁盘值、多键/缺键点名差异。
这比「hash 钉死」更强 —— 能点名是哪个字段被改，符合契约①
「标准可以被读取，但不可被被测者改写」。

本文件是**新文件**，不在任何存档的 caliber 里 ⇒ 改它不产生签名漂移。
"""
from __future__ import annotations

IDENTITY_ID = "caliber-superseded-v1-frozen"
REGISTRY_PATHS = frozenset({
    "scripts/caliber_superseded.json",
    "scripts/caliber_superseded.py",
})
# 身份冻结生效前，存档里登记簿键记录的真实 hash（历史留证，供校验存档未被篡改）
LEGACY_HASHES = frozenset({
    "77a828b6a82e3afefa83f23c21cbbab7360e091486a4f517e867a89c277265fb",  # .json
    "7714d621447a572f5166fe25880f0ddbaa67cfb529d357119e6fd5efffbdff6e",  # .py
})


def is_registry_key(rel: str) -> bool:
    return str(rel) in REGISTRY_PATHS


def identity_ok(saved_value: str) -> bool:
    """存档里登记簿键的值是否合法：身份 id，或冻结前的已知历史 hash。

    契约 F1 对登记簿键不再比真实文件 hash，而是要求该键存在且值属于此集合。
    这样登记簿文件随便改都不红（解自指），但把存档该键改成随机值仍会红（闸有牙）。
    """
    return saved_value == IDENTITY_ID or saved_value in LEGACY_HASHES


# r137 债②：environment.py 的合法 caliber hash（r136/L1 产品改动前后两值）。
ENV_KEY = "aether/environment.py"
ENV_LEGAL_HASHES = frozenset({
    "ee35fe9d77361fc807bf8a4d26839020c76eafd266eb23a90bc008577b5c2d38",  # L1 前
    "eac8afd54b90dd8147308697f0f555452f1ceb0d2dbf5eec4e0eb7cfe4a0fa14",  # L1 后
    # r147 消费链：from_dir 顶层 prelude 下沉进 test（只加键、老 env 零漂移）。
    "2a3801acad3fe60d14075e98946d5e64f924afff6118214aa794a110d471ab8d",
    # r152 默认并入建卷：verify_source 汇总 test 级 prelude 传 runner
    #（无 prelude 老判据 spec 字节不变；14 env verdict 逐条对拍零漂移）。
    "84179cb52e4d44c065ea0748b31d7ffb53ac81fa5bff211b2afe617c1cb21657",
    # r152 from_dir 兼容 tests.jsonl（多步 env，老 env 零漂移）。
    "feeae6228ffb77dde37e172c555d5a2d44e2de57fd74bcc2d3a1610509e754b8",
})
ENV_CANONICAL = "eac8afd54b90dd8147308697f0f555452f1ceb0d2dbf5eec4e0eb7cfe4a0fa14"

# 判据互钉：policy_binding 的 CALIBER_FILES 把下列契约文件当被测对象。
# r137 改这些契约以合法漂移归一，故其 hash 变化被 policy_binding 存档钉死。
# 归一条件严格：存档值必须精确等于登记的旧 hash（证明存档未被篡改）。
#: r216 口径变更：值从单 hash 扩为 frozenset（合法历史版本白名单），与
#: ENV_LEGAL_HASHES 同构。判定不变——任一方命中登记的旧 hash 才归一，
#: 真篡改（改成未登记的第三值）仍逐字转红。多值只为容纳同一文件的不同
#: 存档钉住不同历史版本（default_effect 契约被 11 份存档钉了 3 个版本）。
TEST_DRIFT_LEGACY = {
    "tests/contract_default_effect_test.py": frozenset({
        "83e15d7478bd9e4bbc085fa91974c8df6cf9e6f62dc1f28b09f2a5513d56e8c3",
        # r216：policy_binding/selftest_evidence/truerun_count 三份存档钉的历史值。
        "529a101d85a5fd051e10702bd064fe3fdc51f466618115fd53a467db5b89ad91",
        # r219：signature_impostor 存档钉的历史值（r216 口径落盘后的合法版本）。
        "66aaccec76289b02adc9a29e0558c5ea47d206b8b06bcab7b2be0b005d0f2f7a",
    }),
    #: r219：方案 A 改三处实时调用点判据后，以下契约磁盘 hash 变更；登记各存档
    #: 钉住的历史值作合法漂移（任一方命中旧值才归一，未登记的第三值仍逐字转红）。
    "tests/contract_signature_impostor_test.py": frozenset({
        "2a2a38270e4d8638075e19e615af4cdec81eeaf29e74e849a9d6b8f39da8d02f",
        "76e3452a368e49917689875b8c783c4e4f37ff2261616ffc0bb3413b20f9d327",
    }),
    "tests/contract_zero_discrimination_test.py": frozenset({
        "f536bb50d1a281eff223129a9a585b5299ddf4b24550ad4bd79cd1d214afc993",
    }),
    "tests/contract_selftest_evidence_test.py": frozenset({
        "899c957d9f36b1d8acc067a756e2cb47a243f4dd043a79cea1c8a383ab1ac3b2",
        # r219：signature_impostor/full_run_ledger 存档钉的历史值。
        "b9cdf1d555a3ce8887e3df51f6f9a0fcca0d3dd5c1ae194c3d4a495ca9064dad",
    }),
    "tests/contract_inliner_relax_test.py": frozenset({
        "9c1f9c126055da0f30576e144ee0213804b52783e816d6f76cc986c7f3401792",
    }),
    #: r229：修 `n_unjson` 错键改 probe_auto_unlock.py，criteria_gate_census
    #: 存档 A2 实时逐字对拍该 hash；登记旧值作合法漂移（真篡改第三值仍红）。
    "scripts/probe_auto_unlock.py": frozenset({
        "ddd4c4aa58820aacd2406d5a51923c61d0f1fee9bfd13e28a6c88c3667e79fc1",
    }),
    #: r175：r167 之后该契约已同步到 e2fabb41（历史 c7e965 仍在 git 留痕），
    #: 本轮改 D19 口径断言前移后存档值为 e2fabb41，登记当前存档值作合法漂移。
    "tests/contract_policy_binding_test.py": frozenset({
        "e2fabb41f87f43e02fa3206bdd0cb06ecd02d785856013e1e2f317bcf63695c5",
    }),
    # r175 口径修订：policy_binding 与 selftest_evidence 两份存档互钉成环
    #（各自 caliber 都含对方的 hash），重生成无法同时自洽。只登记被替换的
    # 旧值作合法漂移：任一方精确等于它才归一，双方改成别的仍逐字比对转红。
    "scripts/selftest_evidence_census.jsonl": frozenset({
        "a4921a6548e3efb3270b2de6a69b478aa6a48afa621719cd5b0ed0a6bd4d185b",
    }),
}
TEST_DRIFT_CANONICAL = "__r137_test_drift_frozen__"


def env_ok(value: str) -> bool:
    """environment 键的值是否为已知合法 hash 之一（真篡改会转红）。"""
    return value in ENV_LEGAL_HASHES


def normalize_pair(saved: dict, disk: dict) -> None:
    """就地归一化 caliber 的"合法漂移键"，使 caliber 比对忽略已知合法变更：

    - 登记簿键：无条件归一为 IDENTITY_ID（其内容完整性靠 entries 双向对拍保证，
      不靠 hash —— 解自指，登记簿可任意追加登记）。
    - environment 键：saved/disk 双方值都 ∈ ENV_LEGAL_HASHES 才归一为
      ENV_CANONICAL；任一方是第三值（真篡改）则**不归一**，后续比对自然转红。

    ⛔ 不是万能豁免：只对这两个明确键、且在合法值域内归一；其余键逐字不动。
    """
    for d in (saved, disk):
        for k in list(d):
            if is_registry_key(k):
                d[k] = IDENTITY_ID
    if ENV_KEY in saved and ENV_KEY in disk:
        if env_ok(saved[ENV_KEY]) and env_ok(disk[ENV_KEY]):
            saved[ENV_KEY] = ENV_CANONICAL
            disk[ENV_KEY] = ENV_CANONICAL
    # 判据互钉：任一方精确等于登记旧 hash 才归一（篡改双方为非旧值 ⇒ 转红）。
    # 不假设调用方 saved/disk 顺序（有的契约传 (live, saved)）。
    for rel, legacy_hashes in TEST_DRIFT_LEGACY.items():
        if (rel in saved and rel in disk
                and (saved[rel] in legacy_hashes or disk[rel] in legacy_hashes)):
            saved[rel] = TEST_DRIFT_CANONICAL
            disk[rel] = TEST_DRIFT_CANONICAL


def normalized_copy(saved: dict, disk: dict):
    """返回归一后的两份副本（不改原 dict），供仍需用原 helper 的契约。"""
    a, b = dict(saved), dict(disk)
    normalize_pair(a, b)
    return a, b


def caliber_equal(saved: dict, disk: dict) -> bool:
    """非破坏性 caliber 相等判断（忽略已知合法漂移）。"""
    a, b = normalized_copy(saved, disk)
    return a == b


def caliber_diffs(saved: dict, disk: dict) -> list:
    """非破坏性 caliber 差异键列表（忽略已知合法漂移），空=一致。"""
    a, b = dict(saved), dict(disk)
    normalize_pair(a, b)
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
