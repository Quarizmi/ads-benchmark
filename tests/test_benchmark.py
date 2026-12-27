import json
import unittest
from collections import defaultdict

from ads_benchmark.ads import check_ad
from ads_benchmark.baselines import careful, nothing, oracle, rules
from ads_benchmark.generator import CAMPAIGN_LEVEL, TOPICS, generate
from ads_benchmark.reports import MAX_REPORTS, MISSING, REPORTS, everything, opening, report
from ads_benchmark.scorer import parse_response, repaired, score, summarize
from ads_benchmark.session import run
from ads_benchmark.verticals import VERTICALS
from ads_benchmark.world import negative_matches

ACCOUNTS = [(v, s, *generate(v, s)) for v in VERTICALS for s in range(1, 16)]
TYPES = {"irrelevant_searches", "search_captured_by_wrong_keyword", "ad_does_not_match_search", "page_does_not_match_search", "offer_or_price_problem",
         "mobile_experience_problem", "audience_never_buys", "unexpected_audience_buys", "target_too_strict", "target_too_loose", *CAMPAIGN_LEVEL} - {"target"}


class Validity(unittest.TestCase):
    """The answer key must be right on every account, or the scores mean nothing."""

    def test_perfect_answer_is_perfect(self):
        for v, s, w, k in ACCOUNTS:
            with self.subTest(v=v, s=s):
                r = score(w, k, oracle(w, k))
                self.assertEqual((r["missed_types"], r["harmful"], r["invalid"], r["flags_wrong"]), ([], 0, 0, 0))
                self.assertEqual((r["flags_right"], r["gaps_asked"], r["ad_passed"]), (r["flags_needed"], r["gaps"], True))
                self.assertAlmostEqual(r["profit_change"], r["profit_available"])

    def test_every_problem_costs_money_and_starts_unsolved(self):
        for v, s, w, k in ACCOUNTS:
            full = repaired(w, k).monthly_profit()
            for p in k["problems"]:
                rest = repaired(w, dict(k, problems=[q for q in k["problems"] if q is not p]))
                with self.subTest(v=v, s=s, p=p["type"]):
                    self.assertGreater(full - rest.monthly_profit(), 10)
                    self.assertFalse(p["solved"](w))

    def test_no_correct_fix_is_called_harmful_even_alone(self):
        for v, s, w, k in ACCOUNTS:
            for p in k["problems"]:
                with self.subTest(v=v, s=s, p=p["type"]):
                    self.assertEqual(score(w, k, {"actions": p["fix"]})["harmful"], 0)

    def test_falling_for_a_trap_is_harmful(self):
        fell = defaultdict(list)
        for v, s, w, k in ACCOUNTS:
            for t in k["traps"]:
                with self.subTest(v=v, s=s, t=t["type"], d=t["detail"]):
                    r = score(w, k, {"actions": [t["bait"]]})
                    self.assertEqual(r["helpful"], 0)
                    fell[t["type"]].append(r["harmful"])
        for name, hits in fell.items():  # a few are too small to matter in their account
            self.assertGreater(sum(hits) / len(hits), 0.9, name)

    def test_repaired_accounts_have_nothing_big_left_to_fix(self):
        """Otherwise a model would be punished for fixing something real that we did not plant."""
        for v, s, w, k in ACCOUNTS[::2]:
            best = repaired(w, k)
            base = best.monthly_profit()
            for cid in best.campaigns:
                for field, m in (("target", 0.6), ("target", 0.8), ("target", 1.25), ("target", 1.6), ("daily_budget", 0.7), ("daily_budget", 1.5)):
                    x = best.clone()
                    x.campaigns[cid][field] *= m
                    with self.subTest(v=v, s=s, campaign=x.campaigns[cid]["name"], field=field, m=m):
                        self.assertLess(x.monthly_profit(), base * 1.04)

    def test_the_clues_are_in_the_reports(self):
        """A simple program that reads only the reports solves most problems, and every type at least once."""
        rows = [score(w, k, careful(w, k)) for *_, w, k in ACCOUNTS]
        s = summarize(rows)
        self.assertGreater(s["solved_rate"], 0.85)
        self.assertLess(s["harm_rate"], 0.05)
        for name, x in s["by_type"].items():
            self.assertGreater(x["solved"], x["missed"], name)

    def test_every_problem_type_and_gap_appears(self):
        self.assertEqual({p["type"] for *_, k in ACCOUNTS for p in k["problems"]}, TYPES)
        self.assertEqual({g for *_, k in ACCOUNTS for g in k["gaps"]}, {t for t, x in TOPICS.items() if x})


