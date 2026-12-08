"""Comprehensive unit & integration tests for offgrid-slab-fsm."""

from __future__ import annotations

import copy
import io
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from offgrid_fsm import (
    CommsState,
    DeterministicFirewall,
    DroneGateState,
    LoadBusState,
    PerimeterState,
    PowerState,
    RelayCommand,
    RigValidationError,
    SLAB_SIZE,
    SlabReadError,
    TelemetrySnapshot,
    export_slabmath_spec,
    load_rig,
    predict_cliff_risk,
    quantize_symmetric_int8,
    read_slab,
    round_half_away,
    step_orthogonal_fsms,
    sweep_operating_modes,
    train_cliff_predictor,
    validate_rig,
    verify_weights_parity,
    write_slab,
)
from offgrid_fsm.cli import main as cli_main

REPO_ROOT = Path(__file__).resolve().parents[1]
RIG_PATH = REPO_ROOT / "examples" / "rv-180w-pi-dualhat.json"
JSONL_PATH = REPO_ROOT / "examples" / "sample-transitions.jsonl"


def _fresh_ages(rig: dict) -> dict[str, float]:
    return {s["id"]: 1.0 for s in rig["sensors"]}


class TestSchemaAndExport(unittest.TestCase):
    def setUp(self) -> None:
        self.rig = load_rig(RIG_PATH)

    def test_reference_rig_valid_and_has_display_and_weather(self) -> None:
        self.assertEqual(self.rig["rigId"], "rv-180w-pi-dualhat")
        self.assertEqual(len(self.rig["channels"]), 16)
        self.assertIn("7-inch 800x480 touchscreen", self.rig["compute"]["display"]["name"])
        roof = next(s for s in self.rig["sensors"] if s["id"] == "ether_roof")
        self.assertEqual(roof["fields"], ["temp_c", "wind_kt", "pressure_hpa", "rain_mm"])

    def test_validation_catches_safety_and_wiring_bugs(self) -> None:
        bad = copy.deepcopy(self.rig)
        bad["channels"][1]["channel"] = bad["channels"][0]["channel"]  # duplicate channel
        bad["channels"][3]["gpioPin"] = bad["channels"][2]["gpioPin"]  # duplicate GPIO
        bad["channels"][4]["rail"] = "rail-nonexistent"
        bad["droneSafety"]["auto_arm_allowed"] = True
        bad["channels"][15]["requiresPhysicalKey"] = False
        del bad["power"]["voltageThresholds"]["hardCutoff"]
        errs = validate_rig(bad)
        joined = "\n".join(errs)
        self.assertIn("Duplicate channel", joined)
        self.assertIn("Duplicate GPIO", joined)
        self.assertIn("unknown rail", joined)
        self.assertIn("auto_arm_allowed", joined)
        self.assertIn("requiresPhysicalKey", joined)
        self.assertIn("hardCutoff", joined)
        with self.assertRaises(RigValidationError):
            export_slabmath_spec(bad)

    def test_export_slabmath_spec_contract(self) -> None:
        spec = export_slabmath_spec(self.rig)
        self.assertEqual(spec["schemaVersion"], "slabmath.stamp-spec.v1")
        self.assertEqual([w["id"] for w in spec["wheels"]], ["solar_watts", "battery_v", "comms_mode", "camera_duty", "load_tier"])
        self.assertEqual([r["id"] for r in spec["rules"]], ["net_watts", "runtime_hours", "coverage_score", "battery_stress"])
        self.assertEqual(len(spec["primaryObjectives"]), 2)


