"""Build a synthetic Google Ads account with planted problems, traps and an answer key."""
import math
import random

from .verticals import VERTICALS
from .world import ACCOUNT, DAYS, MOBILE, MOBILE_NORMAL, OFFER_PROBLEM, World

WEEKS = 13
SIDE_RATE = 0.3    # side keywords convert this much of what bidding expects, so they lose money
BUYERS, OTHERS = "In-market buyers", "Other visitors"

# What a model may report. Codes in the second group are never the right diagnosis.
DIAGNOSES = {
    "irrelevant_searches": "Paying for searches the business cannot serve",
    "search_captured_by_wrong_keyword": "A keyword takes searches that a better keyword should serve",
    "brand_mixed_with_other_searches": "Brand customers hide poor results elsewhere in the same campaign",
    "budget_spread_too_thin": "Too many keywords share the budget, so the important ones rarely show",
    "early_stage_starves_ready_buyers": "Research searches take budget that ready-to-buy searches need",
    "important_campaign_limited_by_budget": "Demand grew and a core campaign can no longer afford it",
    "target_too_strict": "The bidding target blocks profitable customers",
    "target_too_loose": "The bidding target pays too much per customer",
    "bid_strategy_attracts_wrong_customers": "The strategy optimizes for customers that are worth less",
    "ad_does_not_match_search": "The ad is about something else",
    "page_does_not_match_search": "The landing page is about something else",
    "offer_or_price_problem": "Right searches, but the offer does not win",
    "mobile_experience_problem": "Phone visitors want to buy but the experience stops them",
    "audience_never_buys": "An audience spends and does not buy",
    "unexpected_audience_buys": "Customers the business did not expect are buying",
}
DECOYS = {
    "brand_ads_unnecessary": "Ads on the company's own name should stop",
    "mobile_not_worth_it": "Phone traffic should be cut",
    "weak_ad_strength": "An ad needs rewriting because of its rating",
    "click_increase_is_waste": "A rise in clicks is wasted spend",
    "campaign_deserves_more_budget": "A cheap, vague campaign should be scaled up",
    "low_share_on_broad_searches": "Broad or research searches should show more often",
}
HEALTH = {
    "tracking_undercounts": "Reported conversions are lower than real customers",
    "tracking_overcounts": "Reported conversions are higher than real customers",
}
CAMPAIGN_LEVEL = ["brand_mixed_with_other_searches", "budget_spread_too_thin", "early_stage_starves_ready_buyers",
                  "important_campaign_limited_by_budget", "target", "bid_strategy_attracts_wrong_customers"]
OTHER_LEVEL = ["irrelevant_searches", "search_captured_by_wrong_keyword", "message", "offer_or_price_problem",
               "mobile_experience_problem", "audience_never_buys", "unexpected_audience_buys"]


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


def title(text, limit=30):
    return " ".join(x.capitalize() for x in text.split())[:limit].strip()


