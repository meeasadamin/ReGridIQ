# Data

## Where things go

```text
data/raw/<group>/  downloads exactly as they arrived (not committed)
data/interim/      downloads read into tables, such as precon.parquet (not committed)
data/processed/    tables ready for analysis: outages, surge events (not committed)
artifacts/         small derived files the app needs (committed)
results/           evaluation tables and charts (committed)
```

`data/` can always be rebuilt with `uv run regridiq data download` and
`uv run regridiq data prepare`.

## Sources

| Group | What | Licence | Size |
|---|---|---|---|
| `precon` | PRECON: one year of minute-by-minute electricity use from 42 Lahore homes, in 4 RAR archives, plus `metadata.csv` (house size, people, air conditioners, UPS units) | CC0 1.0 | about 175 MB |
| `weather` | Hourly air temperature for Lahore, 2018 to 2019, from the Open-Meteo historical weather API | CC BY 4.0: credit Open-Meteo | small |
| `rewdp` | REWD-P: 59 homes in 6 cities (Lahore, Multan, Peshawar, Karachi, Islamabad, Skardu), with city weather | None named: ask LUMS before publishing results from it | unknown |
| `outage_scripts` | The analysis files published with a PRECON load-flexibility study (Mendeley Data 38cvx3fzg7) | LGPL: read them for ideas, don't copy them into this MIT repository | 230.5 MB |

The exact links, sizes and checksums are in `src/regridiq/data/sources.py`.
The reference thermal library, transformer-thermal-model 0.7.0 (MPL-2.0), is a development
dependency used only to check our temperature model.

```bash
uv run regridiq data download --list               # what would be downloaded
uv run regridiq data download                      # PRECON and the weather
uv run regridiq data download --group rewdp        # add REWD-P
uv run regridiq data download --group outage_scripts
```

The RAR archives need a program to unpack them. Windows 10 and later have one built in (its
`tar.exe`); elsewhere install bsdtar (libarchive), unrar or 7-Zip.

## Downloads are untrusted

Downloaded files are data we did not write. The download code streams each file to a
`.part` file and keeps it only when it is complete and its size and checksum match (where
`sources.py` knows them). When unpacking, it refuses entries that would land outside their
folder, and links. Read the files with code; never run anything that came inside them.

## To check on day 1 of step 1

Nobody has opened the PRECON files yet. Before writing the readers, check:

- the column names (`precon.py` guesses `Date_Time` and `Usage_kW`), the units and the time zone;
- whether the archives hold houses 1 to 42: the last two archive names overlap at house 31;
- how an outage looks in the readings: missing rows (the plan's reading) or zeros;
- the metadata header, which has a typo with a space in it: `No_of _Water_Pumps`.

Write what you find here, with the outage rules you settle on.

## Credit

Cite the PRECON and REWD-P papers listed on their dataset pages, and credit Open-Meteo for
the weather. The home readings are from 2018 and 2019; rooftop solar has spread since.
