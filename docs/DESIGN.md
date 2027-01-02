# Design

## What ReGridIQ is

An adviser for one control-room decision: after load shedding, which 11 kV feeders to switch
on first and how long to wait between them, so the shared grid-station transformer stays
under a 120 °C winding hot spot and 1.5 times its rated load. The engineer approves, changes
or rejects every plan. ReGridIQ never controls equipment, and all its results come from
simulation.

## The flow

| | What happens | Code |
|---|---|---|
| 1 | Read the situation: outage length, time, temperature, which feeders were shed | `domain.Situation`, `services.make_situation` |
| 2 | Predict each feeder's surge, then add the safety margin | `surge/shape.py`, later `surge/predict.py` |
| 3 | Simulate the shared transformer's temperature minute by minute (IEC 60076-7) | `physics/thermal.py` |
| 4 | Plan: switch the next feeder on as soon as both limits stay safe | `planner/greedy.py` |
| 5 | Explain each step from its own numbers, in English or Urdu | `planner/explain.py`, `agent/` |
| 6 | The engineer decides, and the decision is saved | `db/`, `api/`, `app/views/plan.py` |

## How the code is arranged

- **`services.py` is the one door.** The app, the API, the command line and the agent's
  tools all call the same functions, so one situation always gets the same numbers.
- **`pipelines.py` holds the experiments**: the heavy, once-per-step work that writes
  `data/`, `artifacts/` and `results/` (tuning on 1,000 outages, training the model).
- **`domain.py` holds the shared vocabulary**: small objects that cannot be changed once
  made, with units in their names (`_c`, `_min`, `_kva`, `_pu`).
- **Every engineering number is in `configs/*.yaml`**, checked when it is loaded: a missing
  or misspelt setting is an error, not a silent default. Machine settings (database, model)
  come from `REGRIDIQ_*` environment variables or `.env`.
- **Unbuilt code raises `NotBuiltYet(step, what)`.** The command line, app and API turn it
  into "coming in step N"; the tests use it to tell "not built yet" from "broken".
  docs/BUILD_ORDER.md explains the steps.

```text
raw downloads --> interim tables --> processed tables --> artifacts/ --> the app and API
 (data/raw)        (data/interim)     (data/processed)    (committed)
                                                       \-> results/  (committed, in the README)
```

The deployed app has no raw data: it runs on the small files in `artifacts/`.

## The model

**The station.** One 40 MVA grid transformer feeding 10 feeders, each with 5 local
transformers (`network/station.py`). Each feeder is a random mix of PRECON homes scaled up
to its number of customers. The order of switching protects the shared transformer. It
cannot protect a local transformer, which feels only its own homes, so the plan flags the
local transformers at risk for the engineer to check.

**Temperatures.** The IEC 60076-7 equations in their exponential form, the same as the
reference library (transformer-thermal-model 0.7.0). Our own NumPy version accepts batches,
so the planner can test many switching times in one call. It must match the library within
0.1 °C (`physics/reference.py` wraps the library for that check).

**The surge.** A feeder switched back on draws a peak multiple of its normal load, holds it,
then fades back to normal in a straight line. The peak grows with the outage length and
with the heat. The safety margin enlarges the part above normal: a 50% margin turns a
predicted 1.8 into 1 + 0.8 × 1.5 = 2.2.

**The methods.** All four use the same order (pinned feeders first, then the most customers
first) and differ only in timing; see docs/EVALUATION.md. The planner looks ahead
`horizon_min` (4 hours) at each decision minute. If no time within `max_wait_min` (12 hours)
is safe, it stops and reports "no safe plan", because at 45 °C even normal load can push the
hot spot past 120 °C. After a wait longer than 4 hours it also checks the minutes in between,
which the previous switch's look-ahead did not reach. A plan that leaves a feeder off gives
no average wait, and names the feeders instead: their customers are still waiting.

## The app

Streamlit, with one file per page in `app/views/` and the page list in
`app/streamlit_app.py`. Pages call `services` directly, so the app needs no API server.
`regridiq.ui.until_built` shows "coming in step N" where a page needs an unbuilt step.

