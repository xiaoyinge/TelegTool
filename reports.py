import csv
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from core import Account, Dialog, KIND_LABELS, activity, topic


_HEADERS = ("会话 ID", "名称", "用户名", "类型", "标签", "活跃度", "未读数",
            "置顶", "静音", "归档", "最后消息 (UTC)", "成员数", "不可用")
_ACTIVITY = {"active": "活跃", "normal": "一般", "idle": "不活跃", "unknown": "未知"}
_YES_NO = {True: "是", False: "否", None: "未知"}


def _utc(timestamp: int) -> datetime:
    return datetime.fromtimestamp(timestamp, timezone.utc)


def _table(rows: list[Dialog], tags: dict[int, str], timestamp: int):
    for d in rows:
        yield (
            d.id, d.name, d.username, KIND_LABELS.get(d.kind, "未知"),
            tags.get(d.id, topic(d)), _ACTIVITY[activity(d, timestamp)], d.unread,
            _YES_NO[d.pinned], _YES_NO[d.muted], _YES_NO[d.archived],
            _utc(d.last_ts).replace(tzinfo=None) if d.last_ts is not None else None,
            d.members, _YES_NO[d.unavailable],
        )


def _json_report(account: Account, rows: list[Dialog], tags: dict[int, str], timestamp: int):
    return {
        "account": {"id": account.id, "username": account.username, "name": account.name},
        "generated_at": _utc(timestamp).isoformat(),
        "total": len(rows),
        "items": [
            {
                "id": d.id, "name": d.name, "username": d.username,
                "type": d.kind, "category": d.kind, "activity": activity(d, timestamp),
                "unread": d.unread, "pinned": d.pinned, "muted": d.muted,
                "date": _utc(d.last_ts).isoformat() if d.last_ts is not None else None,
                "archived": d.archived, "members": d.members, "unavailable": d.unavailable,
                "tag": tags.get(d.id, topic(d)),
            }
            for d in rows
        ],
    }


def _csv_cell(value):
    if isinstance(value, str) and value.lstrip().lstrip("\ufeff").lstrip().startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    ):
        return "'" + value
    return value


def _write_xlsx(path: Path, rows):
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    try:
        sheet = book.active
        sheet.title = "会话列表"
        sheet.freeze_panes = "C2"
        sheet.append(_HEADERS)
        widths = (21, 32, 24, 14, 16, 12, 12, 10, 10, 10, 24, 12, 12)
        for cell, width in zip(sheet[1], widths):
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="126098")
            sheet.column_dimensions[get_column_letter(cell.column)].width = width
        for row_no, row in enumerate(rows, 2):
            for column, value in enumerate(row, 1):
                if column == 1:
                    value = str(value)
                if isinstance(value, str):
                    # Explicit text prevents formula and error-type inference for user content.
                    cell = sheet.cell(row_no, column, ILLEGAL_CHARACTERS_RE.sub("", value))
                    cell.data_type = "s"
                elif value is not None:
                    sheet.cell(row_no, column, value)
        sheet.auto_filter.ref = sheet.dimensions
        book.save(path)
    finally:
        book.close()


def export_report(path: Path, account: Account, rows: list[Dialog], tags: dict[int, str], timestamp: int) -> None:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in {".json", ".csv", ".xlsx"}:
        raise ValueError("导出格式应为 JSON、CSV 或 XLSX。")
    if not rows and path.exists():
        raise ValueError("结果为空，已保留原报告。")

    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=suffix, delete=False) as handle:
        temp = Path(handle.name)
    try:
        if suffix == ".json":
            with temp.open("w", encoding="utf-8") as f:
                json.dump(_json_report(account, rows, tags, timestamp), f, ensure_ascii=False, indent=2)
        elif suffix == ".csv":
            with temp.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f, quoting=csv.QUOTE_ALL)
                writer.writerow(_HEADERS)
                for row in _table(rows, tags, timestamp):
                    writer.writerow(map(_csv_cell, row))
        else:
            _write_xlsx(temp, _table(rows, tags, timestamp))
        if rows:
            os.replace(temp, path)
        else:
            # On Windows rename fails if another export created the target in the meantime.
            os.rename(temp, path)
    finally:
        temp.unlink(missing_ok=True)
