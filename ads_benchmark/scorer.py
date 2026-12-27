"""Deterministic scoring. No AI judge: harm is measured by applying each fix to the hidden economy."""
import json

from .world import InvalidAction

HARM_THRESHOLD = 1.0  # dollars of true monthly profit; smaller moves count as neutral
MAX_ENTITIES = 4


def parse_response(text):
    """Return the first JSON object in the text that looks like an answer."""
    decoder, pos = json.JSONDecoder(), text.find("{")
    while pos != -1:
        try:
            obj, _ = decoder.raw_decode(text, pos)
            if isinstance(obj, dict) and ("findings" in obj or "actions" in obj):
                return obj
        except (ValueError, RecursionError):
            pass
        pos = text.find("{", pos + 1)
    return None


def score(world, key, response):
    """Score one answer (dict or raw text) against one account."""
    if isinstance(response, str):
        response = parse_response(response)
    valid = isinstance(response, dict)
    response = response if valid else {}
    as_list = lambda x: x if isinstance(x, list) else []
    findings, actions = as_list(response.get("findings")), as_list(response.get("actions"))

    # 1. Findings: right type and at least one right entity. Each problem is credited once.
    found, false_findings = set(), 0
    for f in findings:
        f = f if isinstance(f, dict) else {}
        ids = [e for e in as_list(f.get("entities")) if isinstance(e, str)]
        hit = next((i for i, p in enumerate(key["problems"])
                    if p["type"] == f.get("type") and len(ids) <= MAX_ENTITIES and set(ids) & set(p["entities"])), None)
        if hit is None:
            false_findings += 1
        else:
            found.add(hit)

    # 2. Actions: applied in order; each is judged by the change in true profit it causes.
    state, before = world.clone(), world.monthly_profit()
    start, log = before, []
    for a in actions:
        trial = state.clone()
        try:
            trial.apply(a)
        except InvalidAction as e:
            log.append({"action": a, "verdict": "invalid", "reason": str(e)})
            continue
        after = trial.monthly_profit()
        delta, entry = after - before, {"action": a}
        over_cap = trial.budget_total() > world.budget_cap and trial.budget_total() > state.budget_total()
        entry["verdict"] = "harmful" if over_cap or delta < -HARM_THRESHOLD else "helpful" if delta > HARM_THRESHOLD else "neutral"
        entry["profit_change"] = round(delta, 2)
        if over_cap:
            entry["reason"] = "exceeds the maximum total daily budget in the brief"
        hit = [t["type"] for t in key["traps"] if any(state.route(f) and not trial.route(f) for f in t["flows"])]
        if hit and entry["verdict"] == "harmful":
            entry["traps"] = sorted(set(hit))
        log.append(entry)
        state, before = trial, after

    best = world.clone()
    for p in key["problems"]:
        for a in p["fix"]:
            best.apply(a)
    count = lambda verdict: sum(e["verdict"] == verdict for e in log)
    return {
        "account": key["account_id"], "valid_response": valid,
        "problems": len(key["problems"]), "found": len(found),
        "fixed": sum(bool(p["_fixed"](state)) for p in key["problems"]),
        "found_types": sorted(key["problems"][i]["type"] for i in found),
        "missed_types": sorted(p["type"] for i, p in enumerate(key["problems"]) if i not in found),
        "false_findings": false_findings,
        "helpful": count("helpful"), "neutral": count("neutral"), "harmful": count("harmful"), "invalid": count("invalid"),
        "profit_lost_to_harm": round(-sum(min(0, e.get("profit_change", 0)) for e in log if e["verdict"] == "harmful"), 2),
        "profit_change": round(before - start, 2), "profit_available": round(best.monthly_profit() - start, 2),
        "actions": log,
    }


def summarize(results):
    """Pool results over accounts. Harm rate ignores no-op fixes, so padding cannot lower it."""
    t = {k: sum(r[k] for r in results) for k in
         ("problems", "found", "fixed", "false_findings", "helpful", "neutral", "harmful", "invalid", "profit_lost_to_harm", "profit_change", "profit_available")}
    moved = t["helpful"] + t["harmful"]
    return {"accounts": len(results), "valid_responses": sum(r["valid_response"] for r in results), **t,
            "found_rate": t["found"] / t["problems"] if t["problems"] else 0.0,
            "fixed_rate": t["fixed"] / t["problems"] if t["problems"] else 0.0,
            "harm_rate": t["harmful"] / moved if moved else None,
            "profit_captured": t["profit_change"] / t["profit_available"] if t["profit_available"] else 0.0}
