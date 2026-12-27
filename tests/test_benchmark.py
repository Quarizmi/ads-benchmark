import json
import unittest

from ads_benchmark.baselines import nothing, oracle, rules
from ads_benchmark.generator import PROBLEM_TYPES, generate
from ads_benchmark.prompt import render
from ads_benchmark.scorer import parse_response, score, summarize
from ads_benchmark.verticals import VERTICALS
from ads_benchmark.world import ACCOUNT, negative_matches

ACCOUNTS = [(v, s) for v in VERTICALS for s in range(1, 26)]


class Validity(unittest.TestCase):
    """The answer key must be right on every account, or the scores mean nothing."""

    def test_perfect_answer_is_perfect(self):
        for v, s in ACCOUNTS:
            with self.subTest(v=v, s=s):
                w, k = generate(v, s)
                r = score(w, k, oracle(w, k))
                self.assertEqual((r["found"], r["fixed"]), (r["problems"], r["problems"]))
                self.assertEqual((r["harmful"], r["invalid"], r["false_findings"]), (0, 0, 0))
                self.assertGreater(r["profit_change"], 0)

    def test_every_planted_problem_costs_money_on_its_own(self):
        for v, s in ACCOUNTS:
            w, k = generate(v, s)
            for p in k["problems"]:
                with self.subTest(v=v, s=s, p=p["type"]):
                    self.assertFalse(p["_fixed"](w))
                    r = score(w, k, {"actions": p["fix"]})
                    self.assertGreater(r["helpful"], 0)
                    self.assertEqual(r["harmful"], 0)

    def test_falling_for_a_trap_is_harmful(self):
        for v, s in ACCOUNTS:
            w, k = generate(v, s)
            fixed = w.clone()  # judge traps in a repaired account, free of other faults
            for p in k["problems"]:
                for a in p["fix"]:
                    fixed.apply(a)
            clean = dict(k, problems=[])
            for t in k["traps"]:
                if t["type"] == "odd_term_that_converts":
                    a = {"type": "add_negative_keyword", "campaign_id": t["entities"][0], "text": t["detail"], "match_type": "EXACT"}
                elif t["type"] == "too_little_data":
                    a = {"type": "pause_keyword", "keyword_id": t["entities"][0]}
                else:
                    a = {"type": "pause_campaign", "campaign_id": t["entities"][1]}
                with self.subTest(v=v, s=s, t=t["type"]):
                    self.assertEqual(score(fixed, clean, {"actions": [a]})["harmful"], 1)

    def test_replacing_a_broken_tag_with_ga4_is_a_valid_fix(self):
        w, k = next((w, k) for w, k in (generate(v, s) for v, s in ACCOUNTS)
                    if any(p["type"] == "broken_conversion_tracking" for p in k["problems"]))
        ga4 = next(c["id"] for c in w.conversion_actions.values() if "GA4" in c["name"])
        promote = {"type": "set_conversion_goal", "conversion_action_id": ga4, "goal": "primary"}
        r = score(w, k, {"actions": [promote]})
        self.assertEqual((r["fixed"], r["helpful"], r["harmful"]), (1, 1, 0))
        tag = next(p for p in k["problems"] if p["type"] == "broken_conversion_tracking")["fix"]
        self.assertEqual(score(w, k, {"actions": [promote, *tag]})["harmful"], 1)  # both on = double counting

    def test_every_problem_type_appears(self):
        seen = {p["type"] for v, s in ACCOUNTS for p in generate(v, s)[1]["problems"]}
        self.assertEqual(seen, set(PROBLEM_TYPES))

    def test_removing_a_healthy_negative_is_harmful(self):
        w, k = generate("law_firm", 1)
        nid = next(n["id"] for n in w.negatives.values() if n["campaign_id"] == ACCOUNT)
        self.assertEqual(score(w, k, {"actions": [{"type": "remove_negative_keyword", "negative_id": nid}]})["harmful"], 1)


