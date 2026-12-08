"""Zero-dependency CLI for offgrid-slab-fsm (Linux Pi & Windows 10 compatible)."""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
from pathlib import Path
from typing import Any

from .fsm import (
    CommsState,
    DeterministicFirewall,
    DroneGateState,
    LoadBusState,
    PerimeterState,
    PowerState,
    RelayCommand,
    RigState,
    TelemetrySnapshot,
    step_orthogonal_fsms,
)
from .jepa_predictor import train_cliff_predictor, verify_weights_parity
from .schema import RigValidationError, export_slabmath_spec, load_rig, validate_rig
from .slab_engine import default_slab_path, read_slab, sweep_operating_modes, write_slab


def _fresh_ages(rig: dict[str, Any]) -> dict[str, float]:
    return {s["id"]: 1.0 for s in rig["sensors"]}


def _state_to_slab(state: RigState, tel: TelemetrySnapshot) -> dict[str, Any]:
    mask = sum((1 << (ch - 1)) for ch, on in state.active_channels.items() if on)
    flags = (1 if state.display_dimmed else 0) | (2 if state.stale_sensors else 0)
    return {
        "flags": flags,
        "ttl_ms": 15000,
        "relay_mask": mask,
        "power_idx": list(PowerState).index(state.power),
        "comms_idx": list(CommsState).index(state.comms),
        "perimeter_idx": list(PerimeterState).index(state.perimeter),
        "load_bus_idx": list(LoadBusState).index(state.load_bus),
        "drone_gate_idx": list(DroneGateState).index(state.drone_gate),
        "battery_v": float(tel.battery_v or 0.0),
        "solar_w": float(tel.solar_watts or 0.0),
        "load_w": float(tel.load_watts or 0.0),
        "wind_kt": float(tel.wind_kt),
        "temp_c": float(tel.temp_c),
        "cliff_prob": 0.0,
    }


def cmd_doctor(args: argparse.Namespace) -> int:
    try:
        import numpy  # type: ignore[import-not-found]
        numpy_ver = getattr(numpy, "__version__", "installed")
    except ImportError:
        numpy_ver = None
    slab_p = default_slab_path()
    report: dict[str, Any] = {
        "ok": sys.version_info >= (3, 10),
        "python": platform.python_version(),
        "os": platform.system(),
        "machine": platform.machine(),
        "numpy": numpy_ver or "not_installed (pure_python active)",
        "default_slab_path": str(slab_p),
        "slab_dir_writable": os.access(slab_p.parent, os.W_OK),
    }
    if args.rig:
        raw = json.loads(Path(args.rig).read_text(encoding="utf-8"))
        errs = validate_rig(raw)
        report["rig_valid"] = not errs
        report["rig_errors"] = errs
        report["ok"] = report["ok"] and not errs
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


def cmd_validate(args: argparse.Namespace) -> int:
    raw = json.loads(Path(args.rig).read_text(encoding="utf-8"))
    errs = validate_rig(raw)
    out = {"valid": not errs, "rigId": raw.get("rigId"), "channelCount": len(raw.get("channels", [])), "errors": errs}
    print(json.dumps(out, indent=2))
    return 0 if not errs else 1


def cmd_simulate(args: argparse.Namespace) -> int:
    rig = load_rig(args.rig)
    fresh = _fresh_ages(rig)
    scenarios = [
        ("sunny_surplus", TelemetrySnapshot(1.0, 13.6, 155.0, 66.0, sensor_ages_sec=dict(fresh)), RelayCommand(9, "ON", "remote_operator")),
        ("evening_conserve", TelemetrySnapshot(2.0, 12.0, 5.0, 74.0, night_flag=True, motion_detected=True, sensor_ages_sec=dict(fresh)), RelayCommand(5, "ON", "remote_operator")),
        ("brownout_shed", TelemetrySnapshot(3.0, 11.6, 0.0, 28.0, night_flag=True, sensor_ages_sec=dict(fresh)), RelayCommand(12, "ON", "remote_operator")),
        ("stale_shunt_failclosed", TelemetrySnapshot(4.0, 13.0, 80.0, 30.0, sensor_ages_sec={**fresh, "battery_shunt_adc": 45.0}), RelayCommand(8, "ON", "remote_operator")),
        ("high_wind_drone_hold", TelemetrySnapshot(5.0, 13.5, 130.0, 48.0, wind_kt=24.0, drone_physical_key=True, sensor_ages_sec=dict(fresh)), RelayCommand(16, "ON", "human_local")),
        ("local_key_drone_arm", TelemetrySnapshot(6.0, 13.5, 130.0, 48.0, wind_kt=6.0, drone_physical_key=True, sensor_ages_sec=dict(fresh)), RelayCommand(16, "ON", "human_local")),
    ]
    state: RigState | None = None
    trace: list[dict[str, Any]] = []
    for label, tel, cmd in scenarios:
        state = step_orthogonal_fsms(rig, tel, state)
        dec = DeterministicFirewall.evaluate_command(rig, state, tel, cmd)
        state.active_channels = dec.resulting_channels
        state.drone_gate = dec.resulting_drone_gate
        trace.append({
            "scenario": label, "power": state.power.value, "comms": state.comms.value,
            "perimeter": state.perimeter.value, "load_bus": state.load_bus.value,
            "drone_gate": state.drone_gate.value, "display_dimmed": state.display_dimmed,
            "firewall": {"channel": cmd.channel, "action": cmd.action, "actor": cmd.actor, "allowed": dec.allowed, "code": dec.code},
        })
    result: dict[str, Any] = {"rigId": rig["rigId"], "steps": trace}
    if args.slab_path and state is not None:
        write_slab(args.slab_path, _state_to_slab(state, scenarios[-1][1]))
        result["slab_readback"] = read_slab(args.slab_path)
    print(json.dumps(result, indent=2))
    return 0


