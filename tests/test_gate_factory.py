"""Unit & integration tests for offgrid_fsm.gate_factory (Relay-Gate Mini-Factory)."""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest

from offgrid_fsm.gate_factory import (
    compile_and_verify_gates,
    evaluate_gate_event,
    format_dsl,
    main,
    parse_dsl,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
RIG_PATH = REPO_ROOT / "examples" / "rv-180w-pi-dualhat.json"
GATES_PATH = REPO_ROOT / "examples" / "wiring-gates.v1.json"


def _load_rig() -> dict:
    return json.loads(RIG_PATH.read_text(encoding="utf-8"))


class TestGateFactory(unittest.TestCase):
    def setUp(self) -> None:
        self.rig = _load_rig()
        self.example_doc = json.loads(GATES_PATH.read_text(encoding="utf-8"))
        self.example_gates = self.example_doc["gates"]

    def test_dsl_parse_and_json_roundtrip(self) -> None:
        dsl = "\n".join([
            "# Perimeter night rule",
            "GATE night_person_flood: WHEN hailo.north.person [conf >= 0.75, night == true, power >= CONSERVE] -> PULSE ch8 120s COOLDOWN 30s FAIL_CLOSED off",
            "GATE starlink_sleep: WHEN power.state.conserve [power <= CONSERVE] -> OFF ch5 COOLDOWN 60s FAIL_CLOSED hold_safe",
            "GATE solar_charge: WHEN power.state.surplus [power >= SURPLUS_SOLAR] -> ON ch15 COOLDOWN 120s FAIL_CLOSED off",
        ])
        parsed = parse_dsl(dsl)
        self.assertEqual(len(parsed), 3)
        self.assertEqual(parsed[0]["id"], "night_person_flood")
        self.assertEqual(parsed[0]["guards"][0], {"field": "conf", "op": ">=", "value": 0.75})
        self.assertIs(parsed[0]["guards"][1]["value"], True)
        self.assertEqual(parsed[0]["duration_s"], 120)
        reformatted = format_dsl(parsed)
        reparsed = parse_dsl(reformatted)
        self.assertEqual(parsed, reparsed)

    def test_examples_seven_gates_compile_and_roundtrip(self) -> None:
        self.assertEqual(len(self.example_gates), 7)
        bundle = compile_and_verify_gates(self.rig, self.example_doc)
        self.assertTrue(bundle["ok"], f"Unexpected errors: {bundle['errors']}")
        self.assertEqual(bundle["errors"], [])
        self.assertEqual(bundle["warnings"], [])
        self.assertEqual(len(bundle["compiled"]), 7)
        self.assertEqual(len(bundle["sha256"]), 64)

        # Deterministic SHA-256 and lossless DSL round-trip for all 7 example gates
        dsl_text = format_dsl(self.example_gates)
        from_dsl = parse_dsl(dsl_text)
        bundle_from_dsl = compile_and_verify_gates(self.rig, from_dsl)
        self.assertTrue(bundle_from_dsl["ok"])
        self.assertEqual(bundle["sha256"], bundle_from_dsl["sha256"])

    def test_refuse_unknown_channel(self) -> None:
        bad = parse_dsl("GATE bad_ch: WHEN roof.weather.hot [temp_c >= 30] -> ON ch17 COOLDOWN 30s FAIL_CLOSED off")
        bundle = compile_and_verify_gates(self.rig, bad)
        self.assertFalse(bundle["ok"])
        self.assertEqual(bundle["compiled"], [])
        self.assertIn("UNKNOWN_CHANNEL", {e["code"] for e in bundle["errors"]})

    def test_refuse_drone_no_auto_arm(self) -> None:
        for action in ("ON ch16", "PULSE ch16 10s", "OFF ch16"):
            dsl = f"GATE try_drone: WHEN hailo.north.person [conf >= 0.85] -> {action} COOLDOWN 30s FAIL_CLOSED off"
            bundle = compile_and_verify_gates(self.rig, parse_dsl(dsl))
            self.assertFalse(bundle["ok"])
            self.assertIn("DRONE_NO_AUTO_ARM", {e["code"] for e in bundle["errors"]})

    def test_refuse_critical_no_auto_off(self) -> None:
        for ch in (1, 2):
            dsl = f"GATE kill_crit_{ch}: WHEN power.state.conserve [power <= CONSERVE] -> OFF ch{ch} COOLDOWN 30s FAIL_CLOSED hold_safe"
            bundle = compile_and_verify_gates(self.rig, parse_dsl(dsl))
            self.assertFalse(bundle["ok"])
            self.assertIn("CRITICAL_NO_AUTO_OFF", {e["code"] for e in bundle["errors"]})

    def test_refuse_relay_chatter_risk(self) -> None:
        fast = parse_dsl("GATE chatter_box: WHEN hailo.north.person [conf >= 0.80] -> PULSE ch8 10s COOLDOWN 2s FAIL_CLOSED off")
        missing = parse_dsl("GATE no_cd: WHEN hailo.north.person [conf >= 0.80] -> PULSE ch8 10s FAIL_CLOSED off")
        for gates in (fast, missing):
            bundle = compile_and_verify_gates(self.rig, gates)
            self.assertFalse(bundle["ok"])
            self.assertIn("RELAY_CHATTER_RISK", {e["code"] for e in bundle["errors"]})

    def test_refuse_hailo_conf_too_low(self) -> None:
        low_conf = parse_dsl("GATE twitchy_cam: WHEN hailo.north.person [conf >= 0.40] -> PULSE ch8 30s COOLDOWN 20s FAIL_CLOSED off")
        no_conf = parse_dsl("GATE blind_cam: WHEN hailo.south.vehicle [night == true] -> PULSE ch7 60s COOLDOWN 20s FAIL_CLOSED off")
        for gates in (low_conf, no_conf):
            bundle = compile_and_verify_gates(self.rig, gates)
            self.assertFalse(bundle["ok"])
            self.assertIn("HAILO_CONF_TOO_LOW", {e["code"] for e in bundle["errors"]})

    def test_refuse_mutex_collision_single_and_pair(self) -> None:
        single = parse_dsl("GATE dual_16v: WHEN power.state.surplus [power >= SURPLUS_SOLAR] -> ON ch9+ch10 COOLDOWN 60s FAIL_CLOSED off")
        b1 = compile_and_verify_gates(self.rig, single)
        self.assertFalse(b1["ok"])
        self.assertIn("MUTEX_COLLISION", {e["code"] for e in b1["errors"]})

        pair = parse_dsl("\n".join([
            "GATE aux_a: WHEN power.state.surplus [power >= SURPLUS_SOLAR] -> ON ch9 COOLDOWN 60s FAIL_CLOSED off",
            "GATE aux_b: WHEN roof.weather.hot [temp_c >= 28] -> ON ch10 COOLDOWN 60s FAIL_CLOSED off",
        ]))
        b2 = compile_and_verify_gates(self.rig, pair)
        self.assertFalse(b2["ok"])
        self.assertIn("MUTEX_COLLISION", {e["code"] for e in b2["errors"]})

    def test_refuse_missing_fail_closed(self) -> None:
        no_fc = parse_dsl("GATE no_fc: WHEN roof.weather.hot [temp_c >= 30] -> ON ch11 COOLDOWN 60s")
        bundle = compile_and_verify_gates(self.rig, no_fc)
        self.assertFalse(bundle["ok"])
        self.assertIn("MISSING_FAIL_CLOSED", {e["code"] for e in bundle["errors"]})

    def test_runtime_cooldown_anti_chatter_and_guards(self) -> None:
        bundle = compile_and_verify_gates(self.rig, self.example_doc)
        last_fired: dict[str, float] = {}
        ev = {"type": "hailo.north.person", "conf": 0.88, "ts": 100.0}
        state = {"night": True, "power": "BALANCED"}

        # First valid trigger -> ACCEPTED
        r1 = evaluate_gate_event(bundle, ev, state, now_s=100.0, last_fired=last_fired)
        self.assertEqual(len(r1), 1)
        self.assertEqual(r1[0]["status"], "ACCEPTED")
        self.assertEqual(r1[0]["channel"], 8)
        self.assertEqual(r1[0]["duration_s"], 120)

        # Second trigger 10s later (< 30s cooldown) -> COOLDOWN_SKIPPED
        r2 = evaluate_gate_event(bundle, {"type": "hailo.north.person", "conf": 0.91, "ts": 110.0}, state, now_s=110.0, last_fired=last_fired)
        self.assertEqual(r2[0]["status"], "COOLDOWN_SKIPPED")
        self.assertEqual(r2[0]["remaining_s"], 20.0)

        # Third trigger at 130.0s (>= 30s cooldown) -> ACCEPTED again
        r3 = evaluate_gate_event(bundle, {"type": "hailo.north.person", "conf": 0.82, "ts": 130.0}, state, now_s=130.0, last_fired=last_fired)
        self.assertEqual(r3[0]["status"], "ACCEPTED")

        # Below power floor (BROWNOUT_SHED < CONSERVE) -> REFUSED
        r_low_pwr = evaluate_gate_event(bundle, {"type": "hailo.north.person", "conf": 0.90, "ts": 200.0}, {"night": True, "power": "BROWNOUT_SHED"}, now_s=200.0, last_fired=last_fired)
        self.assertEqual(r_low_pwr[0]["status"], "REFUSED")
        self.assertIn("GUARD_FAILED:power", r_low_pwr[0]["reason"])

        # Below confidence threshold (0.60 < 0.75) -> REFUSED
        r_low_conf = evaluate_gate_event(bundle, {"type": "hailo.north.person", "conf": 0.60, "ts": 200.0}, state, now_s=200.0, last_fired=last_fired)
        self.assertEqual(r_low_conf[0]["status"], "REFUSED")
        self.assertIn("GUARD_FAILED:conf", r_low_conf[0]["reason"])

    def test_runtime_stale_sensor_and_unknown_fail_closed(self) -> None:
        bundle = compile_and_verify_gates(self.rig, self.example_doc)
        last_fired: dict[str, float] = {}

        # Explicit stale Hailo feed -> fail closed OFF
        r_stale_hailo = evaluate_gate_event(
            bundle, {"type": "hailo.north.person", "conf": 0.95, "ts": 500.0},
            {"night": True, "power": "BALANCED", "hailo_ok": False}, now_s=500.0, last_fired=last_fired,
        )
        self.assertEqual(r_stale_hailo[0]["status"], "REFUSED")
        self.assertEqual(r_stale_hailo[0]["reason"], "STALE_TELEMETRY_FAIL_CLOSED")
        self.assertEqual(r_stale_hailo[0]["safe_action"], "OFF")
        self.assertEqual(last_fired, {})

        # Expired event timestamp (age 40s > default 15s) -> fail closed HOLD_SAFE on starlink gate
        r_old_ts = evaluate_gate_event(
            bundle, {"type": "power.state.conserve", "ts": 100.0},
            {"power": "CONSERVE", "max_age_s": 15.0}, now_s=140.0, last_fired=last_fired,
        )
        self.assertEqual(r_old_ts[0]["status"], "REFUSED")
        self.assertEqual(r_old_ts[0]["reason"], "STALE_TELEMETRY_FAIL_CLOSED")
        self.assertEqual(r_old_ts[0]["safe_action"], "HOLD_SAFE")

        # Unknown power state (unknown != 0) -> fail closed
        r_unk = evaluate_gate_event(
            bundle, {"type": "hailo.south.vehicle", "conf": 0.85, "ts": 500.0},
            {"power": "UNKNOWN"}, now_s=500.0, last_fired=last_fired,
        )
        self.assertEqual(r_unk[0]["status"], "REFUSED")
        self.assertEqual(r_unk[0]["reason"], "GUARD_UNKNOWN:power")

        # Unverified bundle must NEVER execute
        bad_bundle = compile_and_verify_gates(self.rig, parse_dsl("GATE x: WHEN hailo.north.person [conf >= 0.8] -> ON ch16 COOLDOWN 30s FAIL_CLOSED off"))
        r_bad = evaluate_gate_event(bad_bundle, {"type": "hailo.north.person", "conf": 0.9}, {"power": "BALANCED"}, now_s=10.0, last_fired={})
        self.assertEqual(r_bad[0]["status"], "REFUSED")
        self.assertEqual(r_bad[0]["reason"], "BUNDLE_NOT_VERIFIED")

    def test_cli_entrypoint_json_and_dsl(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["--rig", str(RIG_PATH), "--gates", str(GATES_PATH)])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertTrue(out["ok"])
        self.assertEqual(len(out["compiled"]), 7)

        with tempfile.TemporaryDirectory() as tmp:
            bad_dsl = Path(tmp) / "bad.dsl"
            bad_dsl.write_text("GATE bad: WHEN hailo.north.person [conf >= 0.9] -> ON ch16 COOLDOWN 30s FAIL_CLOSED off\n", encoding="utf-8")
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = main(["--rig", str(RIG_PATH), "--gates", str(bad_dsl)])
            self.assertEqual(rc2, 2)
            out2 = json.loads(buf2.getvalue())
            self.assertFalse(out2["ok"])
            self.assertIn("DRONE_NO_AUTO_ARM", {e["code"] for e in out2["errors"]})


if __name__ == "__main__":
    unittest.main()
