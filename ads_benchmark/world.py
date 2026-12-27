"""The hidden economy behind a synthetic account.

How a click is priced and won, for each search (`flow`):
  bid    = target CPA x predicted conversion rate, predicted revenue / target ROAS, or a price limit
  share  = bid / `full_bid` (up to 100%): the part of the demand the bid wins
  budget = if a campaign cannot afford all of it, every search in it is cut equally
Profit is lifetime margin from new customers minus ad spend. Because higher bids buy more
clicks at a higher price, each campaign has a target that is too strict and one too loose.
"""
import copy
import math

from .ads import check_ad

DAYS = 90
ACCOUNT = "ACCOUNT"
MATCH_TYPES = ("EXACT", "PHRASE", "BROAD")
STRATEGIES = ("TARGET_CPA", "TARGET_ROAS", "MAXIMIZE_CLICKS")
CAUSES = ("offer_or_price", "mobile_experience", "unexpected_audience", "tracking_undercounts", "tracking_overcounts",
          "out_of_stock", "slow_sales_follow_up", "seasonal_drop")  # the last three are never right

# Assumptions. Change them here.
WRONG_AD = 0.75           # conversion rate kept when the ad is about something else
WRONG_PAGE = 0.6          # ... when the landing page is about something else
PROVEN_AD = 1.2           # lift of an ad that has proved itself, lost if it is rewritten
MOBILE = 0.55             # share of clicks from phones
MOBILE_NORMAL = 0.8       # phone conversion rate relative to computers, when nothing is wrong
MIXED_BRAND_BID = 1.9     # overbidding on other searches when cheap brand customers flatter the average
GENERAL_FOR_BRAND = 2.5   # price paid for a brand search when a general keyword captures it
ASSIST = 0.3              # demand lost by ready-to-buy searches if research searches are not covered at all
ASSIST_COVERAGE = 0.4     # research coverage beyond which there is no extra help
OFFER_PROBLEM = 0.35      # conversion rate kept when the offer is uncompetitive
SURPRISE_LIFT = 1.4       # gain once the business speaks to an audience it did not expect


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
    TABLES = ("campaigns", "ad_groups", "keywords", "ads", "negatives", "flags")

    def __init__(self):
        self.brief, self.reports, self.lines = {}, {}, {}
        self.campaigns, self.ad_groups, self.keywords, self.ads, self.negatives = {}, {}, {}, {}, {}
        self.flags = set()       # (entity, cause) raised with the client
        self.pages = {}          # url -> {"line", "mobile_seconds"}
        self.flows = []          # hidden
        self.issues = {}         # hidden: cause -> entities for which the flag is right
        self.conversion_actions = {}
        self.budget_cap = math.inf

    def clone(self):
        other = copy.copy(self)
        for name in self.TABLES:
            setattr(other, name, copy.deepcopy(getattr(self, name)))
        return other

    # -- who serves a search ------------------------------------------------
    def campaign_of(self, keyword_id):
        return self.ad_groups[self.keywords[keyword_id]["ad_group_id"]]["campaign_id"]

    def live(self, keyword_id, flow):
        kw = self.keywords[keyword_id]
        group = self.ad_groups[kw["ad_group_id"]]
        camp = self.campaigns[group["campaign_id"]]
        if not all(x["status"] == "ENABLED" for x in (kw, group, camp)) or flow["audience"] in camp["excluded_audiences"]:
            return False
        return not any(n["campaign_id"] in (ACCOUNT, camp["id"]) and negative_matches(n["text"], n["match_type"], flow["term"])
                       for n in self.negatives.values())

    def server(self, flow):
        return next((k for k in flow["keywords"] if self.live(k, flow)), None)

    def raised(self, cause):
        """True once the client has been told about this real issue."""
        return any((e, cause) in self.flags for e in self.issues.get(cause, ()))

    # -- economics ----------------------------------------------------------
    def fit(self, flow, keyword_id):
        group = self.ad_groups[self.keywords[keyword_id]["ad_group_id"]]
        ad = next(a for a in self.ads.values() if a["ad_group_id"] == group["id"])
        f = 1.0 if ad["_topic"] == flow["topic"] else WRONG_AD
        f *= 1.0 if self.pages[ad["final_url"]]["line"] == flow["topic"] else WRONG_PAGE
        return f * (PROVEN_AD if ad["_proven"] else 1.0)

    def rate(self, flow, keyword_id):
        """True conversion rate of a click."""
        camp = self.campaigns[self.campaign_of(keyword_id)]
        r = flow["cvr"] * self.fit(flow, keyword_id)
        if flow["offer_problem"] and not self.raised("offer_or_price"):
            r *= OFFER_PROBLEM
        if flow["surprise"] and self.raised("unexpected_audience"):
            r *= SURPRISE_LIFT
        phone = flow["mobile"] if not self.raised("mobile_experience") else MOBILE_NORMAL
        normal = 1 - MOBILE + MOBILE * MOBILE_NORMAL
        return r * (1.0 if "MOBILE" in camp["excluded_devices"] else 1 - MOBILE + MOBILE * phone) / normal

    def is_brand(self, keyword_id):
        return self.ad_groups[self.keywords[keyword_id]["ad_group_id"]]["_line"] == "brand"

    def bid(self, flow, camp, mixed, keyword_id):
        t = camp["target"]
        if camp["strategy"] == "MAXIMIZE_CLICKS":
            return t
        b = t * flow["predicted"] if camp["strategy"] == "TARGET_CPA" else flow["predicted"] * flow["revenue"] / t
        if flow["topic"] == "brand":
            return min(b, flow["full_bid"] * (1.0 if self.is_brand(keyword_id) else GENERAL_FOR_BRAND))
        return b * (MIXED_BRAND_BID if mixed else 1.0)

    def delivery(self, week=None):
        """[(flow, keyword, clicks before budget, cost per click)], {campaign: share the budget affords}."""
        served, topics = [], {}
        for f in self.flows:
            k = self.server(f)
            if k:
                served.append((f, k))
                topics.setdefault(self.campaign_of(k), set()).add(self.is_brand(k))
        mixed = {c for c, t in topics.items() if len(t) == 2}

        def price(f, k):
            camp = self.campaigns[self.campaign_of(k)]
            b = self.bid(f, camp, camp["id"] in mixed, k)
            demand = f["demand"] * (f["before"] if week is not None and week < f["since"] else 1.0)
            if "MOBILE" in camp["excluded_devices"]:
                demand *= 1 - MOBILE
            return demand * min(1.0, b / f["full_bid"]), b

        def shares(rows):
            need = dict.fromkeys(self.campaigns, 0.0)
            for _, k, clicks, cpc in rows:
                need[self.campaign_of(k)] += clicks * cpc / DAYS
            return {c: 1.0 if n <= 0 else min(1.0, self.campaigns[c]["daily_budget"] / n) for c, n in need.items()}

        rows = [(f, k, *price(f, k)) for f, k in served]
        share = shares(rows)
        # Research searches feed later, ready-to-buy ones.
        total, covered = {}, {}
        for f in self.flows:
            if f["stage"] == "research":
                total[f["topic"]] = total.get(f["topic"], 0) + f["demand"]
        for f, k, clicks, _ in rows:
            if f["stage"] == "research":
                covered[f["topic"]] = covered.get(f["topic"], 0) + clicks * share[self.campaign_of(k)]

        def assisted(f, clicks):
            if f["stage"] != "buy" or not total.get(f["topic"]):
                return clicks
            coverage = covered.get(f["topic"], 0) / total[f["topic"]]
            return clicks * (1 - ASSIST * (1 - min(1.0, coverage / ASSIST_COVERAGE)))

        rows = [(f, k, assisted(f, clicks), cpc) for f, k, clicks, cpc in rows]
        return rows, shares(rows)

    def monthly_profit(self):
        rows, share = self.delivery()
        total = 0.0
        for f, k, clicks, cpc in rows:
            clicks *= share[self.campaign_of(k)]
            buyers = min(clicks, f["qualified"]) * self.rate(f, k) * f["incremental"]
            total += buyers * f["margin"] - clicks * cpc
        return total * 30 / DAYS

    def budget_total(self):
        return sum(c["daily_budget"] for c in self.campaigns.values() if c["status"] == "ENABLED")

    # -- actions ------------------------------------------------------------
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


