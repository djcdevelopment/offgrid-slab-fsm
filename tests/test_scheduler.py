"""Unit tests for battery-safe load sequencing (Priority + EDF + envelope + stagger)."""
from __future__ import annotations

import unittest

from offgrid_fsm.scheduler import ScheduledLoad, build_default_rv_jobs, sequence_loads


class SchedulerTests(unittest.TestCase):
    def test_respects_peak_watt_envelope_and_defers_drone_key(self) -> None:
        jobs, solar = build_default_rv_jobs()
        plan = sequence_loads(jobs, solar, baseline_watts=27.0, battery_safe_draw_w=55.0)
        for s, used in enumerate(plan.slot_watts):
            self.assertLessEqual(used, plan.envelope_watts[s] + 1e-6)
        deferred_ids = {p.job_id: p.reason for p in plan.deferred}
        self.assertEqual(deferred_ids.get("drone-pad-auto-attempt"), "DRONE_NO_AUTO_SCHEDULE")
        scheduled_ids = {p.job_id for p in plan.placements}
        self.assertIn("starlink-morning-sync", scheduled_ids)
        self.assertIn("drone-dock-charge", scheduled_ids)

    def test_enforces_mutex_separation_between_16v_aux_rails(self) -> None:
        jobs, solar = build_default_rv_jobs()
        plan = sequence_loads(jobs, solar, baseline_watts=27.0, battery_safe_draw_w=55.0)
        by_id = {p.job_id: p for p in plan.placements}
        a, b = by_id["aux-16v-a-radio"], by_id["aux-16v-b-dock"]
        overlap = max(a.start_slot, b.start_slot) < min(a.end_slot, b.end_slot)
        self.assertFalse(overlap, f"Mutex rails overlapped: {a} vs {b}")

    def test_staggers_high_inrush_loads_starting_in_same_slot(self) -> None:
        jobs = [
            ScheduledLoad("j1", 5, "Starlink", 42.0, "rail-16v-boost-a", "SHEDDABLE", 2, 0, 4, inrush_watts=65.0),
            ScheduledLoad("j2", 12, "Pump", 18.0, "rail-12v-house", "SHEDDABLE", 2, 0, 4, inrush_watts=38.0),
        ]
        plan = sequence_loads(jobs, [180.0, 180.0, 180.0, 180.0], baseline_watts=20.0, battery_safe_draw_w=60.0)
        staggers = sorted(p.stagger_sec for p in plan.placements)
        self.assertEqual(staggers, [0, 15])

    def test_defers_honestly_when_night_battery_envelope_is_tight(self) -> None:
        jobs = [
            ScheduledLoad("heavy-night", 15, "Drone Charge", 35.0, "rail-16v-boost-a", "HEAVY_AUX", 2, 0, 3),
        ]
        plan = sequence_loads(jobs, [0.0, 0.0, 0.0, 0.0], baseline_watts=30.0, battery_safe_draw_w=50.0)
        self.assertEqual(len(plan.placements), 0)
        self.assertEqual(plan.deferred[0].reason, "ENVELOPE_CAP")


if __name__ == "__main__":
    unittest.main()
