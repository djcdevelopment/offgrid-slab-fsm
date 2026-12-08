# Small Local AI Prompt Pack (`Qwen3-4B`, `Qwen2.5-4B`, `Llama-3.2-3B`)

You don't need cloud internet or a frontier subscription to get practical design-time help on the road. A 4-billion-parameter model running offline on a laptop—or on an optional AI/NPU slot in your Raspberry Pi's Dual PCIe HAT—works great **if you prompt it the way small models actually think**.

> **Hard Safety Boundary:** Just like Frontier models, a local 4B model works **at design, config-drafting, and log-summary time only**—never in a 24/7 polling loop flipping 12V or 16V relays. The deterministic Python firewall (`offgrid_fsm validate`) checks every edit before it touches hardware.

---

## Why Small 4B Models Need Tight Micro-Prompts

Frontier prompts ask for 16 channels, wiring physics, and 300 lines of nested JSON in one breath. A 4B model loses track halfway through: it invents field names, forgets `heavy-16v-peak`, or runs out of output tokens mid-object.

Small 4B models shine when you give them **four guardrails**:
1. **One subsystem per prompt** (one relay channel, one FSM guard, 20 log lines, or one SlabMath wheel).
2. **A fixed JSON skeleton to fill** (copy exact schema keys from `examples/rv-180w-pi-dualhat.json`—never ask a 4B model to guess keys from memory).
3. **Compact prompts (`< 450` tokens)** so attention stays sharp.
4. **Immediate deterministic validation** (`validate → paste exact error → fix → commit`).

### Recommended Inference Settings (Ollama / llama.cpp / LM Studio)

| Setting | Recommended Value | Why It Matters |
| :--- | :--- | :--- |
| **`temperature`** | **`0.2`** | Keeps JSON syntax crisp and stops invented keys. |
| **`top_p`** | **`0.9`** | Balanced without rambling. |
| **Thinking mode (`Qwen3-4B`)** | **OFF** (`enable_thinking: false` or append `/no_think`) | Prevents long hidden reasoning from clipping JSON mid-brace. If you keep thinking ON, set **`max_tokens >= 2048`**. |
| **`max_tokens`** | **`1024`** (thinking OFF) / **`2048+`** (thinking ON) | Never truncates a JSON object halfway through. |
| **Output rule** | **JSON-only skeleton fill** | Start immediately with `{` — zero prose before or after. |

---

## Micro-Prompt 1 · Add or Edit ONE Relay Channel (`1..16`)

*(~225 tokens. Matches exact `channels[*]` schema in `examples/rv-180w-pi-dualhat.json`.)*

