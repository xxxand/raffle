import pytest

from raffle_assistant.importers import apply_extractor, parse_table_range, split_text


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
