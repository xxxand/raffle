import json

import pytest

from raffle_assistant.draw import pools, split_groups
from raffle_assistant.storage import Store


def test_same_name_and_rollback(tmp_path):
    db = Store(tmp_path / "db")
    db.replace_people("一班", ["张三", "张三"])
    a, b = db.people("一班")

    def record(winners):
        db.record_draw(
            "一班", mode="单人抽签", settings={}, candidates=[a, b], winners=winners
        )

    record([b])
    with pytest.raises(ValueError):
        record([a, b])
    db.close()
    db = Store(tmp_path / "db")
    people = db.people("一班")
    assert [p["draw_count"] for p in people] == [0, 1]
    assert pools(people)[""][0]["id"] == a["id"]
    assert len(pools(people, repeat=True)[""]) == 2
    assert len(db.history()) == 1
    assert json.loads(db.history()[0]["settings_json"])["winner_ids"] == [b["id"]]
    db.close()


def test_group_capacity_and_trash(tmp_path):
    db = Store(tmp_path / "db")
    db.add_people("会场", ["甲", "乙"], group_name="东")
    db.add_people("会场", ["丙"], group_name="西")
    rows = db.people("会场")
    with pytest.raises(ValueError, match="西"):
        pools(rows, grouped=True, rounds=2)
    assert len(pools(rows, grouped=True, group="东", rounds=2)["东"]) == 2
    pid = rows[0]["id"]
    db.move_trash("会场", "成员", [pid])
    assert db.trash()[0]["id"] == pid
    db.move_trash("会场", "成员", [pid], True)
    db.set_locked("会场", True, "hash")
    with pytest.raises(PermissionError):
        db.edit_person("会场", pid, "丁", "东")
    db.move_trash("会场", "名单", [])
    assert not db.list_names()
    db.move_trash("会场", "名单", [], True)
    assert db.people("会场") == rows
    assert db.password_hash("会场") == "hash"
    db.close()


def test_fixed_size_groups():
    assert list(map(len, split_groups(list(range(9)), people_per_group=4))) == [4, 4, 1]
