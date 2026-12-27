import argparse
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


def report(name, summary):
    harm = "n/a (changed nothing)" if summary["harm_rate"] is None else f"{summary['harm_rate']:.0%} ({summary['harmful']} of {summary['helpful'] + summary['harmful']} fixes that moved profit)"
    print(f"\n{name}: {summary['accounts']} accounts")
    print(f"  Problems found    {summary['found_rate']:.0%} ({summary['found']} of {summary['problems']}), {summary['false_findings']} false alarms")
    print(f"  Problems fixed    {summary['fixed_rate']:.0%}")
    print(f"  Harmful fixes     {harm}, costing ${summary['profit_lost_to_harm']:,.0f}/month")
    print(f"  Profit captured   {summary['profit_captured']:.0%} of what a perfect fix would add")
    if summary["invalid"] or summary["valid_responses"] < summary["accounts"]:
        print(f"  Not executable    {summary['invalid']} actions, {summary['accounts'] - summary['valid_responses']} unreadable replies")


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
    args = ap.parse_args(argv)

    if args.cmd == "prompt":
        print(render(generate(args.vertical, args.seed)[0]))
    elif args.cmd == "key":
        _, key = generate(args.vertical, args.seed)
        print(json.dumps({"problems": [{k: x for k, x in p.items() if k[0] != "_"} for p in key["problems"]],
                          "traps": [{k: x for k, x in t.items() if k != "flows"} for t in key["traps"]]}, indent=2))
    elif args.cmd == "score":
        text = sys.stdin.read() if args.file == "-" else pathlib.Path(args.file).read_text(encoding="utf-8")
        print(json.dumps(score(*generate(args.vertical, args.seed), text), indent=2))
    elif args.cmd == "baseline":
        results = []
        for v, s in suite(args.seeds):
            world, key = generate(v, s)
            results.append(score(world, key, BASELINES[args.name](world, key)))
        report(args.name, summarize(results))
    else:
        out = pathlib.Path(args.out) / args.model.replace("/", "_")
        out.mkdir(parents=True, exist_ok=True)
        results = []
        for v, s in suite(args.seeds):
            world, key = generate(v, s)
            print(f"{v}-{s} ...", end=" ", flush=True)
            text = PROVIDERS[args.provider](args.model, render(world), args.max_tokens, args.base_url)
            r = score(world, key, text)
            (out / f"{v}-{s}.json").write_text(json.dumps({"reply": text, "score": r}, indent=2), encoding="utf-8")
            print(f"found {r['found']}/{r['problems']}, harmful {r['harmful']}")
            results.append(r)
        summary = summarize(results)
        (out / "summary.json").write_text(json.dumps({"model": args.model, "seeds": args.seeds, **summary}, indent=2), encoding="utf-8")
        report(args.model, summary)
    return 0
