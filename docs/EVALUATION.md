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

1. Sample 1,000 outages (seed 101): outage length 1 to 8 hours, 4 to 10 feeders shed, and
   a real hour from Lahore's May to September history, so the time of day and the air
   temperature go together (without the history: any time, 25 to 47 °C). Each feeder gets a
   true surge, and a forecast that is off by the assumed prediction error.
2. Tune the fixed delay, each lookup-table cell and the planner's safety margin to the
   smallest value that keeps "went over a limit" at 2% or less on these outages.
3. Sample 1,000 new outages (seed 202) and run every method on them, against the true surge.
4. Report both numbers for every method: `results/methods_test.csv` and `.md`.

**Checkpoint:** the planner must wait less than the lookup table on average, and go over a
limit no more often. Otherwise fix the margin before building any screens.

Two rules of the scoring. In the cases below, the forecasts and the tuned settings stay as
they are; only the truth changes. When the planner finds no safe plan (the engineer must
decide), it is scored with each feeder it left switched 240 minutes after the one before.

## When the assumptions change

The same comparison again under each case in `configs/simulation.yaml`. Every row is
published, good or bad (`results/sensitivity.csv`).

1. The surge is 40% bigger.
2. The surge fades twice as slowly: over 340 minutes instead of the measured 170.
3. The predictions are much less accurate.
4. The surge is 40% smaller.
5. A busy station: 88% loaded at its daily peak (the top of the plan's 75 to 88%), not 100%.
6. A less busy station: 65% loaded at its daily peak.

Cases 5 and 6 show what waiting costs where it buys nothing: step 3 found that on the busy
station the measured surge breaks no limit even with every feeder switched on at once.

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

Every number here was written to `results/` by `uv run regridiq simulate tune`, then
`simulate compare` and `simulate sensitivity`. The station reaches 100% of its rating at its
daily peak (docs/ASSUMPTIONS.md, item 6). Tuned on 1,000 outages (seed 101), reported on
1,000 others (seed 202).

### The four methods (`results/methods_test.md`)

| Method (1,000 outages) | Over a limit | Average wait |
|---|---|---|
| All at once | 4.9% | 0.0 min |
| One fixed delay (14 min) | 1.6% | 34.9 min |
| Lookup table by outage length and temperature | 1.4% | 32.9 min |
| Planner with a 10% safety margin | 0.3% | 0.5 min |

The checkpoint passed. The planner waits 0.5 minutes on average against the lookup table's
32.9, and goes over a limit in 0.3% of outages against 1.4%. In about 95% of outages no
feeder needs to wait: the fixed delay and the lookup table wait in those too.

### When the assumptions change (`results/sensitivity.md`)

The share of outages that went over a limit. The fixed delay and the lookup table wait 34.9
and 32.9 minutes in every case, because neither their settings nor the outages change.

| Case | All at once | One fixed delay | Lookup table | Planner | Planner's wait |
|---|---|---|---|---|---|
| As measured (above) | 4.9% | 1.6% | 1.4% | 0.3% | 0.5 min |
| 1. Surge 40% bigger | 13.6% | 8.9% | 9.1% | 13.6% | 0.5 min |
| 2. Surge fades over 340 min, not 170 | 15.0% | 14.7% | 14.3% | 15.0% | 0.5 min |
| 3. Predictions much less accurate | 4.9% | 1.6% | 1.4% | 1.2% | 0.6 min |
| 4. Surge 40% smaller | 0.0% | 0.0% | 0.0% | 0.0% | 0.5 min |
| 5. Station 88% loaded at its peak | 0.0% | 0.0% | 0.0% | 0.0% | 0.0 min |
| 6. Station 65% loaded at its peak | 0.0% | 0.0% | 0.0% | 0.0% | 0.0 min |

What the rows say:

- **Much less accurate predictions (case 3):** the planner still goes over a limit less
  often than the lookup table (1.2% against 1.4%), and stays under the 2% target.
- **A bigger surge (case 1):** the planner is no safer than switching all at once. Its
  forecast and its 10% margin both expect the measured surge, so it sees no reason to wait.
  The fixed delay and the lookup table do a little better only because they wait anyway.
  No method meets the 2% target.
- **A slower fade (case 2):** waiting tens of minutes barely helps any method. The feeders
  switched first are still surging when the last ones come on, so spreading the switches
  over half an hour hardly lowers the peak. Only waits of hours would.
- **A smaller surge or a less loaded station (cases 4 to 6):** nothing goes over a limit,
  yet the fixed delay and the lookup table still keep customers waiting 33 to 35 minutes.
  The planner waits none on the less loaded stations, and 0.5 minutes on the smaller surge,
  because its forecast still expects the measured size.

So the planner is only as safe as its surge forecast. The 10% margin covers the assumed
forecast error (15%), not a surge bigger or longer than the one measured in step 1. Step 4
replaces the assumed error with the error measured on later months and tunes the margin
again. The fade time (170 minutes, measured in 41 homes) is the assumption most worth
checking against whole-feeder readings (docs/ASSUMPTIONS.md, question 5).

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

This project's numbers differ. All at once goes over a limit in 4.9% of outages, not 17.8%,
and the two simpler methods wait 33 to 35 minutes, not 55 to 58. The tuned fixed delay
agrees (14 minutes, against 15). The earlier code's station, surge and scoring are not
known, so the gap is not explained here. Neither the 124 °C and 109 °C peaks nor the
106 °C local transformer has been checked yet.
