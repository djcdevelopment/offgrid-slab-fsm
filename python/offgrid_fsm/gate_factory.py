"""Structural Wiring Language & Deterministic Relay-Gate Mini-Factory (stdlib only)."""

from __future__ import annotations

import argparse, hashlib, json, math, operator, re, sys
from pathlib import Path
from typing import Any

POWER_RANK = {
    "HARD_CUTOFF": 0, "EMERGENCY": 0, "FAULT": 0, "BROWNOUT_SHED": 1, "SURVIVAL": 1,
    "BROWNOUT": 1, "CONSERVE": 2, "BALANCED": 3, "NORMAL": 3, "SURPLUS_SOLAR": 4, "SURPLUS": 4,
}
OPS = {">=": operator.ge, "<=": operator.le, "==": operator.eq, "!=": operator.ne, ">": operator.gt, "<": operator.lt}
MIN_COOLDOWN_S, MIN_HAILO_CONF, VALID_FAIL_CLOSED = 5.0, 0.55, ("off", "hold_safe")
_GATE_RE = re.compile(
    r"^GATE\s+(?P<id>[A-Za-z0-9_.-]+)\s*:\s*WHEN\s+(?P<trigger>[A-Za-z0-9_.-]+)"
    r"(?:\s*\[(?P<guards>[^\]]*)\])?\s*->\s*(?P<action>ON|OFF|PULSE)\s+"
    r"(?P<chs>ch\d+(?:[+,]ch\d+)*)(?:\s+(?P<dur>\d+(?:\.\d+)?)s)?"
    r"(?:\s+COOLDOWN\s+(?P<cd>\d+(?:\.\d+)?)s)?(?:\s+FAIL_CLOSED\s+(?P<fc>[A-Za-z0-9_-]+))?\s*$"
)
_GUARD_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*(>=|<=|==|!=|>|<)\s*(.+?)\s*$")


def _coerce(raw: str) -> Any:
    s = raw.strip().strip("\"'")
    return (s.lower() == "true") if s.lower() in ("true", "false") else (int(s) if re.fullmatch(r"-?\d+", s) else (float(s) if re.fullmatch(r"-?\d+\.\d+", s) else s))

def _fmt_val(val: Any) -> str:
    return ("true" if val else "false") if isinstance(val, bool) else str(val)

def _is_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and not math.isnan(float(val))


def parse_dsl(text: str) -> list[dict[str, Any]]:
    """Parse human/LLM Structural Wiring DSL lines into canonical gate dicts."""
    gates: list[dict[str, Any]] = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _GATE_RE.match(line)
        if not m:
            raise ValueError(f"Line {lineno}: invalid GATE syntax: {line}")
        guards: list[dict[str, Any]] = []
        for item in (p.strip() for p in (m.group("guards") or "").split(",") if p.strip()):
            gm = _GUARD_RE.match(item)
            if not gm:
                raise ValueError(f"Line {lineno}: invalid guard: {item}")
            guards.append({"field": gm.group(1), "op": gm.group(2), "value": _coerce(gm.group(3))})
        chs = [int(c[2:]) for c in re.split(r"[+,]", m.group("chs"))]
        g: dict[str, Any] = {"id": m.group("id"), "trigger": m.group("trigger"), "guards": guards, "action": m.group("action"), "channel": chs[0]}
        if len(chs) > 1:
            g["channels"] = chs
        for key, val in (("duration_s", m.group("dur")), ("cooldown_s", m.group("cd")), ("fail_closed", m.group("fc"))):
            if val is not None:
                g[key] = val.lower() if key == "fail_closed" else _coerce(val)
        gates.append(g)
    return gates


def format_dsl(gates: list[dict[str, Any]] | dict[str, Any]) -> str:
    """Format canonical gate dicts into lossless single-line Structural DSL."""
    items = gates["gates"] if isinstance(gates, dict) and "gates" in gates else gates
    lines: list[str] = []
    for g in items:
        chs = g.get("channels") or ([g["channel"]] if "channel" in g else [])
        g_str = ", ".join(f"{x['field']} {x['op']} {_fmt_val(x['value'])}" for x in g.get("guards", []))
        parts = [f"GATE {g['id']}: WHEN {g['trigger']} [{g_str}] -> {g['action']} {'+'.join(f'ch{int(c)}' for c in chs)}"]
        if g.get("action") == "PULSE" and g.get("duration_s") is not None:
            parts.append(f"{g['duration_s']}s")
        for tok, key in (("COOLDOWN", "cooldown_s"), ("FAIL_CLOSED", "fail_closed")):
            if g.get(key) is not None:
                parts.append(f"{tok} {g[key]}{'s' if key == 'cooldown_s' else ''}")
        lines.append(" ".join(parts))
    return "\n".join(lines)


