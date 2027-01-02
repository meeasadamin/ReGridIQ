# Build order

ReGridIQ is built in seven steps. Each step ends with something you can show, and each one
builds on the last. There are no dates: move on when a step's "finished when" is true.

## How the code shows what is left

Every function a later step will write already exists, with its inputs, its outputs and a
docstring that says what it must do. Its body is one line, `raise NotBuiltYet(step, what)`.

- The command line prints "Build step N (...): ... is not written yet" and exits with code 3.
- The app shows "Coming in build step N" where the missing part will go.
- The API answers 501 with `{"step": N}`.
- Tests of unbuilt parts are marked `@pytest.mark.pending(step=N)`. They show as `xfail`
  (expected to fail) while the code raises `NotBuiltYet`. Any other error is a real failure.

To see what a step needs, run `uv run pytest -rx` (every pending test with its step) or
search the code for `NotBuiltYet(N`.

A step is done when its pending marks are deleted and its tests pass. A pending test that
starts passing is reported as a failure (`XPASS(strict)`), so no mark is left behind by mistake.

Already working before step 1: the settings and config files, the shared data objects, the
download command, the database, the API routes, the app's pages, the command line, and the
wrapper around the reference thermal library (`physics/reference.py`).

## Step 1. Data: Lahore homes, outages and the real surge

**Finished when:** one chart shows load before and after outages (`results/surge_chart.png`).

1. `uv run regridiq data download` fetches PRECON and the Lahore weather (about 175 MB).
2. Before writing code, open one house file and `metadata.csv` and check: the column names,
   the time zone, the units, whether the archives really hold houses 1 to 42 (the last two
   archive names overlap at house 31), and how an outage looks (missing rows, or zeros?).
3. Write `data/precon.py`, `data/weather.py`, `data/outages.py` and `data/surge.py`, then
   `pipelines.prepare_data` and `pipelines.measure_surge`.
4. `uv run regridiq data prepare`, then `uv run regridiq data surge`.

Writes `data/interim/precon.parquet`, `artifacts/house_profiles.parquet`,
`artifacts/surge_curve.csv` and `results/surge_chart.png`.

**Tests:** `tests/test_data_pipeline.py`.

**Decide, and write down in docs/DATA.md:**

- Which gaps count as outages (`OutageRules`): the shortest and longest, and which patterns
  to trust. Load shedding runs to a schedule, so outages tend to start near the hour, and
  homes on one feeder lose supply together.
- What "normal load" means for the surge ratio. The first suggestion was the same home's
  median at the same minute of the day over the 7 days before and after. Decided: the
  average, not the median (docs/DATA.md says why).

**Checkpoint.** Read the peak of the surge shape fitted after long outages
(`regridiq data surge` prints it).

- About 1.5 times or more: keep `loading.mode: normal` in `configs/network.yaml`.
- Less: model busier stations, `mode: busy` (75 to 88% loaded).

Then put the measured numbers in `configs/surge.yaml` and set `source: measured`.

**Outcome (26 Dec 2026): busy.** The fitted peak is 1.44, although the curve's single
highest minute reaches 1.63. A worst case with the reference thermal model settled it: at a
65% station not even 1.66 times normal load, on every feeder at once on a 47 °C day,
breaks a limit, so there would be nothing to plan (docs/DATA.md).

**If the 41 homes are too few** for a clear answer, add the 59 REWD-P homes
(`regridiq data download --group rewdp`). Ask LUMS about the REWD-P licence before
publishing results that use it. If many gaps look like meter faults, start from the
published outage scripts (`--group outage_scripts`) and ignore gaps with no clear pattern.

## Step 2. Physics: transformer temperatures, 10 feeders and 50 local transformers

**Finished when:** our thermal model is within 0.1 °C of the reference library over 20 hours
of random loads (`uv run regridiq physics check`).

Write `physics/thermal.py` (`cold_start`, `steady_state`, `simulate`), then
`network/station.py` (`build_station`, `normal_load_kva`) and `pipelines.check_physics`.

The equations are in the docstring of `physics/thermal.py`, read from the reference
library's source. `tests/test_reference.py` already shows that the library, given our
transformers, settles at the textbook values: 112.1 °C (grid transformer) and 117.6 °C (local
transformer) at rated load and 30 °C.

**Tests:** `tests/test_thermal.py`, and the step 2 tests in `tests/test_station.py`.

