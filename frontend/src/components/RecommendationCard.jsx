import React, { useState } from "react";
import { approveRecommendation } from "../services/api";

export default function RecommendationCard({ rec }) {
  const [status, setStatus] = useState("pending"); // pending | approved | rejected

  async function handleApprove() {
    try {
      const result = await approveRecommendation(rec.train_id, rec.section_id);
      setStatus(result.approved ? "approved" : "rejected");
    } catch {
      setStatus("rejected");
    }
  }

  function handleReject() {
    setStatus("rejected");
  }

  const confidencePct = Math.round(rec.confidence * 100);
  const lowConfidence = confidencePct < 65;

  return (
    <div className={`rf-rec ${!rec.is_safe ? "rf-rec--unsafe" : ""}`}>
      <div className="rf-rec-head">
        <span className="rf-rec-action">
          {rec.action} · {rec.train_id}
        </span>
        <span className="rf-rec-section">{rec.section_id}</span>
      </div>

      <p className="rf-rec-reason">{rec.reason}</p>

      <div className="rf-rec-meta">
        <div className="rf-rec-confidence">
          <span>Confidence</span>
          <div className="rf-confidence-bar">
            <div
              className="rf-confidence-fill"
              style={{
                width: `${confidencePct}%`,
                background: lowConfidence ? "#ff6a3d" : "#3dd9c4",
              }}
            />
          </div>
          <span>{confidencePct}%</span>
        </div>
        {lowConfidence && <span className="rf-rec-warning">⚠ Manual review recommended</span>}
        {!rec.is_safe && <span className="rf-rec-warning">⛔ Safety validator rejected this plan</span>}
      </div>

      {status === "pending" ? (
        <div className="rf-rec-buttons">
          <button className="rf-btn rf-btn--approve" onClick={handleApprove} disabled={!rec.is_safe}>
            Approve
          </button>
          <button className="rf-btn rf-btn--reject" onClick={handleReject}>
            Reject
          </button>
          <button className="rf-btn rf-btn--simulate">Simulate</button>
        </div>
      ) : (
        <div className={`rf-rec-status rf-rec-status--${status}`}>
          {status === "approved" ? "✓ Approved — dispatching" : "✕ Rejected by controller"}
        </div>
      )}
    </div>
  );
}
