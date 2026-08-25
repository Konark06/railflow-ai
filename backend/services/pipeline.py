"""
RAILFLOW AI - Pipeline Orchestrator
Implements the exact 12-step decision loop:
  1. Receive live/simulated train positions
  2. Update Digital Twin
  3. Predict ETAs and delays
  4. Forecast next 15-30 minutes
  5. Detect possible conflicts
  6. Generate possible actions
  7. Run constrained optimization
  8. Validate safety rules
  9. Rank recommendations
  10. Show best recommendation to controller
  11. Controller approves/rejects   (handled by the API layer, not here)
  12. Digital Twin updates          (next tick)
"""

import random
from pathlib import Path

from backend.services.simulator import RailwaySimulator
from backend.services.conflict_detector import ConflictDetector
from backend.services.safety_validator import SafetyValidator
from backend.ai.delay_predictor import DelayPredictor, FEATURE_COLUMNS
from optimizer.scheduler import TrainRequest, SectionOptimizer, compare_total_delay


class RailflowPipeline:
    def __init__(self):
        self.simulator = RailwaySimulator()
        self.conflict_detector = ConflictDetector(self.simulator.network)
        self.safety_validator = SafetyValidator(self.simulator.sections)
        self.delay_predictor = DelayPredictor()
        self.recommendations: list[dict] = []

    def _build_features_for_train(self, train, section: dict, congestion: float) -> dict:
        return {
            "current_delay_min": train.current_delay_min,
            "speed_kmph": train.speed_kmph if train.speed_kmph > 0 else train.max_speed_kmph * 0.8,
            "max_speed_kmph": train.max_speed_kmph,
            "speed_ratio": min(1.0, (train.speed_kmph or train.max_speed_kmph * 0.8) / train.max_speed_kmph),
            "distance_to_next_km": max(
                0.1, self.simulator.station_km[train.route[train.route_index + 1]] - train.position_km
            ) if train.route_index + 1 < len(train.route) else 0.1,
            "section_congestion": congestion,
            "priority": train.priority,
            "is_single_line": 1 if section and section["tracks"] == 1 else 0,
            "weather_severity": 0,  # could be wired to a live weather feed
            "num_scheduled_stops_ahead": max(0, len(train.route) - train.route_index - 2),
        }

    def run_tick(self, tick_seconds: int = 30) -> dict:
        # Steps 1-2: advance simulation / refresh Digital Twin
        self.simulator.tick(tick_seconds)
        state = self.simulator.get_state()

        # compute congestion per section (trains currently in it / track count)
        section_train_count: dict[str, int] = {}
        for t in state["trains"]:
            if t["current_section"]:
                section_train_count[t["current_section"]] = section_train_count.get(t["current_section"], 0) + 1

        # Steps 3-4: predict added delay / ETA for each running train
        section_etas = []
        predictions_by_train = {}
        for train in self.simulator.trains.values():
            section = self.simulator._section_for_position(train)
            if train.status not in ("RUNNING", "HALTED") or section is None:
                continue

            congestion = min(
                1.0, section_train_count.get(section["id"], 1) / max(1, section["tracks"])
            )
            features = self._build_features_for_train(train, section, congestion)
            prediction = self.delay_predictor.predict_added_delay(features)
            predictions_by_train[train.train_id] = prediction

            remaining_km = max(0.01, self.simulator.station_km[train.route[train.route_index + 1]] - train.position_km)
            travel_speed = train.speed_kmph if train.speed_kmph > 5 else train.max_speed_kmph * 0.7
            base_entry_sec = (remaining_km / travel_speed) * 3600
            entry_eta_sec = base_entry_sec + prediction["predicted_added_delay_min"] * 60
            exit_eta_sec = entry_eta_sec + (section["length_km"] / travel_speed) * 3600

            section_etas.append(
                {
                    "train_id": train.train_id,
                    "section_id": section["id"],
                    "priority": train.priority,
                    "entry_eta_sec": entry_eta_sec,
                    "exit_eta_sec": exit_eta_sec,
                }
            )

        # Step 5: detect conflicts
        conflicts = self.conflict_detector.detect(section_etas)

        # Steps 6-9: for each conflicted section, optimize + validate + rank
        recommendations = []
        conflicted_sections = {c.section_id for c in conflicts if c.risk_level in ("HIGH", "MEDIUM")}

        for section_id in conflicted_sections:
            section = self.simulator.sections[section_id]
            entries_here = [e for e in section_etas if e["section_id"] == section_id]

            requests = [
                TrainRequest(
                    train_id=e["train_id"],
                    priority=e["priority"],
                    earliest_entry_sec=e["entry_eta_sec"],
                    original_rank=i,
                )
                for i, e in enumerate(sorted(entries_here, key=lambda x: x["entry_eta_sec"]))
            ]

            optimizer = SectionOptimizer(min_headway_sec=section["min_headway_sec"])
            plan = optimizer.optimize(requests)

            is_safe, violations = self.safety_validator.validate_plan(section_id, plan)

            impact = compare_total_delay(plan, requests, section["min_headway_sec"])

            for decision in plan:
                original = next(e for e in entries_here if e["train_id"] == decision.train_id)
                if decision.hold_sec > 5:  # only surface meaningful holds as recommendations
                    conf = predictions_by_train.get(decision.train_id, {}).get("confidence", 0.75)
                    recommendations.append(
                        {
                            "section_id": section_id,
                            "train_id": decision.train_id,
                            "action": "HOLD",
                            "hold_sec": decision.hold_sec,
                            "sequence_position": decision.sequence_position,
                            "reason": (
                                f"Holding {decision.train_id} for {decision.hold_sec:.0f}s in {section_id} "
                                f"resolves a predicted headway conflict and reduces total network "
                                f"delay by an estimated {impact['improvement_pct']:.1f}% vs FCFS ordering."
                            ),
                            "confidence": conf,
                            "is_safe": is_safe,
                            "safety_violations": [v.to_dict() for v in violations],
                            "expected_delay_reduction_pct": impact["improvement_pct"],
                        }
                    )

        # sort recommendations: unsafe-flagged first (need attention), then by confidence desc
        recommendations.sort(key=lambda r: (r["is_safe"], -r["confidence"]))
        self.recommendations = recommendations

        return {
            "sim_time": state["sim_time"],
            "trains": state["trains"],
            "predictions": predictions_by_train,
            "conflicts": [c.to_dict() for c in conflicts],
            "recommendations": recommendations,
        }

    def approve_recommendation(self, train_id: str, section_id: str) -> bool:
        """Step 11: controller approves -> action is actually executed on the digital twin."""
        rec = next(
            (r for r in self.recommendations if r["train_id"] == train_id and r["section_id"] == section_id),
            None,
        )
        if not rec or not rec["is_safe"]:
            return False
        self.simulator.apply_control_action(
            train_id, "HOLD", hold_seconds=int(rec["hold_sec"]), reason="Controller-approved AI recommendation"
        )
        return True


if __name__ == "__main__":
    pipeline = RailflowPipeline()
    for i in range(6):
        result = pipeline.run_tick(30)
        print(f"\n--- Tick {i+1} | sim_time={result['sim_time']} ---")
        print(f"Conflicts detected: {len(result['conflicts'])}")
        for c in result["conflicts"][:3]:
            print("  ", c)
        print(f"Recommendations: {len(result['recommendations'])}")
        for r in result["recommendations"][:3]:
            print("  ", r["train_id"], r["action"], f"{r['hold_sec']:.0f}s", "-", r["reason"])
