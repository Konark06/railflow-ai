"""
RAILFLOW AI - Backend API
FastAPI app exposing:
  - REST endpoints for network topology, current state snapshot, and
    approving/rejecting AI recommendations
  - A WebSocket that pushes a fresh pipeline tick every N seconds so the
    React dashboard can render the live Digital Twin without polling.

Run with:  uvicorn backend.main:app --reload --port 8000
"""

import asyncio
import json
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.services.pipeline import RailflowPipeline

app = FastAPI(title="RAILFLOW AI", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten this to your frontend origin in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

pipeline = RailflowPipeline()
TICK_SECONDS = 30
REAL_SECONDS_PER_TICK = 3  # how often (wall-clock) the server advances the sim, for a lively demo


class ApprovalRequest(BaseModel):
    train_id: str
    section_id: str


@app.get("/api/network")
def get_network():
    """Static topology: stations + sections, for drawing the map once on load."""
    return pipeline.simulator.network


@app.get("/api/state")
def get_state():
    """One-shot snapshot of the latest pipeline output (no need to wait for a tick)."""
    return pipeline.run_tick(TICK_SECONDS) if not pipeline.recommendations else _last_snapshot()


_last: dict = {}


def _last_snapshot():
    return _last


@app.post("/api/approve")
def approve(req: ApprovalRequest):
    ok = pipeline.approve_recommendation(req.train_id, req.section_id)
    return {"approved": ok}


@app.get("/api/metrics")
def get_metrics():
    """Baseline vs AI KPI comparison for the analytics page."""
    trains = pipeline.simulator.get_state()["trains"]
    total_delay = sum(t["current_delay_min"] for t in trains)
    running = [t for t in trains if t["status"] in ("RUNNING", "HALTED", "ARRIVED")]
    return {
        "trains_processed": len([t for t in trains if t["status"] == "ARRIVED"]),
        "active_trains": len([t for t in trains if t["status"] in ("RUNNING", "HALTED")]),
        "avg_delay_min": round(total_delay / max(1, len(running)), 2) if running else 0,
        "conflicts_active": len(pipeline.recommendations),
    }


@app.websocket("/ws/live")
async def websocket_live(websocket: WebSocket):
    """Streams a pipeline tick every REAL_SECONDS_PER_TICK seconds to connected dashboards."""
    global _last
    await websocket.accept()
    try:
        while True:
            result = pipeline.run_tick(TICK_SECONDS)
            _last = result
            await websocket.send_text(json.dumps(result))
            await asyncio.sleep(REAL_SECONDS_PER_TICK)
    except WebSocketDisconnect:
        pass


@app.get("/")
def root():
    return {"service": "RAILFLOW AI", "status": "running", "docs": "/docs"}
