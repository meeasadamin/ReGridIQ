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
| `precon` | PRECON: one year of minute-by-minute electricity use from 41 Lahore homes (house 35 is missing), in 4 RAR archives, plus `metadata.csv` (house size, people, air conditioners, UPS units) | CC0 1.0 | about 175 MB |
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

## What the PRECON files really hold (checked 26 Dec 2026)

**Homes.** 41 homes have readings: houses 1 to 34 and 36 to 42. House 35 is listed in
`metadata.csv` but is in no archive. `House31.csv` is in both the 21-31 and the 31-42
archives, and the two copies are byte for byte the same.

**Columns.** `Date_Time` (`2018-07-15 00:00:00`, no time zone) and `Usage_kW`, the whole
home's use in kW. Each home also has its own set of room and appliance columns (House 1:
`AC_DR_kW`, `UPS_kW`, `LR_kW`, `Kitchen_kW`, `AC_DNR_kW`, `AC_BR_kW`); we only need `Usage_kW`.

**Time zone.** Not stated. Averaged over all homes, use is lowest at 10 to 11 in the morning
and highest around midnight, which fits Pakistan time (UTC+5, no daylight saving) in homes
with air conditioners. Read as UTC, the lowest use would fall at 3 to 4 in the afternoon,
the hottest hours, which is unlikely. We read the times as Pakistan time.

**Dates.** Most homes run from 1 June 2018 to 31 May 2019. House 1 starts on 15 July 2018,
House 6 on 14 November 2018, House 30 runs from 1 January 2018 to 29 May 2019, and House 38
ends on 8 February 2019.

**No gaps.** No home has a missing minute, a repeated time, an empty value or a negative
reading. The gaps were filled in before the data was published.

**How an outage looks.** Not as missing rows or zeros, as the plan assumed, but as a *flat
stretch*: the last reading repeated, to the last digit, minute after minute until supply
returns. There are no straight-line (interpolated) stretches.

- 3,510 flat stretches of 30 minutes or more, in all 41 homes. Half last under 59 minutes
  and three in four under 64: the one-hour blocks of load shedding.
- Most start between 8 in the morning and 6 in the evening, and at about a quarter past the
  hour (minutes 13 to 17).
- In 280 cases, three or more homes go flat within the same 15 minutes. Meter faults would
  not line up like that; grid outages do.

**Zeros are not outages.** 392 runs of exactly 0 kW lasting 30 minutes to 12 hours, in 13
homes (259 of them in House 2). They are not shared between homes and do not start near the
hour: a meter or a circuit switched off, not load shedding.

**Metadata.** 42 rows, `House 1` to `House 42`, in a first column called `Website Name`. The
header typo `No_of _Water_Pumps` (with a space) is there.

**Weather.** Hourly, 1 January 2018 to 31 December 2019 (17,520 hours), in local time
(`Asia/Karachi`, UTC+5): a header line about the place, a blank line, then
`time,temperature_2m (°C)`.

## Step 1: what counts, and what we measured (26 Dec 2026)

`uv run regridiq data prepare` and `uv run regridiq data surge` reproduce every number in
this section except those marked *one-off check*: quick scripts run once to make a
decision, not part of the code.

### Decisions

**Which flat stretches count as outages** (`OutageRules` in `data/outages.py`). A flat
stretch of 30 minutes to 12 hours that 3 or more homes start within the same 15 minutes.
That gives 1,585 home outages. Load shedding switches many homes off together; a meter fault
does not. Some lone flat stretches are real outages too, but we would rather have fewer
outages we can trust.

**Which readings are copies** (`data/precon.py`). When a non-zero reading repeats unchanged
for 5 minutes or more, the repeats are blanked and the first reading stays: the repeats are
the last value copied forward while the supply was off. Zeros stay, because a switched-off
meter really reads 0 (see "Zeros are not outages" above). The first reading after
supply returns covers only part of a minute: it is under 0.05 kW in 1,385 of the 1,585
outages. That is why every surge curve starts near 0 at minute 0.

