# The 2-minute video

What the video shows, and what is said, in order: the problem, the plan for a 45 °C evening,
and the comparison with simpler methods. It is also the video's transcript (2:01).

Recorded on 2 January 2027 from the app itself, with a computer voice and captions. The
evening's numbers are the app's own for that day (6 hours off, 45 °C, supply back at 8 pm, all
ten feeders); the 1,000 outages are [results/methods_test.md](../results/methods_test.md).

**The evening's numbers depend on the date.** The surge model uses the month and the weekday,
and the app takes both from today. For this same evening, 30 December 2026 gives an average
wait of 46.6 minutes, 2 January 2027 gives 42.9, and 1 January 2027, a Friday, gives none. So
the live app can show other numbers than the video. The 1,000 outages do not change: each has
its own date. Before recording again, read the numbers off the app on that day.

## 0:00 to 0:30: the problem

*On screen: Overview and The surge.*

> In Pakistan, load shedding switches whole 11 kV feeders off. When a feeder comes back
> after hours without power, every air conditioner, fridge and UPS starts at once, and the
> load jumps. I measured it in 41 Lahore homes: in summer, about one and a half times
> normal load, fading over about three hours. Switch every feeder on together and the grid
> station's shared transformer can overheat. Wait too long, and people sit in the dark.

## 0:30 to 1:13: the plan for a 45 °C evening

*On screen: Restoration plan, and What if? for the temperature.*

> ReGridIQ advises the control-room engineer which feeder to switch on first, and when.
> Here, all ten feeders were off for six hours on a 45 °C evening, and supply is back at 8
> pm. It predicts each feeder's surge, adds a safety margin, and works out the
> transformer's temperature minute by minute, with the IEC 60076-7 equations. Seven
> feeders can go on straight away. The last three wait for the transformer to cool: feeder
> 10 until 9:17 pm, feeder 8 until 12:44 am, feeder 9 until 2:18 am. Every step says why.
> The engineer approves, changes or rejects the plan. The software never switches
> anything.

## 1:13 to 1:48: the comparison

*On screen: Compare methods, for the same evening and then for the 1,000 outages.*

> For this evening, switching everything on at once is predicted to take the transformer's
> hot spot to 135 °C, well over the 120 °C limit. A fixed delay, or a lookup table, still
> reaches 138 °C. The planner stays at 120 °C, and its average wait, 43 minutes, is
> shorter than their 52. Over 1,000 simulated outages, the planner went over a limit in
> 1.0%, against 1.4% to 4.9% for the simpler methods. Customers waited under a minute on
> average; the timed methods took over half an hour.

## 1:48 to 2:01: the limits

*On screen: the links.*

> These results come from a simulation, not a real grid station, and every assumption is
> written up for an engineer to review. The code, the data sources and every number are on
> GitHub.
