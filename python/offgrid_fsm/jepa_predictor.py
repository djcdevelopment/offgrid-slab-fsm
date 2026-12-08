"""Zero-dependency calibrated logistic-ridge IRLS JEPA cliff predictor (advisory only)."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

WEIGHTS_SCHEMA_VERSION = "offgrid-slab-fsm.jepa-weights.v1"
FEATURE_NAMES = (
    "bias", "battery_v_norm", "solar_w_norm", "load_w_norm", "net_w_norm",
    "starlink_on", "cameras_on", "night_flag", "temp_norm", "stale_count",
)
GOLDEN_RECORDS: tuple[dict[str, Any], ...] = (
    {"label": "sunny_surplus", "battery_v": 13.6, "solar_w": 150.0, "load_w": 45.0, "starlink_on": True, "cameras_on": 2, "night_flag": False, "temp_c": 23.0, "stale_count": 0},
    {"label": "cloudy_balanced", "battery_v": 12.75, "solar_w": 35.0, "load_w": 50.0, "starlink_on": True, "cameras_on": 2, "night_flag": False, "temp_c": 19.0, "stale_count": 0},
    {"label": "evening_starlink_drain", "battery_v": 12.15, "solar_w": 0.0, "load_w": 82.0, "starlink_on": True, "cameras_on": 2, "night_flag": True, "temp_c": 14.0, "stale_count": 0},
    {"label": "night_brownout_cliff", "battery_v": 11.65, "solar_w": 0.0, "load_w": 72.0, "starlink_on": True, "cameras_on": 2, "night_flag": True, "temp_c": 10.0, "stale_count": 0},
    {"label": "stale_sensor_unknown", "battery_v": None, "solar_w": None, "load_w": None, "starlink_on": False, "cameras_on": 1, "night_flag": True, "temp_c": 12.0, "stale_count": 2},
)


def _sigmoid(z: float) -> float:
    return (1.0 - 1e-15) if z >= 35.0 else (1e-15 if z <= -35.0 else 1.0 / (1.0 + math.exp(-z)))


def extract_features(record: dict[str, Any]) -> list[float]:
    """Build 10-element feature vector; missing telemetry fails closed toward higher risk."""
    stale = float(record.get("stale_count", 0))
    bat_v = record.get("battery_v")
    if bat_v is None:
        bat_norm, stale = -2.0, stale + 1.0
    else:
        bat_norm = (float(bat_v) - 12.6) / 1.0
    sol_w = 0.0 if record.get("solar_w") is None else float(record["solar_w"])
    load_w = 85.0 if record.get("load_w") is None else float(record["load_w"])
    temp_c = 20.0 if record.get("temp_c") is None else float(record["temp_c"])
    return [
        1.0, bat_norm, sol_w / 180.0, load_w / 100.0, (sol_w - load_w) / 100.0,
        1.0 if record.get("starlink_on") else 0.0, min(2.0, float(record.get("cameras_on", 0))) / 2.0,
        1.0 if record.get("night_flag") else 0.0, (temp_c - 20.0) / 25.0, min(stale, 5.0) / 5.0,
    ]


def _solve_linear(A: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            raise ValueError("Singular Hessian encountered during IRLS solve.")
        M[col], M[piv] = M[piv], M[col]
        diag = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= diag
        for r in range(n):
            if r != col and M[r][col] != 0.0:
                fac = M[r][col]
                for j in range(col, n + 1):
                    M[r][j] -= fac * M[col][j]
    return [M[i][n] for i in range(n)]


def _fit_irls(X: list[list[float]], y: list[int], l2: float = 0.5, iters: int = 12) -> list[float]:
    d = len(X[0])
    w = [0.0] * d
    for _ in range(iters):
        grad, hess = [0.0] * d, [[0.0] * d for _ in range(d)]
        for xi, yi in zip(X, y):
            p = _sigmoid(sum(wj * xij for wj, xij in zip(w, xi)))
            err, wt = p - float(yi), max(p * (1.0 - p), 1e-6)
            for j in range(d):
                grad[j] += err * xi[j]
                for k in range(j, d):
                    hess[j][k] += wt * xi[j] * xi[k]
        for j in range(d):
            reg = 1e-4 if j == 0 else l2
            grad[j] += reg * w[j]
            hess[j][j] += reg
            for k in range(j):
                hess[j][k] = hess[k][j]
        step = _solve_linear(hess, grad)
        w = [wj - sj for wj, sj in zip(w, step)]
        if max(abs(s) for s in step) < 1e-8:
            break
    return w


def _nll(logits: list[float], y: list[int], temp: float) -> float:
    return sum(-math.log(_sigmoid(lg / temp) if yi == 1 else (1.0 - _sigmoid(lg / temp))) for lg, yi in zip(logits, y)) / max(1, len(y))


def _fit_temperature(logits: list[float], y: list[int]) -> float:
    best_t, best_loss = 1.0, _nll(logits, y, 1.0)
    for step in range(25, 401, 5):
        t = step / 100.0
        loss = _nll(logits, y, t)
        if loss < best_loss:
            best_t, best_loss = t, loss
    return round(best_t, 4)


def _golden_parity(weights: list[float], temperature: float) -> tuple[list[dict[str, Any]], str]:
    vecs = [{"label": r["label"], "prob": round(_sigmoid(sum(w * x for w, x in zip(weights, extract_features(r))) / temperature), 8)} for r in GOLDEN_RECORDS]
    sha = hashlib.sha256(json.dumps(vecs, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return vecs, sha


def verify_weights_parity(weights_doc: dict[str, Any]) -> bool:
    """Verify exported weights reproduce golden SHA-256 bit-for-bit."""
    _, sha = _golden_parity(weights_doc["weights"], float(weights_doc["temperature"]))
    return sha == weights_doc.get("golden_sha256")


def predict_cliff_risk(weights_doc: dict[str, Any], features_or_record: list[float] | dict[str, Any]) -> dict[str, Any]:
    """Advisory-only cliff risk prediction; NEVER actuates relays."""
    feats = extract_features(features_or_record) if isinstance(features_or_record, dict) else list(features_or_record)
    if len(feats) != len(FEATURE_NAMES):
        raise ValueError(f"Expected {len(FEATURE_NAMES)} features, got {len(feats)}.")
    logit = sum(float(w) * float(x) for w, x in zip(weights_doc["weights"], feats))
    prob = _sigmoid(logit / max(1e-4, float(weights_doc.get("temperature", 1.0))))
    if prob >= 0.65:
        band, rec = "HIGH_CLIFF_WARNING", "Advisory: shed Starlink/Aux loads via deterministic firewall."
    elif prob >= 0.35:
        band, rec = "ELEVATED", "Advisory: monitor battery voltage and consider display/camera dimming."
    else:
        band, rec = "LOW", "Advisory: operating margin nominal."
    return {
        "advisory_only": True, "can_actuate_relays": False,
        "cliff_probability": round(prob, 6), "raw_logit": round(logit, 6),
        "risk_band": band, "recommended_action": rec,
    }


def train_cliff_predictor(jsonl_path: str | Path, out_path: str | Path | None = None, l2: float = 0.5) -> dict[str, Any]:
    """Train calibrated IRLS cliff predictor with chronological train/val split."""
    lines = [ln.strip() for ln in Path(jsonl_path).read_text(encoding="utf-8").splitlines() if ln.strip()]
    records = [json.loads(ln) for ln in lines]
    if len(records) < 20:
        raise ValueError("Need at least 20 chronological records to train and calibrate.")
    X, y = [extract_features(r) for r in records], [int(r["cliff_within_30m"]) for r in records]
    split = max(12, int(len(records) * 0.75))
    X_tr, y_tr, X_va, y_va = X[:split], y[:split], X[split:], y[split:]
    if len(set(y_tr)) < 2 or len(set(y_va)) < 2:
        raise ValueError("Both chronological train and validation splits must contain 0 and 1 labels.")
    weights = _fit_irls(X_tr, y_tr, l2=l2)
    val_logits = [sum(w * x for w, x in zip(weights, xi)) for xi in X_va]
    temp = _fit_temperature(val_logits, y_va)
    val_probs = [_sigmoid(lg / temp) for lg in val_logits]
    brier = sum((p - float(yi)) ** 2 for p, yi in zip(val_probs, y_va)) / len(y_va)
    acc = sum(1 for p, yi in zip(val_probs, y_va) if (1 if p >= 0.5 else 0) == yi) / len(y_va)
    golden_vecs, golden_sha = _golden_parity(weights, temp)
    doc = {
        "schemaVersion": WEIGHTS_SCHEMA_VERSION, "advisory_only": True, "can_actuate_relays": False,
        "feature_names": list(FEATURE_NAMES), "weights": [round(w, 8) for w in weights],
        "temperature": temp, "l2": l2,
        "metrics": {"train_n": len(y_tr), "val_n": len(y_va), "val_brier": round(brier, 6), "val_nll": round(_nll(val_logits, y_va, temp), 6), "val_accuracy": round(acc, 4)},
        "golden_vectors": golden_vecs, "golden_sha256": golden_sha,
    }
    if out_path is not None:
        Path(out_path).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return doc
