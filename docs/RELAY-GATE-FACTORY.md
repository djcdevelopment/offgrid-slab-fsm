# Structural Wiring Language & Relay-Gate Mini-Factory

**Rule #1 of an off-grid solar RV rig:** Never leave a heavy LLM polling relays 24/7.
Run your **Hailo-8 / Hailo-8L visual NPU (~2–3 W)** and a **deterministic Python relay runtime (< 20 MB RAM)** around the clock, and wake a local coder model **only on-demand** when you want to wire a new sensor, tune a rule, or map a new device.

Every rule—whether written by you, a local 3B/4B/14B coder, or a browser chat over Starlink—must pass through the **Relay-Gate Mini-Factory (`gate_factory.py`)** before it can ever touch your 16-channel relay board.

---

## 1. Plain-English Architecture

```text
  =========================================================================
  PATH A: 24/7 OFF-GRID RUNTIME  (Pi 5 + Dual HAT: ~5–7 W total, ZERO LLM)
  =========================================================================

  [ External Cameras ] ----> [ Hailo-8 / Hailo-8L NPU (~2-3 W) ]
                                  |  emits: hailo.north.person (conf=0.84)
                                  |         hailo.south.vehicle (conf=0.79)
  [ Cat5e Ether Sensors ] --------+
  [ Perimeter Mic + Weather ] ----+---> [ Verified Gate Bundle (SHA-256) ]
  [ Battery / Solar FSM ] --------+                    |
                                                       v
                                     [ Deterministic Relay Firewall ]
                                       - Enforces min confidence >= 0.55
                                       - Enforces power floor (CONSERVE+)
                                       - Anti-chatter cooldown >= 5s
                                       - Stale sensor -> FAIL_CLOSED
                                       - NEVER touches ch16 physical key
                                                       |
                                                       v
                                          [ 16-Channel Relay Board ]
                                       (12V / 16V rails + 7" 800x480 UI)

  =========================================================================
  PATH B: ON-DEMAND WIRING  (Wake ONLY when adding/changing rules)
  =========================================================================

  [ You + On-Demand Coder ]
    - Win10 8 GB: Qwen2.5-Coder-3B / Qwen3-4B  (or Browser Chat on Starlink)
    - Pi 5 8/16 GB: Qwen2.5-Coder-3B / Qwen3-4B (14B on 16 GB Pi 5 only)
             |
             |  writes compact 1-line Structural Wiring DSL (NOT RPi.GPIO!)
             v
  [ Mini-Factory Compiler & Simulator: python -m offgrid_fsm.gate_factory ]
    Audits against rv-180w-pi-dualhat.json:
      1. UNKNOWN_CHANNEL      5. CRITICAL_NO_AUTO_OFF (ch1, ch2)
      2. RELAY_CHATTER_RISK   6. MUTEX_COLLISION (ch9 & ch10 heavy-16v-peak)
      3. HAILO_CONF_TOO_LOW   7. MISSING_FAIL_CLOSED
      4. DRONE_NO_AUTO_ARM (ch16 physical key)
             |
             +--- ANY violation ---> REFUSED (0 relays loaded, exact error code)
             |
             +--- ALL PASS --------> Verified SHA-256 Gate Bundle -> Reload Pi
```

**Why this beats letting an LLM write raw `RPi.GPIO` Python scripts:**
- An AI model is great at translating *"flash the north floodlight for 2 minutes if Hailo sees a person at night and battery isn't low"* into a 1-line gate.
- An AI model should **never** own physical safety gates. Probabilistic vision (Hailo) and probabilistic authoring (Qwen) propose; deterministic code (`gate_factory.py`) holds the firewall.

---

## 2. Honest Windows 10 (8 GB RAM) + Raspberry Pi 5 Reality Check

You do **not** need a $3,000 workstation to run this rig cleanly. Knowing exact RAM and watt ceilings upfront saves hours of frustration and protects your 180 W solar budget.