**Decide:** how homes are mixed into feeders (the recipe in `build_station`'s docstring),
and whether an hourly average stands for the start or the middle of its hour.

**Watch:** `simulate` must take a batch of loads (options × minutes) in one call. The
planner tries many switching times at once, and a Python loop over them would be too slow.

**Outcome (26 Dec 2026): done.** Our model matches the reference library to 1.4e-13 °C, which
is rounding only: both use the same exact equations, confirmed in the library's source.
`simulate` loops over minutes but works on every option at once. Decided:

- **Homes into feeders:** each customer is one PRECON home picked at random, and one factor
  scales every feeder so the station's busiest hour hits its loading target. Before that
  scaling, 10 feeders of these homes already load the 40 MVA transformer to about 0.9 of its
  rating, so a busy station is a realistic size rather than a forced one.
- **Hourly values:** each is an average over its clock hour, so it stands for the middle of
  the hour (hour 20's value is the load at 20:30), with straight lines in between.

The real station (busy, seed 7) peaks at 0.79 of its rating around midnight, when the air
conditioners run, and is quietest at 10 in the morning (0.46).

## Step 3. Planner: safety margin and the three simpler methods

**Finished when:** the results table on 1,000 new outages is in `results/`
(`uv run regridiq simulate tune`, then `simulate compare` and `simulate sensitivity`).

Write `surge/shape.py`, `planner/methods.py`, `planner/greedy.py`, the step 3 functions in
`network/station.py`, then `simulation/scenarios.py`, `simulation/tune.py`,
`simulation/evaluate.py` and their pipelines.

**Tests:** `tests/test_surge_shape.py`, `tests/test_methods.py`, `tests/test_planner.py`,
`tests/test_simulation.py`, and the step 3 tests in `tests/test_station.py`.

**Checkpoint, before building any screens.** The planner must give a shorter average wait
than the lookup table and go over a limit no more often. If it doesn't, fix the margin (or
the planner) first.

Run all the sensitivity cases (six in step 3, seven from step 4) and publish every row,
good or bad.

**Outcome (26 Dec 2026): checkpoint passed, on a station at its rating.** On 1,000 new
outages (seed 202) the planner waits 0.5 minutes on average, against the lookup table's
32.9, and goes over a limit in 0.3% of outages, against 1.4% (`results/methods_test.md`).
Only about 5% of outages need any wait: the simpler methods wait the same in all of them,
while the planner waits only when its forecast says the next feeder would break a limit.

What changed on the way:

- **The station.** On the busy station (79% at its peak) switching every feeder on at once
  never broke a limit: 0 of 1,000 outages, hottest hot spot 103.5 °C, highest load 1.20
  times. The comparison would have been four ties at 0 minutes. All at once starts to
  break limits at a 95% peak (0.8% of outages) and reaches 5.6% at 100%. So we model a
  station at 100% of its rating (docs/ASSUMPTIONS.md, item 6); 88% and 65% are sensitivity
  cases.
- **The temperatures.** Each outage takes a real hour from Lahore's May to September
  history, so its time of day and temperature go together. The station is busiest at
  midnight, when Lahore averages 28 °C.
- **The hot spot overshoots.** After a jump in load the winding heats within minutes, while
  the oil-flow correction (k21 = 2) takes about 100 minutes to catch up. So a surge the load
  limit allows can still break the hot-spot limit. A planner test expected a safe plan at
  45 °C where none exists; it now runs at 35 °C.

Tuned on 1,000 outages (seed 101), in `artifacts/tuning.json`: a fixed delay of 14 minutes
(the plan's was 15) and a margin of 10% (the plan's was 50%, with the forecast error still
assumed at 15%). The lookup table waits 13 to 16 minutes under 35 °C and none from 35 to
45 °C: the hot hours are afternoons, when the station is less loaded, so the temperature
stands in for the time of day. Lahore never reached 45 °C, so that column keeps the fixed
delay.

Decided: a plan that stops at "no safe plan" is scored with each feeder it left switched
`max_wait_min` after the one before (the planner found a safe plan in all 1,000 test
outages). The planner tries "switch now" first and only then every minute up to
`max_wait_min`, in one batch: 3 to 7 times faster, with the same plans.

Changed on 2 Jan 2027: `max_wait_min` from 240 to 720 minutes. On the app's default evening
(6 hours at 45 °C, supply back at 20:00) with F9 put first, F10 is safe at minute 250, so the
planner gave up 10 minutes too early and said "no safe plan".

Sensitivity (`results/sensitivity.md`, docs/EVALUATION.md). With much less accurate
predictions the planner still beats the lookup table (1.2% against 1.4%). With a surge 40%
bigger than measured it is no safer than all at once (13.6%): its forecast and margin
expect the measured surge. With a fade twice as slow, no method's waits help (14 to 15%).
On a smaller surge or a less loaded station nothing breaks a limit, and the simpler methods
still wait 33 to 35 minutes. The planner is only as safe as its forecast, which step 4
measures.

## Step 4. Surge prediction with LightGBM

**Finished when:** LightGBM beats the simple average on later months
(`uv run regridiq surge train`).

Write `surge/predict.py` and `pipelines.train_surge_model`, then use the model in
`services.predict_surge` in place of `surge.shape.expected_peak`. Split the data by time,
never at random: train on earlier months, test on later ones.

**Tests:** `tests/test_predict.py`.

Then run step 3's comparison again, with the model's measured error in place of the assumed
`prediction_error` in `configs/simulation.yaml`. If the predictions are weak, keep a bigger
safety margin and say so in the results.

**Outcome (27 Dec 2026): passed, only just.** On the 100 shared outages of January to May
2019, LightGBM's mean absolute error is 0.331 against the bucket average's 0.354, 6.5% better
(`results/surge_prediction.md`). Not a sure win: it is better in 87% of 10,000 resamples of
the test outages. The model was not tuned further, because the data ends in May 2019: any
change would be judged on the same 100 outages already looked at.

Decided on the way (docs/DATA.md, step 4):

- **One row per shared outage** (3 to 19 homes that lost supply together: 296 of them), not
  per home, and **the surge over the first hour** read as a peak through step 1's shape. On
  the first 12 minutes the groups were so noisy that LightGBM lost to the average.
- **Train on June to December 2018, test on January to May 2019.** A March cut would leave
  32 test outages.
- **The forecast error at feeder size.** Most of the error is single-home noise. Taking it
  out leaves 29% of the surge's excess for a feeder of 800 homes (in place of the assumed
  15%), and the groups as they are give 85%, run as a worst case. Most of the 29% is a bias:
  the model under-predicted 2019 by 0.14.
