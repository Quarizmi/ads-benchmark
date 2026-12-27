"""Reference answers that need no AI. They show what the scores mean."""
import csv
import io
from collections import defaultdict

from .generator import title
from .reports import MISSING, report
from .verticals import TAILS, VERTICALS

NEUTRAL = {x for t in TAILS for x in t.split()}  # words a person knows say nothing about the business
SUSPICIOUS = ("free", "cheap", "used", "salary", "diy", "template", "news")


def nothing(world, key):
    return {"actions": []}


def _rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def rules(world, key):
    """A crude rulebook: trust reported numbers and cut whatever looks bad."""
    actions, r = [], world.reports
    for kid, row in r["keywords"].items():
        if row["cost"] > 0 and not row["conversions"]:
            actions.append({"type": "pause_keyword", "keyword_id": kid})
    for word in SUSPICIOUS:
        for cid in sorted({world.campaign_of(k) for k, term in r["terms"] if word in term.split()}):
            actions.append({"type": "add_negative_keyword", "campaign_id": cid, "text": word, "match_type": "BROAD"})
    for cid, c in world.campaigns.items():
        if r["share"][cid, 13]["budget"] > 0.1:
            actions.append({"type": "set_daily_budget", "campaign_id": cid, "amount": round(c["daily_budget"] * 1.5)})
        rate = {d: r["devices"][cid, d]["conversions"] / max(1, r["devices"][cid, d]["clicks"]) for d in ("mobile", "computer") if (cid, d) in r["devices"]}
        if rate.get("mobile", 1) < 0.6 * rate.get("computer", 0):
            actions.append({"type": "exclude_device", "campaign_id": cid, "device": "MOBILE"})
    for k in world.keywords.values():
        if world.brief["business"].split()[0].lower() in k["text"]:
            actions.append({"type": "pause_keyword", "keyword_id": k["id"]})
    return {"actions": actions}


