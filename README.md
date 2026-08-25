# RAILFLOW AI

**AI-Powered Precise Train Traffic Control — Maximizing Section Throughput**
Prototype for SIH25022.

Predicts train delays, forecasts conflicts before they happen, and recommends
safe, optimized dispatch decisions (hold / resequence) to a human controller
via a live dashboard.

```
Digital Twin → ETA Prediction (ML) → Conflict Detection → OR-Tools Optimizer
   → Safety Validator → AI Recommendation → Human Approval → Dispatch
```

---

## Project layout

```
railflow-ai/
├── backend/
│   ├── main.py                    # FastAPI app (REST + WebSocket)
│   ├── ai/
│   │   └── delay_predictor.py     # XGBoost ETA/delay model
│   └── services/
│       ├── simulator.py           # Synthetic live train movement
│       ├── conflict_detector.py   # Predictive headway conflict detection
│       ├── safety_validator.py    # Independent hard-rule safety check
│       └── pipeline.py            # Orchestrates the full 12-step decision loop
├── optimizer/
│   └── scheduler.py               # OR-Tools CP-SAT sequencing/scheduling
├── simulation/
│   ├── network.json               # Stations + sections topology
│   └── trains.json                # Synthetic train roster/schedule
├── frontend/                      # React + Vite control-room dashboard
├── requirements.txt
└── README.md
```

---

## Quick start

### 1. Backend

```bash
cd railflow-ai
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

uvicorn backend.main:app --reload --port 8000
```

The first run will train the XGBoost delay model on synthetic historical
data and cache it to `backend/ai/delay_model.joblib` (a few seconds).

API docs: http://localhost:8000/docs
WebSocket feed: ws://localhost:8000/ws/live

### 2. Frontend

```bash
cd railflow-ai/frontend
npm install
npm run dev
```

Open http://localhost:5173 — the dashboard connects to the backend
WebSocket automatically and starts showing live train positions,
predicted conflicts, and AI recommendations within the first minute of
simulated time (trains depart starting ~10:00, first conflict appears
around simulated 10:11).

### 3. Try the demo scenario

The seeded scenario reproduces the classic conflict from the design doc:
`T101` (Rajdhani Express, priority 1) is delayed 8 minutes and catches up
to `T205` (Passenger, priority 2) on the single-line section `SEC_1`
between Station A and Station B. Watch the dashboard:

1. **Predicted conflicts** panel shows the risk escalate from LOW → MEDIUM → HIGH as the trains approach.
2. **AI recommendations** panel proposes holding `T205` for the minimum time needed, with a plain-language reason and confidence score.
3. Click **Approve** to dispatch the hold to the digital twin; click **Simulate** or **Reject** to explore alternatives.

---

## Design notes / what's real vs. fallback

This is a hackathon-grade prototype, built to demonstrate the full
architecture end-to-end rather than to reflect validated operational data.

- **Simulator**: fully synthetic train movement (`backend/services/simulator.py`). Replace with a live GPS/signalling feed adapter that emits the same `TrainState` schema to go from prototype to production data source.
- **Delay predictor**: trained on a synthetic historical dataset (`generate_synthetic_training_data()` in `delay_predictor.py`) that encodes plausible relationships (congestion, weather, priority, current delay → added delay). Swap in real operational logs for production accuracy. If `xgboost`/`scikit-learn` aren't installed, the module automatically falls back to a small numpy ridge-regression model so the pipeline still runs — but you should install the real ML stack via `requirements.txt` for meaningful predictions.
- **Optimizer**: uses Google OR-Tools CP-SAT to solve entry-time sequencing under hard headway constraints, minimizing priority-weighted total hold time. Falls back to a priority-weighted greedy scheduler if `ortools` isn't installed — always safe, just not globally optimal.
- **Safety validator**: deliberately kept independent from the optimizer. No recommendation reaches the dashboard, and none can be approved, unless it passes hard headway/exclusivity checks here. This is the "AI never overrides safety" guarantee from the design.

## Extending this prototype

- **Reinforcement learning layer**: `backend/services/pipeline.py`'s recommendation loop is the natural insertion point for an RL policy (state = digital twin snapshot, action = hold/reroute/resequence, reward = throughput − delay − 1000×safety violation) as a future enhancement layered on top of the OR-Tools baseline, per the design doc's "RL concept + OR-Tools working prototype" strategy.
- **What-if simulation**: `RailwaySimulator` can be forked/deep-copied to run counterfactual scenarios ("what if T101 is delayed 15 more minutes?") without touching the live digital twin.
- **More sections/trains**: extend `simulation/network.json` and `simulation/trains.json` — nothing else needs to change, the pipeline is fully data-driven.
