"""Orbital API.   uvicorn server:app --port 8002   ->  http://localhost:8002"""
from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from orbital.astro import propagate
from orbital.catalog import synthetic_catalog
from orbital.risk import assess, plan_maneuver
from orbital.screen import ScreenConfig, screen

app = FastAPI(title="Orbital")
ROOT = Path(__file__).parent
UI = ROOT / "ui" / "index.html"          # single-file fallback UI
DIST = ROOT / "web" / "dist"             # React console (cd web && npm ci && npm run build)
CAT = synthetic_catalog()
STATE: dict = {}


def _events():
    if "events" not in STATE:
        t0 = time.perf_counter()
        ev = screen(CAT, ScreenConfig(horizon_s=6 * 3600, dt_s=10, threshold_km=5))
        for k, e in enumerate(ev):
            e["id"] = k
            e.update(_orient(e))
            e["risk"] = assess(e, (CAT["kind"][e["i"]], CAT["kind"][e["j"]]))
        ev.sort(key=lambda e: -e["risk"]["pc"])
        STATE["events"], STATE["screen_s"] = ev, time.perf_counter() - t0
    return STATE["events"]


def _orient(e):
    """Put the manoeuvrable object (non-debris) first."""
    if CAT["kind"][e["i"]] == "debris" and CAT["kind"][e["j"]] != "debris":
        return {"i": e["j"], "j": e["i"], "r1": e["r2"], "v1": e["v2"], "r2": e["r1"], "v2": e["v1"]}
    return {}


@app.get("/api/catalog")
def catalog(t: float = 0.0):
    r, _ = propagate(CAT, t)
    return {"t": t, "n": len(r), "pos": np.round(r, 1).ravel().tolist(), "kind": CAT["kind"].tolist()}


@app.get("/api/conjunctions")
def conjunctions(limit: int = 50):
    ev = _events()
    return {"screen_seconds": round(STATE["screen_s"], 2), "objects": len(CAT["a"]), "count": len(ev),
            "events": [_brief(e) for e in ev[:limit]]}


@app.get("/api/conjunctions/{cid}")
def conjunction(cid: int):
    ev = next((e for e in _events() if e["id"] == cid), None)
    if ev is None:
        raise HTTPException(404)
    kinds = (CAT["kind"][ev["i"]], CAT["kind"][ev["j"]])
    ts = np.linspace(ev["tca_s"] - 2900, ev["tca_s"] + 2900, 180)
    tracks = [[propagate(CAT, t, np.array([o]))[0][0].round(1).tolist() for t in ts] for o in (ev["i"], ev["j"])]
    return _brief(ev) | {"risk": ev["risk"], "maneuver": plan_maneuver(ev, kinds), "tracks": tracks,
                         "r1": ev["r1"], "r2": ev["r2"]}


def _brief(e):
    return {"id": e["id"], "primary": CAT["name"][e["i"]], "secondary": CAT["name"][e["j"]],
            "kinds": [CAT["kind"][e["i"]], CAT["kind"][e["j"]]], "tca_s": round(e["tca_s"], 2),
            "miss_m": round(e["miss_km"] * 1000, 1), "v_rel_kms": round(e["v_rel_kms"], 2), "pc": e["risk"]["pc"]}


# ------------------------------------------------------------------ console
if (DIST / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        f = (DIST / path).resolve()
        if path and f.is_file() and DIST.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
else:
    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(UI)
