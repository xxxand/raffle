"""抽签和分组领域逻辑。"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Generic, TypeVar

T = TypeVar("T")


class DrawError(ValueError):
    """抽签参数与候选名单不匹配。"""


@dataclass(frozen=True)
class DrawResult(Generic[T]):
    winners: tuple[T, ...]
    remaining: tuple[T, ...]


def draw(
    candidates: list[T] | tuple[T, ...],
    count: int = 1,
    *,
    allow_repeat: bool = False,
) -> DrawResult[T]:
    """使用系统安全随机源抽取；重复模式按轮次有放回抽取。"""
    population = tuple(candidates)
    if not population:
        raise DrawError("名单为空，请先导入名单。")
    if count < 1:
        raise DrawError("抽取人数必须大于 0。")
    if not allow_repeat and count > len(population):
        raise DrawError(f"抽取人数不能超过当前候选人数（{len(population)} 人）。")

    if allow_repeat:
        winners = tuple(secrets.choice(population) for _ in range(count))
        return DrawResult(winners, population)

    remaining = list(population)
    winners: list[T] = []
    for _ in range(count):
        index = secrets.randbelow(len(remaining))
        winners.append(remaining.pop(index))
    return DrawResult(tuple(winners), tuple(remaining))


def split_groups(
    candidates: list[T] | tuple[T, ...],
    *,
    group_count: int | None = None,
    people_per_group: int | None = None,
) -> tuple[tuple[T, ...], ...]:
    """按组数均分，或按固定人数分组，余数进入最后一组。"""
    people = list(candidates)
    if not people:
        raise DrawError("名单为空，请先导入名单。")
    if (group_count is None) == (people_per_group is None):
        raise DrawError("请指定组数或每组人数其中一项。")
    if group_count is not None:
        if group_count < 1 or group_count > len(people):
            raise DrawError("组数必须在 1 到名单人数之间。")
        group_total = group_count
    else:
        assert people_per_group is not None
        if people_per_group < 1:
            raise DrawError("每组人数必须大于 0。")

    for i in range(len(people) - 1, 0, -1):
        j = secrets.randbelow(i + 1)
        people[i], people[j] = people[j], people[i]
    if people_per_group:
        return tuple(
            tuple(people[i : i + people_per_group])
            for i in range(0, len(people), people_per_group)
        )
    groups: list[list[T]] = [[] for _ in range(group_total)]
    for index, person in enumerate(people):
        groups[index % group_total].append(person)
    return tuple(tuple(group) for group in groups)


def pools(people, *, repeat=False, grouped=False, group=None, count=1, rounds=1):
    """返回每个目标组的可抽条目，提前检查所有轮次。"""
    result = {}
    for person in people:
        key = person["group_name"] if grouped else ""
        if grouped and not key:
            raise DrawError("请先为每个人设置组名，可使用分组导入或随机分组。")
        if group and key != group:
            continue
        entries = result.setdefault(key, [])
        if repeat or not person["used"]:
            entries.append(person)
    if not result:
        raise DrawError("请先导入名单。")
    for key, entries in result.items():
        if not repeat and len(entries) < count * rounds:
            raise DrawError(
                f"{key or '当前名单'}只剩 {len(entries)} 人，请减少人数、轮数或重置候选池。"
            )
    return result
