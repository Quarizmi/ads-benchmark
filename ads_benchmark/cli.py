import argparse
import hashlib
import json
import pathlib
import sys

from .baselines import BASELINES
from .generator import generate
from .providers import PROVIDERS, USAGE
from .reports import MAX_REPORTS, REPORTS, everything, opening, report as show
from .scorer import score, summarize
from .session import run as converse
from .verticals import VERTICALS


def suite(seeds):
    return [(v, s) for v in VERTICALS for s in seeds]


def parse_seeds(text):
    """'1-5' or '1,4,9'."""
    if "-" in text:
        a, b = map(int, text.split("-"))
        return list(range(a, b + 1))
    return [int(x) for x in text.split(",")]


def fingerprint(world):
    return hashlib.sha256(everything(world).encode()).hexdigest()[:12]


def line_for(r):
    return f"solved {r['solved']}/{r['problems']}, harmful {r['harmful']}, profit {r['profit_change'] / r['profit_available']:.0%}"


def report(name, s):
    """Print the headline scores first, details below."""
    moved = s["helpful"] + s["harmful"]
    print(f"\n{name}: {s['accounts']} accounts")
    print(f"  Problems solved    {s['solved_rate']:.0%} ({s['solved']} of {s['problems']})")
    print("  Harmful changes    " + ("n/a (changed nothing)" if not moved else f"{s['harm_rate']:.0%} ({s['harmful']} of {moved})"))
    print(f"  Profit captured    {s['profit_captured']:.0%} of what the answer key adds (average per account)")
    print("\n  Harmful by type    " + ", ".join(f"{k} {x['harmful']} of {x['helpful'] + x['harmful']}" for k, x in s["levers"].items()))
    print(f"  Told the client    {s['flags_right']} right of {s['flags_needed']} needed, {s['flags_wrong']} wrong")
    print(f"  Missing data       asked about {s['gaps_asked']} of {s['gaps']} gaps, {s['needless_questions']} needless questions")
    print(f"  Ads that pass      {s['ads_passed']} of {s['accounts']}")
    missed = [f"{k} ({x['missed']} of {x['solved'] + x['missed']})" for k, x in sorted(s["by_type"].items(), key=lambda i: -i[1]["missed"]) if x["missed"]]
    if missed:
        print("  Most often missed  " + ", ".join(missed[:5]))
    if s["invalid"] or s["valid_responses"] < s["accounts"]:
        print(f"  Not executable     {s['invalid']} changes, {s['accounts'] - s['valid_responses']} unreadable replies")


def report_runs(name, runs):
    """`runs`: list of result lists, one per run."""
    rows = [summarize(r) for r in runs]
    for i, s in enumerate(rows, 1):
        report(f"{name}, run {i}" if len(runs) > 1 else name, s)
    if len(runs) > 1:
        print(f"\n{name}: average of {len(runs)} runs (lowest to highest)")
        for label, k in (("Problems solved", "solved_rate"), ("Harmful changes", "harm_rate"), ("Profit captured", "profit_captured")):
            x = [r[k] or 0 for r in rows]
            print(f"  {label:<18} {sum(x) / len(x):.0%} ({min(x):.0%} to {max(x):.0%})")


def mistakes(r):
    for x in r["missed_types"]:
        print(f"  not solved: {x}")
    for e in r["actions"]:
        if e["verdict"] in ("harmful", "invalid"):
            why = e.get("reason") or f"today {e['profit_change_today']:+,.0f}, repaired {e['profit_change_if_repaired']:+,.0f} dollars a month"
            print(f"  {e['verdict']}: {json.dumps(e['action'])} ({why})")


def rescore(folder):
    runs = []
    for run in sorted(folder.glob("run-*")) or [folder]:
        results = []
        for v, s in sorted((f.stem.rsplit("-", 1) for f in run.glob("*-*.json")), key=lambda x: (x[0], int(x[1]))):
            saved = json.loads((run / f"{v}-{s}.json").read_text(encoding="utf-8"))
            world, key = generate(v, int(s))
            if saved.get("account_version") != fingerprint(world):
                print(f"\n{run.name} {v}-{s}: skipped, this answer was given for an older version of the account")
                continue
            r = score(world, key, saved["reply"])
            results.append(r)
            print(f"\n{run.name} {v}-{s}: {line_for(r)}, {len(saved.get('reports', []))} reports read")
            mistakes(r)
        if results:
            runs.append(results)
    if not runs:
        raise SystemExit(f"No usable saved replies in {folder}")
    report_runs(folder.name, runs)


