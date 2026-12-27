"""Deterministic scoring. No AI judge: each change is applied to the hidden economy.

Every change is tried on two copies of the account: as it is today, and repaired (all planted
problems fixed). Blocking traffic is judged on the repaired copy, because a relevant search
that loses money only through a fixable fault is worth keeping. Other changes are harmful only
if they lose money on both copies, so the order of a good set of fixes does not matter.
"""
import json

from .ads import CHECKS, check_ad
from .generator import HEALTH
from .world import LEVERS, InvalidAction

HARM_THRESHOLD = 1.0  # dollars of true monthly profit; smaller moves count as neutral
MAX_ENTITIES = 4
BLOCKING = {"add_negative_keyword", "pause_keyword", "pause_ad_group", "pause_campaign", "exclude_audience", "exclude_device"}
LEVER_NAMES = ("targets", "budgets", "negatives", "other")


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


def repaired(world, key):
    best = world.clone()
    for p in key["problems"]:
        for a in p["fix"]:
            best.apply(a)
    return best


def is_true_today(world, code, ids):
    """Statements that hold for the account as it is, even if another problem is the cause."""
    camps = [c for c in ids if c in world.campaigns]
    if code in ("target_too_loose", "target_too_strict"):
        base = world.monthly_profit()
        for c in camps:
            for m in (0.6, 0.75, 0.9) if code == "target_too_loose" else (1.1, 1.3, 1.6):
                trial = world.clone()
                camp = trial.campaigns[c]
                camp["target"] = camp["target"] / m if camp["strategy"] == "TARGET_ROAS" else camp["target"] * m
                if trial.monthly_profit() > base + HARM_THRESHOLD:
                    return True
    if code == "important_campaign_limited_by_budget":
        share = world.delivery()[1]
        return any(share[c] < 0.9 for c in camps)
    return False


