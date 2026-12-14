import unittest
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

from telethon.tl import types

from core import Dialog, activity, compare, from_dialog, matches, topic


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.now = 1_800_000_000
        self.peer = SimpleNamespace(
            id=8, name='提醒', entity=types.User(id=8, bot=True, username='bot_name'),
            dialog=SimpleNamespace(notify_settings=types.PeerNotifySettings()),
            date=None, pinned=True, archived=True, unread_count=5,
        )

    def test_telethon_metadata(self):
        row = from_dialog(self.peer, self.now)
        self.assertEqual(row, Dialog(8, '提醒', 'bot', 'bot_name', unread=5,
                                     pinned=True, archived=True))
        self.peer.entity = types.User(id=8, deleted=True)
        self.assertTrue(from_dialog(self.peer, self.now).unavailable)
        self.peer.dialog.notify_settings.mute_until = datetime.fromtimestamp(self.now + 1, timezone.utc)
        self.assertTrue(from_dialog(self.peer, self.now).muted)
        self.assertFalse(from_dialog(self.peer, self.now + 1).muted)

    def test_groups(self):
        for kind, entity in (
            ('group', types.ChatForbidden(8, '群')),
            ('supergroup', types.ChannelForbidden(8, 1, '群', megagroup=True)),
            ('channel', types.ChannelForbidden(8, 1, '频道', broadcast=True)),
        ):
            self.peer.entity = entity
            row = from_dialog(self.peer, self.now)
            self.assertEqual(row.kind, kind)
            self.assertTrue(row.unavailable)

    def test_exact_boundaries(self):
        row = Dialog(1, '会话', 'private')
        self.assertEqual(activity(row, self.now), 'unknown')
        for seconds, value in ((604800, 'active'), (604801, 'normal'),
                               (2592000, 'normal'), (2592001, 'idle')):
            self.assertEqual(activity(replace(row, last_ts=self.now - seconds), self.now), value)

    def test_combined_filters(self):
        row = Dialog(1, '工作周报', 'group', 'Work', self.now - 95 * 86400, 2)
        self.assertEqual(topic(row), '工作')
        self.assertTrue(matches(row, self.now, 'group', '@work', 90, 'unread', '工作', '工作'))
        self.assertFalse(matches(row, self.now, 'group', '', 180, '', '', '工作'))
        self.assertFalse(matches(replace(row, last_ts=None), self.now, 'idle', '', 0, '', '', '工作'))

    def test_diff(self):
        old = Dialog(1, 'A', 'private')
        new = replace(old, unread=7)
        same = replace(old, id=4)
        result = compare([old, replace(old, id=2), same], [new, replace(old, id=3), same])
        self.assertEqual({item.id: status for status, item, _ in result},
                         {1: '变更', 2: '移除', 3: '新增'})
