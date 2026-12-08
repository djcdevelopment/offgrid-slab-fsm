/* Off-Grid RV Rig · 5-FSM Safety Firewall, 7" Pi Panel & INT8 SlabMath Sweeper
 * Zero-dependency browser & Node.js dual-compatible module.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (typeof root !== "undefined") {
    root.OffgridRigApp = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const THEME_STORAGE_KEY = "offgrid_slab_fsm_theme";
  const BATTERY_NOMINAL_WH = 1280; // 12V 100Ah LiFePO4 nominal pack
  const BROWNOUT_CUTOFF_V = 11.7;
  const DRONE_WIND_LIMIT_KT = 18;

  const nowMs = () =>
    typeof performance !== "undefined" && typeof performance.now === "function"
      ? performance.now()
      : Date.now();

  /* =========================================================================
   * 1. Canonical 16-Channel Relay Manifest (100% parity with rv-180w-pi-dualhat.json)
   * ========================================================================= */
  const CHANNELS = [
    { id: "ch01", num: 1, name: "Pi + Dual-HAT 512GB SSD", rail: "rail-12v-house", railShort: "12V", watts: 6.5, gpio: 4, priority: "CRITICAL", group: "core", critical: true, minV: 11.1, minSoc: 0, policy: "Always-on controller & SSD" },
    { id: "ch02", num: 2, name: "Multi-SIM Cellular Router", rail: "rail-12v-house", railShort: "12V", watts: 7.5, gpio: 5, priority: "CRITICAL", group: "comms", critical: true, minV: 11.1, minSoc: 0, policy: "Critical low-watt failover" },
    { id: "ch03", num: 3, name: "Cat5e Ether Sensor Boards", rail: "rail-16v-boost-b", railShort: "16V-B", watts: 5.5, gpio: 6, priority: "ESSENTIAL", group: "core", critical: true, minV: 11.1, minSoc: 0, policy: "Always-on weather/shunt bus" },
    { id: "ch04", num: 4, name: "Microphone + Audio Trigger Amp", rail: "rail-12v-house", railShort: "12V", watts: 1.5, gpio: 12, priority: "ESSENTIAL", group: "perimeter", critical: false, minV: 11.4, minSoc: 8, policy: "1.5W audio sentry" },
    { id: "ch05", num: 5, name: "Starlink Dish Power", rail: "rail-16v-boost-a", railShort: "16V-A", watts: 42.0, gpio: 13, priority: "SHEDDABLE", group: "comms", critical: false, minV: 12.1, minSoc: 30, policy: "Sheddable · locks <12.1V / 30%" },
    { id: "ch06", num: 6, name: "External Camera — North (Cat5e)", rail: "rail-16v-boost-b", railShort: "16V-B", watts: 6.0, gpio: 16, priority: "ESSENTIAL", group: "perimeter", critical: false, minV: 11.7, minSoc: 15, policy: "Sheddable in critical reserve" },
    { id: "ch07", num: 7, name: "External Camera — South (Cat5e)", rail: "rail-16v-boost-b", railShort: "16V-B", watts: 6.0, gpio: 17, priority: "SHEDDABLE", group: "perimeter", critical: false, minV: 11.8, minSoc: 18, policy: "Sheddable below 11.8V" },
    { id: "ch08", num: 8, name: "Perimeter Floodlight / IR", rail: "rail-12v-house", railShort: "12V", watts: 14.0, gpio: 18, priority: "SHEDDABLE", group: "perimeter", critical: false, minV: 12.0, minSoc: 25, policy: "Burst security · locks <12.0V" },
    { id: "ch09", num: 9, name: "16V Aux Power Rail A", rail: "rail-16v-boost-a", railShort: "16V-A", watts: 24.0, gpio: 19, priority: "HEAVY_AUX", group: "aux_mutex", mutex: "ch10", mutexGroup: "heavy-16v-peak", critical: false, minV: 12.1, minSoc: 28, policy: "Mutex with Ch 10 (16V Aux B)" },
    { id: "ch10", num: 10, name: "16V Aux Power Rail B", rail: "rail-16v-boost-b", railShort: "16V-B", watts: 22.0, gpio: 20, priority: "HEAVY_AUX", group: "aux_mutex", mutex: "ch09", mutexGroup: "heavy-16v-peak", critical: false, minV: 12.1, minSoc: 28, policy: "Mutex with Ch 09 (16V Aux A)" },
    { id: "ch11", num: 11, name: "Cabin Vent Fan / Thermal Exhaust", rail: "rail-12v-house", railShort: "12V", watts: 9.0, gpio: 21, priority: "ESSENTIAL", group: "comfort", critical: false, minV: 12.0, minSoc: 25, policy: "Thermal exhaust · locks <12.0V" },
    { id: "ch12", num: 12, name: "Water Pump / Utility 12V", rail: "rail-12v-house", railShort: "12V", watts: 18.0, gpio: 22, priority: "SHEDDABLE", group: "comfort", critical: false, minV: 12.1, minSoc: 28, policy: "Utility burst · locks <12.1V" },
    { id: "ch13", num: 13, name: "Spare Ribbon Sensor Power A", rail: "rail-12v-house", railShort: "12V", watts: 3.0, gpio: 23, priority: "SHEDDABLE", group: "spare", critical: false, minV: 12.0, minSoc: 25, policy: "40-pin ribbon expansion A" },
    { id: "ch14", num: 14, name: "Spare Ribbon Sensor Power B", rail: "rail-12v-house", railShort: "12V", watts: 3.0, gpio: 24, priority: "SHEDDABLE", group: "spare", critical: false, minV: 12.0, minSoc: 25, policy: "40-pin ribbon expansion B" },
    { id: "ch15", num: 15, name: "Drone Battery Dock Charger", rail: "rail-16v-boost-a", railShort: "16V-A", watts: 35.0, gpio: 25, priority: "HEAVY_AUX", group: "drone", critical: false, minV: 12.3, minSoc: 45, policy: "Locks <12.3V or <45% SOC" },
    { id: "ch16", num: 16, name: "Drone Pad Launch Interlock Relay", rail: "rail-16v-boost-b", railShort: "16V-B", watts: 4.0, gpio: 26, priority: "INTERLOCKED", group: "drone", critical: false, droneInterlock: true, minV: 12.3, minSoc: 45, policy: "Physical Key + ≤18kt + Dry only" }
  ];

  const CHANNEL_BY_ID = Object.create(null);
  for (const ch of CHANNELS) CHANNEL_BY_ID[ch.id] = ch;

  /* =========================================================================
   * 2. Five Field Scenario Presets
   * ========================================================================= */
  const PRESETS = {
    sunny_camp: {
      id: "sunny_camp",
      label: "Sunny Camp · 165W",
      solarW: 165,
      batteryV: 13.4,
      batterySoc: 86,
      simA: "OK",
      simB: "OK",
      perimeterTrigger: false,
      sensorBusStale: false,
      physicalDroneKey: false,
      tempF: 71,
      windKt: 6,
      pressureHpa: 1018,
      rain: false,
      relays: {
        ch01: true, ch02: true, ch03: true, ch04: true,
        ch05: true, ch06: true, ch07: true, ch08: false,
        ch09: false, ch10: false, ch11: false, ch12: false,
        ch13: false, ch14: false, ch15: false, ch16: false
      },
      ack: {
        status: "ACCEPTED",
        code: "PRESET_SUNNY_CAMP",
        message: "Loaded Sunny Camp (165W solar, 13.4V bank). Surplus power supports Starlink and dual perimeter cameras."
      }
    },
    cloudy_day: {
      id: "cloudy_day",
      label: "Cloudy Day · 45W",
      solarW: 45,
      batteryV: 12.5,
      batterySoc: 52,
      simA: "OK",
      simB: "Weak",
      perimeterTrigger: false,
      sensorBusStale: false,
      physicalDroneKey: false,
      tempF: 58,
      windKt: 12,
      pressureHpa: 1009,
      rain: false,
      relays: {
        ch01: true, ch02: true, ch03: true, ch04: true,
        ch05: true, ch06: true, ch07: true, ch08: false,
        ch09: false, ch10: false, ch11: true, ch12: false,
        ch13: false, ch14: false, ch15: false, ch16: false
      },
      ack: {
        status: "ACCEPTED",
        code: "PRESET_CLOUDY_DAY",
        message: "Loaded Cloudy Day (45W in vs 98W load). SlabMath ranks dropping Starlink to SIM-A to turn deficit positive."
      }
    },
    storm_3am: {
      id: "storm_3am",
      label: "3 AM Storm + Starlink Drain",
      solarW: 0,
      batteryV: 11.8,
      batterySoc: 19,
      simA: "Weak",
      simB: "OK",
      perimeterTrigger: true,
      sensorBusStale: false,
      physicalDroneKey: false,
      tempF: 46,
      windKt: 26,
      pressureHpa: 994,
      rain: true,
      relays: {
        ch01: true, ch02: true, ch03: true, ch04: true,
        ch05: true, ch06: true, ch07: true, ch08: false,
        ch09: false, ch10: false, ch11: false, ch12: false,
        ch13: false, ch14: false, ch15: false, ch16: false
      },
      ack: {
        status: "ACCEPTED",
        code: "PRESET_3AM_STORM",
        message: "3 AM Storm loaded: 11.8V reserve lock, 26 kt wind + rain (Drone WX NO-GO), Starlink draining pack. Try Emergency Shed or Floodlight."
      }
    },
    cat5e_unplugged: {
      id: "cat5e_unplugged",
      label: "Cat5e Sensor Cable Unplugged",
      solarW: 95,
      batteryV: 12.8,
      batterySoc: 68,
      simA: "OK",
      simB: "OK",
      perimeterTrigger: false,
      sensorBusStale: true,
      physicalDroneKey: false,
      tempF: 62,
      windKt: 9,
      pressureHpa: 1014,
      rain: false,
      relays: {
        ch01: true, ch02: true, ch03: true, ch04: true,
        ch05: false, ch06: true, ch07: true, ch08: false,
        ch09: false, ch10: false, ch11: false, ch12: false,
        ch13: false, ch14: false, ch15: false, ch16: false
      },
      ack: {
        status: "UNCERTAIN",
        code: "STALE_SENSOR_UNKNOWN",
        message: "Cat5e telemetry >30s stale (unknown != 0). Firewall blocks all new ON loads; OFF sheds return UNCERTAIN readback."
      }
    },
    drone_preflight: {
      id: "drone_preflight",
      label: "Drone Preflight Key Test",
      solarW: 155,
      batteryV: 13.3,
      batterySoc: 84,
      simA: "OK",
      simB: "OK",
      perimeterTrigger: false,
      sensorBusStale: false,
      physicalDroneKey: true,
      tempF: 68,
      windKt: 11,
      pressureHpa: 1016,
      rain: false,
      relays: {
        ch01: true, ch02: true, ch03: true, ch04: true,
        ch05: true, ch06: true, ch07: true, ch08: false,
        ch09: false, ch10: false, ch11: false, ch12: false,
        ch13: false, ch14: false, ch15: false, ch16: false
      },
      ack: {
        status: "ACCEPTED",
        code: "PRESET_DRONE_PREFLIGHT",
        message: "Physical key TURNED, 11 kt wind, dry roof, 13.3V pack. Toggle Ch 16 to arm—or raise wind >18 kt / toggle Rain to test weather trip."
      }
    }
  };

  /* =========================================================================
   * 3. Formal 5-FSM Transition Specification Tables (Section 03)
   * ========================================================================= */
  const FSM_TABLES = {
    power: {
      title: "PowerFSM · Energy Balance & Voltage Guard",
      rows: [
        { state: "TELEMETRY_STALE", trigger: "cat5e_frame_age > 30s", guard: "[bus_age_s > 30]", action: "/ lock_new_loads(); mark_advisory_stale()", failClosed: "Treat V/SOC/Solar as UNKNOWN (never 0)" },
        { state: "CRITICAL_SHED", trigger: "shunt_sample", guard: "[V <= 11.7 || SOC <= 15%]", action: "/ cap_bus(35W); refuse_non_core_ON()", failClosed: "Preserve Ch 01, 02, 03, 04 only" },
        { state: "RESERVE_LOCK", trigger: "shunt_sample", guard: "[V < 12.1 || SOC < 30%]", action: "/ cap_bus(60W); lock_starlink_and_aux()", failClosed: "Deny Starlink, Flood, Pump, Charger" },
        { state: "CONSERVE", trigger: "shunt_sample", guard: "[V < 12.6 || net_W < -15]", action: "/ cap_bus(110W); advise_sim_failover()", failClosed: "Keep safety headroom above 11.7V" },
        { state: "NOMINAL_DRAW", trigger: "shunt_sample", guard: "[V >= 12.6 && solar < load]", action: "/ cap_bus(165W); track_discharge_rate()", failClosed: "Monitor 3h cliff trend continuously" },
        { state: "SOLAR_SURPLUS", trigger: "shunt_sample", guard: "[V >= 12.6 && solar >= load]", action: "/ cap_bus(165W); allow_full_profile()", failClosed: "Enforce 165W harness ceiling" }
      ]
    },
    comms: {
      title: "CommsFSM · Starlink, Dual-SIM & Local 512GB SSD Queue",
      rows: [
        { state: "STARLINK_ACTIVE", trigger: "ch05_on", guard: "[ch05 == ON && V >= 12.1]", action: "/ route_uplink(starlink); keep_sim_hot()", failClosed: "Drop to SIM-A/B if Power locks Ch 05" },
        { state: "CELL_SIM_A", trigger: "starlink_off", guard: "[ch02 == ON && simA == OK]", action: "/ route_uplink(sim_a); save_48W()", failClosed: "Fail over to SIM-B on carrier loss" },
        { state: "CELL_SIM_B_FAILOVER", trigger: "simA_degraded", guard: "[ch02 == ON && simA != OK && simB == OK]", action: "/ route_uplink(sim_b); log_failover()", failClosed: "Queue clips to SSD if SIM-B drops" },
        { state: "CELL_DEGRADED", trigger: "both_weak", guard: "[ch02 == ON && (simA == Weak || simB == Weak)]", action: "/ send_text_alerts_only(); spool_video()", failClosed: "Never block telemetry loop on retries" },
        { state: "LOCAL_SSD_QUEUE", trigger: "no_carrier_or_ch02_off", guard: "[uplink_none]", action: "/ ring_buffer(nvme_512gb); mark_offline()", failClosed: "Zero silent data drop; sync on return" }
      ]
    },
    perimeter: {
      title: "PerimeterFSM · Cameras, Mic Preamp & Floodlight",
      rows: [
        { state: "SENSOR_BLIND", trigger: "cat5e_stale", guard: "[bus_age_s > 30]", action: "/ raise_blind_banner(); refuse_all_clear()", failClosed: "Never report Quiet when bus is stale" },
        { state: "ALERT_RECORDING", trigger: "mic_or_motion_trip", guard: "[trigger && (cam_on || mic_on) && V >= 12.0]", action: "/ pin_nvme_clip(); allow_floodlight()", failClosed: "Save clip locally even if uplink down" },
        { state: "ALERT_LIGHT_SHED", trigger: "trip_under_low_v", guard: "[trigger && V < 12.0]", action: "/ hold_ch08_off(); record_cams_to_ssd()", failClosed: "Never brown out Pi for floodlight" },
        { state: "WATCH_DUAL_CAM", trigger: "quiet_nominal", guard: "[!trigger && ch06 && ch07]", action: "/ continuous_ring_dual_cam()", failClosed: "Drop Ch 07 first under reserve shed" },
        { state: "WATCH_SINGLE_CAM", trigger: "power_conserve", guard: "[!trigger && (ch06 ^ ch07)]", action: "/ single_cam_ring(); save_6W()", failClosed: "Keep Mic Preamp awake" },
        { state: "MIC_ONLY_LOW_POWER", trigger: "cams_shed", guard: "[!trigger && !ch06 && !ch07]", action: "/ audio_sentry_only(2W)", failClosed: "Minimum 2W sentry survives storms" }
      ]
    },
    loadBus: {
      title: "LoadBusFSM · 16-Ch Harness Ceiling & 16V Boost Mutex",
      rows: [
        { state: "FAIL_CLOSED_STALE", trigger: "cat5e_stale", guard: "[bus_age_s > 30]", action: "/ block_all_ON(); tag_OFF_UNCERTAIN()", failClosed: "Zero blind energization" },
        { state: "EMERGENCY_SHED", trigger: "shed_cmd_or_critical", guard: "[non_core_off && active_W <= 30]", action: "/ hold_core_rails(); log_shed_receipt()", failClosed: "Ch 01 & Ch 03 protected from remote off" },
        { state: "AUX_16V_A_ACTIVE", trigger: "ch09_on", guard: "[ch09 == ON && ch10 == OFF]", action: "/ lock_ch10(MUTUAL_EXCLUSION)", failClosed: "Never allow simultaneous 16V rails" },
        { state: "AUX_16V_B_ACTIVE", trigger: "ch10_on", guard: "[ch10 == ON && ch09 == OFF]", action: "/ lock_ch09(MUTUAL_EXCLUSION)", failClosed: "Never allow simultaneous 16V rails" },
        { state: "BUDGET_TIGHT", trigger: "load_near_cap", guard: "[active_W >= 0.8 * bus_cap_W]", action: "/ warn_headroom(); enforce_hard_cap()", failClosed: "Refuse over-cap with POWER_BUDGET_EXCEEDED" },
        { state: "BALANCED", trigger: "nominal_load", guard: "[active_W < 0.8 * bus_cap_W]", action: "/ allow_guarded_toggle()", failClosed: "Every write still passes firewall" }
      ]
    },
    droneGate: {
      title: "DroneGateFSM · Physical Key, Roof Weather & Power Interlock",
      rows: [
        { state: "BLOCKED_STALE_BUS", trigger: "cat5e_stale", guard: "[bus_age_s > 30]", action: "/ force_ch16_OFF(); refuse(STALE_SENSOR_UNKNOWN)", failClosed: "No weather proof ⇒ hard no-go" },
        { state: "LOCKED_KEY_OFF", trigger: "key_off_or_advisor", guard: "[!physical_key || source == advisor]", action: "/ force_ch16_OFF(); refuse(DRONE_NO_AUTO_ARM)", failClosed: "Software/AI can NEVER arm Ch 16" },
        { state: "NO_GO_WEATHER", trigger: "wind_or_rain_trip", guard: "[wind_kt > 18 || rain == ON]", action: "/ trip_ch16_OFF(); refuse(DRONE_WEATHER_LOCK)", failClosed: "Roof Cat5e board enforces ≤18 kt & dry" },
        { state: "LOCKED_LOW_POWER", trigger: "low_pack", guard: "[V < 12.3 || SOC < 45%]", action: "/ force_ch16_OFF(); refuse(LOW_VOLTAGE_LOCK)", failClosed: "Protect camp reserve over flight" },
        { state: "PREFLIGHT_PASS_WAIT_CH16", trigger: "all_gates_green", guard: "[key && wx_go && V >= 12.3 && !ch16]", action: "/ enable_manual_ch16_toggle()", failClosed: "Requires deliberate human Ch 16 tap" },
        { state: "KEY_ARMED_READY", trigger: "manual_ch16_on", guard: "[key && wx_go && V >= 12.3 && ch16]", action: "/ energize_launch_interlock(5W)", failClosed: "Auto-disarms immediately on key/wind/rain trip" }
      ]
    }
  };

  /* =========================================================================
   * 4. Copy-Paste Prompts (Qwen-4B Micro-Prompts + Frontier Prompts)
   * ========================================================================= */
  const PROMPTS = {
    qwen4b: [
      {
        id: "qwen-p1",
        title: "P1 · Single Relay Channel Patch (4B Safe)",
        meta: "~180 tokens · Bounded JSON edit · Zero schema drift",
        body: `You are editing ONE channel inside rv-rig.v1.json for a 12V/16V off-grid RV rig.
Rules:
1. Return ONLY one valid JSON object for the channel (no prose, no markdown outside JSON).
2. Keep keys exact: id, num, name, rail, watts, gpio, group, critical, minV, minSoc, mutex.
3. Never set critical:false on ch01 (Pi+SSD) or ch03 (Cat5e bus).
4. Never remove mutex pairing between ch09 and ch10.

Task: Add or update channel ch13 for a 12V 10W awning LED strip that locks out below 12.0V or 25% SOC. Output JSON only.`
      },
      {
        id: "qwen-p2",
        title: "P2 · Single-FSM Guard Audit (4B Safe)",
        meta: "~190 tokens · Checks one FSM at a time",
        body: `Audit ONLY DroneGateFSM against these 4 hard invariants:
A. Cat5e bus age > 30s -> must return BLOCKED_STALE_BUS and force Ch 16 OFF.
B. physicalDroneKey == false -> must return LOCKED_KEY_OFF (code DRONE_NO_AUTO_ARM).
C. windKt > 18 OR rain == true -> must return NO_GO_WEATHER (code DRONE_WEATHER_LOCK).
D. Battery < 12.3V OR SOC < 45% -> must return LOCKED_LOW_POWER.

Given the pasted transition snippet below, reply in <= 6 bullet lines listing ONLY missing guards or say "PASS: all 4 guards present".
[PASTE DRONE_GATE SNIPPET HERE]`
      },
      {
        id: "qwen-p3",
        title: "P3 · SlabMath Weight Nudge (4B Safe)",
        meta: "~170 tokens · Safe numeric diff",
        body: `You are tuning ONE rule inside slabmath.stamp-spec.v1.json ("mission_score").
Constraints:
- Do NOT change schemaVersion, wheels, or primaryObjectives.
- Do NOT add any relay write action (SlabMath is advisory only).
- Adjust ONLY the weights map so "uplink=sim_a" beats "uplink=starlink" whenever solarW < 60W.
Return ONLY the updated "weights" JSON object.`
      },
      {
        id: "qwen-p4",
        title: "P4 · 3 AM Refusal Log → Morning Checklist (4B Safe)",
        meta: "~160 tokens · Plain English camp debrief",
        body: `Convert these raw firewall audit lines into a 4-bullet morning camp checklist for a tired RV owner.
Format:
- What tripped (plain English, no stack traces)
- Which physical wire, key, or breaker to inspect first
- Whether battery voltage recovered above 12.6V
- One action to test before dark

Raw audit lines:
[PASTE 3-6 LINES FROM RECENT FIREWALL DECISIONS HERE]`
      }
    ],
    frontier: [
      {
        id: "frontier-f1",
        title: "F1 · Off-Grid Rig Interviewer → Complete v1 Spec Pair",
        meta: "For Claude / Gemini / GPT · Outputs rv-rig.v1.json + slabmath.stamp-spec.v1.json",
        body: `Act as an off-grid electrical & embedded systems field engineer. Interview me in at most 6 short, plain-English questions to capture my exact RV, boat, or cabin setup:
1. Solar panel rating (W), battery chemistry/capacity (Ah/V), and brownout cutoff voltage.
2. Compute controller (Raspberry Pi / mini-PC), local storage, and cabin display (e.g., 7" 800x480 wall panel).
3. All relay-switched loads (up to 16 channels) with approximate watts, rail voltage, and any mutually exclusive pairs.
4. Comms hierarchy (Starlink, dual-SIM cellular, LoRa, local SSD queue).
5. Weather / perimeter sensors (Cat5e, I2C, shunt) and stale-bus fail-closed timeout.
6. Any hardware-keyed interlocks (drone pad, inverter, heater) that software/AI must NEVER auto-energize.

After I answer, output:
(a) A complete rv-rig.v1.json manifest with explicit firewall policies and refusal codes.
(b) A matching slabmath.stamp-spec.v1.json (precision: "int8", valid against StampSpec v1) that sweeps operating profiles strictly as an advisory layer.
(c) A 5-FSM orthogonal state table proving no single green badge hides low voltage, stale telemetry, or weather locks.`
      },
      {
        id: "frontier-f2",
        title: "F2 · Wiring, Ribbon Pinout & Fail-Closed Interlock Auditor",
        meta: "For Claude / Gemini / GPT · Pre-crimp hardware & software safety review",
        body: `Audit my off-grid 180W RV Raspberry Pi Dual-HAT + 16-channel relay + Cat5e weather bus design before I crimp cables. Check these 6 failure modes ruthlessly and flag every gap:
1. Active-LOW vs Active-HIGH relay boot glitch: if the Pi reboots at 3 AM, do Ch 01 (Pi) or Ch 16 (Drone Launch) momentarily chatter? Specify NC vs NO relay wiring.
2. Dual 16V boost mutex (Ch 09 / Ch 10): beyond software MUTUAL_EXCLUSION, recommend an electromechanical SPDT relay interlock so a stuck MOSFET cannot energize both rails.
3. Series hardware keyswitch on Ch 16: verify the physical key interrupts coil power in series with the GPIO optocoupler, and verify Roof Weather (Wind > 18 kt or Rain ON) trips Ch 16 OFF deterministically.
4. Cat5e cable unplug / brownout: confirm unknown != 0 (no default-zero sensor parsing) and verify stale >30s blocks all ON commands while flagging OFF sheds as UNCERTAIN readback.
5. 7-inch 800x480 touchscreen glare & night power: confirm 3 AM dimmer polarity and zero-scroll emergency shed reachability.
6. Probabilistic vs Deterministic boundary: confirm SlabMath/JEPA outputs can ONLY propose profiles to the firewall API and never touch GPIO directly.

Here is my current rv-rig.v1.json:
[PASTE EXPORTED rv-rig.v1.json HERE]`
      }
    ]
  };

  /* =========================================================================
   * 5. Pure Physics, 5 Orthogonal FSMs & Deterministic Safety Firewall
   * ========================================================================= */
  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  function roundHalfAway(x) {
    return x >= 0 ? Math.floor(x + 0.5) : -Math.floor(-x + 0.5);
  }

  function fToC(tempF) {
    return ((tempF - 32) * 5) / 9;
  }

  function createInitialState(presetId) {
    const p = PRESETS[presetId] || PRESETS.sunny_camp;
    return {
      activePreset: p.id,
      solarW: p.solarW,
      batteryV: p.batteryV,
      batterySoc: p.batterySoc,
      simA: p.simA,
      simB: p.simB,
      perimeterTrigger: p.perimeterTrigger,
      sensorBusStale: p.sensorBusStale,
      physicalDroneKey: p.physicalDroneKey,
      tempF: p.tempF,
      windKt: p.windKt,
      pressureHpa: p.pressureHpa,
      rain: p.rain,
      relays: Object.assign({}, p.relays),
      lastAck: Object.assign({}, p.ack, { time: "00:00" }),
      auditLog: [],
      selectedFsmTab: "power",
      selectedKitTab: "qwen4b",
      triageMode: false,
      piPanelMode: false
    };
  }

  function computeActiveWatts(relays) {
    let watts = 0;
    let onCount = 0;
    for (const ch of CHANNELS) {
      if (relays[ch.id]) {
        watts += ch.watts;
        onCount += 1;
      }
    }
    return { watts: Number(watts.toFixed(1)), onCount };
  }

  function getBusBudgetWatts(state) {
    if (state.sensorBusStale) return 35;
    if (state.batteryV <= BROWNOUT_CUTOFF_V || state.batterySoc <= 15) return 35;
    if (state.batteryV < 12.1 || state.batterySoc < 30) return 60;
    if (state.batteryV < 12.6) return 110;
    return 165;
  }

  function isDroneWeatherGo(state) {
    return !state.sensorBusStale && state.windKt <= DRONE_WIND_LIMIT_KT && !state.rain;
  }

  function computeEnergyMetrics(state) {
    const { watts: activeLoadW, onCount } = computeActiveWatts(state.relays);
    const netWatts = Number((state.solarW - activeLoadW).toFixed(1));
    const socFrac = clamp((state.batterySoc - 12) / 88, 0, 1);
    const vFrac = clamp((state.batteryV - BROWNOUT_CUTOFF_V) / (13.2 - BROWNOUT_CUTOFF_V), 0, 1);
    const usableWh = Math.round(BATTERY_NOMINAL_WH * Math.min(socFrac, vFrac * 1.15));

    let hoursToBrownout = 72;
    let surplus = false;
    if (netWatts >= 0 && state.batteryV > BROWNOUT_CUTOFF_V) {
      surplus = true;
      hoursToBrownout = 72;
    } else if (netWatts >= 0) {
      hoursToBrownout = 0.5;
    } else {
      hoursToBrownout = clamp(usableWh / Math.abs(netWatts), 0, 72);
    }

    // JEPA 3-hour brownout cliff risk (advisory estimator only)
    let cliffRiskPct;
    if (state.sensorBusStale) {
      cliffRiskPct = null; // unknown != 0
    } else {
      let risk = 4;
      if (netWatts < 0) {
        if (hoursToBrownout <= 1.0) risk = 94;
        else if (hoursToBrownout <= 3.0) risk = 68 + (3.0 - hoursToBrownout) * 12;
        else if (hoursToBrownout <= 6.0) risk = 28 + (6.0 - hoursToBrownout) * 13;
        else if (hoursToBrownout <= 12.0) risk = 10 + (12.0 - hoursToBrownout) * 3;
        else risk = 8;
      } else {
        risk = state.batteryV < 12.1 ? 26 : state.batteryV < 12.5 ? 11 : 4;
      }
      if (state.batteryV <= 11.8) risk += 15;
      if (state.rain) risk += 12;
      if (state.windKt > DRONE_WIND_LIMIT_KT) risk += 5;
      cliffRiskPct = clamp(Math.round(risk), 1, 99);
    }

    return {
      activeLoadW,
      onCount,
      netWatts,
      usableWh,
      hoursToBrownout: Number(hoursToBrownout.toFixed(1)),
      surplus,
      busBudgetW: getBusBudgetWatts(state),
      cliffRiskPct
    };
  }

  function evaluateFsms(state) {
    const energy = computeEnergyMetrics(state);
    const relays = state.relays;

    // 1. POWER FSM
    let power;
    if (state.sensorBusStale) {
      power = { state: "TELEMETRY_STALE", tone: "danger", tag: "STALE", detail: "Cat5e bus >30s old · unknown ≠ 0" };
    } else if (state.batteryV <= BROWNOUT_CUTOFF_V || state.batterySoc <= 15) {
      power = { state: "CRITICAL_SHED", tone: "danger", tag: "CRITICAL", detail: `${state.batteryV.toFixed(1)}V · ${state.batterySoc}% · core cap 35W` };
    } else if (state.batteryV < 12.1 || state.batterySoc < 30) {
      power = { state: "RESERVE_LOCK", tone: "warn", tag: "RESERVE", detail: `${state.batteryV.toFixed(1)}V · ${state.batterySoc}% · high-draw locked` };
    } else if (state.batteryV < 12.6 || energy.netWatts < -15) {
      power = { state: "CONSERVE", tone: "warn", tag: "CONSERVE", detail: `Net ${energy.netWatts >= 0 ? "+" : ""}${energy.netWatts}W · cap ${energy.busBudgetW}W` };
    } else if (energy.netWatts >= 0) {
      power = { state: "SOLAR_SURPLUS", tone: "safe", tag: "SURPLUS", detail: `+${energy.netWatts}W net · ${state.batteryV.toFixed(1)}V` };
    } else {
      power = { state: "NOMINAL_DRAW", tone: "safe", tag: "NOMINAL", detail: `${energy.netWatts}W net · ${energy.hoursToBrownout}h est` };
    }

    // 2. COMMS FSM
    let comms;
    if (relays.ch05 && !state.sensorBusStale && state.batteryV >= 12.1) {
      comms = { state: "STARLINK_ACTIVE", tone: "comms", tag: "42W", detail: `Starlink ON · SIM-A ${state.simA} / B ${state.simB}` };
    } else if (relays.ch05 && (state.batteryV < 12.1 || state.sensorBusStale)) {
      comms = { state: "STARLINK_ACTIVE", tone: "warn", tag: "SHED REC", detail: "Starlink draining low/stale bank · shed to SIM" };
    } else if (relays.ch02 && state.simA === "OK") {
      comms = { state: "CELL_SIM_A", tone: "safe", tag: "7.5W", detail: `Multi-SIM on SIM-A · SIM-B ${state.simB}` };
    } else if (relays.ch02 && state.simB === "OK") {
      comms = { state: "CELL_SIM_B_FAILOVER", tone: "comms", tag: "FAILOVER", detail: `SIM-A ${state.simA} → failed over to SIM-B` };
    } else if (relays.ch02 && (state.simA === "Weak" || state.simB === "Weak")) {
      comms = { state: "CELL_DEGRADED", tone: "warn", tag: "WEAK", detail: "Weak cell signal · video spooled to SSD" };
    } else {
      comms = { state: "LOCAL_SSD_QUEUE", tone: "warn", tag: "OFFLINE", detail: "512GB Dual-HAT SSD local ring buffer" };
    }

    // 3. PERIMETER FSM
    let perimeter;
    const camCount = (relays.ch06 ? 1 : 0) + (relays.ch07 ? 1 : 0);
    if (state.sensorBusStale) {
      perimeter = { state: "SENSOR_BLIND", tone: "danger", tag: "BLIND", detail: "Cat5e mic/weather stale · cannot verify clear" };
    } else if (state.perimeterTrigger && state.batteryV < 12.0) {
      perimeter = { state: "ALERT_LIGHT_SHED", tone: "warn", tag: "ALERT", detail: "Trigger active · flood held off (<12.0V), SSD rec" };
    } else if (state.perimeterTrigger) {
      perimeter = { state: "ALERT_RECORDING", tone: "danger", tag: "TRIGGER", detail: `Motion/Mic trip · ${camCount} cam(s) + SSD pinned` };
    } else if (camCount === 2) {
      perimeter = { state: "WATCH_DUAL_CAM", tone: "safe", tag: "DUAL CAM", detail: "Quiet · North + South cams + mic active" };
    } else if (camCount === 1) {
      perimeter = { state: "WATCH_SINGLE_CAM", tone: "safe", tag: "1 CAM", detail: "Quiet · 1 camera + mic power-save watch" };
    } else {
      perimeter = { state: "MIC_ONLY_LOW_POWER", tone: "comms", tag: "2W MIC", detail: relays.ch04 ? "Cams shed · 2W mic sentry listening" : "Cams & mic OFF" };
    }

    // 4. LOAD_BUS FSM
    let loadBus;
    if (state.sensorBusStale) {
      loadBus = { state: "FAIL_CLOSED_STALE", tone: "danger", tag: "LOCKED", detail: "New ON loads blocked until Cat5e heals" };
    } else if (energy.activeLoadW <= 30 && !relays.ch05 && !relays.ch08 && !relays.ch11 && !relays.ch12 && !relays.ch15) {
      loadBus = { state: "EMERGENCY_SHED", tone: "comms", tag: "SHED", detail: `${energy.activeLoadW}W core survival load` };
    } else if (relays.ch09) {
      loadBus = { state: "AUX_16V_A_ACTIVE", tone: "comms", tag: "16V MUTEX", detail: "Ch 09 ON · Ch 10 locked by mutual exclusion" };
    } else if (relays.ch10) {
      loadBus = { state: "AUX_16V_B_ACTIVE", tone: "comms", tag: "16V MUTEX", detail: "Ch 10 ON · Ch 09 locked by mutual exclusion" };
    } else if (energy.activeLoadW >= Math.round(energy.busBudgetW * 0.8)) {
      loadBus = { state: "BUDGET_TIGHT", tone: "warn", tag: "TIGHT", detail: `${energy.activeLoadW}W of ${energy.busBudgetW}W active ceiling` };
    } else {
      loadBus = { state: "BALANCED", tone: "safe", tag: "OK", detail: `${energy.activeLoadW}W / ${energy.busBudgetW}W · ${energy.onCount}/16 ON` };
    }

    // 5. DRONE_GATE FSM (Key + Roof Weather Wind<=18kt & Dry + Power + Fresh Bus)
    let droneGate;
    const wxBad = state.windKt > DRONE_WIND_LIMIT_KT || state.rain;
    const wxReason =
      state.rain && state.windKt > DRONE_WIND_LIMIT_KT
        ? `Rain + ${state.windKt} kt (>18)`
        : state.rain
          ? "Roof rain active"
          : `${state.windKt} kt (>18 kt limit)`;

    if (state.sensorBusStale) {
      droneGate = { state: "BLOCKED_STALE_BUS", tone: "danger", tag: "STALE", detail: "No live weather/bus proof · launch locked" };
    } else if (!state.physicalDroneKey) {
      droneGate = {
        state: "LOCKED_KEY_OFF",
        tone: wxBad ? "danger" : "comms",
        tag: "KEY OFF",
        detail: wxBad ? `Key OFF · also WX NO-GO (${wxReason})` : "Physical key OFF · software cannot arm"
      };
    } else if (wxBad) {
      droneGate = { state: "NO_GO_WEATHER", tone: "danger", tag: "WX LOCK", detail: `Key turned, blocked by weather: ${wxReason}` };
    } else if (state.batteryV < 12.3 || state.batterySoc < 45) {
      droneGate = { state: "LOCKED_LOW_POWER", tone: "warn", tag: "LOW V", detail: `Pack ${state.batteryV.toFixed(1)}V / ${state.batterySoc}% (<12.3V / 45%)` };
    } else if (relays.ch16) {
      droneGate = { state: "KEY_ARMED_READY", tone: "safe", tag: "ARMED", detail: `Key + WX GO (${state.windKt} kt dry) + Ch 16 ON` };
    } else {
      droneGate = { state: "PREFLIGHT_PASS_WAIT_CH16", tone: "safe", tag: "PREFLIGHT", detail: `Key + WX GO (${state.windKt} kt dry) · ready for Ch 16` };
    }

    return { power, comms, perimeter, loadBus, droneGate, energy };
  }

  /**
   * Deterministic Safety Firewall — sole write authority over all 16 relays.
   * Returns honest 3-way Command Ack: ACCEPTED | REFUSED | UNCERTAIN.
   */
  function requestRelayChange(state, channelId, desiredOn, options) {
    const opts = options || {};
    const source = opts.source || "operator"; // "operator" | "advisor" | "interlock"
    const ch = CHANNEL_BY_ID[channelId];
    const stamp = formatNowShort();

    if (!ch) {
      return recordAck(state, {
        status: "REFUSED",
        code: "UNKNOWN_CHANNEL",
        channelId,
        message: `Unknown relay channel "${channelId}".`,
        time: stamp
      });
    }

    const currentlyOn = Boolean(state.relays[channelId]);
    const targetOn = Boolean(desiredOn);

    // 1. Critical remote-off protection (Ch 01 Pi+SSD, Ch 03 Cat5e Ether Bus)
    if (!targetOn && ch.critical) {
      return recordAck(state, {
        status: "REFUSED",
        code: "CRITICAL_NO_REMOTE_OFF",
        channelId,
        message: `Ch ${pad2(ch.num)} (${ch.name}) is a critical core rail and cannot be switched OFF remotely.`,
        time: stamp
      });
    }

    // 2. If turning OFF a non-critical relay:
    if (!targetOn) {
      state.relays[channelId] = false;
      if (state.sensorBusStale) {
        // Honest UNCERTAIN write ack when telemetry feedback bus is stale >30s
        return recordAck(state, {
          status: "UNCERTAIN",
          code: "STALE_READBACK_VERIFY_LED",
          channelId,
          message: `Ch ${pad2(ch.num)} (${ch.name}) GPIO driven OFF, but Cat5e current readback is stale (>30s). Check relay LED; do not auto-retry blindly.`,
          time: stamp
        });
      }
      return recordAck(state, {
        status: "ACCEPTED",
        code: currentlyOn ? "RELAY_OFF_OK" : "RELAY_ALREADY_OFF",
        channelId,
        message: `Ch ${pad2(ch.num)} (${ch.name}) switched OFF (−${currentlyOn ? ch.watts : 0}W).`,
        time: stamp
      });
    }

    // --- Turning ON checks (strict deterministic guard order) ---

    // 3. Stale Cat5e telemetry -> fail closed (unknown != 0)
    if (state.sensorBusStale) {
      return recordAck(state, {
        status: "REFUSED",
        code: "STALE_SENSOR_UNKNOWN",
        channelId,
        message: `Cannot turn ON Ch ${pad2(ch.num)} (${ch.name}): Cat5e sensor bus is stale (>30s). Unknown telemetry is never treated as safe zero.`,
        time: stamp
      });
    }

    // 4. Drone Launch Interlock (Ch 16): physical key + never AI/advisor + roof weather
    if (ch.droneInterlock) {
      if (source === "advisor" || !state.physicalDroneKey) {
        return recordAck(state, {
          status: "REFUSED",
          code: "DRONE_NO_AUTO_ARM",
          channelId,
          message:
            source === "advisor"
              ? "Advisory software / SlabMath is permanently prohibited from arming Ch 16 (Drone Launch Interlock)."
              : "Ch 16 (Drone Launch Interlock) refused: Physical Drone Arming Key is OFF. Turn physical keyswitch first.",
          time: stamp
        });
      }
      if (state.windKt > DRONE_WIND_LIMIT_KT || state.rain) {
        const why =
          state.rain && state.windKt > DRONE_WIND_LIMIT_KT
            ? `Roof rain active and wind ${state.windKt} kt (> ${DRONE_WIND_LIMIT_KT} kt limit)`
            : state.rain
              ? "Roof rain sensor is ON"
              : `Roof wind ${state.windKt} kt exceeds ${DRONE_WIND_LIMIT_KT} kt preflight limit`;
        return recordAck(state, {
          status: "REFUSED",
          code: "DRONE_WEATHER_LOCK",
          channelId,
          message: `Ch 16 (Drone Launch Interlock) refused by Cat5e Roof Weather interlock: ${why}.`,
          time: stamp
        });
      }
    }

    // 5. Mutual Exclusion (Ch 09 <-> Ch 10 dual 16V boost rails)
    if (ch.mutex && state.relays[ch.mutex]) {
      const other = CHANNEL_BY_ID[ch.mutex];
      return recordAck(state, {
        status: "REFUSED",
        code: "MUTUAL_EXCLUSION",
        channelId,
        message: `Ch ${pad2(ch.num)} (${ch.name}) refused: mutually exclusive Ch ${pad2(other.num)} (${other.name}) is currently ON. Turn Ch ${pad2(other.num)} OFF first.`,
        time: stamp
      });
    }

    // 6. Low-Voltage / Low-SOC safety lock
    if (state.batteryV < ch.minV || state.batterySoc < ch.minSoc) {
      return recordAck(state, {
        status: "REFUSED",
        code: "LOW_VOLTAGE_LOCK",
        channelId,
        message: `Ch ${pad2(ch.num)} (${ch.name}) locked at ${state.batteryV.toFixed(1)}V / ${state.batterySoc}% SOC (requires ≥${ch.minV.toFixed(1)}V and ≥${ch.minSoc}% SOC).`,
        time: stamp
      });
    }

    // 7. Continuous Harness Power Budget Ceiling
    const { watts: currentW } = computeActiveWatts(state.relays);
    const projectedW = currentlyOn ? currentW : currentW + ch.watts;
    const budgetW = getBusBudgetWatts(state);
    if (projectedW > budgetW) {
      return recordAck(state, {
        status: "REFUSED",
        code: "POWER_BUDGET_EXCEEDED",
        channelId,
        message: `Ch ${pad2(ch.num)} (+${ch.watts}W → ${projectedW}W) exceeds active ${budgetW}W bus budget at ${state.batteryV.toFixed(1)}V. Shed another load first.`,
        time: stamp
      });
    }

    // All guards passed!
    state.relays[channelId] = true;
    return recordAck(state, {
      status: "ACCEPTED",
      code: "RELAY_ON_OK",
      channelId,
      message: `Ch ${pad2(ch.num)} (${ch.name}) energized (+${currentlyOn ? 0 : ch.watts}W → ${projectedW}W active).`,
      time: stamp
    });
  }

  /**
   * Enforce passive physical safety interlocks whenever environmental state changes
   * (e.g., key turned OFF, wind spikes >18 kt, rain turns ON, or Cat5e bus drops stale).
   */
  function enforceHardwareInterlocks(state) {
    if (!state.relays.ch16) return null;
    if (state.sensorBusStale) {
      state.relays.ch16 = false;
      return recordAck(state, {
        status: "UNCERTAIN",
        code: "STALE_SENSOR_UNKNOWN",
        channelId: "ch16",
        message: "Ch 16 (Drone Launch Interlock) auto-tripped OFF because Cat5e bus went stale (>30s). Verify pad LED physically.",
        time: formatNowShort()
      });
    }
    if (!state.physicalDroneKey) {
      state.relays.ch16 = false;
      return recordAck(state, {
        status: "ACCEPTED",
        code: "DRONE_NO_AUTO_ARM",
        channelId: "ch16",
        message: "Physical Drone Arming Key turned OFF — Ch 16 launch interlock immediately disarmed.",
        time: formatNowShort()
      });
    }
    if (state.windKt > DRONE_WIND_LIMIT_KT || state.rain) {
      state.relays.ch16 = false;
      const why = state.rain ? "Roof rain active" : `Wind ${state.windKt} kt > ${DRONE_WIND_LIMIT_KT} kt`;
      return recordAck(state, {
        status: "REFUSED",
        code: "DRONE_WEATHER_LOCK",
        channelId: "ch16",
        message: `Drone weather interlock tripped Ch 16 OFF immediately (${why}).`,
        time: formatNowShort()
      });
    }
    if (state.batteryV < 12.3 || state.batterySoc < 45) {
      state.relays.ch16 = false;
      return recordAck(state, {
        status: "REFUSED",
        code: "LOW_VOLTAGE_LOCK",
        channelId: "ch16",
        message: `Pack fell to ${state.batteryV.toFixed(1)}V / ${state.batterySoc}% — Ch 16 launch interlock auto-disarmed.`,
        time: formatNowShort()
      });
    }
    return null;
  }

  function applyEmergencyShed(state) {
    // Shed everything except Ch 01 (Pi+SSD), Ch 02 (Multi-SIM), Ch 03 (Cat5e), Ch 04 (Mic Preamp)
    const keepIds = new Set(["ch01", "ch02", "ch03", "ch04"]);
    let shedCount = 0;
    let wattsSaved = 0;
    let uncertainCount = 0;

    for (const ch of CHANNELS) {
      if (!keepIds.has(ch.id) && state.relays[ch.id]) {
        const res = requestRelayChange(state, ch.id, false, { source: "operator", silent: true });
        shedCount += 1;
        wattsSaved += ch.watts;
        if (res.status === "UNCERTAIN") uncertainCount += 1;
      }
    }

    const { watts: afterW } = computeActiveWatts(state.relays);
    const ack = {
      status: uncertainCount > 0 ? "UNCERTAIN" : "ACCEPTED",
      code: uncertainCount > 0 ? "SHED_UNCERTAIN_READBACK" : "EMERGENCY_SHED_COMPLETE",
      channelId: "bus",
      message:
        shedCount === 0
          ? `Already in core survival posture (${afterW}W active on Pi, Cat5e, Multi-SIM & Mic).`
          : uncertainCount > 0
            ? `Shed ${shedCount} load(s) (−${wattsSaved}W → ${afterW}W est.), but Cat5e bus is stale (>30s): verify breaker LEDs physically.`
            : `Emergency Shed dropped ${shedCount} load(s) (−${wattsSaved}W → ${afterW}W active). Core Pi, Cat5e, SIM & Mic protected.`,
      time: formatNowShort()
    };
    return recordAck(state, ack);
  }

  function recordAck(state, ack) {
    state.lastAck = ack;
    if (!ack._skipLog) {
      state.auditLog.unshift({
        time: ack.time,
        status: ack.status,
        code: ack.code,
        message: ack.message
      });
      if (state.auditLog.length > 8) state.auditLog.length = 8;
    }
    return ack;
  }

  function pad2(n) {
    return String(n).padStart(2, "0");
  }

  function formatNowShort() {
    const d = new Date();
    return `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
  }

  /* =========================================================================
   * 6. Real In-Browser INT8 SlabMath Engine (StampSpec v1 + round_half_away)
   * ========================================================================= */
  function buildSlabMathSpec(state) {
    const energy = computeEnergyMetrics(state);
    const busCap = energy.busBudgetW;
    const starlinkAllowed = !state.sensorBusStale && state.batteryV >= 12.1 && state.batterySoc >= 30;
    const simAOk = state.simA === "OK";
    const simBOk = state.simB === "OK";
    const floodAllowed = !state.sensorBusStale && state.batteryV >= 12.0 && state.batterySoc >= 25;
    const auxAllowed = !state.sensorBusStale && state.batteryV >= 12.1 && state.batterySoc >= 28;
    const fanAllowed = !state.sensorBusStale && state.batteryV >= 12.0 && state.batterySoc >= 25;
    const droneChargeAllowed = !state.sensorBusStale && state.batteryV >= 12.3 && state.batterySoc >= 45;

    // Mission utility weights conditioned strictly on live rig state
    const uStarlink = starlinkAllowed ? (state.solarW >= 95 ? 46 : 24) : -85;
    const uSimA = simAOk ? 36 : state.simA === "Weak" ? 14 : -75;
    const uSimB = simBOk ? (simAOk ? 30 : 38) : state.simB === "Weak" ? 12 : -75;
    const uLocal = !simAOk && !simBOk && !starlinkAllowed ? 26 : 6;

    const uFlood = state.perimeterTrigger ? (floodAllowed ? 38 : -60) : 8;
    const uDualCam = state.perimeterTrigger ? 34 : 26;
    const uSingleCam = state.perimeterTrigger ? 18 : 20;
    const uMicOnly = state.perimeterTrigger ? 4 : 10;

    const uFanPump = auxAllowed && state.solarW >= 110 ? 18 : -40;
    const uAux16A = auxAllowed && state.solarW >= 80 ? 14 : -25;
    const uFan = fanAllowed ? (state.tempF >= 76 ? 18 : 9) : -35;
    const uEssential = 12;

    const uDroneCharge = droneChargeAllowed && state.solarW >= 110 && !state.rain ? 16 : droneChargeAllowed ? 4 : -50;
    const uSpare = fanAllowed && state.solarW >= 90 ? 6 : -10;
    const uChargeOff = 8;

    // Base cliff risk bias calibrated to pack voltage, SOC, and weather
    const baseRiskBias =
      Math.max(0, (12.8 - state.batteryV) * 42) +
      Math.max(0, (65 - state.batterySoc) * 0.55) +
      (state.rain ? 14 : 0) +
      (state.windKt > DRONE_WIND_LIMIT_KT ? 6 : 0) +
      10;

    const solarCreditPerPct = -(state.solarW / 100.0) * 0.42;

    return {
      schemaVersion: "slabmath.stamp-spec.v1",
      id: "rv-180w-offgrid-operating-points",
      title: "Off-Grid 180W RV Operating-Point Sweep (Advisory Only)",
      description:
        "Symmetric INT8 SlabMath sweep across uplink, camera duty, cabin loads, drone charger, and 3h solar retention. Advisory only: Deterministic Safety Firewall owns all 16 GPIO relays and never auto-arms Ch 16.",
      precision: "int8",
      maxPermutations: 1024,
      primaryObjectives: ["mission_score", "cliff_risk_pct"],
      wheels: [
        {
          id: "uplink",
          label: "Comms Uplink",
          kind: "category",
          options: [
            { value: "starlink", label: "Starlink + SIM Hot (49.5W)", numeric: 49.5 },
            { value: "sim_a", label: "Multi-SIM · SIM-A (7.5W)", numeric: 7.5 },
            { value: "sim_b", label: "Multi-SIM · SIM-B (7.5W)", numeric: 7.5 },
            { value: "local_ssd", label: "Local 512GB SSD Queue (0W)", numeric: 0 }
          ]
        },
        {
          id: "camera_duty",
          label: "Perimeter Duty",
          kind: "category",
          options: [
            { value: "dual_cam_flood", label: "Dual Cams + Flood (26W)", numeric: 26 },
            { value: "dual_cam", label: "Dual Cams N+S (12W)", numeric: 12 },
            { value: "single_cam", label: "North Cam Only (6W)", numeric: 6 },
            { value: "mic_only", label: "Mic Preamp Only (0W)", numeric: 0 }
          ]
        },
        {
          id: "cabin_loads",
          label: "Cabin & 16V Aux",
          kind: "category",
          options: [
            { value: "fan_and_pump", label: "Fan + Water Pump (27W)", numeric: 27 },
            { value: "aux_16v_a", label: "16V Boost Aux A (24W)", numeric: 24 },
            { value: "cabin_fan", label: "Cabin Fan Only (9W)", numeric: 9 },
            { value: "essential_only", label: "Shed Cabin Aux (0W)", numeric: 0 }
          ]
        },
        {
          id: "drone_charger",
          label: "Drone Charger (Ch 15)",
          kind: "category",
          options: [
            { value: "charge_on", label: "Drone Charger ON (35W)", numeric: 35 },
            { value: "spare_8w", label: "Spare Ribbon A (3W)", numeric: 3 },
            { value: "off", label: "Charger OFF (0W)", numeric: 0 }
          ]
        },
        {
          id: "solar_retention_pct",
          label: "3h Solar Retention (%)",
          kind: "value_range",
          min: 40,
          max: 100,
          steps: 3,
          unit: "%"
        }
      ],
      derivedFeatures: [],
      rules: [
        {
          id: "mission_score",
          label: "Camp Mission Utility",
          unit: "pts",
          goal: "maximize",
          bias: 12.0,
          weights: {
            "uplink=starlink": uStarlink,
            "uplink=sim_a": uSimA,
            "uplink=sim_b": uSimB,
            "uplink=local_ssd": uLocal,
            "camera_duty=dual_cam_flood": uFlood,
            "camera_duty=dual_cam": uDualCam,
            "camera_duty=single_cam": uSingleCam,
            "camera_duty=mic_only": uMicOnly,
            "cabin_loads=fan_and_pump": uFanPump,
            "cabin_loads=aux_16v_a": uAux16A,
            "cabin_loads=cabin_fan": uFan,
            "cabin_loads=essential_only": uEssential,
            "drone_charger=charge_on": uDroneCharge,
            "drone_charger=spare_8w": uSpare,
            "drone_charger=off": uChargeOff,
            "solar_retention_pct": 0.08
          }
        },
        {
          id: "cliff_risk_pct",
          label: "3h Brownout Cliff Risk",
          unit: "%",
          goal: "minimize",
          bias: Number(baseRiskBias.toFixed(2)),
          weights: {
            "uplink": 0.44,
            "camera_duty": 0.44,
            "cabin_loads": 0.44,
            "drone_charger": 0.44,
            "solar_retention_pct": Number(solarCreditPerPct.toFixed(4))
          },
          constraint: { min: null, max: 85.0 }
        },
        {
          id: "total_load_w",
          label: "Total Active Load",
          unit: "W",
          goal: "minimize",
          bias: 13.5, // Ch 01 (6.5W) + Ch 03 (5.5W) + Ch 04 (1.5W)
          weights: {
            "uplink": 1.0,
            "camera_duty": 1.0,
            "cabin_loads": 1.0,
            "drone_charger": 1.0
          },
          constraint: { min: 13.5, max: busCap }
        },
        {
          id: "net_margin_w",
          label: "Projected Net Margin",
          unit: "W",
          goal: "maximize",
          bias: -13.5,
          weights: {
            "uplink": -1.0,
            "camera_duty": -1.0,
            "cabin_loads": -1.0,
            "drone_charger": -1.0,
            "solar_retention_pct": Number((state.solarW / 100.0).toFixed(4))
          }
        }
      ]
    };
  }

  function expandWheelOptions(w) {
    if (w.kind === "category") {
      return {
        values: w.options.map((o) => o.value),
        labels: w.options.map((o) => o.label),
        numerics: w.options.map((o, i) => (typeof o.numeric === "number" ? o.numeric : i))
      };
    }
    const steps = Math.max(1, w.steps || 1);
    const min = Number(w.min ?? 0);
    const max = Number(w.max ?? min);
    const values = [];
    const labels = [];
    const numerics = [];
    for (let i = 0; i < steps; i++) {
      const val = steps <= 1 ? min : min + ((max - min) * i) / (steps - 1);
      numerics.push(val);
      values.push(String(Math.round(val)));
      labels.push(`${Math.round(val)}${w.unit || ""}`);
    }
    return { values, labels, numerics };
  }

  function buildFeatureNames(spec) {
    const names = ["const_one"];
    for (const w of spec.wheels) {
      if (w.kind === "category") {
        for (const o of w.options) names.push(`${w.id}=${o.value}`);
        names.push(w.id);
      } else {
        names.push(w.id);
      }
    }
    return names;
  }

  /**
   * Executes genuine symmetric INT8 round_half_away matrix multiplication across
   * all Cartesian rows and compares against FP64 oracle for honest parity metrics.
   */
  function runInt8SlabSweep(state) {
    const tStart = nowMs();
    const spec = buildSlabMathSpec(state);
    const wheelMeta = spec.wheels.map((w) => Object.assign({ id: w.id, kind: w.kind }, expandWheelOptions(w)));
    const lengths = wheelMeta.map((wm) => wm.values.length);
    let N = 1;
    for (const L of lengths) N *= L;

    const featureNames = buildFeatureNames(spec);
    const K = featureNames.length;
    const M = spec.rules.length;
    const fMap = Object.create(null);
    for (let k = 0; k < K; k++) fMap[featureNames[k]] = k;

    const Afp64 = new Float64Array(N * K);
    const maxAbsA = new Float64Array(K);
    const idxBuf = new Int32Array(lengths.length);

    for (let n = 0; n < N; n++) {
      let rem = n;
      for (let j = lengths.length - 1; j >= 0; j--) {
        idxBuf[j] = rem % lengths[j];
        rem = Math.floor(rem / lengths[j]);
      }
      const base = n * K;
      let col = 0;
      Afp64[base + col++] = 1.0;
      for (let j = 0; j < wheelMeta.length; j++) {
        const wm = wheelMeta[j];
        const wi = idxBuf[j];
        if (wm.kind === "category") {
          for (let oi = 0; oi < wm.values.length; oi++) {
            Afp64[base + col++] = oi === wi ? 1.0 : 0.0;
          }
          Afp64[base + col++] = wm.numerics[wi];
        } else {
          Afp64[base + col++] = wm.numerics[wi];
        }
      }
      for (let k = 0; k < K; k++) {
        const av = Math.abs(Afp64[base + k]);
        if (av > maxAbsA[k]) maxAbsA[k] = av;
      }
    }

    const Bfp64 = new Float64Array(K * M);
    const bias = new Float64Array(M);
    for (let m = 0; m < M; m++) {
      const r = spec.rules[m];
      bias[m] = Number(r.bias || 0);
      for (const fk of Object.keys(r.weights || {})) {
        const ki = fMap[fk];
        if (ki !== undefined) Bfp64[ki * M + m] = Number(r.weights[fk]);
      }
    }

    // Symmetric INT8 quantization with exact round_half_away
    const qMax = 127;
    const sA = new Float64Array(K);
    for (let k = 0; k < K; k++) sA[k] = maxAbsA[k] > 0 ? maxAbsA[k] / qMax : 1.0;

    const Aq = new Int8Array(N * K);
    for (let n = 0; n < N; n++) {
      const base = n * K;
      for (let k = 0; k < K; k++) {
        Aq[base + k] = clamp(roundHalfAway(Afp64[base + k] / sA[k]), -qMax, qMax);
      }
    }

    const sB = new Float64Array(M);
    const Bqt = new Int32Array(M * K);
    for (let m = 0; m < M; m++) {
      let maxB = 0;
      for (let k = 0; k < K; k++) {
        const sc = Math.abs(sA[k] * Bfp64[k * M + m]);
        if (sc > maxB) maxB = sc;
      }
      sB[m] = maxB > 0 ? maxB / qMax : 1.0;
      const mOff = m * K;
      for (let k = 0; k < K; k++) {
        Bqt[mOff + k] = clamp(roundHalfAway((sA[k] * Bfp64[k * M + m]) / sB[m]), -qMax, qMax);
      }
    }

    // Tight Int32 inner dot-product sweep (timed!)
    const tKernel = nowMs();
    const C = new Float64Array(N * M);
    const k4 = K - (K & 3);
    for (let n = 0; n < N; n++) {
      const aBase = n * K;
      const cBase = n * M;
      for (let m = 0; m < M; m++) {
        const bBase = m * K;
        let acc = 0;
        let k = 0;
        for (; k < k4; k += 4) {
          acc +=
            Aq[aBase + k] * Bqt[bBase + k] +
            Aq[aBase + k + 1] * Bqt[bBase + k + 1] +
            Aq[aBase + k + 2] * Bqt[bBase + k + 2] +
            Aq[aBase + k + 3] * Bqt[bBase + k + 3];
        }
        for (; k < K; k++) acc += Aq[aBase + k] * Bqt[bBase + k];
        C[cBase + m] = acc * sB[m] + bias[m];
      }
    }
    const kernelMs = nowMs() - tKernel;
    const totalMs = nowMs() - tStart;

    // Evaluate FP64 parity on mission_score (rule 0)
    let maxAbsErr = 0;
    const refScores = new Float64Array(N);
    for (let n = 0; n < N; n++) {
      let ref = bias[0];
      const aBase = n * K;
      for (let k = 0; k < K; k++) ref += Afp64[aBase + k] * Bfp64[k * M];
      refScores[n] = ref;
      const err = Math.abs(C[n * M] - ref);
      if (err > maxAbsErr) maxAbsErr = err;
    }

    // Aggregate across the 192 distinct hardware profiles at median 70% solar retention (step index 1)
    const busCap = spec.rules[2].constraint.max;
    const candidates = [];
    const seen = new Set();

    for (let n = 0; n < N; n++) {
      let rem = n;
      for (let j = lengths.length - 1; j >= 0; j--) {
        idxBuf[j] = rem % lengths[j];
        rem = Math.floor(rem / lengths[j]);
      }
      // Use the realistic 70% 3-hour solar retention slice (idx 1) to rank actionable rig profiles
      if (idxBuf[4] !== 1) continue;

      const uVal = wheelMeta[0].values[idxBuf[0]];
      const cVal = wheelMeta[1].values[idxBuf[1]];
      const cabVal = wheelMeta[2].values[idxBuf[2]];
      const drVal = wheelMeta[3].values[idxBuf[3]];
      const key = `${uVal}|${cVal}|${cabVal}|${drVal}`;
      if (seen.has(key)) continue;
      seen.add(key);

      const cBase = n * M;
      const missionScore = C[cBase + 0];
      const cliffRisk = clamp(Math.round(C[cBase + 1]), 1, 99);
      const loadW = Math.round(C[cBase + 2]);
      const netW = Math.round(state.solarW - loadW);
      const feasible = loadW <= busCap && missionScore > 0;

      // Exact runtime estimate for this candidate profile
      const energyNow = computeEnergyMetrics(state);
      const estHours =
        netW >= 0 && state.batteryV > BROWNOUT_CUTOFF_V
          ? 72
          : netW >= 0
            ? 0.5
            : clamp(energyNow.usableWh / Math.abs(netW), 0, 72);

      candidates.push({
        key,
        rowIdx: n,
        uplink: uVal,
        uplinkLabel: wheelMeta[0].labels[idxBuf[0]],
        cameraDuty: cVal,
        cameraLabel: wheelMeta[1].labels[idxBuf[1]],
        cabinLoads: cabVal,
        cabinLabel: wheelMeta[2].labels[idxBuf[2]],
        droneCharger: drVal,
        droneLabel: wheelMeta[3].labels[idxBuf[3]],
        missionScore: Number(missionScore.toFixed(1)),
        cliffRisk,
        loadW,
        netW,
        estHours: Number(estHours.toFixed(1)),
        feasible,
        relayTargets: profileToRelayTargets(uVal, cVal, cabVal, drVal)
      });
    }

    // Extract 2D Pareto frontier (maximize missionScore, minimize cliffRisk) among feasible profiles
    const pool = candidates.filter((c) => c.feasible);
    const rankedPool = pool.length > 0 ? pool : candidates.slice();
    rankedPool.sort((a, b) => {
      const scoreA = a.missionScore - a.cliffRisk * 0.55;
      const scoreB = b.missionScore - b.cliffRisk * 0.55;
      if (Math.abs(scoreB - scoreA) > 1e-6) return scoreB - scoreA;
      return a.loadW - b.loadW;
    });

    // Pick diverse Top-3 Pareto-ranked profiles
    const top3 = [];
    for (const cand of rankedPool) {
      if (top3.length >= 3) break;
      if (top3.length === 0) {
        top3.push(cand);
      } else {
        const dupShape = top3.some(
          (t) => t.uplink === cand.uplink && t.cameraDuty === cand.cameraDuty && t.cabinLoads === cand.cabinLoads
        );
        if (!dupShape) top3.push(cand);
      }
    }
    // Fill if strict diversity left < 3
    for (const cand of rankedPool) {
      if (top3.length >= 3) break;
      if (!top3.includes(cand)) top3.push(cand);
    }

    // Check Top-1 agreement between INT8 and FP64 oracle
    let bestFp64Row = 0;
    let bestInt8Row = 0;
    for (let n = 1; n < N; n++) {
      if (refScores[n] > refScores[bestFp64Row]) bestFp64Row = n;
      if (C[n * M] > C[bestInt8Row * M]) bestInt8Row = n;
    }
    const top1Match = Math.abs(refScores[bestInt8Row] - refScores[bestFp64Row]) <= maxAbsErr + 0.5;

    return {
      spec,
      rowsSwept: N,
      rulesCount: M,
      kernelMs: Number(kernelMs.toFixed(3)),
      totalMs: Number(totalMs.toFixed(2)),
      maxAbsErr: Number(maxAbsErr.toFixed(3)),
      top1Match,
      top3
    };
  }

  function profileToRelayTargets(uplink, cameraDuty, cabinLoads, droneCharger) {
    // Notice: ch16 (Drone Launch Interlock) is NEVER set true by any advisor profile!
    return {
      ch01: true,
      ch02: uplink !== "local_ssd",
      ch03: true,
      ch04: true,
      ch05: uplink === "starlink",
      ch06: cameraDuty !== "mic_only",
      ch07: cameraDuty === "dual_cam" || cameraDuty === "dual_cam_flood",
      ch08: cameraDuty === "dual_cam_flood",
      ch09: cabinLoads === "aux_16v_a",
      ch10: false,
      ch11: cabinLoads === "cabin_fan" || cabinLoads === "fan_and_pump",
      ch12: cabinLoads === "fan_and_pump",
      ch13: droneCharger === "spare_8w",
      ch14: false,
      ch15: droneCharger === "charge_on",
      ch16: false
    };
  }

  /**
   * Routes every channel diff from a SlabMath advisory profile through the
   * Deterministic Safety Firewall (sheds OFF first to free power budget, then ON).
   */
  function applyProfileViaFirewall(state, profile) {
    if (!profile || !profile.relayTargets) {
      return recordAck(state, {
        status: "REFUSED",
        code: "NO_PROFILE",
        message: "No SlabMath profile available to apply.",
        time: formatNowShort()
      });
    }

    const targets = profile.relayTargets;
    let accepted = 0;
    let refused = 0;
    let uncertain = 0;
    const refusalCodes = [];

    // Pass 1: OFF transitions first (frees watt ceiling & mutexes safely)
    for (const ch of CHANNELS) {
      if (ch.critical || ch.droneInterlock) continue;
      if (state.relays[ch.id] && !targets[ch.id]) {
        const r = requestRelayChange(state, ch.id, false, { source: "advisor" });
        if (r.status === "ACCEPTED") accepted++;
        else if (r.status === "UNCERTAIN") uncertain++;
        else {
          refused++;
          refusalCodes.push(r.code);
        }
      }
    }

    // Pass 2: ON transitions (strictly verified by firewall!)
    for (const ch of CHANNELS) {
      if (ch.critical || ch.droneInterlock) continue;
      if (!state.relays[ch.id] && targets[ch.id]) {
        const r = requestRelayChange(state, ch.id, true, { source: "advisor" });
        if (r.status === "ACCEPTED") accepted++;
        else if (r.status === "UNCERTAIN") uncertain++;
        else {
          refused++;
          if (!refusalCodes.includes(r.code)) refusalCodes.push(r.code);
        }
      }
    }

    const summaryStatus = refused > 0 ? "REFUSED" : uncertain > 0 ? "UNCERTAIN" : "ACCEPTED";
    const summaryCode =
      refused > 0
        ? refusalCodes[0]
        : uncertain > 0
          ? "PROFILE_UNCERTAIN_READBACK"
          : accepted === 0
            ? "PROFILE_ALREADY_ACTIVE"
            : "PROFILE_APPLIED_VIA_FIREWALL";

    const msg =
      refused > 0
        ? `Firewall blocked ${refused} ON step(s) from SlabMath profile (${refusalCodes.join(", ")}); ${accepted} OFF/ON step(s) accepted, ${uncertain} uncertain.`
        : uncertain > 0
          ? `Applied ${uncertain} OFF shed(s) from profile with UNCERTAIN Cat5e readback; verify relay LEDs physically.`
          : accepted === 0
            ? `Rig already matches SlabMath #1 profile (${profile.uplinkLabel} · ${profile.loadW}W).`
            : `Applied SlabMath profile via Firewall (${accepted} relay change(s) → ${profile.loadW}W active). Ch 16 untouched.`;

    return recordAck(state, {
      status: summaryStatus,
      code: summaryCode,
      channelId: "profile",
      message: msg,
      time: formatNowShort()
    });
  }

  /* =========================================================================
   * 7. Live JSON Serializers (offgrid-slab-fsm.rig.v1 & slabmath.stamp-spec.v1)
   * ========================================================================= */
  function serializeRvRigV1(state) {
    const fsms = evaluateFsms(state);
    return {
      schemaVersion: "offgrid-slab-fsm.rig.v1",
      rigId: "rv-180w-pi-dualhat",
      name: "Off-Grid RV · 180W Solar · Pi Dual-HAT 512GB SSD · 7\" Panel · 16-Ch Board",
      power: {
        solarMaxWatts: 180,
        batteryVoltageNominal: 12.8,
        batteryCapacityWh: BATTERY_NOMINAL_WH,
        voltageThresholds: {
          surplus: 13.4,
          balanced: 12.6,
          conserve: 12.1,
          brownoutShed: BROWNOUT_CUTOFF_V,
          hardCutoff: 11.3,
          hysteresisV: 0.15
        },
        rails: [
          { id: "rail-12v-house", name: "12V LiFePO4 House Bus", nominalV: 12.8, maxWatts: 240.0, efficiency: 1.0 },
          { id: "rail-16v-boost-a", name: "16V Boost Rail A", nominalV: 16.0, maxWatts: 96.0, efficiency: 0.91 },
          { id: "rail-16v-boost-b", name: "16V Boost Rail B", nominalV: 16.0, maxWatts: 64.0, efficiency: 0.91 }
        ]
      },
      compute: {
        board: "Raspberry Pi + Dual PCIe HAT",
        storage: { type: "NVMe SSD", capacityGb: 512, mount: "/mnt/rv-ssd" },
        gpioBreakout: "40-pin ribbon GPIO breakout -> 16-ch relay board",
        idleWatts: 6.5,
        display: {
          name: "7-inch 800x480 touchscreen (weather & camp wall display)",
          resolution: "800x480",
          backlightWatts: 3.5,
          sleepWatts: 0.5,
          weatherSourceSensor: "ether_roof"
        }
      },
      comms: {
        starlink: { channel: 5, activeWatts: 42.0, standbyWatts: 18.0, minPowerState: "BALANCED" },
        router: { channel: 2, watts: 7.5, sims: ["sim-a-primary", "sim-b-backup"], minPowerState: "CONSERVE" },
        etherBus: { channel: 3, watts: 5.5, cat5eRuns: ["cat5e-north-cam-env", "cat5e-south-cam-gate", "cat5e-roof-weather-pad"] }
      },
      droneSafety: {
        auto_arm_allowed: false,
        interlockChannel: 16,
        chargerChannel: 15,
        maxWindKt: DRONE_WIND_LIMIT_KT,
        allowRain: false,
        minPowerState: "BALANCED",
        requiredActor: "human_local"
      },
      sensors: [
        { id: "battery_shunt_adc", bus: "i2c-adc", ttlSec: 15, critical: true, fields: ["battery_v", "load_watts"] },
        { id: "solar_mppt", bus: "i2c-adc", ttlSec: 30, critical: false, fields: ["solar_watts"] },
        { id: "ether_roof", bus: "cat5e-ether", ttlSec: 30, critical: false, fields: ["temp_c", "wind_kt", "pressure_hpa", "rain_mm"] },
        { id: "mic_perimeter", bus: "usb-mic", ttlSec: 10, critical: false, fields: ["audio_db", "trigger"] },
        { id: "drone_hw_key", bus: "gpio-ribbon", ttlSec: 5, critical: true, fields: ["drone_physical_key"] }
      ],
      liveSnapshot: {
        solarW: state.solarW,
        batteryV: Number(state.batteryV.toFixed(1)),
        batterySoc: state.batterySoc,
        simA: state.simA,
        simB: state.simB,
        perimeterTrigger: state.perimeterTrigger,
        sensorBusStale: state.sensorBusStale,
        physicalDroneKey: state.physicalDroneKey,
        roofWeather: {
          tempF: state.tempF,
          tempC: Number(fToC(state.tempF).toFixed(1)),
          windKt: state.windKt,
          pressureHpa: state.pressureHpa,
          rain: state.rain
        }
      },
      orthogonalStates: {
        POWER: fsms.power.state,
        COMMS: fsms.comms.state,
        PERIMETER: fsms.perimeter.state,
        LOAD_BUS: fsms.loadBus.state,
        DRONE_GATE: fsms.droneGate.state
      },
      channels: CHANNELS.map((ch) => {
        const entry = {
          channel: ch.num,
          gpioPin: ch.gpio,
          name: ch.name,
          priority: ch.priority,
          watts: ch.watts,
          rail: ch.rail,
          defaultOn: Boolean(state.relays[ch.id])
        };
        if (ch.mutexGroup) entry.mutexGroup = ch.mutexGroup;
        if (ch.droneInterlock) entry.requiresPhysicalKey = true;
        return entry;
      })
    };
  }

  /* =========================================================================
   * 8. Browser Controller & Rendering (No innerHTML wipes of inputs/scroll)
   * ========================================================================= */
  function initBrowserApp() {
    const state = createInitialState("sunny_camp");
    let latestSweep = null;

    const $ = (id) => document.getElementById(id);

    // Restore persisted theme from localStorage safely
    try {
      const savedTheme = window.localStorage.getItem(THEME_STORAGE_KEY);
      if (savedTheme === "night" || savedTheme === "daylight") {
        applyTheme(savedTheme, false);
      }
    } catch (_) {
      // Ignore storage access errors in strict privacy/file contexts
    }

    // Auto-enter 7" Pi Panel mode if running directly on a native 800x480 touchscreen kiosk
    if (window.innerWidth <= 820 && window.innerHeight <= 520 && window.innerWidth >= 720) {
      state.piPanelMode = true;
    }

    function applyTheme(theme, persist) {
      document.documentElement.setAttribute("data-theme", theme);
      const isNight = theme === "night";
      const btn = $("btn-theme-toggle");
      if (btn) {
        btn.setAttribute("aria-pressed", String(isNight));
        btn.textContent = isNight ? "Daylight" : "Night-Camp";
      }
      const piDim = $("btn-pi-dimmer");
      if (piDim) {
        piDim.textContent = isNight ? "Daylight Mode" : "Night Dimmer";
      }
      if (persist) {
        try {
          window.localStorage.setItem(THEME_STORAGE_KEY, theme);
        } catch (_) {
          // Ignore storage error
        }
      }
    }

    function toggleTheme() {
      const cur = document.documentElement.getAttribute("data-theme") === "night" ? "night" : "daylight";
      applyTheme(cur === "night" ? "daylight" : "night", true);
    }

    function syncControlsFromState() {
      $("ctrl-solar").value = String(state.solarW);
      $("ctrl-voltage").value = state.batteryV.toFixed(1);
      $("ctrl-soc").value = String(state.batterySoc);
      $("ctrl-sim-a").value = state.simA;
      $("ctrl-sim-b").value = state.simB;
      $("ctrl-perimeter").checked = state.perimeterTrigger;
      $("ctrl-bus-stale").checked = state.sensorBusStale;
      $("ctrl-drone-key").checked = state.physicalDroneKey;
      $("ctrl-temp-f").value = String(state.tempF);
      $("ctrl-wind-kt").value = String(state.windKt);
      $("ctrl-pressure").value = String(state.pressureHpa);
      $("ctrl-rain").checked = state.rain;
    }

    function loadPreset(presetId) {
      const p = PRESETS[presetId];
      if (!p) return;
      state.activePreset = p.id;
      state.solarW = p.solarW;
      state.batteryV = p.batteryV;
      state.batterySoc = p.batterySoc;
      state.simA = p.simA;
      state.simB = p.simB;
      state.perimeterTrigger = p.perimeterTrigger;
      state.sensorBusStale = p.sensorBusStale;
      state.physicalDroneKey = p.physicalDroneKey;
      state.tempF = p.tempF;
      state.windKt = p.windKt;
      state.pressureHpa = p.pressureHpa;
      state.rain = p.rain;
      state.relays = Object.assign({}, p.relays);
      recordAck(state, Object.assign({}, p.ack, { time: formatNowShort() }));
      syncControlsFromState();
      renderAll();
    }

    function renderModes() {
      const piStage = $("pi-panel-stage");
      const manualShell = $("manual-shell");
      const triageBanner = $("triage-banner");
      const manualIntro = $("manual-intro");
      const workbenchBody = $("workbench-full-body");
      const btnTriage = $("btn-triage-mode");
      const btnPi = $("btn-pi-panel-mode");

      document.body.classList.toggle("is-pi-panel-active", state.piPanelMode);
      piStage.hidden = !state.piPanelMode;
      manualShell.hidden = state.piPanelMode;
      triageBanner.hidden = !state.triageMode || state.piPanelMode;
      manualIntro.hidden = state.triageMode;
      workbenchBody.hidden = state.triageMode;

      btnTriage.setAttribute("aria-pressed", String(state.triageMode));
      btnPi.setAttribute("aria-pressed", String(state.piPanelMode));
    }

    function renderAll() {
      renderModes();
      const fsms = evaluateFsms(state);
      latestSweep = runInt8SlabSweep(state);
      const { energy } = fsms;

      // Preset highlight
      const presetButtons = $("preset-buttons").querySelectorAll(".preset-btn");
      presetButtons.forEach((b) => {
        b.classList.toggle("is-active", b.dataset.preset === state.activePreset);
      });

      // Control value readouts
      $("val-solar").textContent = `${state.solarW} W`;
      $("val-voltage").textContent = `${state.batteryV.toFixed(1)} V`;
      $("val-soc").textContent = `${state.batterySoc}%`;
      $("val-perimeter").textContent = state.perimeterTrigger ? "Triggered" : "Quiet";
      $("val-bus-stale").textContent = state.sensorBusStale ? "STALE >30s" : "Healthy";
      $("val-drone-key").textContent = state.physicalDroneKey ? "KEY TURNED" : "OFF";
      $("val-temp-f").textContent = `${state.tempF}°F · ${fToC(state.tempF).toFixed(1)}°C`;
      $("val-wind-kt").textContent = `${state.windKt} kt`;
      $("val-pressure").textContent = `${state.pressureHpa} hPa`;
      $("val-rain").textContent = state.rain ? "Rain ON" : "Dry";

      const agePill = $("bus-age-pill");
      agePill.textContent = state.sensorBusStale ? "Bus age: >30s STALE" : "Bus age: 2s fresh";
      agePill.classList.toggle("is-stale", state.sensorBusStale);

      const wxGo = isDroneWeatherGo(state);
      const wxPill = $("wx-drone-pill");
      wxPill.textContent = state.sensorBusStale
        ? "Drone WX: UNKNOWN"
        : wxGo
          ? "Drone WX: GO"
          : `Drone WX: NO-GO (${state.rain ? "Rain" : `${state.windKt}kt`})`;
      wxPill.classList.toggle("is-nogo", !wxGo);

      // 5 Orthogonal FSM Strip
      const fsmItems = [
        { key: "POWER", data: fsms.power },
        { key: "COMMS", data: fsms.comms },
        { key: "PERIMETER", data: fsms.perimeter },
        { key: "LOAD_BUS", data: fsms.loadBus },
        { key: "DRONE_GATE", data: fsms.droneGate }
      ];
      $("fsm-strip").innerHTML = fsmItems
        .map(
          (item) => `
          <div class="fsm-badge" data-tone="${item.data.tone}">
            <div class="fsm-badge-head">
              <span class="fsm-name">${item.key}</span>
              <span class="fsm-tone-tag mono">${item.data.tag}</span>
            </div>
            <div class="fsm-state-code">${item.data.state}</div>
            <div class="fsm-state-detail">${escapeHtml(item.data.detail)}</div>
          </div>`
        )
        .join("");

      // Breaker summary + Inline Firewall Ack
      $("breaker-active-w").textContent = `${energy.activeLoadW} W / ${energy.busBudgetW} W cap`;
      $("breaker-on-count").textContent = `${energy.onCount} of 16 ON`;

      renderAckBox("firewall-ack-box", "ack-status-badge", "ack-code", "ack-message", state.lastAck);
      renderAckBox("triage-ack-box", "triage-ack-badge", "triage-ack-code", "triage-ack-text", state.lastAck);

      // 16-Channel Breaker Grid
      $("breaker-grid").innerHTML = CHANNELS.map((ch) => renderBreakerTile(ch, state, energy)).join("");

      // Audit log (last 4 decisions)
      const recent = state.auditLog.slice(0, 4);
      $("audit-count").textContent = `${state.auditLog.length} logged`;
      $("audit-log").innerHTML = recent.length
        ? recent
            .map(
              (entry) =>
                `<li><strong>[${entry.time}] ${entry.status} · ${entry.code}</strong> — ${escapeHtml(entry.message)}</li>`
            )
            .join("")
        : "<li>No commands issued yet. Click any relay tile to test the deterministic firewall.</li>";

      // SlabMath Sweeper KPIs + Top-3 Pareto Cards
      $("slab-compute-ms").textContent = `${latestSweep.totalMs.toFixed(2)} ms`;
      $("slab-rows-swept").textContent = `${latestSweep.rowsSwept} rows × ${latestSweep.rulesCount} rules (INT8)`;
      $("slab-net-watts").textContent = `${energy.netWatts >= 0 ? "+" : ""}${energy.netWatts} W`;
      $("slab-solar-vs-load").textContent = `${state.solarW} W solar − ${energy.activeLoadW} W load`;
      $("slab-hours-brownout").textContent = state.sensorBusStale
        ? "UNKNOWN (Stale)"
        : energy.surplus
          ? "Surplus (>72 h)"
          : `${energy.hoursToBrownout.toFixed(1)} h`;
      $("slab-usable-wh").textContent = state.sensorBusStale
        ? "Cat5e shunt stale >30s"
        : `${energy.usableWh.toLocaleString()} Wh above 11.7V`;

      $("slab-cliff-risk").textContent =
        energy.cliffRiskPct === null ? "UNKNOWN" : `${energy.cliffRiskPct}%`;
      $("slab-cliff-note").textContent = state.sensorBusStale
        ? "Advisory paused (stale bus) — Firewall fail-closed"
        : "Advisory Only — Firewall Owns Relays";

      $("slab-parity-note").textContent = `INT8 kernel ${latestSweep.kernelMs.toFixed(2)} ms · maxAbsErr ${latestSweep.maxAbsErr} · FP64 top-1 ${latestSweep.top1Match ? "match" : "near"}`;

      $("pareto-top3").innerHTML = latestSweep.top3
        .map((p, idx) => renderParetoCard(p, idx, state.sensorBusStale))
        .join("");

      // 3 AM Compact Triage Banner readouts
      $("triage-power-state").textContent = fsms.power.state;
      $("triage-batt-detail").textContent = state.sensorBusStale
        ? "Stale >30s · Check shunt LED"
        : `${state.batteryV.toFixed(1)} V · ${state.batterySoc}% SOC`;
      $("triage-comms-state").textContent = fsms.comms.state;
      $("triage-comms-detail").textContent = fsms.comms.detail;
      $("triage-shed-state").textContent = fsms.loadBus.state;
      $("triage-load-detail").textContent = `${energy.activeLoadW} W / ${energy.busBudgetW} W cap`;
      $("triage-net-watts").textContent = `${energy.netWatts >= 0 ? "+" : ""}${energy.netWatts} W`;
      $("triage-hours-detail").textContent = state.sensorBusStale
        ? "Horizon UNKNOWN (Stale)"
        : `${energy.surplus ? "Surplus" : `${energy.hoursToBrownout.toFixed(1)}h to 11.7V`} · Cliff ${energy.cliffRiskPct}% adv`;
      $("triage-wx-state").textContent = `${state.tempF}°F · ${state.windKt} kt · ${state.rain ? "Rain" : "Dry"}`;
      $("triage-drone-detail").textContent = `Drone: ${fsms.droneGate.state}`;

      // 7" Pi Wall Panel (800x480) live update
      renderPiWallPanel(fsms, energy, fsmItems);

      // Section 03 FSM Transition Table (highlights active live state)
      renderFsmTable(fsms);

      // Section 04 Prompt Kit / Live JSON preview
      renderKitTab();
    }

    function renderAckBox(boxId, badgeId, codeId, textId, ack) {
      const box = $(boxId);
      const badge = $(badgeId);
      box.setAttribute("data-status", ack.status);
      badge.textContent = ack.status;
      badge.className = `ack-badge ack-${ack.status.toLowerCase()}`;
      $(codeId).textContent = ack.code;
      $(textId).textContent = ack.message;
    }

    function renderBreakerTile(ch, st, energy) {
      const isOn = Boolean(st.relays[ch.id]);
      const mutexBlocked = Boolean(ch.mutex && st.relays[ch.mutex] && !isOn);
      const lowVLocked = !isOn && (st.batteryV < ch.minV || st.batterySoc < ch.minSoc);
      const droneLocked =
        Boolean(ch.droneInterlock) &&
        !isOn &&
        (!st.physicalDroneKey || st.windKt > DRONE_WIND_LIMIT_KT || st.rain || st.sensorBusStale);
      const staleLocked = st.sensorBusStale && !isOn;
      const locked = lowVLocked || droneLocked || staleLocked;

      const classes = ["breaker-tile"];
      if (isOn) classes.push("is-on");
      if (ch.critical) classes.push("is-critical");
      if (locked) classes.push("is-locked");
      else if (mutexBlocked) classes.push("is-mutex-blocked");

      let btnLabel = isOn ? "ON" : "OFF";
      if (ch.critical && isOn) btnLabel = "CORE ON";
      else if (locked) btnLabel = "LOCKED";
      else if (mutexBlocked) btnLabel = "MUTEX";

      return `
        <div class="${classes.join(" ")}" role="listitem">
          <div class="breaker-top">
            <div>
              <div class="breaker-id mono">CH ${pad2(ch.num)} · GPIO ${ch.gpio} · ${ch.railShort}</div>
              <div class="breaker-name">${escapeHtml(ch.name)}</div>
            </div>
            <div class="breaker-specs mono">${ch.watts}W</div>
          </div>
          <div class="breaker-bottom">
            <span class="breaker-policy">${escapeHtml(ch.policy)}</span>
            <button type="button" class="breaker-toggle" data-ch="${ch.id}" aria-pressed="${isOn}">
              ${btnLabel}
            </button>
          </div>
        </div>`;
    }

    function renderParetoCard(p, idx, isStale) {
      const hoursText = isStale ? "Stale" : p.estHours >= 72 ? "Surplus" : `${p.estHours.toFixed(1)} h`;
      const netText = `${p.netW >= 0 ? "+" : ""}${p.netW} W`;
      return `
        <article class="pareto-card ${idx === 0 ? "is-rank1" : ""}">
          <div class="pareto-card-top">
            <span class="pareto-rank">#${idx + 1} ${idx === 0 ? "Recommended" : "Pareto Alt"}</span>
            <span class="mono" style="font-size:12px;">Utility ${p.missionScore}</span>
          </div>
          <h5 class="pareto-title">${escapeHtml(p.uplinkLabel)}</h5>
          <div class="pareto-relays">
            ${escapeHtml(p.cameraLabel)} · ${escapeHtml(p.cabinLabel)} · ${escapeHtml(p.droneLabel)}
          </div>
          <div class="pareto-metrics mono">
            <div><span>Active Load</span><strong>${p.loadW} W</strong></div>
            <div><span>Net Balance</span><strong>${netText}</strong></div>
            <div><span>Est. Runtime</span><strong>${hoursText}</strong></div>
            <div><span>3h Cliff (Adv)</span><strong>${isStale ? "Stale" : `${p.cliffRisk}%`}</strong></div>
          </div>
          <div class="pareto-card-foot">
            <button type="button" class="btn-secondary" data-apply-rank="${idx}" style="width:100%;">
              Apply #${idx + 1} via Firewall
            </button>
          </div>
        </article>`;
    }

    function renderPiWallPanel(fsms, energy, fsmItems) {
      const busDot = $("pi-bus-dot");
      busDot.classList.toggle("is-stale", state.sensorBusStale);
      $("pi-bus-freshness").textContent = state.sensorBusStale ? "Cat5e: STALE >30s" : "Cat5e: Fresh 2s";
      $("pi-solar-w").textContent = `${state.solarW} W`;
      $("pi-net-w").textContent = `${energy.netWatts >= 0 ? "+" : ""}${energy.netWatts} W`;
      $("pi-batt-v").textContent = state.sensorBusStale
        ? "UNKNOWN"
        : `${state.batteryV.toFixed(1)} V · ${state.batterySoc}%`;
      $("pi-hours-rem").textContent = state.sensorBusStale
        ? "Stale"
        : energy.surplus
          ? "Surplus"
          : `${energy.hoursToBrownout.toFixed(1)} h`;

      $("pi-fsm-row").innerHTML = fsmItems
        .map(
          (item) => `
          <div class="pi-fsm-pill" data-tone="${item.data.tone}">
            <span>${item.key}</span>
            <strong>${item.data.state}</strong>
          </div>`
        )
        .join("");

      const rainPill = $("pi-rain-pill");
      rainPill.textContent = state.sensorBusStale ? "STALE" : state.rain ? "RAIN ACTIVE" : "Dry";
      rainPill.classList.toggle("is-rain", state.rain || state.sensorBusStale);

      $("pi-temp-f").textContent = `${state.tempF}°F`;
      $("pi-temp-c").textContent = `${fToC(state.tempF).toFixed(1)}°C`;
      $("pi-wind-kt").textContent = `${state.windKt} kt`;
      $("pi-press-hpa").textContent = `${state.pressureHpa} hPa`;
      $("pi-wind-limit").textContent = state.windKt > DRONE_WIND_LIMIT_KT ? `OVER (${state.windKt} > 18)` : "≤ 18 kt OK";
      $("pi-jepa-cliff").textContent = energy.cliffRiskPct === null ? "Stale" : `${energy.cliffRiskPct}% adv`;

      const fill = $("pi-wind-fill");
      fill.style.width = `${clamp((state.windKt / 45) * 100, 2, 100)}%`;
      fill.classList.toggle("is-high", state.windKt > DRONE_WIND_LIMIT_KT);

      // Uplink & Load box
      const uplinkTitle = state.relays.ch05
        ? "Starlink Dish (42W)"
        : state.relays.ch02 && state.simA === "OK"
          ? "Multi-SIM · SIM-A (7.5W)"
          : state.relays.ch02 && state.simB === "OK"
            ? "Multi-SIM · SIM-B (7.5W)"
            : "Local 512GB SSD Queue";
      $("pi-uplink-name").textContent = uplinkTitle;
      $("pi-uplink-detail").textContent = `SIM-A ${state.simA} · SIM-B ${state.simB}`;
      $("pi-load-summary").textContent = `${energy.activeLoadW} W · ${energy.onCount}/16 ON`;
      $("pi-shed-status").textContent = `${fsms.loadBus.state} · Cap ${energy.busBudgetW} W`;

      // Drone Preflight Bar
      const droneBar = $("pi-drone-bar");
      const droneGo =
        fsms.droneGate.state === "KEY_ARMED_READY" || fsms.droneGate.state === "PREFLIGHT_PASS_WAIT_CH16";
      droneBar.classList.toggle("is-go", droneGo);
      $("pi-drone-status").textContent = `${droneGo ? "GO" : "NO-GO"} · ${fsms.droneGate.state}`;
      $("pi-drone-wx").textContent = state.sensorBusStale
        ? "WX UNKNOWN"
        : isDroneWeatherGo(state)
          ? `WX GO (${state.windKt}kt Dry)`
          : `WX NO-GO (${state.rain ? "Rain" : `${state.windKt}kt`})`;

      // Inline ack in 7" Panel
      const piAckBadge = $("pi-ack-badge");
      piAckBadge.textContent = state.lastAck.status;
      piAckBadge.className = `ack-badge ack-${state.lastAck.status.toLowerCase()}`;
      $("pi-ack-msg").textContent = `${state.lastAck.code}: ${state.lastAck.message}`;

      // Starlink touch button label
      $("btn-pi-starlink").textContent = state.relays.ch05 ? "Starlink: ON (Tap Off)" : "Starlink: OFF (Tap On)";
    }

    function renderFsmTable(fsms) {
      const key = state.selectedFsmTab;
      const spec = FSM_TABLES[key] || FSM_TABLES.power;
      const liveState = fsms[key] ? fsms[key].state : "";

      $("fsm-tab-bar")
        .querySelectorAll(".tab-btn")
        .forEach((b) => {
          const active = b.dataset.fsm === key;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-selected", String(active));
        });

      $("fsm-selected-title").textContent = spec.title;
      $("fsm-selected-live").textContent = `Live state: ${liveState}`;

      $("fsm-table-body").innerHTML = spec.rows
        .map((row) => {
          const isLive = row.state === liveState;
          return `
            <tr class="${isLive ? "is-live-row" : ""}">
              <td class="mono"><strong>${row.state}</strong>${isLive ? " (LIVE)" : ""}</td>
              <td class="mono">${escapeHtml(row.trigger)}</td>
              <td class="mono">${escapeHtml(row.guard)}</td>
              <td class="mono">${escapeHtml(row.action)}</td>
              <td>${escapeHtml(row.failClosed)}</td>
            </tr>`;
        })
        .join("");
    }

    function renderKitTab() {
      const tab = state.selectedKitTab;
      $("kit-tab-bar")
        .querySelectorAll(".tab-btn")
        .forEach((b) => {
          const active = b.dataset.kit === tab;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-selected", String(active));
        });

      const container = $("kit-content");
      if (tab === "qwen4b" || tab === "frontier") {
        const list = PROMPTS[tab];
        container.innerHTML = `<div class="kit-grid">${list
          .map(
            (p) => `
            <article class="prompt-card">
              <div class="prompt-card-head">
                <div>
                  <h4>${escapeHtml(p.title)}</h4>
                  <div class="prompt-meta">${escapeHtml(p.meta)}</div>
                </div>
                <button type="button" class="btn-secondary" data-copy-prompt="${p.id}">Copy Prompt</button>
              </div>
              <pre class="code-block">${escapeHtml(p.body)}</pre>
            </article>`
          )
          .join("")}</div>`;
      } else if (tab === "rig_json") {
        const jsonStr = JSON.stringify(serializeRvRigV1(state), null, 2);
        container.innerHTML = `
          <div class="prompt-card">
            <div class="prompt-card-head">
              <div>
                <h4>Live rv-rig.v1.json Manifest</h4>
                <div class="prompt-meta">Reflects current sliders, roof weather, 5 FSMs, and all 16 breaker states.</div>
              </div>
              <div class="export-actions">
                <button type="button" class="btn-secondary" data-copy-json="rig">Copy JSON</button>
                <button type="button" class="btn-primary" data-dl-json="rig">Download rv-rig.v1.json</button>
              </div>
            </div>
            <pre class="code-block">${escapeHtml(jsonStr)}</pre>
          </div>`;
      } else {
        const jsonStr = JSON.stringify(buildSlabMathSpec(state), null, 2);
        container.innerHTML = `
          <div class="prompt-card">
            <div class="prompt-card-head">
              <div>
                <h4>Live slabmath.stamp-spec.v1.json</h4>
                <div class="prompt-meta">Directly importable into djcdevelopment/SlabMath (schemaVersion: slabmath.stamp-spec.v1 · INT8).</div>
              </div>
              <div class="export-actions">
                <button type="button" class="btn-secondary" data-copy-json="slab">Copy JSON</button>
                <button type="button" class="btn-primary" data-dl-json="slab">Download StampSpec v1</button>
              </div>
            </div>
            <pre class="code-block">${escapeHtml(jsonStr)}</pre>
          </div>`;
      }
    }

    function copyTextWithFeedback(text, btn) {
      const orig = btn.textContent;
      const done = (ok) => {
        btn.textContent = ok ? "Copied" : "Copy blocked";
        window.setTimeout(() => {
          btn.textContent = orig;
        }, 1800);
      };
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        navigator.clipboard.writeText(text).then(
          () => done(true),
          () => done(fallbackCopy(text))
        );
      } else {
        done(fallbackCopy(text));
      }
    }

    function fallbackCopy(text) {
      try {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        const ok = document.execCommand("copy");
        document.body.removeChild(ta);
        return ok;
      } catch (_) {
        return false;
      }
    }

    function downloadJson(filename, obj) {
      const blob = new Blob([JSON.stringify(obj, null, 2) + "\n"], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      window.setTimeout(() => URL.revokeObjectURL(url), 500);
    }

    /* ----- Event Listeners ----- */
    $("btn-theme-toggle").addEventListener("click", toggleTheme);
    $("btn-pi-dimmer").addEventListener("click", toggleTheme);

    $("btn-triage-mode").addEventListener("click", () => {
      state.piPanelMode = false;
      state.triageMode = !state.triageMode;
      renderAll();
    });

    $("btn-pi-panel-mode").addEventListener("click", () => {
      state.piPanelMode = !state.piPanelMode;
      if (state.piPanelMode) state.triageMode = false;
      renderAll();
    });

    $("btn-exit-pi-panel").addEventListener("click", () => {
      state.piPanelMode = false;
      renderAll();
    });

    // Quick test buttons on 7" Pi Preview Toolbar
    $("btn-pi-preset-storm").addEventListener("click", () => loadPreset("storm_3am"));
    $("btn-pi-preset-sunny").addEventListener("click", () => loadPreset("sunny_camp"));
    $("btn-pi-preset-stale").addEventListener("click", () => loadPreset("cat5e_unplugged"));

    // 7" Pi Panel touch bar buttons (all routed through deterministic firewall)
    $("btn-pi-shed").addEventListener("click", () => {
      applyEmergencyShed(state);
      renderAll();
    });
    $("btn-pi-starlink").addEventListener("click", () => {
      requestRelayChange(state, "ch05", !state.relays.ch05, { source: "operator" });
      renderAll();
    });
    $("btn-pi-apply-rec").addEventListener("click", () => {
      if (latestSweep && latestSweep.top3[0]) {
        applyProfileViaFirewall(state, latestSweep.top3[0]);
        renderAll();
      }
    });

    // Emergency Shed buttons in main workbench & 3 AM triage banner
    $("btn-main-emergency-shed").addEventListener("click", () => {
      applyEmergencyShed(state);
      renderAll();
    });
    $("btn-triage-emergency-shed").addEventListener("click", () => {
      applyEmergencyShed(state);
      renderAll();
    });

    // Presets bar
    $("preset-buttons").addEventListener("click", (ev) => {
      const btn = ev.target.closest(".preset-btn");
      if (btn && btn.dataset.preset) loadPreset(btn.dataset.preset);
    });

    // Sliders & toggles
    $("ctrl-solar").addEventListener("input", (e) => {
      state.activePreset = null;
      state.solarW = Number(e.target.value);
      renderAll();
    });
    $("ctrl-voltage").addEventListener("input", (e) => {
      state.activePreset = null;
      state.batteryV = Number(e.target.value);
      enforceHardwareInterlocks(state);
      renderAll();
    });
    $("ctrl-soc").addEventListener("input", (e) => {
      state.activePreset = null;
      state.batterySoc = Number(e.target.value);
      enforceHardwareInterlocks(state);
      renderAll();
    });
    $("ctrl-sim-a").addEventListener("change", (e) => {
      state.activePreset = null;
      state.simA = e.target.value;
      renderAll();
    });
    $("ctrl-sim-b").addEventListener("change", (e) => {
      state.activePreset = null;
      state.simB = e.target.value;
      renderAll();
    });
    $("ctrl-perimeter").addEventListener("change", (e) => {
      state.activePreset = null;
      state.perimeterTrigger = e.target.checked;
      renderAll();
    });
    $("ctrl-bus-stale").addEventListener("change", (e) => {
      state.activePreset = null;
      state.sensorBusStale = e.target.checked;
      const tripped = enforceHardwareInterlocks(state);
      if (!tripped && state.sensorBusStale) {
        recordAck(state, {
          status: "UNCERTAIN",
          code: "STALE_SENSOR_UNKNOWN",
          channelId: "bus",
          message: "Cat5e telemetry marked >30s stale. New ON loads blocked; OFF commands return UNCERTAIN readback.",
          time: formatNowShort()
        });
      }
      renderAll();
    });
    $("ctrl-drone-key").addEventListener("change", (e) => {
      state.activePreset = null;
      state.physicalDroneKey = e.target.checked;
      enforceHardwareInterlocks(state);
      renderAll();
    });
    $("ctrl-temp-f").addEventListener("input", (e) => {
      state.activePreset = null;
      state.tempF = Number(e.target.value);
      renderAll();
    });
    $("ctrl-wind-kt").addEventListener("input", (e) => {
      state.activePreset = null;
      state.windKt = Number(e.target.value);
      enforceHardwareInterlocks(state);
      renderAll();
    });
    $("ctrl-pressure").addEventListener("input", (e) => {
      state.activePreset = null;
      state.pressureHpa = Number(e.target.value);
      renderAll();
    });
    $("ctrl-rain").addEventListener("change", (e) => {
      state.activePreset = null;
      state.rain = e.target.checked;
      enforceHardwareInterlocks(state);
      renderAll();
    });

    // 16-Channel Breaker clicks (delegated)
    $("breaker-grid").addEventListener("click", (ev) => {
      const btn = ev.target.closest(".breaker-toggle");
      if (!btn || !btn.dataset.ch) return;
      const chId = btn.dataset.ch;
      requestRelayChange(state, chId, !state.relays[chId], { source: "operator" });
      renderAll();
    });

    // SlabMath Apply Recommended / Top-3 buttons
    $("btn-apply-recommended").addEventListener("click", () => {
      if (latestSweep && latestSweep.top3[0]) {
        applyProfileViaFirewall(state, latestSweep.top3[0]);
        renderAll();
      }
    });
    $("pareto-top3").addEventListener("click", (ev) => {
      const btn = ev.target.closest("[data-apply-rank]");
      if (!btn || !latestSweep) return;
      const idx = Number(btn.dataset.applyRank);
      if (latestSweep.top3[idx]) {
        applyProfileViaFirewall(state, latestSweep.top3[idx]);
        renderAll();
      }
    });

    // Section 03 FSM Tabs
    $("fsm-tab-bar").addEventListener("click", (ev) => {
      const btn = ev.target.closest(".tab-btn");
      if (!btn || !btn.dataset.fsm) return;
      state.selectedFsmTab = btn.dataset.fsm;
      renderAll();
    });

    // Section 04 Kit Tabs, Copy & Download
    $("kit-tab-bar").addEventListener("click", (ev) => {
      const btn = ev.target.closest(".tab-btn");
      if (!btn || !btn.dataset.kit) return;
      state.selectedKitTab = btn.dataset.kit;
      renderKitTab();
    });

    $("kit-content").addEventListener("click", (ev) => {
      const copyPromptBtn = ev.target.closest("[data-copy-prompt]");
      if (copyPromptBtn) {
        const pid = copyPromptBtn.dataset.copyPrompt;
        const found = [...PROMPTS.qwen4b, ...PROMPTS.frontier].find((p) => p.id === pid);
        if (found) copyTextWithFeedback(found.body, copyPromptBtn);
        return;
      }
      const copyJsonBtn = ev.target.closest("[data-copy-json]");
      if (copyJsonBtn) {
        const kind = copyJsonBtn.dataset.copyJson;
        const obj = kind === "rig" ? serializeRvRigV1(state) : buildSlabMathSpec(state);
        copyTextWithFeedback(JSON.stringify(obj, null, 2), copyJsonBtn);
        return;
      }
      const dlBtn = ev.target.closest("[data-dl-json]");
      if (dlBtn) {
        const kind = dlBtn.dataset.dlJson;
        if (kind === "rig") downloadJson("rv-rig.v1.json", serializeRvRigV1(state));
        else downloadJson("slabmath.stamp-spec.v1.json", buildSlabMathSpec(state));
      }
    });

    $("btn-download-rig").addEventListener("click", () => {
      downloadJson("rv-rig.v1.json", serializeRvRigV1(state));
    });
    $("btn-download-slab").addEventListener("click", () => {
      downloadJson("slabmath.stamp-spec.v1.json", buildSlabMathSpec(state));
    });

    syncControlsFromState();
    renderAll();
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  if (typeof window !== "undefined" && typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", initBrowserApp);
    } else {
      initBrowserApp();
    }
  }

  return {
    CHANNELS,
    PRESETS,
    FSM_TABLES,
    PROMPTS,
    DRONE_WIND_LIMIT_KT,
    roundHalfAway,
    fToC,
    createInitialState,
    computeActiveWatts,
    getBusBudgetWatts,
    isDroneWeatherGo,
    computeEnergyMetrics,
    evaluateFsms,
    requestRelayChange,
    enforceHardwareInterlocks,
    applyEmergencyShed,
    buildSlabMathSpec,
    runInt8SlabSweep,
    applyProfileViaFirewall,
    serializeRvRigV1
  };
});