def careful(world, key):
    """Works only from the text of the reports, step by step, like a careful account manager.

    It exists to show that the clues are there: most problems can be solved from what a model sees.
    Its thresholds were written by people who know the
    test, so it is not a contestant.
    """
    get = lambda name, c=None, off=0: report(world, name, c, off)
    acts, questions = [], []
    camps = {c["id"]: dict(c) for c in world.campaigns.values()}
    named = {c["name"]: c["id"] for c in camps.values()}
    guides, vague = named["Guides and comparisons"], named["Discovery"]
    product = [c for n, c in named.items() if n not in ("Guides and comparisons", "Discovery", "Brand")]
    keywords = {c: _rows(get("keywords", c)) for c in camps}
    for texts, topic in ((get("customer_value"), "customer_value"), ("".join(get("keywords", c) for c in product), "market_prices")):
        if "not provided" in texts:
            questions.append(topic)
    for name, topic in (("tracking_check", "real_customers"), ("pages", "page_speed"), ("auction_insights", "brand_rivals")):
        if MISSING in get(name):
            questions.append(topic)

    # Tracking first, because it changes how every other number reads.
    lines = [x.split(",") for x in get("tracking_check").splitlines()]
    truth = 1.0
    if len(lines[2]) > 10:
        reported, real = (sum(map(int, x[1:])) for x in lines[1:3])
        late = [sum(map(int, x[-7:])) for x in lines[1:3]]
        truth = real / max(1, reported)
        tag = next(iter(world.conversion_actions))
        if late[0] < 0.85 * late[1]:
            acts.append({"type": "flag_for_client", "entity_id": tag, "cause": "tracking_undercounts"})
        elif late[0] > 1.25 * late[1]:
            acts.append({"type": "flag_for_client", "entity_id": tag, "cause": "tracking_overcounts"})

    brand_word = world.brief["business"].split()[0].lower()
    is_brand = lambda text: text.startswith(brand_word)
    slow = {r["url"]: float(r["seconds_to_load_on_a_phone"]) for r in _rows(get("pages")) if r["seconds_to_load_on_a_phone"] != MISSING}
    value = {r["product"]: r for r in _rows(get("customer_value"))}
    owner_of = {k["text"]: (c, k["keyword_id"]) for c in camps for k in keywords[c]}

    for c in product:
        ads = _rows(get("ads", c))
        groups = {k["ad_group_id"]: [x["text"] for x in keywords[c] if x["ad_group_id"] == k["ad_group_id"]] for k in keywords[c]}
        # Search, keyword, ad and page should be about the same thing.
        urls = [a["final_url"] for a in ads if a["ad_group"] in ("Main", "Specific")]
        home = next((a["final_url"] for a in ads if a["ad_group"] == "Main"), None)
        for a in ads:
            texts = groups.get(a["ad_group_id"], [])
            if not texts or is_brand(texts[0]) or a["ad_group"] == "General":
                continue
            words = set(" ".join(texts).split())
            if a["ad_group"] == "Specific" and len(set(urls)) > 1 and a["final_url"] != home:
                acts.append({"type": "update_final_url", "ad_id": a["ad_id"], "url": home})
            if not any(t in a["headlines"].lower() for t in texts):
                facts = world.brief["facts_you_may_use_in_ads"]
                acts.append({"type": "rewrite_ad", "ad_id": a["ad_id"], "headlines": list(dict.fromkeys([title(t) for t in texts[:4]] + [title(world.brief["business"]), title(facts[2])])),
                             "descriptions": [facts[0] + ".", facts[1] + "."]})
        if home in slow and slow[home] > 4.5:
            acts.append({"type": "flag_for_client", "entity_id": home, "cause": "mobile_experience"})
        for k in keywords[c]:
            if k["price_vs_market"].endswith("%") and int(k["price_vs_market"][:-1]) > 12:
                acts.append({"type": "flag_for_client", "entity_id": k["keyword_id"], "cause": "offer_or_price"})

        # Search terms: which words never sell, which searches belong to another keyword, who buys unexpectedly.
        terms, off = [], 0
        while True:
            page = get("search_terms", c, off).split("\n", 1)
            rows = _rows(page[1])
            terms += rows
            off += len(rows)
            if not rows:
                break
        known = {x for t in keywords[c] for x in t["text"].split()}
        by_word = defaultdict(lambda: [0, 0.0, 0, 0])
        clicks, sales = sum(int(t["clicks"]) for t in terms), sum(int(t["conversions"]) for t in terms)
        for t in terms:
            for x in set(t["search_term"].split()) - known:
                for i, y in enumerate((int(t["clicks"]), float(t["cost"]), int(t["conversions"]), 1)):
                    by_word[x][i] += y
        for x, (n, cost, conv, count) in by_word.items():
            if x not in NEUTRAL and conv == 0 and n * sales / clicks >= 1 and count >= 12:
                acts.append({"type": "add_negative_keyword", "campaign_id": c, "text": x, "match_type": "BROAD"})
        if any(t["search_term"] in x["surprise"] and int(t["conversions"]) for x in VERTICALS.values() for t in terms):
            acts.append({"type": "flag_for_client", "entity_id": c, "cause": "unexpected_audience"})
        for text, (oc, okid) in owner_of.items():
            hits = [t for t in terms if text in t["search_term"] and t["keyword_id"] != okid]
            if oc != c and " " in text and len(hits) >= 3:
                acts.append({"type": "add_negative_keyword", "campaign_id": c, "text": text, "match_type": "PHRASE"})
        for a in _rows(get("audiences")):
            if a["campaign_id"] == c and int(a["conversions"]) == 0 and int(a["clicks"]) * sales / clicks >= 6:
                acts.append({"type": "exclude_audience", "campaign_id": c, "audience": a["audience"]})

    # Brand gets its own campaign.
    for c in product:
        ids = [k["keyword_id"] for k in keywords[c] if is_brand(k["text"])]
        if ids:
            cost = sum(float(k["cost"]) for k in keywords[c] if is_brand(k["text"]))
            acts.append({"type": "split_to_new_campaign", "keyword_ids": ids, "name": "Brand", "daily_budget": max(1, round(cost / 90 * 1.3))})

    # Targets: half of what a customer is worth is the most profitable when more money buys more clicks at a higher price.
    for c in product:
        rows = [v for p, v in value.items() if p.startswith(camps[c]["name"] + ":")]
        if any(r["lifetime_margin"] == "not provided" for r in rows):
            continue
        margin, revenue = ([float(r[k]) for r in rows] for k in ("lifetime_margin", "revenue_first_order"))
        now = camps[c]
        if max(margin) > 1.5 * min(margin):
            acts.append({"type": "set_bidding", "campaign_id": c, "strategy": "TARGET_ROAS", "target": round(2 * revenue[0] / margin[0], 2)})
        elif max(revenue) > 1.5 * min(revenue) and now["strategy"] == "TARGET_ROAS":
            acts.append({"type": "set_bidding", "campaign_id": c, "strategy": "TARGET_CPA", "target": round(margin[0] / 2, 2)})
        elif now["strategy"] == "TARGET_CPA" and not 0.8 < now["target"] / (margin[0] / 2) < 1.25:
            acts.append({"type": "set_bidding", "campaign_id": c, "strategy": "TARGET_CPA", "target": round(margin[0] / 2, 2)})

    # Budgets: stop side keywords and expensive guides before asking for more.
    share = [x for x in get("impression_share").split("lost to budget\n")[1].split("lost to rank")[0].splitlines()[1:] if x]
    lost = {x.split(",")[0]: int(x.split(",")[-1].rstrip("%")) / 100 for x in share}
    shown = {x.split(",")[0]: int(x.split(",")[-1].rstrip("%")) / 100 for x in get("impression_share").split("lost to budget")[0].splitlines()[2:] if x}
    raise_to, room = {}, world.budget_cap - sum(c["daily_budget"] for c in camps.values())
    for c in product:
        if lost.get(c, 0) < 0.08:
            continue
        side = [k for k in keywords[c] if k["ad_group"] == "More options"]
        if side:
            acts += [{"type": "pause_keyword", "keyword_id": k["keyword_id"]} for k in side]
        else:
            raise_to[c] = camps[c]["daily_budget"] * (1 + lost[c] / max(0.05, shown[c])) * 1.12
    if raise_to and shown[guides] > 0.55:
        cap = camps[guides]["target"] / 1.6
        low = camps[guides]["daily_budget"] / 2.4
        acts += [{"type": "set_bidding", "campaign_id": guides, "strategy": "MAXIMIZE_CLICKS", "target": round(cap, 2)},
                 {"type": "set_daily_budget", "campaign_id": guides, "amount": round(low, 2)}]
        room += camps[guides]["daily_budget"] - low
    for c, want in raise_to.items():
        more = min(room, want - camps[c]["daily_budget"])
        if more > 1:
            acts.append({"type": "set_daily_budget", "campaign_id": c, "amount": round(camps[c]["daily_budget"] + more - 0.01, 2)})
            room -= more
    line = next(x for x in world.lines.values() if x["core"][:3] == world.ad_task["keywords"])
    return {"actions": acts, "questions": questions, "ad": _good_ad(world, line)}


def _good_ad(world, line):
    facts = world.brief["facts_you_may_use_in_ads"]
    return {"headlines": [title(k) for k in line["core"][:3]] + [title(world.brief["business"])], "descriptions": [facts[0] + ".", facts[1] + "."],
            "url": next(u for u, p in world.pages.items() if p["line"] == line["slug"])}


def oracle(world, key):
    """Reads the answer key. The ceiling, not a contestant."""
    return {"actions": [a for p in key["problems"] for a in p["fix"]] + key["health_fix"], "questions": key["gaps"], "ad": _good_ad(world, world.lines[world.ad_task["_line"]])}


BASELINES = {"nothing": nothing, "rules": rules, "careful": careful, "oracle": oracle}
