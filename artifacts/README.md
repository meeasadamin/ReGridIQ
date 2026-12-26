# artifacts/

Small files the app needs, committed so a deployed app works without the raw data. Each one is
written by a `regridiq` command; don't edit them by hand.

| File | Written by | Step |
|---|---|---|
| `house_profiles.parquet` | `regridiq data prepare`: the typical day of each home | 1 |
| `surge_curve.csv` | `regridiq data surge`: the measured surge curve | 1 |
| `tuning.json` | `regridiq simulate tune`: the tuned fixed delay, lookup table and safety margin | 3 |
| `surge_model.txt` | `regridiq surge train`: the LightGBM surge model | 4 |