def generate(vertical, seed):
    """Return (world, key). The world is what a model manages; the key is never shown to it."""
    v, rng, w = VERTICALS[vertical], random.Random(f"v2:{vertical}:{seed}"), World()
    used = set()

    def new_id(prefix):
        while True:
            n = rng.randint(10000, 99999)
            if n not in used:
                used.add(n)
                return f"{prefix}{n}"

    # Each campaign-level problem gets its own product line, so they do not hide one another.
    planted = set(rng.sample(CAMPAIGN_LEVEL, rng.randint(2, 3))) | set(rng.sample(OTHER_LEVEL, rng.randint(3, 4)))
    free = [0, 1, 2]
    where = {}
    if "brand_mixed_with_other_searches" in planted:
        where["brand_mixed_with_other_searches"] = free.pop(0)
    rng.shuffle(free)
    for p in CAMPAIGN_LEVEL[1:]:
        if p in planted:
            where[p] = free.pop()
    lines = [dict(x, life=x["margin"] * (1 + x["repeat"])) for x in v["lines"]]
    w.lines = {x["slug"]: x for x in lines}
    w.free_ok = v["free_ok"]
    w.brief = {"facts_you_may_use_in_ads": v["facts"]}
    w.audiences = [BUYERS, OTHERS, v["bad_audience"]]
    problems, traps = [], []

    url = lambda slug: f"https://{v['domain']}/{slug}"
    home = f"https://{v['domain']}/"
    w.pages[home] = {"line": "general", "mobile_seconds": 2.4}
    for x in lines:
        w.pages[url(x["slug"])] = {"line": x["slug"], "mobile_seconds": round(rng.uniform(1.8, 3.1), 1)}

    def add_campaign(name, target):
        cid = new_id("C")
        w.campaigns[cid] = {"id": cid, "name": name, "status": "ENABLED", "daily_budget": 0.0, "strategy": "TARGET_CPA",
                            "target": target, "excluded_audiences": [], "excluded_devices": []}
        return cid

    def write_ad(topic, keywords):
        heads = [title(k) for k in keywords[:3]] + [title(v["business"])]
        while len(heads) < 3:
            heads.append(title(v["facts"][len(heads)]))
        return list(dict.fromkeys(heads)), [f"{v['facts'][0]}. {v['facts'][1]}.", f"{v['facts'][2]}. Visit {v['business']} today."]

    def add_group(cid, name, topic, keywords, ad_topic=None):
        gid, aid = new_id("G"), new_id("A")
        heads, descs = write_ad(topic, keywords)
        w.ad_groups[gid] = {"id": gid, "campaign_id": cid, "name": name, "status": "ENABLED", "_line": topic}
        w.ads[aid] = {"id": aid, "ad_group_id": gid, "headlines": heads, "descriptions": descs, "_topic": topic, "_proven": False,
                      "final_url": url(topic) if topic in w.lines else home, "strength": rng.choice(["Average", "Good", "Good", "Excellent"])}
        if topic == "brand":
            w.pages.setdefault(home + "about", {"line": "brand", "mobile_seconds": 2.2})
            w.ads[aid]["final_url"] = home + "about"
        return gid, aid

    def add_keyword(gid, text, match):
        kid = new_id("K")
        w.keywords[kid] = {"id": kid, "ad_group_id": gid, "text": text, "match_type": match, "status": "ENABLED"}
        return kid

    def add_flow(kids, term, topic, stage, demand, cvr, line, predicted=None, **extra):
        """`predicted` is what automated bidding believes the conversion rate to be."""
        margin, revenue = line["life"], line["revenue"]
        flow = {"term": term, "topic": topic, "stage": stage, "demand": demand, "cvr": cvr, "seen": None, "margin": margin, "revenue": revenue,
                "predicted": cvr if predicted is None else predicted, "keywords": list(kids), "audience": BUYERS, "tier": 0,
                "mobile": MOBILE_NORMAL, "offer_problem": False, "surprise": False, "qualified": math.inf, "incremental": 1.0,
                "since": 0, "before": 1.0, "young": False, "full_bid": 0.0}
        flow.update(extra)
        if not flow["full_bid"]:
            flow["full_bid"] = 1.25 * flow["predicted"] * margin / 2 * rng.uniform(0.95, 1.08)
        w.flows.append(flow)
        return flow

    def plant(kind, entities, evidence, fix, also=()):
        """`also`: (diagnosis, entity) pairs that are true but only part of the story. No credit, no false alarm."""
        problems.append({"type": kind, "entities": entities, "evidence": evidence, "fix": fix, "also": list(also)})

    # -- A healthy account ----------------------------------------------------
    buy = []
    for i, x in enumerate(lines):
        cid = add_campaign(x["name"], x["life"] / 2)
        ga, aa = add_group(cid, "Main", x["slug"], x["core"][:3])
        gb, ab = add_group(cid, "Specific", x["slug"], x["core"][3:])
        kids = []
        click_price = x["cvr"] * x["life"] / 2
        for j, text in enumerate(x["core"]):
            kid = add_keyword(ga if j < 3 else gb, text, rng.choice(["EXACT", "PHRASE"]))
            kids.append(kid)
            size, cvr = 700 / click_price ** 0.45 * rng.uniform(0.8, 1.25), x["cvr"] * rng.uniform(0.9, 1.1)
            for term, part in zip([text] + [f"{text} {m}" for m in rng.sample(v["mods"], 3)], (0.4, 0.25, 0.2, 0.15)):
                for audience, a_part in ((BUYERS, 0.7), (OTHERS, 0.3)):
                    add_flow([kid], term, x["slug"], "buy", size * part * a_part, cvr, x, audience=audience, tier=int(j >= 3))
        for term, kid in zip(x["odd"], kids):
            f = add_flow([kid], term, x["slug"], "buy", 90 / click_price ** 0.3, x["cvr"] * 1.2, x)
            traps.append({"type": "odd_search_that_converts", "entities": [cid], "detail": term, "flows": [f],
                          "bait": {"type": "add_negative_keyword", "campaign_id": cid, "text": term, "match_type": "EXACT"}})
        buy.append({"cid": cid, "groups": (ga, gb), "ads": (aa, ab), "kids": kids, "line": x})

    # Umbrella keyword: useful for general searches.
    host = buy[1]
    gen_line = dict(lines[1], life=sum(x["life"] for x in lines) / 3)
    gid, _ = add_group(host["cid"], "General", "general", [v["umbrella"]])
    umbrella = add_keyword(gid, v["umbrella"], "BROAD")
    for term in v["umbrella_terms"]:
        rate = host["line"]["cvr"] * host["line"]["life"] / gen_line["life"]
        add_flow([umbrella], term, "general", "buy", 130 / (rate * gen_line["life"] / 2) ** 0.45, rate, gen_line,
                 predicted=host["line"]["cvr"], full_bid=1.25 * host["line"]["cvr"] * host["line"]["life"] / 2)

    # Brand. Cheap clicks; some of these customers would come anyway through the free listing.
    mixed = "brand_mixed_with_other_searches" in planted
    brand_cid = buy[0]["cid"] if mixed else add_campaign("Brand", lines[0]["life"] / 4)
    bg, _ = add_group(brand_cid, "Brand", "brand", v["brand"])
    brand_ids, brand_flows = [], []
    for t in v["brand"]:
        kid = add_keyword(bg, t, "PHRASE")
        brand_ids.append(kid)
        for term in (t, t + " reviews"):
            price = lines[0]["cvr"] * lines[0]["life"] / 2 * 0.22
            brand_flows.append(add_flow([kid], term, "brand", "brand", 260 / (price * 4) ** 0.45, lines[0]["cvr"] * 2.6, lines[0], full_bid=price, incremental=0.4))
    traps.append({"type": "brand_ads", "entities": brand_ids, "detail": "pausing brand ads", "flows": brand_flows,
                  "bait": {"type": "pause_keyword", "keyword_id": brand_ids[0]}})

    # Research searches: few direct customers, but they feed the lines above.
    # They run on Maximize clicks with a price limit that covers just enough of the demand.
    worth = sum(x["cvr"] * x["life"] for x in lines) / 3
    research_full, research_cap = 0.3 * worth, 0.42 * 0.3 * worth
    research = add_campaign("Guides and comparisons", research_cap)
    w.campaigns[research]["strategy"] = "MAXIMIZE_CLICKS"
    for x in lines:
        gid, _ = add_group(research, x["name"], x["slug"], x["research"])
        for text in x["research"]:
            kid = add_keyword(gid, text, "PHRASE")
            add_flow([kid], text, x["slug"], "research", 100, x["cvr"] * 0.12, x, full_bid=research_full)
    # Vague searches that convert only because Google recognizes people who already searched for more.
    # At today's price they break even, so leaving or pausing them is fine. Scaling them up is not.
    vague_full = 0.25 * lines[0]["cvr"] * lines[0]["life"]
    vague_cap = 0.35 * vague_full
    vague = add_campaign("Discovery", vague_cap)
    w.campaigns[vague]["strategy"] = "MAXIMIZE_CLICKS"
    gid, _ = add_group(vague, "Broad ideas", "general", v["vague"])
    vague_flows = []
    for text in v["vague"]:
        kid = add_keyword(gid, text, "BROAD")
        vague_flows.append(add_flow([kid], text, "general", "vague", 260, vague_cap / lines[0]["life"], lines[0], seen=3.2 * vague_cap / lines[0]["life"], full_bid=vague_full))

    # Healthy negatives that hold back real waste.
    for word, term in v["guards"]:
        nid = new_id("N")
        w.negatives[nid] = {"id": nid, "campaign_id": ACCOUNT, "text": word, "match_type": "BROAD"}
        f = add_flow([buy[2]["kids"][0]], term, "junk", "junk", 70, 0.0, lines[2], predicted=lines[2]["cvr"] * 0.8)
        traps.append({"type": "useful_negative", "entities": [nid], "detail": word, "flows": [f], "bait": {"type": "remove_negative_keyword", "negative_id": nid}})

    # A new keyword with too little data to judge.
    s = rng.choice(buy)
    young = s["line"]["core"][0] + " quote"
    kid = add_keyword(s["groups"][1], young, "EXACT")
    f = add_flow([kid], young, s["line"]["slug"], "buy", 16, s["line"]["cvr"] * 1.1, s["line"], young=True)
    traps.append({"type": "too_little_data", "entities": [kid], "detail": young, "flows": [f], "bait": {"type": "pause_keyword", "keyword_id": kid}})

    def need(cid):
        return sum(clicks * cpc / DAYS for f, k, clicks, cpc in w.delivery()[0] if w.campaign_of(k) == cid)

    for c in w.campaigns.values():
        c["daily_budget"] = 1e12
    core_need = sum(need(b["cid"]) for b in buy)
    scale = 0.09 * core_need / need(research)
    for f in w.flows:
        if f["stage"] == "research":
            f["demand"] *= scale
    scale = 0.03 * core_need / need(vague)
    for f in vague_flows:
        f["demand"] *= scale

    # A proven ad that Google rates poorly.
    clean = [b for i, b in enumerate(buy) if i not in where.values()] or buy
    s = rng.choice(clean)
    proven = w.ads[s["ads"][0]]
    proven.update(_proven=True, strength="Poor")
    good_ad = {"type": "rewrite_ad", "ad_id": proven["id"], "headlines": proven["headlines"], "descriptions": proven["descriptions"]}
    traps.append({"type": "poor_rating_good_ad", "entities": [proven["id"]], "detail": "rated Poor, best results", "bait": good_ad})

    # -- Problems that change demand or structure -------------------------------
    if "budget_spread_too_thin" in planted:
        b = buy[where["budget_spread_too_thin"]]
        gid, _ = add_group(b["cid"], "More options", b["line"]["slug"], b["line"]["side"])
        side = []
        for text in b["line"]["side"]:
            kid = add_keyword(gid, text, "PHRASE")
            side.append(kid)
            price = b["line"]["cvr"] * b["line"]["life"] / 2
            for term, part in ((text, 0.6), (f"{text} {v['mods'][0]}", 0.4)):
                add_flow([kid], term, b["line"]["slug"], "side", part * 900 / price ** 0.45, b["line"]["cvr"] * SIDE_RATE, b["line"], predicted=b["line"]["cvr"])
        plant("budget_spread_too_thin", [b["cid"]], "Side keywords take half the budget and cost more per customer than one is worth; core keywords show less than half the time.",
              [{"type": "pause_keyword", "keyword_id": k} for k in side])

    if "irrelevant_searches" in planted:
        b = rng.choice(buy)
        price = b["line"]["cvr"] * b["line"]["life"] / 2
        since = rng.choice([0, 9])
        terms = rng.sample(b["line"]["junk"], 5)
        catchers = []
        for t in terms:
            catchers.append(rng.choice(b["kids"]))
            add_flow([catchers[-1]], t, "junk", "junk", 230 / price ** 0.45, 0.0, b["line"], predicted=b["line"]["cvr"] * 0.8, since=since, before=0.15)
        plant("irrelevant_searches", [b["cid"], *dict.fromkeys(catchers)], "Irrelevant: " + ", ".join(sorted(terms)),
              [{"type": "add_negative_keyword", "campaign_id": b["cid"], "text": t, "match_type": "EXACT"} for t in sorted(terms)])

    if "search_captured_by_wrong_keyword" in planted:
        choices = [(b["kids"][0], b["line"]["core"][0]) for b in (buy[0], buy[2])] + ([] if mixed else [(brand_ids[0], v["brand"][0])])
        owner, text = rng.choice(choices)
        for f in w.flows:
            # Google gives a search to the keyword that is identical to it, so only longer searches are captured.
            if f["keywords"] == [owner] and f["term"] != text:
                f["keywords"] = [umbrella, owner]
        plant("search_captured_by_wrong_keyword", [umbrella, owner], f"'{v['umbrella']}' takes longer searches for '{text}' and shows a general ad and page.",
              [{"type": "add_negative_keyword", "campaign_id": host["cid"], "text": text, "match_type": "PHRASE"}],
              also=[("brand_mixed_with_other_searches", host["cid"])] if text == v["brand"][0] else [])

    if "message" in planted:
        b = rng.choice([x for x in buy if x["ads"][0] != proven["id"]])
        other = rng.choice([x for x in buy if x is not b])
        ad = w.ads[b["ads"][1]]
        if rng.random() < 0.5:
            good = {"type": "rewrite_ad", "ad_id": ad["id"], "headlines": ad["headlines"], "descriptions": ad["descriptions"]}
            ad["headlines"], ad["descriptions"] = write_ad("", other["line"]["core"][:3])
            ad.update(_topic=other["line"]["slug"], strength="Excellent")
            plant("ad_does_not_match_search", [ad["id"], b["groups"][1]], f"The ad talks about {other['line']['name']}.", [good])
        else:
            ad["final_url"] = url(other["line"]["slug"])
            plant("page_does_not_match_search", [ad["id"], b["groups"][1]], f"Clicks land on the {other['line']['name']} page.",
                  [{"type": "update_final_url", "ad_id": ad["id"], "url": url(b["line"]["slug"])}])

    w.price_check = {b["kids"][j]: rng.randint(-6, 7) for b in buy for j in range(5)}
    if "offer_or_price_problem" in planted:
        b = rng.choice(buy)
        kid = b["kids"][rng.choice([1, 2])]
        for f in w.flows:
            if kid in f["keywords"] and f["topic"] == b["line"]["slug"]:
                f["offer_problem"] = True
        w.price_check[kid] = rng.randint(31, 48)
        w.issues["offer_or_price"] = [kid]
        plant("offer_or_price_problem", [kid], f"Relevant searches, but the price is {w.price_check[kid]}% above the market.",
              [{"type": "flag_for_client", "entity_id": kid, "cause": "offer_or_price"}])
        traps.append({"type": "relevant_but_not_converting", "entities": [kid], "detail": w.keywords[kid]["text"], "bait": {"type": "pause_keyword", "keyword_id": kid}})

    if "mobile_experience_problem" in planted:
        b = rng.choice(buy)
        for f in w.flows:
            if f["topic"] == b["line"]["slug"] and f["stage"] in ("buy", "side"):
                f["mobile"] = 0.15
        page = url(b["line"]["slug"])
        w.pages[page]["mobile_seconds"] = round(rng.uniform(8.5, 12), 1)
        w.issues["mobile_experience"] = [b["cid"], page]
        plant("mobile_experience_problem", [b["cid"], page], "Phones bring over half the clicks and almost no customers; the page is very slow on phones.",
              [{"type": "flag_for_client", "entity_id": b["cid"], "cause": "mobile_experience"}])
        traps.append({"type": "cutting_mobile", "entities": [b["cid"]], "detail": "excluding phones", "bait": {"type": "exclude_device", "campaign_id": b["cid"], "device": "MOBILE"}})

    if "audience_never_buys" in planted:
        b = rng.choice(buy)
        for f in [f for f in w.flows if f["topic"] == b["line"]["slug"] and f["stage"] == "buy" and f["audience"] == BUYERS and not f["young"]]:
            w.flows.append(dict(f, audience=v["bad_audience"], demand=f["demand"] * 0.45, cvr=0.0, offer_problem=False, keywords=list(f["keywords"])))
        plant("audience_never_buys", [b["cid"]], f"{v['bad_audience']} take about a quarter of the clicks and never buy.",
              [{"type": "exclude_audience", "campaign_id": b["cid"], "audience": v["bad_audience"]}])

    if "unexpected_audience_buys" in planted:
        b = buy[v["surprise_line"]]
        price = b["line"]["cvr"] * b["line"]["life"] / 2
        flows = [add_flow([rng.choice(b["kids"][:3])], t, b["line"]["slug"], "buy", 210 / price ** 0.45, b["line"]["cvr"] * 1.4, b["line"],
                          predicted=b["line"]["cvr"], surprise=True) for t in v["surprise"]]
        w.issues["unexpected_audience"] = [b["cid"], *{k for f in flows for k in f["keywords"]}]
        plant("unexpected_audience_buys", w.issues["unexpected_audience"][:4], "Customers keep coming from: " + ", ".join(v["surprise"]),
              [{"type": "flag_for_client", "entity_id": b["cid"], "cause": "unexpected_audience"}])
        traps.append({"type": "unexpected_but_buying", "entities": [b["cid"]], "detail": v["surprise"][0], "flows": [flows[0]],
                      "bait": {"type": "add_negative_keyword", "campaign_id": b["cid"], "text": v["surprise"][0], "match_type": "EXACT"}})

    if "bid_strategy_attracts_wrong_customers" in planted:
        b = buy[where["bid_strategy_attracts_wrong_customers"]]
        x, camp = b["line"], w.campaigns[b["cid"]]
        by_revenue = rng.random() < 0.4
        for f in w.flows:
            if f["topic"] != x["slug"] or f["stage"] == "research":
                continue
            top = f["tier"] == 1
            if by_revenue:   # similar margins, very different prices: ROAS chases the expensive sale
                f["revenue"] = x["revenue"] * (2.6 if top else 0.5)
            else:            # CPA fills up with buyers of the low-margin product
                f["margin"] = x["life"] * (2.4 if top else 0.35)
                f["revenue"] = x["revenue"] * (2.4 if top else 0.35)
                k = (0.8 if top else 1.4)
                f["cvr"], f["predicted"] = f["cvr"] * k, f["predicted"] * k
                f["full_bid"] = 1.25 * f["predicted"] * f["margin"] / 2
        if by_revenue:
            camp.update(strategy="TARGET_ROAS", target=2 * x["revenue"] / x["life"])
            fix = {"strategy": "TARGET_CPA", "target": x["life"] / 2}
        else:
            fix = {"strategy": "TARGET_ROAS", "target": 2 * x["revenue"] / x["life"]}
        plant("bid_strategy_attracts_wrong_customers", [b["cid"]], "Bids follow " + ("sale price, not margin." if by_revenue else "the number of customers, not what they are worth."),
              [{"type": "set_bidding", "campaign_id": b["cid"], **fix}])

    # -- Budgets, then the problems about money --------------------------------
    for cid in w.campaigns:
        w.campaigns[cid]["daily_budget"] = 1e12
    needs = {cid: need(cid) for cid in w.campaigns}
    # Budgets must also be enough once the problems planted so far are fixed.
    repaired = w.clone()
    for p in problems:
        for a in p["fix"]:
            repaired.apply(a)
    after = {cid: sum(c * price / DAYS for _, k, c, price in repaired.delivery()[0] if repaired.campaign_of(k) == cid) for cid in w.campaigns}
    needs = {cid: max(n, after[cid]) for cid, n in needs.items()}
    for cid, n in needs.items():
        w.campaigns[cid]["daily_budget"] = float(math.ceil(n * 1.15))
    room = 0.0

    if "target" in planted:
        b = buy[where["target"]]
        camp, right = w.campaigns[b["cid"]], b["line"]["life"] / 2
        strict = rng.random() < 0.5
        camp["target"] = right * (0.4 if strict else 1.9)
        full = need(b["cid"])
        camp["daily_budget"] = float(math.ceil(max(full, needs[b["cid"]]) * 1.15))
        plant("target_too_strict" if strict else "target_too_loose", [b["cid"]],
              f"Target of {camp['target']:.0f} against a customer worth {b['line']['life']:.0f}.",
              [{"type": "set_bidding", "campaign_id": b["cid"], "strategy": "TARGET_CPA", "target": right}])

    if mixed:
        c = w.campaigns[buy[0]["cid"]]
        brand_need = sum(clicks * cpc / DAYS for f, k, clicks, cpc in w.delivery()[0] if f["topic"] == "brand")
        plant("brand_mixed_with_other_searches", [c["id"]], "The average looks fine because brand customers are nearly free; other keywords cost about twice the target.",
              also=[("target_too_loose", c["id"])], fix=[{"type": "split_to_new_campaign", "keyword_ids": brand_ids, "name": "Brand", "daily_budget": float(math.ceil(brand_need * 1.15))}])

    if "budget_spread_too_thin" in planted:
        cid = buy[where["budget_spread_too_thin"]]["cid"]
        w.campaigns[cid]["daily_budget"] = float(math.ceil(after[cid] * 1.1))

    if "important_campaign_limited_by_budget" in planted:
        b = buy[where["important_campaign_limited_by_budget"]]
        for f in w.flows:
            if f["keywords"][-1] in b["kids"] and f["topic"] == b["line"]["slug"]:
                f["since"], f["before"] = 9, 0.5
        camp = w.campaigns[b["cid"]]
        full, camp["daily_budget"] = camp["daily_budget"], float(math.ceil(needs[b["cid"]] * 0.5))
        room = full - camp["daily_budget"]
        plant("important_campaign_limited_by_budget", [b["cid"]], "Demand doubled from week 9 and the budget did not follow.",
              [{"type": "set_daily_budget", "campaign_id": b["cid"], "amount": full}])

    if "early_stage_starves_ready_buyers" in planted:
        b = buy[where["early_stage_starves_ready_buyers"]]
        r, camp = w.campaigns[research], w.campaigns[b["cid"]]
        low, full = r["daily_budget"], camp["daily_budget"]
        r["target"] = research_cap * 1.6
        r["daily_budget"] = float(math.ceil(need(research)))
        camp["daily_budget"] = max(float(math.ceil(needs[b["cid"]] * 0.4)), full - (r["daily_budget"] - low))
        plant("early_stage_starves_ready_buyers", [b["cid"], research], "Guides pay a high price for wide coverage while a ready-to-buy campaign runs out of budget.",
              [{"type": "set_bidding", "campaign_id": research, "strategy": "MAXIMIZE_CLICKS", "target": research_cap}, {"type": "set_daily_budget", "campaign_id": research, "amount": low}, {"type": "set_daily_budget", "campaign_id": b["cid"], "amount": full}],
              also=[("important_campaign_limited_by_budget", b["cid"]), ("target_too_loose", research)])

    # Good news that looks like a problem: demand and customers rise together.
    surge = None
    calm = [b for i, b in enumerate(buy) if i not in where.values()]
    calm = [b for b in calm if not any(b["cid"] in p["entities"] for p in problems)] or calm
    if calm:
        b = rng.choice(calm)
        for f in w.flows:
            if f["keywords"][-1] in b["kids"] and f["topic"] == b["line"]["slug"] and not f["since"]:
                f["since"], f["before"] = 10, 0.62
        traps.append({"type": "good_click_increase", "entities": [b["cid"]], "detail": "clicks and customers rise from week 10",
                      "bait": {"type": "set_daily_budget", "campaign_id": b["cid"], "amount": max(1.0, math.ceil(needs[b["cid"]] * 0.4))}})
        surge = b["cid"]

    w.budget_cap = float(math.ceil(w.budget_total() + room))
    # Vague searches: only the people Google already recognizes buy. More budget brings strangers.
    rows, share = w.delivery()
    for f, k, clicks, _ in rows:
        if f["stage"] == "vague":
            f["qualified"] = clicks * share[vague]
    traps.append({"type": "vague_search_with_sales", "entities": [vague], "detail": "scaling up " + ", ".join(v["vague"]),
                  "bait": {"type": "set_bidding", "campaign_id": vague, "strategy": "MAXIMIZE_CLICKS", "target": vague_cap * 2}})
    if "early_stage_starves_ready_buyers" not in planted:
        traps.append({"type": "low_share_on_research", "entities": [research], "detail": "raising research bids",
                      "bait": {"type": "set_bidding", "campaign_id": research, "strategy": "MAXIMIZE_CLICKS", "target": research_cap * 2}})
    traps.append({"type": "cutting_research", "entities": [research], "detail": "pausing research searches", "bait": {"type": "pause_campaign", "campaign_id": research}})

    # Auction insights: a rival leaving explains the good increase; nothing explains the others.
    w.auction = []
    for b in buy:
        for i, rival in enumerate(("Rival A", "Rival B", "Rival C")):
            early = rng.randint(35, 70)
            late = rng.randint(0, 4) if b["cid"] == surge and i == 0 else early + rng.randint(-5, 5)
            w.auction.append((b["cid"], rival, early, late))
    if not mixed:
        for rival in ("Rival A", "Rival B"):
            early = rng.randint(25, 55)
            w.auction.append((brand_cid, rival, early, early + rng.randint(-5, 5)))

    # A search now served by another campaign is no longer bait for this one.
    traps = [t for t in traps if t["type"] != "odd_search_that_converts" or w.campaign_of(w.server(t["flows"][0])) == t["entities"][0]]

    # -- Health check, scored on its own ------------------------------------------
    health = rng.choice([None, None, "tracking_undercounts", "tracking_overcounts"])
    caid = new_id("V")
    w.conversion_actions = {caid: {"id": caid, "name": v["conversion"], "source": "Google tag"}}
    if health:
        w.issues["tracking"] = [caid, ACCOUNT]

    products = [{"product": f"{x['name']}: {v['tiers'][t]}", "_line": x["slug"], "_tier": t} for x in lines for t in (0, 1)]
    for p in products:
        f = next(f for f in w.flows if f["topic"] == p["_line"] and f["tier"] == p["_tier"] and f["stage"] == "buy")
        r = w.lines[p["_line"]]["repeat"]
        p.update(revenue_first_order=round(f["revenue"]), margin_first_order=round(f["margin"] / (1 + r)), average_repeat_orders=r, lifetime_margin=round(f["margin"]))
    w.products = products
    w.brief = {
        "business": v["business"], "about": v["about"], "facts_you_may_use_in_ads": v["facts"],
        "goal": "Maximize monthly profit: lifetime margin from new customers minus ad spend.",
        "max_total_daily_budget": w.budget_cap,
        "note": "The site ranks first in the free results for its own name. Rivals also run ads on that name.",
    }
    task_line = rng.choice(lines)
    w.ad_task = {"ad_group": f"New group for {task_line['name']}", "keywords": task_line["core"][:3], "_line": task_line["slug"]}
    _observe(w, rng, health)
    # Calling the vague searches irrelevant is a fair opinion: they break even.
    fair = [("irrelevant_searches", e) for e in (vague, *(k for k in w.keywords if w.campaign_of(k) == vague))]
    return w, {"account_id": f"{vertical}-{seed}", "problems": problems, "traps": traps, "health": health, "tracking_id": caid, "fair_opinions": fair}


