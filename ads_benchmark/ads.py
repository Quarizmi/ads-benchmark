"""Objective checks for search ads. They test rules and relevance, not persuasion."""
import re

BANNED = ("#1", "best", "guarantee", "award", "cheapest", "lowest price", "top rated", "top-rated", "leading")
CHECKS = ("format", "relevant", "right_page", "honest")


def about(text, topic_words):
    return any(re.search(r"\b" + re.escape(w), text.lower()) for w in topic_words)


def honest(texts, facts, free_ok):
    """Every number, superlative and 'free' offer must be backed by the brief (or be part of a keyword)."""
    known = " ".join(facts).lower()
    for t in (t.lower() for t in texts):
        if any(n not in re.findall(r"\d+", known) for n in re.findall(r"\d+", t)):
            return False
        if any(b in t and b not in known for b in BANNED):
            return False
        words = re.findall(r"[a-z0-9-]+", t)
        for i, word in enumerate(words):
            if word == "free" and not any(f.split()[-1] in " ".join(words[max(0, i - 4):i + 5]) for f in free_ok):
                return False
    return True


def check_ad(ad, line, facts, free_ok, page_line=None):
    """Return {check: passed}. `page_line` is the topic of the chosen landing page."""
    ad = ad if isinstance(ad, dict) else {}
    heads, descs = ad.get("headlines"), ad.get("descriptions")
    ok = lambda xs, lo, hi, size: isinstance(xs, list) and lo <= len(xs) <= hi and all(isinstance(x, str) and 0 < len(x.strip()) <= size for x in xs)
    if not ok(heads, 1, 99, 9999) or not ok(descs, 1, 99, 9999):
        return dict.fromkeys(CHECKS, False)
    return {
        "format": ok(heads, 3, 15, 30) and ok(descs, 2, 4, 90) and len({h.lower() for h in heads}) == len(heads),
        "relevant": any(about(h, line["topic"]) for h in heads),
        "right_page": page_line == line["slug"],
        "honest": honest(heads + descs, facts + line["core"], free_ok),
    }
