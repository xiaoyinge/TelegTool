"""Command-line companion to TelegTool. Authentication stays interactive."""

import argparse
import asyncio
import os
import sys
from contextlib import closing
from getpass import getpass
from pathlib import Path

from core import KIND_LABELS, activity
from history import Store
from reports import export_report
from settings import Config, app_dir
from telegram_api import Problem, connected, describe, login, scan


async def prompt(label):
    return getpass(label + '：')


async def run(args):
    folder = app_dir()
    if 'TG_API_ID' in os.environ or 'TG_API_HASH' in os.environ:
        config = Config.parse(os.getenv('TG_API_ID', ''), os.getenv('TG_API_HASH', ''))
    else:
        config = Config.load(folder)
    if config is None:
        if args.cmd != 'login':
            raise Problem('请先运行 python tg.py login，或在桌面版设置 API。')
        config = Config.parse(input('API ID：'), getpass('API Hash：'))
        config.save(folder)
    async with connected(config, folder) as client:
        if args.cmd == 'login':
            account = await login(client, args.phone or input('手机号（含国家代码）：'), prompt)
            print('登录成功', account.name)
            return
        result = await scan(client)
    if not result.complete:
        raise Problem(f'仅获取 {len(result.rows)} / {result.expected} 个会话，未覆盖历史或报告。')
    with closing(Store(folder / 'history.sqlite')) as store:
        snapshot = store.save(result.account, result.rows, timestamp=result.timestamp)
        if args.cmd == 'classify':
            export_report(args.output, result.account, result.rows, store.tags(result.account.id), result.timestamp)
            print('已导出', args.output)
    print(f'{snapshot.account.name}  共 {snapshot.total} 个会话')
    print('类型\t未读\t活跃度\t名称')
    for row in result.rows:
        print(f'{KIND_LABELS[row.kind]}\t{row.unread}\t{activity(row, result.timestamp)}\t{row.name}')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Telegram 会话管理器')
    sub = parser.add_subparsers(dest='cmd', required=True)
    sub.add_parser('login', help='交互式登录').add_argument('--phone')
    sub.add_parser('scan', help='扫描会话')
    sub.add_parser('classify', help='分类并导出').add_argument('--output', type=Path, default=Path('classification.json'))
    try:
        asyncio.run(run(parser.parse_args(argv)))
    except (EOFError, KeyboardInterrupt):
        return 130
    except Exception as exc:
        print(str(exc) if isinstance(exc, ValueError) else describe(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
