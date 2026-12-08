"""SlabMath-compatible INT8/FP64 operating-mode sweep engine (0-dependency stdlib)."""

from __future__ import annotations

import math
from typing import Any

from .fsm import TelemetrySnapshot, detect_stale_sensors
from .seqlock import SLAB_MAGIC, SLAB_SIZE, SlabReadError, default_slab_path, read_slab, write_slab  # noqa: F401

try:
    import numpy as _np  # type: ignore[import-not-found]
except ImportError:
    _np = None

COMMS_MODES = (("starlink_cell", 49.5, 42.0), ("starlink_standby", 25.5, 28.0), ("cell_only", 7.5, 18.0), ("local_only", 0.0, 4.0))
CAM_DUTIES = (("full_dual", 12.0, 28.0), ("motion_dual", 7.5, 22.0), ("north_only", 6.0, 14.0), ("sleep", 0.0, 2.0))
SHED_LEVELS = (("all_aux", 28.0, 12.0), ("standard", 16.0, 10.0), ("essential_only", 9.0, 5.0), ("critical_shed", 0.0, 1.0))
AUX_LEVELS = (("aux_off", 0.0, 0.0), ("aux_24w", 24.0, 6.0))
SOLAR_SCENARIOS = (("current", 1.0), ("cloud_50pct", 0.5), ("clear_surge", 1.25))


def round_half_away(x: float) -> int:
    """Exact SlabMath tie-away-from-zero rounding."""
    return math.floor(x + 0.5) if x >= 0.0 else -math.floor(-x + 0.5)


def quantize_symmetric_int8(A: list[list[float]], B: list[list[float]]) -> tuple[list[list[int]], list[list[int]], list[float], list[float]]:
    """Exact slabmath.stamp-spec.v1 symmetric INT8 quantization (Q_max = 127)."""
    qmax = 127.0
    k_cols, m_rules = len(A[0]), len(B[0])
    sA = []
    for k in range(k_cols):
        mx = max(abs(row[k]) for row in A)
        sA.append(mx / qmax if mx > 0.0 else 0.0)
    A_q = [[0 if sA[k] == 0.0 else max(-127, min(127, round_half_away(row[k] / sA[k]))) for k in range(k_cols)] for row in A]
    B_scaled = [[sA[k] * B[k][m] for m in range(m_rules)] for k in range(k_cols)]
    sB = []
    for m in range(m_rules):
        mx = max(abs(B_scaled[k][m]) for k in range(k_cols))
        sB.append(mx / qmax if mx > 0.0 else 1.0)
    B_q = [[max(-127, min(127, round_half_away(B_scaled[k][m] / sB[m]))) for m in range(m_rules)] for k in range(k_cols)]
    return A_q, B_q, sA, sB


def _matmul(A: list[list[float]], B: list[list[float]], bias: list[float], scales: list[float] | None, use_numpy: bool) -> list[list[float]]:
    if use_numpy and _np is not None:
        arr_a = _np.asarray(A, dtype=_np.int32 if scales is not None else _np.float64)
        arr_b = _np.asarray(B, dtype=_np.int32 if scales is not None else _np.float64)
        prod = (arr_a @ arr_b).astype(_np.float64)
        if scales is not None:
            prod = prod * _np.asarray(scales, dtype=_np.float64)[None, :]
        return (prod + _np.asarray(bias, dtype=_np.float64)[None, :]).tolist()
    m_rules, k_cols = len(B[0]), len(B)
    return [
        [float((sum(row[k] * B[k][m] for k in range(k_cols)) * scales[m] if scales is not None else sum(row[k] * B[k][m] for k in range(k_cols))) + bias[m]) for m in range(m_rules)]
        for row in A
    ]


