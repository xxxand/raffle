from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from pathlib import Path
from collections.abc import Iterable


REGEX_PRESETS: list[dict[str, str]] = [
    {"label": "不处理", "pattern": ""},
    {"label": "张三2510 → 只要姓名（张三）", "pattern": r"^([^\d]+?)\d+$"},
    {"label": "张三2510 → 只要编号（2510）", "pattern": r"(\d+)$"},
    {"label": "2510张三 → 只要姓名（张三）", "pattern": r"^\d+([^\d]+)$"},
    {"label": "2510张三 → 只要编号（2510）", "pattern": r"^(\d+)"},
]

HEADING_RE = re.compile(r"^\s*(?:\[([^\[\]]+)\]|#\s*(.+?)|【(.+?)】)\s*$")


@dataclass
class ImportItem:
    name: str
    raw: str = ""
    group: str | None = None


def decode_bytes(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "gb18030"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("utf-8", errors="replace")


def read_text_file(path: str | Path) -> str:
    return decode_bytes(Path(path).read_bytes())


def auto_detect_delimiter(text: str) -> str:
    if "\n" in text.strip():
        return "newline"
    if "\t" in text:
        return "tab"
    if "," in text or "，" in text:
        return "comma"
    if ";" in text or "；" in text:
        return "semicolon"
    if " " in text.strip():
        return "space"
    return "newline"


def split_text(text: str, delimiter: str = "auto") -> list[str]:
    """delimiter 可为 newline/tab/comma/semicolon/space/auto 或自定义正则。"""
    if delimiter == "auto":
        delimiter = auto_detect_delimiter(text)
    if delimiter == "newline":
        parts = text.splitlines()
    elif delimiter == "tab":
        parts = text.split("\t")
    elif delimiter == "comma":
        parts = re.split(r"[,，]", text)
    elif delimiter == "semicolon":
        parts = re.split(r"[;；]", text)
    elif delimiter == "space":
        parts = re.split(r"\s+", text.strip())
    else:
        try:
            parts = re.split(delimiter, text)
        except re.error as exc:
            raise ValueError(f"无效的分隔正则：{exc}") from exc
    return [p.strip() for p in parts if p is not None and p.strip()]


def apply_regex(value: str, pattern: str) -> str | None:
    """对单项应用正则。若有分组则取第一个非空分组，否则取整个匹配；不匹配返回 None。"""
    if not pattern:
        return value.strip()
    try:
        match = re.search(pattern, value)
    except re.error as exc:
        raise ValueError(f"无效的提取正则：{exc}") from exc
    if not match:
        return None
    if match.lastindex:
        for group in match.groups():
            if group is not None:
                result = group.strip()
                if result:
                    return result
    return match.group(0).strip()


def extract_items(
    values: Iterable[str], regex: str = "", keep_unmatched: bool = False
) -> tuple[list[ImportItem], int]:
    items: list[ImportItem] = []
    unmatched = 0
    for raw in values:
        raw = raw.strip()
        if not raw:
            continue
        value = apply_regex(raw, regex)
        if value is None:
            unmatched += 1
            if keep_unmatched:
                value = raw
            else:
                continue
        if value:
            items.append(ImportItem(name=value, raw=raw))
    return items, unmatched


def apply_grouping(lines: list[str], mode: str = "none", group_size: int = 0,
                   two_column_regex: str = r"[\t,，;；]+") -> list[ImportItem]:
    """把分组信息附加到导入项。

    none: 不分组
    heading: 以 [组名] / # 组名 / 【组名】 作为组标题
    two_columns: 每行第一列为姓名，第二列为组名
    chunk: 按导入顺序每 group_size 人为一组
    """
    if mode == "heading":
        items: list[ImportItem] = []
        current: str | None = None
        for line in lines:
            line = line.strip()
            if not line:
                continue
            m = HEADING_RE.match(line)
            if m:
                current = next((g for g in m.groups() if g), "").strip() or None
                continue
            items.append(ImportItem(name=line, raw=line, group=current))
        return items
    if mode == "two_columns":
        items = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            parts = re.split(two_column_regex, line)
            name = parts[0].strip()
            group = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None
            if name:
                items.append(ImportItem(name=name, raw=line, group=group))
        return items
    if mode == "chunk":
        size = max(1, group_size)
        items = []
        idx = 0
        for line in lines:
            line = line.strip()
            if not line:
                continue
            items.append(
                ImportItem(name=line, raw=line, group=f"第{idx // size + 1}组")
            )
            idx += 1
        return items
    return [ImportItem(name=line.strip(), raw=line.strip()) for line in lines if line.strip()]


def parse_range(cell_range: str) -> tuple[int, int, int, int]:
    """解析 A1:B40，返回 (min_col, min_row, max_col, max_row)，均为 1 起始。"""
    if not cell_range or not cell_range.strip():
        raise ValueError("空范围")
    m = re.fullmatch(
        r"\s*([A-Za-z]+)(\d+)(?:\s*:\s*([A-Za-z]+)(\d+))?\s*", cell_range
    )
    if not m:
        raise ValueError(f"无效的单元格范围：{cell_range}")
    c1, r1, c2, r2 = m.groups()
    col1 = _col_to_num(c1)
    row1 = int(r1)
    col2 = _col_to_num(c2) if c2 else col1
    row2 = int(r2) if r2 else row1
    if row1 < 1 or row2 < 1:
        raise ValueError(f"无效的单元格范围：{cell_range}")
    return min(col1, col2), min(row1, row2), max(col1, col2), max(row1, row2)


def _col_to_num(col: str) -> int:
    n = 0
    for ch in col.upper():
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n


def read_docx_text(path: str | Path) -> str:
    from docx import Document

    doc = Document(str(path))
    lines: list[str] = []
    for para in doc.paragraphs:
        if para.text.strip():
            lines.append(para.text.strip())
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                lines.append("\t".join(cells))
    return "\n".join(lines)


def read_table_values(
    path: str | Path, sheet: str | None = None, cell_range: str | None = None
) -> list[str]:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        from openpyxl.utils import get_column_letter

        wb = load_workbook(str(path), read_only=True, data_only=True)
        try:
            ws = wb[sheet] if sheet and sheet in wb.sheetnames else wb.active
            if cell_range and cell_range.strip():
                c1, r1, c2, r2 = parse_range(cell_range)
                ref = f"{get_column_letter(c1)}{r1}:{get_column_letter(c2)}{r2}"
                rows = ws[ref]
                if not isinstance(rows, tuple):
                    rows = ((rows,),)
                elif rows and not isinstance(rows[0], tuple):
                    rows = (rows,)
            else:
                rows = ws.iter_rows(values_only=True)
            values: list[str] = []
            for row in rows:
                for cell in row:
                    val = getattr(cell, "value", cell)
                    if val is not None and str(val).strip():
                        values.append(str(val).strip())
            return values
        finally:
            wb.close()
    if suffix in (".csv", ".tsv"):
        text = read_text_file(path)
        sample = "\t" if suffix == ".tsv" else ","
        reader = csv.reader(io.StringIO(text), delimiter=sample)
        rows = [list(r) for r in reader]
        if cell_range and cell_range.strip():
            c1, r1, c2, r2 = parse_range(cell_range)
            values = []
            for row in rows[r1 - 1 : r2]:
                for cell in row[c1 - 1 : c2]:
                    if cell.strip():
                        values.append(cell.strip())
            return values
        return [cell.strip() for row in rows for cell in row if cell.strip()]
    raise ValueError("不支持的表格文件格式")


def parse_import(
    *,
    text: str | None = None,
    file_path: str | Path | None = None,
    file_kind: str = "text",
    delimiter: str = "auto",
    regex: str = "",
    keep_unmatched: bool = False,
    sheet: str | None = None,
    cell_range: str | None = None,
    group_mode: str = "none",
    group_size: int = 0,
    two_column_regex: str = r"[\t,，;；]+",
) -> tuple[list[ImportItem], int]:
    """统一导入入口。返回 (项目列表, 未匹配正则数量)。"""
    unmatched = 0
    if file_kind == "table":
        if not file_path:
            raise ValueError("表格导入需要文件路径")
        values = read_table_values(file_path, sheet=sheet, cell_range=cell_range)
        items, unmatched = extract_items(values, regex, keep_unmatched)
        if group_mode != "none":
            items = _group_items_items(items, group_mode, group_size)
        return items, unmatched

    if file_kind == "docx" and file_path:
        text = read_docx_text(file_path)
    elif file_kind == "text" and file_path:
        text = read_text_file(file_path)
    text = text or ""
    lines = [line for line in text.splitlines() if line.strip()]
    if group_mode in ("heading", "two_columns"):
        grouped = apply_grouping(lines, group_mode, group_size, two_column_regex)
        if regex:
            for item in grouped:
                original_name = item.name
                value = apply_regex(original_name, regex)
                if not value:
                    unmatched += 1
                    if not keep_unmatched:
                        item.name = ""
                else:
                    item.name = value
            grouped = [it for it in grouped if it.name]
        return grouped, unmatched

    values = split_text(text, delimiter)
    items, unmatched = extract_items(values, regex, keep_unmatched)
    if group_mode in ("chunk", "random_chunk"):
        size = max(1, group_size)
        for i, item in enumerate(items):
            item.group = f"第{i // size + 1}组"
    return items, unmatched


def _group_items_items(
    items: list[ImportItem], group_mode: str, group_size: int
) -> list[ImportItem]:
    if group_mode == "chunk":
        size = max(1, group_size)
        for i, item in enumerate(items):
            item.group = f"第{i // size + 1}组"
    return items


def format_import_preview(items: list[ImportItem], limit: int = 30) -> str:
    lines = []
    for it in items[:limit]:
        if it.group:
            lines.append(f"{it.name}  [{it.group}]")
        else:
            lines.append(it.name)
    if len(items) > limit:
        lines.append(f"…… 其余 {len(items) - limit} 项")
    return "\n".join(lines)
