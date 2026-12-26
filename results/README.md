# results/

Evaluation tables and charts, committed and linked from the README. Every number here is
written by code in this repository. How each is measured: [docs/EVALUATION.md](../docs/EVALUATION.md).

| File | Written by | Step |
|---|---|---|
| `surge_chart.png` | `regridiq data surge`: load before and after outages | 1 |
| `methods_test.csv`, `methods_test.md` | `regridiq simulate compare`: the four methods on 1,000 new outages | 3 |
| `sensitivity.csv` | `regridiq simulate sensitivity`: the five "when the assumptions change" cases | 3 |
| `surge_prediction.csv` | `regridiq surge train`: LightGBM against the simple average on later months | 4 |
| `agent_eval.md` | `regridiq agent eval`: the 40 agent questions | 6 |
