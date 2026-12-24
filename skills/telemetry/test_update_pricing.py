import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
LITELLM = str(FIXTURES / "litellm.json")


class PriceCheck(unittest.TestCase):
    """Fixture prices: model-a 1/10/0.1 in pricing.json; LiteLLM lists its cache read at 0.05."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.pricing = Path(self.folder.name) / "pricing.json"
        shutil.copy(FIXTURES / "pricing.json", self.pricing)

    def tearDown(self):
        self.folder.cleanup()

    def check(self, *args, source=LITELLM):
        proc = subprocess.run(
            [sys.executable, str(HERE / "update_pricing.py"), "--source", source,
             "--pricing", str(self.pricing), *args],
            capture_output=True, encoding="utf-8",
        )
        return proc

    def prices(self):
        return json.loads(self.pricing.read_text(encoding="utf-8"))

    def test_shows_changes_without_writing(self):
        before = self.pricing.read_text(encoding="utf-8")
        out = self.check("model-a").stdout
        self.assertIn("model-a: cacheRead 0.1 → 0.05", out)
        self.assertEqual(self.pricing.read_text(encoding="utf-8"), before)

    def test_shows_a_model_missing_from_the_file_as_new(self):
        out = self.check("model-b").stdout
        self.assertIn("model-b: new (input 3, output 15, cacheRead 0.3, cacheWrite5m 3.75, cacheWrite1h 6)", out)

    def test_apply_writes_the_changes_and_dates_them(self):
        self.check("model-a", "model-b", "--apply")
        prices = self.prices()
        self.assertEqual(prices["asOf"], date.today().isoformat())
        self.assertEqual(prices["models"]["model-a"],
                         {"input": 1, "output": 10, "cacheRead": 0.05, "cacheWrite5m": 1.25, "cacheWrite1h": 2})
        self.assertEqual(prices["models"]["model-b"]["cacheWrite1h"], 6)

    def test_leaves_a_model_litellm_does_not_list(self):
        out = self.check("model-z", "--apply").stdout
        self.assertIn("model-z: not in LiteLLM; prices unchanged", out)
        self.assertNotIn("model-z", self.prices()["models"])
        self.assertEqual(self.prices()["asOf"], "2026-01-01")

    def test_keeps_the_old_date_when_any_model_went_unchecked(self):
        out = self.check("model-a", "model-z", "--apply").stdout
        prices = self.prices()
        self.assertEqual(prices["models"]["model-a"]["cacheRead"], 0.05)
        self.assertEqual(prices["asOf"], "2026-01-01")
        self.assertIn("asOf kept at 2026-01-01: model-z not checked", out)

    def test_leaves_a_claude_model_without_a_one_hour_cache_price(self):
        out = self.check("claude-c", "--apply").stdout
        self.assertIn("claude-c: LiteLLM has no 1-hour cache write price; prices unchanged", out)
        self.assertNotIn("claude-c", self.prices()["models"])

    def test_leaves_a_claude_model_without_a_cache_write_price(self):
        out = self.check("claude-no-5m", "--apply").stdout
        self.assertIn("claude-no-5m: LiteLLM has no cache_creation_input_token_cost price; prices unchanged", out)
        self.assertNotIn("claude-no-5m", self.prices()["models"])

    def test_prices_both_cache_writes_at_the_input_price_when_a_non_claude_entry_has_none(self):
        self.check("gpt-d", "--apply")
        self.assertEqual(self.prices()["models"]["gpt-d"],
                         {"input": 2.5, "output": 10, "cacheRead": 1.25, "cacheWrite5m": 2.5, "cacheWrite1h": 2.5})

    def test_keeps_a_non_claude_five_minute_cache_write_price_and_prices_one_hour_at_input(self):
        self.check("gpt-5m-only", "--apply")
        self.assertEqual(self.prices()["models"]["gpt-5m-only"],
                         {"input": 2.5, "output": 10, "cacheRead": 1.25, "cacheWrite5m": 3, "cacheWrite1h": 2.5})

    def test_still_refuses_a_non_claude_entry_missing_input_output_or_cache_read(self):
        for model, field in (("gpt-no-input", "input_cost_per_token"), ("gpt-no-read", "cache_read_input_token_cost")):
            out = self.check(model, "--apply").stdout
            self.assertIn(f"{model}: LiteLLM has no {field} price; prices unchanged", out)
            self.assertNotIn(model, self.prices()["models"])

    def test_changes_nothing_when_litellm_is_unavailable(self):
        before = self.pricing.read_text(encoding="utf-8")
        proc = self.check("model-a", "--apply", source=str(FIXTURES / "missing.json"))
        self.assertEqual(proc.returncode, 3)
        self.assertIn("LiteLLM unavailable; prices unchanged", proc.stdout)
        self.assertEqual(self.pricing.read_text(encoding="utf-8"), before)

    def test_apply_dates_a_check_that_found_no_changes(self):
        self.check("model-a", "--apply")
        prices = self.prices()
        prices["asOf"] = "2020-01-01"
        self.pricing.write_text(json.dumps(prices), encoding="utf-8")
        self.check("model-a", "--apply")
        self.assertEqual(self.prices()["asOf"], date.today().isoformat())

    def test_reports_an_up_to_date_model(self):
        self.check("model-a", "--apply")
        self.assertIn("model-a: unchanged", self.check("model-a").stdout)


if __name__ == "__main__":
    unittest.main()