```text
/no_think
Fill ONLY the JSON object below for ONE relay channel in my offgrid-slab-fsm.rig.v1 manifest.
Output raw JSON only. Start with `{`. No markdown, no explanations.

Rules:
- channel: integer 1..16; gpioPin: integer BCM pin (4..27)
- rail: "rail-12v-house" | "rail-16v-boost-a" | "rail-16v-boost-b"
- priority: "CRITICAL" | "ESSENTIAL" | "SHEDDABLE" | "HEAVY_AUX" | "INTERLOCKED"
- CRITICAL channels (Ch 1 Pi+Dual-HAT SSD, Ch 2 Multi-SIM router) are never remote-off (CRITICAL_NO_REMOTE_OFF).
- The 7" 800x480 touchscreen is a read-only slab display on Ch 1 that dims backlight (3.5W -> 0.5W, saving 3W); it never flips relays directly.
- Ch 9 and Ch 10 (16V aux) must include "mutexGroup": "heavy-16v-peak".
- Ch 16 (Drone Pad) must set "priority": "INTERLOCKED" and "requiresPhysicalKey": true.

Skeleton to fill:
{
  "channel": 13,
  "gpioPin": 23,
  "name": "",
  "priority": "SHEDDABLE",
  "watts": 0.0,
  "rail": "rail-12v-house",
  "defaultOn": false
}

My channel change:
[EXAMPLE: Channel 13 on GPIO 23, Spare Ribbon Weather Probe Heater, 4.0W on rail-12v-house, SHEDDABLE, defaultOn false]
```

---

## Micro-Prompt 2 · Draft ONE FSM Guard Rule

*(~255 tokens. Uses the exact 5 FSM enums and 6 refusal codes from `python/offgrid_fsm/fsm.py`.)*

```text
/no_think
Write ONE deterministic FSM transition rule for my off-grid RV.
Output raw JSON only. Start with `{`. No extra text.

Allowed fsm & states:
- POWER: SURPLUS | BALANCED | CONSERVE | BROWNOUT_SHED | HARD_CUTOFF | STALE_SENSOR_UNKNOWN
- COMMS: STARLINK_PRIMARY | CELL_SIM_A | CELL_SIM_B | LOCAL_ONLY_SILENT
- PERIMETER: QUIET | AUDIO_ALERT | CAMERA_ACTIVE | FLOODLIGHT_ENGAGED
- LOAD_BUS: ALL_NOMINAL | AUX_MUTEX_ACTIVE | SHED_NONESSENTIAL | CRITICAL_ONLY
- DRONE_GATE: LOCKED_OFF | PREFLIGHT_READY | HUMAN_KEY_ARMED | WEATHER_POWER_HOLD

Allowed refusalCode (or null):
LOW_VOLTAGE_LOCK | STALE_SENSOR_UNKNOWN | MUTUAL_EXCLUSION |
DRONE_NO_AUTO_ARM | CRITICAL_NO_REMOTE_OFF | POWER_BUDGET_EXCEEDED

Hard invariants:
- Stale ether_roof (>30s) is UNKNOWN (never 0 kt / dry) -> STALE_SENSOR_UNKNOWN.
- ether_roof feeds BOTH the 7" 800x480 cabin weather display (read-only) AND Drone wind/rain interlock.
- Never auto-arm Ch 16 without physical hardware key (DRONE_NO_AUTO_ARM).

Skeleton to fill:
{
  "fsm": "",
  "fromState": "",
  "event": "",
  "guard": "",
  "action": "",
  "toState": "",
  "refusalCode": null,
  "plainEnglish": ""
}

Rule I want:
[EXAMPLE: When POWER drops to CONSERVE, cut Ch 5 Starlink (42W) and dim 7" touchscreen backlight from 3.5W to 0.5W]
```

---

## Micro-Prompt 3 · Summarize 20 Lines of SSD `transitions.jsonl`

*(~215 tokens. Paste 15–25 lines from your 512GB NVMe SSD log to get a fast offline triage note.)*

```text
/no_think
Summarize these 20 lines of transitions.jsonl from my Raspberry Pi 512GB NVMe SSD.
Keep it under 120 words. Do NOT write code or suggest disabling safety locks.

Return exactly these 4 short bullets:
1. Top Refusals: count any LOW_VOLTAGE_LOCK, STALE_SENSOR_UNKNOWN, MUTUAL_EXCLUSION, DRONE_NO_AUTO_ARM, CRITICAL_NO_REMOTE_OFF, or POWER_BUDGET_EXCEEDED.
2. Power & Starlink: note battery voltage dips, Starlink (42W) sheds, or 7" screen backlight dim events (3.5W -> 0.5W).
3. Cat 5e Weather / Comms: note any stale ether_roof gaps or sim-a-primary / sim-b-backup failovers.
4. One Safe Next Check: one physical check or hysteresis tweak to test with `offgrid_fsm simulate`.

Log lines:
[PASTE 15-25 LINES FROM transitions.jsonl OR examples/sample-transitions.jsonl HERE]
```

---

## Micro-Prompt 4 · Fill ONE `SlabMath` Wheel or Rule (`slabmath.stamp-spec.v1`)

*(~235 tokens. Adds one operating lever—like 7" display backlight dim or camera duty—to a `StampSpec v1` JSON.)*

```text
/no_think
Fill ONE SlabMath StampSpec v1 wheel AND ONE matching weight hint for my RV rig.
Output raw JSON only. Start with `{`. No markdown or prose.

Rules:
- kind: "category" (with options[{value, label, numeric}]) OR "value_range" (with min, max, steps, unit).
- numeric values must be real watts, percent, or score numbers.
- Do NOT include Ch 16 Drone Launch Interlock (stays strictly outside SlabMath).
- Remember: 7" 800x480 touchscreen is a read-only display consumer (active_day 3.5W, camp_dim 0.5W).

Skeleton to fill:
{
  "wheel": {
    "id": "",
    "label": "",
    "kind": "category",
    "unit": "W",
    "options": [
      {"value": "", "label": "", "numeric": 0.0}
    ]
  },
  "ruleWeights": {
    "total_watts": 0.0,
    "battery_runway_score": 0.0
  }
}

Lever to model:
[EXAMPLE: 7-inch cabin weather touchscreen backlight level: active_day (3.5W) vs camp_dim (0.5W, saves 3.0W in CONSERVE and 3 AM Camp Mode)]
```

---

## The Closed-Loop Workflow: `validate → fix error → commit`

Small models occasionally miss a comma, use the wrong `priority` string, or exceed a rail's `maxWatts`. That is completely fine—**never manually guess whether the JSON is valid**. Let the deterministic Python validator catch errors in `< 50 ms`:

### Step 1 · Apply the 4B Snippet to Your Working Copy
Save your edited manifest as `my-rig.json` (keep `examples/rv-180w-pi-dualhat.json` clean as your baseline).

### Step 2 · Run the Deterministic Validator
```bash
PYTHONPATH=python python3 -m offgrid_fsm validate my-rig.json
```

### Step 3 · If Validation Fails, Run the Repair Micro-Prompt
Copy the exact error line from your terminal and feed this tiny (`< 110`-token) repair prompt right back to `Qwen-4B`:

```text
/no_think
Fix ONLY the validation error below in this JSON block.
Do not change any unrelated fields or weaken any safety lock.
Output raw valid JSON only. Start with `{`.

Exact validator error:
[PASTE EXACT 1-LINE ERROR FROM offgrid_fsm validate]

Broken JSON snippet:
[PASTE ONLY THE FAILING OBJECT]
```

### Step 4 · Simulate & Commit
Once `validate` passes with exit code `0`, verify real power/weather transitions before deploying to your Raspberry Pi:

```bash
PYTHONPATH=python python3 -m offgrid_fsm simulate my-rig.json
PYTHONPATH=python python3 -m offgrid_fsm sweep my-rig.json
git diff my-rig.json
```

If both `validate` and `simulate` pass and the `git diff` matches your real physical wiring, you are ready to commit.
