"""Deterministic safety firewall owning every relay and drone interlock actuation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .fsm import DroneGateState, POWER_RANK, PowerState, RigState, TelemetrySnapshot, detect_stale_sensors


@dataclass
class RelayCommand:
    channel: int
    action: str  # "ON" or "OFF"
    actor: str = "remote_operator"
    reason: str = ""


@dataclass
class FirewallDecision:
    allowed: bool
    code: str
    reason: str
    resulting_channels: dict[int, bool]
    resulting_drone_gate: DroneGateState


class DeterministicFirewall:
    """Deterministic safety gate owning every relay and interlock actuation."""

    @staticmethod
    def evaluate_command(
        rig: dict[str, Any], state: RigState, telemetry: TelemetrySnapshot, cmd: RelayCommand
    ) -> FirewallDecision:
        ch_map = {int(c["channel"]): c for c in rig["channels"]}
        rails = {r["id"]: r for r in rig["power"]["rails"]}
        out_ch = dict(state.active_channels)
        out_drone = state.drone_gate
        if cmd.channel not in ch_map or cmd.action not in ("ON", "OFF"):
            return FirewallDecision(False, "INVALID_COMMAND", "Unknown channel or invalid action.", out_ch, out_drone)
        cfg = ch_map[cmd.channel]
        stale = set(detect_stale_sensors(rig, telemetry))
        ds = rig["droneSafety"]

        if cmd.action == "OFF":
            if cfg["priority"] == "CRITICAL" and cmd.actor != "human_local":
                return FirewallDecision(False, "CRITICAL_NO_REMOTE_OFF", f"Ch {cmd.channel} is CRITICAL; remote OFF refused.", out_ch, out_drone)
            out_ch[cmd.channel] = False
            if cmd.channel == int(ds["interlockChannel"]):
                out_drone = DroneGateState.LOCKED_OFF
            return FirewallDecision(True, "ALLOW", f"Ch {cmd.channel} turned OFF.", out_ch, out_drone)

        is_drone = (
            cfg["priority"] == "INTERLOCKED"
            or bool(cfg.get("requiresPhysicalKey"))
            or cmd.channel == int(ds["interlockChannel"])
        )
        if is_drone:
            if (
                ds.get("auto_arm_allowed") is not False
                or cmd.actor != ds.get("requiredActor", "human_local")
                or not telemetry.drone_physical_key
            ):
                return FirewallDecision(False, "DRONE_NO_AUTO_ARM", "Drone interlock requires human_local actor and physical key.", out_ch, out_drone)
            if {"drone_hw_key", "battery_shunt_adc", "ether_roof"} & stale:
                return FirewallDecision(False, "STALE_SENSOR_UNKNOWN", "Stale drone, weather, or battery sensor locks drone interlock.", out_ch, out_drone)
            if telemetry.wind_kt > float(ds["maxWindKt"]) or (telemetry.rain_active and not ds.get("allowRain", False)):
                return FirewallDecision(False, "DRONE_NO_AUTO_ARM", "Weather gate refused drone arming (high wind or rain).", out_ch, out_drone)
            if POWER_RANK[state.power] < POWER_RANK[PowerState[ds["minPowerState"]]]:
                return FirewallDecision(False, "LOW_VOLTAGE_LOCK", f"Power {state.power.value} below drone minimum.", out_ch, out_drone)

        if state.power == PowerState.STALE_SENSOR_UNKNOWN or "battery_shunt_adc" in stale:
            if cfg["priority"] != "CRITICAL":
                return FirewallDecision(False, "STALE_SENSOR_UNKNOWN", "Stale battery telemetry blocks enabling loads.", out_ch, out_drone)

        if cmd.channel == int(rig["comms"]["starlink"]["channel"]):
            if POWER_RANK[state.power] < POWER_RANK[PowerState[rig["comms"]["starlink"]["minPowerState"]]]:
                return FirewallDecision(False, "LOW_VOLTAGE_LOCK", f"Starlink blocked in {state.power.value}.", out_ch, out_drone)
        if cfg["priority"] in ("SHEDDABLE", "HEAVY_AUX") and state.power in (PowerState.BROWNOUT_SHED, PowerState.HARD_CUTOFF):
            return FirewallDecision(False, "LOW_VOLTAGE_LOCK", f"{cfg['priority']} load blocked in {state.power.value}.", out_ch, out_drone)
        if cfg["priority"] == "HEAVY_AUX" and state.power == PowerState.CONSERVE:
            return FirewallDecision(False, "LOW_VOLTAGE_LOCK", "HEAVY_AUX blocked in CONSERVE.", out_ch, out_drone)

        mgrp = cfg.get("mutexGroup")
        if mgrp:
            for other_num, other_cfg in ch_map.items():
                if other_num != cmd.channel and other_cfg.get("mutexGroup") == mgrp and state.active_channels.get(other_num):
                    return FirewallDecision(False, "MUTUAL_EXCLUSION", f"Mutex group {mgrp!r} already active on ch {other_num}.", out_ch, out_drone)

        rail = rails[cfg["rail"]]
        other_w = sum(
            float(ch_map[n]["watts"])
            for n, on in state.active_channels.items()
            if on and n != cmd.channel and ch_map[n]["rail"] == cfg["rail"]
        )
        projected = float(cfg["watts"]) + other_w
        if projected > float(rail["maxWatts"]):
            return FirewallDecision(False, "POWER_BUDGET_EXCEEDED", f"{rail['id']} projected {projected:.1f}W > {rail['maxWatts']:.1f}W.", out_ch, out_drone)

        out_ch[cmd.channel] = True
        if is_drone:
            out_drone = DroneGateState.HUMAN_KEY_ARMED
        return FirewallDecision(True, "ALLOW", f"Ch {cmd.channel} enabled safely.", out_ch, out_drone)
