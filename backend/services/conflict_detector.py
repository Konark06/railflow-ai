"""
RAILFLOW AI - Predictive Conflict Detection Engine
Given current train states + predicted ETAs, forecasts whether two or more
trains will violate minimum safe headway in the same section/track within
the lookahead horizon, BEFORE it happens.
"""

from dataclasses import dataclass
from itertools import combinations
from typing import Optional


@dataclass
class PredictedConflict:
    section_id: str
    train_a: str
    train_b: str
    train_a_entry_eta_sec: float
    train_b_entry_eta_sec: float
    headway_gap_sec: float
    required_headway_sec: float
    risk_level: str  # LOW | MEDIUM | HIGH
    conflict_type: str  # "same_track" | "junction" | "overtaking" | "platform"

    def to_dict(self):
        return {
            "section_id": self.section_id,
            "train_a": self.train_a,
            "train_b": self.train_b,
            "train_a_entry_eta_sec": round(self.train_a_entry_eta_sec, 1),
            "train_b_entry_eta_sec": round(self.train_b_entry_eta_sec, 1),
            "headway_gap_sec": round(self.headway_gap_sec, 1),
            "required_headway_sec": self.required_headway_sec,
            "risk_level": self.risk_level,
            "conflict_type": self.conflict_type,
        }


class ConflictDetector:
    def __init__(self, network: dict, lookahead_sec: int = 1800):
        self.sections = {s["id"]: s for s in network["sections"]}
        self.lookahead_sec = lookahead_sec

    @staticmethod
    def _risk_level(gap_sec: float, required_sec: float) -> str:
        if gap_sec <= 0:
            return "HIGH"
        ratio = gap_sec / required_sec
        if ratio < 0.5:
            return "HIGH"
        if ratio < 1.0:
            return "MEDIUM"
        return "LOW"

    def detect(self, section_etas: list[dict]) -> list[PredictedConflict]:
        """
        section_etas: list of dicts, one per (train, section) prediction:
            {
              "train_id": str,
              "section_id": str,
              "priority": int,
              "entry_eta_sec": float,  # seconds from now until train enters this section
              "exit_eta_sec": float,   # seconds from now until train fully clears the section
            }
        Only pairs entering the SAME section within the lookahead window are checked.
        """
        conflicts: list[PredictedConflict] = []

        by_section: dict[str, list[dict]] = {}
        for e in section_etas:
            if e["entry_eta_sec"] <= self.lookahead_sec:
                by_section.setdefault(e["section_id"], []).append(e)

        for section_id, entries in by_section.items():
            section = self.sections.get(section_id)
            if not section:
                continue
            required_headway = section["min_headway_sec"]
            is_single = section["tracks"] == 1

            for a, b in combinations(entries, 2):
                # On a double/multi-track section, trains in the SAME direction still need
                # headway; opposite-direction trains on separate tracks generally don't conflict.
                # For this prototype we conservatively check headway for all pairs on single-line
                # sections, and only same-direction pairs on multi-track sections.
                gap = abs(a["entry_eta_sec"] - b["entry_eta_sec"])

                if not is_single:
                    # crude same-direction check could be added via a "direction" field;
                    # kept conservative here by still flagging tight gaps as MEDIUM/LOW risk
                    required_headway_eff = required_headway
                else:
                    required_headway_eff = required_headway

                if gap < required_headway_eff * 1.5:  # flag anything approaching the limit
                    risk = self._risk_level(gap, required_headway_eff)
                    if risk == "LOW" and not is_single:
                        continue  # low-risk multi-track pairs aren't actionable conflicts
                    conflicts.append(
                        PredictedConflict(
                            section_id=section_id,
                            train_a=a["train_id"],
                            train_b=b["train_id"],
                            train_a_entry_eta_sec=a["entry_eta_sec"],
                            train_b_entry_eta_sec=b["entry_eta_sec"],
                            headway_gap_sec=gap,
                            required_headway_sec=required_headway_eff,
                            risk_level=risk,
                            conflict_type="same_track" if is_single else "overtaking",
                        )
                    )

        # sort most urgent (soonest, highest risk) first
        order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        conflicts.sort(key=lambda c: (order[c.risk_level], min(c.train_a_entry_eta_sec, c.train_b_entry_eta_sec)))
        return conflicts


if __name__ == "__main__":
    import json
    from pathlib import Path

    network = json.load(open(Path(__file__).resolve().parent.parent.parent / "simulation" / "network.json"))
    detector = ConflictDetector(network)

    sample_etas = [
        {"train_id": "T101", "section_id": "SEC_1", "priority": 1, "entry_eta_sec": 60, "exit_eta_sec": 1500},
        {"train_id": "T205", "section_id": "SEC_1", "priority": 2, "entry_eta_sec": 160, "exit_eta_sec": 1700},
        {"train_id": "T330", "section_id": "SEC_1", "priority": 4, "entry_eta_sec": 900, "exit_eta_sec": 3000},
    ]
    for c in detector.detect(sample_etas):
        print(c.to_dict())