## The API and the database

FastAPI (`api/main.py`), with the same functions behind it. Saving a plan or a decision
needs the header `X-ReGridIQ-Key` matching `REGRIDIQ_WRITE_KEY`. With no key set, saving is
refused (403), so a public server is never left open by mistake;
`REGRIDIQ_ALLOW_OPEN_WRITES=true` turns keyless saving on, for your own machine only. Unbuilt
parts answer 501 with their step.

SQLAlchemy 2 with two tables: `plans` (each plan exactly as the engineer saw it) and
`decisions` (approve, change with the changed plan, or reject). A SQLite file locally,
PostgreSQL when deployed. The tables are created on start; add migrations (Alembic) once the
schema stops changing.

## The agent

A small LangGraph loop (`agent/graph.py`) around the official `anthropic` SDK:

```text
START -> call_model --(stop_reason is "tool_use")--> run_tools --> call_model
                    \--(anything else)--> END
```

Decided already:

- **Model and effort** come from settings: `claude-opus-5-5` at effort `medium` by default,
  sent as `output_config={"effort": ...}`. This model always thinks; there is nothing to
  switch on or off.
- **The conversation is only appended to**, never edited: each `response.content` goes back
  exactly as it came, so the model's thinking stays valid from turn to turn.
- **`tool_choice` stays `auto`.** This model rejects a forced tool; the system prompt and the
  strict tool schemas (every property required, no others allowed) do the steering.
- **Refusals:** check `stop_reason` for `"refusal"` before reading a reply, and turn on the
  server-side fallback (`betas=["server-side-fallback-2026-07-01"]`, `fallbacks="default"`).
- **Tool errors** go back as a `tool_result` with `is_error` set, so the model can correct
  itself. All results of one turn go back in one user message.
- **Numbers come only from tools.** `agent/grounding.py` checks every number in an answer
  against the tool results, the question and the fixed facts; the 40-question test counts
  any number found nowhere as invented.

The four tools (`agent/tools.py`): `predict_surge`, `make_plan`, `compare_plans` and
`explain_step`. Each runs through `services.py`, so the agent quotes the numbers the app
shows.

Added while building it:

- **Numbers sent as text are read as numbers** before a tool runs (`read_arguments`): a small
  local model sends `"6"` where Claude's strict calls send `6`. Text that is not plainly a
  number is still refused.
- **Tools hand over the numbers an answer needs.** An honest answer often wants a number
  no tool returned: "the planner's wait is 5.9 min shorter", "31% more than normal",
  "switch at 9:52 pm". Rather than let the model do arithmetic, the tools return these
  ready-made: clock times both ways, the surge as a percentage, and each method's wait and
  peaks minus the planner's (worked out from the rounded numbers, so they agree with what
  is quoted). Every result also repeats the situation and the limits.
- **A rounded number is not invented.** "12 minutes" may come from 11.6: an answer number
  with d decimals matches a source within half a unit of its last decimal. A number written
  with % also matches a fraction (10% for 0.1).
- **The Ask page shows the check.** When an answer has a number no tool gave, the page
  warns the engineer to check it on the Plan page before acting on it.
- **No sign-in is caught early.** Without an API key or `ant auth login`, the SDK makes a
  client anyway and fails on the first request with a TypeError; `default_client` checks
  first and raises the SDK's own error, which the app and the command line explain.

## Tests

`uv run pytest` runs everything. Tests of finished parts must pass; tests of unbuilt steps
are marked `pending` and must fail with `NotBuiltYet` and nothing else
(`tests/conftest.py`). Tests that need the real PRECON data are marked `needs_data` and
skipped until it is prepared. CI (GitHub Actions) runs ruff, mypy, pytest and a Docker build.

## Deployment

- **App:** Streamlit Community Cloud, or the Docker image with
  `streamlit run app/streamlit_app.py`.
- **API:** the Docker image (its default command), on any container host.
- **Database:** PostgreSQL, for example a free Neon database, in `REGRIDIQ_DATABASE_URL`.
- **Step by step:** docs/DEPLOY.md.
- **Locally, all together:** `docker compose up --build`.