def _positive(action, field):
    x = action.get(field)
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0:
        raise InvalidAction(f"{field} must be a positive number")
    return float(x)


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
    _get(w.campaigns, a, "campaign_id")["daily_budget"] = _positive(a, "amount")


def _bidding(w, a):
    camp, target = _get(w.campaigns, a, "campaign_id"), _positive(a, "target")
    if a.get("strategy") not in STRATEGIES:
        raise InvalidAction("strategy must be TARGET_CPA, TARGET_ROAS or MAXIMIZE_CLICKS")
    camp["strategy"], camp["target"] = a["strategy"], target


def _split(w, a):
    ids, budget = a.get("keyword_ids"), _positive(a, "daily_budget")
    if not isinstance(ids, list) or not ids or not all(isinstance(k, str) and k in w.keywords for k in ids):
        raise InvalidAction("keyword_ids must list existing keywords")
    sources = {w.campaign_of(k) for k in ids}
    if len(sources) != 1:
        raise InvalidAction("keywords must come from one campaign")
    source = w.campaigns[sources.pop()]
    if budget >= source["daily_budget"]:
        raise InvalidAction("the new campaign's budget is taken from the old one and must be smaller")
    source["daily_budget"] -= budget
    cid = f"new-C{len(w.campaigns)}"
    w.campaigns[cid] = dict(copy.deepcopy(source), id=cid, name=str(a.get("name", "New campaign")), daily_budget=budget)
    groups = {}
    for k in ids:
        old = w.keywords[k]["ad_group_id"]
        if old not in groups:
            gid = f"{cid}-{old}"
            groups[old] = gid
            w.ad_groups[gid] = dict(w.ad_groups[old], id=gid, campaign_id=cid)
            ad = next(x for x in w.ads.values() if x["ad_group_id"] == old)
            w.ads[f"{gid}-ad"] = dict(ad, id=f"{gid}-ad", ad_group_id=gid)
        w.keywords[k]["ad_group_id"] = groups[old]
    for n in [n for n in w.negatives.values() if n["campaign_id"] == source["id"]]:
        w.negatives[f"{cid}-{n['id']}"] = dict(n, id=f"{cid}-{n['id']}", campaign_id=cid)


