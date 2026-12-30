import json

import pytest

from raffle_assistant.storage import Store


def test_store_persists_list_history_and_counts(tmp_path):
    store = Store(tmp_path / "raffle.db")
    store.replace_people("年会", ["甲", "乙"])
    store.record_draw(
        "年会",
        mode="单人抽签",
        settings={"count": 1},
        candidates=["甲", "乙"],
        winners=["甲"],
    )
    assert [person["name"] for person in store.people("年会")] == ["甲", "乙"]
    assert store.people("年会")[0]["draw_count"] == 1
    history = store.history("年会")
    assert json.loads(history[0]["winners_json"]) == ["甲"]
    store.close()


def test_locked_list_rejects_changes(tmp_path):
    store = Store(tmp_path / "raffle.db")
    store.replace_people("年会", ["甲"])
    store.set_locked("年会", True, "hash")
    with pytest.raises(PermissionError):
        store.add_people("年会", ["乙"])
    store.close()
