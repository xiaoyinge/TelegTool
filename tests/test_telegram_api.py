import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call

from telethon import errors, functions, types

from core import Account, Dialog
from telegram_api import Problem, apply_batch, describe, login, scan


def user():
    return types.User(id=42, first_name='测试用户', username='example', phone='12025550123')


class Pages:
    def __init__(self, *pages, total):
        self.pages = pages
        self.total = None
        self.expected = total

    async def __aiter__(self):
        for page in self.pages:
            self.total = self.expected
            for key in page:
                yield SimpleNamespace(
                    id=key, name=f'会话 {key}', entity=types.User(id=key), date=None,
                    dialog=SimpleNamespace(notify_settings=types.PeerNotifySettings()),
                    pinned=False, archived=False, unread_count=0,
                )


class ScanTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = AsyncMock()
        self.client.get_me.return_value = user()
        self.client.iter_dialogs = Mock()

    async def test_iterates_all_pages_without_per_chat_lookup(self):
        self.client.iter_dialogs.return_value = Pages(range(1, 101), [101, 102], total=102)
        progress = []
        result = await scan(self.client, progress.append)
        self.client.iter_dialogs.assert_called_once_with(limit=None)
        self.client.get_entity.assert_not_awaited()
        self.assertEqual(result.account, Account(42, '测试用户', 'example'))
        self.assertEqual([d.id for d in result.rows], list(range(1, 103)))
        self.assertTrue(result.complete)
        self.assertTrue(progress)

    async def test_short_page_is_marked_incomplete(self):
        self.client.iter_dialogs.return_value = Pages([1, 2], total=4)
        result = await scan(self.client)
        self.assertEqual(result.expected, 4)
        self.assertFalse(result.complete)

    async def test_final_page_does_not_hide_an_incomplete_result(self):
        class ChangedTotal(Pages):
            async def __aiter__(self):
                async for row in super().__aiter__():
                    yield row
                self.total = 1

        self.client.iter_dialogs.return_value = ChangedTotal([1, 2], total=4)
        result = await scan(self.client)
        self.assertEqual(result.expected, 4)
        self.assertFalse(result.complete)

    async def test_cancel_before_return_including_empty_page(self):
        for page in ([], [1, 2]):
            self.client.iter_dialogs.return_value = Pages(page, total=len(page))
            with self.assertRaisesRegex(Problem, '取消'):
                await scan(self.client, cancelled=lambda: True)

    async def test_logged_out(self):
        self.client.get_me.return_value = None
        with self.assertRaisesRegex(Problem, '登录'):
            await scan(self.client)
        self.client.iter_dialogs.assert_not_called()


class LoginTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = AsyncMock()
        self.client.get_me.return_value = None
        self.ask = AsyncMock()

    async def test_interactive_two_step_login(self):
        self.client.sign_in.side_effect = [errors.SessionPasswordNeededError(None), user()]
        self.ask.side_effect = ['12345', '  sample  ']
        account = await login(self.client, '+1 (202) 555-0123', self.ask)
        self.assertEqual(account.id, 42)
        self.client.send_code_request.assert_awaited_once_with('+12025550123')
        self.assertEqual(self.client.sign_in.await_args_list,
                         [call(phone='+12025550123', code='12345'), call(password='  sample  ')])

    async def test_cancelling_second_step_stops_login(self):
        self.client.sign_in.side_effect = errors.SessionPasswordNeededError(None)
        self.ask.side_effect = ['12345', None]
        with self.assertRaisesRegex(Problem, '取消'):
            await login(self.client, '+12025550123', self.ask)
        self.assertEqual(self.client.sign_in.await_count, 1)

    async def test_existing_account_must_match(self):
        self.client.get_me.return_value = user()
        self.assertEqual((await login(self.client, '+12025550123', self.ask)).id, 42)
        with self.assertRaisesRegex(Problem, '其他账号'):
            await login(self.client, '+12025550124', self.ask)
        self.ask.assert_not_awaited()
        self.client.send_code_request.assert_not_awaited()

    async def test_expired_code_error(self):
        self.client.sign_in.side_effect = errors.PhoneCodeExpiredError(None)
        self.ask.return_value = '12345'
        with self.assertRaises(errors.PhoneCodeExpiredError) as context:
            await login(self.client, '+12025550123', self.ask)
        self.assertIn('过期', describe(context.exception))
        self.ask.assert_awaited_once()


class BatchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = AsyncMock(return_value=True)
        self.client.get_me.return_value = user()
        self.client.get_input_entity.side_effect = lambda key: types.InputPeerChat(-key)
        self.rows = [Dialog(-i, f'群聊 {i}', 'group') for i in range(1, 4)]

    async def test_account_mismatch_prevents_any_write(self):
        with self.assertRaisesRegex(Problem, '账号'):
            await apply_batch(self.client, 43, self.rows, 'archive')
        self.client.get_input_entity.assert_not_awaited()
        self.client.edit_folder.assert_not_awaited()
        self.client.assert_not_awaited()

    async def test_peer_mismatch_skips_write(self):
        self.client.get_input_entity.side_effect = lambda key: types.InputPeerChat(87)
        result = await apply_batch(self.client, 42, self.rows, 'archive')
        self.assertFalse(result.done)
        self.assertEqual(len(result.failures), len(self.rows))
        self.client.edit_folder.assert_not_awaited()

    async def test_archive_and_restore_only_selected_rows(self):
        for action, archived, folder in [('archive', False, 1), ('restore', True, 0)]:
            selected = replace(self.rows[1], archived=archived)
            outcome = await apply_batch(self.client, 42, [selected], action)
            self.assertEqual(outcome.done, [-2])
            self.client.edit_folder.assert_awaited_with(types.InputPeerChat(2), folder=folder)
        self.assertEqual(self.client.edit_folder.await_count, 2)

    async def test_notification_and_pin_requests(self):
        for action, until in [('mute', 2147483647), ('unmute', 0), ('unpin', None)]:
            row = replace(self.rows[0], muted=action == 'unmute', pinned=True)
            outcome = await apply_batch(self.client, 42, [row], action)
            self.assertEqual(outcome.done, [row.id])
            request = self.client.await_args.args[0]
            self.assertEqual(request.peer.peer, types.InputPeerChat(1))
            if action == 'unpin':
                self.assertIsInstance(request, functions.messages.ToggleDialogPinRequest)
                self.assertFalse(request.pinned)
            else:
                self.assertIsInstance(request, functions.account.UpdateNotifySettingsRequest)
                self.assertEqual(request.settings.mute_until.timestamp(), until)
            self.assertTrue(bytes(request))

    async def test_partial_success_skips_unavailable_and_inapplicable(self):
        rows = [replace(self.rows[0], unavailable=True), replace(self.rows[1], archived=True), self.rows[2]]
        outcome = await apply_batch(self.client, 42, rows, 'archive')
        self.assertEqual(outcome.done, [-3])
        self.assertEqual(len(outcome.failures), 2)
        self.client.get_input_entity.assert_awaited_once_with(-3)

    async def test_server_declining_a_change_is_not_counted_as_success(self):
        for action in ('mute', 'unmute', 'unpin'):
            with self.subTest(action=action):
                self.client.side_effect = [False, True]
                rows = [replace(row, muted=action == 'unmute', pinned=True) for row in self.rows[:2]]
                outcome = await apply_batch(self.client, 42, rows, action)
                self.assertEqual(outcome.done, [-2])
                self.assertEqual(len(outcome.failures), 1)
                self.assertIn(rows[0].name, outcome.failures[0])
                self.assertFalse(outcome.stopped)

    async def test_individual_error_does_not_block_other_rows(self):
        self.client.edit_folder.side_effect = [True, errors.PeerIdInvalidError(None), True]
        outcome = await apply_batch(self.client, 42, self.rows, 'archive')
        self.assertEqual(outcome.done, [-1, -3])
        self.assertEqual(len(outcome.failures), 1)
        self.assertIn(self.rows[1].name, outcome.failures[0])
        self.assertFalse(outcome.stopped)

    async def test_flood_wait_stops_remaining_rows(self):
        self.client.edit_folder.side_effect = [True, errors.FloodWaitError(None, capture=73)]
        outcome = await apply_batch(self.client, 42, self.rows, 'archive')
        self.assertEqual(outcome.done, [-1])
        self.assertIn('73', outcome.stopped)
        self.assertEqual(self.client.edit_folder.await_count, 2)

    async def test_network_or_login_failure_preserves_previous_success(self):
        for error, expected in [(TimeoutError(), '网络'), (errors.AuthKeyUnregisteredError(None), '登录')]:
            with self.subTest(error=type(error).__name__):
                self.client.edit_folder.reset_mock()
                self.client.edit_folder.side_effect = [True, error]
                outcome = await apply_batch(self.client, 42, self.rows, 'archive')
                self.assertEqual(outcome.done, [-1])
                self.assertIn(expected, outcome.stopped)
                self.assertEqual(self.client.edit_folder.await_count, 2)

    async def test_cancel_preserves_progress(self):
        outcome = await apply_batch(self.client, 42, self.rows, 'archive',
                                    cancelled=lambda: self.client.edit_folder.await_count > 0)
        self.assertTrue(outcome.stopped)
        self.assertEqual(outcome.done, [-1])
        self.assertEqual(self.client.edit_folder.await_count, 1)