class TestOrthogonalFSMsAndHysteresis(unittest.TestCase):
    def setUp(self) -> None:
        self.rig = load_rig(RIG_PATH)
        self.fresh = _fresh_ages(self.rig)

    def test_power_hysteresis_and_display_dimming(self) -> None:
        s = step_orthogonal_fsms(self.rig, TelemetrySnapshot(1, 13.6, 150, 50, sensor_ages_sec=self.fresh))
        self.assertEqual(s.power, PowerState.SURPLUS)
        self.assertEqual(s.comms, CommsState.STARLINK_PRIMARY)
        self.assertFalse(s.display_dimmed)

        # Within hysteresis band (13.4 - 0.15 = 13.25) -> stays SURPLUS
        s = step_orthogonal_fsms(self.rig, TelemetrySnapshot(2, 13.30, 120, 50, sensor_ages_sec=self.fresh), s)
        self.assertEqual(s.power, PowerState.SURPLUS)

        # Drops below 13.25 -> BALANCED; sag to 12.3 stays BALANCED until <= 12.1
        s = step_orthogonal_fsms(self.rig, TelemetrySnapshot(3, 13.10, 90, 50, sensor_ages_sec=self.fresh), s)
        self.assertEqual(s.power, PowerState.BALANCED)
        s = step_orthogonal_fsms(self.rig, TelemetrySnapshot(4, 12.30, 20, 60, sensor_ages_sec=self.fresh), s)
        self.assertEqual(s.power, PowerState.BALANCED)

        # Drops to 12.05 -> CONSERVE (Starlink shed, display dimmed, SIM A active)
        s = step_orthogonal_fsms(self.rig, TelemetrySnapshot(5, 12.05, 0, 60, sensor_ages_sec=self.fresh), s)
        self.assertEqual(s.power, PowerState.CONSERVE)
        self.assertEqual(s.comms, CommsState.CELL_SIM_A)
        self.assertTrue(s.display_dimmed)
        self.assertFalse(s.active_channels[5])

        # Bounce to 12.35 stays CONSERVE until >= balanced (12.6)
        s = step_orthogonal_fsms(self.rig, TelemetrySnapshot(6, 12.35, 30, 30, sensor_ages_sec=self.fresh), s)
        self.assertEqual(s.power, PowerState.CONSERVE)

        # Brownout shed & hysteresis recovery (11.7 + 0.15 = 11.85)
        s = step_orthogonal_fsms(self.rig, TelemetrySnapshot(7, 11.65, 0, 30, sensor_ages_sec=self.fresh), s)
        self.assertEqual(s.power, PowerState.BROWNOUT_SHED)
        self.assertEqual(s.comms, CommsState.LOCAL_ONLY_SILENT)
        s = step_orthogonal_fsms(self.rig, TelemetrySnapshot(8, 11.80, 10, 20, sensor_ages_sec=self.fresh), s)
        self.assertEqual(s.power, PowerState.BROWNOUT_SHED)
        s = step_orthogonal_fsms(self.rig, TelemetrySnapshot(9, 11.90, 20, 20, sensor_ages_sec=self.fresh), s)
        self.assertEqual(s.power, PowerState.CONSERVE)

    def test_stale_sensor_unknown_forces_fail_closed_shed(self) -> None:
        # Missing sensor ages completely -> unknown != 0!
        s_missing = step_orthogonal_fsms(self.rig, TelemetrySnapshot(1, 13.5, 140, 40, sensor_ages_sec={}))
        self.assertEqual(s_missing.power, PowerState.STALE_SENSOR_UNKNOWN)
        self.assertEqual(s_missing.load_bus, LoadBusState.CRITICAL_ONLY)
        self.assertTrue(s_missing.display_dimmed)
        self.assertTrue(s_missing.active_channels[1])
        self.assertFalse(s_missing.active_channels[5])
        self.assertEqual(s_missing.drone_gate, DroneGateState.LOCKED_OFF)

        # Expired battery shunt age (20s > 15s TTL)
        stale_ages = {**self.fresh, "battery_shunt_adc": 20.0}
        s_stale = step_orthogonal_fsms(self.rig, TelemetrySnapshot(2, 13.5, 140, 40, sensor_ages_sec=stale_ages))
        self.assertEqual(s_stale.power, PowerState.STALE_SENSOR_UNKNOWN)
        self.assertIn("battery_shunt_adc", s_stale.stale_sensors)

    def test_comms_perimeter_and_drone_weather_gates(self) -> None:
        t_sim_b = TelemetrySnapshot(1, 12.8, 50, 40, starlink_link_up=False, sim_a_up=False, sim_b_up=True, audio_trigger=True, sensor_ages_sec=self.fresh)
        s = step_orthogonal_fsms(self.rig, t_sim_b)
        self.assertEqual(s.comms, CommsState.CELL_SIM_B)
        self.assertEqual(s.perimeter, PerimeterState.AUDIO_ALERT)
        self.assertEqual(s.drone_gate, DroneGateState.PREFLIGHT_READY)

        t_wind = TelemetrySnapshot(2, 13.5, 120, 45, wind_kt=21.0, motion_detected=True, night_flag=True, sensor_ages_sec=self.fresh)
        s_wind = step_orthogonal_fsms(self.rig, t_wind)
        self.assertEqual(s_wind.perimeter, PerimeterState.FLOODLIGHT_ENGAGED)
        self.assertEqual(s_wind.drone_gate, DroneGateState.WEATHER_POWER_HOLD)

        t_rain = TelemetrySnapshot(3, 13.5, 120, 45, rain_active=True, sensor_ages_sec=self.fresh)
        self.assertEqual(step_orthogonal_fsms(self.rig, t_rain).drone_gate, DroneGateState.WEATHER_POWER_HOLD)


