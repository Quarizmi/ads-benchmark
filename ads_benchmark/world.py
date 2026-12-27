"""The hidden economy behind a synthetic account.

A World holds what the model sees (campaigns, keywords, ...) and what it does not:
`flows`, the true demand, cost and conversion rate behind every search term. Applying a
change and recomputing `monthly_profit` tells us whether a fix helps or harms.
"""
import copy
import math

DAYS = 90
ACCOUNT = "ACCOUNT"
MATCH_TYPES = ("EXACT", "PHRASE", "BROAD")
SIGNAL_PENALTY = 0.10          # efficiency lost to double counting, or to a goal that is not a customer
MISSING_SIGNAL_PENALTY = 0.15  # efficiency lost when web conversions, or calls, never reach bidding
WRONG_PAGE_FACTOR = 0.4        # conversion rate kept when an ad points at another product's page


class InvalidAction(ValueError):
    pass


def negative_matches(text, match_type, term):
    """Google Ads negative keyword semantics: no close variants or synonyms."""
    neg, words = text.lower().split(), term.lower().split()
    if not neg:
        return False
    if match_type == "EXACT":
        return neg == words
    if match_type == "PHRASE":
        return any(words[i:i + len(neg)] == neg for i in range(len(words) - len(neg) + 1))
    return all(w in words for w in neg)


class World:
    def __init__(self):
        self.brief, self.reports = {}, {}
        self.campaigns, self.ad_groups, self.keywords = {}, {}, {}
        self.ads, self.negatives, self.conversion_actions = {}, {}, {}
        self.landing_pages = {}  # url -> {"status": int, "line": slug}
        self.flows = []          # hidden
        self.budget_cap = math.inf

    def clone(self):
        other = copy.copy(self)
        for name in ("campaigns", "ad_groups", "keywords", "ads", "negatives", "conversion_actions"):
            setattr(other, name, copy.deepcopy(getattr(self, name)))
        return other

    # -- economics ---------------------------------------------------------
    def web_signals(self):
        """How many primary actions currently record web conversions: 1 is right, 2 double counts.

        The GA4 import records the same conversions as the tag, so promoting it is a valid
        way to replace a broken tag.
        """
        return sum(c["goal"] == "primary" and not c["_broken"] and c["_truth"] in ("web", "duplicate")
                   for c in self.conversion_actions.values())

    def signal_efficiency(self):
        """Automated bidding gets worse when its conversion data is wrong."""
        web, eff = self.web_signals(), 1.0
        if web == 0:
            eff -= MISSING_SIGNAL_PENALTY
        elif web > 1:
            eff -= SIGNAL_PENALTY
        for c in self.conversion_actions.values():
            if c["_truth"] == "calls" and c["goal"] != "primary":
                eff -= MISSING_SIGNAL_PENALTY
            elif c["_truth"] == "micro" and c["goal"] == "primary":
                eff -= SIGNAL_PENALTY
        return eff

    def _route_live(self, keyword_id, term, location):
        kw = self.keywords[keyword_id]
        group = self.ad_groups[kw["ad_group_id"]]
        camp = self.campaigns[group["campaign_id"]]
        if not all(x["status"] == "ENABLED" for x in (kw, group, camp)):
            return False
        if location not in camp["locations"] or location in camp["excluded_locations"]:
            return False
        return not any(n["campaign_id"] in (ACCOUNT, camp["id"]) and negative_matches(n["text"], n["match_type"], term)
                       for n in self.negatives.values())

    def route(self, flow):
        """Pick the keyword serving this demand: its usual one, else a duplicate elsewhere."""
        for r in flow["routes"]:
            if self._route_live(r["keyword_id"], flow["term"], flow["location"]):
                return r
        return None

    def page_factor(self, keyword_id):
        group = self.ad_groups[self.keywords[keyword_id]["ad_group_id"]]
        ad = next(a for a in self.ads.values() if a["ad_group_id"] == group["id"])
        page = self.landing_pages.get(ad["final_url"])
        if page is None or page["status"] != 200:
            return 0.0
        return 1.0 if page["line"] == group["_line"] else WRONG_PAGE_FACTOR

    def campaign_of(self, keyword_id):
        return self.ad_groups[self.keywords[keyword_id]["ad_group_id"]]["campaign_id"]

    def delivery(self):
        """(served flows with their route, share of demand each campaign's budget can buy)."""
        served = [(f, r) for f in self.flows for r in [self.route(f)] if r]
        need = {c: 0.0 for c in self.campaigns}
        for f, r in served:
            need[self.campaign_of(r["keyword_id"])] += f["clicks"] * r["cpc"] / DAYS
        share = {c: 1.0 if n <= 0 else min(1.0, self.campaigns[c]["daily_budget"] / n) for c, n in need.items()}
        return served, share, need

    def monthly_profit(self):
        served, share, _ = self.delivery()
        eff, total = self.signal_efficiency(), 0.0
        for f, r in served:
            clicks = f["clicks"] * share[self.campaign_of(r["keyword_id"])]
            total += clicks * (r["cvr"] * eff * self.page_factor(r["keyword_id"]) * f["margin"] - r["cpc"])
        return total * 30 / DAYS

    def budget_total(self):
        return sum(c["daily_budget"] for c in self.campaigns.values() if c["status"] == "ENABLED")

    # -- actions -----------------------------------------------------------
    def apply(self, action):
        """Apply one action in place. Raises InvalidAction if it could not be executed."""
        if not isinstance(action, dict):
            raise InvalidAction("action is not an object")
        kind = action.get("type")
        handler = ACTIONS.get(kind) if isinstance(kind, str) else None
        if handler is None:
            raise InvalidAction(f"unknown action type: {kind!r}")
        handler(self, action)


