from __future__ import annotations

import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from raffle.draw import (
    DrawError,
    display_compatible,
    draw_members,
    random_groups,
)
from raffle.exporter import (
    export_bundle,
    export_history,
    export_roster,
    export_stats,
    export_winners,
    import_bundle,
)
from raffle.importers import (
    REGEX_PRESETS,
    apply_regex,
    parse_import,
    parse_range,
    read_docx_text,
    split_text,
)
from raffle.models import AppSettings
from raffle.storage import LockedRosterError, Storage, hash_password, verify_password


# ---------------- importers ----------------
def test_split_and_regex_presets():
    assert split_text("张三,李四，王五", "comma") == ["张三", "李四", "王五"]
    assert split_text("甲|乙|丙", r"\|") == ["甲", "乙", "丙"]
    assert apply_regex("张三2510", r"^([^\d]+?)\d+$") == "张三"
    assert apply_regex("张三2510", r"(\d+)$") == "2510"
    assert apply_regex("2510张三", r"^\d+([^\d]+)$") == "张三"
    assert apply_regex("2510张三", r"^(\d+)") == "2510"
    assert apply_regex("无数字", r"(\d+)") is None
    assert all("pattern" in p for p in REGEX_PRESETS)


def test_parse_text_groups_and_unmatched():
    items, unmatched = parse_import(
        text="张三\n李四\n王五",
        group_mode="chunk",
        group_size=2,
    )
    assert [i.name for i in items] == ["张三", "李四", "王五"]
    assert [i.group for i in items] == ["第1组", "第1组", "第2组"]
    assert unmatched == 0

    items, unmatched = parse_import(
        text="[A组]\n张三2510\n李四\n# B组\n王五2510",
        group_mode="heading",
        regex=r"(\d+)$",
    )
    assert [(i.name, i.group) for i in items] == [("2510", "A组"), ("2510", "B组")]
    assert unmatched == 1  # 李四 无数字

    items, unmatched = parse_import(
        text="[A组]\n张三2510\n李四",
        group_mode="heading",
        regex=r"(\d+)$",
        keep_unmatched=True,
    )
    assert [(i.name, i.group) for i in items] == [("2510", "A组"), ("李四", "A组")]
    assert unmatched == 1

    items, unmatched = parse_import(
        text="张三\t一组\n李四\t二组",
        group_mode="two_columns",
        regex=r"(\d+)$",
        keep_unmatched=True,
    )
    assert [(i.name, i.group) for i in items] == [("张三", "一组"), ("李四", "二组")]
    assert unmatched == 2


def test_parse_table_range_and_docx(tmp_path: Path):
    from openpyxl import Workbook
    from docx import Document

    wb = Workbook()
    ws = wb.active
    ws.title = "名单"
    for r in range(1, 6):
        for c in range(1, 4):
            ws.cell(row=r, column=c, value=f"R{r}C{c}")
    xlsx = tmp_path / "t.xlsx"
    wb.save(xlsx)

    items, _ = parse_import(
        file_kind="table",
        file_path=xlsx,
        sheet="名单",
        cell_range="A1:B2",
    )
    assert [i.name for i in items] == ["R1C1", "R1C2", "R2C1", "R2C2"]

    items, _ = parse_import(
        file_kind="table", file_path=xlsx, sheet="名单", cell_range="A1:A3", regex=r"R(\d+)C1"
    )
    assert [i.name for i in items] == ["1", "2", "3"]

    csv_path = tmp_path / "t.csv"
    csv_path.write_text("a,b\nc,d\ne,f\n", encoding="utf-8")
    items, _ = parse_import(file_kind="table", file_path=csv_path, cell_range="B2:B3")
    assert [i.name for i in items] == ["d", "f"]

    doc = Document()
    doc.add_paragraph("赵六")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "钱七"
    table.cell(0, 1).text = "三组"
    docx_path = tmp_path / "t.docx"
    doc.save(docx_path)
    text = read_docx_text(docx_path)
    assert "赵六" in text and "钱七\t三组" in text
    items, _ = parse_import(text=text, group_mode="two_columns")
    assert any(i.name == "钱七" and i.group == "三组" for i in items)


def test_parse_range_validation():
    assert parse_range("A1:B40") == (1, 1, 2, 40)
    assert parse_range("B2") == (2, 2, 2, 2)
    with pytest.raises(ValueError):
        parse_range("not-a-range")
    with pytest.raises(ValueError):
        parse_range("A0")
    with pytest.raises(ValueError):
        parse_range("A1:B0")


# ---------------- draw ----------------
def test_draw_members_rules():
    people = ["甲", "乙", "丙", "丁"]
    picked = draw_members(people, 2, allow_repeat=False, excluded_names={"甲"})
    assert len(picked) == 2 and "甲" not in picked and len(set(picked)) == 2
    picked = draw_members(people, 4, allow_repeat=True, excluded_names={"甲", "乙"})
    assert len(picked) == 4 and set(picked) == set(people)
    with pytest.raises(DrawError):
        draw_members(people, 4, allow_repeat=False, excluded_names={"甲", "乙"})
    with pytest.raises(DrawError):
        draw_members([], 1)
    with pytest.raises(DrawError):
        draw_members(people, 0)


