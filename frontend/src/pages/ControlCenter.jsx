import React, { useEffect, useState } from "react";
import { useLiveFeed } from "../hooks/useLiveFeed";
import { fetchNetwork } from "../services/api";
import NetworkMap from "../components/NetworkMap";
import RecommendationCard from "../components/RecommendationCard";
import StatBar from "../components/StatBar";

export default function ControlCenter() {
  const { data, connected } = useLiveFeed();
  const [network, setNetwork] = useState(null);

  useEffect(() => {
    fetchNetwork().then(setNetwork).catch(console.error);
  }, []);

  const recommendations = data?.recommendations || [];
  const conflicts = data?.conflicts || [];

  return (
    <div className="rf-app">
      <header className="rf-header">
        <div className="rf-brand">
          <span className="rf-brand-mark" />
          <div>
            <h1>RAILFLOW AI</h1>
            <p>Precise Train Traffic Control · Section Throughput Optimizer</p>
          </div>
        </div>
        <div className={`rf-connection ${connected ? "rf-connection--live" : "rf-connection--down"}`}>
          <span className="rf-connection-dot" />
          {connected ? "Live" : "Reconnecting…"}
        </div>
      </header>

      <StatBar simTime={data?.sim_time} trains={data?.trains} recommendations={recommendations} />

      <main className="rf-main">
        <section className="rf-panel rf-panel--map">
          <h2>Live network</h2>
          <NetworkMap network={network} trains={data?.trains} />
        </section>

        <section className="rf-panel rf-panel--conflicts">
          <h2>Predicted conflicts</h2>
          {conflicts.length === 0 ? (
            <p className="rf-empty">No conflicts predicted in the next 30 minutes.</p>
          ) : (
            <ul className="rf-conflict-list">
              {conflicts.map((c, i) => (
                <li key={i} className={`rf-conflict rf-conflict--${c.risk_level.toLowerCase()}`}>
                  <span className="rf-conflict-risk">{c.risk_level}</span>
                  <span>
                    {c.train_a} vs {c.train_b} in {c.section_id}
                  </span>
                  <span className="rf-conflict-gap">gap {Math.round(c.headway_gap_sec)}s / needs {c.required_headway_sec}s</span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="rf-panel rf-panel--recs">
          <h2>AI recommendations</h2>
          {recommendations.length === 0 ? (
            <p className="rf-empty">No action needed right now.</p>
          ) : (
            recommendations.map((rec, i) => <RecommendationCard key={i} rec={rec} />)
          )}
        </section>
      </main>
    </div>
  );
}