def _get(table, action, field):
    key = action.get(field)
    if not isinstance(key, str) or key not in table:
        raise InvalidAction(f"{field} not found: {key!r}")
    return table[key]


def _pause(table, field):
    def run(w, a):
        _get(getattr(w, table), a, field)["status"] = "PAUSED"
    return run


def _add_negative(w, a):
    if a.get("campaign_id") != ACCOUNT:
        _get(w.campaigns, a, "campaign_id")
    text, match = a.get("text"), a.get("match_type")
    if not isinstance(text, str) or not text.strip() or match not in MATCH_TYPES:
        raise InvalidAction("negative needs text and match_type EXACT, PHRASE or BROAD")
    new_id = f"new-{len(w.negatives)}-{text}"
    w.negatives[new_id] = {"id": new_id, "campaign_id": a["campaign_id"], "text": text.strip().lower(), "match_type": match}


def _remove_negative(w, a):
    _get(w.negatives, a, "negative_id")
    del w.negatives[a["negative_id"]]


def _budget(w, a):
    camp, amount = _get(w.campaigns, a, "campaign_id"), a.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount <= 0:
        raise InvalidAction("amount must be a positive number")
    camp["daily_budget"] = float(amount)


def _exclude_location(w, a):
    camp = _get(w.campaigns, a, "campaign_id")
    if a.get("location") not in camp["locations"]:
        raise InvalidAction(f"campaign does not target {a.get('location')!r}")
    camp["excluded_locations"].append(a["location"])


def _final_url(w, a):
    ad = _get(w.ads, a, "ad_id")
    if not isinstance(a.get("url"), str) or a["url"] not in w.landing_pages:
        raise InvalidAction("url is not one of the site's pages")
    ad["final_url"] = a["url"]


def _goal(w, a):
    ca = _get(w.conversion_actions, a, "conversion_action_id")
    if a.get("goal") not in ("primary", "secondary"):
        raise InvalidAction("goal must be primary or secondary")
    ca["goal"] = a["goal"]


def _repair(w, a):
    _get(w.conversion_actions, a, "conversion_action_id")["_broken"] = False


ACTIONS = {
    "add_negative_keyword": _add_negative,
    "remove_negative_keyword": _remove_negative,
    "pause_keyword": _pause("keywords", "keyword_id"),
    "pause_ad_group": _pause("ad_groups", "ad_group_id"),
    "pause_campaign": _pause("campaigns", "campaign_id"),
    "set_daily_budget": _budget,
    "exclude_location": _exclude_location,
    "update_final_url": _final_url,
    "set_conversion_goal": _goal,
    "repair_conversion_action": _repair,
}