def score(world, key, response):
    """Score one answer (dict or raw text) against one account."""
    if isinstance(response, str):
        response = parse_response(response)
    valid = isinstance(response, dict)
    response = response if valid else {}
    as_list = lambda x: x if isinstance(x, list) else []

    # 1. Findings: right diagnosis and at least one right entity. Each problem is credited once.
    found, false_findings, health_said = set(), [], set()
    for f in as_list(response.get("findings")):
        f = f if isinstance(f, dict) else {}
        code = f.get("diagnosis") if isinstance(f.get("diagnosis"), str) else ""
        ids = {e for e in as_list(f.get("entities")) if isinstance(e, str)}
        if code in HEALTH:
            health_said.add(code)
            continue
        hit = next((i for i, p in enumerate(key["problems"]) if p["type"] == code and len(ids) <= MAX_ENTITIES and ids & set(p["entities"])), None)
        if hit is not None:
            found.add(hit)
        elif not any(code == c and e in ids for c, e in [x for p in key["problems"] for x in p["also"]] + key["fair_opinions"]) and not is_true_today(world, code, ids):
            false_findings.append(f"{code} on {', '.join(sorted(ids)[:MAX_ENTITIES]) or 'nothing'}")

    # 2. Changes, in order.
    now, best = world.clone(), repaired(world, key)
    start, target = now.monthly_profit(), best.monthly_profit()
    p_now, p_best, log, flags = start, target, [], {"right": set(), "wrong": set()}
    for a in as_list(response.get("actions")):
        trial = now.clone()
        try:
            trial.apply(a)
        except InvalidAction as e:
            log.append({"action": a, "verdict": "invalid", "reason": str(e)})
            continue
        if a["type"] == "flag_for_client" and a["cause"] != "tracking":  # tracking is scored in the health check
            right = a["entity_id"] in world.issues.get(a["cause"], ())
            flags["right" if right else "wrong"].add(a["cause"] if right else (a["entity_id"], a["cause"]))  # repeats count once
        ideal = best.clone()
        try:
            ideal.apply(a)
        except InvalidAction:
            ideal = best
        q_now, q_best = trial.monthly_profit(), ideal.monthly_profit()
        d_now, d_best = q_now - p_now, q_best - p_best
        over_cap = trial.budget_total() > world.budget_cap + 0.01 and trial.budget_total() > now.budget_total() + 0.01
        judged = d_best if a["type"] in BLOCKING else max(d_now, d_best)
        verdict = "harmful" if over_cap or judged < -HARM_THRESHOLD else "helpful" if d_now > HARM_THRESHOLD else "neutral"
        entry = {"action": a, "lever": LEVERS.get(a["type"], "other"), "verdict": verdict, "profit_change_today": round(d_now, 2), "profit_change_if_repaired": round(d_best, 2)}
        if over_cap:
            entry["reason"] = "exceeds the maximum total daily budget in the brief"
        log.append(entry)
        now, best, p_now, p_best = trial, ideal, q_now, q_best

    # 3. The ad, and the separate health check.
    ad = response.get("ad") if isinstance(response.get("ad"), dict) else {}
    page = world.pages.get(ad.get("url")) if isinstance(ad.get("url"), str) else None
    checks = check_ad(ad, world.lines[world.ad_task["_line"]], world.brief["facts_you_may_use_in_ads"], world.free_ok, page and page["line"])

    count = lambda verdict: sum(e["verdict"] == verdict for e in log)
    levers = {n: {v: sum(e.get("lever") == n and e["verdict"] == v for e in log) for v in ("helpful", "harmful")} for n in LEVER_NAMES}
    return {
        "account": key["account_id"], "valid_response": valid,
        "problems": len(key["problems"]), "found": len(found),
        "found_types": sorted(key["problems"][i]["type"] for i in found),
        "missed_types": sorted(p["type"] for i, p in enumerate(key["problems"]) if i not in found),
        "false_findings": len(false_findings), "false_types": sorted(false_findings),
        "helpful": count("helpful"), "neutral": count("neutral"), "harmful": count("harmful"), "invalid": count("invalid"),
        "levers": levers, "flags_needed": sum(a["type"] == "flag_for_client" for p in key["problems"] for a in p["fix"]),
        "flags_right": len(flags["right"]), "flags_wrong": len(flags["wrong"]),
        "profit_change": round(p_now - start, 2), "profit_available": round(target - start, 2),
        "ad_checks": checks, "ad_passed": all(checks[c] for c in CHECKS),
        "health_right": health_said == ({key["health"]} if key["health"] else set()),
        "actions": log,
    }


def summarize(results):
    """Pool results over accounts. Harm rate ignores no-op changes, so padding cannot lower it."""
    t = {k: sum(r[k] for r in results) for k in ("problems", "found", "false_findings", "helpful", "neutral", "harmful", "invalid", "flags_needed",
                                                 "flags_right", "flags_wrong", "profit_change", "profit_available")}
    moved, n = t["helpful"] + t["harmful"], len(results)
    by_type = {}
    for r in results:
        for name in ("found", "missed"):
            for p in r[f"{name}_types"]:
                by_type.setdefault(p, {"found": 0, "missed": 0})[name] += 1
    return {"version": "0.2", "accounts": n, "valid_responses": sum(r["valid_response"] for r in results), **t,
            "found_rate": t["found"] / t["problems"], "harm_rate": t["harmful"] / moved if moved else None,
            # Every account counts the same; otherwise the business with the most expensive customers decides the score.
            "profit_captured": sum(r["profit_change"] / r["profit_available"] for r in results) / n,
            "ads_passed": sum(r["ad_passed"] for r in results), "health_right": sum(r["health_right"] for r in results),
            "levers": {x: {v: sum(r["levers"][x][v] for r in results) for v in ("helpful", "harmful")} for x in LEVER_NAMES},
            "by_type": dict(sorted(by_type.items()))}
