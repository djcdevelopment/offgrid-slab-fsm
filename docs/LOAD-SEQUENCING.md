# Battery-Safe Load Sequencing (Without Heavy Solvers)

On a 12V RV house battery feeding multiple 16V boost converters and a 16-channel relay board, **watt-hours are only half the story**. Instantaneous current draw causes **voltage sag** across wiring and battery internal resistance:

`V_bus = V_battery - (I_total × R_wiring_and_cells)`

If Starlink (42W steady, ~65W cold boot), a water pump (18W steady, ~38W motor inrush), a drone battery charger (35W), and two 16V boost rails flip on during the same second, the 12V bus can dip below `11.7V` and trip `BROWNOUT_SHED` — or brown-out the Raspberry Pi and dirty-unmount the 512 GB SSD — even when the battery still has plenty of charge left.

---

## The Simple Built-In Sequencer (`python/offgrid_fsm/scheduler.py`)

You do **not** need a heavy mathematical optimization library on a Raspberry Pi or an 8 GB Windows 10 laptop to prevent voltage sag. `offgrid-slab-fsm` ships a transparent, `<160`-line pure-Python stdlib sequencer (`sequence_loads`) that runs in `<1 ms` using four plain rules:

1. **Pin Baseline Loads First:** `CRITICAL` and `ESSENTIAL` gear (Raspberry Pi + Dual-HAT SSD, Multi-SIM router, Cat5e Ether sensor boards, microphone, primary camera) always reserve their steady watts in every time slot first.
2. **Sort by Priority, Then Earliest Deadline (Priority + EDF):** Queued jobs (`Starlink Sync`, `Water Pump`, `Drone Battery Charge`, `16V Aux A/B`) are ordered by `(priority_class, deadline_slot, earliest_slot, -watts)`.
3. **Fit Inside the Live Solar + Safe-Draw Envelope:** Each time slot gets an explicit safe ceiling:
   - `envelope_w(slot) = battery_safe_draw_w + solar_forecast_w(slot)`
   - Plus per-rail ceilings (`rail-12v-house`, `rail-16v-boost-a`, `rail-16v-boost-b`) and **mutual-exclusion groups** (`heavy-16v-peak` keeps Ch 9 and Ch 10 from ever running simultaneously).
   - Anything that cannot fit safely is explicitly marked **`DEFERRED`** with a plain reason (`ENVELOPE_CAP`, `RAIL_CAP`, `MUTEX_CONFLICT`, or `DRONE_NO_AUTO_SCHEDULE`) instead of silently overloading the bus.
4. **Soft-Start Inrush Stagger (`+15s` steps):** Even when midday solar (`160–180W`) gives enough headroom to run two heavy loads in the same 30-minute window, the sequencer staggers their relay turn-on ticks (`0s`, `+15s`, `+30s`) so inductive/boost inrush spikes never stack on the same second.

---

## Quick Try (Pi or Windows 10 PowerShell)

```bash
PYTHONPATH=python python3 -m unittest tests/test_scheduler.py -v
```

```python
from offgrid_fsm.scheduler import build_default_rv_jobs, sequence_loads

jobs, solar_12h = build_default_rv_jobs()
plan = sequence_loads(jobs, solar_12h, baseline_watts=27.0, battery_safe_draw_w=55.0)
for p in plan.placements:
    print(f"Slot {p.start_slot:02d}-{p.end_slot:02d} (+{p.stagger_sec:02d}s stagger) | ch{p.channel:02d} {p.name} ({p.watts}W)")
for d in plan.deferred:
    print(f"DEFERRED | ch{d.channel:02d} {d.name} -> {d.reason}")
```

---

## Going Further (Optional Research)

For a 16-channel RV rig, greedy **Priority + EDF + Peak-Envelope + Inrush Stagger** handles 95% of real-world cases with zero dependencies and instant debugging at 3 AM.

If your rig ever grows to dozens of interdependent loads, variable-rate battery charging curves, or multi-day weather-coupled energy trading, good next algorithms to explore on your own include:
- **Constraint Programming (Google OR-Tools CP-SAT):** Exact integer scheduling with cumulative power envelopes, setup/cooldown windows, and multi-objective weights.
- **Mixed-Integer Linear Programming (MILP / HiGHS / PuLP):** Continuous battery state-of-charge modeling with charge/discharge efficiency curves.
- **Model Predictive Control (MPC):** Re-solving a short rolling horizon every 15 minutes as live solar and voltage readings deviate from the forecast.
