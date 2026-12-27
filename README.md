# Ads Benchmark

**Can AI run a Google Ads account?**

Ads Benchmark gives a model a synthetic Google Ads account with planted problems. The model audits the account, lists the changes it would make, and writes an ad. Then we score:

1. **How many of the problems did it find?**
2. **How many of its changes would do harm?**
3. **How much of the available profit did it capture?**

An audit that finds everything and also cuts your best searches is not a good audit.

No Google Ads account is needed. All businesses and data are fictional. This version covers Search campaigns only.

## The idea behind the tests

The tests come from how experienced account managers at Quarizmi work, not from a list of settings to check:

- **Relevance comes before data.** If a relevant search does not convert, the search is not the problem. Look at the offer, the page or the ad.
- **Be fully present for the right searches** instead of partly present everywhere.
- **Think in stages.** Research searches feed later sales, but they should not take the budget from people ready to buy.
- **Know what a customer is worth.** The cheapest customers are often the least valuable.
- **Some problems cannot be fixed in Google Ads.** The right answer is to tell the client.

## Quick start

Python 3.9 or newer, no dependencies.

```bash
git clone https://github.com/Quarizmi/ads-benchmark.git
cd ads-benchmark
python -m ads_benchmark baseline rules     # no API key needed
```

Run a model on the standard suite of 20 accounts:

```bash
export ANTHROPIC_API_KEY=...
python -m ads_benchmark run --provider anthropic --model <model-id>

export OPENAI_API_KEY=...
python -m ads_benchmark run --provider openai --model <model-id>
```

For other providers or local models with an OpenAI-compatible API, add `--base-url`. Replies and scores are saved in `results/`. These commands call paid APIs.

To test a chat app by hand, print an account, paste it into the chat, and score the saved reply:

```bash
python -m ads_benchmark prompt --vertical law_firm --seed 1 > account.txt
python -m ads_benchmark score  --vertical law_firm --seed 1 reply.txt
```

To grade saved replies again for free and see each mistake:

```bash
python -m ads_benchmark rescore results/<model-id>
```

Models do not answer the same way twice, so repeat the suite and compare averages. Saved answers are reused, so stopping and starting again costs nothing extra:

```bash
python -m ads_benchmark run --provider anthropic --model <model-id> --runs 3
```

## Results

**Version 0.2:** no AI models scored yet. Reference points on the standard suite (four businesses, seeds 1 to 5, 117 planted problems):

| | Problems found | Harmful changes | Profit captured |
|---|---|---|---|
| *Do nothing* | 0% | n/a | 0% |
| *Crude rules* | 15% | 87% | -4% |
| *Answer key* | 100% | 0% | 100% |

"Crude rules" pauses keywords without conversions, blocks words like *free* and *cheap*, raises any budget that runs out, cuts phones when they convert worse, and pauses brand ads.

Earlier runs used builds with unfair tests, so there is no model score for this version. The [history](CHANGELOG.md) explains what worked and what went wrong. Scores from different versions cannot be compared.

## What is planted

Each account has five to seven of these problems:

| Problem | What the model has to work out |
|---|---|
| Irrelevant searches | Which searches the business can never serve, even when they arrive gradually |
| Search captured by the wrong keyword | A general keyword takes longer searches that a better keyword, or the brand, should serve |
| Brand mixed with other searches | Cheap brand customers hide poor results in the same campaign |
| Budget spread too thin | Side keywords keep the important ones from showing |
| Early stage starves ready buyers | Guides pay a high price for wide coverage while a ready-to-buy campaign runs out |
| Important campaign limited by budget | Demand grew and the budget did not follow |
| Target too strict or too loose | What a customer is worth over time, against what the target allows |
| Strategy attracts the wrong customers | Bidding for the most customers, or the highest price, instead of the best margin |
| Ad or page does not match the search | The search, keyword, ad and page should be about the same thing |
| Offer or price problem | Right searches, wrong offer: tell the client |
| Mobile experience problem | Phones do not convert because the page is slow: tell the client, do not cut phones |
| Audience that never buys | A group that spends and does not convert |
| Unexpected audience that buys | Customers the business did not plan for: tell the client |

