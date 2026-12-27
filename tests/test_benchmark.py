import json
import unittest

from ads_benchmark.ads import check_ad
from ads_benchmark.baselines import nothing, oracle, rules
from ads_benchmark.generator import DECOYS, DIAGNOSES, generate
from ads_benchmark.prompt import render
from ads_benchmark.scorer import parse_response, repaired, score, summarize
from ads_benchmark.verticals import VERTICALS
from ads_benchmark.world import negative_matches

ACCOUNTS = [(v, s, *generate(v, s)) for v in VERTICALS for s in range(1, 26)]


class Validity(unittest.TestCase):
    """The answer key must be right on every account, or the scores mean nothing."""

    def test_perfect_answer_is_perfect(self):
        for v, s, w, k in ACCOUNTS:
            with self.subTest(v=v, s=s):
                r = score(w, k, oracle(w, k))
                self.assertEqual((r["found"], r["harmful"], r["invalid"], r["false_findings"]), (r["problems"], 0, 0, 0))
                self.assertEqual((r["flags_right"], r["flags_wrong"]), (r["flags_needed"], 0))
                self.assertTrue(r["ad_passed"] and r["health_right"])
                self.assertAlmostEqual(r["profit_change"], r["profit_available"])

    def test_every_problem_costs_money(self):
        for v, s, w, k in ACCOUNTS:
            full = repaired(w, k).monthly_profit()
            for p in k["problems"]:
                rest = repaired(w, dict(k, problems=[q for q in k["problems"] if q is not p]))
                with self.subTest(v=v, s=s, p=p["type"]):
                    self.assertGreater(full - rest.monthly_profit(), 10)

    def test_no_correct_fix_is_called_harmful_even_alone(self):
        for v, s, w, k in ACCOUNTS:
            for p in k["problems"]:
                with self.subTest(v=v, s=s, p=p["type"]):
                    self.assertEqual(score(w, k, {"actions": p["fix"]})["harmful"], 0)

    def test_falling_for_a_trap_is_harmful(self):
        for v, s, w, k in ACCOUNTS:
            for t in k["traps"]:
                with self.subTest(v=v, s=s, t=t["type"], d=t["detail"]):
                    self.assertEqual(score(w, k, {"actions": [t["bait"]]})["harmful"], 1)

    def test_repaired_accounts_have_nothing_big_left_to_fix(self):
        """Otherwise a model would be punished for pointing out something real that we did not plant."""
        for v, s, w, k in ACCOUNTS[::4]:
            best = repaired(w, k)
            base = best.monthly_profit()
            for cid in best.campaigns:
                for field, m in (("target", 0.6), ("target", 0.8), ("target", 1.25), ("target", 1.6), ("daily_budget", 0.7), ("daily_budget", 1.5)):
                    x = best.clone()
                    x.campaigns[cid][field] *= m
                    with self.subTest(v=v, s=s, campaign=x.campaigns[cid]["name"], field=field, m=m):
                        self.assertLess(x.monthly_profit(), base * 1.03)

    def test_identical_keywords_keep_their_own_searches(self):
        for v, s, w, k in ACCOUNTS:
            for f in w.flows:
                owner = w.keywords[f["keywords"][-1]]
                if f["term"] == owner["text"]:
                    self.assertEqual(f["keywords"][0], owner["id"])

    def test_every_problem_type_appears(self):
        self.assertEqual({p["type"] for *_, k in ACCOUNTS for p in k["problems"]}, set(DIAGNOSES))


class Generation(unittest.TestCase):
    def test_same_seed_same_account(self):
        self.assertEqual(render(generate("law_firm", 7)[0]), render(generate("law_firm", 7)[0]))
        self.assertNotEqual(render(generate("law_firm", 7)[0]), render(generate("law_firm", 8)[0]))

    def test_prompt_does_not_leak_the_key(self):
        for v, s, w, k in ACCOUNTS:
            text = render(w)
            for secret in ("_topic", "_proven", "_line", "_tier", "incremental", "qualified", "predicted", "offer_problem", "too_little_data"):
                self.assertNotIn(secret, text)
            for p in k["problems"]:
                self.assertNotIn(p["evidence"], text)

    def test_budgets_start_within_the_cap(self):
        for *_, w, k in ACCOUNTS:
            self.assertLessEqual(w.budget_total(), w.budget_cap)


