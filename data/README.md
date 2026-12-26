# data/

Downloads and intermediate tables. Nothing here is committed except this file: rebuild it with
`uv run regridiq data download` and `uv run regridiq data prepare`.

```text
raw/<group>/   downloads exactly as they arrived: precon, weather, rewdp, outage_scripts
interim/       downloads read into tables (precon.parquet)
processed/     tables ready for analysis (outages, surge events)
regridiq.db    the local SQLite database of saved plans and decisions
```

Downloaded files are data we did not write: read them with code, never run anything that came
inside them. Sources and licences: [docs/DATA.md](../docs/DATA.md).
