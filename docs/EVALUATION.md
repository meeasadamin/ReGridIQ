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
   true surge, and a forecast that is off by the prediction error step 4 measured (29% of
   the surge's excess; step 3 first assumed 15%).
2. Tune the fixed delay, each lookup-table cell and the planner's safety margin to the
   smallest value that keeps "went over a limit" at 2% or less on these outages.
3. Sample 1,000 new outages (seed 202) and run every method on them, against the true surge.
4. Report both numbers for every method: `results/methods_test.csv` and `.md`.
5. The worst case (`regridiq simulate worst-case`, step 4): steps 1 to 4 again with
   forecasts as far off as on the small groups of homes they were measured on (85%), and the
   planner's margin tuned again for them. The other methods use no forecast, so they keep
   their settings (`results/methods_worst_case.md`).

**Checkpoint:** the planner must wait less than the lookup table on average, and go over a
limit no more often. Otherwise fix the margin before building any screens.

Two rules of the scoring. In the cases below, the forecasts and the tuned settings stay as
they are; only the truth changes. When the planner finds no safe plan (the engineer must
decide), it is scored with each feeder it left switched 720 minutes after the one before.

## When the assumptions change

The same comparison again under each case in `configs/simulation.yaml`. Every row is
published, good or bad (`results/sensitivity.csv`).

1. The surge is 40% bigger.
2. The surge fades twice as slowly: over 340 minutes instead of the measured 170.
3. The predictions are much less accurate: off by 60%, about twice the measured 29%.
4. Every forecast is 0.14 too low, as step 4's model was on 2019 (added in step 4).
5. The surge is 40% smaller.
6. A busy station: 88% loaded at its daily peak (the top of the plan's 75 to 88%), not 100%.
7. A less busy station: 65% loaded at its daily peak.

Cases 6 and 7 show what waiting costs where it buys nothing: step 3 found that on the busy
station the measured surge breaks no limit even with every feeder switched on at once.

## The other checks

| Part | Test | Simpler method to beat | Target |
|---|---|---|---|
| Surge prediction (step 4) | Error on January to May 2019, after training on June to December 2018 | The average surge for that outage length | Lower mean absolute error |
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

Every number here was written to `results/` by code in this repository: `uv run regridiq
surge train` (step 4), then `simulate tune`, `simulate compare`, `simulate sensitivity` and
`simulate worst-case`. The station reaches 100% of its rating at its daily peak
(docs/ASSUMPTIONS.md, item 6). Tuned on 1,000 outages (seed 101), reported on 1,000 others
(seed 202).

### Surge prediction (`results/surge_prediction.md`)

The surge over the first hour back, read as a peak (docs/DATA.md, step 4), on the 100
shared outages of January to May 2019, after training on the 196 of June to December 2018:

| Model | Mean absolute error of the peak |
|---|---|
| Average for the outage length | 0.354 |
| LightGBM | 0.331 |

LightGBM is 6.5% better: it passes, but only just, and the lead is not certain. Resampling
the 100 test outages 10,000 times, LightGBM is better in 87% of the resamples, and 90% of its
leads fall between -0.010 and 0.055: a tie can't be ruled out. Two reasons it can't do much
better:

- **The groups are small.** Each shared outage is 3 to 19 homes, and most of the error is
  the noise of single homes. Fitting the squared errors against 1 / homes leaves about 0.15
  that would stay on a feeder of 800 homes: 29% of the surge's excess. On the groups as they
  are, the error is 85% of the excess.
- **Most of what stays is a bias.** The model under-predicted the 2019 months by 0.14 on
  average: their excess was 0.53 against 0.46 in 2018, and nothing in the features says
  why. Without the bias the spread would be about 12%. Under-predicting is the dangerous
  direction: the planner then waits too little. The simple average was less biased
  (-0.04): LightGBM wins by scattering less, not by being right on average.

Step 3's simulation takes the 29% as its prediction error, and the 85% as the worst case.
Those forecasts are off at random, not biased, so sensitivity case 4 adds the bias: every
forecast 0.14 too low.

The app doesn't know the load in the hour before an outage, LightGBM's most used feature,
and takes it as normal. Tested that way, the error is 0.334 rather than 0.331 (*one-off
check*), so the guess costs little.

### The four methods (`results/methods_test.md`)

With the measured 29% error. Tuning again gave the same settings as with the assumed 15%: a
fixed delay of 14 minutes and a safety margin of 10%.

| Method (1,000 outages) | Over a limit | Average wait |
|---|---|---|
| All at once | 4.9% | 0.0 min |
| One fixed delay (14 min) | 1.6% | 34.9 min |
| Lookup table by outage length and temperature | 1.4% | 32.9 min |
| Planner with a 10% safety margin | 1.0% | 0.6 min |

The checkpoint passed. The planner waits 0.6 minutes on average against the lookup table's
32.9, and goes over a limit in 1.0% of outages against 1.4%. In about 95% of outages no
feeder needs to wait: the fixed delay and the lookup table wait in those too. With the
assumed 15% error (step 3), the planner went over in 0.3% at 0.5 minutes.

### The worst case (`results/methods_worst_case.md`)

Forecasts off by 85%, the planner's margin tuned again on them: still 10%, because that
already met the 2% target on the tuning outages.

| Method (1,000 outages) | Over a limit | Average wait |
|---|---|---|
| All at once | 4.9% | 0.0 min |
| One fixed delay (14 min) | 1.6% | 34.9 min |
| Lookup table by outage length and temperature | 1.4% | 32.9 min |
| Planner with a 10% safety margin | 1.6% | 1.1 min |

The planner stays under the 2% target, but here it goes over a limit a little more often
than the lookup table (1.6% against 1.4%), so the checkpoint would not pass. It still waits
1.1 minutes, against 32.9.

### When the assumptions change (`results/sensitivity.md`)

The share of outages that went over a limit, with the settings above and the measured 29%
error. The fixed delay and the lookup table wait 34.9 and 32.9 minutes in every case,
because neither their settings nor the outages change.

| Case | All at once | One fixed delay | Lookup table | Planner | Planner's wait |
|---|---|---|---|---|---|
| As measured (above) | 4.9% | 1.6% | 1.4% | 1.0% | 0.6 min |
| 1. Surge 40% bigger | 13.6% | 8.9% | 9.1% | 13.4% | 0.6 min |
| 2. Surge fades over 340 min, not 170 | 15.0% | 14.7% | 14.3% | 14.6% | 0.6 min |
| 3. Predictions off by 60% | 4.9% | 1.6% | 1.4% | 1.6% | 0.8 min |
| 4. Forecasts 0.14 too low every time | 4.9% | 1.6% | 1.4% | 4.7% | 0.1 min |
| 5. Surge 40% smaller | 0.0% | 0.0% | 0.0% | 0.0% | 0.6 min |
| 6. Station 88% loaded at its peak | 0.0% | 0.0% | 0.0% | 0.0% | 0.0 min |
| 7. Station 65% loaded at its peak | 0.0% | 0.0% | 0.0% | 0.0% | 0.0 min |

What the rows say:

- **Less accurate predictions (case 3, and the worst case above):** the planner stays
  under the 2% target, but no longer beats the lookup table on it (1.6% against 1.4%).
- **Forecasts too low every time (case 4):** the planner is almost as unsafe as switching
  all at once (4.7% against 4.9%). Its 10% margin adds about 0.04 to a typical excess of
  0.44, nowhere near the 0.14 the forecasts are short by, so it hardly ever waits. This is
  the bias step 4's model showed on 2019.
- **A bigger surge (case 1):** the planner is barely safer than switching all at once
  (13.4% against 13.6%). Its forecast and its 10% margin both expect the measured surge, so
  it sees no reason to wait. The fixed delay and the lookup table do a little better only
  because they wait anyway. No method meets the 2% target.
- **A slower fade (case 2):** waiting tens of minutes barely helps any method. The feeders
  switched first are still surging when the last ones come on, so spreading the switches
  over half an hour hardly lowers the peak. Only waits of hours would.
- **A smaller surge or a less loaded station (cases 5 to 7):** nothing goes over a limit,
  yet the fixed delay and the lookup table still keep customers waiting 33 to 35 minutes.
  The planner waits none on the less loaded stations, and 0.6 minutes on the smaller surge,
  because its forecast still expects the measured size.

So the planner is only as safe as its surge forecast. The 10% margin covers forecast errors
that scatter at random, even large ones, but not a surge that is bigger or longer than the
one measured, nor a forecast that is too low every time, as step 4's was on 2019. The fade
time (170 minutes, measured in 41 homes) and the surge's size on whole feeders are the
assumptions most worth checking against real feeder readings (docs/ASSUMPTIONS.md,
question 5).

### The agent (`results/agent_eval.md`)

**Not passed yet, and not yet run on Claude**, the model the agent is built for. The 40
questions were run on 2 January 2027 on a free local model, Llama 3.2 3B, on a laptop with no
graphics card (42 minutes):

| | Llama 3.2 3B | Target |
|---|---|---|
| Right tool, with the right situation | 15 of 40 | 36 or more |
| Answers with invented numbers | 3 | 0 |

- **It usually picks the right tool but fills it in wrongly.** It called the wanted tool in 35
  of the 40, then got the situation wrong in 20 of those, often sending the prompt's own
  examples (1.5 hours, hour 20) instead of the question's numbers.
- **Urdu is its weak point:** 3 of 19 questions in Urdu or Roman Urdu, 12 of 21 in English.
- **It never asks or declines:** it called a tool in all 4 questions that need none.

So the loop, the tools and the scoring work from end to end, and the invented-number check
caught real inventions. It says nothing about how Claude would score. The prompt was not tuned
to this model, because that would fit it to the wrong one. To repeat it, with Ollama running:

```bash
ollama pull llama3.2:3b
ollama create llama3.2:3b-8k -f evals/llama3.2.Modelfile
# in .env: REGRIDIQ_LLM_BASE_URL=http://localhost:11434 and REGRIDIQ_LLM_MODEL=llama3.2:3b-8k
uv run regridiq agent eval
```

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
