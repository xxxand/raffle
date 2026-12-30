"""名单文件解析工具。"""

from __future__ import annotations

import csv
import re
from pathlib import Path


PRESET_PATTERNS = {
    "提取姓名（姓名+编号）": r"^\s*(.+?)\s*\d+\s*$",
    "提取编号（姓名+编号）": r"^\s*.+?\s*(\d+)\s*$",
    "提取编号（编号+姓名）": r"^\s*(\d+)\s*.+$",
    "提取姓名（编号+姓名）": r"^\s*\d+\s*(.+?)\s*$",
}


def split_text(text: str, separator: str = "换行") -> list[str]:
    if separator == "换行":
        parts = re.split(r"[\r\n]+", text)
    elif separator == "逗号":
        parts = text.split(",")
    elif separator == "制表符":
        parts = text.split("\t")
    elif separator == "空格":
        parts = re.split(r"\s+", text)
    elif separator.startswith("正则:"):
        parts = re.split(separator[3:], text)
    else:
        parts = text.split(separator)
    return [part.strip() for part in parts if part.strip()]


def apply_extractor(items: list[str], pattern: str | None) -> list[str]:
    if not pattern:
        return items
    compiled = re.compile(pattern)
    extracted: list[str] = []
    for item in items:
        match = compiled.search(item)
        if match:
            extracted.append((match.group(1) if match.lastindex else match.group(0)).strip())
    return [item for item in extracted if item]


def parse_table_range(reference: str) -> tuple[int, int, int, int]:
    match = re.fullmatch(r"\s*([A-Za-z]+)(\d+):([A-Za-z]+)(\d+)\s*", reference)
    if not match:
        raise ValueError("范围格式应类似 A1:B40。")
    col1, row1, col2, row2 = match.groups()

    def column_number(label: str) -> int:
        result = 0
        for char in label.upper():
            result = result * 26 + ord(char) - ord("A") + 1
        return result

    start_row, end_row = int(row1), int(row2)
    start_col, end_col = column_number(col1), column_number(col2)
    if start_row < 1 or start_col < 1 or end_row < start_row or end_col < start_col:
        raise ValueError("表格范围无效。")
    return start_row, start_col, end_row, end_col


def load_file(
    path: str | Path,
    *,
    separator: str = "换行",
    extractor: str | None = None,
    sheet_name: str | None = None,
    cell_range: str | None = None,
) -> list[str]:
    file_path = Path(path)
    suffix = file_path.suffix.lower()
    if suffix in {".txt", ".md"}:
        items = split_text(file_path.read_text(encoding="utf-8-sig"), separator)
    elif suffix == ".docx":
        from docx import Document

        document = Document(file_path)
        items = [p.text.strip() for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            items.extend(
                cell.text.strip()
                for row in table.rows
                for cell in row.cells
                if cell.text.strip()
            )
    elif suffix in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook

        workbook = load_workbook(file_path, read_only=True, data_only=True)
        sheet = workbook[sheet_name] if sheet_name else workbook.active
        if cell_range:
            start_row, start_col, end_row, end_col = parse_table_range(cell_range)
            cells = sheet.iter_rows(
                min_row=start_row,
                max_row=end_row,
                min_col=start_col,
                max_col=end_col,
                values_only=True,
            )
        else:
            cells = sheet.iter_rows(values_only=True)
        items = [str(value).strip() for row in cells for value in row if value is not None and str(value).strip()]
        workbook.close()
    elif suffix == ".csv":
        with file_path.open("r", encoding="utf-8-sig", newline="") as stream:
            rows = csv.reader(stream)
            items = [cell.strip() for row in rows for cell in row if cell.strip()]
    else:
        raise ValueError("暂不支持此文件类型。支持 TXT、DOCX、CSV、XLSX 和 XLSM。")
    return apply_extractor(items, extractor)
