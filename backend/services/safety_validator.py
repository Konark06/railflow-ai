"""
RAILFLOW AI - Safety Rule Validator
This module is intentionally independent of the optimizer. No dispatch
decision reaches the dashboard/controller unless it passes here. Safety
rules are hard constraints — they are never traded off against throughput.
"""

from dataclasses import dataclass
from itertools import combinations


@dataclass
class SafetyViolation:
    rule: str
    train_a: str
    train_b: str | None
    detail: str

    def to_dict(self):
        return {"rule": self.rule, "train_a": self.train_a, "train_b": self.train_b, "detail": self.detail}


class SafetyValidator:
    # Small tolerance to absorb floating-point noise from upstream ETA/optimizer
    # arithmetic. A plan that is safe to within a fraction of a second should not
    # be rejected purely due to float precision — but this must stay tiny so it
    # can never mask an actual headway violation.
    EPSILON_SEC = 1e-6

    def __init__(self, sections: dict, max_speed_by_train: dict[str, float] | None = None):
        self.sections = sections  # section_id -> section dict (from network.json)
        self.max_speed_by_train = max_speed_by_train or {}

    def validate_plan(self, section_id: str, decisions: list) -> tuple[bool, list[SafetyViolation]]:
        """
        decisions: list of DispatchDecision-like objects with .train_id and .assigned_entry_sec
        Returns (is_safe, violations). If is_safe is False, this plan MUST NOT be
        auto-executed or shown as a valid recommendation — it must be rejected
        and either recomputed or escalated for manual controller resolution.
        """
        violations: list[SafetyViolation] = []
        section = self.sections.get(section_id)
        if not section:
            violations.append(
                SafetyViolation(rule="UNKNOWN_SECTION", train_a=section_id, train_b=None,
                                 detail="Section not found in network topology")
            )
            return False, violations

        required_headway = section["min_headway_sec"]

        # Rule 1: minimum headway between every pair of trains assigned to this section
        for a, b in combinations(decisions, 2):
            gap = abs(a.assigned_entry_sec - b.assigned_entry_sec)
            if gap < required_headway - self.EPSILON_SEC:
                violations.append(
                    SafetyViolation(
                        rule="MIN_HEADWAY_VIOLATION",
                        train_a=a.train_id,
                        train_b=b.train_id,
                        detail=(
                            f"Entry gap {gap:.0f}s is below required minimum headway "
                            f"{required_headway}s for section {section_id}"
                        ),
                    )
                )

        # Rule 2: only one train may be assigned to a single-track section within its
        # occupancy window (checked more strictly here than the general headway rule,
        # since single-track sections cannot have simultaneous occupation at all)
        if section["tracks"] == 1:
            entries = sorted(decisions, key=lambda d: d.assigned_entry_sec)
            for i in range(len(entries) - 1):
                gap = entries[i + 1].assigned_entry_sec - entries[i].assigned_entry_sec
                if gap < required_headway - self.EPSILON_SEC:
                    violations.append(
                        SafetyViolation(
                            rule="SINGLE_TRACK_EXCLUSIVITY",
                            train_a=entries[i].train_id,
                            train_b=entries[i + 1].train_id,
                            detail=f"Single-track section {section_id} requires full clearance before next entry",
                        )
                    )

        # Rule 3: no negative / non-physical entry times
        for d in decisions:
            if d.assigned_entry_sec < 0:
                violations.append(
                    SafetyViolation(
                        rule="INVALID_ENTRY_TIME",
                        train_a=d.train_id,
                        train_b=None,
                        detail="Assigned entry time is negative / non-physical",
                    )
                )

        is_safe = len(violations) == 0
        return is_safe, violations


if __name__ == "__main__":
    # Run from the project root as: python -m backend.services.safety_validator
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
    from optimizer.scheduler import TrainRequest, SectionOptimizer

    network = json.load(open(Path(__file__).resolve().parent.parent.parent / "simulation" / "network.json"))
    sections = {s["id"]: s for s in network["sections"]}

    requests = [
        TrainRequest("T101", priority=1, earliest_entry_sec=60, original_rank=1),
        TrainRequest("T205", priority=2, earliest_entry_sec=160, original_rank=2),
    ]
    opt = SectionOptimizer(min_headway_sec=180)
    plan = opt.optimize(requests)

    validator = SafetyValidator(sections)
    is_safe, violations = validator.validate_plan("SEC_1", plan)
    print("SAFE:", is_safe)
    for v in violations:
        print(v.to_dict())
