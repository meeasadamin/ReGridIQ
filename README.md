# ReGridIQ

[![CI](https://github.com/meeasadamin/ReGridIQ/actions/workflows/ci.yml/badge.svg)](https://github.com/meeasadamin/ReGridIQ/actions/workflows/ci.yml)

**Which feeders to switch on first after load shedding, and how long to wait between them.**

ReGridIQ advises a grid-station control-room engineer in Pakistan. After an outage, it orders
the 11 kV feeders and spaces them out so the shared grid-station transformer stays within two
limits: a 120 °C winding hot-spot and 1.5 times its rated load.

ReGridIQ only advises. It never controls real equipment.

**Live app: [regridiq.streamlit.app](https://regridiq.streamlit.app)** ·
[video transcript](docs/VIDEO.md) · [design](docs/DESIGN.md) ·
[assumptions to review](docs/ASSUMPTIONS.md)

- **Measured on real data:** the surge after load shedding, from 1,585 outages in 41 Lahore homes.
- **Checked physics:** the transformer model matches the reference library within 0.1 °C.
- **Tested against simpler methods:** on 1,000 simulated outages the planner went over a limit in
  1.0%, against 1.4% to 4.9%. Customers waited 0.6 minutes on average, against 33 to 35 for the
  two methods on a timer.
- **An AI agent built to quote, not calculate:** every number in its answers is checked against
  what the tools returned. Its 40-question test is [not passed yet](#the-ai-agent-built-not-passed-yet).

Every number here comes from the code and data in this repository.

## First result: the surge after load shedding

![Load after load shedding, against normal load, in 41 Lahore homes](results/surge_chart.png)

In 41 Lahore homes, load climbs for about 5 minutes after supply returns, peaks, then fades
slowly: the fitted shape takes about 3 hours to get back to normal. After outages over 2 hours
from May to September it peaks at about 1.4 to 1.6 times normal load, and at about 1.9 from
October to April. That is smaller than the project plan assumed (1.4 to 2.2 times). How it
was measured: [docs/DATA.md](docs/DATA.md).

## Second result: the planner against three simpler methods

On 1,000 simulated outages, at a station whose transformer reaches its rating at the daily
peak, with real Lahore temperatures, and surge forecasts as far off as step 4 measured:

| Method | Went over a limit | Average customer wait |
|---|---|---|
| All at once | 4.9% | 0.0 min |
| One fixed delay (14 min, tuned) | 1.6% | 34.9 min |
| Lookup table by outage length and temperature (tuned) | 1.4% | 32.9 min |
| Planner with a 10% safety margin (tuned) | 1.0% | 0.6 min |

Only about 5% of outages need any wait. The simpler methods wait the same in all of them;
the planner waits only when its forecast says the next feeder would break a limit. Each
method was tuned on 1,000 other outages to the smallest wait (or margin) that kept "went
over a limit" at 2% or less.

The surge is too small to matter at a less loaded station: at 79% of its rating at the
peak, switching every feeder on at once broke no limit in 1,000 outages. ReGridIQ is for
the most loaded stations.

The planner is only as safe as its surge forecast. If the real surge is 40% bigger than
measured, it goes over a limit almost as often as switching all at once (13.4% of outages,
against 13.6%), and if the surge fades twice as slowly, no method's waits help. How the
methods were compared, and every case: [docs/EVALUATION.md](docs/EVALUATION.md).

## Third result: forecasting the surge

LightGBM forecasts the surge from the outage length, the time, the temperature and the load
before the outage. Trained on June to December 2018 and tested on 100 shared outages from
January to May 2019, its mean absolute error is 0.331 against 0.354 for the average surge
for that outage length: 6.5% better, which only just passes. It is not a sure win: in
10,000 resamples of the test outages, LightGBM is better in 87%.

The homes that lost supply together are 3 to 19 per outage, so most of the error is the
noise of single homes. A feeder of 800 homes would keep about 29% of the surge's excess,
not the 15% step 3 assumed, and most of that is the model under-predicting 2019. With that
error the planner still beats the lookup table (above). With the 85% the small groups show,
it stays under the 2% target but goes over a limit a little more often than the lookup
table (1.6% against 1.4%). Details: [docs/EVALUATION.md](docs/EVALUATION.md).

## The AI agent: built, not passed yet

The agent answers in English, Urdu or Roman Urdu with four tools that run this project's own
code. Its test is 40 questions: the right tool, with the right situation, in 36 or more, and no
invented numbers. So far it has run only on a small free model on a laptop (Llama 3.2 3B), which
got 15 of 40 and invented numbers in 3 answers. It has not been run on Claude, the model it is
built for. Every question and answer: [results/agent_eval.md](results/agent_eval.md).

## Why it matters

Load shedding in Pakistan switches whole 11 kV feeders off. In September 2026 about 3,500 of the
country's 14,000 feeders had load shedding because of theft and line losses
([Express Tribune](https://tribune.com.pk/story/2629759/power-companies-faulted-for-crippling-outages)).

When a feeder comes back after a long outage, its load jumps above normal for a while: air
conditioners and fridges start together and UPS batteries recharge. Switching every feeder on at
once can overheat the shared transformer. Waiting a fixed time between feeders is safer, but keeps
people in the dark for longer.

## How it works

1. **Read the situation:** outage length, time of day, temperature and the normal load of each feeder.
2. **Predict the surge** for each feeder, with a safety margin on top.
3. **Calculate the temperature** in the shared transformer, minute by minute, with the IEC 60076-7 equations.
4. **Plan the order:** switch on the next feeder as soon as both limits stay safe. Hospitals and water pumps can be pinned first.
5. **Explain the plan** in English or Urdu. An AI agent writes the words; the code supplies every number.
6. **Wait for the engineer** to approve, change or reject the plan, and save the decision.

The simulated station has one grid transformer feeding 10 feeders, each with 5 local transformers.
Feeder order protects the shared transformer. Each local transformer feels only its own homes, so
ReGridIQ flags the risky ones for a check instead.

## Limits

- Results come from simulation, not a real grid station.
- The station's loading is assumed: its transformer reaches its rating at the daily peak. At less
  loaded stations the measured surge breaks no limit, so there is nothing to plan.
- The surge forecast uses the month and weekday, and the app takes them from today's date. The
  same outage and temperature can give a different plan on another day.
- Voltage drop, protection relays and the first split-second current rush are not modelled.
- The homes are from Lahore and may not match other areas.
- The home readings are from 2018–19. Rooftop solar has spread since, which may change the surge.

Every assumed number, with where it lives, is listed for an engineer to review in
[docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md). How the parts fit together: [docs/DESIGN.md](docs/DESIGN.md).

## Build steps

| Step | Build | Finished when |
|---|---|---|
| 1 | Load the Lahore data, find the outages, measure the surge | One chart shows load before and after outages |
| 2 | Physics model, 10 feeders and 50 local transformers | Within 0.1 °C of the reference library |
| 3 | Planner, safety margin and the three simpler methods | Results table on 1,000 new outages is in `results/` |
| 4 | Surge prediction with LightGBM | Beats a simple average on later months |
| 5 | Streamlit app with station diagram, plan, "what if?" and approval | Public link works |
| 6 | FastAPI backend and AI agent | Passes 40 test questions |
| 7 | Tests, README, 2-minute video, engineer review | Someone else can run it from this README |

Details, checkpoints and the tests each step must pass: [docs/BUILD_ORDER.md](docs/BUILD_ORDER.md).

## Quick start

You need [uv](https://docs.astral.sh/uv/). It installs Python 3.12 for you if needed.

```bash
uv sync                          # create .venv and install everything
uv run regridiq info             # check the setup
uv run pytest                    # run the tests
uv run regridiq data download    # PRECON Lahore homes and weather into data/raw (about 175 MB)
uv run regridiq serve app        # the Streamlit app on http://localhost:8501
uv run regridiq serve api        # the API; docs on http://127.0.0.1:8000/docs
uv run pre-commit install        # optional: lint and format on every commit
```

Or run the app, the API and PostgreSQL together with `docker compose up --build`.

The AI agent (step 6) calls the Claude API. On your own machine, sign in once with the Anthropic
CLI (`ant auth login`) or put `ANTHROPIC_API_KEY` in a `.env` file (see `.env.example`). On a
server, set `ANTHROPIC_API_KEY` as a secret.

## How each claim is checked

| Part | Test | Simpler method to beat | Target |
|---|---|---|---|
| Surge prediction | Error on later months | Average surge for that outage length | Lower error |
| Safety margin | Tune on 1,000 outages, then test on 1,000 new ones | – | Over a limit in 2% or less |
| Physics | Compare with the reference library | – | Within 0.1 °C |
| Planner | Average customer wait and limit breaks | Lookup table | Shorter wait, no more breaks |
| Assumptions | Repeat with a bigger, smaller, longer and less predictable surge | – | Publish every result, good or bad |
| AI agent | 40 questions with known answers | – | Right tool in 36 or more; no invented numbers |

Data is split by time, never randomly: train on earlier months, test on later ones.
Details: [docs/EVALUATION.md](docs/EVALUATION.md).

## Project layout

```text
app/              Streamlit app (streamlit_app.py and one file per page in views/)
configs/          every engineering number: network.yaml, surge.yaml, simulation.yaml
src/regridiq/     all the logic; the app, API, command line and agent call the same code
  data/           download and read the Lahore data, find outages, measure the surge
  physics/        IEC 60076-7 transformer temperatures, and the check against the reference library
  network/        the simulated station: 10 feeders, 50 local transformers
  surge/          the surge shape and the LightGBM prediction
  planner/        the planner, the three simpler methods, step explanations
  simulation/     simulated outages, tuning and the comparison
  agent/          the LangGraph agent, its four tools and its test
  api/            FastAPI backend
  db/             saved plans and decisions
evals/            the agent's 40 test questions
docs/             design, build order, assumptions, data, evaluation
tests/            pytest
artifacts/        small files the app needs (surge curve, model, tuned settings)
results/          evaluation tables and charts
```

## Data and licences

PRECON (41 Lahore homes, CC0), REWD-P (59 homes in 6 cities, no licence named), Open-Meteo
weather (CC BY 4.0) and the transformer-thermal-model library (MPL-2.0, used only to check the
physics). Sources, sizes and known issues: [docs/DATA.md](docs/DATA.md).

## Licence

The code is MIT licensed (see [LICENSE](LICENSE)). The data keeps its own licences. The app's 3D
icons are Microsoft's Fluent Emoji, also MIT
([app/static/icons/LICENSE.txt](app/static/icons/LICENSE.txt)).
