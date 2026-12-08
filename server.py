"""Orbital API.   uvicorn server:app --port 8002   ->  http://localhost:8002

Catalog source:  ORBITAL_TLE=path/to/file.tle  screens real element sets with SGP4 (TLE-grade
covariance); otherwise the synthetic catalog with SP-grade covariance. The screen runs in a
background thread at startup; /api/status reports progress until it is done.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from orbital.astro import propagate
from orbital.catalog import load_tle_file, synthetic_catalog
from orbital.cdm import epoch_utc, to_cdm
from orbital.risk import assess, plan_maneuver, tier
from orbital.screen import ACTIVE, ScreenConfig, ScreenStats, screen

app = FastAPI(title="Orbital")
ROOT = Path(__file__).parent
UI = ROOT / "ui" / "index.html"          # single-file fallback UI
DIST = ROOT / "web" / "dist"             # React console (cd web && npm ci && npm run build)
BENCH = ROOT / "results" / "bench.json"

TLE = os.environ.get("ORBITAL_TLE")
CAT = load_tle_file(TLE) if TLE else synthetic_catalog()
MODEL = "TLE" if TLE else "SP"
CFG = ScreenConfig(horizon_s=float(os.environ.get("ORBITAL_HORIZON_H", 6)) * 3600, dt_s=10, threshold_km=5)
STATE: dict = {"state": "screening", "progress": 0.0, "events": [], "stats": None, "maneuvers": {}}
LOCK = threading.Lock()


def _run_screen():
    st = ScreenStats()
    t0 = time.perf_counter()
    ev = screen(CAT, CFG, st, progress=lambda f: STATE.__setitem__("progress", round(f, 3)))
    t1 = time.perf_counter()
    for e in ev:
        e.update(_orient(e))
        e["risk"] = assess(e, (CAT["kind"][e["i"]], CAT["kind"][e["j"]]), MODEL)
    ev.sort(key=lambda e: -e["risk"]["pc"])
    for k, e in enumerate(ev):
        e["id"] = k
    STATE.update(events=ev, stats=st.as_dict() | {"wall_s": round(t1 - t0, 2), "assess_s": round(time.perf_counter() - t1, 2)},
                 state="ready", progress=1.0)


threading.Thread(target=_run_screen, daemon=True).start()


def _orient(e):
    """Put the manoeuvrable object first (an active satellite before debris or a rocket body)."""
    ki, kj = CAT["kind"][e["i"]], CAT["kind"][e["j"]]
    if ki not in ACTIVE and kj in ACTIVE:
        return {"i": e["j"], "j": e["i"], "r1": e["r2"], "v1": e["v2"], "r2": e["r1"], "v2": e["v1"]}
    return {}


def _events():
    if STATE["state"] != "ready":
        raise HTTPException(503, detail={"state": STATE["state"], "progress": STATE["progress"]})
    return STATE["events"]


def _event(cid: int):
    ev = _events()
    if not 0 <= cid < len(ev):
        raise HTTPException(404)
    return ev[cid]


@app.get("/api/status")
def status():
    return {"state": STATE["state"], "progress": STATE["progress"], "stats": STATE["stats"],
            "source": "tle" if TLE else "synthetic", "covariance": MODEL, "objects": int(len(CAT["a"])),
            "epoch": epoch_utc(CAT).isoformat(), "horizon_s": CFG.horizon_s, "threshold_km": CFG.threshold_km,
            "kinds": {k: int((CAT["kind"] == k).sum()) for k in ("constellation", "payload", "rocket_body", "debris")}}


@app.get("/api/catalog")
def catalog(t: float = 0.0):
    r, _ = propagate(CAT, t)
    return {"t": t, "n": len(r), "pos": np.round(r, 1).ravel().tolist(), "kind": CAT["kind"].tolist()}


@app.get("/api/conjunctions")
def conjunctions(limit: int = 200, assets_only: bool = False):
    ev = _events()
    if assets_only:
        ev = [e for e in ev if CAT["kind"][e["i"]] in ACTIVE]
    tiers = {t: sum(tier(e["risk"]["pc"]) == t for e in ev) for t in ("red", "yellow", "green")}
    return {"screen_seconds": STATE["stats"]["wall_s"], "objects": len(CAT["a"]), "count": len(ev),
            "tiers": tiers, "events": [_brief(e) for e in ev[:limit]]}


@app.get("/api/conjunctions/{cid}")
def conjunction(cid: int):
    ev = _event(cid)
    kinds = (CAT["kind"][ev["i"]], CAT["kind"][ev["j"]])
    with LOCK:
        if cid not in STATE["maneuvers"]:
            STATE["maneuvers"][cid] = (plan_maneuver(ev, kinds, cat=CAT, model=MODEL) if kinds[0] in ACTIVE
                                       else None)
    ts = np.linspace(ev["tca_s"] - 2900, ev["tca_s"] + 2900, 180)
    tracks = [propagate_track(o, ts) for o in (ev["i"], ev["j"])]
    return _brief(ev) | {"risk": ev["risk"], "maneuver": STATE["maneuvers"][cid], "tracks": tracks,
                         "r1": ev["r1"], "r2": ev["r2"], "v1": ev["v1"], "v2": ev["v2"]}


def propagate_track(o, ts):
    from orbital.astro import rv_pairs
    r, _ = rv_pairs(CAT, np.full(len(ts), o), ts)
    return np.round(r, 1).tolist()


@app.get("/api/conjunctions/{cid}/cdm", response_class=PlainTextResponse)
def cdm(cid: int):
    ev = _event(cid)
    return to_cdm(CAT, ev, ev["risk"], MODEL)


@app.get("/api/assets")
def assets(limit: int = 25):
    """Risk budget: each active satellite's events over the horizon and its aggregate Pc."""
    by: dict[int, list] = {}
    for e in _events():
        for o in (e["i"], e["j"]):
            if CAT["kind"][o] in ACTIVE:
                by.setdefault(o, []).append(e)
    rows = []
    for o, es in by.items():
        pcs = np.array([e["risk"]["pc"] for e in es])
        rows.append({"name": str(CAT["name"][o]), "kind": str(CAT["kind"][o]), "events": len(es),
                     "pc_total": float(1 - np.prod(1 - pcs)), "pc_worst": float(pcs.max()),
                     "worst_id": int(es[int(pcs.argmax())]["id"]),
                     "timeline": sorted((round(e["tca_s"]), e["risk"]["pc"]) for e in es)})
    rows.sort(key=lambda r: -r["pc_total"])
    return {"assets": rows[:limit], "count": len(rows)}


@app.get("/api/bench")
def bench():
    if not BENCH.exists():
        raise HTTPException(404, "run python -m orbital.bench")
    return json.loads(BENCH.read_text())


def _brief(e):
    r = e["risk"]
    return {"id": e["id"], "primary": str(CAT["name"][e["i"]]), "secondary": str(CAT["name"][e["j"]]),
            "kinds": [str(CAT["kind"][e["i"]]), str(CAT["kind"][e["j"]])], "tca_s": round(e["tca_s"], 2),
            "miss_m": round(e["miss_km"] * 1000, 1), "v_rel_kms": round(e["v_rel_kms"], 2), "pc": r["pc"],
            "tier": tier(r["pc"]), "pc_max": r["pc_max"], "dilution": r["dilution"],
            "long_encounter": r["long_encounter"]}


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