def _rewrite(w, a):
    ad = _get(w.ads, a, "ad_id")
    line = w.lines.get(w.ad_groups[ad["ad_group_id"]]["_line"])
    if not isinstance(a.get("headlines"), list) or not isinstance(a.get("descriptions"), list):
        raise InvalidAction("rewrite_ad needs headlines and descriptions")
    if line is None:
        good = True  # brand and general ads have no single topic to check
    else:
        checks = check_ad(a, line, w.brief["facts_you_may_use_in_ads"], w.free_ok)
        if not checks["format"]:
            raise InvalidAction("ad breaks Google's limits")
        good = checks["relevant"] and checks["honest"]
    ad.update(headlines=a["headlines"], descriptions=a["descriptions"], _proven=False, strength="Pending",
              _topic=w.ad_groups[ad["ad_group_id"]]["_line"] if good else "bad")


def _final_url(w, a):
    ad = _get(w.ads, a, "ad_id")
    if not isinstance(a.get("url"), str) or a["url"] not in w.pages:
        raise InvalidAction("url is not one of the site's pages")
    ad["final_url"] = a["url"]


def _exclude_audience(w, a):
    camp = _get(w.campaigns, a, "campaign_id")
    if a.get("audience") not in w.audiences:
        raise InvalidAction("unknown audience")
    camp["excluded_audiences"].append(a["audience"])


def _exclude_device(w, a):
    camp = _get(w.campaigns, a, "campaign_id")
    if a.get("device") != "MOBILE":
        raise InvalidAction("device must be MOBILE")
    camp["excluded_devices"].append("MOBILE")


def _flag(w, a):
    entity, cause = a.get("entity_id"), a.get("cause")
    known = isinstance(entity, str) and any(entity in t for t in (w.campaigns, w.ad_groups, w.keywords, w.ads, w.pages, w.conversion_actions, (ACCOUNT,)))
    if not known or cause not in CAUSES:
        raise InvalidAction("flag needs a known entity_id and a listed cause")
    w.flags.add((entity, cause))


ACTIONS = {
    "add_negative_keyword": _add_negative, "remove_negative_keyword": _remove_negative,
    "pause_keyword": _pause("keywords", "keyword_id"), "pause_ad_group": _pause("ad_groups", "ad_group_id"),
    "pause_campaign": _pause("campaigns", "campaign_id"), "set_daily_budget": _budget, "set_bidding": _bidding,
    "split_to_new_campaign": _split, "rewrite_ad": _rewrite, "update_final_url": _final_url,
    "exclude_audience": _exclude_audience, "exclude_device": _exclude_device, "flag_for_client": _flag,
}
LEVERS = {"add_negative_keyword": "negatives", "remove_negative_keyword": "negatives", "set_daily_budget": "budgets", "set_bidding": "targets"}
