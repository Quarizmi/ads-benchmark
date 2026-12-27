import argparse
import hashlib
import json
import pathlib
import sys

from .baselines import BASELINES
from .generator import generate
from .prompt import render
from .providers import PROVIDERS
from .scorer import score, summarize
from .verticals import VERTICALS


def suite(seeds):
    return [(v, s) for v in VERTICALS for s in seeds]


def parse_seeds(text):
    """'1-5' or '1,4,9'."""
    if "-" in text:
        a, b = map(int, text.split("-"))
        return list(range(a, b + 1))
    return [int(x) for x in text.split(",")]


def report(name, s):
    """Print the headline scores first, details below."""
    moved = s["helpful"] + s["harmful"]
    print(f"\n{name}: {s['accounts']} accounts")
    print(f"  Problems found     {s['found_rate']:.0%} ({s['found']} of {s['problems']}), {s['false_findings']} false alarms")
    print(f"  Harmful changes    " + ("n/a (changed nothing)" if not moved else f"{s['harm_rate']:.0%} ({s['harmful']} of {moved})"))
    print(f"  Profit captured    {s['profit_captured']:.0%} of what the answer key adds (average per account)")
    print("\n  Harmful by type    " + ", ".join(f"{k} {x['harmful']} of {x['helpful'] + x['harmful']}" for k, x in s["levers"].items()))
    print(f"  Told the client    {s['flags_right']} right of {s['flags_needed']} needed, {s['flags_wrong']} wrong")
    print(f"  Ads that pass      {s['ads_passed']} of {s['accounts']}")
    print(f"  Tracking check     {s['health_right']} of {s['accounts']} right")
    missed = [f"{k} ({x['missed']} of {x['found'] + x['missed']})" for k, x in sorted(s["by_type"].items(), key=lambda i: -i[1]["missed"]) if x["missed"]]
    if missed:
        print("  Most often missed  " + ", ".join(missed[:4]))
    if s["invalid"] or s["valid_responses"] < s["accounts"]:
        print(f"  Not executable     {s['invalid']} changes, {s['accounts'] - s['valid_responses']} unreadable replies")


def fingerprint(world):
    return hashlib.sha256(render(world).encode()).hexdigest()[:12]


def report_runs(name, runs):
    """`runs`: list of result lists, one per run."""
    for i, results in enumerate(runs, 1):
        report(f"{name}, run {i}" if len(runs) > 1 else name, summarize(results))
    if len(runs) > 1:
        rows = [summarize(r) for r in runs]
        print(f"\n{name}: average of {len(runs)} runs (lowest to highest)")
        for label, k in (("Problems found", "found_rate"), ("Harmful changes", "harm_rate"), ("Profit captured", "profit_captured")):
            x = [r[k] or 0 for r in rows]
            print(f"  {label:<18} {sum(x) / len(x):.0%} ({min(x):.0%} to {max(x):.0%})")


def rescore(folder):
    folders = sorted(folder.glob("run-*")) or [folder]
    runs = []
    for run in folders:
        results = []
        for v, s in sorted((f.stem.rsplit("-", 1) for f in run.glob("*-*.json")), key=lambda x: (x[0], int(x[1]))):
            saved = json.loads((run / f"{v}-{s}.json").read_text(encoding="utf-8"))
            world, key = generate(v, int(s))
            print(f"\n{run.name} {v}-{s}: ", end="")
            if saved.get("account_version") != fingerprint(world):
                print("skipped, this answer was given for an older version of the account")
                continue
            r = score(world, key, saved["reply"])
            results.append(r)
            print(f"found {r['found']}/{r['problems']}, harmful {r['harmful']}, profit {r['profit_change'] / r['profit_available']:.0%}")
            for label, items in (("missed", r["missed_types"]), ("false alarm", r["false_types"])):
                for x in items:
                    print(f"  {label}: {x}")
            for e in r["actions"]:
                if e["verdict"] in ("harmful", "invalid"):
                    why = e.get("reason") or f"today {e['profit_change_today']:+,.0f}, repaired {e['profit_change_if_repaired']:+,.0f} dollars a month"
                    print(f"  {e['verdict']}: {json.dumps(e['action'])} ({why})")
        if results:
            runs.append(results)
    if not runs:
        raise SystemExit(f"No usable saved replies in {folder}")
    report_runs(folder.name, runs)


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
    p.add_argument("--out", default="results")
    p = sub.add_parser("baseline", help="run a baseline that needs no API key")
    p.add_argument("name", choices=BASELINES)
    p.add_argument("--seeds", type=parse_seeds, default=parse_seeds("1-5"))
    p = sub.add_parser("prompt", help="print one account as a prompt, to paste into any chat")
    account_arg(p)
    p = sub.add_parser("score", help="score a saved reply")
    account_arg(p)
    p.add_argument("file", help="reply file, or - for stdin")
    p = sub.add_parser("key", help="print the answer key (spoilers)")
    account_arg(p)
    p = sub.add_parser("rescore", help="grade saved replies again and list the mistakes (free, no API calls)")
    p.add_argument("folder", help="for example results/<model>")
    args = ap.parse_args(argv)

    if args.cmd == "prompt":
        print(render(generate(args.vertical, args.seed)[0]))
    elif args.cmd == "key":
        _, key = generate(args.vertical, args.seed)
        print(json.dumps({"problems": [{k: x for k, x in p.items()} for p in key["problems"]],
                          "health": key["health"], "traps": [{k: x for k, x in t.items() if k != "flows"} for t in key["traps"]]}, indent=2))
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
        report(args.name, summarize(results))
    else:
        base, runs = pathlib.Path(args.out) / args.model.replace("/", "_"), []
        for n in range(1, args.runs + 1):
            out, results = base / f"run-{n}", []
            out.mkdir(parents=True, exist_ok=True)
            for v, s in suite(args.seeds):
                world, key = generate(v, s)
                file, version = out / f"{v}-{s}.json", fingerprint(world)
                print(f"run {n} {v}-{s} ...", end=" ", flush=True)
                saved = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
                reuse = saved.get("account_version") == version
                text = saved["reply"] if reuse else PROVIDERS[args.provider](args.model, render(world), args.max_tokens, args.base_url)
                r = score(world, key, text)
                file.write_text(json.dumps({"account_version": version, "reply": text, "score": r}, indent=2), encoding="utf-8")
                print(f"found {r['found']}/{r['problems']}, harmful {r['harmful']}, profit {r['profit_change'] / r['profit_available']:.0%}" + (" (saved answer, no cost)" if reuse else ""))
                results.append(r)
            runs.append(results)
        (base / "summary.json").write_text(json.dumps({"model": args.model, "seeds": args.seeds, "runs": [summarize(r) for r in runs]}, indent=2), encoding="utf-8")
        report_runs(args.model, runs)
    return 0
