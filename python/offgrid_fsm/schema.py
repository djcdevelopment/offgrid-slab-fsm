"""Rig manifest validator (`offgrid-slab-fsm.rig.v1`) and SlabMath v1 exporter."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

RIG_SCHEMA_VERSION = "offgrid-slab-fsm.rig.v1"
SLABMATH_SCHEMA_VERSION = "slabmath.stamp-spec.v1"
VALID_PRIORITIES = frozenset({"CRITICAL", "ESSENTIAL", "SHEDDABLE", "HEAVY_AUX", "INTERLOCKED"})
THRESHOLD_KEYS = ("surplus", "balanced", "conserve", "brownoutShed", "hardCutoff", "hysteresisV")


class RigValidationError(ValueError):
    """Raised when an off-grid rig manifest violates schema or safety invariants."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


def _is_pos_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0


def validate_rig(rig: dict[str, Any]) -> list[str]:
    """Return a list of schema/safety violations (empty list means valid)."""
    errors: list[str] = []
    if not isinstance(rig, dict):
        return ["Rig manifest root must be a JSON object."]
    if rig.get("schemaVersion") != RIG_SCHEMA_VERSION:
        errors.append(f"schemaVersion must equal {RIG_SCHEMA_VERSION!r}.")
    for key in ("rigId", "name"):
        if not isinstance(rig.get(key), str) or not rig[key].strip():
            errors.append(f"Missing non-empty string field {key!r}.")

    power, rail_ids = rig.get("power"), set()
    if not isinstance(power, dict):
        errors.append("Missing 'power' object.")
    else:
        for nk in ("solarMaxWatts", "batteryVoltageNominal", "batteryCapacityWh"):
            if not _is_pos_num(power.get(nk)):
                errors.append(f"power.{nk} must be a positive number.")
        th = power.get("voltageThresholds")
        if not isinstance(th, dict):
            errors.append("Missing 'power.voltageThresholds' object.")
        else:
            missing = [k for k in THRESHOLD_KEYS if not isinstance(th.get(k), (int, float)) or isinstance(th.get(k), bool)]
            if missing:
                errors.append(f"Missing numeric voltageThresholds keys: {missing}.")
            else:
                order = [th["surplus"], th["balanced"], th["conserve"], th["brownoutShed"], th["hardCutoff"]]
                if any(order[i] <= order[i + 1] for i in range(len(order) - 1)):
                    errors.append("voltageThresholds must strictly decrease surplus > balanced > conserve > brownoutShed > hardCutoff.")
                if th["hysteresisV"] <= 0:
                    errors.append("voltageThresholds.hysteresisV must be > 0.")
        rails = power.get("rails")
        if not isinstance(rails, list) or not rails:
            errors.append("power.rails must be a non-empty list.")
        else:
            for i, rail in enumerate(rails):
                rid = rail.get("id") if isinstance(rail, dict) else None
                if not isinstance(rid, str) or not rid: errors.append(f"power.rails[{i}] missing string 'id'.")
                elif rid in rail_ids: errors.append(f"Duplicate power rail id {rid!r}.")
                else: rail_ids.add(rid)
                if not isinstance(rail, dict) or not _is_pos_num(rail.get("maxWatts")):
                    errors.append(f"power.rails[{i}] maxWatts must be > 0.")

    drone = rig.get("droneSafety")
    if not isinstance(drone, dict) or drone.get("auto_arm_allowed") is not False:
        errors.append("droneSafety.auto_arm_allowed must be explicitly false (fail-closed).")

    sensors, sensor_ids = rig.get("sensors"), set()
    if not isinstance(sensors, list) or not sensors:
        errors.append("sensors must be a non-empty list.")
    else:
        for i, s in enumerate(sensors):
            sid = s.get("id") if isinstance(s, dict) else None
            if not isinstance(sid, str) or not sid: errors.append(f"sensors[{i}] missing string 'id'.")
            elif sid in sensor_ids: errors.append(f"Duplicate sensor id {sid!r}.")
            else: sensor_ids.add(sid)
            if not isinstance(s, dict) or not _is_pos_num(s.get("ttlSec")):
                errors.append(f"sensors[{i}] ttlSec must be > 0.")
        for req_s in ("battery_shunt_adc", "drone_hw_key"):
            if req_s not in sensor_ids:
                errors.append(f"Required safety sensor {req_s!r} missing from sensors.")

    channels, seen_ch, seen_gpio = rig.get("channels"), set(), set()
    if not isinstance(channels, list) or not channels:
        errors.append("channels must be a non-empty list.")
    else:
        for i, ch in enumerate(channels):
            if not isinstance(ch, dict):
                errors.append(f"channels[{i}] must be an object.")
                continue
            num, pin = ch.get("channel"), ch.get("gpioPin")
            if not isinstance(num, int) or isinstance(num, bool) or not (1 <= num <= 16):
                errors.append(f"channels[{i}].channel must be integer 1..16.")
            elif num in seen_ch: errors.append(f"Duplicate channel number {num}.")
            else: seen_ch.add(num)
            if not isinstance(pin, int) or isinstance(pin, bool) or pin < 0:
                errors.append(f"channels[{i}].gpioPin must be non-negative integer.")
            elif pin in seen_gpio: errors.append(f"Duplicate GPIO pin {pin}.")
            else: seen_gpio.add(pin)
            prio = ch.get("priority")
            if prio not in VALID_PRIORITIES: errors.append(f"Channel {num} invalid priority {prio!r}.")
            if prio == "INTERLOCKED" and ch.get("requiresPhysicalKey") is not True:
                errors.append(f"INTERLOCKED channel {num} must set requiresPhysicalKey=true.")
            watts = ch.get("watts")
            if not isinstance(watts, (int, float)) or isinstance(watts, bool) or watts < 0:
                errors.append(f"Channel {num} watts must be >= 0.")
            if rail_ids and ch.get("rail") not in rail_ids:
                errors.append(f"Channel {num} references unknown rail {ch.get('rail')!r}.")

    comms = rig.get("comms")
    if isinstance(comms, dict):
        for key in ("starlink", "router", "etherBus"):
            cnum = comms.get(key, {}).get("channel") if isinstance(comms.get(key), dict) else None
            if cnum is not None and seen_ch and cnum not in seen_ch:
                errors.append(f"comms.{key}.channel={cnum} not found in channels.")
    return errors