**Normal load** (`data/surge.py`). For each outage, the home's average load at the same
minutes on the 7 days before and the 7 days after. Minutes in an outage, or in the 2 hours
after one, are left out: they are not normal load. We use the average, not the median. A
feeder draws the sum of its homes' loads, and the sum of averages is the average of the sum.
A home's median sits below its average (long quiet spells, short bursts), so a median would
show a surge where there is none.

**The surge ratio.** For each minute after supply returns: the total load of all the
outages in a group, divided by their total normal load. A ratio of totals, not the average
of each home's ratio, so that one quiet home with a tiny normal load cannot swamp the rest.

**The check.** The same measurement at the same time of day 3 days away, where the home had
no outage nearby, should read 1. It reads 0.97. With the median as normal load it read 1.09,
and that is why we switched to the average. Leaving out 4 or 6 hours after an outage instead
of 2 barely changes it (0.976 and 0.982), so 2 hours stays.

### Results

![Load after load shedding, against normal load](../results/surge_chart.png)

| Outage length (whole year) | Outages | Highest minute: load ÷ normal |
|---|---|---|
| 30 to 75 min | 1,314 | 1.57 |
| 75 to 120 min | 65 | 1.45 |
| 2 to 4 h | 51 | 1.75 |
| 4 to 12 h | 155 | 1.77 |

- Load climbs for about 5 minutes after supply returns (probably in part because air
  conditioners wait about 3 minutes before restarting), peaks around minutes 8 to 13, then
  fades slowly.
- In the hour before an outage, load is already 1.1 to 1.3 times normal: load shedding
  probably comes on days of high demand. The ratio is against a typical day, so it includes
  that extra demand. That is what the simulator needs, because it builds normal load from
  typical days too.
- The season matters more than the length. Over May to September the surge is smaller: on a
  hot afternoon normal load already includes the air conditioners.

| Highest minute | Outages up to 2 h | Outages over 2 h |
|---|---|---|
| May to September | 1.48 (768 outages) | 1.63 (48 outages, in 24 homes) |
| October to April | 1.88 (611 outages) | 1.87 (158 outages) |

**How sure** (*one-off check*, resampling whole homes): May to September over 2 h, 1.63, with
90% of resamples between 1.43 and 1.89; May to September at any length, 1.48 (1.41 to
1.58); the whole year over 2 h, 1.74 (1.61 to 1.92). The 48 summer long outages are the
weakest number here.

**Heat** (*one-off check*, minutes 5 to 29, all months, by the air temperature when supply
returned): up to 25 °C 1.57; 25 to 30 °C 1.59; 30 to 35 °C 1.39; 35 to 40 °C 1.36; 40 °C
and over 1.43 (25 outages). Hotter is not bigger, because the surge is a multiple of a
normal load that already includes the air conditioners. Step 4's model looks at
temperature properly.

**The plan's shape, fitted** (`fit_shape`): the peak held for some minutes, then a straight
line down to normal, fitted by least squares to the May to September curves from minute 3
(minutes 0 to 2 are mostly partial readings). The simulator models a summer day, so it uses
these:

| May to September | Outages | Peak | Holds | Fades over |
|---|---|---|---|---|
| Up to 2 h | 768 | 1.38 | 15 min | 130 min |
| Over 2 h | 48 | 1.44 | 12 min | 170 min |

The fitted peak sits under the highest minute (1.63): a straight fade cannot follow both the
short spike and the long tail. Starting the fit at minute 6, after the climb, gives 1.49 with
no hold and the same 160 to 170 minute fade (*one-off check*).

**How `configs/surge.yaml` was set** (`source: measured`):

- `peak_after_long_outage: [1.22, 1.66]`. The middle, 1.44, is the fitted peak after
  outages over 2 h. The width is still the plan's: half the part above normal, either way.
  41 homes cannot show how whole feeders differ.