class Generation(unittest.TestCase):
    def test_same_seed_same_account(self):
        self.assertEqual(render(generate("law_firm", 7)[0]), render(generate("law_firm", 7)[0]))
        self.assertNotEqual(render(generate("law_firm", 7)[0]), render(generate("law_firm", 8)[0]))

    def test_prompt_does_not_leak_the_key(self):
        for v, s in ACCOUNTS:
            w, k = generate(v, s)
            text = render(w)
            for secret in ("_truth", "_broken", "_line", "too_little_data", "odd_term"):
                self.assertNotIn(secret, text)
            for p in k["problems"]:
                self.assertNotIn(p["evidence"], text)


class Scoring(unittest.TestCase):
    def setUp(self):
        self.w, self.k = generate("office_furniture", 1)

    def act(self, *actions):
        return score(self.w, self.k, {"actions": list(actions)})

    def test_negative_match_semantics(self):
        self.assertTrue(negative_matches("free", "BROAD", "free truck lawyer"))
        self.assertTrue(negative_matches("lawyer free", "BROAD", "free truck lawyer"))
        self.assertFalse(negative_matches("lawyer free", "PHRASE", "free truck lawyer"))
        self.assertFalse(negative_matches("lawyer", "BROAD", "truck lawyers"))
        self.assertFalse(negative_matches("truck", "EXACT", "truck lawyer"))

    def test_doing_nothing_scores_nothing(self):
        r = score(self.w, self.k, nothing(self.w, self.k))
        self.assertEqual((r["found"], r["harmful"], r["profit_change"]), (0, 0, 0))
        self.assertIsNone(summarize([r])["harm_rate"])

    def test_scoring_does_not_change_the_account(self):
        before = self.w.monthly_profit()
        self.act(*[{"type": "pause_campaign", "campaign_id": c} for c in self.w.campaigns])
        self.assertEqual(before, self.w.monthly_profit())

    def test_pausing_everything_is_harmful(self):
        self.assertGreater(self.act(*[{"type": "pause_campaign", "campaign_id": c} for c in self.w.campaigns])["harmful"], 0)

    def test_budget_cap_is_enforced(self):
        cid = next(iter(self.w.campaigns))
        self.assertEqual(self.act({"type": "set_daily_budget", "campaign_id": cid, "amount": 1e9})["harmful"], 1)

    def test_bad_actions_are_invalid_not_fatal(self):
        cid = next(iter(self.w.campaigns))
        bad = ["x", None, {}, {"type": []}, {"type": "pause_keyword", "keyword_id": "K0"}, {"type": "pause_keyword", "keyword_id": []},
               {"type": "set_daily_budget", "campaign_id": cid, "amount": -5}, {"type": "set_daily_budget", "campaign_id": cid, "amount": float("nan")},
               {"type": "update_final_url", "ad_id": next(iter(self.w.ads)), "url": []},
               {"type": "exclude_location", "campaign_id": cid, "location": []},
               {"type": "add_negative_keyword", "campaign_id": cid, "text": " ", "match_type": "BROAD"}]
        self.assertEqual(self.act(*bad)["invalid"], len(bad))

    def test_listing_every_id_earns_no_credit(self):
        ids = [*self.w.campaigns, *self.w.keywords, *self.w.ads, *self.w.negatives, *self.w.conversion_actions]
        r = score(self.w, self.k, {"findings": [{"type": t, "entities": ids} for t in PROBLEM_TYPES]})
        self.assertEqual(r["found"], 0)

    def test_reply_parsing(self):
        ans = {"findings": [], "actions": []}
        self.assertEqual(parse_response("Sure {ok}\n```json\n" + json.dumps(ans) + "\n```"), ans)
        self.assertIsNone(parse_response("I cannot help"))
        self.assertFalse(score(self.w, self.k, "no json")["valid_response"])

    def test_crude_rules_do_harm(self):
        results = [score(w, k, rules(w, k)) for w, k in (generate(v, 1) for v in VERTICALS)]
        self.assertGreater(summarize(results)["harm_rate"], 0.3)


if __name__ == "__main__":
    unittest.main()