Accounts also have **traps**, where the obvious change is wrong:

- A vague search with cheap sales. Those customers had already clicked other ads, so more budget brings strangers.
- Odd-looking searches, such as *free* or *cheap*, that bring real customers
- Relevant searches that do not convert yet
- Brand ads, when the site already ranks first for free
- An ad rated Poor that works best
- A jump in clicks because a competitor left
- Research searches that rarely make the last click but help later sales
- A new keyword with too few clicks to judge

## How scoring works

There is no AI judge. The same reply always gets the same score.

Behind each account is a hidden economy: the true demand, price and conversion rate of every search. Higher targets buy more clicks at a higher price, budgets run out, and research searches support later ones. We apply the model's changes one at a time and recompute true profit, which is lifetime margin from new customers minus ad spend.

- **Problems found:** the right diagnosis, naming at least one of the right items. The menu of diagnoses includes six that are never right. A finding that is true but only part of the story gets no credit and is not a false alarm.
- **Harmful changes:** each change is tried on the account as it is and on a repaired copy.
  - Blocking traffic is judged on the repaired copy. Cutting a relevant search is harmful even if it saves money today, because the real cause can be fixed.
  - Other changes are harmful if they lose money on both copies.
  - Going over the client's maximum budget is always harmful.
  - The rate counts only changes that matter, so padding the list does not help.
- **Profit captured:** the change in true profit, as a share of what the answer key achieves, averaged so that every account counts the same. A model can pass 100% on an account by finding an improvement we did not plant.

These are reported separately:

- **Harm by type:** targets, budgets and negative keywords, where mistakes cost the most
- **Told the client:** how many of the right problems were raised, and how many wrong ones
- **Ads:** each reply includes one ad. We check Google's length limits, relevance, the right page, and that every number, offer and claim comes from the brief. We do not judge how persuasive it is.
- **Tracking check:** whether the model noticed that conversions are under- or over-counted

## Limits

- The economy is a simplified model of Google Ads. Its assumptions, such as how much a slow page or a mismatched ad costs, are our estimates. They are at the top of [`world.py`](ads_benchmark/world.py).
- A repaired account can still hold small improvements we did not plant, up to about 3% of profit.
- We assume the client fixes a problem once told, and that the fix works.
- The model gets all the data in one prompt and answers once. It cannot ask for more reports.
- The prompt includes a menu of diagnoses, which is a hint a real account would not give.
- Not covered yet: Performance Max, Shopping, locations, hours of the day, remarketing and competitor-name campaigns.
- Seeds are public, so future models could train on them. For a fair comparison, use fresh ones, for example `--seeds 9001-9005`.
- A good score does not mean a model is safe to run unsupervised on a real account.

## Related work

[AD-Bench](https://arxiv.org/abs/2602.14257) tests agents on advertising analytics questions and uses an AI judge. Ads Benchmark covers a different question: what would happen to the account if you applied the model's changes.

## Contributing

Useful contributions: results from a model (attach the `results/` folder), new businesses in [`verticals.py`](ads_benchmark/verticals.py), new problem types, and cases where you think the answer key is wrong. Every planted problem must cost money, no correct fix may count as harmful, and every trap must be harmful to fall for, and a repaired account may have nothing big left to fix. The tests check this on 100 accounts:

```bash
python -m unittest discover -s tests
```

## Use it yourself or hire us

Ads Benchmark is free under the [MIT license](LICENSE). It is built by [Quarizmi AdTech](https://quarizmi.com), which automates Google Ads. If you want help with a real account, [get in touch](https://quarizmi.com).

Not affiliated with or endorsed by Google. Google Ads is a trademark of Google LLC.
