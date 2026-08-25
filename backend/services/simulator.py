"""
RAILFLOW AI - Railway Simulator
Generates realistic synthetic train movement so the rest of the pipeline
(ETA prediction, conflict detection, optimization) has live data to work on.
"""

import json
import random
import math
from datetime import datetime, timedelta
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent.parent.parent / "simulation"


def _load_json(name: str) -> dict:
    with open(BASE_DIR / name) as f:
        return json.load(f)


@dataclass
class TrainState:
    train_id: str
    name: str
    type: str
    priority: int
    max_speed_kmph: float
    length_m: float
    route: list
    route_index: int = 0          # which station index in route we're heading FROM
    position_km: float = 0.0      # absolute km on the whole corridor
    speed_kmph: float = 0.0
    status: str = "NOT_STARTED"   # NOT_STARTED | RUNNING | HALTED | ARRIVED
    current_delay_min: float = 0.0
    scheduled_departure: str = ""
    departed_at: Optional[datetime] = None
    held_until: Optional[datetime] = None
    held_reason: str = ""


class RailwaySimulator:
    """
    Owns the ground-truth simulated state of every train.
    Call `tick()` every N seconds to advance the simulation.
    In a real deployment this class would be replaced by a live
    GPS/signalling feed adapter with the same output schema.
    """

    def __init__(self, seed: int = 42):
        random.seed(seed)
        self.network = _load_json("network.json")
        self.station_km = {s["id"]: s["km"] for s in self.network["stations"]}
        self.sections = {s["id"]: s for s in self.network["sections"]}
        self.section_by_stations = {
            (s["from"], s["to"]): s for s in self.network["sections"]
        }

        train_data = _load_json("trains.json")["trains"]
        self.sim_start = datetime.strptime("10:00:00", "%H:%M:%S")
        self.clock = self.sim_start

        self.trains: dict[str, TrainState] = {}
        for t in train_data:
            sched = datetime.strptime(t["scheduled_departure"], "%H:%M:%S")
            self.trains[t["train_id"]] = TrainState(
                train_id=t["train_id"],
                name=t["name"],
                type=t["type"],
                priority=t["priority"],
                max_speed_kmph=t["max_speed_kmph"],
                length_m=t["length_m"],
                route=t["route"],
                position_km=self.station_km[t["route"][0]],
                scheduled_departure=t["scheduled_departure"],
                current_delay_min=t.get("initial_delay_min", 0),
            )
            self.trains[t["train_id"]]._sched_dt = sched  # type: ignore

    def _section_for_position(self, train: TrainState):
        """Return the section object the train is currently traversing, or None if at a station."""
        if train.route_index >= len(train.route) - 1:
            return None
        frm, to = train.route[train.route_index], train.route[train.route_index + 1]
        return self.section_by_stations.get((frm, to))

    def tick(self, seconds: int = 30):
        """Advance simulation clock by `seconds` and update every train."""
        self.clock += timedelta(seconds=seconds)

        for train in self.trains.values():
            sched_dt = getattr(train, "_sched_dt")
            effective_departure = sched_dt + timedelta(minutes=train.current_delay_min)

            if train.status == "ARRIVED":
                continue

            if train.status == "NOT_STARTED":
                if self.clock >= effective_departure:
                    train.status = "RUNNING"
                    train.departed_at = self.clock
                    train.speed_kmph = train.max_speed_kmph * 0.9
                continue

            if train.status == "HALTED":
                if train.held_until and self.clock >= train.held_until:
                    train.status = "RUNNING"
                    train.speed_kmph = train.max_speed_kmph * 0.7
                    train.held_until = None
                    train.held_reason = ""
                else:
                    train.speed_kmph = 0
                    continue

            section = self._section_for_position(train)
            if section is None:
                train.status = "ARRIVED"
                train.speed_kmph = 0
                continue

            # Simulate small random speed variation (weather, track conditions, minor signal waits)
            noise = random.uniform(-0.08, 0.03)
            train.speed_kmph = max(
                10, min(train.max_speed_kmph, section["max_speed_kmph"]) * (1 + noise)
            )

            distance_km = train.speed_kmph * (seconds / 3600.0)
            train.position_km += distance_km

            next_station_km = self.station_km[train.route[train.route_index + 1]]
            if train.position_km >= next_station_km:
                train.position_km = next_station_km
                train.route_index += 1
                # dwell / stop time adds to delay tracking
                dwell = random.choice([0, 0, 30, 60])
                if dwell:
                    train.status = "HALTED"
                    train.held_until = self.clock + timedelta(seconds=dwell)
                    train.held_reason = "Scheduled stop"

                # random small chance of an operational delay event
                if random.random() < 0.10:
                    extra_delay = random.uniform(1, 5)
                    train.current_delay_min += extra_delay

    def apply_control_action(self, train_id: str, action: str, hold_seconds: int = 0, reason: str = ""):
        """Called by the optimizer/dispatcher to actually execute a decision."""
        train = self.trains[train_id]
        if action == "HOLD":
            train.status = "HALTED"
            train.held_until = self.clock + timedelta(seconds=hold_seconds)
            train.held_reason = reason or "AI-recommended hold"
            train.current_delay_min += hold_seconds / 60.0

    def get_state(self) -> dict:
        """Full snapshot of the railway network — the Digital Twin's raw feed."""
        return {
            "sim_time": self.clock.strftime("%H:%M:%S"),
            "trains": [
                {
                    "train_id": t.train_id,
                    "name": t.name,
                    "type": t.type,
                    "priority": t.priority,
                    "position_km": round(t.position_km, 2),
                    "speed_kmph": round(t.speed_kmph, 1),
                    "status": t.status,
                    "current_delay_min": round(t.current_delay_min, 1),
                    "current_section": self._section_for_position(t)["id"]
                    if self._section_for_position(t)
                    else None,
                    "next_station": t.route[t.route_index + 1]
                    if t.route_index + 1 < len(t.route)
                    else None,
                    "held_reason": t.held_reason,
                }
                for t in self.trains.values()
            ],
        }


if __name__ == "__main__":
    sim = RailwaySimulator()
    for _ in range(5):
        sim.tick(30)
        print(json.dumps(sim.get_state(), indent=2))
