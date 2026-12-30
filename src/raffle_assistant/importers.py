"""将粘贴、文档和表格转换为带原始值的预览行。"""

import csv
import io
import re
import zipfile
from contextlib import closing
from pathlib import Path

from openpyxl.utils import range_boundaries

PRESET_PATTERNS = {
    "张三2510 → 张三": r"^(\D+?)\s*\d+$",
    "张三2510 → 2510": r"^\D+(\d+)$",
    "2510张三 → 2510": r"^(\d+)\D+$",
    "2510张三 → 张三": r"^\d+\s*(\D+)$",
}


def split_text(text, separator="换行"):
    expressions = {
        "换行": r"[\r\n]+",
        "逗号": r"[,，\r\n]+",
        "制表符": r"[\t\r\n]+",
        "空格": r"\s+",
    }
    if separator.startswith("正则:"):
        pattern = separator[3:]
    else:
        pattern = expressions.get(separator, re.escape(separator))
    if not pattern:
        raise ValueError("请输入分隔符。")
    parts = []
    start = 0
    for match in re.finditer(pattern, text):
        parts.append(text[start : match.start()])
        start = match.end()
    parts.append(text[start:])
    return [s.strip() for s in parts if s.strip()]


def apply_extractor(items, pattern):
    if not pattern:
        return items
    regex = re.compile(pattern)
    results = []
    for item in items:
        match = regex.search(item)
        if match:
            result = (match.group(1 if regex.groups else 0) or "").strip()
            if result:
                results.append(result)
    return results


def parse_table_range(reference):
    a, b, c, d = range_boundaries(reference.strip().upper())
    if not all((a, b, c, d)) or a > c or b > d or c > 16384 or d > 1048576:
        raise ValueError("表格范围无效，请使用 A1:B40 等格式。")
    return b, a, d, c


def read_source(path, sheet_name=None, cell_range=None):
    """返回文本或二维表，以及可用工作表名。"""
    path = Path(path)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            if "word/document.xml" in archive.namelist():
                from docx import Document
                from docx.table import Table

                lines = []
                for block in Document(path).iter_inner_content():
                    if isinstance(block, Table):
                        lines.extend(
                            "\t".join(c.text for c in row.cells) for row in block.rows
                        )
                    else:
                        lines.append(block.text)
                return "\n".join(lines), []
            if "xl/workbook.xml" not in archive.namelist():
                raise ValueError("请选择 Word 或 Excel 文档。")
        from openpyxl import load_workbook

        with (
            path.open("rb") as stream,
            closing(load_workbook(stream, read_only=True, data_only=True)) as book,
        ):
            sheet = book[sheet_name] if sheet_name else book.worksheets[0]
            bounds = {}
            if cell_range:
                r, c, end, last = parse_table_range(cell_range)
                bounds = {"min_row": r, "min_col": c, "max_row": end, "max_col": last}
            rows = sheet.iter_rows(values_only=True, **bounds)
            return [
                [str(v).strip() if v is not None else "" for v in row] for row in rows
            ], book.sheetnames
    body = path.read_bytes()
    if body.startswith(b"\xd0\xcf\x11\xe0"):
        raise ValueError("请先将旧版文档另存为 DOCX 或 XLSX。")
    try:
        text = body.decode(
            "utf-16" if body.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        )
    except UnicodeDecodeError:
        text = body.decode("gb18030")
    if path.suffix.lower() not in (".csv", ".tsv"):
        return text, []
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    if cell_range:
        r, c, end, last = parse_table_range(cell_range)
        rows = [row[c - 1 : last] for row in rows[r - 1 : end]]
    return rows, []


def parse_rows(
    source, separator="换行", layout="普通名单", pattern=None, skip=False, dedup=False
):
    """返回 (组名, 显示名, 原始项) 列表，以及无法匹配和重复的数量。"""
    text = isinstance(source, str)
    lines = source.splitlines() if text else source
    if skip:
        lines = lines[1:]
    pairs = []
    if layout == "普通名单":
        values = (
            split_text("\n".join(lines), separator)
            if text
            else [s for row in lines for s in row]
        )
        pairs = [("", s) for s in values]
    elif layout == "组名标题行":
        group = ""
        for line in lines:
            line = line.strip() if text else "\t".join(line).strip()
            if not line:
                continue
            if line.startswith("[") and line.endswith("]"):
                group = line[1:-1].strip()
            elif not group:
                raise ValueError("请先输入单独一行的组名，例如 [一组]。")
            else:
                pairs.extend((group, s) for s in split_text(line, separator))
    else:
        for i, row in enumerate(lines, 1 + int(skip)):
            if text:
                row = (
                    re.split(r"[\t,，]+", row)
                    if separator == "换行"
                    else split_text(row, separator)
                )
            if not any(s.strip() for s in row):
                continue
            if len(row) < 2 or not all(s.strip() for s in row[:2]):
                raise ValueError(f"第 {i} 行缺少组名或姓名。")
            pairs.append(row[:2] if layout == "组名在前" else row[:2][::-1])
    result, seen = [], set()
    missed = duplicates = 0
    for group, raw in pairs:
        raw = raw.strip()
        if not raw:
            continue
        names = apply_extractor([raw], pattern)
        if not names:
            missed += 1
            continue
        key = (group.strip(), names[0])
        if key in seen:
            duplicates += 1
            if dedup:
                continue
        seen.add(key)
        result.append((*key, raw))
    return result, missed, duplicates