class TestDeterministicFirewall(unittest.TestCase):
    def setUp(self) -> None:
        self.rig = load_rig(RIG_PATH)
        self.fresh = _fresh_ages(self.rig)

    def test_all_six_firewall_refusal_codes_and_valid_drone_arm(self) -> None:
        # 1. LOW_VOLTAGE_LOCK (Starlink in CONSERVE, sheddable in BROWNOUT_SHED)
        t_con = TelemetrySnapshot(1, 12.0, 0, 30, sensor_ages_sec=self.fresh)
        s_con = step_orthogonal_fsms(self.rig, t_con)
        dec = DeterministicFirewall.evaluate_command(self.rig, s_con, t_con, RelayCommand(5, "ON", "remote_operator"))
        self.assertFalse(dec.allowed)
        self.assertEqual(dec.code, "LOW_VOLTAGE_LOCK")

        t_bo = TelemetrySnapshot(2, 11.6, 0, 20, sensor_ages_sec=self.fresh)
        s_bo = step_orthogonal_fsms(self.rig, t_bo)
        self.assertEqual(DeterministicFirewall.evaluate_command(self.rig, s_bo, t_bo, RelayCommand(12, "ON")).code, "LOW_VOLTAGE_LOCK")

        # 2. STALE_SENSOR_UNKNOWN
        t_stale = TelemetrySnapshot(3, 13.5, 140, 40, sensor_ages_sec={**self.fresh, "battery_shunt_adc": 30.0})
        s_stale = step_orthogonal_fsms(self.rig, t_stale)
        self.assertEqual(DeterministicFirewall.evaluate_command(self.rig, s_stale, t_stale, RelayCommand(9, "ON")).code, "STALE_SENSOR_UNKNOWN")

        # 3. MUTUAL_EXCLUSION (ch 9 + ch 10 share heavy-16v-peak)
        t_ok = TelemetrySnapshot(4, 13.6, 150, 45, sensor_ages_sec=self.fresh)
        s_ok = step_orthogonal_fsms(self.rig, t_ok)
        dec9 = DeterministicFirewall.evaluate_command(self.rig, s_ok, t_ok, RelayCommand(9, "ON"))
        self.assertTrue(dec9.allowed)
        s_ok.active_channels = dec9.resulting_channels
        dec10 = DeterministicFirewall.evaluate_command(self.rig, s_ok, t_ok, RelayCommand(10, "ON"))
        self.assertFalse(dec10.allowed)
        self.assertEqual(dec10.code, "MUTUAL_EXCLUSION")

        # 4. POWER_BUDGET_EXCEEDED on rail-16v-boost-a (max 96W): ch5(42W) + ch9(24W) + ch15(35W) = 101W
        dec15 = DeterministicFirewall.evaluate_command(self.rig, s_ok, t_ok, RelayCommand(15, "ON"))
        self.assertFalse(dec15.allowed)
        self.assertEqual(dec15.code, "POWER_BUDGET_EXCEEDED")

        # 5. CRITICAL_NO_REMOTE_OFF
        dec_crit = DeterministicFirewall.evaluate_command(self.rig, s_ok, t_ok, RelayCommand(1, "OFF", "remote_operator"))
        self.assertFalse(dec_crit.allowed)
        self.assertEqual(dec_crit.code, "CRITICAL_NO_REMOTE_OFF")
        self.assertTrue(DeterministicFirewall.evaluate_command(self.rig, s_ok, t_ok, RelayCommand(1, "OFF", "human_local")).allowed)

        # 6. DRONE_NO_AUTO_ARM (remote, missing key, high wind, rain) vs lawful human_local + key
        t_key = TelemetrySnapshot(5, 13.6, 150, 45, drone_physical_key=True, wind_kt=5.0, sensor_ages_sec=self.fresh)
        self.assertEqual(DeterministicFirewall.evaluate_command(self.rig, s_ok, t_key, RelayCommand(16, "ON", "remote_operator")).code, "DRONE_NO_AUTO_ARM")
        self.assertEqual(DeterministicFirewall.evaluate_command(self.rig, s_ok, t_ok, RelayCommand(16, "ON", "human_local")).code, "DRONE_NO_AUTO_ARM")
        t_windy = TelemetrySnapshot(6, 13.6, 150, 45, drone_physical_key=True, wind_kt=24.0, sensor_ages_sec=self.fresh)
        self.assertEqual(DeterministicFirewall.evaluate_command(self.rig, s_ok, t_windy, RelayCommand(16, "ON", "human_local")).code, "DRONE_NO_AUTO_ARM")
        dec_arm = DeterministicFirewall.evaluate_command(self.rig, s_ok, t_key, RelayCommand(16, "ON", "human_local"))
        self.assertTrue(dec_arm.allowed)
        self.assertEqual(dec_arm.resulting_drone_gate, DroneGateState.HUMAN_KEY_ARMED)


