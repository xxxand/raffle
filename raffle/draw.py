from __future__ import annotations

import random
import secrets
from typing import Iterable, Sequence

_rng = random.SystemRandom()

MODE_LABELS = {
    "single": "单人抽签",
    "multi": "多人抽签",
    "continuous": "连续抽签",
    "group": "分组抽签",
    "random_groups": "随机分组",
}

RULE_LABELS = {
    "repeat": "可重复抽签",
    "norepeat": "不重复抽签",
}

DISPLAY_LABELS = {
    "auto": "自动滚动",
    "manual": "手动停止",
    "wheel": "单指针转盘",
    "cards": "趣味翻牌",
}


class DrawError(ValueError):
    pass


def display_compatible(mode: str, display: str, count: int = 1) -> bool:
    if mode == "random_groups":
        return display in ("auto", "manual", "cards")
    if display == "wheel":
        return mode == "single" or (mode in ("continuous", "group") and count == 1)
    return True


def draw_members(
    population: Sequence,
    count: int = 1,
    *,
    allow_repeat: bool = False,
    excluded_names: Iterable[str] | None = None,
    name_getter=lambda m: getattr(m, "name", m),
) -> list:
    """使用系统安全随机源均匀抽取，不带任何权重。

    allow_repeat=False 时从候选中排除 excluded_names；
    allow_repeat=True 时仍只在本次抽取内部不重复，因此单轮不会出现同名重复。
    """
    count = int(count)
    if count < 1:
        raise DrawError("抽取人数至少为 1")
    if allow_repeat:
        pool = list(population)
    else:
        excluded = set(excluded_names or [])
        pool = [m for m in population if name_getter(m) not in excluded]
    if not pool:
        raise DrawError("没有可抽取的候选人")
    if count > len(pool):
        raise DrawError(f"候选人不足：需要 {count} 人，仅剩 {len(pool)} 人")
    return _rng.sample(pool, count)


def random_groups(
    members: Sequence,
    *,
    group_count: int | None = None,
    per_group: int | None = None,
    name_getter=lambda m: getattr(m, "name", m),
    group_prefix: str = "第",
) -> list[dict]:
    """安全随机打乱后均衡分组。返回 [{name, members:[...]}, ...]。"""
    total = len(members)
    if total == 0:
        raise DrawError("名单为空")
    if group_count and group_count > 0:
        gc = min(int(group_count), total)
        base, extra = divmod(total, gc)
        sizes = [base + (1 if i < extra else 0) for i in range(gc)]
    elif per_group and per_group > 0:
        gc = (total + int(per_group) - 1) // int(per_group)
        sizes = [min(int(per_group), total - i * int(per_group)) for i in range(gc)]
    else:
        raise DrawError("请指定分组数量或每组人数")
    shuffled = list(members)
    _rng.shuffle(shuffled)
    groups = []
    idx = 0
    for i, size in enumerate(sizes):
        chunk = shuffled[idx : idx + size]
        idx += size
        groups.append(
            {
                "name": f"{group_prefix}{i + 1}组",
                "members": [name_getter(m) for m in chunk],
            }
        )
    return groups


def wheel_pick(candidates: Sequence):
    """单指针转盘：在候选中等概率选择一个。"""
    if not candidates:
        raise DrawError("没有可抽取的候选人")
    return _rng.choice(list(candidates))


def new_session_seed() -> str:
    """仅用于日志记录当前会话随机标识，不用于预测任何结果。"""
    return secrets.token_hex(8)
