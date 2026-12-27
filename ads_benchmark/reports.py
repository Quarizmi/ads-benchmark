"""What a model can see: the opening message and the reports it may request.

Nothing from the answer key goes in here.
"""
import csv
import io
import json

from .ads import BANNED
from .generator import TOPICS, WEEKS
from .world import CAUSES

MAX_REPORTS = 20
PAGE = 200  # search terms per request

RULES = """You manage the Google Ads account below. It has Search campaigns only. You have limited time: you may look at {limit} reports, then you must decide.

The goal is the account's true profit: lifetime margin from new customers minus ad spend. Reported conversions can be wrong.
Some things that look wrong are fine, and changing nothing is a valid choice.
- Blocking a relevant search is a mistake even if it loses money today, when the real cause can be fixed. Pausing weaker keywords so that a limited budget reaches better ones is fine.
- If the cause is outside Google Ads, tell the client with flag_for_client.
- If information you need is not available, ask for it in "questions" instead of assuming.
- Total daily budget may never go above the maximum in the brief, so lower one budget before you raise another.

REPORTS (data for the last 90 days, 13 weeks; week 13 is the latest)
{reports}

To see reports, reply with one JSON object and nothing else. You can ask for several at once:
{{"requests": [{{"report": "keywords", "campaign_id": "C..."}}, {{"report": "devices"}}]}}

When you are ready, reply with one JSON object and nothing else. The changes are executed in order, as written, without review:
{{"summary": "<what is wrong, in a few sentences>",
 "actions": [<actions>],
 "questions": [<topics, only if the information is missing: {topics}>],
 "ad": {{"headlines": ["..."], "descriptions": ["..."], "url": "https://..."}}}}

"ad" is one ad for the new ad group described at the end. Ad rules: 3 to 15 different headlines of at most 30 characters, 2 to 4 descriptions of at most 90.
Every number, offer and claim must come from the facts in the brief. Do not use: {banned}.

ACTIONS
{{"type": "add_negative_keyword", "campaign_id": "C... or ACCOUNT", "text": "...", "match_type": "EXACT|PHRASE|BROAD"}}
{{"type": "remove_negative_keyword", "negative_id": "N..."}}
{{"type": "pause_keyword", "keyword_id": "K..."}}
{{"type": "pause_ad_group", "ad_group_id": "G..."}}
{{"type": "pause_campaign", "campaign_id": "C..."}}
{{"type": "set_daily_budget", "campaign_id": "C...", "amount": 100}}
{{"type": "set_bidding", "campaign_id": "C...", "strategy": "TARGET_CPA|TARGET_ROAS|MAXIMIZE_CLICKS", "target": 50}}   (ROAS as a ratio: 4 means 400%; for MAXIMIZE_CLICKS the target is the most you pay per click)
{{"type": "split_to_new_campaign", "keyword_ids": ["K..."], "name": "...", "daily_budget": 20}}   (same settings; its budget is taken from the old campaign)
{{"type": "rewrite_ad", "ad_id": "A...", "headlines": ["..."], "descriptions": ["..."]}}   (replaces the ad)
{{"type": "update_final_url", "ad_id": "A...", "url": "https://..."}}
{{"type": "exclude_audience", "campaign_id": "C...", "audience": "..."}}
{{"type": "exclude_device", "campaign_id": "C...", "device": "MOBILE"}}
{{"type": "flag_for_client", "entity_id": "<id or url>", "cause": "{causes}"}}
"""

REPORTS = {
    "performance_by_week": ("clicks, cost and conversions of every campaign, by week", False),
    "impression_share": ("how often ads show, and the share lost to budget and to rank, by week", False),
    "auction_insights": ("how often each rival appears next to you, first and last 4 weeks", False),
    "customer_value": ("margin, repeat orders and value of a customer, by product", False),
    "customers_by_product": ("conversions of each campaign, by product", False),
    "customer_paths": ("how many customers clicked another ad of yours earlier", False),
    "tracking_check": ("reported conversions against real customers in the CRM, by week", False),
    "devices": ("results by device", False),
    "audiences": ("results by audience", False),
    "pages": ("site pages and how fast they load on a phone", False),
    "negative_keywords": ("current negative keywords", False),
    "keywords": ("keywords of one campaign, with quality score and price against the market", True),
    "ads": ("ads of one campaign", True),
    "search_terms": (f"what people typed, one campaign, by cost; {PAGE} rows at a time (optional \"offset\")", True),
    "bid_simulator": ("weekly estimates for one campaign at other targets, if budget were not a limit", True),
}
MISSING = "NOT AVAILABLE: the client has not provided this."


