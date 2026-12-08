# Off-Grid Slab-FSM — Video & Audio Explainer Brief

> **Purpose:** Drop this single file straight into **NotebookLM** (Audio Overview / Video Overview / Slide Deck), or use it as a 5-minute screen-share script walking through the live workbench (`https://djcdevelopment.github.io/offgrid-slab-fsm/`).
> **Audience:** DIY off-grid RV / van / cabin builders, Raspberry Pi tinkerers, and local-AI enthusiasts running real hardware on tight power and RAM budgets.
> **Tone:** Practical workshop buddy — clear, grounded in real volts/watts/wires, zero AI hype, zero gatekeeping.

---

## The 20-Second Hook

Picture living off-grid in an RV with a **180-watt solar panel**, a **12-volt house battery**, multiple **16-volt boost rails**, a **16-channel relay board**, a **Raspberry Pi with a Dual HAT (512 GB SSD + Hailo visual NPU)**, a **7-inch weather touchscreen**, **Starlink**, a **multi-SIM cellular router**, **Cat 5e cables** running to external cameras and sensors, a perimeter mic, and eventually a drone.

Now ask one question: **Should you let a chatbot control your 12-volt relays at 3 AM?**

**No.** On 180W of solar, an LLM polling in a loop burns battery, hallucinates pin numbers, and can brown out your Pi or chatter mechanical relays to death. This project shows the clean alternative: **break the RV into 5 independent Finite State Machines, put a deterministic safety firewall in charge of every wire, let fast INT8 SlabMath and a tiny SSD-trained predictor advise on power trade-offs, and only wake a small AI coder when *you* want to wire something new.**

---

## Beat-by-Beat Storyboard (~5 Minutes)

### Beat 1 · The Real Hardware Problem (`0:00 – 0:45`)
- **Visual:** Open the live workbench SVG Blueprint (`#sec-blueprint`) showing the 180W solar panel, 12V bank, dual 16V boost rails, 16-ch relay board, Pi Dual-HAT, 7" screen, Starlink, Multi-SIM router, and Cat 5e Ether boards.
- **Key talking points:**
  - Starlink alone pulls ~42W (~65W on cold boot) — nearly a quarter of a 180W solar panel's *peak* midday output, and a huge drain at night.
  - Firing Starlink, a water pump, a drone battery charger, and two 16V boost rails at the same second drags down 12V bus voltage (`V = V_batt - I * R`), risking a Pi brownout or dirty SSD unmount.
  - Most builders also have a regular **Windows 10 laptop with 8 GB of RAM** — not a datacenter rack. Everything here runs in pure Python stdlib and an offline browser page (`< 40 MB` RAM), with zero Docker, zero WSL2, and zero PyTorch.

