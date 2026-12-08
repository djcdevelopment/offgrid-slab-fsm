"""Five orthogonal state machines for off-grid RV power, comms, perimeter, loads, and drone gate."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class PowerState(str, Enum):
    SURPLUS = "SURPLUS"
    BALANCED = "BALANCED"
    CONSERVE = "CONSERVE"
    BROWNOUT_SHED = "BROWNOUT_SHED"
    HARD_CUTOFF = "HARD_CUTOFF"
    STALE_SENSOR_UNKNOWN = "STALE_SENSOR_UNKNOWN"


class CommsState(str, Enum):
    STARLINK_PRIMARY = "STARLINK_PRIMARY"
    CELL_SIM_A = "CELL_SIM_A"
    CELL_SIM_B = "CELL_SIM_B"
    LOCAL_ONLY_SILENT = "LOCAL_ONLY_SILENT"


class PerimeterState(str, Enum):
    QUIET = "QUIET"
    AUDIO_ALERT = "AUDIO_ALERT"
    CAMERA_ACTIVE = "CAMERA_ACTIVE"
    FLOODLIGHT_ENGAGED = "FLOODLIGHT_ENGAGED"


class LoadBusState(str, Enum):
    ALL_NOMINAL = "ALL_NOMINAL"
    AUX_MUTEX_ACTIVE = "AUX_MUTEX_ACTIVE"
    SHED_NONESSENTIAL = "SHED_NONESSENTIAL"
    CRITICAL_ONLY = "CRITICAL_ONLY"


class DroneGateState(str, Enum):
    LOCKED_OFF = "LOCKED_OFF"
    PREFLIGHT_READY = "PREFLIGHT_READY"
    HUMAN_KEY_ARMED = "HUMAN_KEY_ARMED"
    WEATHER_POWER_HOLD = "WEATHER_POWER_HOLD"


POWER_RANK = {
    PowerState.STALE_SENSOR_UNKNOWN: -1,
    PowerState.HARD_CUTOFF: 0,
    PowerState.BROWNOUT_SHED: 1,
    PowerState.CONSERVE: 2,
    PowerState.BALANCED: 3,
    PowerState.SURPLUS: 4,
}


@dataclass
class TelemetrySnapshot:
    ts: float
    battery_v: float | None
    solar_watts: float | None
    load_watts: float | None
    starlink_link_up: bool = True
    sim_a_up: bool = True
    sim_b_up: bool = True
    audio_trigger: bool = False
    motion_detected: bool = False
    night_flag: bool = False
    drone_physical_key: bool = False
    wind_kt: float = 4.0
    rain_active: bool = False
    temp_c: float = 21.0
    pressure_hpa: float = 1013.2
    sensor_ages_sec: dict[str, float] = field(default_factory=dict)


@dataclass
class RigState:
    power: PowerState
    comms: CommsState
    perimeter: PerimeterState
    load_bus: LoadBusState
    drone_gate: DroneGateState
    active_channels: dict[int, bool]
    stale_sensors: list[str] = field(default_factory=list)
    display_dimmed: bool = False


def default_channels(rig: dict[str, Any]) -> dict[int, bool]:
    return {int(c["channel"]): bool(c.get("defaultOn", False)) for c in rig["channels"]}


def detect_stale_sensors(rig: dict[str, Any], telemetry: TelemetrySnapshot) -> list[str]:
    """Fail closed: unknown/missing/negative/expired critical or reported sensors are stale."""
    stale: list[str] = []
    ages = telemetry.sensor_ages_sec
    for s in rig["sensors"]:
        sid, ttl = s["id"], float(s["ttlSec"])
        age = ages.get(sid)
        missing_battery = sid == "battery_shunt_adc" and telemetry.battery_v is None
        must_exist = bool(s.get("critical")) or sid == "ether_roof"
        if missing_battery or (must_exist and age is None):
            stale.append(sid)
        elif age is not None and (age < 0.0 or age > ttl):
            stale.append(sid)
    return stale


def _step_power(rig: dict[str, Any], tel: TelemetrySnapshot, prev: PowerState | None, stale: list[str]) -> PowerState:
    if "battery_shunt_adc" in stale or tel.battery_v is None:
        return PowerState.STALE_SENSOR_UNKNOWN
    v, th = float(tel.battery_v), rig["power"]["voltageThresholds"]
    h = float(th["hysteresisV"])
    if prev is None or prev == PowerState.STALE_SENSOR_UNKNOWN:
        if v <= th["hardCutoff"]: return PowerState.HARD_CUTOFF
        if v <= th["brownoutShed"]: return PowerState.BROWNOUT_SHED
        if v < th["balanced"]: return PowerState.CONSERVE
        return PowerState.BALANCED if v < th["surplus"] else PowerState.SURPLUS
    if v <= th["hardCutoff"]: return PowerState.HARD_CUTOFF
    if v <= th["brownoutShed"]:
        return PowerState.HARD_CUTOFF if prev == PowerState.HARD_CUTOFF and v < th["hardCutoff"] + h else PowerState.BROWNOUT_SHED
    if prev == PowerState.HARD_CUTOFF and v < th["hardCutoff"] + h: return PowerState.HARD_CUTOFF
    if prev == PowerState.BROWNOUT_SHED and v < th["brownoutShed"] + h: return PowerState.BROWNOUT_SHED
    if v <= th["conserve"]: return PowerState.CONSERVE
    if prev == PowerState.CONSERVE and v < th["balanced"]: return PowerState.CONSERVE
    if v >= th["surplus"]: return PowerState.SURPLUS
    if prev == PowerState.SURPLUS and v >= th["surplus"] - h: return PowerState.SURPLUS
    return PowerState.BALANCED


def step_orthogonal_fsms(rig: dict[str, Any], telemetry: TelemetrySnapshot, prev_state: RigState | None = None) -> RigState:
    """Advance all 5 orthogonal FSMs deterministically and apply fail-closed sheds."""
    stale = detect_stale_sensors(rig, telemetry)
    power = _step_power(rig, telemetry, prev_state.power if prev_state else None, stale)
    ch_map = {int(c["channel"]): c for c in rig["channels"]}
    active = dict(prev_state.active_channels) if prev_state else default_channels(rig)
    sl_ch = int(rig["comms"]["starlink"]["channel"])

    if power in (PowerState.HARD_CUTOFF, PowerState.STALE_SENSOR_UNKNOWN):
        for num, cfg in ch_map.items():
            if cfg["priority"] != "CRITICAL": active[num] = False
    elif power == PowerState.BROWNOUT_SHED:
        for num, cfg in ch_map.items():
            if cfg["priority"] in ("SHEDDABLE", "HEAVY_AUX", "INTERLOCKED"): active[num] = False
    elif power == PowerState.CONSERVE:
        active[sl_ch] = False
        for num, cfg in ch_map.items():
            if cfg["priority"] in ("HEAVY_AUX", "INTERLOCKED"): active[num] = False

    sl_min = POWER_RANK[PowerState[rig["comms"]["starlink"]["minPowerState"]]]
    rt_min = POWER_RANK[PowerState[rig["comms"]["router"]["minPowerState"]]]
    if POWER_RANK[power] >= sl_min and telemetry.starlink_link_up and active.get(sl_ch, False):
        comms = CommsState.STARLINK_PRIMARY
    elif POWER_RANK[power] >= rt_min and telemetry.sim_a_up:
        comms = CommsState.CELL_SIM_A
    elif POWER_RANK[power] >= rt_min and telemetry.sim_b_up:
        comms = CommsState.CELL_SIM_B
    else:
        comms = CommsState.LOCAL_ONLY_SILENT

    if power in (PowerState.HARD_CUTOFF, PowerState.STALE_SENSOR_UNKNOWN):
        perimeter = PerimeterState.QUIET
    elif telemetry.motion_detected and telemetry.night_flag and POWER_RANK[power] >= POWER_RANK[PowerState.BALANCED]:
        perimeter = PerimeterState.FLOODLIGHT_ENGAGED
    elif telemetry.motion_detected:
        perimeter = PerimeterState.CAMERA_ACTIVE
    elif telemetry.audio_trigger:
        perimeter = PerimeterState.AUDIO_ALERT
    else:
        perimeter = PerimeterState.QUIET

    if power in (PowerState.HARD_CUTOFF, PowerState.STALE_SENSOR_UNKNOWN):
        load_bus = LoadBusState.CRITICAL_ONLY
    elif power in (PowerState.BROWNOUT_SHED, PowerState.CONSERVE):
        load_bus = LoadBusState.SHED_NONESSENTIAL
    elif any(active.get(num) and cfg.get("mutexGroup") for num, cfg in ch_map.items()):
        load_bus = LoadBusState.AUX_MUTEX_ACTIVE
    else:
        load_bus = LoadBusState.ALL_NOMINAL

    ds = rig["droneSafety"]
    drone_ch = int(ds["interlockChannel"])
    weather_bad = telemetry.wind_kt > float(ds["maxWindKt"]) or (telemetry.rain_active and not ds.get("allowRain", False))
    if power in (PowerState.HARD_CUTOFF, PowerState.STALE_SENSOR_UNKNOWN) or "drone_hw_key" in stale:
        drone_gate, active[drone_ch] = DroneGateState.LOCKED_OFF, False
    elif weather_bad or "ether_roof" in stale or POWER_RANK[power] < POWER_RANK[PowerState[ds["minPowerState"]]]:
        drone_gate, active[drone_ch] = DroneGateState.WEATHER_POWER_HOLD, False
    elif prev_state and prev_state.drone_gate == DroneGateState.HUMAN_KEY_ARMED and telemetry.drone_physical_key:
        drone_gate = DroneGateState.HUMAN_KEY_ARMED
    else:
        drone_gate, active[drone_ch] = DroneGateState.PREFLIGHT_READY, False

    dim_states = set(rig.get("compute", {}).get("display", {}).get("dimInPowerStates", []))
    dimmed = power.value in dim_states or power == PowerState.STALE_SENSOR_UNKNOWN
    return RigState(power, comms, perimeter, load_bus, drone_gate, active, stale, dimmed)


from .firewall import DeterministicFirewall, FirewallDecision, RelayCommand  # noqa: E402,F401
