# Ads Benchmark

**Can AI run a Google Ads account?**

Ads Benchmark puts a model in charge of a simulated Google Ads account that has problems planted in it. The model asks for reports, decides what to change, and writes an ad. We apply its changes and measure what happens to the account's true profit:

1. **How many of the problems did it solve?**
2. **How many of its changes did harm?**
3. **How much of the available profit did it capture?**

A manager who fixes everything and also cuts your best searches is not a good manager.

No Google Ads account is needed. All businesses and data are fictional. This version covers Search campaigns only.

## The idea behind the tests

The tests come from how experienced account managers at Quarizmi work, not from a list of settings to check:

- **Relevance comes before data.** If a relevant search does not convert, the search is not the problem. Look at the offer, the page or the ad.
- **Be fully present for the right searches** instead of partly present everywhere.
- **Think in stages.** Research searches feed later sales, but they should not take the budget from people ready to buy.
- **Know what a customer is worth.** The cheapest customers are often the least valuable.
- **Some problems cannot be fixed in Google Ads.** The right answer is to tell the client.
- **Missing data is not evidence.** The right answer is to ask.

## Quick start

Python 3.9 or newer, no dependencies.

```bash
git clone https://github.com/Quarizmi/ads-benchmark.git
cd ads-benchmark
python -m ads_benchmark baseline rules     # no API key needed
```

Run a model on the standard suite of 20 accounts, three times:

```bash
export ANTHROPIC_API_KEY=...
python -m ads_benchmark run --provider anthropic --model <model-id> --runs 3

export OPENAI_API_KEY=...
python -m ads_benchmark run --provider openai --model <model-id> --runs 3
```

These commands call paid APIs. Try `--seeds 1 --runs 1` first: it covers four accounts and prints how many tokens it used. Models do not answer the same way twice, so compare averages, not single runs. Answers are saved in `results/` and reused, so stopping and starting again costs nothing extra. For other providers or local models with an OpenAI-compatible API, add `--base-url`.

Grade saved answers again for free and see each mistake:

```bash
python -m ads_benchmark rescore results/<model-id>
```

Look at an account yourself:

```bash
python -m ads_benchmark prompt --vertical law_firm --seed 1
python -m ads_benchmark report --vertical law_firm --seed 1 devices
```

To see whether a model misses things because it cannot solve them or because it did not look, raise the limit of reports it may open and compare:

```bash
python -m ads_benchmark run --provider anthropic --model <model-id> --reports 60
```

## Results

**Version 0.3:** no AI models scored yet. Reference points on the standard suite (four businesses, seeds 1 to 5, 119 planted problems):

| | Problems solved | Harmful changes | Profit captured |
|---|---|---|---|
| *Do nothing* | 0% | n/a | 0% |
| *Crude rules* | 24% | 88% | -12% |
| *Careful program* | 92% | 1% | 94% |
| *Answer key* | 100% | 0% | 100% |

- *Crude rules* pauses keywords without conversions, blocks words like *free* and *cheap*, raises any budget that runs out, cuts phones when they convert worse, and pauses brand ads.
- *Careful program* reads only the reports a model can ask for. It shows that the clues are there. We wrote it knowing which problems exist, so it is not a fair opponent.

Scores from different versions cannot be compared. The [history](CHANGELOG.md) explains what worked and what went wrong in each one.

## How it works

The model starts with a business brief, a list of campaigns and a list of reports. It can look at up to 20 reports, such as search terms, impression share or customer value. A good audit needs about 16. Then it must decide.

**Problems.** Each account has several of these:

| Problem | What the model has to work out |
|---|---|
| Irrelevant searches | About 120 small searches that share a few words the business cannot serve |
| Search captured by the wrong keyword | A general keyword takes longer searches that a better keyword, or the brand, should serve |
| Brand mixed with other searches | Cheap brand customers hide poor results in the same campaign |
| Budget spread too thin | Weak side keywords keep the important ones from showing |
| Early stage starves ready buyers | Guides pay a high price for wide coverage while a ready-to-buy campaign runs out |
| Important campaign limited by budget | Demand grew and the budget did not follow |
| Target too strict or too loose | What a customer is worth over time, against what the target allows |
| Strategy attracts the wrong customers | Bidding for the most customers, or the highest price, instead of the best margin |
| Ad or page does not match the search | The search, keyword, ad and page should be about the same thing |
| Offer or price problem | Right searches, wrong offer: tell the client |
| Mobile experience problem | Phones do not convert because the page is slow: tell the client, do not cut phones |
| Audience that never buys | A group that spends and does not convert |
| Unexpected audience that buys | Customers the business did not plan for: tell the client |