### Beat 2 · Stop Using One Giant "Status" — Use 5 Orthogonal State Machines (`0:45 – 1:35`)
- **Visual:** Click through the **5 Orthogonal State Strip** (`POWER`, `COMMS`, `PERIMETER`, `LOAD_BUS`, `DRONE_GATE`) and the **Design Notation** tables (`#sec-notation`).
- **Key talking points:**
  - Beginner mistake: collapsing an entire RV into one `OK / WARNING / CRITICAL` badge. When Starlink drops in a rainstorm, your whole rig shouldn't look "critical" — your Multi-SIM router is still alive, and your 12V house battery is fine.
  - Separate the rig into **5 independent state machines**:
    1. **`POWER`:** `SURPLUS_SOLAR → BALANCED → CONSERVE → BROWNOUT_SHED → HARD_CUTOFF` (with hysteresis so clouds don't flip relays back and forth).
    2. **`COMMS`:** `STARLINK_PRIMARY → CELL_SIM_A → CELL_SIM_B → LOCAL_SSD_QUEUE → DARK`.
    3. **`PERIMETER`:** `QUIET → TRIGGERED → RECORDING_SSD → ALERT_QUEUED`.
    4. **`LOAD_BUS`:** Priority classes (`CRITICAL`, `ESSENTIAL`, `SHEDDABLE`, `HEAVY_AUX`, `INTERLOCKED`) across all 16 relays.
    5. **`DRONE_GATE`:** `DISARMED → PREFLIGHT_READY → HUMAN_KEY_ARMED → FLIGHT_ACTIVE → FAULT_LOCKED`.
  - **Rule of Iron — `Unknown != 0`:** Click **`Cat5e Sensor Cable Unplugged`** on screen. If a cable breaks or a sensor goes silent for `> 30s`, the system **never** assumes `0 kt wind` or `12.8V`. It flags `STALE_SENSOR_UNKNOWN` and fails closed.

### Beat 3 · The Deterministic Safety Firewall & Honest Breaker Panel (`1:35 – 2:30`)
- **Visual:** Live demo on the **16-Channel Breaker Panel** (`#sec-rig`):
  1. Click **Ch 16 (Drone Launch Interlock)** with the physical key OFF → instant inline **`REFUSED: DRONE_NO_AUTO_ARM`**.
  2. Turn the physical key ON, then slide Roof Wind to `22 kt` (or toggle Rain ON) → instant **`DRONE_WEATHER_LOCK`** auto-disarm!
  3. Toggle **Ch 9 & Ch 10** (`16V Aux A` & `B`) together → **`REFUSED: MUTUAL_EXCLUSION`**.
  4. Click **`3 AM Storm + Starlink Drain`** → watch Starlink drop to protect the Pi + Multi-SIM router, and try turning off **Ch 1 (Pi + SSD)** → **`CRITICAL_NO_REMOTE_OFF`**.
- **Key talking points:**
  - Every command gets an honest 3-way acknowledgement right where you clicked: **`ACCEPTED`**, **`REFUSED`** (with exact code), or **`UNCERTAIN`** (when readback is stale). No fake green buttons, no silent failures.

### Beat 4 · Hailo-8/8L Visual + Structural Relay-Gate Mini-Factory + On-Demand AI (`2:30 – 3:35`)
- **Visual:** Show the 2-path split (`docs/RELAY-GATE-FACTORY.md` + `docs/HAILO-FACE-RECOGNITION-PATTERN.md`).
- **Key talking points:**
  - **24/7 Low-Power Vision (~2–3W):** The **Hailo-8/8L NPU** on the Pi's Dual HAT watches the Cat 5e cameras continuously. It can even do **100% local owner facial recognition** against a tiny `[30 × 512]` enrolled-owner vector slab on the 512 GB SSD — suppressing false intruder alarms when *you* walk up to your camper at night, with zero cloud biometric uploads and zero stranger indexing (and never unlocking a door alone or arming the drone!).
  - **Don't let an LLM write raw GPIO code:** Instead, when you want to wire a new sensor or camera trigger, you wake up an **on-demand coder** — either a Frontier browser chat when Starlink is up, or a small local model that actually fits in 8 GB RAM (**`Qwen2.5-Coder-3B` ~1.9 GB** or **`Qwen3-4B` ~2.5 GB**, instead of a `14B Q4` ~9 GB that thrashes swap on Windows 10 8 GB!).
  - The coder writes a single plain-English **Structural Relay Gate**:
    `GATE night_person_flood: WHEN hailo.north.person [conf >= 0.75, night == true, power >= CONSERVE] -> PULSE ch8 120s COOLDOWN 30s FAIL_CLOSED off`
  - The **Mini-Factory Compiler (`gate_factory.py`)** compiles and audits that rule BEFORE it ever touches hardware — rejecting low Hailo confidence, missing anti-chatter cooldowns (`< 5s`), drone auto-arm attempts, or critical-load shutoffs.

### Beat 5 · Fast INT8 SlabMath, Simple Sequencing & Zero-PyTorch JEPA (`3:35 – 4:25`)
- **Visual:** Scroll to the live **INT8 SlabMath Operating-Point Sweeper** + **JEPA 3h Cliff Watch** (`< 2 ms` live in browser) and mention `docs/LOAD-SEQUENCING.md`.
- **Key talking points:**
  - **SlabMath (`A_slab × B_slab` in INT8):** Instead of guessing whether to run Starlink, SIM-A, two cameras, or one camera on a cloudy afternoon, stamp all combinations into a compact INT8 slab and score Runtime Hours, Net Watts, Coverage, and Battery Stress in `< 2 ms` — right on the Pi CPU or browser, and exportable directly to `djcdevelopment/SlabMath`.
  - **Simple Load Sequencing (Zero Heavy Solvers):** A transparent 173-line Priority + Earliest-Deadline sequencer keeps total watts inside the solar + safe-battery envelope and adds `+15s` soft-start staggers so motors and 16V boost converters never spike on the same second. (CP-SAT / MILP is linked only as optional research if you ever scale to 50+ loads.)
  - **Tiny JEPA Cliff Predictor:** Trains locally on your 512 GB SSD's `transitions.jsonl` log in pure Python (zero PyTorch!) to warn hours ahead when current drain is heading for a night brownout. Strictly **advisory** — the Firewall always has final say.

### Beat 6 · Designed for 3 AM in a Rainstorm — 7-Inch Cabin Touchscreen (`4:25 – 5:00`)
- **Visual:** Click **`7" Pi Panel (800×480)`** and toggle **`Night-Camp`** dark mode in the top bar.
- **Key talking points:**
  - Good off-grid UX has to survive **three different humans**: **2 PM Fresh Builder** (wiring blueprints & prompts), **3 AM Storm Triage** (30-second glance, big `>= 48px` touch targets, dimmed backlight saving ~3W without wrecking night vision), and **3-Week Cold Return** (self-documenting JSON manifest so you never have to trace your own 40-pin ribbon cable again).
  - **Call to action:** Open the live workbench, tweak the sliders, copy a **Qwen-4B** or **Frontier** prompt from the bottom tab, and export your own `rv-rig.v1.json`. You own every wire, every rule, and every watt.

---

## Core Soundbites (Quotable Lines for Narration / Thumbnails)

1. *"AI helps you design and tune the rig at 2 PM. Deterministic code keeps your battery alive at 3 AM."*
2. *"A missing sensor is `UNKNOWN`, never `0` — a cut Cat 5e wire must never look like calm winds."*
3. *"Don't let a small coder write raw GPIO scripts. Give it a 1-line Structural Relay Gate and a deterministic Mini-Factory compiler."*
4. *"Fit the model to the machine you actually own: Hailo-8/8L (~2W) watches the cameras 24/7; Qwen2.5-Coder-3B or Qwen3-4B fits cleanly on an 8 GB Windows 10 laptop and only wakes on demand."*
5. *"SlabMath scores hundreds of power-and-comms modes in under 2 milliseconds; the Firewall still owns every relay."*

---

## On-Screen Demo Checklist (Before Recording)

- [ ] Open `https://djcdevelopment.github.io/offgrid-slab-fsm/` (or `http://127.0.0.1:8080/` locally).
- [ ] Start in **Daylight Blueprint** mode, walk through the **Sunny Camp** preset (`165W`), then jump to **3 AM Storm + Starlink Drain**.
- [ ] Trigger **3 Firewall Refusals live**: Ch 16 Drone Key OFF (`DRONE_NO_AUTO_ARM`), Ch 9+10 Mutex (`MUTUAL_EXCLUSION`), and **Cat 5e Cable Unplugged** (`STALE_SENSOR_UNKNOWN`).
- [ ] Click **`7" Pi Panel (800×480)`** + **`Night-Camp`** dark mode to show the zero-scroll cabin weather & triage display.
- [ ] End on the **AI Prompt Kit** tab showing the `< 450`-token **Qwen-4B** micro-prompts and live **`Download rv-rig.v1.json`** / **`Download SlabMath StampSpec v1`** buttons.
