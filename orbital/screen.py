"""All-vs-all conjunction screening.

1. Sample the whole catalog on a time grid (vectorised propagation).
2. At each step, find pairs within a padded radius with a KD-tree. The pad
   (threshold + v_rel_max * dt / 2) guarantees no close approach can slip
   between samples, so the sieve is *complete*.
3. For each pair, find local minima in its sampled range and refine the time of
   closest approach (TCA) with bounded Brent minimisation on the true trajectories.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.spatial import cKDTree

from .astro import propagate

V_REL_MAX = 15.8  # km/s, upper bound for LEO head-on encounters


@dataclass
class ScreenConfig:
    horizon_s: float = 6 * 3600
    dt_s: float = 10.0
    threshold_km: float = 5.0


def screen(cat: dict, cfg: ScreenConfig = ScreenConfig()) -> list[dict]:
    pad = cfg.threshold_km + V_REL_MAX * cfg.dt_s / 2
    times = np.arange(0, cfg.horizon_s + cfg.dt_s, cfg.dt_s)
    seen: dict[tuple[int, int], list[tuple[int, float]]] = defaultdict(list)
    for k, t in enumerate(times):
        r, _ = propagate(cat, t)
        tree = cKDTree(r)
        pairs = tree.query_pairs(pad, output_type="ndarray")
        if len(pairs):
            d = np.linalg.norm(r[pairs[:, 0]] - r[pairs[:, 1]], axis=1)
            for (i, j), dist in zip(pairs, d):
                seen[(int(i), int(j))].append((k, float(dist)))
    events = []
    for (i, j), samples in seen.items():
        for k in _local_minima(samples):
            ev = refine_tca(cat, i, j, max(0.0, times[k] - cfg.dt_s), min(cfg.horizon_s, times[k] + cfg.dt_s))
            if ev["miss_km"] <= cfg.threshold_km:
                events.append(ev)
    events = _dedupe(events)
    events.sort(key=lambda e: e["miss_km"])
    return events


def _local_minima(samples: list[tuple[int, float]]) -> list[int]:
    out = []
    for n, (k, d) in enumerate(samples):
        prev_ok = n == 0 or samples[n - 1][0] != k - 1 or samples[n - 1][1] >= d
        next_ok = n == len(samples) - 1 or samples[n + 1][0] != k + 1 or samples[n + 1][1] > d
        if prev_ok and next_ok:
            out.append(k)
    return out


def range_at(cat, i, j, t):
    r, v = propagate(cat, t, np.array([i, j]))
    return r, v


def refine_tca(cat: dict, i: int, j: int, t0: float, t1: float) -> dict:
    f = lambda t: float(np.linalg.norm(np.subtract(*range_at(cat, i, j, t)[0][[1, 0]])))
    res = minimize_scalar(f, bounds=(t0, t1), method="bounded", options={"xatol": 1e-3})
    r, v = range_at(cat, i, j, res.x)
    rel_v = v[1] - v[0]
    return {"i": i, "j": j, "tca_s": float(res.x), "miss_km": float(res.fun),
            "v_rel_kms": float(np.linalg.norm(rel_v)), "r1": r[0].tolist(), "v1": v[0].tolist(),
            "r2": r[1].tolist(), "v2": v[1].tolist()}


def _dedupe(events: list[dict]) -> list[dict]:
    keep: dict[tuple, dict] = {}
    for e in events:
        key = (e["i"], e["j"], round(e["tca_s"] / 30))
        if key not in keep or e["miss_km"] < keep[key]["miss_km"]:
            keep[key] = e
    return list(keep.values())
