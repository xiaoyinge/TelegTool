"""Exercise the single-file build with a fresh, isolated local data directory."""

import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import time

import win32api
import win32con
import win32gui
import win32process


ROOT = Path(__file__).resolve().parents[1]


def main_window(exe):
    hwnd = 0
    while True:
        hwnd = win32gui.FindWindowEx(0, hwnd, None, 'TelegTool  ·  Telegram 会话管理器')
        if not hwnd:
            return None
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        flags = win32con.PROCESS_QUERY_INFORMATION | win32con.PROCESS_VM_READ
        process = win32api.OpenProcess(flags, False, pid)
        try:
            path = Path(win32process.GetModuleFileNameEx(process, 0))
        finally:
            process.Close()
        if path == exe:
            return hwnd


def check_window(exe, env, args):
    proc = subprocess.Popen([str(exe), *args], env=env, cwd=exe.parent)
    deadline = time.monotonic() + 35
    while proc.poll() is None and time.monotonic() < deadline:
        hwnd = main_window(exe)
        if hwnd and win32gui.IsWindowVisible(hwnd):
            print('Desktop window', args, win32gui.GetClientRect(hwnd))
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            assert proc.wait(timeout=15) == 0
            return
        time.sleep(0.15)
    raise RuntimeError(f'No application window, exit status {proc.poll()}')


def main():
    (ROOT / '.tmp').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / '.tmp', prefix='standalone-') as directory:
        temp = Path(directory).resolve()
        assert temp.parent == ROOT / '.tmp'
        print('Isolated test directory', temp, flush=True)
        exe = temp / 'TelegTool.exe'
        shutil.copy2(ROOT / 'dist' / exe.name, exe)
        env = os.environ.copy()
        env.update(LOCALAPPDATA=str(temp), TEMP=str(temp), TMP=str(temp),
                   PATH=os.pathsep.join((win32api.GetWindowsDirectory(), win32api.GetSystemDirectory())))
        for key in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'QT_PLUGIN_PATH'):
            env.pop(key, None)
        assert not shutil.which('python', path=env['PATH'])
        subprocess.run([str(exe), '--self-test'], cwd=temp, env=env, check=True, timeout=60)
        print('Packaged self-test passed')
        check_window(exe, env, [])
        check_window(exe, env, ['--demo'])
        folder = temp / 'TelegTool'
        assert not (folder / 'desktop.lock').exists()
        assert not (folder / 'telegram.session').exists()
        db = sqlite3.connect((folder / 'history.sqlite').as_uri() + '?mode=ro', uri=True)
        try:
            assert db.execute('SELECT count(*) FROM snapshots').fetchone() == (0,)
        finally:
            db.close()
        print('Normal and demo launches closed cleanly. No account or example records persisted.')


if __name__ == '__main__':
    main()
