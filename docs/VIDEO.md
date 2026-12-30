# The 2-minute video

What the video shows, and what is said, in order: the problem, the plan for a 45 °C evening,
and the comparison with simpler methods. It is also the video's transcript. About 290
spoken words: two minutes at an easy pace.

Every number below comes from the app for the same situation (6 hours off, 45 °C, supply
back at 8 pm, all ten feeders), or from [results/methods_test.md](../results/methods_test.md).
If the code changes, check them again before recording.

## Before recording

- Run `uv run regridiq serve app` and open http://localhost:8501 (or the live link).
- Close the Streamlit pop-up in the top right, and zoom the browser to 110%.
- On the Restoration plan page, set: outage 6 hours, 45 °C, supply returns at 20, all ten
  feeders, nothing pinned first.
- Record the screen with Clipchamp or the Xbox Game Bar (Win + Alt + R), both in Windows 11.
  Upload it to YouTube as unlisted and put the link in the README.

## 0:00 to 0:25 — The problem

*On screen: the Home page, then The surge.*

> In Pakistan, load shedding switches whole 11 kV feeders off. When a feeder comes back after
> hours without power, every air conditioner, fridge and UPS starts at once, and the load
> jumps. I measured it in 41 Lahore homes: about one and a half times normal load, fading
> over about three hours. Switch every feeder on together and the grid station's shared
> transformer overheats. Wait too long, and people sit in the dark.

## 0:25 to 1:15 — The plan for a 45 °C evening

*On screen: Restoration plan, with the settings above. Scroll slowly through the steps.*

> ReGridIQ advises the control-room engineer which feeder to switch on first, and when.
> Here all ten feeders were off for six hours on a 45-degree evening, and supply is back at
> 8 pm. For each feeder it predicts the surge, adds a safety margin, and works out the
> transformer's temperature minute by minute with the IEC 60076-7 equations. Seven feeders
> can go on straight away. The last three wait for the transformer to cool: feeder 10 at
> 9:52, feeder 8 at five to one, feeder 9 at 2:26 in the morning. Every step says why. The
> engineer approves, changes or rejects the plan; the software never switches anything.

## 1:15 to 1:45 — The comparison

*On screen: Compare methods for the same evening, then the results table in the README.*

> For this evening, switching everything at once takes the transformer's hot spot to 139
> degrees, well over the 120-degree limit. A fixed delay, or a lookup table, still reaches
> 141. The planner stays at 120, and its average wait, 46 minutes, is shorter than their 52.
> Over 1,000 simulated outages the planner went over a limit in 1% of them, against 1.4 to
> 4.9% for the simpler methods, and customers waited under a minute on average, not half an
> hour.

## 1:45 to 2:00 — The limits

*On screen: the Limits section of the README.*

> These results come from a simulation, not a real grid station, and every assumption is
> written up for an engineer to review. The code, the data and every number are on GitHub.