def load_rig(path: str | Path) -> dict[str, Any]:
    """Load and validate an off-grid rig JSON file, failing loudly on errors."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    errors = validate_rig(raw)
    if errors:
        raise RigValidationError(errors)
    return raw


def export_slabmath_spec(rig: dict[str, Any]) -> dict[str, Any]:
    """Export a valid `slabmath.stamp-spec.v1` sweep specification from a rig manifest."""
    errors = validate_rig(rig)
    if errors:
        raise RigValidationError(errors)
    solar_max, cap_wh = float(rig["power"]["solarMaxWatts"]), float(rig["power"]["batteryCapacityWh"])
    th = rig["power"]["voltageThresholds"]
    return {
        "schemaVersion": SLABMATH_SCHEMA_VERSION,
        "id": f"{rig['rigId']}-sweep".lower(),
        "title": f"{rig['name']} — Operating Mode Sweep",
        "description": "Deterministic SlabMath sweep of solar, battery voltage, comms, cameras, and load tiers.",
        "precision": "int8",
        "maxPermutations": 4096,
        "primaryObjectives": ["runtime_hours", "battery_stress"],
        "wheels": [
            {"id": "solar_watts", "label": "Solar Input (W)", "kind": "value_range", "min": 0, "max": solar_max, "steps": 7, "unit": "W"},
            {"id": "battery_v", "label": "Battery Voltage (V)", "kind": "value_range", "min": 11.4, "max": 13.8, "steps": 7, "unit": "V"},
            {"id": "comms_mode", "label": "Comms Mode", "kind": "category", "options": [
                {"value": "starlink_cell", "label": "Starlink + Multi-SIM", "numeric": 49.5},
                {"value": "starlink_standby", "label": "Starlink Standby + SIM", "numeric": 25.5},
                {"value": "cell_only", "label": "Multi-SIM Cellular Only", "numeric": 7.5},
                {"value": "local_only", "label": "Local Only Silent", "numeric": 0.0},
            ]},
            {"id": "camera_duty", "label": "Camera Duty", "kind": "category", "options": [
                {"value": "full_dual", "label": "Dual Cat5e 24/7", "numeric": 12.0},
                {"value": "motion_dual", "label": "Dual Motion Triggered", "numeric": 7.5},
                {"value": "north_only", "label": "North Essential Only", "numeric": 6.0},
                {"value": "sleep", "label": "Cameras Sleeping", "numeric": 0.0},
            ]},
            {"id": "load_tier", "label": "Load Bus Tier", "kind": "category", "options": [
                {"value": "all_aux", "label": "All Nominal + 16V Aux", "numeric": 46.0},
                {"value": "standard", "label": "Standard Camp Loads", "numeric": 22.0},
                {"value": "essential_only", "label": "Essential + Display Dim", "numeric": 11.0},
                {"value": "critical_shed", "label": "Critical Pi+Router Shed", "numeric": 6.5},
            ]},
        ],
        "derivedFeatures": [
            {"id": "low_volt_flag", "label": "Low Voltage (< Conserve)", "op": "step_lt", "args": ["battery_v"], "threshold": float(th["conserve"])},
            {"id": "high_solar_flag", "label": "Strong Solar (> 80W)", "op": "step_gt", "args": ["solar_watts"], "threshold": 80.0},
        ],
        "rules": [
            {"id": "net_watts", "label": "Net Power Balance", "unit": "W", "goal": "maximize", "bias": -6.5,
             "weights": {"solar_watts": 1.0, "comms_mode": -1.0, "camera_duty": -1.0, "load_tier": -1.0},
             "constraint": {"min": -65.0, "max": None}},
            {"id": "runtime_hours", "label": "Projected Runtime", "unit": "h", "goal": "maximize", "bias": round(cap_wh / 160.0, 2),
             "weights": {"solar_watts": 0.14, "battery_v": 4.2, "comms_mode": -0.22, "camera_duty": -0.35, "load_tier": -0.26, "low_volt_flag": -8.0, "high_solar_flag": 6.0},
             "constraint": {"min": 8.0, "max": None}},
            {"id": "coverage_score", "label": "Comms & Perimeter Coverage", "unit": "pts", "goal": "maximize", "bias": 15.0,
             "weights": {"comms_mode=starlink_cell": 42.0, "comms_mode=starlink_standby": 28.0, "comms_mode=cell_only": 18.0,
                         "camera_duty=full_dual": 28.0, "camera_duty=motion_dual": 22.0, "camera_duty=north_only": 14.0,
                         "load_tier=all_aux": 12.0, "load_tier=standard": 10.0, "load_tier=essential_only": 5.0},
             "constraint": {"min": 25.0, "max": None}},
            {"id": "battery_stress", "label": "Battery & Brownout Stress", "unit": "pts", "goal": "minimize", "bias": 140.0,
             "weights": {"battery_v": -10.0, "solar_watts": -0.18, "comms_mode": 0.45, "camera_duty": 0.5, "load_tier": 0.55, "low_volt_flag": 22.0},
             "constraint": {"min": None, "max": 75.0}},
        ],
    }