- `full_surge_after_h: 1.0`. Outages of up to 2 h (mostly one hour) already reach 1.38,
  close to the 1.44 of longer ones.
- `hold_min: 12` and `fade_min: 170`: the fitted shape after outages over 2 h.
- `heat_gain_per_c: 0`: no heat effect (see Heat above).

**The checkpoint: a normal or a busy station? Busy** (`loading.mode: busy` in
`configs/network.yaml`). The fitted peak after long outages, 1.44, is under the 1.5 of the
rule in docs/BUILD_ORDER.md. The curve's single highest minute, 1.63, is over it, so we
checked the question behind the rule directly, with the reference thermal model
(*one-off check*). Take a station at 65% of its rating that has sat at its daily peak, an
hour's outage on a 47 °C day, then all 10 feeders back at once at the top of the measured
range, 1.66. The transformer reaches 116 °C and 1.08 times its rating, under both limits.
At a 65% station no switching plan could break a limit, so there would be nothing to plan.
At the plan's busy stations (75 to 88%), the same worst case reaches 130 to 150 °C.

*Later, in step 3:* that worst case was too pessimistic to pick the station on. Over 1,000
simulated outages with Lahore's real temperatures, the busy station (79% at its peak) never
went over a limit, even with every feeder switched on at once: its busiest hour is midnight,
when Lahore averages 28 °C, and a long outage cools the transformer first. So step 3 models
a station at 100% of its rating (docs/BUILD_ORDER.md, step 3).

41 homes were enough to decide; we did not need REWD-P or the published outage scripts.

## Step 4: the outages the surge model learns from (27 Dec 2026)

`regridiq surge train` reads step 1's outages and saves one row per shared outage to
`data/processed/surge_outages.parquet` (`data.surge.shared_outage_events`).

### Decisions

- **One row per shared outage, not per home.** The outage rule keeps only gaps that 3 or
  more homes start within 15 minutes, so each load shedding already comes as a group. Home
  outages that start within 15 minutes of the one before are one shared outage: 296 of them,
  3 to 19 homes each. Their surge is a ratio of sums over the group, like a small feeder.
  One home alone is too noisy: the mean error over single homes was about twice as large
  (*one-off check*).
- **The first hour, not the first 12 minutes.** The target is load over normal load from
  minute 3 to 59. Over the first 12 minutes the peaks of a group ran from 0.04 to 5.8 times
  normal, and LightGBM did worse than the simple average (0.57 against 0.50, *one-off
  check*). An hour averages out much of that.
- **Read as a peak through step 1's shape.** The planner needs the peak. The shape (a
  12-minute hold, then a straight fade over 170) holds 88% of the peak's excess on average
  over minutes 3 to 59, so peak = 1 + (first hour - 1) / 0.88. Errors on the peak are the
  errors on the first hour over 0.88, so the comparison is the same either way.
- **Features.** Outage length, and the hour, month, weekday and air temperature when supply
  came back. The last is the load in the hour before the outage, over normal load. The app
  doesn't know that load, so it takes it as normal (1.0).
- **Split by time.** Train on June to December 2018 (196 shared outages), test on January
  to May 2019 (100). A cut at March would leave 32.
- **LightGBM's settings were picked by hand** (`surge/predict.py`), not searched. In full
  view: a first look on the same test months also tried squared error, which did worse
  (0.320 against 0.293 then), so we kept the mean absolute error the test scores.

### Results

See docs/EVALUATION.md. LightGBM's error is 0.331 against the bucket average's 0.354: 6.5%
better, though it is better in only 87% of resamples of the test outages. It uses the load
before the outage, the outage length and the temperature most.

## Credit

Cite the PRECON and REWD-P papers listed on their dataset pages, and credit Open-Meteo for
the weather. The home readings are from 2018 and 2019; rooftop solar has spread since.