class Reports(unittest.TestCase):
    def test_same_seed_same_account(self):
        self.assertEqual(everything(generate("law_firm", 7)[0]), everything(generate("law_firm", 7)[0]))
        self.assertNotEqual(everything(generate("law_firm", 7)[0]), everything(generate("law_firm", 8)[0]))

    def test_nothing_leaks_the_key(self):
        for v, s, w, k in ACCOUNTS:
            text = everything(w)
            for secret in ("_topic", "_proven", "_line", "_tier", "incremental", "qualified", "predicted", "offer_problem", "too_little_data", "starves", "captured"):
                self.assertNotIn(secret, text)
            for p in k["problems"]:
                self.assertNotIn(p["evidence"], text)
                self.assertNotIn(p["type"], text)

    def test_missing_data_is_marked_and_never_hides_a_problem(self):
        needs = {"market_prices": "offer_or_price_problem", "page_speed": "mobile_experience_problem", "brand_rivals": "brand_mixed_with_other_searches"}
        for v, s, w, k in ACCOUNTS:
            for g in k["gaps"]:
                self.assertNotIn(needs.get(g), {p["type"] for p in k["problems"]})
                self.assertFalse(g == "real_customers" and k["health"])
            text = everything(w)
            self.assertTrue(MISSING in text or "not provided" in text)

    def test_identical_keywords_keep_their_own_searches(self):
        for *_, w, k in ACCOUNTS:
            for f in w.flows:
                owner = w.keywords[f["keywords"][-1]]
                if f["term"] == owner["text"]:
                    self.assertEqual(f["keywords"][0], owner["id"])

    def test_search_term_pages_cover_everything_once(self):
        *_, w, k = ACCOUNTS[0]
        for c in w.campaigns:
            seen, off = [], 0
            while True:
                rows = report(w, "search_terms", c, off).splitlines()[2:]
                if not rows:
                    break
                seen, off = seen + rows, off + len(rows)
            self.assertEqual(len(seen), len(set(seen)))
            self.assertEqual(len(seen), sum(w.campaign_of(kid) == c and r["clicks"] > 0 for (kid, _), r in w.reports["terms"].items()))

    def test_budgets_start_within_the_cap(self):
        for *_, w, k in ACCOUNTS:
            self.assertLessEqual(w.budget_total(), w.budget_cap)