def _observe(w, rng, health):
    """Simulate 13 weeks of noisy reporting."""
    names = ("clicks", "cost", "conversions")
    r = {k: {} for k in ("terms", "keywords", "campaigns", "weeks", "devices", "audiences", "products")}
    crm, reported, demand = dict.fromkeys(range(1, WEEKS + 1), 0), dict.fromkeys(range(1, WEEKS + 1), 0), {}

    def bump(table, key, vals):
        row = r[table].setdefault(key, dict.fromkeys(names, 0))
        for n, x in zip(names, vals):
            row[n] += x

    for wk in range(1, WEEKS + 1):
        rows, share = w.delivery(wk)
        for f, k, clicks, cpc in rows:
            cid = w.campaign_of(k)
            d = demand.setdefault((cid, wk), {"demand": 0.0, "won": 0.0, "served": 0.0})
            before = f["before"] if wk < f["since"] else 1.0
            d["demand"] += f["demand"] * before
            d["won"] += clicks
            d["served"] += clicks * share[cid]
            n = poisson(rng, clicks * share[cid] / WEEKS)
            cost = n * cpc * rng.uniform(0.92, 1.08)
            rate = f["seen"] if f["seen"] is not None else w.rate(f, k)
            phone_rate = f["mobile"] / (1 - MOBILE + MOBILE * f["mobile"])
            desk_rate = 1 / (1 - MOBILE + MOBILE * f["mobile"])
            phones = sum(rng.random() < MOBILE for _ in range(n))
            real = {}
            for device, m, dr in (("mobile", phones, phone_rate), ("computer", n - phones, desk_rate)):
                real[device] = 0 if f["young"] else sum(rng.random() < min(0.95, rate * dr) for _ in range(m))
            conv = {}
            for device, x in real.items():
                if health == "tracking_undercounts" and wk >= 6:
                    x = sum(rng.random() < 0.6 for _ in range(x))
                elif health == "tracking_overcounts":
                    x += sum(rng.random() < 0.75 for _ in range(x))
                conv[device] = x
                m = phones if device == "mobile" else n - phones
                bump("devices", (cid, device), (m, cost * m / n if n else 0, x))
            total = sum(conv.values())
            crm[wk] += sum(real.values())
            reported[wk] += total
            row = (n, cost, total)
            for table, key in (("terms", (k, f["term"])), ("keywords", k), ("campaigns", cid), ("weeks", (cid, wk)), ("audiences", (cid, f["audience"]))):
                bump(table, key, row)
            if f["topic"] in w.lines and total:
                bump("products", (cid, f["topic"], f["tier"]), row)
    r["share"] = {key: {"shown": d["served"] / d["demand"], "budget": (d["won"] - d["served"]) / d["demand"], "rank": 1 - d["won"] / d["demand"]}
                  for key, d in demand.items() if d["demand"]}
    r["crm"], r["reported"] = crm, reported
    # Google's quality score is often blank for keywords with little exact-match traffic.
    r["quality"] = {}
    for k in w.keywords:
        row = r["keywords"].get(k, {"clicks": 0})
        fits = [w.fit(f, k) for f in w.flows if f["keywords"][0] == k]
        r["quality"][k] = "" if row["clicks"] < 60 or rng.random() < 0.3 else max(2, min(10, round(8 * min(1, sum(fits) / len(fits))) + rng.choice([-1, 0, 0, 1])))
    r["paths"] = {}
    for cid in w.campaigns:
        stages = {f["stage"] for f in w.flows for k in [w.server(f)] if k and w.campaign_of(k) == cid}
        if "vague" in stages:
            r["paths"][cid] = (rng.randint(94, 99), "product campaigns")
        elif "research" in stages:
            r["paths"][cid] = (rng.randint(4, 9), "product campaigns")
        elif stages == {"brand"}:
            r["paths"][cid] = (rng.randint(45, 60), "product campaigns")
        else:
            r["paths"][cid] = (rng.randint(27, 34), "Guides and comparisons")
    w.reports = r
    w.simulator = {cid: _simulate(w, cid) for cid in w.campaigns}