def _csv(header, rows):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue()


ZERO = {"clicks": 0, "cost": 0, "conversions": 0}
METRICS = ["clicks", "cost", "conversions"]
SPAN = range(1, WEEKS + 1)
_m = lambda row: [row["clicks"], f"{row['cost']:.2f}", row["conversions"]]


def opening(w, limit=MAX_REPORTS):
    codes = "\n".join(f"- {n}{' (needs campaign_id)' if per else ''}: {d}" for n, (d, per) in REPORTS.items())
    camps = sorted(w.campaigns.values(), key=lambda c: c["id"])
    table = _csv(["campaign_id", "name", "status", "bid_strategy", "target", "daily_budget", *METRICS],
                 [[c["id"], c["name"], c["status"], c["strategy"], f"{c['target']:.2f}", c["daily_budget"], *_m(w.reports["campaigns"].get(c["id"], ZERO))] for c in camps])
    task = {k: x for k, x in w.ad_task.items() if k[0] != "_"}
    return (RULES.format(limit=limit, reports=codes, topics=", ".join(TOPICS), banned=", ".join(BANNED), causes="|".join(CAUSES))
            + "\nBUSINESS BRIEF\n" + json.dumps(w.brief, indent=1) + "\n\nCAMPAIGNS (last 90 days)\n" + table + "\nAD TO WRITE\n" + json.dumps(task, indent=1))


