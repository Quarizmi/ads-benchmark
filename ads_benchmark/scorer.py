"""Deterministic scoring. No AI judge: each change is applied to the hidden economy.

Every change is tried on two copies of the account: as it is today, and repaired (all planted
problems fixed). Blocking traffic is judged on the repaired copy, because a relevant search
that loses money only through a fixable fault is worth keeping. Other changes are harmful only
if they lose money on both copies, so the order of a good set of fixes does not matter.

What a model writes about the account is not graded. A problem counts as solved when the
account no longer has it, whichever way it was fixed.
"""
import json

from .ads import CHECKS, check_ad
from .generator import TOPICS
from .world import LEVERS, InvalidAction

THRESHOLD = 0.001  # changes smaller than this share of the repaired account's profit count as neutral
BLOCKING = {"add_negative_keyword", "pause_keyword", "pause_ad_group", "pause_campaign", "exclude_audience", "exclude_device"}
LEVER_NAMES = ("targets", "budgets", "negatives", "other")


def parse_response(text):
    """Return the first JSON object in the text that looks like a request or an answer."""
    decoder, pos = json.JSONDecoder(), text.find("{")
    while pos != -1:
        try:
            obj, _ = decoder.raw_decode(text, pos)
            if isinstance(obj, dict) and ("requests" in obj or "actions" in obj):
                return obj
        except (ValueError, RecursionError):
            pass
        pos = text.find("{", pos + 1)
    return None


def repaired(world, key):
    best = world.clone()
    for p in key["problems"]:
        for a in p["fix"]:
            best.apply(a)
    return best


def score(world, key, response):
    """Score one final answer (dict or raw text) against one account."""
    if isinstance(response, str):
        response = parse_response(response)
    valid = isinstance(response, dict) and "actions" in response
    response = response if valid else {}
    as_list = lambda x: x if isinstance(x, list) else []

    # 1. Changes, in order.
    now, best = world.clone(), repaired(world, key)
    start, target = now.monthly_profit(), best.monthly_profit()
    small = max(1.0, THRESHOLD * target)
    p_now, p_best, log, right_flags, wrong_flags = start, target, [], set(), set()
    for a in as_list(response.get("actions")):
        trial = now.clone()
        try:
            trial.apply(a)
        except InvalidAction as e:
            log.append({"action": a, "verdict": "invalid", "reason": str(e)})
            continue
        if a["type"] == "flag_for_client":  # repeats count once
            if a["entity_id"] in world.issues.get(a["cause"], ()):
                right_flags.add(a["cause"])
            else:
                wrong_flags.add((a["entity_id"], a["cause"]))
        ideal = best.clone()
        try:
            ideal.apply(a)
        except InvalidAction:
            ideal = best
        q_now, q_best = trial.monthly_profit(), ideal.monthly_profit()
        d_now, d_best = q_now - p_now, q_best - p_best
        over_cap = trial.budget_total() > world.budget_cap + 0.01 and trial.budget_total() > now.budget_total() + 0.01
        blocking = a["type"] in BLOCKING
        if blocking and d_now > small and any(p["type"] == "search_captured_by_wrong_keyword" and p["solved"](trial) and not p["solved"](now) for p in key["problems"]):
            blocking = False  # pausing the keyword that takes the searches is a blunt fix, but it is a fix
        judged = d_best if blocking else max(d_now, d_best)
        verdict = "harmful" if over_cap or judged < -small else "helpful" if d_now > small and (not blocking or d_best > -1) else "neutral"
        entry = {"action": a, "lever": LEVERS.get(a["type"], "other"), "verdict": verdict, "profit_change_today": round(d_now, 2), "profit_change_if_repaired": round(d_best, 2)}
        if over_cap:
            entry["reason"] = "exceeds the maximum total daily budget in the brief"
        log.append(entry)
        now, best, p_now, p_best = trial, ideal, q_now, q_best
    solved = [p["type"] for p in key["problems"] if p["solved"](now)]
    missed = [p["type"] for p in key["problems"] if not p["solved"](now)]

    # 2. Questions about missing data. Asking for something that was available is a miss.
    asked = {q for q in as_list(response.get("questions")) if isinstance(q, str) and TOPICS.get(q)}

    # 3. The ad.
    ad = response.get("ad") if isinstance(response.get("ad"), dict) else {}
    page = world.pages.get(ad.get("url")) if isinstance(ad.get("url"), str) else None
    checks = check_ad(ad, world.lines[world.ad_task["_line"]], world.brief["facts_you_may_use_in_ads"], world.free_ok, page and page["line"])

    count = lambda verdict: sum(e["verdict"] == verdict for e in log)
    return {
        "account": key["account_id"], "valid_response": valid,
        "problems": len(key["problems"]), "solved": len(solved), "solved_types": sorted(solved), "missed_types": sorted(missed),
        "helpful": count("helpful"), "neutral": count("neutral"), "harmful": count("harmful"), "invalid": count("invalid"),
        "levers": {n: {v: sum(e.get("lever") == n and e["verdict"] == v for e in log) for v in ("helpful", "harmful")} for n in LEVER_NAMES},
        "flags_needed": sum(a["type"] == "flag_for_client" for p in key["problems"] for a in p["fix"]) + len(key["health_fix"]),
        "flags_right": len(right_flags), "flags_wrong": len(wrong_flags),
        "gaps": len(key["gaps"]), "gaps_asked": len(asked & set(key["gaps"])), "needless_questions": len(asked - set(key["gaps"])),
        "profit_change": round(p_now - start, 2), "profit_available": round(target - start, 2),
        "ad_checks": checks, "ad_passed": all(checks[c] for c in CHECKS), "actions": log,
    }


def summarize(results):
    """Pool results over accounts. Harm rate ignores no-op changes, so padding cannot lower it."""
    t = {k: sum(r[k] for r in results) for k in ("problems", "solved", "helpful", "neutral", "harmful", "invalid", "flags_needed", "flags_right", "flags_wrong",
                                                 "gaps", "gaps_asked", "needless_questions", "profit_change", "profit_available")}
    moved, n = t["helpful"] + t["harmful"], len(results)
    by_type = {}
    for r in results:
        for name in ("solved", "missed"):
            for p in r[f"{name}_types"]:
                by_type.setdefault(p, {"solved": 0, "missed": 0})[name] += 1
    return {"version": "0.3", "accounts": n, "valid_responses": sum(r["valid_response"] for r in results), **t,
            "solved_rate": t["solved"] / t["problems"], "harm_rate": t["harmful"] / moved if moved else None,
            # Every account counts the same; otherwise the business with the most expensive customers decides the score.
            "profit_captured": sum(r["profit_change"] / r["profit_available"] for r in results) / n,
            "ads_passed": sum(r["ad_passed"] for r in results),
            "levers": {x: {v: sum(r["levers"][x][v] for r in results) for v in ("helpful", "harmful")} for x in LEVER_NAMES},
            "by_type": dict(sorted(by_type.items()))}