### Your Windows 10 Main PC (8 GB RAM)
- **Usable RAM math:** Windows 10 uses ~2.8–3.5 GB at idle, leaving **~4.5 GB free RAM**.
- **Skip 14B on 8 GB:** A `14B Q4_K_M` model needs **~8.9 GB** just for weights plus KV cache. On an 8 GB Win10 laptop (or an 8 GB Pi 5), it will **thrash SSD swap**, crawl below `0.5 tok/s`, and make Windows feel frozen. Keep 14B strictly for a **16 GB Pi 5** (or a 16–32 GB desktop).
- **Your Win10 8 GB sweet spot:** **`Qwen2.5-Coder-3B` (~1.9 GB)** and **`Qwen3-4B` (~2.5 GB)** fit comfortably inside your 4.5 GB headroom with room left for PowerShell and Chrome/Edge—snappy, zero swap thrash!
- **Zero WSL2, zero Docker, zero PyTorch needed on Windows 10:** The Mini-Factory (`python -m offgrid_fsm.gate_factory ...`) is 100% Python standard library (`< 40 MB RAM`). It runs natively in **Windows PowerShell**, and the HTML/browser workbench runs straight in **Chrome or Edge**—no Linux VM, no containers, no 4 GB PyTorch installs.

### Compute & Solar Reality Table (Win10 8 GB + Pi 5 8 GB / 16 GB)

| Accelerator / Model (GGUF Q4_K_M) | RAM Needed | Win10 8 GB | Pi 5 8 GB | Pi 5 16 GB | Realistic CPU Speed | Pi 5 Wall/12V Impact (180 W Solar) | Best Job on This Rig |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Hailo-8 / Hailo-8L NPU** (YOLOv8 / person / vehicle) | < 0.3 GB | N/A (on Pi) | **24/7 Native** | **24/7 Native** | 30+ FPS vision | **~2–3 W** continuous | Always-on camera detection (zero CPU LLM tax) |
| **Mini-Factory (`gate_factory.py`)** | **< 40 MB** | **Instant** | **Instant** | **Instant** | < 5 ms compile | Negligible (< 0.1 W) | Auditing, compiling & running relay gates |
| **`Qwen2.5-Coder-1.5B`** | ~1.0 GB | **Easy** | **Easy** | **Easy** | 12–18 tok/s | ~9–11 W burst | Ultra-fast 1-line DSL edits on battery |
| **`Qwen2.5-Coder-3B`** | **~1.9 GB** | **Sweet Spot** | **Sweet Spot** | **Easy** | 7–11 tok/s | ~10–12 W burst | Best everyday offline coder for Win10 8 GB & Pi 5 |
| **`Qwen3-4B`** | **~2.5 GB** | **Sweet Spot** | **Sweet Spot** | **Easy** | 5–8 tok/s | ~10–13 W burst | Strongest reasoning + wiring helper that fits 8 GB |
| **`Qwen2.5-Coder-7B`** | ~4.7 GB | Tight (close apps) | Headless only | **Comfortable** | 3–5 tok/s | ~11–14 W burst | Multi-gate refactors on 16 GB Pi 5 (headless) |
| **`Qwen2.5-Coder-14B`** | ~8.9 GB | **NO (swaps)** | **NO (swaps)** | Tight (~11 GB total) | 1.5–2.5 tok/s | ~12–14 W sustained | Heavy offline coding on **16 GB Pi 5** during `SURPLUS_SOLAR` / shore power |

> **Solar math check (180 W panel):** Real-world flat RV solar averages ~90–130 W at midday and 0 W at night. Running a CPU LLM at 12–14 W continuously would quietly eat **~280–330 Wh/day** (~25 Ah on 12 V). Waking `Qwen2.5-Coder-3B` / `Qwen3-4B` for 5 minutes to draft a gate costs **~1 Wh**—essentially free!

