# How to Break Down an Off-Grid RV Control Rig (Plain-English Field Guide)

> **An Offer, Not a Handoff:** You wired the 180W solar panel, the 12V battery bank, the 16V boost rails, the Raspberry Pi with its Dual PCIe HAT, the 7-inch cabin touchscreen, the Cat 5e sensor runs, and the 16-channel relay board. **You own this rig.** This guide isn't a black box or a software framework you have to obey—it is a plain-English method for breaking a busy 16-relay camper build into small, predictable pieces you can still read in 30 seconds at 3 AM in a rainstorm.

---

## Why Big "Smart Camper" Scripts Break at 3 AM

Most DIY Raspberry Pi RV scripts start simple: one Python `while True:` loop reading battery voltage, checking Starlink, polling cameras, and flipping relays with `if/elif` branches. Six months later, after adding two 16V boost rails, a multi-SIM router, a 7-inch weather screen, and a future drone pad:

- Everything is collapsed into one blinking `"OK / WARN / CRIT"` status indicator.
- A snagged Cat 5e wire turns into `0 kt` wind instead of `"sensor missing"`, tricking another rule.
- Two heavy 16V loads fire at once and brown out the Raspberry Pi mid-write to the 512GB NVMe SSD.
- A remote script or over-eager AI loop toggles something you wanted left alone.

You can avoid every single one of those traps in **five grounded steps**.

---

## Step 1 · Inventory Reality First (Watts, Rails, Ribbon Pins, and What Must Never Turn Off)

Before writing a single rule, describe your physical rig in one plain JSON file (`offgrid-slab-fsm.rig.v1`, see [`examples/rv-180w-pi-dualhat.json`](../examples/rv-180w-pi-dualhat.json)). Every piece of hardware has a real electrical home:

### Reference RV Hardware Map

| Subsystem | Hardware in the Camper | Role & Electrical Reality |
| :--- | :--- | :--- |
| **Power Generation & Storage** | **180W Solar Panel** + **12V LiFePO4 Bank** (12.8V / 1280 Wh) + **2× 16V Boost Rails** (`rail-16v-boost-a` 96W, `rail-16v-boost-b` 64W, ~91% eff) | Peak solar rarely matches sticker watts in shade or clouds. 16V boost rails pull ~10% extra 12V house amps due to conversion loss—never fire both heavy 16V aux rails together. |
| **Compute & Logging Brain** | **Raspberry Pi** + **Dual PCIe HAT** (**512GB NVMe SSD** at `/mnt/rv-ssd` + optional **AI/NPU M.2 slot**) + extra GPIO + **40-pin ribbon cable** breakout | Runs the deterministic Python stdlib firewall (~6.5W idle) and appends every transition to `transitions.jsonl` on the 512GB SSD. Zero cloud required. |
| **Cabin Weather & Status Screen** | **Built-in 7-inch Pi Touchscreen (800×480)** (`compute.display`) | Read-only cabin projection of the live 128-byte seqlock state slab. Displays weather from `ether_roof` + all 5 rig states. **Auto-dims in 3 AM Camp Mode and `CONSERVE` / `BROWNOUT_SHED` / `HARD_CUTOFF` (`3.5W → 0.5W`, saving 3.0W).** |
| **Relay Switching Layer** | **16-Channel Relay / Switching Board** driven from the 40-pin ribbon breakout (`gpioPin` 4..26) | Every channel has one explicit `priority`, rated `watts`, `rail`, `defaultOn`, optional `mutexGroup`, and optional `requiresPhysicalKey`. |
| **Dual-Path Comms** | **Starlink Dish** (42W active / 18W standby, Ch 5) + **Multi-SIM Cellular Router** (7.5W, Ch 2, `sim-a-primary` / `sim-b-backup`) | Starlink is your biggest controllable power lever. Shedding Starlink while keeping the Multi-SIM router alive saves ~42W immediately without losing remote telemetry. |
| **Perimeter & Weather** | **Cat 5e Ethernet Sensor Boards** (Ch 3: `ether_north`, `ether_south`, `ether_roof`) + **North/South Cameras** (Ch 6–7) + **Microphone** (Ch 4) + **Floodlight/IR** (Ch 8) | Cat 5e runs carry external telemetry cleanly. `ether_roof` (`temp_c`, `wind_kt`, `pressure_hpa`, `rain_mm`, 30s TTL) feeds **both** the 7" cabin weather screen AND the Drone preflight wind/rain interlock from one single source of truth. |
| **Future Drone Pad Tie-In** | **Drone Battery Dock Charger** (Ch 15, 35W) + **Drone Pad Launch Interlock** (Ch 16, 4W) | Strictly gated behind a **physical hardware key** (`drone_hw_key`, 5s TTL) plus deterministic battery (`>= BALANCED`) and roof weather (`wind_kt <= 18`, `allowRain: false`) guards. Software can **never** auto-arm Channel 16. |

