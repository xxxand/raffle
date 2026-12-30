import json
import zipfile

import pytest

from raffle_assistant.files import DEFAULTS, backup, restore, export, add_asset
from raffle_assistant.storage import Store


def test_migration_with_asset(tmp_path):
    old = Store(tmp_path / "a" / "raffle.db")
    old.add_people("学生", ["甲", "乙"])
    with (tmp_path / "a" / "raffle.db").open("rb") as f:
        asset = add_asset(old.path.parent, f, ".png")
    settings = {**DEFAULTS, "image": asset}
    archive = tmp_path / "迁移.zip"
    backup(archive, old, settings)
    new = Store(tmp_path / "b" / "raffle.db")
    new.ensure_list("旧")
    assert restore(archive, new, lambda *_: False) is None
    assert new.list_names() == ["旧"]
    values = restore(archive, new, lambda *_: True)
    assert new.people("学生") == old.people("学生")
    assert (new.path.parent / "assets" / values["image"]).is_file()
    with zipfile.ZipFile(archive, "w") as out:
        out.writestr("settings.json", json.dumps({"image": "../image.png"}))
        out.writestr("raffle.db", old.path.read_bytes())
    with pytest.raises(ValueError):
        restore(archive, new, lambda *_: True)
    assert new.list_names() == ["学生"]
    new.close()
    old.close()


@pytest.mark.parametrize("ext", ["csv", "txt", "xlsx", "json", "docx"])
def test_export(tmp_path, ext):
    path = tmp_path / ("名单." + ext)
    export(path, ["姓名", "次数"], [["=1+1", 2], ["李四", 4]])
    assert path.stat().st_size
    if ext == "csv":
        assert "'=1+1" in path.read_text(encoding="utf-8-sig")
