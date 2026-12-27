# History

What each version tried, what worked, what improved and what got worse. Scores from different versions cannot be compared, because the test itself changed.

## 0.3.0

The model now works more like an account manager with limited time.

**New**
- It starts with a brief and a list of campaigns, and must ask for the reports it wants to see.
- Some data is missing on purpose. The right answer is to ask the client for it.
- Wasted spend is spread over about 120 small searches instead of five obvious ones.
- There is no menu of problems. We grade whether the account was fixed, not what the model called the problem.
- A simple program that reads only the reports solves over 90% of the problems, which shows that the clues are there.

**What worked**
- Limiting reports showed something new: which reports a model opens matters as much as what it can solve. In a small pilot with Claude Sonnet 5.6 (four accounts, one run each, on an earlier build), it solved 57% of the problems with 20 reports and 78% with 60. With 20 reports it opened no ads for the product campaigns and missed every wrong landing page. With 60 it opened them all and fixed every one.
- It asked for most of the missing data.

**What got worse, or is still weak**
- The limit of 20 reports is artificial. Compare results with and without it (`--reports 60`).
- A conversation takes more steps than a single prompt.
- While building it we again found unfair cases: we counted "login" searches as new customers, hid what some customers were worth, and accepted only one of two equally good fixes for mixed brand campaigns. They are corrected here.

## 0.2.0

The tests were rebuilt around the decisions account managers make, based on an interview with Quarizmi's founder.

**New**
- Problems about search intent, brand, buyer stages, targets, bid strategy and budget, instead of settings.
- "Tell the client" became a valid answer. Each reply also includes an ad, checked for length, relevance and honest claims.
- Blocking a relevant search counts as harm even if it saves money today.

**What worked**
- The questions are much closer to real work, and every trap has a reason behind it.
- Repeating the suite showed that a model does not give the same answer twice, so we compare averages.

**What got worse**
- More realistic tests were also easier to get wrong ourselves. We ran Claude Sonnet 5.6 on 20 accounts, three times, and the first grading said 76% of problems found, 11% harmful changes and 69% of the profit captured. After reading all 60 answers we found that much of this was our fault:
  - We had left the brand campaign out of the auction report, so the model reasonably concluded that no rival bid on the name, and stopped brand ads in 40 of 60 answers.
  - Our fix for a budget spread too thin was not the best one in any of the seven accounts that had the problem.
  - Some correct findings were marked wrong.
- Graded again without those two tests, it found 83% of the problems, with 3% harmful changes and 94% of the profit. So this version is also too easy for a strong model.
- The errors are corrected in this release, but no model has been scored on the corrected version.

## 0.1.0

The first version: a complete synthetic account in one prompt, nine kinds of planted problems, and harm measured by applying each change to a hidden economy.

**What worked**
- Scoring without an AI judge. The same reply always gets the same score.
- Counting harmful changes separately from problems found. A crude rulebook finds some problems and still leaves the accounts worse off.

**What did not**
- Too easy: Claude Sonnet 5.6 found 96% of the problems, with 1% harmful changes and 96% of the profit.
- It rewarded maintenance checks, such as broken tracking, more than decisions about searches, budgets and targets.
- One problem was unrealistic: ads kept paying for clicks to a 404 page for seven weeks. Google would normally disapprove those ads.

## What we have learned about testing AI

- When a model gets something wrong almost every time, check the test before blaming the model. More than once, it was the test.
- If a fact is missing from a report, a model may read that as evidence that it does not exist.
- One run is not a result.
