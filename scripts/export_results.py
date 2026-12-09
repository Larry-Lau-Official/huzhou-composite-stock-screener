# -*- coding: utf-8 -*-
"""把筛选结果写成 CSV、JSON、XLSX。代码列按文本保存，避免前导 0 丢失。"""
from __future__ import annotations

import csv
import json
import os
from datetime import datetime


def public_row(row: dict) -> dict:
    return {k: v for k, v in row.items() if not str(k).startswith("_")}


def public_rows(rows: list[dict]) -> list[dict]:
    return [public_row(r) for r in rows]


def _write_xlsx(path: str, rows: list[dict], fields: list[str], sheet: str) -> bool:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font
        from openpyxl.utils import get_column_letter
    except ImportError:
        print("      未安装 openpyxl，跳过 xlsx", flush=True)
        return False

    wb = Workbook()
    ws = wb.active
    ws.title = sheet[:31]
    ws.append(fields)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center")
    for row in rows:
        ws.append([row.get(f) for f in fields])
    if "代码" in fields and rows:
        col = fields.index("代码") + 1
        for r in range(2, ws.max_row + 1):
            cell = ws.cell(row=r, column=col)
            cell.value = str(cell.value or "").zfill(6)
            cell.number_format = "@"
    for i, field in enumerate(fields, 1):
        sample = [len(str(r.get(field, ""))) for r in rows[:200]]
        width = max([len(field) * 2] + sample) + 2
        ws.column_dimensions[get_column_letter(i)].width = min(max(width, 10), 30)
    ws.freeze_panes = "A2"
    wb.save(path)
    return True


def write_table(out_dir: str, stem: str, rows: list[dict], fields: list[str],
                sheet: str, meta: dict | None = None) -> dict:
    """写入 stem.csv / .json / .xlsx，返回文件名字典。空结果仍写 csv 表头和 json。"""
    os.makedirs(out_dir, exist_ok=True)
    clean = public_rows(rows)
    use_fields = list(fields) if fields else (list(clean[0].keys()) if clean else [])
    csv_name = f"{stem}.csv"
    json_name = f"{stem}.json"
    xlsx_name = f"{stem}.xlsx"
    csv_path = os.path.join(out_dir, csv_name)
    json_path = os.path.join(out_dir, json_name)
    xlsx_path = os.path.join(out_dir, xlsx_name)

    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=use_fields, extrasaction="ignore")
        writer.writeheader()
        for row in clean:
            writer.writerow(row)
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump({
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "meta": meta or {},
            "count": len(clean),
            "results": clean,
        }, fh, ensure_ascii=False, indent=2)
    xlsx_ok = _write_xlsx(xlsx_path, clean, use_fields, sheet) if clean else False
    files = {"csv": csv_name, "json": json_name}
    if xlsx_ok:
        files["xlsx"] = xlsx_name
    return files
