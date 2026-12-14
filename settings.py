import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import pywintypes
import win32crypt


def app_dir() -> Path:
    path = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData' / 'Local')) / 'TelegTool'
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass(frozen=True)
class Config:
    api_id: int
    api_hash: str = field(repr=False)

    @classmethod
    def parse(cls, api_id: str, api_hash: str):
        if not re.fullmatch('[1-9][0-9]{0,9}', api_id.strip()) or int(api_id) >= 2**31:
            raise ValueError('请填写有效的 API ID。')
        if not re.fullmatch('[0-9a-fA-F]{32}', api_hash.strip()):
            raise ValueError('API Hash 应为 32 位十六进制字符。')
        return cls(int(api_id), api_hash.strip())

    def save(self, folder: Path):
        data = json.dumps([self.api_id, self.api_hash]).encode()
        protected = win32crypt.CryptProtectData(data, 'TelegTool', None, None, None, 1)
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as handle:
            temp = Path(handle.name)
            handle.write(protected)
        try:
            os.replace(temp, folder / 'config.dpapi')
        finally:
            temp.unlink(missing_ok=True)

    @classmethod
    def load(cls, folder: Path):
        path = folder / 'config.dpapi'
        if not path.is_file():
            return None
        try:
            raw = win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 1)[1]
            app_id, key = json.loads(raw)
            return cls.parse(str(app_id), key)
        except (pywintypes.error, ValueError, TypeError, AttributeError) as exc:
            raise ValueError('无法读取此 Windows 用户的 API 配置，请重新设置。') from exc
