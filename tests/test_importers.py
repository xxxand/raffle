import pytest

from raffle_assistant.importers import apply_extractor, parse_table_range, split_text
from raffle_assistant.importers import read_source, parse_rows, PRESET_PATTERNS


def test_split_text_by_newline_and_custom_separator():
    assert split_text("甲\n乙\n\n丙") == ["甲", "乙", "丙"]
    assert split_text("甲|乙|丙", "|") == ["甲", "乙", "丙"]


def test_apply_extractor_uses_capture_group():
    assert apply_extractor(["张三2510", "李四2511"], r"^(.+?)\d+$") == ["张三", "李四"]


def test_table_range_parses_columns_beyond_z():
    assert parse_table_range("A1:AB40") == (1, 1, 40, 28)


def test_table_range_rejects_invalid_range():
    with pytest.raises(ValueError):
        parse_table_range("B4:A1")


def test_import_workbook_and_docx(tmp_path):
    from openpyxl import Workbook
    from docx import Document

    book = Workbook()
    book.create_sheet("签到").append(["外", "一组", "张三2510"])
    book.save(tmp_path / "表格.xlsx")
    rows, sheets = read_source(tmp_path / "表格.xlsx", "签到", "B1:C1")
    assert "签到" in sheets
    assert parse_rows(
        rows, layout="组名在前", pattern=PRESET_PATTERNS["张三2510 → 张三"]
    )[0] == [("一组", "张三", "张三2510")]
    doc = Document()
    doc.add_paragraph("张三|李四")
    doc.save(tmp_path / "名单.docx")
    assert len(parse_rows(read_source(tmp_path / "名单.docx")[0], "|")[0]) == 2


def test_heading_and_duplicate_preview():
    rows, n, d = parse_rows(
        "[一组]\n甲,甲\n[二组]\n乙", "逗号", "组名标题行", dedup=True
    )
    assert (rows, n, d) == ([("一组", "甲", "甲"), ("二组", "乙", "乙")], 0, 1)