- **The app** forecasts with the model (`services.predict_surge`). It doesn't know the load
  before the outage, so takes it as normal.
- **A sensitivity case moved:** "predictions much less accurate" is now 60%, about twice the
  measured error, in place of 40%.

Step 3 again, with the measured 29%: the tuned settings did not change (14 minutes, 10%
margin). The planner goes over a limit in 1.0% of outages at 0.6 minutes, against the lookup
table's 1.4% at 32.9: the checkpoint still passes. In the worst case (85%, margin tuned
again, still 10%) the planner goes over in 1.6% at 1.1 minutes: under the 2% target, but
more often than the lookup table. Forecasts that scatter at random, even 85%, needed no
bigger margin, so the results keep 10%.

But the bias does. In the new sensitivity case 4, every forecast 0.14 too low as on 2019,
the planner goes over a limit in 4.7% of outages, almost as often as all at once (4.9%).
**Open:** the margin that a 0.14 bias needs, and what it costs in waiting, is being
measured; then decide whether the planner keeps 10% or plans for the bias.

## Step 5. Streamlit app: map, plan, what-if and approval

**Finished when:** the public link works.

Write `planner/explain.py`. On the plan page, add the map of feeders and the approve /
change / reject buttons (save with `db.repository.save_plan`, then `record_decision`). On
the what-if page, add the transformer's predicted hot spot and load, minute by minute.

**Tests:** `tests/test_explain.py`. `tests/test_app.py` already checks that every page runs.

To deploy (step by step in docs/DEPLOY.md): Streamlit Community Cloud (or the Docker image)
with a free PostgreSQL database in `REGRIDIQ_DATABASE_URL`. Commit `artifacts/`: the app needs the files steps 1 to 4 wrote
there, because the raw data is not deployed.

**Outcome: built on 28 Dec 2026, live by 2 Jan 2027 at https://regridiq.streamlit.app.**

- **Explanations** (`planner/explain.py`): one sentence per step, from the numbers the
  planner recorded. For example: "Feeder 10 (1,310 customers) at minute 112: waited 112 min
  for the hot spot to cool; predicted peak 120 °C, at the limit, and 1.03 times rated load."
