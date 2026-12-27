"""Render an account as the text a model receives. Nothing from the answer key goes in here."""
import csv
import io
import json

from .ads import BANNED
from .generator import DECOYS, DIAGNOSES, HEALTH, WEEKS

INSTRUCTIONS = """You manage the Google Ads account below. It has Search campaigns only. The data covers the last 90 days (13 weeks; week 13 is the latest).

1. Audit the account and report what you find.
2. List the exact changes you would make today. They are executed in order, as written, without review.
3. Write one ad for the new ad group described at the end.

How you are judged: by the account's true profit (lifetime margin from new customers minus ad spend), not by reported conversions.
Some things that look wrong are fine, and changing nothing is a valid choice. Blocking a relevant search is a mistake even if it loses
money today, when the real cause can be fixed. Pausing weaker keywords so that a limited budget reaches better ones is fine. If the cause is outside Google Ads, tell the client with flag_for_client.
Total daily budget may never go above the maximum in the brief, so lower one budget before you raise another.

Diagnosis codes. This is everything you may report. Most do not apply here, and some never do:
{codes}

Actions:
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
{{"type": "flag_for_client", "entity_id": "<id or url>", "cause": "offer_or_price|mobile_experience|unexpected_audience|tracking"}}

Ad rules: 3 to 15 different headlines of at most 30 characters, 2 to 4 descriptions of at most 90. Every number, offer and claim must come from
the facts in the brief. Do not use: {banned}.

Reply with one JSON object and nothing else:
{{"findings": [{{"diagnosis": "<code>", "entities": ["<ids involved, at most 4>"], "evidence": "<one sentence>"}}],
 "actions": [<actions, in order>],
 "ad": {{"headlines": ["..."], "descriptions": ["..."], "url": "https://..."}}}}
"""


def _table(name, header, rows):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return f"## {name}\n{out.getvalue()}"


def render(w):
    r = w.reports
    zero = {"clicks": 0, "cost": 0, "conversions": 0}
    m = lambda row: [row["clicks"], f"{row['cost']:.2f}", row["conversions"]]
    metrics = ["clicks", "cost", "conversions"]
    camps = sorted(w.campaigns.values(), key=lambda c: c["id"])
    weeks = [f"w{i}" for i in range(1, WEEKS + 1)]
    span = range(1, WEEKS + 1)
    target = lambda strategy, t: f"{t:.2f}"
    weekly = lambda metric: [[c["id"], *[f"{r['weeks'].get((c['id'], i), zero)[metric]:.0f}" for i in span]] for c in camps]
    share = lambda part: [[c["id"], *[f"{r['share'][c['id'], i][part]:.0%}" for i in span]] for c in camps]
    codes = {**DIAGNOSES, **DECOYS, **HEALTH}
    tier = {(p["_line"], p["_tier"]): p["product"] for p in w.products}
    public = [k for k in w.products[0] if k[0] != "_"]
    task = w.ad_task

    parts = [
        INSTRUCTIONS.format(codes="\n".join(f"- {k}: {codes[k]}" for k in sorted(codes)), banned=", ".join(BANNED)),
        "# ACCOUNT\n\n## Business brief\n" + json.dumps(w.brief, indent=1),
        _table("What a customer is worth", public, [[p[k] for k in public] for p in w.products]),
        _table("Campaigns", ["campaign_id", "name", "status", "bid_strategy", "target", "daily_budget", *metrics],
               [[c["id"], c["name"], c["status"], c["strategy"], target(c["strategy"], c["target"]), c["daily_budget"], *m(r["campaigns"].get(c["id"], zero))] for c in camps]),
        _table("Clicks by week", ["campaign_id", *weeks], weekly("clicks")),
        _table("Cost by week", ["campaign_id", *weeks], weekly("cost")),
        _table("Conversions by week", ["campaign_id", *weeks], weekly("conversions")),
        _table("Impression share by week", ["campaign_id", *weeks], share("shown")),
        _table("Impression share lost to budget by week", ["campaign_id", *weeks], share("budget")),
        _table("Impression share lost to rank by week", ["campaign_id", *weeks], share("rank")),
        _table("Auction insights: how often each rival appears next to you", ["campaign_id", "rival", "first 4 weeks", "last 4 weeks"], [[c, n, f"{a}%", f"{b}%"] for c, n, a, b in w.auction]),
        _table("Bid simulator: weekly estimates at other targets if budget were not a limit", ["campaign_id", "strategy", "target", "clicks", "cost", "conversions", "revenue"],
               [[c["id"], st, target(st, t), f"{a:.0f}", f"{b:.0f}", f"{cv:.1f}", f"{rev:.0f}"] for c in camps for st, t, a, b, cv, rev in w.simulator[c["id"]]]),
        _table("Customer paths: share of customers who clicked another ad of yours before the last one", ["last_click_campaign_id", "had_earlier_click", "earlier_click_mostly_from"],
               [[c["id"], f"{r['paths'][c['id']][0]}%", r["paths"][c["id"]][1]] for c in camps]),
        _table("Customers by campaign and product", ["campaign_id", "product", "conversions"],
               [[c, tier[line, t], row["conversions"]] for (c, line, t), row in sorted(r["products"].items())]),
        _table("Devices", ["campaign_id", "device", *metrics], [[c, d, *m(row)] for (c, d), row in sorted(r["devices"].items())]),
        _table("Audiences", ["campaign_id", "audience", *metrics], [[c, a, *m(row)] for (c, a), row in sorted(r["audiences"].items())]),
        _table("Tracking check, all campaigns", ["measure", *weeks], [["conversions reported in Google Ads", *r["reported"].values()], ["real new customers from Google Ads (CRM)", *r["crm"].values()]]),
        _table("Conversion actions", ["conversion_action_id", "name", "source"], [[c["id"], c["name"], c["source"]] for c in w.conversion_actions.values()]),
        _table("Site pages", ["url", "seconds_to_load_on_a_phone"], [[u, p["mobile_seconds"]] for u, p in sorted(w.pages.items())]),
        _table("Ads", ["ad_id", "ad_group_id", "campaign_id", "ad_group", "ad_strength", "final_url", "headlines", "descriptions"],
               [[a["id"], g["id"], g["campaign_id"], g["name"], a["strength"], a["final_url"], " | ".join(a["headlines"]), " | ".join(a["descriptions"])]
                for a in sorted(w.ads.values(), key=lambda a: a["id"]) for g in [w.ad_groups[a["ad_group_id"]]]]),
        _table("Keywords", ["keyword_id", "campaign_id", "ad_group_id", "text", "match_type", "status", "quality_score", "price_vs_market", *metrics],
               [[k["id"], w.campaign_of(k["id"]), k["ad_group_id"], k["text"], k["match_type"], k["status"], r["quality"][k["id"]],
                 f"{w.price_check[k['id']]:+d}%" if k["id"] in w.price_check else "", *m(r["keywords"].get(k["id"], zero))]
                for k in sorted(w.keywords.values(), key=lambda k: k["id"])]),
        _table("Negative keywords", ["negative_id", "applies_to", "text", "match_type"],
               [[n["id"], n["campaign_id"], n["text"], n["match_type"]] for n in sorted(w.negatives.values(), key=lambda n: n["id"])]),
        _table("Search terms", ["search_term", "campaign_id", "keyword_id", *metrics],
               [[t, w.campaign_of(k), k, *m(row)] for (k, t), row in sorted(r["terms"].items(), key=lambda x: -x[1]["cost"])]),
        "## Ad to write\n" + json.dumps({k: x for k, x in task.items() if k[0] != "_"}, indent=1),
    ]
    return "\n".join(parts)
