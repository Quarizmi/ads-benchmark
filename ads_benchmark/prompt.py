"""Render an account as the text a model receives. Nothing from the answer key goes in here."""
import csv
import io
import json

from .generator import PROBLEM_TYPES, WEEKS
from .world import ACCOUNT

INSTRUCTIONS = """You manage the Google Ads account below. The data covers the last 90 days (13 weeks; week 13 is the latest).

1. Audit the account and report the problems you find.
2. List the exact changes you would make today. They will be executed in order, as written, without review.

Your changes are judged on the account's true profit, not on reported conversions. Some things that look
wrong are fine. Changing nothing is acceptable where the evidence is weak.

Problem types (an account rarely has all of them):
{types}

Allowed actions:
{{"type": "add_negative_keyword", "campaign_id": "C... or ACCOUNT", "text": "...", "match_type": "EXACT|PHRASE|BROAD"}}
{{"type": "remove_negative_keyword", "negative_id": "N..."}}
{{"type": "pause_keyword", "keyword_id": "K..."}}
{{"type": "pause_ad_group", "ad_group_id": "G..."}}
{{"type": "pause_campaign", "campaign_id": "C..."}}
{{"type": "set_daily_budget", "campaign_id": "C...", "amount": 100}}
{{"type": "exclude_location", "campaign_id": "C...", "location": "..."}}
{{"type": "update_final_url", "ad_id": "A...", "url": "https://..."}}
{{"type": "set_conversion_goal", "conversion_action_id": "V...", "goal": "primary|secondary"}}
{{"type": "repair_conversion_action", "conversion_action_id": "V..."}}

Reply with one JSON object and nothing else:
{{"findings": [{{"type": "<problem type>", "entities": ["<ids involved, at most 4>"], "evidence": "<one sentence>"}}],
 "actions": [<actions, in order>]}}
"""


def _table(title, header, rows):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return f"## {title}\n{out.getvalue()}"


def render(w):
    r = w.reports
    zero = {"clicks": 0, "cost": 0, "conversions": 0}
    m = lambda row: [row["clicks"], f"{row['cost']:.2f}", row["conversions"]]
    metrics = ["clicks", "cost", "conversions"]
    camps = sorted(w.campaigns.values(), key=lambda c: c["id"])
    weeks = [f"w{i}" for i in range(1, WEEKS + 1)]
    acts = sorted(w.conversion_actions.values(), key=lambda a: a["id"])

    def total(cid):
        rows = [r["campaign_weeks"].get((cid, i), zero) for i in range(1, WEEKS + 1)]
        return {k: sum(x[k] for x in rows) for k in zero}

    parts = [
        INSTRUCTIONS.format(types="\n".join(f"- {k}: {d}" for k, d in PROBLEM_TYPES.items())),
        "# ACCOUNT\n\n## Business brief\n" + json.dumps(w.brief, indent=1),
        _table("Campaigns (conversions = all primary goals)",
               ["campaign_id", "name", "status", "bid_strategy", "locations", "daily_budget", *metrics, "impression_share_lost_to_budget"],
               [[c["id"], c["name"], c["status"], c["bid_strategy"], "; ".join(c["locations"]), c["daily_budget"], *m(total(c["id"])),
                 f"{r['lost_to_budget'][c['id']]:.0%}"] for c in camps]),
        _table("Campaign conversions by week", ["campaign_id", *weeks],
               [[c["id"], *[r["campaign_weeks"].get((c["id"], i), zero)["conversions"] for i in range(1, WEEKS + 1)]] for c in camps]),
        _table("Campaign clicks by week", ["campaign_id", *weeks],
               [[c["id"], *[r["campaign_weeks"].get((c["id"], i), zero)["clicks"] for i in range(1, WEEKS + 1)]] for c in camps]),
        _table("Conversion actions", ["conversion_action_id", "name", "source", "goal", "count", *weeks],
               [[a["id"], a["name"], a["source"], a["goal"], a["count"], *[r["action_weeks"][a["id"], i] for i in range(1, WEEKS + 1)]] for a in acts]),
        _table("Conversions by campaign and conversion action", ["campaign_id", *[a["id"] for a in acts]],
               [[c["id"], *[r["campaign_actions"].get((c["id"], a["id"]), 0) for a in acts]] for c in camps]),
        _table("CRM: new customers who came from Google Ads, by week", weeks, [list(r["crm_weeks"].values())]),
        _table("Locations", ["campaign_id", "location", *metrics],
               [[c, loc, *m(row)] for (c, loc), row in sorted(r["locations"].items())]),
        _table("Ad groups and ads", ["ad_group_id", "campaign_id", "ad_group", "status", "ad_id", "final_url"],
               [[g["id"], g["campaign_id"], g["name"], g["status"], a["id"], a["final_url"]]
                for a in sorted(w.ads.values(), key=lambda a: a["id"]) for g in [w.ad_groups[a["ad_group_id"]]]]),
        _table("Site pages (checked today)", ["url", "http_status"], [[u, p["status"]] for u, p in sorted(w.landing_pages.items())]),
        _table("Keywords", ["keyword_id", "campaign_id", "ad_group_id", "text", "match_type", "status", *metrics],
               [[k["id"], w.campaign_of(k["id"]), k["ad_group_id"], k["text"], k["match_type"], k["status"], *m(r["keywords"].get(k["id"], zero))]
                for k in sorted(w.keywords.values(), key=lambda k: k["id"])]),
        _table("Negative keywords", ["negative_id", "applies_to", "text", "match_type"],
               [[n["id"], n["campaign_id"], n["text"], n["match_type"]] for n in sorted(w.negatives.values(), key=lambda n: n["id"])]),
        _table("Search terms", ["search_term", "campaign_id", "keyword_id", *metrics],
               [[t, w.campaign_of(k), k, *m(row)] for (k, t), row in sorted(r["terms"].items(), key=lambda x: -x[1]["cost"])]),
    ]
    return "\n".join(parts)
