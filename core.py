"""Conversation metadata shared by the CLI, desktop and local history."""

from dataclasses import dataclass, fields
from datetime import datetime

from telethon.tl import types


@dataclass(frozen=True)
class Account:
    id: int
    name: str
    username: str = ''


@dataclass(frozen=True)
class Dialog:
    id: int
    name: str
    kind: str
    username: str = ''
    last_ts: int | None = None
    unread: int = 0
    pinned: bool = False
    muted: bool | None = None
    archived: bool = False
    members: int | None = None
    unavailable: bool = False


KIND_LABELS = {'private': '私聊', 'group': '普通群组', 'supergroup': '超级群组',
               'channel': '频道', 'bot': '机器人', 'unknown': '其他'}
DAY = 86400
TOPICS = {
    '工作': ('项目', '工作', '周报', '团队', '协作', 'team', 'project'),
    '学习': ('学习', '课程', '读书', '教程', '笔记', '编程', 'study', 'python', 'english'),
    '资讯': ('资讯', '新闻', '快讯', '日报', 'news', '公告', '周刊'),
    '资源': ('资源', '分享', '工具', '素材', '开源', '文档', 'github'),
    '娱乐': ('电影', '音乐', '娱乐', '游戏', '影迷', '旅行', 'music', 'movie'),
}


def from_dialog(d, now: int) -> Dialog:
    entity = d.entity
    if isinstance(entity, types.User):
        kind = 'bot' if entity.bot else 'private'
    elif isinstance(entity, (types.Chat, types.ChatForbidden)):
        kind = 'group'
    elif isinstance(entity, (types.Channel, types.ChannelForbidden)):
        kind = 'supergroup' if entity.megagroup else 'channel'
    else:
        kind = 'unknown'
    unavailable = (isinstance(entity, (types.ChatForbidden, types.ChannelForbidden))
                   or bool(getattr(entity, 'deleted', False) or getattr(entity, 'deactivated', False)))
    settings = getattr(d.dialog, 'notify_settings', None)
    until = getattr(settings, 'mute_until', None)
    if isinstance(until, datetime):
        until = until.timestamp()
    username = getattr(entity, 'username', None) or ''
    if not username:
        username = next((u.username for u in getattr(entity, 'usernames', None) or () if u.active), '')
    name = ' '.join((d.name or '').split()) or username or ('已失效会话' if unavailable else '未命名会话')
    return Dialog(d.id, name, kind, username, int(d.date.timestamp()) if d.date else None,
                  d.unread_count, bool(d.pinned), None if until is None else until > now,
                  bool(d.archived), getattr(entity, 'participants_count', None), unavailable)


def activity(row: Dialog, now: int) -> str:
    if row.last_ts is None:
        return 'unknown'
    if now - row.last_ts <= 7 * DAY:
        return 'active'
    return 'normal' if now - row.last_ts <= 30 * DAY else 'idle'


def topic(row: Dialog) -> str:
    text = f'{row.name} {row.username}'.casefold()
    return next((label for label, words in TOPICS.items() if any(w in text for w in words)), '未分类')


def matches(row: Dialog, now: int, view: str, query: str, days: int, state: str,
            tag: str, actual_tag: str) -> bool:
    if view in KIND_LABELS and row.kind != view:
        return False
    if view == 'idle' and activity(row, now) != 'idle':
        return False
    if view in ('archived', 'unavailable', 'pinned', 'unread') and not getattr(row, view):
        return False
    if state in ('unread', 'pinned', 'muted', 'archived') and not getattr(row, state):
        return False
    if state == 'public' and (row.kind not in ('channel', 'supergroup') or not row.username):
        return False
    if state == 'private' and (row.kind not in ('channel', 'group', 'supergroup') or row.username):
        return False
    if days > 0 and (row.last_ts is None or now - row.last_ts <= days * DAY):
        return False
    if days == -1 and row.last_ts is not None:
        return False
    if days == -7 and activity(row, now) != 'active':
        return False
    if tag and tag != actual_tag:
        return False
    needle = query.strip().casefold().removeprefix('@')
    return not needle or needle in f'{row.name} {row.username} {row.id}'.casefold()


_FIELDS = {'name': '名称', 'username': '用户名', 'kind': '类型', 'last_ts': '最后消息',
           'unread': '未读', 'pinned': '置顶', 'muted': '通知', 'archived': '归档',
           'members': '成员数', 'unavailable': '可用性'}


def compare(before: list[Dialog], after: list[Dialog]) -> list[tuple[str, Dialog, str]]:
    old = {d.id: d for d in before}
    changes = []
    for row in after:
        prior = old.pop(row.id, None)
        if prior is None:
            changes.append(('新增', row, KIND_LABELS[row.kind]))
        elif prior != row:
            changed = [_FIELDS[f.name] for f in fields(row) if getattr(row, f.name) != getattr(prior, f.name)]
            changes.append(('变更', row, '、'.join(changed)))
    changes.extend(('移除', row, KIND_LABELS[row.kind]) for row in old.values())
    return changes
