# Assumptions to review

ReGridIQ is a simulation of one 132/11 kV grid station. It advises which 11 kV feeders to
switch on first after load shedding, and how long to wait between them, so the shared
transformer stays under a 120 °C winding hot spot and 1.5 times its rated load. It never
controls equipment.

These are the modelling choices behind it. Each number lives in one file, so a change here
changes every result. I would value your view on any that look wrong for a station in
Lahore.

| # | Assumption | Value | Where | Basis |
|---|---|---|---|---|
| 1 | Grid transformer | 40 MVA, 132/11 kV, ONAN (fans off) | `configs/network.yaml` | A common size; assumed |
| 2 | Load losses / no-load losses | 8 (grid), 6 (local) | `configs/network.yaml` | Assumed |
| 3 | Thermal constants | IEC 60076-7 values for ONAN power and distribution transformers | `configs/network.yaml` | Defaults of the transformer-thermal-model library |
| 4 | Extra air temperature at the transformer | 0 K for both | `configs/network.yaml` | The library adds 10 K for indoor distribution transformers; Lahore's stand outdoors |
| 5 | Limits | 120 °C hot spot, 1.5 × rated load, on the shared transformer only | `configs/network.yaml` | The project plan |
| 6 | Normal evening peak of the grid transformer | 65% of rating; busier stations 75 to 88% | `configs/network.yaml` | 65% assumed; 75 to 88% from the plan |
| 7 | Feeders | 10, each with 800 to 2,500 customers | `configs/network.yaml` | Assumed |
| 8 | Local transformers | 5 per feeder, 200 kVA, normal peak 60 to 95% of rating | `configs/network.yaml` | A simplification: real feeders have many more |
| 9 | Power factor | 0.9 | `configs/network.yaml` | Assumed |
| 10 | Surge size | 1.4 to 2.2 × normal load after a long outage; full size after 2 hours off | `configs/surge.yaml` | The plan's assumption, until step 1 measures it on Lahore homes |
| 11 | Surge shape | Holds 20 minutes, then fades to normal in a straight line over 40 | `configs/surge.yaml` | Assumed, until measured |
| 12 | Heat | Each °C above 30 °C adds 0.01 to the surge multiple | `configs/surge.yaml` | Assumed, until measured |
| 13 | Forecast error | The predicted surge excess is off by about 15% | `configs/simulation.yaml` | Assumed, until step 4 measures it |
| 14 | A feeder's homes | Random mixes of the 42 PRECON homes (2018 to 2019), scaled up | `network/station.py` | The plan |
| 15 | Air temperature | Hourly Lahore temperature at 2 m (Open-Meteo reanalysis) | `data/weather.py` | Public historical weather |

Item 3 in full, grid / local transformer: oil time constant 210 / 180 min, winding time
constant 10 / 4 min, top-oil rise 60 / 60 K, winding gradient 17 / 23 K, hot-spot factor
1.3 / 1.2, oil exponent x 0.8 / 0.8, winding exponent y 1.3 / 1.6, k11 0.5 / 1.0,
k21 2 / 1, k22 2 / 2.

## Not modelled

- Voltage drop along the feeders.
- Protection relays, and whether they would trip on the surge.
- The first split-second current rush (transformer inrush, motors starting).
- Unbalance between phases, tap changers and reactive power.
- Rooftop solar, which has spread since 2018 and may change the surge.

## Questions for the reviewer

1. Are 120 °C and 1.5 times rated load the right limits for a peak that lasts under an hour
   after an outage, or would a utility accept a short emergency limit?
2. Is 40 MVA ONAN typical for a LESCO 132/11 kV grid station? Do the fans run in summer?
3. Of the effects not modelled, which would most change the switching order or the waits?
4. Should a pole-mounted local transformer in the sun get extra air temperature (item 4)?
5. Do the assumed surge size and shape (items 10 to 12) match what operators see?