def cmd_sweep(args: argparse.Namespace) -> int:
    rig = load_rig(args.rig)
    tel = TelemetrySnapshot(1.0, args.battery_v, args.solar, args.load, sensor_ages_sec=_fresh_ages(rig))
    out = sweep_operating_modes(rig, tel, precision=args.precision, top_k=args.top)
    print(json.dumps(out, indent=2))
    return 0


def cmd_train_jepa(args: argparse.Namespace) -> int:
    doc = train_cliff_predictor(args.jsonl, out_path=args.out)
    parity_ok = verify_weights_parity(doc)
    summary = {
        "schemaVersion": doc["schemaVersion"], "advisory_only": doc["advisory_only"],
        "temperature": doc["temperature"], "metrics": doc["metrics"],
        "golden_sha256": doc["golden_sha256"], "golden_parity_ok": parity_ok,
        "written_to": str(args.out) if args.out else None,
    }
    print(json.dumps(summary, indent=2))
    return 0 if parity_ok else 1


def cmd_export_slabmath(args: argparse.Namespace) -> int:
    rig = load_rig(args.rig)
    spec = export_slabmath_spec(rig)
    payload = json.dumps(spec, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(payload, encoding="utf-8")
        print(json.dumps({"exported": str(args.out), "schemaVersion": spec["schemaVersion"], "id": spec["id"]}, indent=2))
    else:
        print(payload, end="")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="offgrid-fsm", description="Off-Grid RV Slab-FSM Edge Runtime")
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("doctor", help="Check runtime environment and optional rig manifest")
    d.add_argument("--rig", help="Optional rig JSON manifest to validate")
    d.set_defaults(func=cmd_doctor)
    v = sub.add_parser("validate", help="Validate rig JSON manifest")
    v.add_argument("rig", help="Path to rig JSON manifest")
    v.set_defaults(func=cmd_validate)
    s = sub.add_parser("simulate", help="Run orthogonal FSM + deterministic firewall scenarios")
    s.add_argument("rig", help="Path to rig JSON manifest")
    s.add_argument("--slab-path", help="Optional path to write & verify 128B RVSLAB01 seqlock slab")
    s.set_defaults(func=cmd_simulate)
    w = sub.add_parser("sweep", help="Run SlabMath INT8/FP64 operating-mode sweep")
    w.add_argument("rig", help="Path to rig JSON manifest")
    w.add_argument("--precision", choices=("int8", "fp64"), default="int8")
    w.add_argument("--solar", type=float, default=120.0)
    w.add_argument("--battery-v", type=float, default=12.8)
    w.add_argument("--load", type=float, default=52.0)
    w.add_argument("--top", type=int, default=5)
    w.set_defaults(func=cmd_sweep)
    j = sub.add_parser("train-jepa", help="Train calibrated IRLS advisory cliff predictor")
    j.add_argument("jsonl", help="Path to chronological transitions JSONL")
    j.add_argument("--out", help="Optional output path for weights.v1.json")
    j.set_defaults(func=cmd_train_jepa)
    e = sub.add_parser("export-slabmath", help="Export slabmath.stamp-spec.v1 JSON from rig manifest")
    e.add_argument("rig", help="Path to rig JSON manifest")
    e.add_argument("--out", help="Optional output file path")
    e.set_defaults(func=cmd_export_slabmath)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (RigValidationError, ValueError, OSError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1
