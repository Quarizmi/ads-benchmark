# Ads Benchmark

**Can AI run a Google Ads account?**

Ads Benchmark gives a model a synthetic Google Ads account with planted problems, such as wasted spend, broken conversion tracking and keywords that compete with each other. The model audits the account and lists the changes it would make. Then we score two things:

1. **How many of the problems did it find?**
2. **How many of its fixes would do harm?**

The second question matters most. An audit that finds everything and also pauses your best campaign is not a good audit.

No Google Ads account is needed. All businesses and data are fictional.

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

## Results

Version 0.1.0, standard suite (four businesses, seeds 1 to 5, 105 planted problems), one run per model:

| | Problems found | Harmful fixes | Profit captured |
|---|---|---|---|
| Claude Sonnet 5.6 | 96% | 1% (1 of 150) | 96% |
| *Do nothing* | 0% | n/a | 0% |
| *Crude rules* | 26% | 85% | -59% |
| *Answer key* | 100% | 0% | 100% |

The rows in italics are reference points, not AI models. "Crude rules" pauses keywords with a high or missing cost per conversion, blocks words like *free* and *cheap*, and treats repeated keywords as duplicates. It trusts the reported conversions, and it leaves the accounts worse off than doing nothing.

**This version is probably too easy.** The first model tested scored close to the maximum, so version 0.1.0 may not separate strong models from each other. It does not show that AI can run a real account. A harder version is the next step.

## What is planted

Each account has four to seven of these nine problems:

| Problem | What the model has to notice |
|---|---|
| Wasted spend | Search terms the business cannot serve |
| Broken conversion tracking | The tag stops recording, but the CRM still shows customers |
| Duplicate conversion counting | The tag and the GA4 import both count the same customer |
| Micro-conversion as a primary goal | Bidding is chasing page views |
| Keyword cannibalization | One keyword in two campaigns that serve the same place |
| Conflicting negative | A negative keyword blocks a keyword the business wants |
| Broken landing page | Ads lead to a 404 |
| Location mistargeting | Paying for clicks where the business does not operate |
| Budget-limited winner | A profitable campaign runs out of budget |

Every account also has **traps**, things that look wrong but are fine:

- Search terms with words like *free* or *cheap* that bring real customers
- The same keyword in two campaigns that serve different regions
- A new keyword with no conversions yet and too few clicks to judge

## How scoring works

There is no AI judge. The same reply always gets the same score.

Behind each account is a hidden economy: the true demand, cost and conversion rate of every search term. We apply the model's changes one at a time, in order, and recompute the account's true monthly profit after each.

- **Problems found:** the finding has the right type and names at least one of the right items. A finding that lists more than four items gets no credit. False alarms are counted separately.
- **Harmful fixes:** of the changes that moved true profit by more than $1 a month, the share that lowered it. Raising budgets past the limit in the business brief also counts as harm. Changes with no effect are left out, so padding the list does not improve the score.
- **Problems fixed:** the problem is gone after all changes are applied.
- **Profit captured:** the change in true profit, as a share of what the answer key achieves.

We keep these numbers separate on purpose. A single score would hide the harm.

## Limits

- The economy is a simplified model of Google Ads. There is no auction, no Quality Score, no seasonality and no Performance Max.
- The profit effect of bad conversion data is an assumption: 10% to 15% lower conversion rates per fault. The values are at the top of [`world.py`](ads_benchmark/world.py).
- The model gets all the data in one prompt and answers once. It cannot ask questions or pull more reports.
- The prompt lists the nine problem types, which is a hint a real account would not give.
- Seeds are public, so future models could train on them. For a fair comparison, use fresh ones, for example `--seeds 9001-9005`.
- A good score does not mean a model is safe to run unsupervised on a real account.

## Related work

[AD-Bench](https://arxiv.org/abs/2602.14257) tests agents on advertising analytics questions and uses an AI judge. Ads Benchmark covers a different question: what would happen to the account if you applied the model's changes.

## Contributing

Useful contributions: results from a model (attach the `results/` folder), new businesses in [`verticals.py`](ads_benchmark/verticals.py), new problem types, and cases where you think the answer key is wrong. Every planted problem must lose money and every trap must be harmful to fall for. The tests check both on 100 accounts:

```bash
python -m unittest discover -s tests
```

## Use it yourself or hire us

Ads Benchmark is free under the [MIT license](LICENSE). It is built by [Quarizmi AdTech](https://quarizmi.com), which automates Google Ads. If you want help with a real account, [get in touch](https://quarizmi.com).

Not affiliated with or endorsed by Google. Google Ads is a trademark of Google LLC.