def sweep_operating_modes(
    rig: dict[str, Any], telemetry: TelemetrySnapshot, precision: str = "int8", top_k: int = 5, use_numpy: bool = True
) -> dict[str, Any]:
    """Sweep RV operating combinations using INT8 or FP64 with exact FP64 parity audit."""
    if precision not in ("int8", "fp64"):
        raise ValueError(f"Unsupported precision {precision!r}")
    stale = detect_stale_sensors(rig, telemetry)
    is_stale = "battery_shunt_adc" in stale or telemetry.battery_v is None
    bat_v = 11.5 if is_stale else float(telemetry.battery_v)
    base_solar = 0.0 if (is_stale or telemetry.solar_watts is None) else float(telemetry.solar_watts)
    cap_wh, solar_max = float(rig["power"]["batteryCapacityWh"]), float(rig["power"]["solarMaxWatts"])
    idle_w = float(rig["compute"]["idleWatts"])
    low_v = 1.0 if bat_v < float(rig["power"]["voltageThresholds"]["conserve"]) else 0.0

    bat_delta = bat_v - 12.6
    meta: list[dict[str, Any]] = []
    A: list[list[float]] = []
    for cname, cw, ccov in COMMS_MODES:
        for dname, dw, dcov in CAM_DUTIES:
            for sname, sw, scov in SHED_LEVELS:
                for aname, aw, acov in AUX_LEVELS:
                    for fname, fmult in SOLAR_SCENARIOS:
                        sol = min(solar_max, base_solar * fmult)
                        tot_load = idle_w + cw + dw + sw + aw
                        A.append([sol, bat_delta, tot_load, ccov + dcov + scov + acov, low_v])
                        meta.append({"comms": cname, "cameras": dname, "load_shed": sname, "aux": aname, "solar_case": fname, "solar_w": round(sol, 1), "load_w": round(tot_load, 1)})

    B = [[1.0, 0.14, 0.0, -0.18], [0.0, 10.0, 0.0, -14.0], [-1.0, -0.25, 0.0, 0.52], [0.0, 0.0, 1.0, 0.0], [0.0, -8.0, 0.0, 22.0]]
    bias = [0.0, round(cap_wh / 40.0, 2), 15.0, 28.0]
    C_fp64 = _matmul(A, B, bias, None, use_numpy=use_numpy)
    A_q, B_q, _, sB = quantize_symmetric_int8(A, B)
    C_int8 = _matmul(A_q, B_q, bias, sB, use_numpy=use_numpy)
    C_sel = C_int8 if precision == "int8" else C_fp64

    def _feasible(idx: int, mat: list[list[float]]) -> bool:
        if is_stale and (meta[idx]["comms"].startswith("starlink") or meta[idx]["aux"] != "aux_off"):
            return False
        net_w, rt_h, cov_s, stress = mat[idx]
        return net_w >= -65.0 and rt_h >= 8.0 and cov_s >= 20.0 and stress <= 75.0

    def _rank_key(idx: int, mat: list[list[float]]) -> tuple[float, float, int]:
        return (-(mat[idx][1] + 0.12 * mat[idx][2]), mat[idx][3], idx)

    feas_sel = sorted((i for i in range(len(meta)) if _feasible(i, C_sel)), key=lambda i: _rank_key(i, C_sel))
    feas_fp = sorted((i for i in range(len(meta)) if _feasible(i, C_fp64)), key=lambda i: _rank_key(i, C_fp64))
    max_abs = max(abs(C_int8[i][m] - C_fp64[i][m]) for i in range(len(meta)) for m in range(4))
    top1_match = (feas_sel[0] == feas_fp[0]) if (feas_sel and feas_fp) else (not feas_sel and not feas_fp)

    pareto = [
        i for i in feas_sel
        if not any(C_sel[j][1] >= C_sel[i][1] and C_sel[j][3] <= C_sel[i][3] and (C_sel[j][1] > C_sel[i][1] or C_sel[j][3] < C_sel[i][3]) for j in feas_sel)
    ]

    def _fmt(i: int) -> dict[str, Any]:
        return {**meta[i], "net_watts": round(C_sel[i][0], 2), "runtime_hours": round(C_sel[i][1], 2), "coverage_score": round(C_sel[i][2], 2), "battery_stress": round(C_sel[i][3], 2)}

    return {
        "precision": precision,
        "backend": "numpy" if (use_numpy and _np is not None) else "pure_python",
        "stale_telemetry": is_stale,
        "total_modes": len(meta),
        "feasible_count": len(feas_sel),
        "pareto_count": len(pareto),
        "top_modes": [_fmt(i) for i in feas_sel[:top_k]],
        "pareto_front": [_fmt(i) for i in pareto[:top_k]],
        "parity": {"max_abs_err": round(max_abs, 6), "top1_match": top1_match},
    }
