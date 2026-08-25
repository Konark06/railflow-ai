"""
RAILFLOW AI - Optimization Engine
Uses Google OR-Tools CP-SAT to decide the optimal entry sequence and entry
time (hold decisions) for trains converging on a contested section, subject
to hard safety headway constraints. This is the "brain" that turns
conflict predictions into an actionable, safety-validated dispatch plan.
"""

from dataclasses import dataclass

try:
    from ortools.sat.python import cp_model
    _HAS_ORTOOLS = True
except ImportError:
    _HAS_ORTOOLS = False


@dataclass
class TrainRequest:
    train_id: str
    priority: int              # 1 = highest priority
    earliest_entry_sec: float  # earliest time (from now) the train could physically enter
    original_rank: int         # position in the "natural" FCFS order, for tie-breaking / reporting


@dataclass
class DispatchDecision:
    train_id: str
    assigned_entry_sec: float
    hold_sec: float
    sequence_position: int

    def to_dict(self):
        return {
            "train_id": self.train_id,
            "assigned_entry_sec": round(self.assigned_entry_sec, 1),
            "hold_sec": round(self.hold_sec, 1),
            "sequence_position": self.sequence_position,
        }


class SectionOptimizer:
    """
    Solves: given N trains wanting to enter a single contested section,
    find entry times that respect minimum headway, prefer higher-priority
    trains going earlier where reasonably possible, and minimize total
    weighted delay (holding time), all as HARD constraints where safety
    is concerned and soft (objective) costs for efficiency.
    """

    def __init__(self, min_headway_sec: int, horizon_sec: int = 3600):
        self.min_headway_sec = min_headway_sec
        self.horizon_sec = horizon_sec

    def optimize(self, requests: list[TrainRequest]) -> list[DispatchDecision]:
        if _HAS_ORTOOLS:
            return self._optimize_cp_sat(requests)
        return self._optimize_greedy_fallback(requests)

    # ---------- OR-Tools CP-SAT implementation ----------
    def _optimize_cp_sat(self, requests: list[TrainRequest]) -> list[DispatchDecision]:
        model = cp_model.CpModel()
        n = len(requests)
        horizon = int(self.horizon_sec)

        entry_vars = []
        for r in requests:
            earliest = int(max(0, r.earliest_entry_sec))
            v = model.NewIntVar(earliest, horizon, f"entry_{r.train_id}")
            entry_vars.append(v)

        # Pairwise ordering + headway (hard safety constraint): for every pair,
        # either A enters at least `headway` before B, or B enters at least
        # `headway` before A — single track, one train at a time.
        for i in range(n):
            for j in range(i + 1, n):
                headway = self.min_headway_sec
                order_a_first = model.NewBoolVar(f"order_{i}_before_{j}")
                model.Add(entry_vars[j] - entry_vars[i] >= headway).OnlyEnforceIf(order_a_first)
                model.Add(entry_vars[i] - entry_vars[j] >= headway).OnlyEnforceIf(order_a_first.Not())

        # Objective: minimize weighted total hold time (entry - earliest_possible),
        # weighted more heavily for higher-priority trains so they are held less.
        weighted_terms = []
        for idx, r in enumerate(requests):
            weight = 5 - r.priority  # priority 1 -> weight 4, priority 4 -> weight 1
            hold = model.NewIntVar(0, horizon, f"hold_{r.train_id}")
            model.Add(hold == entry_vars[idx] - int(max(0, r.earliest_entry_sec)))
            weighted_terms.append(weight * hold)

        model.Minimize(sum(weighted_terms))

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 5.0
        solver.parameters.num_search_workers = 4
        status = solver.Solve(model)

        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            # Safety net: fall back to greedy if the solver can't find a solution in time
            return self._optimize_greedy_fallback(requests)

        results = []
        solved = [
            (requests[i].train_id, solver.Value(entry_vars[i]), requests[i].earliest_entry_sec)
            for i in range(n)
        ]
        solved.sort(key=lambda x: x[1])
        for pos, (train_id, entry_sec, earliest) in enumerate(solved, start=1):
            results.append(
                DispatchDecision(
                    train_id=train_id,
                    assigned_entry_sec=entry_sec,
                    hold_sec=max(0.0, entry_sec - earliest),
                    sequence_position=pos,
                )
            )
        return results

    # ---------- Pure-Python greedy fallback (used if OR-Tools isn't installed, or as solver timeout safety net) ----------
    def _optimize_greedy_fallback(self, requests: list[TrainRequest]) -> list[DispatchDecision]:
        """
        Priority-weighted earliest-deadline-first greedy scheduler.
        Not globally optimal like CP-SAT, but always produces a safe,
        headway-respecting sequence — used as a guaranteed fallback so the
        system never has "no plan" if OR-Tools is unavailable at runtime.
        """
        ordered = sorted(requests, key=lambda r: (r.priority, r.earliest_entry_sec))
        results = []
        last_entry = -1e9
        for pos, r in enumerate(ordered, start=1):
            entry = max(r.earliest_entry_sec, last_entry + self.min_headway_sec)
            results.append(
                DispatchDecision(
                    train_id=r.train_id,
                    assigned_entry_sec=entry,
                    hold_sec=max(0.0, entry - r.earliest_entry_sec),
                    sequence_position=pos,
                )
            )
            last_entry = entry
        return results


def compare_total_delay(
    decisions: list[DispatchDecision],
    requests: list[TrainRequest],
    min_headway_sec: int,
) -> dict:
    """
    Utility for the dashboard: computes baseline (naive FCFS / original-rank
    order, back-to-back at minimum headway) total hold time vs the
    optimizer's total hold time, so the UI can show a measurable improvement.
    """
    baseline_sorted = sorted(requests, key=lambda r: r.original_rank)
    last_entry = -1e9
    baseline_total_hold = 0.0
    for r in baseline_sorted:
        entry = max(r.earliest_entry_sec, last_entry + min_headway_sec)
        baseline_total_hold += max(0.0, entry - r.earliest_entry_sec)
        last_entry = entry

    optimized_total_hold = sum(d.hold_sec for d in decisions)
    improvement_pct = (
        100.0 * (baseline_total_hold - optimized_total_hold) / baseline_total_hold
        if baseline_total_hold > 0
        else 0.0
    )

    return {
        "baseline_total_hold_sec": round(baseline_total_hold, 1),
        "optimized_total_hold_sec": round(optimized_total_hold, 1),
        "improvement_pct": round(improvement_pct, 1),
    }


if __name__ == "__main__":
    requests = [
        TrainRequest(train_id="T101", priority=1, earliest_entry_sec=60, original_rank=1),
        TrainRequest(train_id="T205", priority=2, earliest_entry_sec=160, original_rank=2),
        TrainRequest(train_id="T330", priority=4, earliest_entry_sec=300, original_rank=3),
    ]
    opt = SectionOptimizer(min_headway_sec=180)
    plan = opt.optimize(requests)
    for d in plan:
        print(d.to_dict())
    print(compare_total_delay(plan, requests, min_headway_sec=180))