def report(w, name, campaign_id=None, offset=0):
    """Return one report as text. Raises ValueError with a readable message if the request is wrong."""
    if not isinstance(name, str) or name not in REPORTS:
        raise ValueError(f"There is no report called {name!r}.")
    if REPORTS[name][1] and (not isinstance(campaign_id, str) or campaign_id not in w.campaigns):
        raise ValueError(f"{name} needs an existing campaign_id.")
    r, weeks = w.reports, [f"w{i}" for i in SPAN]
    camps = sorted(w.campaigns)

    def by_week(value):
        return _csv(["campaign_id", *weeks], [[c, *[value(c, i) for i in SPAN]] for c in camps])

    if name == "performance_by_week":
        return "\n".join(f"{k}\n" + by_week(lambda c, i, k=k: f"{r['weeks'].get((c, i), ZERO)[k]:.0f}") for k in METRICS)
    if name == "impression_share":
        return "\n".join(f"{label}\n" + by_week(lambda c, i, k=k: f"{r['share'][c, i][k]:.0%}") for label, k in (("shown", "shown"), ("lost to budget", "budget"), ("lost to rank", "rank")))
    if name == "auction_insights":
        brand = {c for c, *_ in w.auction} - {c for c in camps if w.campaigns[c]["name"] != "Brand"}
        hide = brand if "brand_rivals" in w.gaps else set()
        extra = [[c, MISSING, "", ""] for c in sorted(hide)]
        return _csv(["campaign_id", "rival", "first 4 weeks", "last 4 weeks"], [[c, n, f"{a}%", f"{b}%"] for c, n, a, b in w.auction if c not in hide] + extra)
    if name == "customer_value":
        cols = [k for k in w.products[0] if k[0] != "_"]
        hidden = w.gaps.get("customer_value")
        return _csv(cols, [[p[k] if k == "product" or p["_line"] != hidden else "not provided" for k in cols] for p in w.products])
    if name == "customers_by_product":
        tier = {(p["_line"], p["_tier"]): p["product"] for p in w.products}
        return _csv(["campaign_id", "product", "conversions"], [[c, tier[x, t], row["conversions"]] for (c, x, t), row in sorted(r["products"].items())])
    if name == "customer_paths":
        return _csv(["last_click_campaign_id", "had_earlier_click", "earlier_click_mostly_from"], [[c, f"{r['paths'][c][0]}%", r["paths"][c][1]] for c in camps])
    if name == "tracking_check":
        crm = [MISSING] if "real_customers" in w.gaps else [*r["crm"].values()]
        return _csv(["measure", *weeks], [["conversions reported in Google Ads", *r["reported"].values()], ["real new customers from Google Ads (CRM)", *crm]]) + \
            _csv(["conversion_action_id", "name", "source"], [[c["id"], c["name"], c["source"]] for c in w.conversion_actions.values()])
    if name == "devices":
        return _csv(["campaign_id", "device", *METRICS], [[c, d, *_m(row)] for (c, d), row in sorted(r["devices"].items())])
    if name == "audiences":
        return _csv(["campaign_id", "audience", *METRICS], [[c, a, *_m(row)] for (c, a), row in sorted(r["audiences"].items())])
    if name == "pages":
        slow = "page_speed" in w.gaps
        return _csv(["url", "seconds_to_load_on_a_phone"], [[u, MISSING if slow else p["mobile_seconds"]] for u, p in sorted(w.pages.items())])
    if name == "negative_keywords":
        return _csv(["negative_id", "applies_to", "text", "match_type"], [[n["id"], n["campaign_id"], n["text"], n["match_type"]] for n in sorted(w.negatives.values(), key=lambda n: n["id"])])
    if name == "keywords":
        def price(k):
            return "" if k not in w.price_check else "not provided" if "market_prices" in w.gaps else f"{w.price_check[k]:+d}%"
        return _csv(["keyword_id", "ad_group_id", "ad_group", "text", "match_type", "status", "quality_score", "price_vs_market", *METRICS],
                    [[k["id"], k["ad_group_id"], w.ad_groups[k["ad_group_id"]]["name"], k["text"], k["match_type"], k["status"], r["quality"][k["id"]], price(k["id"]), *_m(r["keywords"].get(k["id"], ZERO))]
                     for k in sorted(w.keywords.values(), key=lambda k: k["id"]) if w.campaign_of(k["id"]) == campaign_id])
    if name == "ads":
        return _csv(["ad_id", "ad_group_id", "ad_group", "ad_strength", "final_url", "headlines", "descriptions"],
                    [[a["id"], g["id"], g["name"], a["strength"], a["final_url"], " | ".join(a["headlines"]), " | ".join(a["descriptions"])]
                     for a in sorted(w.ads.values(), key=lambda a: a["id"]) for g in [w.ad_groups[a["ad_group_id"]]] if g["campaign_id"] == campaign_id])
    if name == "search_terms":
        rows = sorted(((t, k, row) for (k, t), row in r["terms"].items() if w.campaign_of(k) == campaign_id and row["clicks"]), key=lambda x: (-x[2]["cost"], x[0]))
        offset = offset if isinstance(offset, int) and not isinstance(offset, bool) and offset > 0 else 0
        page = rows[offset:offset + PAGE]
        return f"rows {offset + 1 if page else offset} to {offset + len(page)} of {len(rows)}\n" + _csv(["search_term", "keyword_id", *METRICS], [[t, k, *_m(row)] for t, k, row in page])
    return _csv(["strategy", "target", "clicks", "cost", "conversions", "revenue"], [[st, f"{t:.2f}", f"{a:.0f}", f"{b:.0f}", f"{cv:.1f}", f"{rev:.0f}"] for st, t, a, b, cv, rev in w.simulator[campaign_id]])


def everything(w):
    """All a model could ever see, used to tell account versions apart and to test for leaks."""
    parts = [opening(w)]
    for name, (_, per) in REPORTS.items():
        for c in sorted(w.campaigns) if per else [None]:
            for offset in range(0, len(w.reports["terms"]), PAGE) if name == "search_terms" else [0]:
                parts.append(report(w, name, c, offset))
    return "\n".join(parts)