def test_random_groups_balanced_and_complete():
    people = [f"人{i}" for i in range(10)]
    groups = random_groups(people, group_count=3)
    assert [len(g["members"]) for g in groups] == [4, 3, 3]
    flat = [n for g in groups for n in g["members"]]
    assert sorted(flat) == sorted(people)

    groups = random_groups(people, per_group=3)
    assert [len(g["members"]) for g in groups] == [3, 3, 3, 1]
    flat = [n for g in groups for n in g["members"]]
    assert sorted(flat) == sorted(people)


def test_display_compatibility():
    assert display_compatible("single", "wheel", 1)
    assert not display_compatible("multi", "wheel", 2)
    assert display_compatible("continuous", "wheel", 1)
    assert not display_compatible("random_groups", "wheel", 1)
    assert not display_compatible("random_groups", "cards", 1)
    assert display_compatible("multi", "cards", 5)


# ---------------- storage ----------------
def _make_storage(tmp_path: Path) -> Storage:
    return Storage(tmp_path / "data")


def test_storage_roster_flow_and_lock(tmp_path: Path):
    s = _make_storage(tmp_path)
    rid = s.create_roster("第一批")
    s.replace_members(
        rid,
        [("张三", "张三2510", "一组"), ("李四", "李四2511", "二组")],
    )
    r = s.get_roster(rid)
    assert r is not None and r.member_count == 2
    assert r.group_names() == ["一组", "二组"]

    s.lock_roster(rid, "pw")
    assert not s.unlock_roster(rid, "bad")
    with pytest.raises(LockedRosterError):
        s.replace_members(rid, [("王五", "王五", None)])
    with pytest.raises(LockedRosterError):
        s.rename_roster(rid, "新名")
    assert s.unlock_roster(rid, "pw")
    s.add_member(rid, "王五", "一组")
    assert s.get_roster(rid).member_count == 3

    s.delete_roster(rid)
    assert all(x.id != rid for x in s.list_rosters())
    assert any(x.id == rid for x in s.list_rosters(include_deleted=True))
    s.restore_roster(rid)
    assert any(x.id == rid for x in s.list_rosters())

    s.delete_roster(rid)
    s.purge_trash()
    assert s.get_roster(rid) is None


def test_password_hash_roundtrip():
    hashed = hash_password("secret")
    assert verify_password("secret", hashed)
    assert not verify_password("wrong", hashed)
    assert not verify_password("", hashed)


def test_failed_writes_roll_back_without_affecting_the_next_save(tmp_path):
    s = _make_storage(tmp_path)
    rid = s.create_roster("原名单", [("甲", "原始甲", "甲组")])
    original = s.get_roster(rid)
    invalid = [("乙", "原始乙", "乙组"), (None, "", None)]

    with pytest.raises(sqlite3.IntegrityError):
        s.replace_members(rid, invalid)
    with pytest.raises(sqlite3.IntegrityError):
        s.create_roster("失败名单", invalid)
    with pytest.raises(sqlite3.IntegrityError):
        s.add_draw(original, "multi", "repeat", "auto", [{"name": "乙"}, {"name": None}])
    s.create_roster("后续保存")

    assert s.get_roster(rid) == original
    assert [roster.name for roster in s.list_rosters()] == ["原名单", "后续保存"]
    assert s.list_draws() == []
    s.close()


def test_storage_draw_history_stats_and_restore(tmp_path: Path):
    s = _make_storage(tmp_path)
    rid = s.create_roster("名单")
    s.replace_members(rid, [("甲", "甲", None), ("乙", "乙", None)])
    roster = s.get_roster(rid)
    d1 = s.add_draw(roster, "single", "norepeat", "auto", [{"name": "甲", "group": None}])
    s.add_draw(
        roster,
        "random_groups",
        "norepeat",
        "auto",
        [{"name": "甲", "group": "第1组"}, {"name": "乙", "group": "第1组"}],
    )
    assert len(s.list_draws()) == 2
    stats = s.stats()
    assert stats == [{"name": "甲", "count": 1, "last_at": stats[0]["last_at"]}]
    s.delete_draw(d1)
    assert s.stats() == []
    assert len(s.list_draws()) == 1
    s.restore_draw(d1)
    assert len(s.stats()) == 1

    rid2 = s.import_draw_record(
        {
            "时间": "2026-01-01T10:00:00+08:00",
            "名单": "旧名单",
            "模式": "single",
            "规则": "repeat",
            "展示方式": "manual",
            "结果": [{"name": "丙", "group": None}],
        }
    )
    assert s.get_draw(rid2).list_name == "旧名单"
    assert any(item["name"] == "丙" for item in s.stats())
    # 筛选
    assert len(s.list_draws(roster_id=rid)) == 2
    assert len(s.list_draws(start="2026-01-01", end="2026-01-02")) == 1
    assert len(
        s.list_draws(
            start="2026-01-01T01:00:00+00:00",
            end="2026-01-01T02:30:00+00:00",
        )
    ) == 1