### The 16 Relay Channels & Priority Tiers

Every channel belongs to exactly one of five honest `priority` tiers:

- **`CRITICAL`** — Never turned off remotely by software (`CRITICAL_NO_REMOTE_OFF`).
- **`ESSENTIAL`** — Kept alive through `CONSERVE`; only shed in emergency `BROWNOUT_SHED` / `HARD_CUTOFF`.
- **`SHEDDABLE`** — First to shed when clouds roll in or battery dips (Starlink is the hero lever here).
- **`HEAVY_AUX`** — High-draw loads subject to mutual exclusion and strict voltage floors.
- **`INTERLOCKED`** — Hardware-key-gated safety circuit (`requiresPhysicalKey: true`, never auto-armed).

| Ch | GPIO | Load | Rail | Watts | Priority | Safety Rule / Notes |
| :---: | :---: | :--- | :--- | :---: | :--- | :--- |
| **1** | 4 | Pi + Dual-HAT 512GB SSD (+ 7" DSI screen) | `rail-12v-house` | 6.5W | `CRITICAL` | Never remote-off; 7" screen backlight dims `3.5W → 0.5W` (~3W saved) in Camp Mode / `CONSERVE` |
| **2** | 5 | Multi-SIM Cellular Router | `rail-12v-house` | 7.5W | `CRITICAL` | `sim-a-primary` / `sim-b-backup` lifeline; never remote-off |
| **3** | 6 | Cat 5e Ether Sensor Boards | `rail-16v-boost-b` | 5.5W | `ESSENTIAL` | Powers `ether_roof` (shared weather for 7" screen & Drone interlock), `ether_north`, `ether_south` |
| **4** | 12 | Microphone + Audio Trigger Amp | `rail-12v-house` | 1.5W | `ESSENTIAL` | Acoustic perimeter trigger (`mic_perimeter`) |
| **5** | 13 | **Starlink Dish Power** | `rail-16v-boost-a` | 42.0W | `SHEDDABLE` | **30–50W primary power lever**; requires `>= BALANCED`, first shed in `CONSERVE` |
| **6** | 16 | External Camera — North (Cat 5e) | `rail-16v-boost-b` | 6.0W | `ESSENTIAL` | Primary perimeter eye (`cam_north`) |
| **7** | 17 | External Camera — South (Cat 5e) | `rail-16v-boost-b` | 6.0W | `SHEDDABLE` | Shed in `CONSERVE` (`cam_south`) |
| **8** | 18 | Perimeter Floodlight / IR | `rail-12v-house` | 14.0W | `SHEDDABLE` | Default OFF; triggered on night alert when power allows |
| **9** | 19 | 16V Aux Power Rail A | `rail-16v-boost-a` | 24.0W | `HEAVY_AUX` | `mutexGroup: "heavy-16v-peak"` (cannot run with Ch 10) |
| **10** | 20 | 16V Aux Power Rail B | `rail-16v-boost-b` | 22.0W | `HEAVY_AUX` | `mutexGroup: "heavy-16v-peak"` (cannot run with Ch 9) |
| **11** | 21 | Cabin Vent Fan / Thermal Exhaust | `rail-12v-house` | 9.0W | `ESSENTIAL` | Cabin thermal & humidity control |
| **12** | 22 | Water Pump / Utility 12V | `rail-12v-house` | 18.0W | `SHEDDABLE` | Default OFF; intermittent utility draw |
| **13** | 23 | Spare Ribbon Sensor Power A | `rail-12v-house` | 3.0W | `SHEDDABLE` | 40-pin ribbon expansion A |
| **14** | 24 | Spare Ribbon Sensor Power B | `rail-12v-house` | 3.0W | `SHEDDABLE` | 40-pin ribbon expansion B |
| **15** | 25 | Drone Battery Dock Charger | `rail-16v-boost-a` | 35.0W | `HEAVY_AUX` | Default OFF; requires healthy power margin |
| **16** | 26 | **Drone Pad Launch Interlock Relay** | `rail-16v-boost-b` | 4.0W | `INTERLOCKED` | `requiresPhysicalKey: true` — hardware key + calm `ether_roof` weather + `>= BALANCED` |

---

## Step 2 · Split One Giant "System Status" Into 5 Orthogonal Finite State Machines

Why does collapsing everything into one `"GREEN / YELLOW / RED"` badge fail at 3 AM?

Because five independent things happen at the same time in a camper:
- Your **battery** might be `SURPLUS` (13.6V) while **Starlink** is obstructed by pine trees (`CELL_SIM_A`).
- Your **North camera** or **microphone** might trigger `AUDIO_ALERT` while **12V power** and **Multi-SIM cellular** are rock solid.
- The **Drone pad** might be in `WEATHER_POWER_HOLD` due to 22 kt gusts while everything inside the cabin is calm.

When you smash all five into one status color, `"RED"` makes you jump out of bed for a blocked Starlink dish, or `"GREEN"` hides a stale roof wind sensor. Instead, keep **five independent (orthogonal) Finite State Machines** (matching `python/offgrid_fsm/fsm.py`):

1. **`POWER`** — `SURPLUS` | `BALANCED` | `CONSERVE` | `BROWNOUT_SHED` | `HARD_CUTOFF` | `STALE_SENSOR_UNKNOWN`
2. **`COMMS`** — `STARLINK_PRIMARY` | `CELL_SIM_A` | `CELL_SIM_B` | `LOCAL_ONLY_SILENT`
3. **`PERIMETER`** — `QUIET` | `AUDIO_ALERT` | `CAMERA_ACTIVE` | `FLOODLIGHT_ENGAGED`
4. **`LOAD_BUS`** — `ALL_NOMINAL` | `AUX_MUTEX_ACTIVE` | `SHED_NONESSENTIAL` | `CRITICAL_ONLY`
5. **`DRONE_GATE`** — `LOCKED_OFF` | `PREFLIGHT_READY` | `HUMAN_KEY_ARMED` | `WEATHER_POWER_HOLD`

> **Golden Sensor Rule (`unknown != 0`):** Silence is never zero. If `battery_shunt_adc` goes silent past its 15s TTL, `POWER` moves immediately to `STALE_SENSOR_UNKNOWN`. If `ether_roof` goes silent past its 30s TTL, wind and rain become **`STALE / UNKNOWN`**—never `0 kt` and never `"dry"`—and `DRONE_GATE` fails closed into `WEATHER_POWER_HOLD`.

---

## Step 3 · Formal FSM Design Notation (`State`, `Event`, `[Guard]`, `/ Action`)

You don't need a computer science degree to write airtight state transitions. Every arrow in your rig uses five exact pieces:

| Symbol | Meaning | Concrete RV Example |
| :--- | :--- | :--- |
| **`STATE`** | Named operating mode (ALL CAPS, finite enum) | `SURPLUS`, `BALANCED`, `CONSERVE`, `BROWNOUT_SHED` |
| **`Event`** | Triggering telemetry sample, timeout, or command | `voltage_sample`, `req_relay(CH5_ON)`, `sensor_timeout(ether_roof)` |
| **`[Guard]`** | Deterministic true/false check *before* moving | `[v_bat < 12.1V && battery_shunt_fresh]` |
| **`/ Action`** | Exact deterministic side effect on transition | `/ shed(CH5_STARLINK), dim_7in_backlight(0.5W)` |
| **`Fail-Closed Default`** | Safe state on boot, crash, or missing sensor wire | Ch 8–10, 12–16 default OFF; stale shunt → `STALE_SENSOR_UNKNOWN`; Ch 16 locked OFF |

Reading a transition line aloud is plain English:
> `Event [Guard] / Action` = *"When **Event** happens, **if [Guard] is true**, do **/ Action** and enter the next **STATE**."*

### 3.1 `POWER` State Machine

```mermaid
stateDiagram-v2
    [*] --> BALANCED
    SURPLUS --> BALANCED : "voltage_sample [v_bat < 13.25V] / keep_normal_bus"
    BALANCED --> SURPLUS : "voltage_sample [v_bat >= 13.4V && solar_w > load_w] / allow_heavy_aux"
    BALANCED --> CONSERVE : "voltage_sample [v_bat < 12.1V] / shed(CH5_STARLINK, CH7, CH8), dim_7in(0.5W)"
    CONSERVE --> BALANCED : "voltage_sample [v_bat >= 12.75V] / restore_sheddable, restore_7in_auto"
    CONSERVE --> BROWNOUT_SHED : "voltage_sample [v_bat < 11.7V] / cut_all_except(CRITICAL), dim_7in(0.5W)"
    BROWNOUT_SHED --> HARD_CUTOFF : "voltage_sample [v_bat < 11.3V] / lock_hard_cutoff"
    BROWNOUT_SHED --> CONSERVE : "voltage_sample [v_bat >= 12.25V] / allow_essential"
    BALANCED --> STALE_SENSOR_UNKNOWN : "shunt_timeout [battery_shunt_age_s > 15] / refuse_new_loads(STALE_SENSOR_UNKNOWN)"
    CONSERVE --> STALE_SENSOR_UNKNOWN : "shunt_timeout [battery_shunt_age_s > 15] / refuse_new_loads(STALE_SENSOR_UNKNOWN)"
    STALE_SENSOR_UNKNOWN --> CONSERVE : "shunt_restored [battery_shunt_fresh && v_bat >= 12.1V] / resume_conservative"
```

| From | Event | `[Guard]` | `/ Action` | To |
| :--- | :--- | :--- | :--- | :--- |
| `BALANCED` | `voltage_sample` | `[v_bat >= 13.4V && solar_w > load_w]` | `/ permit(HEAVY_AUX)` | `SURPLUS` |
| `BALANCED` | `voltage_sample` | `[v_bat < 12.1V]` | `/ shed(CH5_STARLINK, CH7, CH8, CH15); dim_7in(3.5W -> 0.5W)` | `CONSERVE` |
| `CONSERVE` | `voltage_sample` | `[v_bat >= 12.75V]` *(12.6V + 0.15V hysteresis)* | `/ permit(SHEDDABLE); restore_7in_auto()` | `BALANCED` |
| `CONSERVE` | `voltage_sample` | `[v_bat < 11.7V]` | `/ cut_non_critical(); keep(CH1, CH2); dim_7in(0.5W)` | `BROWNOUT_SHED` |
| `BROWNOUT_SHED` | `voltage_sample` | `[v_bat < 11.3V]` | `/ enter_hard_cutoff()` | `HARD_CUTOFF` |
| `ANY` | `shunt_timeout` | `[battery_shunt_age_s > 15]` | `/ refuse_writes(STALE_SENSOR_UNKNOWN)` | `STALE_SENSOR_UNKNOWN` |

*(Notice the `hysteresisV: 0.15` band: stepping down into `CONSERVE` happens at `12.1V`, while recovering cleanly back to `BALANCED` requires `12.6V + 0.15V`. That stops Starlink and relays from chattering every time a cloud passes.)*

### 3.2 `COMMS` State Machine

```mermaid
stateDiagram-v2
    [*] --> CELL_SIM_A
    CELL_SIM_A --> STARLINK_PRIMARY : "starlink_ready [power >= BALANCED && starlink_link_up && ch5_on] / route_wan(CH5)"
    STARLINK_PRIMARY --> CELL_SIM_A : "shed_or_loss [power < BALANCED || !starlink_link_up] / cut(CH5), route_wan(SIM_A)"
    CELL_SIM_A --> CELL_SIM_B : "sim_a_down [!sim_a_up && sim_b_up] / failover_router(SIM_B)"
    CELL_SIM_B --> CELL_SIM_A : "sim_a_restored [sim_a_up] / failback_router(SIM_A)"
    CELL_SIM_A --> LOCAL_ONLY_SILENT : "all_wan_down [!sim_a_up && !sim_b_up] / log_only_to_nvme_ssd"
    CELL_SIM_B --> LOCAL_ONLY_SILENT : "all_wan_down [!sim_a_up && !sim_b_up] / log_only_to_nvme_ssd"
    LOCAL_ONLY_SILENT --> CELL_SIM_A : "carrier_back [sim_a_up] / resume_telemetry"
```

| From | Event | `[Guard]` | `/ Action` | To |
| :--- | :--- | :--- | :--- | :--- |
| `CELL_SIM_A` | `req_starlink` | `[power in (BALANCED, SURPLUS) && budget_ok(+42W)]` | `/ energize(CH5_STARLINK)` | `STARLINK_PRIMARY` |
| `STARLINK_PRIMARY` | `power_drop` | `[power in (CONSERVE, BROWNOUT_SHED, HARD_CUTOFF)]` | `/ cut(CH5_STARLINK); route(CH2_SIM_A)` | `CELL_SIM_A` |
| `CELL_SIM_A` | `sim_fail` | `[!sim_a_up && sim_b_up]` | `/ switch_router(sim-b-backup)` | `CELL_SIM_B` |
| `ANY` | `all_links_lost` | `[!starlink_link_up && !sim_a_up && !sim_b_up]` | `/ continue_local_fsm(); append_ssd(transitions.jsonl)` | `LOCAL_ONLY_SILENT` |

### 3.3 `PERIMETER` State Machine

```mermaid
stateDiagram-v2
    [*] --> QUIET
    QUIET --> AUDIO_ALERT : "mic_trigger [audio_trigger == true] / mark_alert, wake_cam_eval"
    AUDIO_ALERT --> CAMERA_ACTIVE : "motion_confirm [motion_detected == true] / log_clip_to_nvme"
    CAMERA_ACTIVE --> FLOODLIGHT_ENGAGED : "night_motion [night_flag && power >= BALANCED] / energize(CH8_FLOODLIGHT)"
    FLOODLIGHT_ENGAGED --> CAMERA_ACTIVE : "clear_or_conserve [!motion_detected || power < BALANCED] / cut(CH8_FLOODLIGHT)"
    CAMERA_ACTIVE --> QUIET : "all_clear [!motion_detected && !audio_trigger] / return_quiet"
    AUDIO_ALERT --> QUIET : "timeout [!audio_trigger && !motion_detected] / clear_alert"
```

| From | Event | `[Guard]` | `/ Action` | To |
| :--- | :--- | :--- | :--- | :--- |
| `QUIET` | `mic_trigger` | `[audio_trigger == true]` | `/ flag_perimeter_attention()` | `AUDIO_ALERT` |
| `AUDIO_ALERT` | `motion_confirm` | `[motion_detected == true]` | `/ record_event_to_ssd(/mnt/rv-ssd)` | `CAMERA_ACTIVE` |
| `CAMERA_ACTIVE` | `night_alert` | `[night_flag && power >= BALANCED && budget_ok(+14W)]` | `/ energize(CH8_FLOODLIGHT)` | `FLOODLIGHT_ENGAGED` |
| `FLOODLIGHT_ENGAGED` | `power_conserve` | `[power < BALANCED]` | `/ cut(CH8_FLOODLIGHT)` | `CAMERA_ACTIVE` |

### 3.4 `LOAD_BUS` State Machine

```mermaid
stateDiagram-v2
    [*] --> ALL_NOMINAL
    ALL_NOMINAL --> AUX_MUTEX_ACTIVE : "aux_on [ch9_on XOR ch10_on] / lock_peer_in_heavy_16v_peak"
    AUX_MUTEX_ACTIVE --> ALL_NOMINAL : "aux_off [!ch9_on && !ch10_on] / release_heavy_16v_peak"
    ALL_NOMINAL --> SHED_NONESSENTIAL : "conserve [power == CONSERVE] / cut_tier(SHEDDABLE, HEAVY_AUX)"
    AUX_MUTEX_ACTIVE --> SHED_NONESSENTIAL : "conserve [power == CONSERVE] / cut_tier(SHEDDABLE, HEAVY_AUX)"
    SHED_NONESSENTIAL --> CRITICAL_ONLY : "brownout [power in (BROWNOUT_SHED, HARD_CUTOFF, STALE_SENSOR_UNKNOWN)] / keep_only(CH1, CH2)"
    CRITICAL_ONLY --> SHED_NONESSENTIAL : "recover [power == CONSERVE] / allow_essential"
    SHED_NONESSENTIAL --> ALL_NOMINAL : "recover [power >= BALANCED] / unlock_sheddable"
```

| From | Event | `[Guard]` | `/ Action` | To |
| :--- | :--- | :--- | :--- | :--- |
| `AUX_MUTEX_ACTIVE` | `req_relay(CH10_ON)` | `[CH9_16V_A == ON]` (`heavy-16v-peak`) | `/ refuse(MUTUAL_EXCLUSION)` | `AUX_MUTEX_ACTIVE` |
| `ALL_NOMINAL` | `req_relay(CH_X_ON)` | `[projected_rail_or_bus_w > maxWatts]` | `/ refuse(POWER_BUDGET_EXCEEDED)` | `ALL_NOMINAL` |
| `ANY` | `req_relay(CH1_OFF)` | `[priority == CRITICAL]` | `/ refuse(CRITICAL_NO_REMOTE_OFF)` | *(unchanged)* |

### 3.5 `DRONE_GATE` State Machine (Physical Key + `ether_roof` Weather Interlock)

```mermaid
stateDiagram-v2
    [*] --> LOCKED_OFF
    LOCKED_OFF --> PREFLIGHT_READY : "conditions_ok [power >= BALANCED && ether_roof_fresh && wind_kt <= 18 && !rain_active] / mark_preflight_ready"
    LOCKED_OFF --> WEATHER_POWER_HOLD : "conditions_bad [power < BALANCED || !ether_roof_fresh || wind_kt > 18 || rain_active] / hold_pad_and_show_on_7in"
    PREFLIGHT_READY --> WEATHER_POWER_HOLD : "weather_or_power_drop [power < BALANCED || !ether_roof_fresh || wind_kt > 18 || rain_active] / cut(CH16), hold_pad"
    WEATHER_POWER_HOLD --> PREFLIGHT_READY : "conditions_cleared [power >= BALANCED && ether_roof_fresh && wind_kt <= 18 && !rain_active] / clear_hold"
    PREFLIGHT_READY --> HUMAN_KEY_ARMED : "human_arm [drone_physical_key == true && actor == human_local && hw_key_fresh] / energize(CH16_INTERLOCK)"
    HUMAN_KEY_ARMED --> LOCKED_OFF : "key_off_or_disarm [!drone_physical_key || !hw_key_fresh] / cut_immediate(CH16_INTERLOCK)"
    HUMAN_KEY_ARMED --> WEATHER_POWER_HOLD : "weather_or_power_abort [power < BALANCED || !ether_roof_fresh || wind_kt > 18 || rain_active] / cut_immediate(CH16_INTERLOCK)"
```

| From | Event | `[Guard]` | `/ Action` | To |
| :--- | :--- | :--- | :--- | :--- |
| `PREFLIGHT_READY` | `software_arm_req` | `[!drone_physical_key || actor != human_local]` | `/ refuse(DRONE_NO_AUTO_ARM)` | `PREFLIGHT_READY` |
| `ANY` | `weather_eval` | `[ether_roof_age_s > 30]` | `/ refuse(STALE_SENSOR_UNKNOWN); cut(CH16)` | `WEATHER_POWER_HOLD` |
| `ANY` | `weather_eval` | `[wind_kt > 18.0 || rain_active == true]` | `/ cut(CH16); display_hold_on_7in()` | `WEATHER_POWER_HOLD` |
| `HUMAN_KEY_ARMED` | `key_turn_off` | `[drone_physical_key == false]` | `/ cut_immediate(CH16_INTERLOCK)` | `LOCKED_OFF` |

---

## Step 4 · Draw the Hard Firewall (Deterministic Law vs. Probabilistic Advice)

This is the single most important boundary in the entire repository:

> **Math and AI may rank, score, predict, and advise. Deterministic Python code + physical hardware interlocks own every single relay pin.**

### 4.1 The Deterministic Firewall (Hard Law)

Every relay change—whether requested from the 7" cabin touchscreen, the browser workbench, a cellular message, or a scheduler—passes through one small, zero-dependency Python firewall on the Pi (`python/offgrid_fsm/fsm.py`). If a safety invariant fails, it refuses loudly with one of **six canonical refusal codes**:

| Refusal Code | Exact Meaning | Hardware Example |
| :--- | :--- | :--- |
| `LOW_VOLTAGE_LOCK` | Battery state is below the channel's minimum power floor. | Refusing Starlink (Ch 5) or Drone Charger (Ch 15) while `POWER == CONSERVE`. |
| `STALE_SENSOR_UNKNOWN` | A required sensor packet is older than its `ttlSec` limit (`unknown != 0`). | `battery_shunt_adc` silent >15s, `drone_hw_key` silent >5s, or `ether_roof` silent >30s → fail closed. |
| `MUTUAL_EXCLUSION` | Another relay in the same `mutexGroup` is already energized. | Requesting 16V Aux Rail B (Ch 10) while 16V Aux Rail A (Ch 9) is active (`heavy-16v-peak`). |
| `DRONE_NO_AUTO_ARM` | Software tried to energize an `INTERLOCKED` channel without `drone_physical_key == true` and `actor == "human_local"`. | Any automated schedule or remote command attempting to flip Ch 16. |
| `CRITICAL_NO_REMOTE_OFF` | Software tried to cut power to a `CRITICAL` lifeline channel. | Refusing remote turn-off on Pi/SSD (Ch 1) or Multi-SIM Router (Ch 2). |
| `POWER_BUDGET_EXCEEDED` | Turning on the requested channel would exceed its rail's `maxWatts` or total bus budget. | Exceeding `rail-16v-boost-a` (96W) by combining Starlink (42W) + Aux A (24W) + Drone Charger (35W) = 101W. |

### 4.2 `SlabMath` Operating-Mode Sweep (`< 2 ms`, INT8)

Should you run Starlink + North Cam + dimmed 7" screen right now, or drop to `CELL_SIM_A` + both cameras + Drone charger? Rather than hand-tuning dozens of nested `if` statements, the rig encodes operating modes as an INT8 matrix (`A_slab × B_slab`) compatible with [`djcdevelopment/SlabMath`](https://github.com/djcdevelopment/SlabMath) (`slabmath.stamp-spec.v1`).

- Sweeps legal operating-mode combinations in **`< 2 ms`** on the Raspberry Pi CPU (or optional AI/NPU slot on the Dual PCIe HAT).
- Ranks choices against your real objectives (e.g., *maximize battery runway* vs. *maximize comms/perimeter utility*).
- **Advisory only:** Any mode recommended by `SlabMath` still passes through the Deterministic Firewall before a relay moves.
- For time-slotted inrush staggering of heavy loads (preventing Starlink + Water Pump + Drone Charger from spiking the same second), see [`docs/LOAD-SEQUENCING.md`](./LOAD-SEQUENCING.md).

### 4.3 Tiny Calibrated JEPA Cliff Predictor (Zero PyTorch)

Your Dual PCIe HAT has a **512GB NVMe SSD** (`/mnt/rv-ssd`). Every state transition, battery sample, and solar swing appends one compact line to `transitions.jsonl` (see [`examples/sample-transitions.jsonl`](../examples/sample-transitions.jsonl)).

- `train-jepa` fits a tiny calibrated cliff predictor directly in pure Python stdlib—zero PyTorch, zero GPU dependency.
- Its sole job is **early warning**: *"At current load and fading solar, probability of hitting `CONSERVE` within 30 minutes is elevated."*
- **Advisory only:** It posts an early-warning strip on the 7" touchscreen and logs an advisory event. It **never** flips a relay behind your back.

### 4.4 Where AI Models Belong (Frontier OR Local `Qwen-4B`)

Use Frontier models (`prompts/PROMPT-PACK-FRONTIER.md`) or small local 4B models (`prompts/PROMPT-PACK-QWEN-4B.md`) **at design, wiring-audit, and log-tuning time**:
- Interviewing you to customize your `offgrid-slab-fsm.rig.v1` JSON manifest.
- Auditing 40-pin ribbon GPIO pin conflicts and active-low relay boot quirks.
- Reading 20–200 lines of your 512GB SSD `transitions.jsonl` to suggest calmer hysteresis thresholds.
- Drafting `SlabMath` `StampSpec v1` wheels and rules.

**Never** wire an LLM into a 24/7 polling loop flipping 12V/16V relays. When a storm hits at 3 AM, you want deterministic physics and `< 2 ms` math—not a prompt timeout.

---

## Step 5 · Designing the 7" 800×480 Cabin Touchscreen & Workbench (3-Mode UX & Design Notation)

A dashboard is only useful if it works when **you** are tired, cold, or coming back to the camper after a month away. Test every screen change against **three real moments**:

### The 3-Mode Cognitive Test

| Mode | When It Happens | What Must Work Immediately |
| :--- | :--- | :--- |
| **A · 2 PM Fresh Builder** | Sunny afternoon, laptop connected, calibrating relays or inspecting logs | Full evidence links, exact channel watts/GPIO pins, `transitions.jsonl` history, `SlabMath` trade-off sweep, and `export-slabmath`. |
| **B · 3 AM Storm Triage** | Half-asleep, rain pounding the roof, low-voltage alert | **`<= 30 seconds`** to read all 5 FSM states, battery voltage, roof wind/rain, and why any relay refused. **Zero scrolling, zero prose walls, auto-dimmed backlight (`3.5W → 0.5W`, ~3W saved).** |
| **C · 3-Week Cold Return** | Opening the camper door after three weeks parked | Instant clarity between **live measured telemetry** (with sensor age timestamps) and **static configured thresholds**—no digging through 8 tabs to remember what Channel 13 powers. |

### 7-Inch 800×480 Single-Screen Fixed-Grid Ergonomics

An `800 × 480` Raspberry Pi touchscreen is a **cockpit instrument**, not a scrolling web page. Design it with strict physical discipline:

```text
+------------------------------------------------------------------------------+
| 12.5V (-18W) | SOLAR 64W | [PWR:BALANCED] [COMMS:CELL_SIM_A] [PERIM:QUIET]   | 64px
| [BUS:ALL_NOMINAL] [DRONE:WEATHER_POWER_HOLD]           [3AM CAMP DIM: 0.5W]  |
+------------------------------------+-----------------------------------------+
| ROOF WEATHER (ether_roof · 3s ago) | QUICK CONTROLS (>=48px tap targets)     |
|   Wind: 19.5 kt   Rain: ACTIVE     |  [ Starlink (Ch5)  : OFF · 42W ]        |
|   Temp: 8.2 °C    Baro: 1004 hPa   |  [ South Cam (Ch7) : OFF ·  6W ]        | 336px
| ---------------------------------- |  [ Floodlight(Ch8) : OFF · 14W ]        |
| DRONE GATE: HOLD (WIND>18kt, RAIN) |  [ 16V Aux A (Ch9) : OFF · 24W ]        |
| CLIFF ADVICE: ~2h40m to CONSERVE   |  [ Vent Fan (Ch11) : ON  ·  9W ]        |
|                                    |  [ Drone Pad (Ch16): LOCKED (KEY OFF) ] |
+------------------------------------+-----------------------------------------+
| LAST ACK: refused (LOW_VOLTAGE_LOCK) on Ch5 Starlink · 03:14:22              | 80px
+------------------------------------------------------------------------------+
  <----------- 380px ---------------> <--------------- 420px ---------------->
```

### Non-Negotiable UI/UX Rules for Off-Grid Panels

1. **Zero scrolling on 800×480:** Everything needed for 3 AM triage fits inside one fixed `800×480` frame.
2. **Thumb-safe tap targets (`>= 48px × 48px`):** Every actionable control is at least `48px` tall with generous spacing so you don't fat-finger a relay in a rocking camper or dark cabin.
3. **Fixed layout geometry (no jumping panes):** Never show, hide, or reflow load-bearing tiles when an alert appears or a sensor reconnects. If `POWER` stays top-left and `ROOF WEATHER` stays middle-left forever, your thumb finds it in the dark.
4. **Color + permanent text labels:** Color carries one fixed meaning (normal / conserve / locked / stale) and is **always** paired with permanent text (`BALANCED`, `CONSERVE`, `STALE`, `KEY OFF`)—never a lone colored dot.
5. **Backlight auto-dim saves real amp-hours:** Stepping down the 7" screen backlight in **3 AM Camp Mode** or `CONSERVE` / `BROWNOUT_SHED` / `HARD_CUTOFF` cuts display draw from `3.5W` to `0.5W` (**~3.0W saved**, ~235 mA at 12.8V). Over an 8-hour stormy night, that reclaims ~2 Ah without shutting down the Pi.
6. **Honest 3-way command acknowledgements:** Every control tap talks to the Deterministic Firewall and renders one of three truthful outcomes—never fake an optimistic green toggle:
   - **`accepted`** — Firewall verified every guard and flipped the relay.
   - **`refused (<CODE>)`** — Firewall blocked the request on purpose (e.g., `refused (MUTUAL_EXCLUSION)` or `refused (DRONE_NO_AUTO_ARM)`).
   - **`uncertain`** — Request left the screen, but relay confirmation timed out or the daemon restarted. **Never auto-retry an uncertain relay write**—re-read the canonical 128-byte state slab first!
7. **Inline staleness disclosures (`unknown != 0`):** When `ether_roof` hasn't checked in for >30s, print `STALE (47s ago)` directly inside the Weather tile and show `DRONE GATE: WEATHER_POWER_HOLD (STALE)` right beside it—never bury staleness in a diagnostics drawer, and never display `0 kt` for a broken Cat 5e wire.
8. **Delete dead controls (no overflow dumping):** If a channel is `CRITICAL` (`CRITICAL_NO_REMOTE_OFF`) or `INTERLOCKED` with `drone_physical_key == false`, do **not** stash an unusable toggle in a `...` menu. Show a crisp read-only badge (`CRITICAL · LOCKED ON` or `LOCKED · KEY OFF`) and delete the dead button.
9. **Read-only slab projection:** Both the 7" touchscreen UI and the browser workbench (`docs/index.html`) only **read** the 128-byte seqlock state slab (`seq1 == seq2`, even). Viewing, hovering, or refreshing never mutates a relay pin.

---

## Step 6 · Bench-Test vs. Driveway-Test (Verification ≠ Validation)

Before trusting any rule change on a real trip, check **all three layers** separately:

| Layer | Question It Answers | How You Check It on This Rig |
| :--- | :--- | :--- |
| **Form** | *Does the configuration parse and do the math/FSM unit tests pass?* | Run `PYTHONPATH=python python3 -m offgrid_fsm validate examples/rv-180w-pi-dualhat.json` and `unittest`. |
| **Setup** | *Does the real physical hardware behave fail-closed?* | Power-cycle the Pi with the 16-channel relay board wired and check that active-low relays don't chatter at boot; unplug `ether_roof` Cat 5e and confirm `STALE_SENSOR_UNKNOWN` locks Ch 16 after 30s; verify Ch 9 + Ch 10 cannot both close (`heavy-16v-peak`). |
| **Substance** | *Does this actually make off-grid life calmer at 3 AM?* | Walk into the dark camper in Camp Mode: can you read all 5 FSM states, battery health, roof weather, and active refusals on the 7" 800×480 screen in **under 30 seconds** without scrolling or opening a laptop? |

Passing **Form** proves your JSON is clean. Passing **Setup** proves your wiring and interlocks fail closed. Passing **Substance** proves the rig serves you—not the other way around.

---

## Next Steps

- **Try the interactive workbench right now:** Open [`docs/index.html`](./index.html) locally (`python3 -m http.server 8080 --directory docs`) or on GitHub Pages (`https://djcdevelopment.github.io/offgrid-slab-fsm/`).
- **Explore battery-safe load staggering:** [`docs/LOAD-SEQUENCING.md`](./LOAD-SEQUENCING.md)
- **Customize your manifest with AI (at design time only):**
  - Frontier models (Claude, Gemini, ChatGPT): [`prompts/PROMPT-PACK-FRONTIER.md`](../prompts/PROMPT-PACK-FRONTIER.md)
  - Small local 4B models (`Qwen3-4B`, `Qwen2.5-4B`, `Llama-3.2-3B`): [`prompts/PROMPT-PACK-QWEN-4B.md`](../prompts/PROMPT-PACK-QWEN-4B.md)
