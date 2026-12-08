# Frontier AI Prompt Pack (Claude, Gemini, ChatGPT, Copilot)

> **Hard Safety Boundary:** AI models work **at design, wiring-audit, and log-tuning time only**. They help you build manifests, spot 40-pin ribbon or relay hazards, review your 512GB SSD logs, and draft `SlabMath` sweep specs. **Never put an LLM in a 24/7 loop flipping 12V or 16V relays.** Every JSON file produced below is verified locally by the deterministic Python firewall before it ever touches hardware.

No API keys, no plugins, and no cloud accounts tied to your camper are needed. Copy any prompt below into your preferred frontier model, paste your real camper details at the bottom, and validate the output on your Pi or laptop with:

```bash
PYTHONPATH=python python3 -m offgrid_fsm validate my-rig.json
```

---

## Prompt 1 · Rig Interviewer → `offgrid-slab-fsm.rig.v1` Manifest JSON

Use this when adapting the reference RV build (`examples/rv-180w-pi-dualhat.json`) to your exact panels, batteries, 16V boost rails, Cat 5e boards, 7-inch touchscreen, and 16 relay channels.

```text
Act as an off-grid electrical & embedded systems collaborator helping me describe my camper rig in plain English. Do NOT talk down to me and do NOT add unnecessary software complexity.

Goal: Interview me in 3 short rounds (max 5 concise questions per round), then output ONE valid JSON manifest using schemaVersion "offgrid-slab-fsm.rig.v1".

Hardware facts you must cover during the interview:
1. Power: solarMaxWatts (e.g., 180), 12V battery bank (batteryVoltageNominal, batteryCapacityWh), voltageThresholds (surplus, balanced, conserve, brownoutShed, hardCutoff, hysteresisV), and power rails (e.g., rail-12v-house, rail-16v-boost-a, rail-16v-boost-b with maxWatts and boost efficiency).
2. Compute & 7" Display: Raspberry Pi + Dual PCIe HAT (512GB NVMe SSD + optional AI/NPU slot), 40-pin ribbon breakout, and compute.display for the built-in 7-inch 800x480 Raspberry Pi touchscreen (cabin weather & status wall display).
   - Treat the 7" touchscreen strictly as a READ-ONLY projection of the 128-byte seqlock state slab (it never mutates relays directly; tap actions send requests to the Python firewall and render accepted / refused / uncertain).
   - Set backlightWatts (~3.5W), sleepWatts (~0.5W, saving ~3W), dimInPowerStates (["CONSERVE", "BROWNOUT_SHED", "HARD_CUTOFF"]), and weatherSourceSensor ("ether_roof").
3. Relays (Channels 1..16): Each entry in "channels" needs: channel (1..16), gpioPin, name, priority, watts, rail, defaultOn, plus optional mutexGroup ("heavy-16v-peak") or requiresPhysicalKey (true on Ch 16).
   Allowed priority values:
   - CRITICAL (never remote-off: CRITICAL_NO_REMOTE_OFF — Ch 1 Pi+Dual-HAT SSD, Ch 2 Multi-SIM router)
   - ESSENTIAL (kept on in CONSERVE — Ch 3 Cat 5e sensor boards, Ch 4 Mic+Amp, Ch 6 North Cam, Ch 11 Vent Fan)
   - SHEDDABLE (first to shed — Ch 5 Starlink 42W lever, Ch 7 South Cam, Ch 8 Floodlight, Ch 12 Water Pump, Ch 13-14 spare ribbon)
   - HEAVY_AUX (strict power & mutex — Ch 9-10 16V Aux Rails A/B in mutexGroup "heavy-16v-peak", Ch 15 Drone Charger)
   - INTERLOCKED (hardware key gated — Ch 16 Drone Pad Launch Interlock with requiresPhysicalKey: true)
4. Comms, Sensors & Drone Safety: Starlink vs. Multi-SIM cellular router (sim-a-primary / sim-b-backup), sensor TTLs (battery_shunt_adc, solar_mppt, ether_roof feeding BOTH the 7" weather display and Drone wind/rain interlock, drone_hw_key), and droneSafety (auto_arm_allowed: false, maxWindKt, allowRain: false, minPowerState: "BALANCED", requiredActor: "human_local").

Firewall refusal codes your rules must respect (never bypass them):
LOW_VOLTAGE_LOCK, STALE_SENSOR_UNKNOWN, MUTUAL_EXCLUSION, DRONE_NO_AUTO_ARM, CRITICAL_NO_REMOTE_OFF, POWER_BUDGET_EXCEEDED.

After round 3, output ONLY raw valid JSON matching examples/rv-180w-pi-dualhat.json (no prose before `{`).

Reference manifest (optional — paste examples/rv-180w-pi-dualhat.json here if editing):
[PASTE examples/rv-180w-pi-dualhat.json OR DESCRIBE YOUR CAMPER RIG HERE]
```

**Verify locally before using:**
```bash
PYTHONPATH=python python3 -m offgrid_fsm validate my-rig.json
PYTHONPATH=python python3 -m offgrid_fsm simulate my-rig.json
```

---

## Prompt 2 · 40-Pin Ribbon / 16-Channel Relay / Cat 5e Wiring Safety Auditor

Use this before bolting the enclosure shut or after re-pinning your 40-pin ribbon breakout, 16-channel relay board, or Cat 5e runs.

```text
Audit my off-grid RV Raspberry Pi wiring plan for real-world 3 AM failure modes. Be blunt, practical, and specific—no generic textbook disclaimers.

Check EVERY one of these 8 hardware seams:
1. 40-Pin Ribbon & Dual PCIe HAT Conflicts: Flag any gpioPin colliding with PCIe/I2C/SPI/UART, the built-in 7-inch 800x480 touchscreen (DSI/I2C/backlight PWM), or Raspberry Pi boot-strapping pins that pull HIGH/LOW during reboot.
2. Active-Low Relay Boot Chatter: Identify channels on the 16-channel relay board that could momentarily energize during Pi power-up or kernel panic, especially Ch 5 (Starlink 42W), Ch 9-10 (16V boost rails), Ch 12 (Water Pump), Ch 15 (Drone Charger 35W), and Ch 16 (Drone Pad Interlock).
3. 16V Boost Rail Surge & Mutual Exclusion: Check whether Ch 9 and Ch 10 (mutexGroup "heavy-16v-peak") or rail-16v-boost-a (96W max) / rail-16v-boost-b (64W max) share an upstream 12V fuse/bus that could sag and brown out Ch 1 (Pi + 512GB NVMe SSD) during boost inrush.
4. Starlink 30-50W Switching Transients: Check relay contact rating, flyback protection, and graceful shed behavior so cutting Ch 5 never resets Ch 2 (Multi-SIM cellular router) or corrupts SSD writes.
5. Single-Source Cat 5e Weather Integrity: Verify how ether_roof (powered via Ch 3 on rail-16v-boost-b) is surge/ground-loop protected and detected as STALE_SENSOR_UNKNOWN after its 30s TTL (never 0 kt / dry)—remember ether_roof feeds BOTH the 7" cabin weather screen AND the Drone preflight wind/rain interlock.
6. 7" 800x480 Touchscreen Isolation: Confirm the cabin display stays a read-only projection of the 128-byte seqlock state slab (never writing GPIO pins directly) and that dimming its backlight (3.5W -> 0.5W in Camp Mode / CONSERVE / BROWNOUT_SHED) saves ~3W cleanly without dropping Pi stability.
7. Physical Key Interlock on Ch 16 (Drone Pad): Confirm the physical key switch physically breaks coil/load power in series AND feeds drone_hw_key (5s TTL) so a crashed Pi or stuck GPIO pin can NEVER energize Ch 16 (DRONE_NO_AUTO_ARM).
8. Critical Lifeline Protection: Verify Ch 1 (Pi + Dual-HAT SSD) and Ch 2 (Multi-SIM router) cannot be accidentally turned off remotely (CRITICAL_NO_REMOTE_OFF) or wedged by a watchdog loop.

Return:
1. A compact table: Severity (BLOCKER | WARN | NOTE) | Hardware Seam | What Breaks at 3 AM | Exact Physical or Config Fix
2. A 5-item "Multimeter & Unplug Bench Test" checklist I can run in my driveway in 15 minutes.

My wiring notes, ribbon pinout, and rig manifest:
[PASTE YOUR PINOUT TABLE, RELAY BOARD MODEL, FUSE SIZES, AND RIG JSON HERE]
```

---

## Prompt 3 · 512GB SSD `transitions.jsonl` Log → Safe Threshold Tuner

After a weekend trip or cloudy stretch, grab a slice of `transitions.jsonl` from your Dual-HAT 512GB NVMe SSD and let a frontier model help tune voltage hysteresis, Starlink shed timing, and screen dimming—without weakening a single safety lock.

```text
Analyze this slice of transitions.jsonl from my Raspberry Pi Dual-HAT 512GB NVMe SSD alongside my rig manifest. Help me calm down chatter and stretch battery life on cloudy days—without loosening any hard safety lock.

Strict rules you MUST follow:
- Never suggest removing or weakening: LOW_VOLTAGE_LOCK, STALE_SENSOR_UNKNOWN, MUTUAL_EXCLUSION (heavy-16v-peak), DRONE_NO_AUTO_ARM (Ch 16 physical key / auto_arm_allowed: false), CRITICAL_NO_REMOTE_OFF (Ch 1 & Ch 2), or POWER_BUDGET_EXCEEDED.
- Keep the 5 state machines orthogonal:
  POWER (SURPLUS | BALANCED | CONSERVE | BROWNOUT_SHED | HARD_CUTOFF | STALE_SENSOR_UNKNOWN),
  COMMS (STARLINK_PRIMARY | CELL_SIM_A | CELL_SIM_B | LOCAL_ONLY_SILENT),
  PERIMETER (QUIET | AUDIO_ALERT | CAMERA_ACTIVE | FLOODLIGHT_ENGAGED),
  LOAD_BUS (ALL_NOMINAL | AUX_MUTEX_ACTIVE | SHED_NONESSENTIAL | CRITICAL_ONLY),
  DRONE_GATE (LOCKED_OFF | PREFLIGHT_READY | HUMAN_KEY_ARMED | WEATHER_POWER_HOLD).
- Treat the 7" 800x480 touchscreen backlight dim (3.5W -> 0.5W, saving ~3W in Camp Mode / CONSERVE) as a legitimate power lever alongside Starlink (Ch 5, 42W) and sheddable loads.
- Separate config tweaks from physical hardware faults (e.g., if ether_roof drops out every time Ch 12 water pump starts, call out voltage sag or EMI instead of blindly increasing ttlSec!).

What to return:
1. Plain-English Diagnosis (max 6 bullets): relay chatter, voltage sag patterns, Starlink vs. sim-a-primary/sim-b-backup failover loops, stale ether_roof weather events, and top firewall refusal codes.
2. Safe Advisory Tweaks: exact JSON field changes (e.g., voltageThresholds.hysteresisV, dimInPowerStates, Starlink shed thresholds) with battery amp-hour impact explained in plain numbers.
3. Unchanged Hard Locks: confirm which safety limits stayed untouched.

My current rig manifest:
[PASTE YOUR offgrid-slab-fsm.rig.v1 JSON HERE]

My SSD transitions.jsonl slice (50–300 lines):
[PASTE LINES FROM transitions.jsonl OR examples/sample-transitions.jsonl HERE]
```

**Re-validate & retrain your local cliff predictor after applying tweaks:**
```bash
PYTHONPATH=python python3 -m offgrid_fsm validate my-rig.json
PYTHONPATH=python python3 -m offgrid_fsm simulate my-rig.json
PYTHONPATH=python python3 -m offgrid_fsm train-jepa examples/sample-transitions.jsonl
```

---

## Prompt 4 · `SlabMath` `StampSpec v1` (`slabmath.stamp-spec.v1`) Generator

Use this to build a custom operating-mode trade-off matrix compatible with both **`offgrid_fsm sweep` / `export-slabmath`** and the standalone [`djcdevelopment/SlabMath`](https://github.com/djcdevelopment/SlabMath) workbench.

```text
Convert my off-grid RV operating trade-offs below into ONE valid SlabMath StampSpec v1 JSON file (schemaVersion: "slabmath.stamp-spec.v1") so I can sweep thousands of power/comms/perimeter combinations in <2 ms in INT8.

Hard schema & safety rules:
- Output ONLY raw valid JSON (no markdown fences or commentary before `{`).
- Required top-level keys: "schemaVersion": "slabmath.stamp-spec.v1", "id", "title", "description", "precision": "int8", "maxPermutations" (<= 65536), "primaryObjectives" (exactly 2 rule IDs), "wheels", "derivedFeatures", "rules".
- Model discrete operating choices as "category" wheels with options[{value, label, numeric}]:
  - comms_mode: starlink (42W), sim_a (7.5W), sim_b (7.5W), local_only (0W)
  - perimeter_mode: full_flood (27.5W), both_cams (13.5W), north_only (7.5W), sensors_mic_only (1.5W)
  - screen_7in_backlight: active_day (3.5W), camp_dim (0.5W)
  - aux_16v_rail: none (0W), rail_a_only (24W), rail_b_only (22W)  <-- mutually exclusive by construction!
- Model continuous environmental conditions as "value_range" wheels (min, max, steps, unit):
  - solar_inflow_w (0 to 180 W)
  - battery_soc_pct (20 to 100 %)
- Do NOT put Ch 16 (Drone Pad Launch Interlock) into automated optimization — physical key + ether_roof weather interlock always stay strictly outside SlabMath!
- Include at least 4 "rules" (id, label, unit, goal: "maximize"|"minimize"|"track", bias, weights, optional constraint: {"min": ..., "max": ...}) covering:
  1. Net Power Margin / Battery Runway (maximize, hard min constraint)
  2. Comms & Perimeter Coverage Score (maximize)
  3. Total Load Watts (minimize, hard max budget constraint)
  4. Cabin Comfort Score (maximize)
- Set "primaryObjectives" to the top two competing trade-off rule IDs.

My RV trip profile & priorities (e.g., 3-day rainy boondocking vs. sunny work-from-camper):
[DESCRIBE YOUR TRIP CONDITIONS, SOLAR/BATTERY SIZE, AND PRIORITIES HERE]
```

**Export or compare against the built-in rig exporter:**
```bash
PYTHONPATH=python python3 -m offgrid_fsm sweep examples/rv-180w-pi-dualhat.json
PYTHONPATH=python python3 -m offgrid_fsm export-slabmath examples/rv-180w-pi-dualhat.json
```