def _index_rig(rig: dict[str, Any]) -> dict[int, dict[str, Any]]:
    raw = rig.get("channels") if "channels" in rig else rig.get("relays", [])
    entries = [{"channel": k, **(v if isinstance(v, dict) else {"name": str(v)})} for k, v in raw.items()] if isinstance(raw, dict) else list(raw)
    out: dict[int, dict[str, Any]] = {}
    for c in entries:
        cid = next((c[k] for k in ("channel", "ch", "id", "index") if k in c), None)
        if cid is not None:
            num = int(str(cid).lower().removeprefix("ch"))
            tier = str(c.get("priority") or c.get("tier") or c.get("criticality") or c.get("class") or "").upper()
            out[num] = {"name": c.get("name") or c.get("label") or f"ch{num}", "critical": tier == "CRITICAL" or bool(c.get("critical")), "requires_key": tier == "INTERLOCKED" or bool(c.get("requiresPhysicalKey") or c.get("requires_physical_key") or c.get("physicalKey")), "mutex_group": c.get("mutexGroup") or c.get("mutex_group") or None}
    return out


def compile_and_verify_gates(rig: dict[str, Any], gates: list[dict[str, Any]] | dict[str, Any]) -> dict[str, Any]:
    """Audit and compile structural gates against physical rig invariants."""
    items = gates["gates"] if isinstance(gates, dict) and "gates" in gates else list(gates)
    ch_map, errors, warnings, compiled, seen_ids = _index_rig(rig), [], [], [], set()
    mutex_owners: dict[str, list[tuple[str, int, str, str]]] = {}
    err = lambda code, gid, msg: errors.append({"code": code, "gate_id": gid, "message": msg})
    for idx, g in enumerate(items):
        gid, action, trigger = str(g.get("id") or f"gate_{idx}"), str(g.get("action") or "").upper(), str(g.get("trigger") or "")
        if gid in seen_ids:
            err("DUPLICATE_GATE_ID", gid, f"Duplicate gate id '{gid}'")
        seen_ids.add(gid)
        guards = [dict(x) for x in (g.get("guards") or [])]
        if "min_confidence" in g and not any(x.get("field") in ("conf", "confidence", "min_confidence") for x in guards):
            guards.append({"field": "conf", "op": ">=", "value": g["min_confidence"]})
        chs = [int(c) for c in (g.get("channels") or ([g["channel"]] if g.get("channel") is not None else []))]
        cd, fc, dur = g.get("cooldown_s"), g.get("fail_closed"), g.get("duration_s")
        if action not in ("ON", "OFF", "PULSE") or (action == "PULSE" and not (_is_num(dur) and dur > 0)):
            err("INVALID_ACTION", gid, f"Invalid action '{action}' or missing positive duration_s")
        if not _is_num(cd) or cd < MIN_COOLDOWN_S:
            err("RELAY_CHATTER_RISK", gid, f"Mechanical relay gate requires cooldown_s >= {MIN_COOLDOWN_S}s (got {cd})")
        if fc not in VALID_FAIL_CLOSED:
            err("MISSING_FAIL_CLOSED", gid, f"Gate must declare fail_closed in {VALID_FAIL_CLOSED} (got {fc!r})")
        if trigger.startswith("hailo."):
            confs = [x["value"] for x in guards if x.get("field") in ("conf", "confidence", "min_confidence") and x.get("op") in (">=", ">") and _is_num(x.get("value"))]
            if not confs or max(confs) < MIN_HAILO_CONF:
                err("HAILO_CONF_TOO_LOW", gid, f"Hailo trigger '{trigger}' requires conf >= {MIN_HAILO_CONF}")
        if not chs:
            err("UNKNOWN_CHANNEL", gid, "Gate must target at least one channel in 1..16")
        gate_groups: dict[str, set[int]] = {}
        for ch in chs:
            info = ch_map.get(ch)
            if not info or not (1 <= ch <= 16):
                err("UNKNOWN_CHANNEL", gid, f"Channel ch{ch} is not declared in rig manifest (1..16)")
            else:
                if info["requires_key"]:
                    err("DRONE_NO_AUTO_ARM", gid, f"Channel ch{ch} ({info['name']}) requires physical key interlock")
                if info["critical"] and action == "OFF":
                    err("CRITICAL_NO_AUTO_OFF", gid, f"Cannot auto-OFF CRITICAL channel ch{ch} ({info['name']})")
                if info["mutex_group"] and action != "OFF":
                    gate_groups.setdefault(info["mutex_group"], set()).add(ch)
                    mutex_owners.setdefault(info["mutex_group"], []).append((gid, ch, action, trigger))
        for mg, mchs in ((mg, s) for mg, s in gate_groups.items() if len(s) > 1):
            err("MUTEX_COLLISION", gid, f"Single gate activates channels {sorted(mchs)} in mutexGroup '{mg}'")
        compiled.append({"id": gid, "trigger": trigger, "guards": guards, "action": action, "channel": chs[0] if chs else None, "channels": chs, "duration_s": dur, "cooldown_s": cd, "fail_closed": fc})
    for mg, uses in mutex_owners.items():
        for i, (g1, c1, a1, t1) in enumerate(uses):
            for g2, c2, a2, t2 in ((x) for x in uses[i + 1:] if x[1] != c1 and x[0] != g1):
                (errors if (a1 == "ON" and a2 == "ON") or t1 == t2 else warnings).append({"code": "MUTEX_COLLISION", "gate_id": f"{g1}+{g2}", "message": f"Gates '{g1}' (ch{c1} {a1}) and '{g2}' (ch{c2} {a2}) conflict in mutexGroup '{mg}'"})
    ok, payload = not errors, (compiled if not errors else [])
    digest = hashlib.sha256(json.dumps({"ok": ok, "compiled": payload}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"ok": ok, "compiled": payload, "errors": errors, "warnings": warnings, "sha256": digest}


def _check_guard(grd: dict[str, Any], ev: dict[str, Any], state: dict[str, Any]) -> str | None:
    fld, op, want = grd["field"], grd["op"], grd["value"]
    actual = ev.get(fld) if fld in ev else state.get(fld, state.get("power_state") if fld == "power" else None)
    if actual is None or (isinstance(actual, float) and math.isnan(actual)) or (isinstance(actual, str) and actual.upper() == "UNKNOWN"):
        return f"GUARD_UNKNOWN:{fld}"
    if fld == "power":
        a_r, w_r = POWER_RANK.get(str(actual).upper()), POWER_RANK.get(str(want).upper())
        return f"GUARD_UNKNOWN:{fld}" if (a_r is None or w_r is None) else (None if OPS[op](a_r, w_r) else f"GUARD_FAILED:{fld} {op} {_fmt_val(want)}")
    if (isinstance(want, bool) != isinstance(actual, bool)) or (_is_num(want) and not _is_num(actual)) or (isinstance(want, str) and not isinstance(actual, str)):
        return f"GUARD_TYPE_MISMATCH:{fld}"
    return None if OPS[op](actual, want) else f"GUARD_FAILED:{fld} {op} {_fmt_val(want)}"


def evaluate_gate_event(compiled_bundle: dict[str, Any], event: dict[str, Any], state: dict[str, Any], now_s: float, last_fired: dict[str, float]) -> list[dict[str, Any]]:
    """Deterministically evaluate an event against verified gates with anti-chatter & fail-closed."""
    if not compiled_bundle.get("ok"):
        return [{"gate_id": "*", "status": "REFUSED", "reason": "BUNDLE_NOT_VERIFIED"}]
    ev, max_age = {**(event.get("payload") or {}), **event}, float(state.get("max_age_s", 15.0))
    trig, stale_srcs = str(ev.get("type") or ev.get("trigger") or ev.get("topic") or ""), set(state.get("stale_sources") or ())
    stale = bool(state.get("stale") or ev.get("stale") or state.get("telemetry_ok") is False or state.get("unknown") not in (None, False, 0) or (ev.get("ts") is not None and (now_s - float(ev["ts"])) > max_age) or (state.get("telemetry_age_s") is not None and float(state["telemetry_age_s"]) > max_age) or trig in stale_srcs or trig.split(".")[0] in stale_srcs or (trig.startswith("hailo.") and state.get("hailo_ok") is False))
    out: list[dict[str, Any]] = []
    for g in (x for x in compiled_bundle.get("compiled", []) if x["trigger"] == trig):
        gid, safe_act = g["id"], ("OFF" if g["fail_closed"] == "off" else "HOLD_SAFE")
        reason = "STALE_TELEMETRY_FAIL_CLOSED" if stale else next((r for grd in g.get("guards", []) if (r := _check_guard(grd, ev, state))), None)
        if reason:
            out.append({"gate_id": gid, "status": "REFUSED", "reason": reason, "fail_closed": g["fail_closed"], "safe_action": safe_act, "channel": g["channel"]})
        elif (prev := last_fired.get(gid)) is not None and (now_s - prev) < g["cooldown_s"]:
            out.append({"gate_id": gid, "status": "COOLDOWN_SKIPPED", "reason": "COOLDOWN_ACTIVE", "remaining_s": round(g["cooldown_s"] - (now_s - prev), 3), "channel": g["channel"]})
        else:
            last_fired[gid] = float(now_s)
            out.append({"gate_id": gid, "status": "ACCEPTED", "reason": "OK", "action": g["action"], "channel": g["channel"], "channels": g["channels"], "duration_s": g.get("duration_s"), "cooldown_s": g["cooldown_s"], "fail_closed": g["fail_closed"]})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Compile and verify off-grid structural relay gates.")
    for flg, kw in (("--rig", {"required": True}), ("--gates", {"required": True}), ("--format-dsl", {"action": "store_true"})):
        ap.add_argument(flg, **kw)
    args = ap.parse_args(argv)
    rig, raw = json.loads(Path(args.rig).read_text(encoding="utf-8")), Path(args.gates).read_text(encoding="utf-8")
    bundle = compile_and_verify_gates(rig, json.loads(raw) if args.gates.endswith(".json") else parse_dsl(raw))
    print(format_dsl(bundle["compiled"]) if args.format_dsl and bundle["ok"] else json.dumps(bundle, indent=2))
    return 0 if bundle["ok"] else 2

if __name__ == "__main__":
    sys.exit(main())
