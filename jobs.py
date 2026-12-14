import asyncio
import threading
from concurrent.futures import Future

from PySide6.QtCore import QThread, Signal

from telegram_api import Problem, apply_batch, connected, login, scan


class Job(QThread):
    progress = Signal(str)
    question = Signal(str, object)

    def __init__(self, work, parent, *, interruptible=False):
        super().__init__(parent)
        self.work = work
        self.interruptible = interruptible
        self.stopping = threading.Event()
        self.task = None
        self.logged_in = None
        self.result = None
        self.error = None

    async def ask(self, title):
        answer = Future()
        self.question.emit(title, answer)
        return await asyncio.wrap_future(answer)

    def stop(self):
        if self.stopping.is_set():
            return
        self.stopping.set()
        task = self.task
        if task and self.interruptible:
            try:
                task.get_loop().call_soon_threadsafe(task.cancel)
            except RuntimeError:
                pass  # The event loop has already completed.

    async def _run(self):
        self.task = asyncio.current_task()
        if self.stopping.is_set():
            raise asyncio.CancelledError
        return await self.work(self)

    def run(self):
        try:
            self.result = asyncio.run(self._run())
        except asyncio.CancelledError:
            self.error = Problem('操作已取消。')
        except Exception as exc:
            self.error = exc
        finally:
            self.task = None


def telegram_work(config, folder, op, *, phone='', action='', account_id=None, rows=None):
    async def work(job):
        async with connected(config, folder) as client:
            if op == 'logout':
                if not await asyncio.wait_for(client.log_out(), 35):
                    raise Problem('Telegram 未确认退出，请稍后重试。')
                return None
            if op == 'login':
                job.logged_in = await login(client, phone, job.ask)
                job.progress.emit('已登录，正在扫描会话')
            if op == 'batch':
                result = await apply_batch(client, account_id, rows, action, job.progress.emit,
                                           job.stopping.is_set)
                return result
            return await scan(client, job.progress.emit, job.stopping.is_set)

    return work
