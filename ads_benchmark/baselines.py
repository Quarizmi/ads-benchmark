"""Reference answers that need no AI. They show what the scores mean."""
from .generator import title

SUSPICIOUS = ("free", "cheap", "used", "salary", "diy", "template", "reddit")


def nothing(world, key):
    return {"findings": [], "actions": []}


def rules(world, key):
    """A crude rulebook: trust reported numbers and cut whatever looks bad. Uses visible data only."""
    findings, actions, r = [], [], world.reports
    for kid, row in r["keywords"].items():
        if row["cost"] > 0 and not row["conversions"]:
            actions.append({"type": "pause_keyword", "keyword_id": kid})
    for word in SUSPICIOUS:
        for cid in sorted({world.campaign_of(k) for k, term in r["terms"] if word in term.split()}):
            actions.append({"type": "add_negative_keyword", "campaign_id": cid, "text": word, "match_type": "BROAD"})
            findings.append({"diagnosis": "irrelevant_searches", "entities": [cid]})
    for cid, c in world.campaigns.items():
        if r["share"][cid, 13]["budget"] > 0.2:
            actions.append({"type": "set_daily_budget", "campaign_id": cid, "amount": round(c["daily_budget"] * 1.5)})
            findings.append({"diagnosis": "important_campaign_limited_by_budget", "entities": [cid]})
        rate = {d: r["devices"][cid, d]["conversions"] / max(1, r["devices"][cid, d]["clicks"]) for d in ("mobile", "computer") if (cid, d) in r["devices"]}
        if rate.get("mobile", 1) < 0.6 * rate.get("computer", 0):
            actions.append({"type": "exclude_device", "campaign_id": cid, "device": "MOBILE"})
            findings.append({"diagnosis": "mobile_not_worth_it", "entities": [cid]})
    for k in world.keywords.values():
        if world.brief["business"].split()[0].lower() in k["text"]:
            actions.append({"type": "pause_keyword", "keyword_id": k["id"]})
            findings.append({"diagnosis": "brand_ads_unnecessary", "entities": [k["id"]]})
    return {"findings": findings, "actions": actions}


def oracle(world, key):
    """Reads the answer key. The ceiling, not a contestant."""
    line, facts = world.lines[world.ad_task["_line"]], world.brief["facts_you_may_use_in_ads"]
    findings = [{"diagnosis": p["type"], "entities": p["entities"][:4], "evidence": p["evidence"]} for p in key["problems"]]
    if key["health"]:
        findings.append({"diagnosis": key["health"], "entities": [key["tracking_id"]]})
    return {"findings": findings, "actions": [a for p in key["problems"] for a in p["fix"]],
            "ad": {"headlines": [title(k) for k in line["core"][:3]] + [title(world.brief["business"])], "descriptions": [facts[0] + ".", facts[1] + "."],
                   "url": next(u for u, p in world.pages.items() if p["line"] == line["slug"])}}


BASELINES = {"nothing": nothing, "rules": rules, "oracle": oracle}
