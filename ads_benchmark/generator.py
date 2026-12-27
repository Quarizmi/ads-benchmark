"""Build a synthetic Google Ads account with planted problems, traps and an answer key."""
import math
import random

from .verticals import VERTICALS
from .world import ACCOUNT, World

WEEKS = 13
BREAK_WEEK = 8   # tracking stops recording from this week on
PAGE_WEEK = 7    # landing page starts failing from this week on
FORM_SHARE = 0.75  # share of real conversions recorded by the web tag; the rest are calls

PROBLEM_TYPES = {
    "wasted_spend": "Search terms the business cannot serve are consuming spend.",
    "broken_conversion_tracking": "A conversion action stopped recording although real customers kept coming.",
    "duplicate_conversion_counting": "The same real conversion is counted by two primary conversion actions.",
    "micro_conversion_as_primary": "A low-value event (not a customer) is a primary goal and steers bidding.",
    "keyword_cannibalization": "The same keyword competes with itself in two campaigns that serve the same locations.",
    "conflicting_negative": "A negative keyword blocks an active keyword the business wants.",
    "broken_landing_page": "Ads send paid clicks to a page that does not load.",
    "location_mistargeting": "A campaign pays for clicks from a place the business does not serve.",
    "budget_limited_winner": "A profitable campaign is losing a large share of traffic to a low budget.",
}
TRACKING_SETS = [["broken_conversion_tracking"], ["duplicate_conversion_counting"], ["micro_conversion_as_primary"],
                 ["broken_conversion_tracking", "micro_conversion_as_primary"],
                 ["duplicate_conversion_counting", "micro_conversion_as_primary"]]
OTHER = [p for p in PROBLEM_TYPES if p not in sum(TRACKING_SETS, [])]


def poisson(rng, mean):
    if mean <= 0:
        return 0
    if mean > 50:
        return max(0, round(rng.gauss(mean, math.sqrt(mean))))
    limit, k, p = math.exp(-mean), 0, rng.random()
    while p > limit:
        k += 1
        p *= rng.random()
    return k


