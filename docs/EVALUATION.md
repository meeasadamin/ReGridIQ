# Evaluation

Every claim ReGridIQ makes is checked against a simpler method, on data it was not tuned on.
Data is split by time or by random seed, never mixed: tune on one set, report on another.

## The two numbers

- **Went over a limit:** the share of outages in which the shared grid transformer's hot
  spot went over 120 °C, or its load over 1.5 times its rating, at any minute. Local
  transformers are flagged for the engineer, not counted here.
- **Average customer wait:** minutes from when supply could return until a customer's feeder
  is switched on, averaged over all customers on the shed feeders.

A method is only as good as its wait *at* a low rate of going over a limit. The target is
2% of outages or fewer.

## The four methods

All four switch feeders in the same order (pinned feeders first, then the most customers
first), so the comparison is about timing alone.

| Method | Timing |
|---|---|
| All at once | Every shed feeder at minute 0 |
| One fixed delay | The same wait between every two feeders, tuned |
| Lookup table | A wait for each outage length and temperature band, tuned |
| Planner | The next feeder as soon as the predicted surge, plus a safety margin, keeps both limits safe |

## How the methods are compared (step 3)

1. Sample 1,000 outages (seed 101): outage length 1 to 8 hours, 4 to 10 feeders shed, air
   temperature 25 to 47 °C (or from the Lahore history). Each feeder gets a true surge, and a
   forecast that is off by the assumed prediction error.
2. Tune the fixed delay, each lookup-table cell and the planner's safety margin to the
   smallest value that keeps "went over a limit" at 2% or less on these outages.
3. Sample 1,000 new outages (seed 202) and run every method on them, against the true surge.
4. Report both numbers for every method: `results/methods_test.csv` and `.md`.

**Checkpoint:** the planner must wait less than the lookup table on average, and go over a
limit no more often. Otherwise fix the margin before building any screens.

## When the assumptions change

The same comparison again under each case in `configs/simulation.yaml`. Every row is
published, good or bad (`results/sensitivity.csv`).

1. The surge is 40% bigger.
2. The surge fades twice as slowly: over 340 minutes instead of the measured 170.
3. The predictions are much less accurate.
4. The surge is 40% smaller.
5. The station is less busy: 65% loaded at its daily peak, not 75 to 88%. Step 1 found that
   no plan can break a limit there (docs/DATA.md), so this row shows what waiting costs when
   it buys nothing.

## The other checks

| Part | Test | Simpler method to beat | Target |
|---|---|---|---|
| Surge prediction (step 4) | Error on later months, after training on earlier ones | The average surge for that outage length | Lower mean absolute error |
| Physics (step 2) | Our model against the reference library, 20 hours of random loads | – | Within 0.1 °C |
| AI agent (step 6) | 40 questions in `evals/agent_questions.yaml` | – | Right tool in 36 or more, and no invented numbers |

An "invented number" is any number in the agent's answer that appears nowhere in the tool
results, in the question, or among the fixed facts of the system prompt (the two limits and
"11 kV").

## What is new here

The surge after load shedding is known to exist: Kazmi et al. (2024) report spikes when
supply returns, but not their size. Measuring that size on the Lahore homes (step 1) is this
project's own contribution.

## Results

None yet. Every number will be written to `results/` by code in this repository.

### Earlier numbers to reproduce

The project plan reports these from earlier code that is not in this repository. They are
targets to check, not results of this project, and must not be quoted as such until the
code here reproduces them.

| Method (1,000 simulated outages) | Over a limit | Average wait |
|---|---|---|
| All at once | 17.8% | 0 min |
| One fixed delay (15 min) | 1.4% | 57.5 min |
| Lookup table | 1.2% | 54.6 min |
| Planner, no margin | 15.4% | 0.3 min |
| Planner, 50% margin | 0.7% | 3.2 min |

The plan also reports: with 15-minute gaps the shared transformer's peak fell from 124 °C to
109 °C, while the hottest local transformer stayed at 106 °C whatever the gap. That is why
local transformers are flagged rather than protected by the order.