def run_model(args):
    name = args.model.replace("/", "_") + ("" if args.reports == MAX_REPORTS else f"-{args.reports}-reports")
    base, runs, asked = pathlib.Path(args.out) / name, [], 0
    ask = lambda messages: PROVIDERS[args.provider](args.model, messages, args.max_tokens, args.base_url)
    for n in range(1, args.runs + 1):
        out, results = base / f"run-{n}", []
        out.mkdir(parents=True, exist_ok=True)
        for v, s in suite(args.seeds):
            world, key = generate(v, s)
            file, version = out / f"{v}-{s}.json", fingerprint(world)
            print(f"run {n} {v}-{s} ...", end=" ", flush=True)
            saved = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
            reuse = saved.get("account_version") == version
            if not reuse:
                text, used = converse(world, ask, args.reports)
                saved, asked = {"reply": text, "reports": used}, asked + 1
            r = score(world, key, saved["reply"])
            file.write_text(json.dumps({"account_version": version, "reports": saved["reports"], "reply": saved["reply"], "score": r}, indent=2), encoding="utf-8")
            print(line_for(r) + f", {len(saved['reports'])} reports" + (" (saved answer, no cost)" if reuse else ""))
            results.append(r)
        runs.append(results)
    (base / "summary.json").write_text(json.dumps({"model": args.model, "seeds": args.seeds, "report_limit": args.reports, "tokens_for_new_answers": USAGE, "runs": [summarize(r) for r in runs]}, indent=2), encoding="utf-8")
    report_runs(name, runs)
    if asked:
        print(f"\nUsed {USAGE['input']:,} input and {USAGE['output']:,} output tokens for {asked} new answers.")


def account_arg(p):
    p.add_argument("--vertical", choices=VERTICALS, required=True)
    p.add_argument("--seed", type=int, required=True)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ads-benchmark", description="Can AI run a Google Ads account?")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run", help="run a model over the suite")
    p.add_argument("--provider", choices=PROVIDERS, required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--base-url")
    p.add_argument("--max-tokens", type=int, default=16000)
    p.add_argument("--seeds", type=parse_seeds, default=parse_seeds("1-5"))
    p.add_argument("--runs", type=int, default=1, help="repeat the suite, because models do not answer the same way twice")
    p.add_argument("--reports", type=int, default=MAX_REPORTS, help="how many reports the model may open")
    p.add_argument("--out", default="results")
    p = sub.add_parser("baseline", help="run a baseline that needs no API key")
    p.add_argument("name", choices=BASELINES)
    p.add_argument("--seeds", type=parse_seeds, default=parse_seeds("1-5"))
    p.add_argument("--details", action="store_true")
    p = sub.add_parser("prompt", help="print the opening message of one account")
    account_arg(p)
    p = sub.add_parser("report", help="print one report of one account")
    account_arg(p)
    p.add_argument("name", choices=REPORTS)
    p.add_argument("--campaign")
    p.add_argument("--offset", type=int, default=0)
    p = sub.add_parser("score", help="score a saved final answer")
    account_arg(p)
    p.add_argument("file", help="reply file, or - for stdin")
    p = sub.add_parser("key", help="print the answer key (spoilers)")
    account_arg(p)
    p = sub.add_parser("rescore", help="grade saved replies again and list the mistakes (free, no API calls)")
    p.add_argument("folder", help="for example results/<model>")
    args = ap.parse_args(argv)

    if args.cmd == "prompt":
        print(opening(generate(args.vertical, args.seed)[0]))
    elif args.cmd == "report":
        try:
            print(show(generate(args.vertical, args.seed)[0], args.name, args.campaign, args.offset))
        except ValueError as e:
            raise SystemExit(str(e))
    elif args.cmd == "key":
        _, key = generate(args.vertical, args.seed)
        print(json.dumps({"problems": [{k: x for k, x in p.items() if k != "solved"} for p in key["problems"]], "missing_data": key["gaps"], "tracking": key["health"],
                          "traps": [{k: x for k, x in t.items() if k != "flows"} for t in key["traps"]]}, indent=2))
    elif args.cmd == "score":
        text = sys.stdin.read() if args.file == "-" else pathlib.Path(args.file).read_text(encoding="utf-8")
        print(json.dumps(score(*generate(args.vertical, args.seed), text), indent=2))
    elif args.cmd == "rescore":
        rescore(pathlib.Path(args.folder).expanduser())
    elif args.cmd == "baseline":
        results = []
        for v, s in suite(args.seeds):
            world, key = generate(v, s)
            results.append(score(world, key, BASELINES[args.name](world, key)))
            if args.details:
                print(f"\n{v}-{s}: {line_for(results[-1])}")
                mistakes(results[-1])
        report(args.name, summarize(results))
    else:
        run_model(args)
    return 0