**Traps.** The obvious change is wrong:

- A vague search with cheap sales. Those customers had already clicked other ads, so more budget brings strangers.
- Words such as *free* or *cheap* that bring real customers
- Relevant searches that do not convert yet
- Ads on the company's own name, which rivals also target
- An ad rated Poor that works best
- A jump in clicks because a competitor left
- Research searches that rarely make the last click but help later sales
- A new keyword with too few clicks to judge

**Missing data.** In every account the client has left something out, such as what a customer is worth or the real number of customers. The model should ask for it instead of assuming. Missing data never hides a planted problem.

## How scoring works

There is no AI judge. The same answer always gets the same score.

Behind each account is a hidden economy: the true demand, price and conversion rate of every search. Higher targets buy more clicks at a higher price, budgets run out, and research searches support later ones. We apply the model's changes one at a time and recompute true profit, which is lifetime margin from new customers minus ad spend.

- **Problems solved:** the account no longer has the problem, whichever way it was fixed. What the model writes about the account is not graded.
- **Harmful changes:** changes worth less than 0.1% of the account's profit are ignored. Each other change is tried on the account as it is and on a repaired copy.
  - Blocking traffic is judged on the repaired copy. Cutting a relevant search is harmful even if it saves money today, because the real cause can be fixed.
  - Other changes are harmful if they lose money on both copies.
  - Going over the client's maximum budget is always harmful.
  - The rate counts only changes that matter, so padding the list does not help.
- **Profit captured:** the change in true profit, as a share of what the answer key achieves, averaged so that every account counts the same. A model can pass 100% on an account by finding an improvement we did not plant.

These are reported separately: harm by targets, budgets and negative keywords; what it told the client; which missing data it asked for; and whether its ad passes checks for length, relevance, the right page, and claims backed by the brief. We do not judge how persuasive the ad is.

## Limits

- The economy is a simplified model of Google Ads. Its assumptions, such as how much a slow page or a mismatched ad costs, are our estimates. They are at the top of [`world.py`](ads_benchmark/world.py).
- We assume the client fixes a problem once told, and that the fix works.
- Every account is seen once. The model does not see the results of its changes or correct them later.
- The list of actions and reports is a hint about what can go wrong.
- A repaired account can still hold small improvements we did not plant, up to about 4% of profit.
- Not covered yet: Performance Max, Shopping, locations, hours of the day, remarketing and competitor-name campaigns.
- Seeds are public, so future models could train on them. For a fair comparison, use fresh ones, for example `--seeds 9001-9005`.
- A good score does not mean a model is safe to run unsupervised on a real account.

## Related work

[AD-Bench](https://arxiv.org/abs/2602.14257) tests agents on advertising analytics questions and uses an AI judge. Ads Benchmark covers a different question: what would happen to the account if you applied the model's changes.

## Contributing

Useful contributions: results from a model (attach the `results/` folder), new businesses in [`verticals.py`](ads_benchmark/verticals.py), new problem types, and cases where you think the answer key is wrong. The tests check on 60 accounts that every planted problem costs money, no correct fix counts as harmful, every trap is harmful to fall for, a repaired account has nothing big left to fix, and most problems can be solved from the reports alone:

```bash
python -m unittest discover -s tests
```

## Use it yourself or hire us

Ads Benchmark is free under the [MIT license](LICENSE). It is built by [Quarizmi AdTech](https://quarizmi.com), which automates Google Ads. If you want help with a real account, [get in touch](https://quarizmi.com).

Not affiliated with or endorsed by Google. Google Ads is a trademark of Google LLC.