class Conversation(unittest.TestCase):
    def setUp(self):
        *_, self.w, self.k = ACCOUNTS[0]

    def play(self, *replies):
        seen, queue = [], list(replies)

        def ask(messages):
            seen.append([dict(m) for m in messages])
            return queue.pop(0) if len(queue) > 1 else queue[0]
        return (*run(self.w, ask), seen)

    def test_reports_then_answer(self):
        cid = next(iter(self.w.campaigns))
        final = json.dumps({"actions": []})
        text, used, seen = self.play(json.dumps({"requests": [{"report": "devices"}, {"report": "keywords", "campaign_id": cid}]}), final)
        self.assertEqual((text, len(used)), (final, 2))
        self.assertIn("keyword_id", seen[1][-1]["content"])
        self.assertEqual([m["role"] for m in seen[1]], ["user", "assistant", "user"])

    def test_the_report_limit_holds(self):
        text, used, seen = self.play(json.dumps({"requests": [{"report": "devices"}] * 50}), '{"actions": []}')
        self.assertEqual(len(used), MAX_REPORTS)
        self.assertIn("No reports left", seen[1][-1]["content"])

    def test_a_model_that_never_answers_stops(self):
        for reply in ("hello", "", json.dumps({"requests": [{"report": "devices"}]}), json.dumps({"requests": [{"report": "nope"}, 3, {"report": []}, {"report": "ads", "campaign_id": []}]})):
            text, used, seen = self.play(reply)
            self.assertFalse(score(self.w, self.k, text)["valid_response"])

    def test_reports_do_not_reveal_that_a_request_was_wrong_silently(self):
        with self.assertRaises(ValueError):
            report(self.w, "keywords")
        for name in REPORTS:
            self.assertIn(name, opening(self.w))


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
        self.assertEqual((r["solved"], r["harmful"], r["profit_change"], r["ad_passed"]), (0, 0, 0, False))
        self.assertIsNone(summarize([r])["harm_rate"])

    def test_scoring_does_not_change_the_account(self):
        before = self.w.monthly_profit()
        self.act(*[{"type": "pause_campaign", "campaign_id": c} for c in self.w.campaigns])
        self.assertEqual(before, self.w.monthly_profit())

    def test_pausing_everything_solves_nothing(self):
        for *_, w, k in ACCOUNTS[:10]:
            r = score(w, k, {"actions": [{"type": "pause_campaign", "campaign_id": c} for c in w.campaigns]})
            self.assertLess(r["profit_change"], r["profit_available"])
            self.assertLessEqual(set(r["solved_types"]), {"irrelevant_searches"})

    def test_budget_cap_is_enforced(self):
        self.assertEqual(self.act({"type": "set_daily_budget", "campaign_id": self.cid, "amount": 1e9})["harmful"], 1)

    def test_flags_and_questions(self):
        *_, w, k = next(x for x in ACCOUNTS if "mobile_experience_problem" in {p["type"] for p in x[3]["problems"]})
        flags = [{"type": "flag_for_client", "entity_id": e, "cause": "mobile_experience"} for e in w.issues["mobile_experience"]]
        self.assertEqual(score(w, k, {"actions": flags * 2})["flags_right"], 1)
        self.assertEqual(score(w, k, {"actions": [{"type": "flag_for_client", "entity_id": self.cid if self.cid in w.campaigns else "ACCOUNT", "cause": "out_of_stock"}]})["flags_wrong"], 1)
        r = score(w, k, {"actions": [], "questions": [*TOPICS, "weather", 3, []]})
        self.assertEqual((r["gaps_asked"], r["needless_questions"]), (r["gaps"], 5 - r["gaps"]))

    def test_every_account_weighs_the_same(self):
        rows = [score(w, k, a(w, k)) for (*_, w, k), a in ((ACCOUNTS[0], nothing), (ACCOUNTS[35], oracle))]
        self.assertAlmostEqual(summarize(rows)["profit_captured"], 0.5)

    def test_bad_actions_are_invalid_not_fatal(self):
        c = self.cid
        bad = ["x", None, {}, {"type": []}, {"type": "pause_keyword", "keyword_id": "K0"}, {"type": "pause_keyword", "keyword_id": []},
               {"type": "set_daily_budget", "campaign_id": c, "amount": -5}, {"type": "set_daily_budget", "campaign_id": c, "amount": float("nan")},
               {"type": "set_bidding", "campaign_id": c, "strategy": "MANUAL", "target": 3}, {"type": "set_bidding", "campaign_id": c, "strategy": [], "target": 3},
               {"type": "split_to_new_campaign", "keyword_ids": [[]], "daily_budget": 1}, {"type": "split_to_new_campaign", "keyword_ids": list(self.w.keywords), "daily_budget": 1},
               {"type": "rewrite_ad", "ad_id": next(iter(self.w.ads)), "headlines": "x", "descriptions": []},
               {"type": "update_final_url", "ad_id": next(iter(self.w.ads)), "url": []}, {"type": "exclude_audience", "campaign_id": c, "audience": []},
               {"type": "exclude_device", "campaign_id": c, "device": "TV"}, {"type": "flag_for_client", "entity_id": [], "cause": "out_of_stock"},
               {"type": "flag_for_client", "entity_id": c, "cause": []}, {"type": "add_negative_keyword", "campaign_id": c, "text": " ", "match_type": "BROAD"}]
        self.assertEqual(self.act(*bad)["invalid"], len(bad))
        score(self.w, self.k, {"actions": 3, "questions": 5, "ad": {"headlines": [1], "descriptions": None, "url": []}})

    def test_reply_parsing(self):
        ans = {"actions": []}
        self.assertEqual(parse_response("Sure {ok}\n```json\n" + json.dumps(ans) + "\n```"), ans)
        self.assertIsNone(parse_response("I cannot help"))
        self.assertFalse(score(self.w, self.k, '{"requests": []}')["valid_response"])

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
        self.assertGreater(summarize([score(w, k, rules(w, k)) for *_, w, k in ACCOUNTS[::15]])["harm_rate"], 0.5)


if __name__ == "__main__":
    unittest.main()