class TestSlabMathAndSeqlock(unittest.TestCase):
    def setUp(self) -> None:
        self.rig = load_rig(RIG_PATH)
        self.fresh = _fresh_ages(self.rig)

    def test_round_half_away_and_int8_fp64_parity(self) -> None:
        self.assertEqual(round_half_away(0.5), 1)
        self.assertEqual(round_half_away(-0.5), -1)
        self.assertEqual(round_half_away(2.5), 3)
        self.assertEqual(round_half_away(-2.5), -3)
        A_q, B_q, sA, sB = quantize_symmetric_int8([[127.0, -63.5], [0.0, 127.0]], [[1.0], [-2.0]])
        self.assertEqual(A_q[0][0], 127)
        self.assertEqual(B_q[1][0], -127)
        self.assertGreater(sA[0], 0.0)
        self.assertGreater(sB[0], 0.0)

        tel = TelemetrySnapshot(1, 12.9, 110.0, 50.0, sensor_ages_sec=self.fresh)
        res_py = sweep_operating_modes(self.rig, tel, precision="int8", use_numpy=False)
        res_np = sweep_operating_modes(self.rig, tel, precision="int8", use_numpy=True)
        self.assertEqual(res_py["total_modes"], 384)
        self.assertTrue(res_py["parity"]["top1_match"])
        self.assertLess(res_py["parity"]["max_abs_err"], 3.0)
        self.assertEqual(res_py["top_modes"][0], res_np["top_modes"][0])

        # Stale telemetry filters out starlink/aux fail-closed
        tel_stale = TelemetrySnapshot(2, None, None, None, sensor_ages_sec={})
        res_stale = sweep_operating_modes(self.rig, tel_stale, precision="int8", use_numpy=False)
        self.assertTrue(res_stale["stale_telemetry"])
        for m in res_stale["top_modes"]:
            self.assertFalse(m["comms"].startswith("starlink"))
            self.assertEqual(m["aux"], "aux_off")

    def test_rvslab01_seqlock_crc_ttl_and_torn_reads(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "state.slab"
            seq1 = write_slab(p, {"battery_v": 13.2, "solar_w": 115.0, "load_w": 48.0, "relay_mask": 0x001F, "ttl_ms": 5000}, now_ns=1_000_000_000)
            self.assertEqual(seq1, 2)
            self.assertEqual(p.stat().st_size, SLAB_SIZE)
            rec = read_slab(p, now_ns=2_000_000_000)
            self.assertEqual(rec["seq"], 2)
            self.assertAlmostEqual(rec["battery_v"], 13.2, places=2)
            self.assertEqual(rec["relay_mask"], 0x001F)

            # Expired TTL & negative clock fail closed
            with self.assertRaisesRegex(SlabReadError, "TTL_EXPIRED"):
                read_slab(p, now_ns=8_000_000_000)
            with self.assertRaisesRegex(SlabReadError, "TTL_EXPIRED"):
                read_slab(p, now_ns=500_000_000)

            # Corrupt CRC32
            raw = bytearray(p.read_bytes())
            raw[40] ^= 0xFF
            p.write_bytes(raw)
            with self.assertRaisesRegex(SlabReadError, "BAD_CRC32"):
                read_slab(p, now_ns=2_000_000_000)

            # Odd seq (torn mid-write)
            raw = bytearray(p.read_bytes())
            raw[8:12] = struct.pack("<I", 3)
            p.write_bytes(raw)
            with self.assertRaisesRegex(SlabReadError, "TORN_OR_ODD_SEQ"):
                read_slab(p, now_ns=2_000_000_000)

            # Bad magic
            raw[0:8] = b"BADMAGIC"
            raw[8:12] = struct.pack("<I", 4)
            p.write_bytes(raw)
            with self.assertRaisesRegex(SlabReadError, "BAD_MAGIC"):
                read_slab(p, now_ns=2_000_000_000)


class TestJepaAndCli(unittest.TestCase):
    def test_jepa_training_calibration_golden_parity_and_advisory_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_p = Path(td) / "weights.v1.json"
            doc = train_cliff_predictor(JSONL_PATH, out_path=out_p)
            self.assertTrue(out_p.exists())
            self.assertTrue(doc["advisory_only"])
            self.assertFalse(doc["can_actuate_relays"])
            self.assertTrue(verify_weights_parity(doc))
            self.assertGreaterEqual(doc["metrics"]["val_accuracy"], 0.85)
            self.assertLessEqual(doc["metrics"]["val_brier"], 0.15)

            tampered = copy.deepcopy(doc)
            tampered["weights"][1] += 0.25
            self.assertFalse(verify_weights_parity(tampered))

            low = predict_cliff_risk(doc, {"battery_v": 13.6, "solar_w": 150.0, "load_w": 45.0, "starlink_on": True, "cameras_on": 2, "night_flag": False, "temp_c": 22.0, "stale_count": 0})
            high = predict_cliff_risk(doc, {"battery_v": 11.6, "solar_w": 0.0, "load_w": 80.0, "starlink_on": True, "cameras_on": 2, "night_flag": True, "temp_c": 10.0, "stale_count": 0})
            self.assertTrue(low["advisory_only"] and not low["can_actuate_relays"])
            self.assertTrue(high["advisory_only"] and not high["can_actuate_relays"])
            self.assertLess(low["cliff_probability"], 0.25)
            self.assertGreater(high["cliff_probability"], 0.65)
            self.assertEqual(high["risk_band"], "HIGH_CLIFF_WARNING")

    def test_cli_end_to_end_subcommands(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            slab_p = str(Path(td) / "cli.slab")
            wts_p = str(Path(td) / "weights.v1.json")
            spec_p = str(Path(td) / "spec.json")
            cmds = [
                ["doctor", "--rig", str(RIG_PATH)],
                ["validate", str(RIG_PATH)],
                ["simulate", str(RIG_PATH), "--slab-path", slab_p],
                ["sweep", str(RIG_PATH), "--precision", "int8", "--top", "3"],
                ["train-jepa", str(JSONL_PATH), "--out", wts_p],
                ["export-slabmath", str(RIG_PATH), "--out", spec_p],
            ]
            for argv in cmds:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = cli_main(argv)
                self.assertEqual(rc, 0, f"CLI failed for {argv}: {buf.getvalue()}")
                payload = json.loads(buf.getvalue())
                self.assertIsInstance(payload, dict)


if __name__ == "__main__":
    unittest.main()
