import React from "react";

export default function StatBar({ simTime, trains, recommendations }) {
  const active = (trains || []).filter((t) => t.status === "RUNNING" || t.status === "HALTED").length;
  const arrived = (trains || []).filter((t) => t.status === "ARRIVED").length;
  const avgDelay =
    trains && trains.length
      ? (trains.reduce((sum, t) => sum + (t.current_delay_min || 0), 0) / trains.length).toFixed(1)
      : "0.0";
  const conflicts = (recommendations || []).length;

  return (
    <div className="rf-statbar">
      <div className="rf-stat">
        <span className="rf-stat-label">Section time</span>
        <span className="rf-stat-value">{simTime || "—"}</span>
      </div>
      <div className="rf-stat">
        <span className="rf-stat-label">Active trains</span>
        <span className="rf-stat-value">{active}</span>
      </div>
      <div className="rf-stat">
        <span className="rf-stat-label">Completed</span>
        <span className="rf-stat-value">{arrived}</span>
      </div>
      <div className="rf-stat">
        <span className="rf-stat-label">Avg delay</span>
        <span className="rf-stat-value">{avgDelay} min</span>
      </div>
      <div className="rf-stat">
        <span className="rf-stat-label">Open recommendations</span>
        <span className={`rf-stat-value ${conflicts > 0 ? "rf-stat-value--alert" : ""}`}>{conflicts}</span>
      </div>
    </div>
  );
}