- **What if?**: the shared transformer's hot spot and load, minute by minute, for the
  planner and for all at once (`planner/course.py`, drawn by `charts.course_chart`). Each
  plan's course is worked out from the same surge forecast, with the margin, that the
  planner uses, so its peaks are exactly the ones the plan's steps predicted (a test checks
  this). At 45 °C after a 6-hour outage at 8 pm, all at once reaches 139 °C; the planner
  holds 120 °C.
- **Restoration plan**: a one-line diagram of the station (transformer, 11 kV busbar, a
  breaker per feeder coloured by when it switches on), not a map: the simulated station has
  no feeder locations. Approve, change or reject, saved with the engineer's name
  (`save_plan`, then `record_decision`). A change edits the switch times; the changed plan
  is checked on the same forecast before it is saved, and the page warns if it goes over a
  limit or leaves a feeder off.
- **Compare**: every method's predicted peaks for one situation, where only the planner's
  were shown before.

Left: check that a saved decision is still there after the app restarts (docs/DEPLOY.md,
"Check it").

**Then start applying for jobs with the live link.**

## Step 6. FastAPI backend and AI agent

**Finished when:** the agent passes the 40 test questions (`uv run regridiq agent eval`):
the right tool in 36 or more, and no invented numbers.

The API routes are already written and tested (`tests/test_api.py`). Write
`agent/tools.py` (`run_tool`), `agent/graph.py`, `agent/grounding.py`,
`agent/evaluate.py` and `pipelines.evaluate_agent`. The decisions already made are in
docs/DESIGN.md, under "The agent".

To call Claude from your own machine, sign in once with `ant auth login`, or put
`ANTHROPIC_API_KEY` in `.env`.

**Tests:** `tests/test_agent.py` (tools and the invented-number check),
`tests/test_agent_graph.py` (the loop, with a stand-in for Claude) and
`tests/test_agent_eval.py` (scoring the 40 questions).

**Backup plan:** if the agent runs late, drop it. Steps 1 to 5 stand on their own.

**Outcome: built on 28 Dec 2026 and tested with a stand-in for Claude. On 2 Jan 2027 a free
local model (Llama 3.2 3B) got 15 of the 40 questions right, so this step is not finished;
the 40 questions have not been run against Claude yet (docs/EVALUATION.md, "The agent").**

- **Tools** (`agent/tools.py`): the four tools run through `services.py`, so the agent
  quotes what the app shows (a test checks `compare_plans` against the Compare page). Every
  result repeats the situation and the limits, and gives ready-made the numbers an answer
  is likely to need: clock times ("21:52 (9:52 pm)"), the surge as a percentage over
  normal, and each method's wait and peaks minus the planner's. The prompt tells the agent
  to quote numbers, never to work them out.
- **The loop** (`agent/graph.py`): call_model, run_tools, call_model, as designed. A bad
  tool call goes back to Claude as an error it can fix; after 8 rounds of tools the agent
  stops; a refusal or a cut-short answer is reported as one. Tokens are added up per
  question. With no API key and no `ant auth login`, it says so before any request.
- **Invented numbers** (`agent/grounding.py`): every number in an answer must round from a
  tool result, the question or the fixed limits. "12 minutes" from 11.6 passes, "131 °C"
  from 114.2 does not, and "10%" matches a margin of 0.1. Urdu digits are read as digits.
- **The test** (`agent/evaluate.py`): a question counts if the expected tool was called
  with the situation the question gives (all feeders may be sent as an empty list or as
  all ten). `results/agent_eval.md` keeps the score, what failed and every answer.
- **Ask page**: keeps the conversation, and warns when an answer has a number no tool
  gave.

Left: sign in to Claude, run `uv run regridiq agent eval` (every question calls Claude, so
a run costs a few dollars), and tune the prompt until 36 or more pass with no invented
numbers.

## Step 7. Tests, README, video and engineer review

**Finished when:** someone else can run it from the README.

- No pending marks left: `uv run pytest` shows no `xfail`.
- Replace "under construction" in the README with the results tables, the surge chart and
  the live link. Keep the limits section.
- Record a 2-minute video: the problem, the plan for a 45 °C evening, the comparison table.
- Ask an electrical engineering lecturer to review docs/ASSUMPTIONS.md. Record what they
  said and what changed because of it.
- Ask a friend to follow the README on a clean machine, and fix whatever stops them.
