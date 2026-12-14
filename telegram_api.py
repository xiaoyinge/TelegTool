"""Use only the application's own Telethon client and interactive login."""

import asyncio
import re
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from telethon import TelegramClient, errors, functions, types, utils

from core import Account, Dialog, from_dialog
from settings import Config


class Problem(Exception):
    pass


def describe(exc: Exception) -> str:
    if isinstance(exc, Problem):
        return str(exc)
    if isinstance(exc, errors.FloodWaitError):
        return f'Telegram 限制了请求频率，请在 {exc.seconds} 秒后重试。'
    if isinstance(exc, errors.PhoneNumberInvalidError):
        return '手机号无效，请检查国家代码。'
    if isinstance(exc, errors.PhoneCodeExpiredError):
        return '验证码已过期，请重新登录。'
    if isinstance(exc, errors.PhoneCodeInvalidError):
        return '验证码不正确。'
    if isinstance(exc, errors.PasswordHashInvalidError):
        return '两步验证密码不正确。'
    if isinstance(exc, errors.ApiIdInvalidError):
        return 'API 配置无效，请检查 API ID 和 API Hash。'
    if isinstance(exc, errors.UnauthorizedError):
        return '登录已过期，请重新登录。'
    if isinstance(exc, (TimeoutError, ConnectionError, OSError)):
        return '无法连接 Telegram，请检查网络后重试。'
    return f'操作未完成（{type(exc).__name__}）。'


def account_of(me) -> Account:
    if not me:
        raise Problem('请先登录 Telegram。')
    return Account(me.id, utils.get_display_name(me) or me.username or '我的账号', me.username or '')


@asynccontextmanager
async def connected(config: Config, folder: Path):
    client = TelegramClient(str(folder / 'telegram'), config.api_id, config.api_hash,
                            request_retries=1, connection_retries=2, timeout=12,
                            receive_updates=False, flood_sleep_threshold=0, device_model='TelegTool for Windows')
    try:
        await asyncio.wait_for(client.connect(), 45)
        yield client
    finally:
        await client.disconnect()


async def login(client, phone: str, ask) -> Account:
    phone = re.sub(r'[\s()-]', '', phone)
    if not re.fullmatch(r'\+?[1-9][0-9]{5,14}', phone):
        raise Problem('请输入带国家代码的手机号。')
    me = await asyncio.wait_for(client.get_me(), 30)
    if me:
        if me.phone != phone.lstrip('+'):
            raise Problem('当前已登录其他账号，请先退出原账号。')
        return account_of(me)
    await asyncio.wait_for(client.send_code_request(phone), 45)
    for attempt in range(3):
        code = await ask('验证码' if not attempt else '验证码不正确，请重新输入')
        if not code:
            raise Problem('登录已取消。')
        try:
            me = await asyncio.wait_for(client.sign_in(phone=phone, code=code.strip()), 45)
            return account_of(me)
        except errors.PhoneCodeInvalidError:
            if attempt == 2:
                raise
        except errors.SessionPasswordNeededError:
            break
    for attempt in range(3):
        password = await ask('两步验证密码' if not attempt else '两步验证密码不正确，请重试')
        if not password:
            raise Problem('登录已取消。')
        try:
            return account_of(await asyncio.wait_for(client.sign_in(password=password), 45))
        except errors.PasswordHashInvalidError:
            if attempt == 2:
                raise


@dataclass
class Scan:
    account: Account
    rows: list[Dialog]
    timestamp: int
    expected: int | None = None

    @property
    def complete(self):
        return self.expected is None or len(self.rows) >= self.expected


async def scan(client, progress=lambda message: None, cancelled=lambda: False) -> Scan:
    account = account_of(await asyncio.wait_for(client.get_me(), 30))
    iterator = client.iter_dialogs(limit=None)
    rows = []
    expected = None
    stamp = int(time.time())
    async with asyncio.timeout(600):
        async for dialog in iterator:
            if cancelled():
                raise Problem('扫描已取消，保留上次记录。')
            if not rows:
                expected = getattr(iterator, 'total', None)
            rows.append(from_dialog(dialog, stamp))
            if len(rows) == 1 or len(rows) % 25 == 0:
                progress(f'已扫描 {len(rows)} 个会话')
    if cancelled():
        raise Problem('扫描已取消，保留上次记录。')
    # Telethon may replace the initial total with the last page's count.
    final = getattr(iterator, 'total', None)
    if final is not None and (expected is None or final > expected):
        expected = final
    return Scan(account, rows, stamp, expected)


ACTIONS = {'archive': '归档', 'restore': '取消归档', 'mute': '静音', 'unmute': '开启通知', 'unpin': '取消置顶'}


def eligible(row: Dialog, action: str) -> bool:
    if row.unavailable or row.kind == 'unknown':
        return False
    return {'archive': not row.archived, 'restore': row.archived, 'mute': row.muted is not True,
            'unmute': row.muted is not False, 'unpin': row.pinned}[action]


async def _apply(client, key: int, action: str):
    peer = await client.get_input_entity(key)
    if utils.get_peer_id(peer) != key:
        raise Problem('会话与预览不一致，请重新扫描。')
    if action in ('archive', 'restore'):
        await client.edit_folder(peer, folder=int(action == 'archive'))
    elif action == 'unpin':
        if await client(functions.messages.ToggleDialogPinRequest(types.InputDialogPeer(peer), pinned=False)) is False:
            raise Problem('Telegram 未确认取消置顶。')
    elif action in ('mute', 'unmute'):
        until = datetime.fromtimestamp(2147483647 if action == 'mute' else 0, timezone.utc)
        settings = types.InputPeerNotifySettings(mute_until=until)
        if await client(functions.account.UpdateNotifySettingsRequest(types.InputNotifyPeer(peer), settings)) is False:
            raise Problem('Telegram 未确认通知设置。')
    else:
        raise Problem('未知操作。')


@dataclass
class Outcome:
    done: list[int]
    failures: list[str]
    stopped: str = ''


async def apply_batch(client, account_id: int, rows: list[Dialog], action: str,
                      progress=lambda message: None, cancelled=lambda: False) -> Outcome:
    me = account_of(await asyncio.wait_for(client.get_me(), 30))
    if me.id != account_id:
        raise Problem('当前账号与扫描记录不一致，请重新扫描。')
    result = Outcome([], [])
    for index, row in enumerate(rows):
        if cancelled():
            result.stopped = '已停止后续操作。'
            break
        if not eligible(row, action):
            result.failures.append(f'{row.name}：状态不适用')
            continue
        progress(f'{ACTIONS[action]}  {index + 1} / {len(rows)}')
        try:
            await asyncio.wait_for(_apply(client, row.id, action), 35)
            result.done.append(row.id)
        except (errors.FloodWaitError, errors.UnauthorizedError, OSError) as exc:
            result.stopped = describe(exc)
            break
        except (errors.RPCError, ValueError, TypeError, Problem) as exc:
            result.failures.append(f'{row.name}：{describe(exc)}')
    return result