### Three Winning Pairings (Pick Based on Where You Are Parked)
1. **24/7 Camp Sentinel (Zero Internet, Nighttime):** `Hailo-8/8L` on the Pi 5 (~2.5 W) + verified `gate_factory` runtime. Zero LLM loaded. Your relays stay fast, quiet, and battery-safe.
2. **Offline Field Re-Wiring (Boondocking, Starlink Asleep):** Wake `Qwen2.5-Coder-3B` or `Qwen3-4B` on your Win10 8 GB laptop (single-binary `llama.cpp` or Ollama) or on the Pi 5 -> generate 1-line DSL -> verify with `gate_factory.py` -> close the model.
3. **Big Upgrades / New Subsystem (Starlink Online):** Open Frontier browser chat in Chrome/Edge on Win10 8 GB (~300 MB tab, 0 W Pi CPU load) -> paste the prompt in Section 5 -> verify the output locally in PowerShell with `gate_factory.py` before syncing to the Pi.

---

## 3. Structural Gate Language Specification

Every relay gate is a single self-documenting line (losslessly convertible to/from JSON):

```text
GATE <id>: WHEN <trigger> [<guard>, ...] -> <ON|OFF|PULSE> ch<N> [<sec>s] COOLDOWN <sec>s FAIL_CLOSED <off|hold_safe>
```

### Example (from `examples/wiring-gates.v1.json`)
```text
GATE hailo_north_person_flood: WHEN hailo.north.person [conf >= 0.75, night == true, power >= CONSERVE] -> PULSE ch8 120s COOLDOWN 30s FAIL_CLOSED off
GATE starlink_conserve_sleep: WHEN power.state.conserve [power <= CONSERVE] -> OFF ch5 COOLDOWN 60s FAIL_CLOSED hold_safe
GATE solar_surplus_drone_charge: WHEN power.state.surplus [power >= SURPLUS_SOLAR] -> ON ch15 COOLDOWN 120s FAIL_CLOSED off
```

### Fields & Semantics
- **`<id>`**: Unique snake_case identifier (e.g. `hailo_north_person_flood`).
- **`<trigger>`**: Dot-separated event topic (`hailo.north.person`, `hailo.south.vehicle`, `mic.perimeter.spike`, `roof.weather.hot`, `roof.weather.high_wind`, `power.state.conserve`, `power.state.surplus`).
- **`[<guard>, ...]`**: Comma-separated deterministic conditions using `>=`, `<=`, `==`, `!=`, `>`, `<`.
  - Power states are ordered strictly: `HARD_CUTOFF < BROWNOUT_SHED < CONSERVE < BALANCED < SURPLUS_SOLAR`.
  - Any missing, `null`, `NaN`, or `"UNKNOWN"` field **fails closed** (`unknown != 0` — never treated as `0` or `False`).
- **`<action>`**: `ON ch<N>`, `OFF ch<N>`, or `PULSE ch<N> <sec>s` (positive duration required for `PULSE`).
- **`COOLDOWN <sec>s`**: Minimum seconds before the same gate may fire again (`>= 5s` mandatory).
- **`FAIL_CLOSED <off|hold_safe>`**: Explicit action required if telemetry or Hailo goes stale.

### The 7 Mini-Factory Compiler Safety Gates

| Error Code | What It Blocks | Physical Reason on Your RV |
| :--- | :--- | :--- |
| `UNKNOWN_CHANNEL` | Channel outside `1..16` or absent from rig manifest | Prevents typos from firing an unmapped relay coil |
| `RELAY_CHATTER_RISK` | Missing cooldown or `cooldown_s < 5` | Stops 30 FPS Hailo flicker from chattering mechanical contacts until they weld |
| `HAILO_CONF_TOO_LOW` | Any `hailo.*` rule with missing `conf` guard or `conf < 0.55` | Stops cloud shadows, swaying trees, or bugs from cycling 12V/16V loads |
| `DRONE_NO_AUTO_ARM` | Any automated gate targeting a `requiresPhysicalKey: true` channel (`ch16`) | Hardware drone launch interlock MUST require your physical key—zero software bypass |
| `CRITICAL_NO_AUTO_OFF` | Any `OFF` gate targeting a `CRITICAL` channel (`ch1` Pi+SSD, `ch2` Multi-SIM) | Prevents an automation rule from cutting its own brain or emergency comms |
| `MUTEX_COLLISION` | Single gate or overlapping `ON` / same-trigger pair activating two channels in the same `mutexGroup` (`ch9` & `ch10`, `heavy-16v-peak`) | Prevents two high-draw 16V loads from tripping your rail fuse simultaneously |
| `MISSING_FAIL_CLOSED` | Missing or unrecognized `FAIL_CLOSED` (`off` or `hold_safe`) | Guarantees known safe behavior when a Cat5e sensor or Hailo feed drops out |

