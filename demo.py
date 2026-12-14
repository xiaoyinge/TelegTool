from dataclasses import replace
from datetime import datetime

from core import Account, Dialog, DAY


def examples(now: int) -> tuple[Account, list[Dialog], list[Dialog]]:
    account = Account(900001, '示例账号', 'demo_account')
    midnight = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    current = [
        Dialog(-3101, '产品设计团队', 'group', last_ts=max(now - 3 * 60, int(midnight.timestamp())), unread=5,
               pinned=True, muted=False, members=12),
        Dialog(8101, '林然', 'private', 'linran_demo', now - 12 * 60, pinned=True, muted=False),
        Dialog(-1000000004101, '科技快讯', 'channel', 'tech_news_demo', now - 28 * 60,
               unread=32, muted=True, members=18460),
        Dialog(-1000000004102, '编程学习交流', 'supergroup', 'study_demo', now - 53 * 60,
               unread=8, muted=False, members=1268),
        Dialog(8201, '日程提醒助手', 'bot', 'calendar_demo_bot', now - 2 * 3600, muted=False),
        Dialog(-3102, '春山项目协作', 'group', last_ts=now - 4 * 3600, unread=2,
               muted=False, members=18),
        Dialog(8102, '陈子安', 'private', 'zian_demo', now - 7 * 3600, muted=False),
        Dialog(-1000000004103, '开源工具分享', 'channel', 'tools_demo', now - DAY,
               unread=16, muted=True, members=6354),
        Dialog(-1000000004104, '周末读书会', 'supergroup', last_ts=now - DAY - 7200,
               muted=False, members=134),
        Dialog(8103, '许晴川', 'private', last_ts=now - 2 * DAY, unread=1, muted=False),
        Dialog(-3103, '团队周报', 'group', last_ts=now - 4 * DAY, members=9),
        Dialog(-1000000004105, '城市旅行笔记', 'channel', 'trips_demo', now - 6 * DAY,
               muted=True, members=2908),
        Dialog(8202, '文档转换助手', 'bot', 'docs_demo_bot', now - 8 * DAY, muted=True),
        Dialog(-3104, '周三羽毛球', 'group', last_ts=now - 11 * DAY, members=16),
        Dialog(8104, '王嘉宁', 'private', 'jianing_demo', now - 15 * DAY, muted=False),
        Dialog(-1000000004106, '独立电影放映室', 'supergroup', 'movies_demo', now - 19 * DAY,
               muted=True, archived=True, members=378),
        Dialog(-1000000004107, '音乐周刊', 'channel', 'music_demo', now - 27 * DAY,
               unread=3, muted=True, members=2096),
        Dialog(-3105, '前端课程答疑', 'group', last_ts=now - 35 * DAY, archived=True, members=24),
        Dialog(8105, '方予', 'private', last_ts=now - 46 * DAY, muted=False),
        Dialog(-1000000004108, '摄影素材库', 'channel', last_ts=now - 64 * DAY,
               muted=True, archived=True, members=809),
        Dialog(8203, '记账助手', 'bot', 'ledger_demo_bot', now - 93 * DAY, archived=True),
        Dialog(-1000000004109, '城市骑行社', 'supergroup', last_ts=now - 118 * DAY,
               muted=True, members=235),
        Dialog(8106, '周可欣', 'private', last_ts=now - 154 * DAY, archived=True),
        Dialog(-3106, '旧版项目讨论', 'group', last_ts=now - 187 * DAY,
               archived=True, unavailable=True),
        Dialog(-1000000004110, '旧站公告', 'channel', last_ts=now - 232 * DAY,
               archived=True, unavailable=True),
        Dialog(8107, '已注销用户', 'private', archived=True, unavailable=True),
    ]
    previous = []
    for row in current:
        if row.id == -3102:
            continue
        if row.last_ts is not None and row.last_ts > now - 7 * DAY:
            row = replace(row, last_ts=row.last_ts - 7 * DAY, unread=0)
        if row.id == -1000000004102:
            row = replace(row, members=1251)
        if row.id == -3105:
            row = replace(row, archived=False)
        previous.append(row)
    previous.append(Dialog(-3199, '展会筹备群', 'group', last_ts=now - 9 * DAY, members=7))
    previous.sort(key=lambda d: (d.last_ts is not None, d.last_ts), reverse=True)
    return account, previous, current