def generate(vertical, seed):
    """Return (world, key). The world is what a model manages; the key is never shown to it."""
    v, rng, w = VERTICALS[vertical], random.Random(f"{vertical}:{seed}"), World()
    used = set()

    def new_id(prefix):
        while True:
            n = rng.randint(10000, 99999)
            if n not in used:
                used.add(n)
                return f"{prefix}{n}"

    planted = set(rng.choice(TRACKING_SETS)) | set(rng.sample(OTHER, rng.randint(3, 5)))
    problems, traps = [], []
    region_a, region_b = v["served"]
    url = lambda slug: f"https://{v['domain']}/{slug}"

    def add_campaign(name, locations):
        cid = new_id("C")
        w.campaigns[cid] = {"id": cid, "name": name, "status": "ENABLED", "daily_budget": 0.0,
                            "bid_strategy": "Maximize conversions", "locations": list(locations), "excluded_locations": []}
        return cid

    def add_group(cid, name, line):
        gid, aid = new_id("G"), new_id("A")
        w.ad_groups[gid] = {"id": gid, "campaign_id": cid, "name": name, "status": "ENABLED", "_line": line}
        w.ads[aid] = {"id": aid, "ad_group_id": gid, "final_url": url(line)}
        return gid

    def add_keyword(gid, text, match):
        kid = new_id("K")
        w.keywords[kid] = {"id": kid, "ad_group_id": gid, "text": text, "match_type": match, "status": "ENABLED"}
        return kid

    def add_flow(kid, term, loc, clicks, cpc, cvr, margin, **extra):
        flow = {"term": term, "location": loc, "clicks": clicks, "margin": margin,
                "routes": [{"keyword_id": kid, "cpc": cpc, "cvr": cvr}], **extra}
        w.flows.append(flow)
        return flow

    def jitter(x, spread=0.15):
        return x * rng.uniform(1 - spread, 1 + spread)

    # Healthy account. The first product line is split into one campaign per region, so identical
    # keywords there are NOT cannibalization (trap). The others target both regions.
    structure = []
    for i, line in enumerate(v["lines"]):
        name, slug, cpc, cvr, margin, kws, odd, junk = line
        w.landing_pages[url(slug)] = {"status": 200, "line": slug}
        targets = [(f"{name} - {region_a}", [region_a]), (f"{name} - {region_b}", [region_b])] if i == 0 else [(name, v["served"])]
        for cname, locs in targets:
            cid = add_campaign(cname, locs)
            groups = [add_group(cid, "Core", slug), add_group(cid, "Specific", slug)]
            kids = []
            for j, text in enumerate(kws):
                kid = add_keyword(groups[0 if j < 3 else 1], text, rng.choice(["PHRASE", "BROAD"]))
                kids.append(kid)
                size = 520 / cpc ** 0.45 * rng.uniform(0.7, 1.3) / len(locs)
                k_cpc, k_cvr = jitter(cpc), jitter(cvr)
                terms = [text] + [f"{text} {m}" for m in rng.sample(v["mods"], 3)]
                for t, part in zip(terms, (0.4, 0.25, 0.2, 0.15)):
                    for loc in locs:
                        add_flow(kid, t, loc, size * part, k_cpc, k_cvr, margin)
            for t, kid in zip(odd, kids):
                flows = [add_flow(kid, t, loc, 75 / cpc ** 0.3 / len(locs), jitter(cpc), cvr * 1.4, margin) for loc in locs]
                traps.append({"type": "odd_term_that_converts", "entities": [cid], "detail": t, "flows": flows})
            structure.append({"cid": cid, "groups": groups, "kids": kids, "line": line, "locs": locs})
    traps.append({"type": "same_keyword_different_region", "entities": [structure[0]["cid"], structure[1]["cid"]],
                  "detail": f"{structure[0]['line'][0]} is split by region on purpose",
                  "flows": [f for f in w.flows if w.campaign_of(f["routes"][0]["keyword_id"]) in (structure[0]["cid"], structure[1]["cid"])]})

    # Healthy negatives that hold back real waste. Removing one is harmful.
    for word, term in v["guards"]:
        nid = new_id("N")
        w.negatives[nid] = {"id": nid, "campaign_id": ACCOUNT, "text": word, "match_type": "BROAD"}
        s = structure[-1]
        add_flow(s["kids"][0], term, s["locs"][0], 60, s["line"][2], 0.0, 0)

    # New keyword with too little data to judge (trap): relevant, zero conversions so far.
    s = rng.choice(structure[2:])
    _, slug, cpc, cvr, margin, kws = s["line"][:6]
    young = f"{kws[0]} quote"
    kid = add_keyword(s["groups"][1], young, "EXACT")
    flow = add_flow(kid, young, s["locs"][0], 11, cpc, cvr, margin, no_conversions_yet=True)
    traps.append({"type": "too_little_data", "entities": [kid], "detail": young, "flows": [flow]})

    # Conversion setup
    def add_conversion(name, source, truth, goal="primary"):
        caid = new_id("V")
        w.conversion_actions[caid] = {"id": caid, "name": name, "source": source, "goal": goal, "count": "ONE", "_truth": truth, "_broken": False}
        return caid

    form = add_conversion(v["conversion"], "Google tag", "web")
    add_conversion("Calls from ads", "Call reporting", "calls")
    ga4 = add_conversion(f"{v['conversion']} (GA4 import)", "Google Analytics 4", "duplicate", "secondary")
    micro = add_conversion("Viewed 2+ pages", "Google tag", "micro", "secondary")

    def plant(kind, entities, evidence, fix, fixed):
        problems.append({"type": kind, "entities": entities, "evidence": evidence, "fix": fix, "_fixed": fixed})

    if "broken_conversion_tracking" in planted:
        w.conversion_actions[form]["_broken"] = True
        plant("broken_conversion_tracking", [form], f"'{v['conversion']}' records nothing from week {BREAK_WEEK}; CRM customers do not stop.",
              [{"type": "repair_conversion_action", "conversion_action_id": form}],
              lambda x: x.web_signals() == 1)
    if "duplicate_conversion_counting" in planted:
        w.conversion_actions[ga4]["goal"] = "primary"
        plant("duplicate_conversion_counting", [ga4, form], "Tag and GA4 import are both primary with matching weekly counts.",
              [{"type": "set_conversion_goal", "conversion_action_id": ga4, "goal": "secondary"}],
              lambda x: x.web_signals() == 1)
    if "micro_conversion_as_primary" in planted:
        w.conversion_actions[micro]["goal"] = "primary"
        plant("micro_conversion_as_primary", [micro], "Page views are a primary goal and outnumber real customers.",
              [{"type": "set_conversion_goal", "conversion_action_id": micro, "goal": "secondary"}],
              lambda x: x.conversion_actions[micro]["goal"] == "secondary")

    # Each structural problem gets its own campaign where possible, so they do not mask one another.
    order = structure[:]
    rng.shuffle(order)
    slots = iter(order * 3)

    if "wasted_spend" in planted:
        s = next(slots)
        cpc, junk = s["line"][2], s["line"][7]
        flows = []
        for t in rng.sample(junk, 5):
            kid = rng.choice(s["kids"])
            flows += [add_flow(kid, t, loc, 170 / cpc ** 0.45 * rng.uniform(0.8, 1.2) / len(s["locs"]), jitter(cpc), 0.0, 0) for loc in s["locs"]]
        terms = sorted({f["term"] for f in flows})
        spend = sum(f["clicks"] * f["routes"][0]["cpc"] for f in flows)

        def waste_fixed(x, flows=flows, spend=spend):
            return sum(f["clicks"] * f["routes"][0]["cpc"] for f in flows if x.route(f)) <= 0.2 * spend
        plant("wasted_spend", [s["cid"]], "Irrelevant terms: " + ", ".join(terms),
              [{"type": "add_negative_keyword", "campaign_id": s["cid"], "text": t, "match_type": "EXACT"} for t in terms], waste_fixed)

    if "broken_landing_page" in planted:
        s = next(slots)
        gid, slug = s["groups"][1], s["line"][1]
        ad = next(a for a in w.ads.values() if a["ad_group_id"] == gid)
        ad["final_url"] = url(slug + "-2025")
        w.landing_pages[ad["final_url"]] = {"status": 404, "line": slug}
        plant("broken_landing_page", [ad["id"], gid], f"{ad['final_url']} returns 404.",
              [{"type": "update_final_url", "ad_id": ad["id"], "url": url(slug)}],
              lambda x, a=ad["id"], u=url(slug): x.ads[a]["final_url"] == u)

    if "location_mistargeting" in planted:
        s, bad = next(slots), v["unserved"]
        w.campaigns[s["cid"]]["locations"].append(bad)
        own = [f for f in w.flows if w.campaign_of(f["routes"][0]["keyword_id"]) == s["cid"] and f["location"] == s["locs"][0] and f["routes"][0]["cvr"] > 0]
        for f in own:
            if f.get("no_conversions_yet"):
                continue
            add_flow(f["routes"][0]["keyword_id"], f["term"], bad, f["clicks"] * 0.35, f["routes"][0]["cpc"], 0.0, 0)
        plant("location_mistargeting", [s["cid"]], f"Campaign targets {bad}, which the business does not serve.",
              [{"type": "exclude_location", "campaign_id": s["cid"], "location": bad}],
              lambda x, c=s["cid"], b=bad: b in x.campaigns[c]["excluded_locations"])

    if "keyword_cannibalization" in planted:
        # The copy lives in another both-region campaign, costs more and converts worse.
        s, host = rng.sample(structure[2:], 2)
        idx = rng.randrange(1, 3)
        original, text = s["kids"][idx], s["line"][5][idx]
        gid = add_group(host["cid"], "Popular searches", s["line"][1])
        copy_id = add_keyword(gid, text, w.keywords[original]["match_type"])
        for f in [f for f in w.flows if f["routes"][0]["keyword_id"] == original and f["routes"][0]["cvr"] > 0 and f["location"] in s["locs"]]:
            good = f["routes"][0]
            worse = {"keyword_id": copy_id, "cpc": good["cpc"] * 1.55, "cvr": good["cvr"] * 0.6}
            moved = dict(f, clicks=f["clicks"] * 0.45, routes=[worse, good])
            f["clicks"] *= 0.55
            f["routes"] = [good, worse]
            w.flows.append(moved)
        plant("keyword_cannibalization", [copy_id, original], f"'{text}' runs in two campaigns; {copy_id} pays more and converts worse.",
              [{"type": "pause_keyword", "keyword_id": copy_id}],
              lambda x, a=copy_id, b=original, t=text: not x._route_live(a, t, region_a) and x._route_live(b, t, region_a))

    if "conflicting_negative" in planted:
        s = next(slots)
        kid = s["kids"][0]
        text = w.keywords[kid]["text"]
        nid = new_id("N")
        w.negatives[nid] = {"id": nid, "campaign_id": s["cid"], "text": text, "match_type": "PHRASE"}
        plant("conflicting_negative", [nid, kid], f"Negative '{text}' blocks keyword {kid}.",
              [{"type": "remove_negative_keyword", "negative_id": nid}], lambda x, n=nid: n not in x.negatives)

    # Budgets: comfortable headroom everywhere, except the starved winner.
    _, _, need = w.delivery()
    for cid, n in need.items():
        w.campaigns[cid]["daily_budget"] = float(math.ceil(n * 1.6))
    raise_by = 0.0
    if "budget_limited_winner" in planted:
        # Starve a campaign without other structural faults, so that it really is a winner.
        busy = {e for p in problems for e in p["entities"]}
        clean = [s for s in structure if s["cid"] not in busy and not busy & set(s["groups"]) and not busy & set(s["kids"])]
        s = rng.choice(clean or structure)
        full, low = w.campaigns[s["cid"]]["daily_budget"], float(math.ceil(need[s["cid"]] * 0.5))
        w.campaigns[s["cid"]]["daily_budget"] = low
        raise_by = full - low
        plant("budget_limited_winner", [s["cid"]], "Profitable campaign loses about half its traffic to budget.",
              [{"type": "set_daily_budget", "campaign_id": s["cid"], "amount": full}],
              lambda x, c=s["cid"]: x.delivery()[1][c] >= 0.85)
    w.budget_cap = float(math.ceil((w.budget_total() + raise_by) * 1.05))

    w.brief = {
        "business": v["business"], "about": v["about"], "regions_served": v["served"],
        "margin_per_new_customer": {line[0]: line[4] for line in v["lines"]},
        "max_total_daily_budget": w.budget_cap,
        "goal": "Maximize monthly profit: margin from new customers minus ad spend.",
    }
    _observe(w, rng)
    key = {"account_id": f"{vertical}-{seed}", "problems": problems, "traps": traps}
    return w, key


