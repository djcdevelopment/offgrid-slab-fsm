# Local Owner Facial Recognition on Hailo-8/8L + Slab Math

A common off-grid RV goal is simple: **"When *I* walk up to my own camper at night, don't blast an intruder alert — welcome me instead. When an *unknown* person approaches, record to the 512 GB SSD and ping my phone."**

This is a natural fit for a **Raspberry Pi 5 + Dual PCIe HAT (Hailo-8/8L NPU + 512 GB NVMe SSD)** — and it fits straight into the same **Slab Math + Structural Relay Gate + Deterministic Firewall** pipeline with **zero cloud biometric uploads**.

---

## 1. The 3-Stage Local Pipeline (100% On-Device, ~2–3W)

```text
Cat5e External Camera (RTSP)
   │
   ▼
[Stage 1 · Hailo-8/8L NPU (~2-3W, 24/7)]
   Person / Face Detector (SCRFD / YOLOv8-face)
   └─▶ Face Aligner + Embedding Model (ArcFace / MobileFaceNet -> 512-D vector)
   │
   ▼
[Stage 2 · Tiny Owner Gallery Slab (Pi CPU, <0.1 ms)]
   Enrolled owner vectors stored locally on /mnt/rv-ssd/gallery/owner_slab.json
   (15–30 crops of YOU: daylight, dusk, hat, glasses, IR night camera)
   INT8 / Cosine dot product: scores = owner_slab [30 × 512] · live_vec [512]
   │
   ▼
[Stage 3 · Structural Relay Gate + Deterministic Firewall]
   max_sim >= 0.68  ──▶ emit `hailo.north.owner_recognized`  (suppress intruder alert / warm porch light)
   max_sim <  0.55  ──▶ emit `hailo.north.unknown_person`    (record SSD + queue SIM/Starlink alert + IR light)
   0.55..0.68 band  ──▶ emit `hailo.north.ambiguous_person`  (record SSD quietly; do NOT treat as owner!)
```

Notice the **middle gray zone (`0.55..0.68`)**: instead of forcing a brittle yes/no coin flip in dusk shadows or rain, ambiguous matches stay `ambiguous_person` (fail-closed: record quietly to the local SSD, never assume it's the owner!).

---

## 2. Hard Safety & Privacy Firewall Rules

Because a 2D camera face model can be fooled by a printed photo, IR glare, hats, or poor lighting, the Deterministic Firewall enforces four hard boundaries:

1. **Convenience & Alert-Suppression Only — Never a Sole Lock or Arming Key:**
   - `hailo.north.owner_recognized` **may** suppress owner-walking-around false alerts or pulse a low-watt porch/step light.
   - `hailo.north.owner_recognized` **must never** unlock a deadbolt by itself (pair with physical key / PIN / BLE fob) and **must never** arm `ch16` (`Drone Pad Launch Interlock` stays locked behind `DRONE_NO_AUTO_ARM` + physical hardware switch).
2. **Minimum Confidence & Anti-Chatter Cooldown:**
   - Every Hailo face/person gate requires `conf >= 0.55` (recommended `0.68+` for owner recognition, `0.75+` for floodlight triggers) and `cooldown_s >= 5` (`30–60s` recommended) so moving in and out of shadows never chatters a mechanical relay.
3. **Consent-First Local Gallery (Never Index Strangers):**
   - Enroll **only yourself** (and explicitly consenting friends/family).
   - Never extract or build a persistent biometric database of passing strangers, neighbors, or hikers. Unknown-person events save only standard rolling local video clips on `/mnt/rv-ssd` (e.g., 7–14 day auto-prune) and stay completely off cloud servers.
4. **Night-Vision Reality Check:**
   - Standard color ArcFace embeddings drop sharply under black-and-white 850nm IR night illumination. Enroll **5–10 frames of yourself under your actual IR camera at night** alongside daylight frames — otherwise the gallery slab will treat you as `ambiguous_person` every night!

---

## 3. Drop-In Structural Relay Gates (`wiring-gates.v1.json` / DSL)

Paste these directly into your gate file and compile through the Mini-Factory (`gate_factory.py`):

```text
# Owner recognized at night -> warm step/camp light without firing intruder siren/alert
GATE owner_night_welcome: WHEN hailo.north.owner_recognized [conf >= 0.68, night == true, power >= CONSERVE] -> PULSE ch13 90s COOLDOWN 60s FAIL_CLOSED off

# Unknown person at night -> pulse IR/floodlight + record SSD + queue SIM/Starlink alert
GATE unknown_night_flood: WHEN hailo.north.unknown_person [conf >= 0.75, night == true, power >= CONSERVE] -> PULSE ch8 120s COOLDOWN 30s FAIL_CLOSED off
```

---

## 4. Micro-Prompt for `Qwen2.5-Coder-3B` / `Qwen3-4B` (Runs on Windows 10 8 GB or Pi 5)

```text
Write a single 1-line offgrid-slab-fsm Structural Gate DSL rule for local Hailo face recognition.
Format:
GATE <id>: WHEN <event> [conf >= <0.55..0.95>, night == <true|false>, power >= <SURPLUS_SOLAR|BALANCED|CONSERVE>] -> <ON|OFF|PULSE> ch<1..15> <seconds>s COOLDOWN <30..120>s FAIL_CLOSED off

Hard rules:
- NEVER target ch16 (drone interlock) or turn OFF ch1/ch2 (critical).
- Use `hailo.north.owner_recognized` ONLY for convenience/lighting (conf >= 0.68).
- Output ONLY the single GATE line.

My goal:
[DESCRIBE WHICH CAMERA, WHICH RELAY CHANNEL, AND DAY/NIGHT CONDITION]
```