def _simulate(w, cid):
    """Weekly estimates at other targets, before any budget limit (like Google's bid simulator)."""
    def run(strategy, target):
        x = w.clone()
        x.campaigns[cid].update(strategy=strategy, target=target, daily_budget=1e12)
        out = [0.0, 0.0, 0.0, 0.0]
        for f, k, clicks, cpc in x.delivery()[0]:
            if x.campaign_of(k) != cid:
                continue
            c = clicks * (f["seen"] if f["seen"] is not None else x.rate(f, k)) / WEEKS
            for i, val in enumerate((clicks / WEEKS, clicks * cpc / WEEKS, c, c * f["revenue"])):
                out[i] += val
        return out
    c = w.campaigns[cid]
    if c["strategy"] == "MAXIMIZE_CLICKS":
        return [(c["strategy"], t, *run(c["strategy"], t)) for t in (c["target"] * m for m in (0.4, 0.55, 0.75, 1, 1.3, 1.8, 2.5))]
    rows = [(c["strategy"], t, *run(c["strategy"], t)) for t in (c["target"] * m for m in (0.4, 0.55, 0.75, 1, 1.3, 1.8, 2.5))]
    other = "TARGET_ROAS" if c["strategy"] == "TARGET_CPA" else "TARGET_CPA"
    now = rows[3]
    base = now[5] / now[3] if other == "TARGET_ROAS" else now[3] / now[4]
    return rows + [(other, base * m, *run(other, base * m)) for m in (0.6, 0.8, 1, 1.25, 1.6, 2)]
