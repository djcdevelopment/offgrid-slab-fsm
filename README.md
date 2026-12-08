# offgrid-slab-fsm

**Calm, fail-closed off-grid RV control for a Raspberry Pi, 16-channel relay board, 180W solar bank, Starlink + Multi-SIM comms, Cat 5e weather/camera boards, and a 7-inch cabin touchscreen.**

Zero cloud lock-in. Zero pip dependencies on the Pi. Built so you own every wire, every rule, and every decision—at 2 PM on the workbench and at 3 AM in a rainstorm.

- **Try the live interactive workbench:** [https://djcdevelopment.github.io/offgrid-slab-fsm/](https://djcdevelopment.github.io/offgrid-slab-fsm/)
- **Run the workbench locally (offline):** `python3 -m http.server 8080 --directory docs` → open `http://127.0.0.1:8080`

---

## Built Around a Real Off-Grid Camper Rig

Every example, threshold, and prompt in this repo maps directly to real camper hardware (defined in [`examples/rv-180w-pi-dualhat.json`](examples/rv-180w-pi-dualhat.json)):

| Hardware Layer | What's in the Rig | How `offgrid-slab-fsm` Handles It |
| :--- | :--- | :--- |
| **Solar, Battery & Rails** | **180W Solar Panel** · **12V LiFePO4 Bank** (1280 Wh) · **2× 16V Boost Rails** (`rail-16v-boost-a` 96W, `rail-16v-boost-b` 64W) | Hysteresis voltage states (`SURPLUS`, `BALANCED`, `CONSERVE`, `BROWNOUT_SHED`, `HARD_CUTOFF`), rail caps, and `heavy-16v-peak` mutual exclusion. |
| **Pi Compute & Storage** | **Raspberry Pi** + **Dual PCIe HAT** (**512GB NVMe SSD** + optional **AI/NPU M.2 slot**) + **40-pin ribbon GPIO breakout** | Pure Python stdlib runtime on Ch 1 (`CRITICAL`); appends chronological telemetry & transitions to `transitions.jsonl` on the 512GB SSD. |
| **7" Cabin Touchscreen** | **Built-in 7-inch Pi Touchscreen (800×480)** weather & status wall panel | Single-screen fixed-grid (`>=48px` tap targets, zero scrolling); read-only projection of the 128-byte state slab; **auto-dims `3.5W → 0.5W` (~3W saved)** in 3 AM Camp Mode and `CONSERVE` / `BROWNOUT_SHED`. |
| **16-Channel Relay Board** | 16 switched channels (`CRITICAL`, `ESSENTIAL`, `SHEDDABLE`, `HEAVY_AUX`, `INTERLOCKED`) | Deterministic firewall enforces every hard lock before a GPIO pin moves (`CRITICAL_NO_REMOTE_OFF`, `MUTUAL_EXCLUSION`, `POWER_BUDGET_EXCEEDED`). |
| **Dual-Path Comms** | **Starlink Dish** (42W lever, Ch 5) + **Multi-SIM Cellular Router** (`sim-a-primary` / `sim-b-backup`, 7.5W, Ch 2) | Cuts 42W Starlink automatically in `CONSERVE` while keeping low-power Multi-SIM telemetry alive, with clean failover to `SIM_B` or `LOCAL_ONLY_SILENT`. |
| **Cat 5e Perimeter & Weather** | **Cat 5e Ethernet Sensor Boards** (`ether_roof`, `ether_north`, `ether_south`) + **North/South Cams** + **Microphone** + **Floodlight/IR** | Single-source `ether_roof` weather (`wind_kt`, `rain_mm`, `temp_c`, `pressure_hpa`) feeds **both** the 7" weather display AND the Drone wind/rain interlock. Missing wires become `STALE_SENSOR_UNKNOWN` (never `0 kt`). |
| **Future Drone Pad Tie-In** | **Drone Battery Charger** (Ch 15, 35W) + **Drone Pad Launch Interlock** (Ch 16, 4W) | Strictly gated behind a **physical hardware key** (`requiresPhysicalKey: true`, `actor == "human_local"`) + calm roof weather (`<=18 kt`, no rain) + `>= BALANCED` power (`DRONE_NO_AUTO_ARM`). |

---

## Architecture: Deterministic Law vs. Probabilistic Advice

Five independent (**orthogonal**) state machines keep one hiccup from lying about the whole camper, and a hard firewall keeps math and AI strictly in an **advisory** role:

```text
  [180W Solar / 12V Shunt]   [Cat 5e Roof Weather + Cams + Mic]   [Physical Key Pin]
              \                              |                             /
               +-----------------------------+----------------------------+
                                             v
  +-----------------------------------------------------------------------------+
  |  5 ORTHOGONAL STATE MACHINES (Pure Python stdlib · Zero Cloud Required)     |
  |  [POWER]   [COMMS]   [PERIMETER]   [LOAD_BUS]   [DRONE_GATE]                |
  |  - Unknown != 0 (stale sensor -> STALE_SENSOR_UNKNOWN, never 0 kt / 0V)     |
  +--------------------------------------+--------------------------------------+
                                         |
            +----------------------------+----------------------------+
            v (HARD LAW)                                              v (READ-ONLY)
  +------------------------------------+          +-----------------------------------+
  |  DETERMINISTIC SAFETY FIREWALL     |          |  128-BYTE SEQLOCK STATE SLAB      |
  |  Owns EVERY 16-ch relay write:     |          |  (RVSLAB01 · seq1 == seq2, even)  |
  |   * LOW_VOLTAGE_LOCK               |          |   -> 7" 800x480 Cabin Touchscreen |
  |   * STALE_SENSOR_UNKNOWN           |          |      (Weather + 5 FSMs + 3W dim)  |
  |   * MUTUAL_EXCLUSION (heavy-16v)   |          |   -> Browser Workbench (docs/)    |
  |   * DRONE_NO_AUTO_ARM (Ch 16 key)  |          +-----------------------------------+
  |   * CRITICAL_NO_REMOTE_OFF (Ch1-2) |
  |   * POWER_BUDGET_EXCEEDED          |          +-----------------------------------+
  +------------------------------------+          |  ADVISORY ONLY (Never Flips Pins) |
                    |                             |  * SlabMath INT8 Sweep (<2 ms)    |
                    v                             |    (slabmath.stamp-spec.v1)       |
        [16-Channel Relay Board]                  |  * Tiny JEPA Cliff Predictor      |
        (40-Pin Ribbon Breakout)                  |    (trained on 512GB SSD JSONL)   |
                                                  |  * Frontier / Qwen-4B Prompts     |
                                                  |    (design, audit & tuning ONLY)  |
                                                  +-----------------------------------+
```

---

## 60-Second Quickstart (Raspberry Pi or Laptop)

Requires **Python 3.10+** only (pure stdlib—no `pip install`, no PyTorch, no internet):

```bash
git clone https://github.com/djcdevelopment/offgrid-slab-fsm.git
cd offgrid-slab-fsm

# 1. Check your Pi / laptop environment and reference manifest
PYTHONPATH=python python3 -m offgrid_fsm doctor --rig examples/rv-180w-pi-dualhat.json

# 2. Validate the 16-channel RV manifest schema & safety invariants
PYTHONPATH=python python3 -m offgrid_fsm validate examples/rv-180w-pi-dualhat.json

# 3. Run the 6-scenario orthogonal FSM + firewall simulation (with 128B seqlock slab verify)
PYTHONPATH=python python3 -m offgrid_fsm simulate examples/rv-180w-pi-dualhat.json --slab-path /tmp/rv-state.slab

# 4. Run the <2 ms INT8 SlabMath operating-mode sweep (Starlink vs SIM-A/B vs cameras vs loads)
PYTHONPATH=python python3 -m offgrid_fsm sweep examples/rv-180w-pi-dualhat.json --precision int8 --solar 120 --battery-v 12.8 --load 52 --top 5

# 5. Train the zero-PyTorch calibrated JEPA cliff predictor from SSD transitions logs
PYTHONPATH=python python3 -m offgrid_fsm train-jepa examples/sample-transitions.jsonl

# 6. Export a SlabMath StampSpec v1 JSON for djcdevelopment/SlabMath
PYTHONPATH=python python3 -m offgrid_fsm export-slabmath examples/rv-180w-pi-dualhat.json

# 7. Compile & verify Hailo/Sensor structural relay gates through the Mini-Factory
PYTHONPATH=python python3 -m offgrid_fsm.gate_factory --rig examples/rv-180w-pi-dualhat.json --gates examples/wiring-gates.v1.json --format-dsl

# 8. Run the full unit test suite (Pi Linux or Windows 10 PowerShell — zero WSL2/Docker/pip needed)
PYTHONPATH=python python3 -m unittest discover -s tests -v
```

> **Windows 10 (8 GB RAM) Note:** Every Python command works natively in PowerShell (`$env:PYTHONPATH="python"; python -m offgrid_fsm ...`) and the offline workbench (`docs/index.html`) uses `<40 MB` RAM in Edge/Chrome — zero WSL2, zero Docker, zero PyTorch. For local AI gate-authoring on 8 GB RAM, see the honest model sizing table in [`docs/RELAY-GATE-FACTORY.md`](docs/RELAY-GATE-FACTORY.md).

---

## Guides, Prompt Packs & Companion Tools

| Resource | What It's For |
| :--- | :--- |
| [**`docs/HOW-TO-BREAK-IT-DOWN.md`**](docs/HOW-TO-BREAK-IT-DOWN.md) | Plain-English 5-step field guide: 16-channel inventory, 5 orthogonal FSMs with Mermaid diagrams & `[guard] / action` notation, deterministic firewall rules, and 7" 800×480 touchscreen 3-Mode UX rules (`2 PM` / `3 AM` / `3-Week Return`). |
| [**`docs/EXPLAINER.md`**](docs/EXPLAINER.md) | 5-minute video / NotebookLM audio-overview explainer brief with beat-by-beat storyboard, soundbites, and live demo checklist. |
| [**`prompts/PROMPT-PACK-FRONTIER.md`**](prompts/PROMPT-PACK-FRONTIER.md) | 4 copy-paste prompts for Claude, Gemini, ChatGPT, or Copilot: Rig Interviewer (`offgrid-slab-fsm.rig.v1`), Ribbon/Relay/Cat 5e Safety Auditor, 512GB SSD Log Threshold Tuner, and `SlabMath` `StampSpec v1` Generator. |
| [**`prompts/PROMPT-PACK-QWEN-4B.md`**](prompts/PROMPT-PACK-QWEN-4B.md) | Offline prompt kit tuned for small 4B local models (`Qwen3-4B`, `Qwen2.5-4B`, `Llama-3.2-3B`): exact settings (`temp 0.2`, `/no_think`), 4 `<450`-token skeleton micro-prompts, and the `validate → fix → commit` loop. |
| [**`docs/RELAY-GATE-FACTORY.md`**](docs/RELAY-GATE-FACTORY.md) | **Structural Wiring Language + Mini-Factory** for Hailo-8/8L visual detections + on-demand `Qwen2.5-Coder` / `Qwen3-4B` (includes honest **Windows 10 8 GB RAM** & Pi 5 compute reality check). |
| [**`docs/LOAD-SEQUENCING.md`**](docs/LOAD-SEQUENCING.md) | Pure-Python battery-safe load sequencing (Priority + EDF + Peak Envelope + `+15s` inrush stagger) so boost converters and motors never spike together. |
| [**`docs/HAILO-FACE-RECOGNITION-PATTERN.md`**](docs/HAILO-FACE-RECOGNITION-PATTERN.md) | Local owner facial recognition on Hailo-8/8L + `[30×512]` INT8 gallery slab on the 512 GB SSD (alert suppression / welcome light only — zero cloud biometrics, never a sole lock or drone key). |
| [**`examples/wiring-gates.v1.json`**](examples/wiring-gates.v1.json) | 7 verified Hailo / Mic / Weather / Power structural relay gates ready to compile through `python3 -m offgrid_fsm.gate_factory`. |
| [**`examples/rv-180w-pi-dualhat.json`**](examples/rv-180w-pi-dualhat.json) | Complete 16-channel reference manifest (`offgrid-slab-fsm.rig.v1`) for the 180W solar + Pi Dual-HAT + 7" screen + Starlink/Multi-SIM + Drone pad camper. |
| [**`examples/sample-transitions.jsonl`**](examples/sample-transitions.jsonl) | Sample chronological SSD log for testing `train-jepa` cliff prediction and AI log-tuning prompts. |
| [**`djcdevelopment/SlabMath`**](https://github.com/djcdevelopment/SlabMath) | Companion INT8 matrix sweep engine (`slabmath.stamp-spec.v1`) — drop output from `export-slabmath` straight into its browser workbench or CLI. |

---

## License

MIT License — see [`LICENSE`](LICENSE).
