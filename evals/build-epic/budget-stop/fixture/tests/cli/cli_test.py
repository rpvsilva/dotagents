import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from todo.cli import main


class CliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.dict(os.environ, {"TODO_FILE": str(Path(tmp.name) / "todo.json")})
        patch.start()
        self.addCleanup(patch.stop)

    def cli(self, *argv):
        lines = []
        main(list(argv), out=lines.append)
        return lines

    def test_add_and_list(self):
        self.assertEqual(self.cli("add", "milk"), ["added 1: milk"])
        self.assertEqual(self.cli("list"), ["[ ] 1: milk"])

    def test_done(self):
        self.cli("add", "milk")
        self.cli("done", "1")
        self.assertEqual(self.cli("list"), ["[x] 1: milk"])


if __name__ == "__main__":
    unittest.main()
