import asyncio
import json
import os
import sqlite3
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog

from core import Account
from desktop import MainWindow, setup_style
from history_view import HistoryDialog
from panels import DetailDialog, PreviewDialog, SetupDialog
from telegram_api import Scan


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        setup_style(cls.app)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.w = MainWindow(self.folder)
        self.addCleanup(self.w.close)
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.w.show()
        self.app.processEvents()

    def capture(self, widget, name):
        if not os.getenv('TELEGTOOL_CAPTURE'):
            return
        root = Path(__file__).resolve().parents[1] / '.impeccable' / 'review'
        root.mkdir(parents=True, exist_ok=True)
        if widget is not self.w:
            widget.setAttribute(Qt.WA_DontShowOnScreen)
            widget.show()
        self.app.processEvents()
        self.assertTrue(widget.grab().save(str(root / (name + '.png'))))
        if widget is not self.w:
            widget.close()

    def wait_for_job(self):
        deadline = time.monotonic() + 6
        while self.w.job and time.monotonic() < deadline:
            QTest.qWait(15)
        self.assertIsNone(self.w.job)

    def test_first_open_demo_navigation_and_filters(self):
        w = self.w
        self.assertFalse(w.export_button.isEnabled())
        self.capture(w, 'empty')
        setup = SetupDialog(None, w, login=True)
        setup.accept()
        self.assertNotEqual(setup.error.text(), '')
        self.capture(setup, 'login')
        w.empty_demo.click()
        self.app.processEvents()
        self.assertTrue(w.demo)
        self.assertEqual(w.table.model().rowCount(), 26)
        self.capture(w, 'desktop')
        w.resize(880, 620)
        self.app.processEvents()
        self.assertEqual(w.table.horizontalScrollBar().maximum(), 0)
        self.assertEqual(w.width(), 880)
        self.assertEqual(w.height(), 620)
        w.nav['channel'].click()
        self.assertTrue(all(d.kind == 'channel' for d in w.table.ordered_rows()))
        w.search.setText('@TECH_NEWS')
        self.assertEqual(w.table.model().rowCount(), 1)
        w.age.setCurrentIndex(w.age.findData(90))
        self.assertEqual(w.table.model().rowCount(), 0)
        self.assertFalse(w.export_button.isEnabled())
        w.empty_primary.click()
        w.table.check_all(True)
        self.capture(w, 'compact')
        self.assertTrue(w.batch_button.isEnabled())
        self.assertEqual(len(w.table.checked_rows()), 26)
        w.table.sortByColumn(4, Qt.DescendingOrder)
        self.assertEqual(w.table.ordered_rows()[0].unread, 32)
        self.assertEqual(len(w.table.checked_rows()), 26)
        w.nav['unread'].click()
        self.assertEqual(w.table.checked_rows(), [])
        w.mode_button.click()
        self.assertFalse(w.demo)
        self.assertEqual(w.store.snapshots(), [])

    def test_confirmation_and_history_are_isolated(self):
        w = self.w
        w.toggle_demo()
        w.nav['channel'].click()
        w.table.check_all(True)
        selected = w.table.checked_rows()
        old = w.snapshot
        confirm = PreviewDialog('archive', w.account, selected, True, w)
        self.capture(confirm, 'preview')
        self.capture(DetailDialog(selected[0], '资讯', w), 'details')
        with patch.object(PreviewDialog, 'exec', return_value=QDialog.Rejected):
            w.apply('archive')
        self.assertEqual(w.snapshot, old)
        with patch.object(PreviewDialog, 'exec', return_value=QDialog.Accepted):
            w.apply('archive')
        self.assertTrue(all(d.archived for d in w.table.ordered_rows()))
        self.assertNotEqual(w.snapshot, old)
        self.assertNotEqual(w.store.load(old.id), w.rows)
        history = HistoryDialog(w.store, w.snapshot.id, w)
        self.assertGreater(history.model.rowCount(), 0)
        self.capture(history, 'history')
        history.target.setCurrentIndex(1)
        history.open_button.click()
        self.assertEqual(history.chosen, old.id)
        w.load_snapshot(old)
        w.table.check_all(True)
        self.assertFalse(w.batch_button.isEnabled())
        with patch.object(PreviewDialog, 'exec') as confirm:
            w.apply('archive')
            confirm.assert_not_called()

    def test_export_respects_checked_and_selection(self):
        w = self.w
        w.toggle_demo()
        path = self.folder / 'export.json'
        model = w.table.model()
        model.setData(model.index(0, 0), Qt.Checked, Qt.CheckStateRole)
        with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(path), 'JSON')):
            w.export('json')
            self.wait_for_job()
        self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['total'], 1)
        self.assertTrue(w.export_button.isEnabled())

    def test_cancel_and_partial_scan_keep_the_previous_snapshot(self):
        w = self.w
        w.toggle_demo()
        first = w.snapshot
        with patch.object(w, 'warning') as warning:
            w.scanned(Scan(first.account, w.rows[:3], first.timestamp, 26))
            warning.assert_called_once()
        self.assertIsNone(w.live_id)
        self.assertEqual(w.store.snapshots()[0], first)

        async def work(job):
            await asyncio.sleep(4)

        w.start_job('scan', work, self.fail)
        QTest.qWait(35)
        w.stop()
        self.wait_for_job()
        self.assertEqual(w.store.snapshots()[0], first)

    def test_scan_switch_account_and_history_guard(self):
        w = self.w
        w.toggle_demo()
        row = replace(w.rows[0], name='A' * 300)
        w.toggle_demo()
        w.scanned(Scan(Account(123, 'X' * 100), [row], 1800000000, 1))
        self.assertEqual(w.live_id, w.snapshot.id)
        w.store.set_tags(123, [row.id], '工作')
        w.scanned(Scan(Account(456, '测试账号'), [row], 1800000001, 1))
        self.assertEqual(w.tags, {})
        w.restore_view()
        self.assertIsNone(w.live_id)
        self.assertFalse(w.batch_button.isEnabled())

    def test_zero_partial_on_switch_is_not_a_live_snapshot(self):
        w = self.w
        w.toggle_demo()
        old = w.snapshot
        other = Account(456, '另一个账号')
        with patch.object(w, 'warning') as warning:
            w.scanned(Scan(other, [], 1800000002, 30))
            warning.assert_called_once()
        self.assertEqual(w.account, other)
        self.assertIsNone(w.live_id)
        self.assertIsNone(w.snapshot)
        self.assertEqual(w.table.ordered_rows(), [])
        self.assertEqual(w.store.snapshots()[0], old)
        self.assertFalse(w.batch_button.isEnabled())

    def test_cancel_after_worker_finishes_before_signal(self):
        w = self.w
        w.toggle_demo()
        old = w.snapshot

        async def work(job):
            return Scan(old.account, w.rows[:2], 1800000003, 2)

        w.start_job('scan', work, w.scanned)
        self.assertIsNone(w.live_id)
        self.assertTrue(w.job.wait(2500))
        w.stop()
        self.wait_for_job()
        self.assertEqual(w.store.snapshots()[0], old)
        self.assertFalse(w.batch_button.isEnabled())

    def test_login_followed_by_scan_timeout(self):
        account = Account(987, '示例登录')

        async def work(job):
            job.logged_in = account
            raise TimeoutError

        with patch.object(self.w, 'warning') as warning:
            self.w.start_job('login', work, self.fail)
            self.wait_for_job()
            warning.assert_called_once()
        self.assertEqual(self.w.logged_in, account)
        self.assertTrue(self.w.logout_item.isEnabled())
        self.assertEqual(self.w.empty_primary.text(), '扫描会话')

    def test_database_read_failure_does_not_drop_result(self):
        async def work(job):
            return 'ok'

        result = []
        with patch.object(self.w.store, 'snapshots', side_effect=sqlite3.OperationalError), \
             patch.object(self.w, 'warning') as warning:
            self.w.start_job('export', work, result.append)
            self.wait_for_job()
            self.assertEqual(result, ['ok'])
            self.w.history()
            warning.assert_called_once()

    def test_menu_signals_and_tag_update(self):
        w = self.w
        w.toggle_demo()
        with patch.object(w, 'export') as launch:
            w.export_menu.actions()[0].trigger()
            launch.assert_called_once_with('xlsx')
        w.nav['bot'].click()
        w.table.check_all(True)
        with patch.object(w, 'apply') as submit:
            w.batch_menu.actions()[0].trigger()
            submit.assert_called_once_with('archive')
        with patch('desktop.QInputDialog.exec', return_value=True), \
             patch('desktop.QInputDialog.textValue', return_value='个人助理'):
            w.edit_button.click()
        self.assertEqual(set(w.tags.values()), {'个人助理'})
        self.assertEqual(len(w.tags), 3)
        self.assertEqual(w.table.checked_rows(), [])
