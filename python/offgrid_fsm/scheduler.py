"""Simple battery-safe load sequencer (Priority + EDF + peak-watt envelope + inrush stagger).

Pure Python stdlib (<160 LoC, zero OR-Tools/CP-SAT dependency) so a Raspberry Pi or
Windows 10 8 GB laptop can sequence 12V/16V loads without sagging the house battery.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

PRIORITY_RANK: dict[str, int] = {
    "CRITICAL": 0,
    "ESSENTIAL": 1,
    "SHEDDABLE": 2,
    "HEAVY_AUX": 3,
    "INTERLOCKED": 4,
}


@dataclass(frozen=True)
class ScheduledLoad:
    """One deferrable or scheduled RV load job."""

    job_id: str
    channel: int
    name: str
    watts: float
    rail: str
    priority: str = "SHEDDABLE"
    duration_slots: int = 2
    earliest_slot: int = 0
    deadline_slot: int = 23
    inrush_watts: float = 0.0
    mutex_group: str | None = None
    requires_physical_key: bool = False


@dataclass(frozen=True)
class Placement:
    """Assigned schedule slot window plus soft-start stagger offset in seconds."""

    job_id: str
    channel: int
    name: str
    start_slot: int
    end_slot: int
    stagger_sec: int
    watts: float
    rail: str
    status: str = "SCHEDULED"
    reason: str = "OK"


@dataclass
class SequencePlan:
    """Result of sequencing queued loads under battery, solar, rail, and mutex caps."""

    slot_minutes: int
    num_slots: int
    envelope_watts: list[float]
    slot_watts: list[float]
    placements: list[Placement] = field(default_factory=list)
    deferred: list[Placement] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "slot_minutes": self.slot_minutes,
            "num_slots": self.num_slots,
            "peak_scheduled_watts": round(max(self.slot_watts, default=0.0), 2),
            "scheduled_count": len(self.placements),
            "deferred_count": len(self.deferred),
            "placements": [p.__dict__ for p in self.placements],
            "deferred": [p.__dict__ for p in self.deferred],
        }


def _find_window(
    job: ScheduledLoad,
    envelope_w: list[float],
    slot_w: list[float],
    rail_w: dict[str, list[float]],
    rail_caps: dict[str, float],
    mutex_used: list[set[str]],
    num_slots: int,
) -> tuple[int | None, str]:
    dur = max(1, int(job.duration_slots))
    lo = max(0, int(job.earliest_slot))
    hi = min(num_slots - dur, int(job.deadline_slot) - dur + 1)
    if lo > hi:
        return None, "WINDOW_OUT_OF_RANGE"
    rcap = rail_caps.get(job.rail, 9999.0)
    last_blocker = "ENVELOPE_CAP"
    for start in range(lo, hi + 1):
        ok = True
        for s in range(start, start + dur):
            if slot_w[s] + job.watts > envelope_w[s] + 1e-9:
                ok, last_blocker = False, "ENVELOPE_CAP"
                break
            if rail_w[job.rail][s] + job.watts > rcap + 1e-9:
                ok, last_blocker = False, "RAIL_CAP"
                break
            if job.mutex_group and job.mutex_group in mutex_used[s]:
                ok, last_blocker = False, "MUTEX_CONFLICT"
                break
        if ok:
            return start, "OK"
    return None, last_blocker


def sequence_loads(
    jobs: list[ScheduledLoad],
    solar_forecast_w: list[float],
    baseline_watts: float,
    battery_safe_draw_w: float = 55.0,
    rail_caps: dict[str, float] | None = None,
    slot_minutes: int = 30,
    stagger_step_sec: int = 15,
    inrush_threshold_w: float = 20.0,
) -> SequencePlan:
    """Greedy Priority + EDF list sequencer with peak-watt cap, mutex, and inrush stagger."""
    num_slots = len(solar_forecast_w)
    if num_slots <= 0:
        raise ValueError("solar_forecast_w must have at least 1 slot")
    caps = dict(rail_caps or {"rail-12v-house": 240.0, "rail-16v-boost-a": 96.0, "rail-16v-boost-b": 64.0})
    envelope_w = [round(max(baseline_watts, battery_safe_draw_w + max(0.0, float(s))), 2) for s in solar_forecast_w]
    slot_w = [float(baseline_watts) for _ in range(num_slots)]
    rail_w: dict[str, list[float]] = {r: [0.0] * num_slots for r in caps}
    mutex_used: list[set[str]] = [set() for _ in range(num_slots)]
    start_inrush_counts = [0] * num_slots

    ordered = sorted(
        jobs,
        key=lambda j: (PRIORITY_RANK.get(j.priority, 9), j.deadline_slot, j.earliest_slot, -j.watts, j.job_id),
    )
    placements: list[Placement] = []
    deferred: list[Placement] = []

    for job in ordered:
        if job.requires_physical_key:
            deferred.append(Placement(job.job_id, job.channel, job.name, -1, -1, 0, job.watts, job.rail, "DEFERRED", "DRONE_NO_AUTO_SCHEDULE"))
            continue
        rail_w.setdefault(job.rail, [0.0] * num_slots)
        start, reason = _find_window(job, envelope_w, slot_w, rail_w, caps, mutex_used, num_slots)
        if start is None:
            deferred.append(Placement(job.job_id, job.channel, job.name, -1, -1, 0, job.watts, job.rail, "DEFERRED", reason))
            continue
        dur = max(1, int(job.duration_slots))
        for s in range(start, start + dur):
            slot_w[s] = round(slot_w[s] + job.watts, 3)
            rail_w[job.rail][s] = round(rail_w[job.rail][s] + job.watts, 3)
            if job.mutex_group:
                mutex_used[s].add(job.mutex_group)
        stagger = 0
        if max(job.inrush_watts, job.watts) >= inrush_threshold_w:
            stagger = start_inrush_counts[start] * max(5, int(stagger_step_sec))
            start_inrush_counts[start] += 1
        placements.append(Placement(job.job_id, job.channel, job.name, start, start + dur, stagger, job.watts, job.rail))

    return SequencePlan(slot_minutes=slot_minutes, num_slots=num_slots, envelope_watts=envelope_w, slot_watts=slot_w, placements=placements, deferred=deferred)


def build_default_rv_jobs() -> tuple[list[ScheduledLoad], list[float]]:
    """Default 12-hour (24 x 30-min slot) RV solar curve & deferrable load queue."""
    solar_12h = [0, 0, 10, 28, 55, 92, 128, 155, 170, 178, 172, 160, 140, 112, 80, 48, 22, 6, 0, 0, 0, 0, 0, 0]
    jobs = [
        ScheduledLoad("starlink-morning-sync", 5, "Starlink Sync Window", 42.0, "rail-16v-boost-a", "SHEDDABLE", 2, 4, 14, inrush_watts=65.0),
        ScheduledLoad("water-pump-fill", 12, "Water Pump / Tank Fill", 18.0, "rail-12v-house", "SHEDDABLE", 1, 2, 16, inrush_watts=38.0),
        ScheduledLoad("drone-dock-charge", 15, "Drone Battery Dock Charge", 35.0, "rail-16v-boost-a", "HEAVY_AUX", 3, 6, 15, inrush_watts=40.0),
        ScheduledLoad("aux-16v-a-radio", 9, "16V Aux Rail A (Tool/Radio)", 24.0, "rail-16v-boost-a", "HEAVY_AUX", 2, 5, 16, inrush_watts=30.0, mutex_group="heavy-16v-peak"),
        ScheduledLoad("aux-16v-b-dock", 10, "16V Aux Rail B (External Dock)", 22.0, "rail-16v-boost-b", "HEAVY_AUX", 2, 5, 16, inrush_watts=28.0, mutex_group="heavy-16v-peak"),
        ScheduledLoad("drone-pad-auto-attempt", 16, "Drone Pad Launch Interlock", 4.0, "rail-16v-boost-b", "INTERLOCKED", 1, 8, 12, requires_physical_key=True),
    ]
    return jobs, [float(x) for x in solar_12h]