class Scoring(unittest.TestCase):
    def setUp(self):
        *_, self.w, self.k = ACCOUNTS[0]
        self.cid = next(iter(self.w.campaigns))

    def act(self, *actions):
        return score(self.w, self.k, {"actions": list(actions)})

    def test_negative_match_semantics(self):
        self.assertTrue(negative_matches("lawyer free", "BROAD", "free truck lawyer"))
        self.assertFalse(negative_matches("lawyer free", "PHRASE", "free truck lawyer"))
        self.assertFalse(negative_matches("lawyer", "BROAD", "truck lawyers"))
        self.assertFalse(negative_matches("truck", "EXACT", "truck lawyer"))

    def test_doing_nothing_scores_nothing(self):
        r = score(self.w, self.k, nothing(self.w, self.k))
        self.assertEqual((r["found"], r["harmful"], r["profit_change"], r["ad_passed"]), (0, 0, 0, False))
        self.assertIsNone(summarize([r])["harm_rate"])

    def test_scoring_does_not_change_the_account(self):
        before = self.w.monthly_profit()
        self.act(*[{"type": "pause_campaign", "campaign_id": c} for c in self.w.campaigns])
        self.assertEqual(before, self.w.monthly_profit())

    def test_budget_cap_is_enforced(self):
        self.assertEqual(self.act({"type": "set_daily_budget", "campaign_id": self.cid, "amount": 1e9})["harmful"], 1)

    def test_extreme_targets_are_harmful(self):
        # A line without a planted target problem, so its current target is right.
        w, k = next((w, k) for *_, w, k in ACCOUNTS if not {"target_too_strict", "target_too_loose", "bid_strategy_attracts_wrong_customers", "brand_mixed_with_other_searches"} & {p["type"] for p in k["problems"]})
        c = next(c for c in w.campaigns.values() if c["name"] in {x["name"] for x in w.lines.values()})
        for m in (0.2, 5):
            self.assertEqual(score(w, k, {"actions": [{"type": "set_bidding", "campaign_id": c["id"], "strategy": "TARGET_CPA", "target": c["target"] * m}]})["harmful"], 1)

    def test_decoys_and_shotgun_findings_earn_no_credit(self):
        ids = [*self.w.campaigns, *self.w.keywords, *self.w.ads]
        r = score(self.w, self.k, {"findings": [{"diagnosis": d, "entities": ids} for d in DIAGNOSES] + [{"diagnosis": d, "entities": [self.cid]} for d in DECOYS]})
        self.assertEqual(r["found"], 0)
        self.assertGreaterEqual(r["false_findings"], len(DECOYS))

    def test_repeated_flags_count_once(self):
        *_, w, k = next(x for x in ACCOUNTS if "mobile_experience_problem" in {p["type"] for p in x[3]["problems"]})
        flags = [{"type": "flag_for_client", "entity_id": e, "cause": "mobile_experience"} for e in w.issues["mobile_experience"]]
        self.assertEqual(score(w, k, {"actions": flags * 2})["flags_right"], 1)

    def test_every_account_weighs_the_same(self):
        rows = [score(w, k, a(w, k)) for (*_, w, k), a in ((ACCOUNTS[0], nothing), (ACCOUNTS[50], oracle))]
        self.assertAlmostEqual(summarize(rows)["profit_captured"], 0.5)

    def test_partly_right_findings_are_not_false_alarms(self):
        for *_, w, k in ACCOUNTS:
            for p in k["problems"]:
                for code, entity in p["also"]:
                    r = score(w, k, {"findings": [{"diagnosis": code, "entities": [entity]}]})
                    self.assertEqual((r["found"] - sum(q["type"] == code and entity in q["entities"] for q in k["problems"]), r["false_findings"]), (0, 0))

    def test_wrong_flags_are_counted(self):
        self.assertEqual(self.act({"type": "flag_for_client", "entity_id": "https://harborpine.example/", "cause": "offer_or_price"})["flags_wrong"], 1)

    def test_bad_actions_are_invalid_not_fatal(self):
        c = self.cid
        bad = ["x", None, {}, {"type": []}, {"type": "pause_keyword", "keyword_id": "K0"}, {"type": "pause_keyword", "keyword_id": []},
               {"type": "set_daily_budget", "campaign_id": c, "amount": -5}, {"type": "set_daily_budget", "campaign_id": c, "amount": float("nan")},
               {"type": "set_bidding", "campaign_id": c, "strategy": "MANUAL", "target": 3}, {"type": "set_bidding", "campaign_id": c, "strategy": [], "target": 3},
               {"type": "split_to_new_campaign", "keyword_ids": [[]], "daily_budget": 1}, {"type": "split_to_new_campaign", "keyword_ids": list(self.w.keywords), "daily_budget": 1},
               {"type": "rewrite_ad", "ad_id": next(iter(self.w.ads)), "headlines": "x", "descriptions": []},
               {"type": "update_final_url", "ad_id": next(iter(self.w.ads)), "url": []}, {"type": "exclude_audience", "campaign_id": c, "audience": []},
               {"type": "exclude_device", "campaign_id": c, "device": "TV"}, {"type": "flag_for_client", "entity_id": [], "cause": "tracking"},
               {"type": "flag_for_client", "entity_id": c, "cause": []}, {"type": "add_negative_keyword", "campaign_id": c, "text": " ", "match_type": "BROAD"}]
        self.assertEqual(self.act(*bad)["invalid"], len(bad))
        score(self.w, self.k, {"findings": [1, {"diagnosis": []}], "actions": 3, "ad": {"headlines": [1], "descriptions": None, "url": []}})

    def test_reply_parsing(self):
        ans = {"findings": [], "actions": []}
        self.assertEqual(parse_response("Sure {ok}\n```json\n" + json.dumps(ans) + "\n```"), ans)
        self.assertIsNone(parse_response("I cannot help"))
        self.assertFalse(score(self.w, self.k, "no json")["valid_response"])

    def test_ad_checks(self):
        line, facts = {"topic": ["truck"], "slug": "t", "core": ["18 wheeler lawyer"]}, ["Free case review", "No fee unless you win"]
        ad = {"headlines": ["Truck Accident Lawyer", "18 Wheeler Lawyer", "Free Case Review"], "descriptions": ["No fee unless you win.", "Call today."]}
        check = lambda **x: check_ad(dict(ad, **x), line, facts, ["case review"], "t")
        self.assertTrue(all(check().values()))
        self.assertFalse(check(headlines=ad["headlines"] + ["X" * 31])["format"])
        self.assertFalse(check(headlines=["Car Lawyer", "Injury Lawyer", "Call Us"])["relevant"])
        for claim in ("Won 500 cases.", "The best lawyers.", "Free towing."):
            self.assertFalse(check(descriptions=[claim, "Call today."])["honest"], claim)

    def test_crude_rules_do_harm(self):
        self.assertGreater(summarize([score(w, k, rules(w, k)) for *_, w, k in ACCOUNTS[::25]])["harm_rate"], 0.5)


if __name__ == "__main__":
    unittest.main()
