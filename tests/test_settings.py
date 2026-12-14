import tempfile
import unittest
from pathlib import Path

from settings import Config


class SettingsTests(unittest.TestCase):
    def test_windows_roundtrip_and_corrupt_config(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            key = 'a1b2' * 8
            self.assertIsNone(Config.load(path))
            config = Config.parse('12345', key)
            self.assertNotIn(key, repr(config))
            config.save(path)
            self.assertEqual(Config.load(path), config)
            stored = path / 'config.dpapi'
            self.assertNotIn(key.encode(), stored.read_bytes())
            stored.write_bytes(b'broken')
            with self.assertRaises(ValueError):
                Config.load(path)

    def test_validation(self):
        for uid, key in (('0', 'a' * 32), ('123', 'x'), ('2147483648', 'a' * 32)):
            with self.assertRaises(ValueError):
                Config.parse(uid, key)