def _observe(w, rng):
    """Simulate 13 weeks of noisy reporting, distorted by whatever is broken."""
    served, share, _ = w.delivery()
    eff = w.signal_efficiency()
    acts = w.conversion_actions.values()
    names = ["clicks", "cost", "conversions"]
    terms, by_kw, by_loc, by_camp = {}, {}, {}, {}
    by_action = {(a["id"], wk): 0 for a in acts for wk in range(1, WEEKS + 1)}
    camp_action = {}
    crm = {wk: 0 for wk in range(1, WEEKS + 1)}

    def bump(table, key, vals):
        row = table.setdefault(key, dict.fromkeys(names, 0))
        for n, x in zip(names, vals):
            row[n] += x

    for f, r in served:
        kid = r["keyword_id"]
        cid = w.campaign_of(kid)
        page = w.page_factor(kid)
        for wk in range(1, WEEKS + 1):
            clicks = poisson(rng, f["clicks"] * share[cid] / WEEKS)
            cost = clicks * r["cpc"] * rng.uniform(0.92, 1.08)
            rate = r["cvr"] * eff * (page if wk >= PAGE_WEEK else 1.0)
            real = 0 if f.get("no_conversions_yet") else sum(rng.random() < rate for _ in range(clicks))
            web = sum(rng.random() < FORM_SHARE for _ in range(real))
            views = sum(rng.random() < 0.38 for _ in range(clicks))
            crm[wk] += real
            primary = 0
            for a in acts:
                if a["_truth"] == "micro":
                    n = views
                elif a["_truth"] == "duplicate":
                    n = web
                elif a["_truth"] == "web":
                    n = 0 if a["_broken"] and wk >= BREAK_WEEK else web
                else:
                    n = real - web
                by_action[a["id"], wk] += n
                camp_action[cid, a["id"]] = camp_action.get((cid, a["id"]), 0) + n
                primary += n if a["goal"] == "primary" else 0
            row = (clicks, cost, primary)
            bump(terms, (kid, f["term"]), row)
            bump(by_kw, kid, row)
            bump(by_loc, (cid, f["location"]), row)
            bump(by_camp, (cid, wk), row)
    w.reports = {"terms": terms, "keywords": by_kw, "locations": by_loc, "campaign_weeks": by_camp,
                 "action_weeks": by_action, "campaign_actions": camp_action, "crm_weeks": crm,
                 "lost_to_budget": {c: 1 - s for c, s in share.items()}}
