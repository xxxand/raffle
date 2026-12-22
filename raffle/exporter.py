from __future__ import annotations

import csv
import json
import shutil
import zipfile
from pathlib import Path
from typing import Any

from .models import AppSettings, DrawRecord


def flatten_winners(records: list[DrawRecord]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rec in records:
        for item in rec.results:
            rows.append(
                {
                    "时间": rec.created_at,
                    "名单": rec.list_name,
                    "模式": rec.mode,
                    "规则": rec.rule,
                    "姓名": item.get("name", ""),
                    "分组": item.get("group") or "",
                    "展示方式": rec.display,
                }
            )
    return rows


WINNER_FIELDS = ["时间", "名单", "模式", "规则", "姓名", "分组", "展示方式"]


def export_winners(
    path: str | Path,
    records: list[DrawRecord],
    rows: list[dict[str, Any]] | None = None,
    fmt: str | None = None,
) -> Path:
    path = Path(path)
    fmt = (fmt or path.suffix.lstrip(".")).lower()
    rows = rows if rows is not None else flatten_winners(records)
    if fmt == "csv":
        _write_csv(path, rows, WINNER_FIELDS)
    elif fmt == "txt":
        lines = ["\t".join(WINNER_FIELDS)]
        for row in rows:
            lines.append("\t".join(str(row.get(f, "")) for f in WINNER_FIELDS))
        path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    elif fmt == "json":
        path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    elif fmt in ("xlsx", "xlsm"):
        _write_xlsx(path, rows, WINNER_FIELDS)
    else:
        raise ValueError(f"不支持的导出格式：{fmt}")
    return path


def export_history(
    path: str | Path,
    records: list[DrawRecord],
    fmt: str | None = None,
) -> Path:
    path = Path(path)
    fmt = (fmt or path.suffix.lstrip(".")).lower()
    data = [
        {
            "id": r.id,
            "时间": r.created_at,
            "名单": r.list_name,
            "模式": r.mode,
            "规则": r.rule,
            "展示方式": r.display,
            "结果": r.results,
            "详情": _safe_json(r.detail_json),
        }
        for r in records
    ]
    if fmt == "json":
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    elif fmt == "csv":
        rows = [
            {
                "时间": d["时间"],
                "名单": d["名单"],
                "模式": d["模式"],
                "规则": d["规则"],
                "结果": "、".join(x.get("name", "") for x in d["结果"]),
            }
            for d in data
        ]
        _write_csv(path, rows, ["时间", "名单", "模式", "规则", "结果"])
    elif fmt == "txt":
        lines = []
        for d in data:
            names = "、".join(x.get("name", "") for x in d["结果"])
            lines.append(f"[{d['时间']}] {d['名单']} | {d['模式']} | {d['规则']} | {names}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    elif fmt in ("xlsx", "xlsm"):
        rows = [
            {
                "时间": d["时间"],
                "名单": d["名单"],
                "模式": d["模式"],
                "规则": d["规则"],
                "展示方式": d["展示方式"],
                "结果": "、".join(x.get("name", "") for x in d["结果"]),
            }
            for d in data
        ]
        _write_xlsx(path, rows, ["时间", "名单", "模式", "规则", "展示方式", "结果"])
    else:
        raise ValueError(f"不支持的导出格式：{fmt}")
    return path


def export_roster(path: str | Path, roster, fmt: str | None = None) -> Path:
    path = Path(path)
    fmt = (fmt or path.suffix.lstrip(".")).lower()
    rows = [
        {"姓名": m.name, "分组": m.group_name or "", "原始内容": m.raw}
        for m in roster.members
    ]
    fields = ["姓名", "分组", "原始内容"]
    if fmt == "csv":
        _write_csv(path, rows, fields)
    elif fmt == "json":
        path.write_text(
            json.dumps(
                {
                    "name": roster.name,
                    "members": [
                        {"name": m.name, "group": m.group_name, "raw": m.raw}
                        for m in roster.members
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    elif fmt == "txt":
        lines = []
        for row in rows:
            prefix = f"[{row['分组']}] " if row["分组"] else ""
            lines.append(prefix + row["姓名"])
        path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    elif fmt in ("xlsx", "xlsm"):
        _write_xlsx(path, rows, fields)
    else:
        raise ValueError(f"不支持的导出格式：{fmt}")
    return path


def export_stats(
    path: str | Path, rows: list[dict[str, Any]], fmt: str | None = None
) -> Path:
    path = Path(path)
    fmt = (fmt or path.suffix.lstrip(".")).lower()
    data = [
        {"姓名": r["name"], "被抽中次数": r["count"], "最近抽中时间": r.get("last_at") or ""}
        for r in rows
    ]
    fields = ["姓名", "被抽中次数", "最近抽中时间"]
    if fmt == "csv":
        _write_csv(path, data, fields)
    elif fmt == "json":
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    elif fmt == "txt":
        text = "\n".join(f"{r['姓名']}\t{r['被抽中次数']}\t{r['最近抽中时间']}" for r in data)
        path.write_text(text + "\n", encoding="utf-8-sig")
    elif fmt in ("xlsx", "xlsm"):
        _write_xlsx(path, data, fields)
    else:
        raise ValueError(f"不支持的导出格式：{fmt}")
    return path


def _write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fields})


def _write_xlsx(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "导出"
    ws.append(fields)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append([row.get(k, "") for k in fields])
    for idx, field in enumerate(fields, start=1):
        width = max(len(str(field)) + 2, *(len(str(r.get(field, ""))) + 2 for r in rows)) if rows else 12
        ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = min(width + 8, 50)
    wb.save(str(path))


def _safe_json(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return {}


# ---------- 完整配置打包 ----------
BUNDLE_VERSION = 1


def export_bundle(
    path: str | Path,
    settings: AppSettings,
    data_dir: str | Path,
    *,
    include_lists: list[dict[str, Any]] | None = None,
    include_history: list[dict[str, Any]] | None = None,
) -> Path:
    """打包配置、资源和可选名单/历史。设置中的资源路径会转换为包内相对路径。"""
    path = Path(path)
    data_dir = Path(data_dir)
    assets_dir = data_dir / "assets"
    assets_dir.mkdir(exist_ok=True)
    cfg = settings.to_dict()
    resources: dict[str, dict[str, str]] = {}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for key in ("background_image", "music", "sfx"):
            src = cfg.get(key)
            if not src:
                continue
            src_path = Path(src)
            if not src_path.exists():
                continue
            arcname = f"assets/{key}{src_path.suffix.lower()}"
            zf.write(src_path, arcname)
            resources[key] = {"arcname": arcname, "original": src_path.name}
            cfg[key] = arcname
        manifest = {
            "version": BUNDLE_VERSION,
            "settings": cfg,
            "resources": resources,
        }
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        zf.writestr(
            "config.json",
            json.dumps(settings.to_dict(), ensure_ascii=False, indent=2),
        )
        if include_lists is not None:
            zf.writestr(
                "rosters.json",
                json.dumps(include_lists, ensure_ascii=False, indent=2),
            )
        if include_history is not None:
            zf.writestr(
                "history.json",
                json.dumps(include_history, ensure_ascii=False, indent=2),
            )
    return path


def import_bundle(path: str | Path, data_dir: str | Path) -> tuple[AppSettings, dict[str, Any]]:
    """安全导入配置包，只解压白名单资产，返回设置与恢复信息。"""
    path = Path(path)
    data_dir = Path(data_dir)
    out_assets = data_dir / "assets"
    out_assets.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        if "manifest.json" not in names:
            raise ValueError("配置包缺少 manifest.json")
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        settings = AppSettings.from_dict(manifest.get("settings", {}))
        restored: dict[str, Any] = {"resources": [], "has_rosters": "rosters.json" in names,
                                     "has_history": "history.json" in names}
        resources = manifest.get("resources", {})
        for key in ("background_image", "music", "sfx"):
            info = resources.get(key)
            if not info:
                continue
            arcname = info.get("arcname", "")
            # 防目录穿越：只允许 assets/ 下的纯文件名
            if not arcname.startswith("assets/") or ".." in Path(arcname).parts:
                continue
            if arcname not in names:
                continue
            suffix = Path(arcname).suffix.lower()
            filename = f"{key}_{abs(hash(info.get('original', key + suffix))) & 0xFFFFFF:x}{suffix}"
            # 用稳定前缀代替随机，避免导入资源后路径不可预测；每次覆盖同名文件
            filename = f"imported_{key}{suffix}"
            target = out_assets / filename
            target.write_bytes(zf.read(arcname))
            setattr(settings, key, str(target))
            restored["resources"].append(key)
        restored["rosters"] = (
            json.loads(zf.read("rosters.json").decode("utf-8"))
            if "rosters.json" in names
            else []
        )
        restored["history"] = (
            json.loads(zf.read("history.json").decode("utf-8"))
            if "history.json" in names
            else []
        )
    return settings, restored
