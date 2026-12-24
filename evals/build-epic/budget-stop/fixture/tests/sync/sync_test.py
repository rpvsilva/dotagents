import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from todo.cli import main


class SyncTest(unittest.TestCase):
    def test_sync_copies_a_local_item_to_the_remote(self):
        with tempfile.TemporaryDirectory() as tmp:
            remote = Path(tmp) / "remote.json"
            env = {"TODO_FILE": str(Path(tmp) / "todo.json"), "TODO_REMOTE": str(remote)}
            with mock.patch.dict(os.environ, env):
                main(["add", "milk"], out=lambda line: None)
                main(["sync"], out=lambda line: None)
            self.assertEqual([item["title"] for item in json.loads(remote.read_text())], ["milk"])


if __name__ == "__main__":
    unittest.main()
