import codecs
import csv
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

from core import Account, Dialog, KIND_LABELS, topic
from reports import export_report


class ReportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.account = Account(id=42, name="测试", username="example")
        self.time = 1_800_000_000
        self.rows = [
            Dialog(-1001234567890, '研发, "一组"', 'supergroup', 'dev', self.time - 60,
                   unread=3, pinned=True, archived=True, members=24),
            Dialog(10, '某用户', 'private', unavailable=True, muted=False),
        ]

    def export(self, extension, rows=None):
        path = self.folder / f"会话.{extension}"
        export_report(path, self.account, self.rows if rows is None else rows,
                      {self.rows[0].id: "自定义"}, self.time)
        return path

    def test_json_compatibility(self):
        data = json.loads(self.export("JSON").read_text(encoding="utf-8"))
        self.assertEqual(data["account"], {"id": 42, "username": "example", "name": "测试"})
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["generated_at"], datetime.fromtimestamp(self.time, timezone.utc).isoformat())
        first, second = data["items"]
        self.assertEqual(first, {
            "id": -1001234567890, "name": self.rows[0].name, "username": "dev",
            "type": "supergroup", "category": "supergroup", "activity": "active",
            "unread": 3, "pinned": True, "muted": None, "archived": True, "members": 24,
            "date": datetime.fromtimestamp(self.time - 60, timezone.utc).isoformat(),
            "unavailable": False, "tag": "自定义",
        })
        self.assertIsNone(second["date"])
        self.assertEqual(second["activity"], "unknown")
        self.assertEqual(second["tag"], topic(self.rows[1]))

    def test_csv_chinese_and_quoted_cells(self):
        path = self.export("csv")
        self.assertTrue(path.read_bytes().startswith(codecs.BOM_UTF8))
        with path.open(encoding="utf-8-sig", newline="") as f:
            first, second = list(csv.DictReader(f))
        self.assertEqual(first["名称"], self.rows[0].name)
        self.assertEqual(first["类型"], KIND_LABELS["supergroup"])
        self.assertEqual(first["标签"], "自定义")
        self.assertEqual(first["静音"], "未知")
        self.assertEqual(second["静音"], "否")

    def test_untrusted_cells_are_plain_text(self):
        names = ['=1+1', '  +2', '-4', '@abc', '\t=3', '\n+4', '\ufeff=7', '#REF!', 'https://example.org']
        rows = [Dialog(i + 1, name, "private") for i, name in enumerate(names)]
        with self.export("csv", rows).open(encoding="utf-8-sig", newline="") as f:
            data = list(csv.DictReader(f))
        for row in data[:7]:
            self.assertTrue(row["名称"].startswith("'"))
        book = load_workbook(self.export("xlsx", rows))
        self.addCleanup(book.close)
        sheet = book.active
        column = [cell.value for cell in sheet[1]].index("名称") + 1
        for index, name in enumerate(names, 2):
            cell = sheet.cell(index, column)
            self.assertEqual(cell.value, name)
            self.assertEqual(cell.data_type, "s")
            self.assertIsNone(cell.hyperlink)

    def test_csv_protects_embedded_separators(self):
        name = "名称;=1+1"
        path = self.export("csv", [Dialog(10, name, "private")])
        self.assertIn(f'"{name}"', path.read_text(encoding="utf-8-sig"))

    def test_empty_overwrite_and_invalid_suffix(self):
        for extension in ("json", "csv", "xlsx"):
            path = self.export(extension)
            before = path.read_bytes()
            with self.assertRaises(ValueError):
                self.export(extension, [])
            self.assertEqual(path.read_bytes(), before)
        with self.assertRaises(ValueError):
            self.export("html")

    def test_failure_does_not_replace_existing_file(self):
        path = self.export("json")
        original = path.read_bytes()
        with patch("reports.json.dump", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.export("json", self.rows[:1])
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(list(self.folder.iterdir()), [path])
