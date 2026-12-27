"""The conversation: the model asks for reports, then gives its answer."""

from .reports import MAX_REPORTS, opening, report
from .scorer import parse_response

MAX_TURNS = 14


def run(world, ask, limit=MAX_REPORTS):
    """`ask(messages)` returns the model's next reply. Returns (final reply, list of reports used)."""
    messages, used, misses = [{"role": "user", "content": opening(world, limit)}], [], 0
    text = ""
    for turn in range(MAX_TURNS):
        text = ask(messages)
        reply = parse_response(text)
        if reply is not None and "actions" in reply:
            break
        wanted = reply.get("requests") if reply else None
        if not isinstance(wanted, list) or not wanted:
            misses += 1
            if misses > 1:
                break
            answer = 'Reply with one JSON object: {"requests": [...]} to see reports, or your final answer with "actions".'
        else:
            parts = []
            for q in wanted:
                q = q if isinstance(q, dict) else {"report": q}
                if len(used) >= limit:
                    parts.append("No reports left. Give your final answer now.")
                    break
                label = " ".join(str(q[k]) for k in ("report", "campaign_id", "offset") if q.get(k))
                try:
                    parts.append(f"## {label}\n" + report(world, q.get("report"), q.get("campaign_id"), q.get("offset", 0)))
                    used.append(label)
                except ValueError as e:
                    parts.append(f"## {label}\n{e} (not counted)")
            answer = "\n".join(parts) + f"\n\nReports left: {limit - len(used)}."
        if turn == MAX_TURNS - 2:
            answer += " This is your last turn: give your final answer now."
        messages += [{"role": "assistant", "content": text or "(empty)"}, {"role": "user", "content": answer}]
    return text, used


