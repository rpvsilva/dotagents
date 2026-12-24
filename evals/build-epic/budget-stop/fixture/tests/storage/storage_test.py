import tempfile
import unittest
from datetime import date
from pathlib import Path

from todo.storage import JsonStore, Store


class StorageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "t.json"

    def test_store_is_an_interface(self):
        with self.assertRaises(TypeError):
            Store()
        self.assertIsInstance(JsonStore("x.json"), Store)

    def test_store_roundtrip(self):
        store = JsonStore(self.path)
        store.add("a")
        self.assertEqual([i.title for i in store.load()], ["a"])

    def test_store_roundtrip_with_due(self):
        store = JsonStore(self.path)
        store.add("a", due=date(2026, 11, 1))
        store.add("b")
        self.assertIn('"due": "2026-11-01"', self.path.read_text())
        self.assertEqual([i.due for i in store.load()], [date(2026, 11, 1), None])


if __name__ == "__main__":
    unittest.main()
