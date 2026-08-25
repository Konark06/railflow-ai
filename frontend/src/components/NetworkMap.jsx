import React from "react";

const PRIORITY_COLOR = {
  1: "#ff6a3d", // express - signal amber/red family
  2: "#3dd9c4", // passenger - cyan
  3: "#c9b6ff", // suburban - lilac
  4: "#8a94a6", // freight - muted steel
};

const STATUS_LABEL = {
  NOT_STARTED: "Not started",
  RUNNING: "Running",
  HALTED: "Held",
  ARRIVED: "Arrived",
};

export default function NetworkMap({ network, trains }) {
  if (!network) return null;

  const stations = network.stations;
  const minKm = stations[0].km;
  const maxKm = stations[stations.length - 1].km;
  const span = maxKm - minKm;

  const toPct = (km) => ((km - minKm) / span) * 100;

  const trainsBySection = {};
  (trains || []).forEach((t) => {
    if (t.current_section && t.status !== "ARRIVED") {
      trainsBySection[t.current_section] = trainsBySection[t.current_section] || [];
      trainsBySection[t.current_section].push(t);
    }
  });

  return (
    <div className="rf-map">
      <div className="rf-map-track">
        {network.sections.map((sec) => {
          const fromStation = stations.find((s) => s.id === sec.from);
          const toStation = stations.find((s) => s.id === sec.to);
          const left = toPct(fromStation.km);
          const width = toPct(toStation.km) - left;
          const occupants = trainsBySection[sec.id] || [];
          return (
            <div
              key={sec.id}
              className={`rf-section ${sec.tracks === 1 ? "rf-section--single" : "rf-section--double"}`}
              style={{ left: `${left}%`, width: `${width}%` }}
              title={`${sec.id} · ${sec.tracks === 1 ? "Single line" : "Double line"} · min headway ${sec.min_headway_sec}s`}
            >
              <span className="rf-section-label">{sec.id}</span>
              {occupants.map((t, i) => {
                const stationFromKm = fromStation.km;
                const stationToKm = toStation.km;
                const progress = sec.length_km
                  ? Math.min(1, Math.max(0, (t.position_km - stationFromKm) / (stationToKm - stationFromKm)))
                  : 0;
                return (
                  <div
                    key={t.train_id}
                    className={`rf-train ${t.status === "HALTED" ? "rf-train--held" : ""}`}
                    style={{
                      left: `${progress * 100}%`,
                      background: PRIORITY_COLOR[t.priority] || "#8a94a6",
                      top: `${8 + i * 20}px`,
                    }}
                  >
                    <span className="rf-train-dot" />
                    <span className="rf-train-tag">{t.train_id}</span>
                  </div>
                );
              })}
            </div>
          );
        })}

        {stations.map((s) => (
          <div key={s.id} className="rf-station" style={{ left: `${toPct(s.km)}%` }}>
            <div className="rf-station-marker" />
            <div className="rf-station-label">{s.name}</div>
          </div>
        ))}
      </div>

      <div className="rf-legend">
        {Object.entries(PRIORITY_COLOR).map(([p, color]) => (
          <div key={p} className="rf-legend-item">
            <span className="rf-legend-dot" style={{ background: color }} />
            {p === "1" ? "Express" : p === "2" ? "Passenger" : p === "3" ? "Suburban" : "Freight"}
          </div>
        ))}
      </div>
    </div>
  );
}