---

## 4. Running the Mini-Factory (Win10 PowerShell & Raspberry Pi)

**Windows 10 PowerShell (zero WSL2, zero Docker, zero pip packages):**
```powershell
$env:PYTHONPATH = "python"
python -m offgrid_fsm.gate_factory --rig examples\rv-180w-pi-dualhat.json --gates examples\wiring-gates.v1.json
python -m offgrid_fsm.gate_factory --rig examples\rv-180w-pi-dualhat.json --gates examples\wiring-gates.v1.json --format-dsl
```

**Raspberry Pi 5 / Linux bash:**
```bash
PYTHONPATH=python python3 -m offgrid_fsm.gate_factory --rig examples/rv-180w-pi-dualhat.json --gates examples/wiring-gates.v1.json
PYTHONPATH=python python3 -m offgrid_fsm.gate_factory --rig examples/rv-180w-pi-dualhat.json --gates examples/wiring-gates.v1.json --format-dsl
```

- Exit code **`0`**: All 7 safety gates passed; prints compiled bundle + deterministic `sha256`.
- Exit code **`2`**: At least one safety rule tripped; `compiled` is empty (`[]`) and every violation is listed with exact `code`, `gate_id`, and `message`.

---

## 5. Copy-Paste Prompt for `Qwen2.5-Coder` / `Qwen3-4B` / `14B` (or Browser Chat)

Copy everything inside the box below when you wake your local coder or open browser chat to wire a new sensor or Hailo rule:

```text
You are authoring deterministic relay gates for my off-grid Raspberry Pi 5 RV rig (180W solar, Dual-HAT NVMe + Hailo-8/8L NPU, 16-channel relay board).
Do NOT write RPi.GPIO or Python scripts. Output ONLY valid Structural Wiring DSL lines matching this exact grammar:

GATE <id>: WHEN <trigger> [<guard>, ...] -> <ON|OFF|PULSE> ch<N> [<sec>s] COOLDOWN <sec>s FAIL_CLOSED <off|hold_safe>

Rig Channels (1..16):
- ch1: Pi 5 + Dual-HAT SSD (CRITICAL - NEVER auto-OFF)
- ch2: Multi-SIM Router (CRITICAL - NEVER auto-OFF)
- ch5: Starlink Dish (shed in CONSERVE)
- ch7: South Perimeter Camera / IR
- ch8: Perimeter Floodlight
- ch9 & ch10: heavy-16v-peak mutexGroup (NEVER activate both together)
- ch11: Cabin Exhaust Vent Fan
- ch15: Drone Battery Charger (SURPLUS_SOLAR only)
- ch16: Drone Launch Interlock (requiresPhysicalKey: true - FORBIDDEN in ALL automated gates)

Hard Mini-Factory Rules (any violation will be rejected):
1. Channel must exist in 1..16.
2. Every gate MUST have COOLDOWN >= 5s (anti-chatter for mechanical relays).
3. Any hailo.* trigger MUST include conf >= 0.55 (prefer 0.70-0.80).
4. NEVER target ch16 (physical key interlock).
5. NEVER issue OFF on CRITICAL channels (ch1, ch2).
6. NEVER pair ch9 and ch10 ON together (mutexGroup heavy-16v-peak).
7. Every gate MUST end with FAIL_CLOSED off or FAIL_CLOSED hold_safe.
8. Power states in ascending order: HARD_CUTOFF < BROWNOUT_SHED < CONSERVE < BALANCED < SURPLUS_SOLAR.

Task: Write the Structural Wiring DSL line(s) for:
<DESCRIBE YOUR NEW SENSOR OR HAILO RULE HERE>

After the DSL lines, give me the one-line command to audit my new .dsl file with:
python -m offgrid_fsm.gate_factory --rig examples/rv-180w-pi-dualhat.json --gates <file.dsl>
```
