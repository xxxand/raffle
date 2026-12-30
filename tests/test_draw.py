import pytest

from raffle_assistant.draw import DrawError, draw, split_groups


def test_draw_without_replacement_has_unique_winners_and_remaining():
    result = draw(["甲", "乙", "丙"], 2)
    assert len(result.winners) == 2
    assert len(set(result.winners)) == 2
    assert len(result.remaining) == 1
    assert set(result.winners + result.remaining) == {"甲", "乙", "丙"}


def test_draw_with_replacement_keeps_candidate_pool():
    result = draw(["甲"], 4, allow_repeat=True)
    assert result.winners == ("甲",) * 4
    assert result.remaining == ("甲",)


@pytest.mark.parametrize("count", [0, -1])
def test_draw_rejects_invalid_count(count):
    with pytest.raises(DrawError):
        draw(["甲"], count)


def test_draw_rejects_too_many_without_replacement():
    with pytest.raises(DrawError):
        draw(["甲"], 2)


def test_split_groups_assigns_every_person_once():
    groups = split_groups(["甲", "乙", "丙", "丁", "戊"], group_count=2)
    flattened = [person for group in groups for person in group]
    assert len(groups) == 2
    assert sorted(flattened) == sorted(["甲", "乙", "丙", "丁", "戊"])
    assert max(map(len, groups)) - min(map(len, groups)) <= 1


def test_split_groups_by_people_per_group():
    groups = split_groups(["甲", "乙", "丙", "丁", "戊"], people_per_group=2)
    assert sorted(map(len, groups)) == [1, 2, 2]


def test_split_groups_requires_exactly_one_parameter():
    with pytest.raises(DrawError):
        split_groups(["甲"], group_count=1, people_per_group=1)
