import json
import unittest
from datetime import date
from pathlib import Path

from price import TOKEN_KINDS, match, price
from report import cost, price_check_hint

HERE = Path(__file__).parent


def row(input=1, output=10, **kinds):
    return {"input": input, "output": output, "cacheRead": 0, "cacheWrite5m": 0, "cacheWrite1h": 0, **kinds}


def used(**kinds):
    return {**dict.fromkeys(TOKEN_KINDS, 0), **kinds}


M = 1_000_000
# "in" costs most on input tokens, "out" on output tokens, and "top" on both but is rarely given.
PRICING = {"models": {"in": row(3, 1), "out": row(1, 5), "top": row(100, 100)}}


class Priced(unittest.TestCase):
    def test_with_every_model_priced_the_cost_is_reports_and_nothing_is_flagged(self):
        pricing = json.loads((HERE / "pricing.json").read_text(encoding="utf-8"))
        tokens = {"claude-opus-5-5": used(input=M, output=M, cacheRead=M, cacheWrite5m=M, cacheWrite1h=M),
                  "claude-haiku-4-5": used(input=M)}
        priced = price(tokens, pricing)
        self.assertAlmostEqual(priced["usd"], (4 + 20 + 0.2 + 5 + 8) + 1)
        self.assertEqual(priced["usd"], cost(tokens, pricing))
        self.assertEqual((priced["estimated"], priced["unpriced"]), (False, []))


class CurrentModels(unittest.TestCase):
    def test_sonnet_5_6_tokens_are_priced_at_its_own_row_with_no_stand_in(self):
        pricing = json.loads((HERE / "pricing.json").read_text(encoding="utf-8"))
        tokens = {"claude-sonnet-5-6": used(input=M, output=M, cacheRead=M, cacheWrite5m=M, cacheWrite1h=M)}
        priced = price(tokens, pricing)
        self.assertAlmostEqual(priced["usd"], 2 + 10 + 0.1 + 2.5 + 4)
        self.assertEqual((priced["estimated"], priced["unpriced"]), (False, []))

    def test_every_current_model_has_its_row_in_the_table(self):
        pricing = json.loads((HERE / "pricing.json").read_text(encoding="utf-8"))
        want = {"claude-opus-5-6": (4, 20, 0.2, 5, 8), "claude-sonnet-5-6": (2, 10, 0.1, 2.5, 4),
                "claude-fable-5-2": (8, 40, 0.2, 10, 16), "claude-mythos-5-2": (8, 40, 0.2, 10, 16)}
        for model, rates in want.items():
            self.assertEqual(match(model, pricing), model)
            self.assertEqual(tuple(pricing["models"][model][kind] for kind in TOKEN_KINDS), rates, model)


class Unpriced(unittest.TestCase):
    def assert_counted(self, tokens, pricing, usd, unpriced):
        self.assertEqual(price(tokens, pricing), {"usd": usd, "estimated": True, "unpriced": unpriced})

    def test_a_model_with_no_row_counts_at_the_given_model_that_makes_its_tokens_cost_most(self):
        given = {"in": used(), "out": used()}
        self.assert_counted({**given, "new": used(input=M)}, PRICING, 3, [{"what": "new", "usd": 3}])
        self.assert_counted({**given, "new": used(output=M)}, PRICING, 5, [{"what": "new", "usd": 5}])

    def test_the_total_adds_the_priced_models_to_each_unpriced_one(self):
        tokens = {"in": used(input=M), "new": used(output=M), "newer": used(input=2 * M)}
        self.assert_counted(tokens, PRICING, 3 + 1 + 6, [{"what": "new", "usd": 1}, {"what": "newer", "usd": 6}])

    def test_a_row_missing_a_kind_counts_as_unpriced(self):
        partial = {"input": 50, "output": 50}
        pricing = {"models": {**PRICING["models"], "partial": partial}}
        self.assert_counted({"in": used(), "partial": used(input=M)}, pricing, 3, [{"what": "partial", "usd": 3}])

    def test_with_no_given_model_priced_the_dearest_in_the_table_is_used(self):
        pricing = {"models": {"broken": {"input": 999}, **PRICING["models"]}}
        self.assert_counted({"new": used(input=M)}, pricing, 100, [{"what": "new", "usd": 100}])

    def test_with_no_price_in_the_table_the_amount_is_unknown_not_zero(self):
        self.assert_counted({"new": used(input=M)}, {"models": {}}, None, [{"what": "new", "usd": None}])

    def test_a_model_with_no_tokens_is_never_flagged_and_costs_nothing(self):
        for pricing in (PRICING, {"models": {}}):
            self.assertEqual(price({"<synthetic>": used()}, pricing),
                             {"usd": 0, "estimated": False, "unpriced": []})


class Names(unittest.TestCase):
    def test_each_name_in_the_shared_fixture_matches_its_row(self):
        pricing = json.loads((HERE / "pricing.json").read_text(encoding="utf-8"))
        names = json.loads((HERE / "fixtures" / "model-names.json").read_text(encoding="utf-8"))
        for name, expected in names.items():
            with self.subTest(name=name):
                self.assertEqual(match(name, pricing), expected)

    def test_an_openai_prefix_and_dashed_date_are_dropped_but_a_dotted_version_is_not(self):
        pricing = {"models": {"gpt-9.1": row()}}
        self.assertEqual(match("openai/gpt-9.1-2026-08-07", pricing), "gpt-9.1")
        self.assertEqual(match("openai.gpt-9.1-v1:0", pricing), "gpt-9.1")
        self.assertIsNone(match("gpt-9", pricing))

    def test_a_row_named_with_its_decoration_still_matches_itself(self):
        self.assertEqual(match("m-20260101", {"models": {"m-20260101": row()}}), "m-20260101")


class Report(unittest.TestCase):
    def test_reports_cost_stays_unknown_when_a_model_with_tokens_has_no_price(self):
        self.assertIsNone(cost({"in": used(input=M), "new": used(input=1)}, PRICING))
        self.assertIsNone(cost({"partial": used(input=1)}, {"models": {"partial": {"input": 1}}}))

    def test_reports_cost_ignores_an_unpriced_model_with_no_tokens(self):
        self.assertEqual(cost({"in": used(input=M), "<synthetic>": used()}, PRICING), 3)

    def test_reports_price_hint_names_only_models_with_tokens_and_no_matching_row(self):
        run = {"spans": [{"tokensByModel": {"in[1m]": used(input=1), "<synthetic>": used(), "new": used(input=1)}}]}
        hint = price_check_hint(run, {**PRICING, "asOf": "2026-01-01"}, date(2026, 1, 2))
        self.assertEqual(hint, "No price for new; check with: update_pricing.py <synthetic> in[1m] new")


if __name__ == "__main__":
    unittest.main()
