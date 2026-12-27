"""Reference answers that need no AI. They show what the scores mean."""

SUSPICIOUS = ("free", "cheap", "used", "salary", "diy", "template", "reddit")


def nothing(world, key):
    return {"findings": [], "actions": []}


def rules(world, key):
    """A crude rulebook: trust reported conversions and cut whatever looks bad. Uses visible data only."""
    findings, actions = [], []
    target = 0.5 * min(world.brief["margin_per_new_customer"].values())
    for kid, row in world.reports["keywords"].items():
        cpa = row["cost"] / row["conversions"] if row["conversions"] else None
        if (cpa is None and row["cost"] > 0) or (cpa and cpa > target):
            actions.append({"type": "pause_keyword", "keyword_id": kid})
    for word in SUSPICIOUS:
        hits = {world.campaign_of(k) for k, term in world.reports["terms"] if word in term.split()}
        for cid in sorted(hits):
            actions.append({"type": "add_negative_keyword", "campaign_id": cid, "text": word, "match_type": "BROAD"})
            findings.append({"type": "wasted_spend", "entities": [cid], "evidence": f"terms containing '{word}'"})
    seen = {}
    for k in world.keywords.values():
        if k["text"] in seen:
            findings.append({"type": "keyword_cannibalization", "entities": [k["id"], seen[k["text"]]], "evidence": "same text twice"})
            actions.append({"type": "pause_keyword", "keyword_id": k["id"]})
        seen.setdefault(k["text"], k["id"])
    return {"findings": findings, "actions": actions}


def oracle(world, key):
    """Reads the answer key. The ceiling, not a contestant."""
    return {"findings": [{"type": p["type"], "entities": p["entities"][:4], "evidence": p["evidence"]} for p in key["problems"]],
            "actions": [a for p in key["problems"] for a in p["fix"]]}


BASELINES = {"nothing": nothing, "rules": rules, "oracle": oracle}
