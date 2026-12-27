| Model (100 shared outages from 2019-01-01) | Mean absolute error of the peak |
|---|---|
| bucket average | 0.354 |
| LightGBM | 0.331 |

Trained on 196 shared outages before 2019-01-01. Forecast error as a share of the surge's excess: 85% on the test outages (3 to 19 homes each), 29% left on a feeder of 800 homes.

How sure: LightGBM's error is 0.023 lower. Resampling the test outages 10,000 times, it is lower in 87% of them, and 90% of the leads fall between -0.010 and 0.055.

Bias, the mean forecast minus the measured peak: bucket average -0.038, LightGBM -0.137.