def test_bundle_restores_roster_history_links_and_rolls_back(tmp_path):
    s = _make_storage(tmp_path)
    roster = {"id": 12, "name": "恢复名单", "members": [{"name": "甲", "group": "一组"}]}
    record = {
        "id": 31,
        "roster_id": 12,
        "时间": "2026-01-01T10:00:00+08:00",
        "名单": "恢复名单",
        "模式": "single",
        "规则": "norepeat",
        "展示方式": "auto",
        "结果": [{"name": "甲", "group": "一组"}],
    }
    s.restore_bundle_data([roster], [record])
    restored_roster = s.list_rosters()[0]
    restored_draw = s.list_draws()[0]
    assert restored_draw.list_id == restored_roster.id
    assert s.list_draws(roster_id=restored_roster.id) == [restored_draw]

    with pytest.raises(AttributeError):
        s.restore_bundle_data(
            [{"name": "失败", "members": []}],
            [{**record, "结果": [None]}],
        )
    assert [item.name for item in s.list_rosters()] == ["恢复名单（配置包导入）"]
    assert len(s.list_draws()) == 1


def test_settings_roundtrip(tmp_path: Path):
    s = _make_storage(tmp_path)
    cfg = AppSettings(
        title="年会",
        background_color=[1, 2, 3],
        auto_duration=-5,
        title_bold=False,
        name_bold=True,
    )
    s.save_settings(cfg)
    loaded = s.load_settings()
    assert loaded.title == "年会"
    assert loaded.background_color == [1, 2, 3]
    assert loaded.auto_duration == 0.0
    assert loaded.title_bold is False
    assert loaded.name_bold is True
    old_config = AppSettings.from_dict({"title": "旧配置"})
    assert old_config.title_bold is True and old_config.name_bold is False


# ---------------- exporters ----------------
def test_exports_and_bundle(tmp_path: Path):
    s = _make_storage(tmp_path)
    rid = s.create_roster("名单")
    s.replace_members(rid, [("甲", "甲", "组一")])
    roster = s.get_roster(rid)
    s.add_draw(roster, "single", "norepeat", "auto", [{"name": "甲", "group": "组一"}])
    records = s.list_draws()

    for ext in ("csv", "json", "txt", "xlsx"):
        p = export_winners(tmp_path / f"winners.{ext}", records)
        assert p.exists() and p.stat().st_size > 0
    for ext in ("csv", "json", "txt", "xlsx"):
        p = export_history(tmp_path / f"history.{ext}", records)
        assert p.exists() and p.stat().st_size > 0
    rows = s.stats()
    for ext in ("csv", "json", "txt", "xlsx"):
        p = export_stats(tmp_path / f"stats.{ext}", rows)
        assert p.exists() and p.stat().st_size > 0
    for ext in ("csv", "json", "txt", "xlsx"):
        p = export_roster(tmp_path / f"roster.{ext}", roster)
        assert p.exists() and p.stat().st_size > 0

    bg = tmp_path / "bg.png"
    bg.write_bytes(b"fake-png-data")
    font_file = tmp_path / "custom.ttf"
    font_file.write_bytes(b"fake-font-data")
    settings = AppSettings(
        title="测试配置",
        background_image=str(bg),
        chinese_font_file=str(font_file),
        auto_duration=1.5,
    )
    bundle = tmp_path / "bundle.zip"
    export_bundle(
        bundle,
        settings,
        s.data_dir,
        include_lists=[{"name": "名单", "members": [{"name": "甲", "raw": "甲", "group": "组一"}]}],
        include_history=[{"时间": "2026-01-01T00:00:00+08:00", "名单": "名单", "结果": []}],
    )
    with zipfile.ZipFile(bundle) as zf:
        assert "manifest.json" in zf.namelist()
        assert "assets/background_image.png" in zf.namelist()
        assert "assets/chinese_font_file.ttf" in zf.namelist()
        manifest = json.loads(zf.read("manifest.json"))
        assert manifest["settings"]["background_image"] == "assets/background_image.png"
        assert manifest["settings"]["chinese_font_file"] == "assets/chinese_font_file.ttf"

    restored_dir = tmp_path / "restored"
    loaded_settings, restored = import_bundle(bundle, restored_dir)
    assert loaded_settings.title == "测试配置"
    assert Path(loaded_settings.background_image).exists()
    assert Path(loaded_settings.background_image).read_bytes() == b"fake-png-data"
    assert Path(loaded_settings.chinese_font_file).exists()
    assert Path(loaded_settings.chinese_font_file).read_bytes() == b"fake-font-data"
    assert restored["has_rosters"] and restored["has_history"]
    assert len(restored["rosters"]) == 1
    assert restored["rosters"][0]["name"] == "名单"
