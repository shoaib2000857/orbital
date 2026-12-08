"""Conjunction screening: every pair, every close approach, each found exactly once.

The catalog is sampled on a time grid in blocks (one vectorised propagation per block).
For each interval [t_k, t_k+1]:

1. **Sieve.** A KD-tree finds pairs within a pad of P = D + v_max·Δt/2 at each sample.
   A pair whose distance dips below D inside the interval is within P of the *nearer*
   endpoint, so the union of the pairs found at t_k and t_k+1 is a complete candidate set.
2. **Bracket.** The range-rate product g(t) = ρ·ρ̇ is negative while two objects close and
   positive once they separate. A close approach lies inside the interval exactly when
   g(t_k) < 0 ≤ g(t_k+1). The half-open test assigns every minimum to one interval, so
   no event is reported twice and no de-duplication pass is needed.
3. **Interpolate.** Between samples each relative trajectory is a cubic Hermite spline
   through ρ and ρ̇ at both ends (error ~ Δt⁴, millimetres at Δt = 10 s). g is bisected
   on the spline, vectorised over every bracketed pair at once.
4. **Polish.** Survivors below D get Newton steps on g with the true propagator
   (ġ = |ρ̇|² + ρ·ρ̈, two-body ρ̈), again vectorised.

Two modes: all-vs-all (environment view) or assets-vs-all, where at least one object of
every pair is an active satellite (the operator view: only those can manoeuvre).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import cKDTree

from .astro import MU, rv_grid, rv_pairs

V_REL_MAX = 15.8          # km/s, upper bound for LEO head-on encounters
ACTIVE = ("payload", "constellation")


@dataclass
class ScreenConfig:
    horizon_s: float = 6 * 3600
    dt_s: float = 10.0
    threshold_km: float = 5.0
    assets_only: bool = False
    block: int = 64                     # time samples propagated per call


@dataclass
class ScreenStats:
    objects: int = 0
    steps: int = 0
    pad_km: float = 0.0
    candidates: int = 0                 # pair-interval checks after the sieve
    bracketed: int = 0                  # intervals that contain a close approach
    events: int = 0
    seconds: dict = field(default_factory=dict)

    @property
    def all_pairs(self) -> int:
        return self.objects * (self.objects - 1) // 2

    def as_dict(self) -> dict:
        return {"objects": self.objects, "steps": self.steps, "pad_km": round(self.pad_km, 2),
                "pair_intervals_naive": self.all_pairs * max(self.steps - 1, 0),
                "candidates": self.candidates, "bracketed": self.bracketed, "events": self.events,
                "seconds": {k: round(v, 3) for k, v in self.seconds.items()}}


def screen(cat: dict, cfg: ScreenConfig = ScreenConfig(), stats: ScreenStats | None = None,
           progress=None) -> list[dict]:
    st = stats if stats is not None else ScreenStats()
    clock = _Clock(st.seconds)
    n = len(cat["a"])
    D, dt = cfg.threshold_km, cfg.dt_s
    pad = D + V_REL_MAX * dt / 2
    times = np.arange(0.0, cfg.horizon_s + dt / 2, dt)
    st.objects, st.steps, st.pad_km = n, len(times), pad
    active = np.isin(cat["kind"], ACTIVE)

    found: list[np.ndarray] = []        # rows: i, j, t_lo (interval start) ; refined later
    prev = None                         # (keys, r, v) at the previous sample
    for b0 in range(0, len(times), cfg.block):
        tb = times[b0:b0 + cfg.block]
        if progress:
            progress(b0 / len(times))
        with clock("propagate"):
            R, V = rv_grid(cat, tb)     # (T, N, 3)
        for k in range(len(tb)):
            r, v = R[k], V[k]
            with clock("sieve"):
                p = cKDTree(r).query_pairs(pad, output_type="ndarray")
                if cfg.assets_only and len(p):
                    p = p[active[p[:, 0]] | active[p[:, 1]]]
                keys = p[:, 0].astype(np.int64) * n + p[:, 1] if len(p) else np.empty(0, np.int64)
            if prev is not None:
                pk, pr, pv, pt = prev
                with clock("bracket"):
                    cand = np.union1d(pk, keys)
                    st.candidates += len(cand)
                    i, j = cand // n, cand % n
                    hit = _bracket(pr, pv, r, v, i, j, dt, D)
                    st.bracketed += int(hit[0].size)
                    if hit[0].size:
                        found.append(np.column_stack([i[hit[0]], j[hit[0]], pt + hit[1] * dt, hit[2]]))
            prev = (keys, r, v, tb[k])

    with clock("refine"):
        rows = np.concatenate(found) if found else np.empty((0, 4))
        events = _refine(cat, rows, D, dt, cfg.horizon_s)
    st.events = len(events)
    events.sort(key=lambda e: e["miss_km"])
    return events


def _bracket(r0, v0, r1, v1, i, j, dt, D, iters: int = 40):
    """Return (index into candidates, fractional time s in [0,1], spline min distance) for every
    candidate pair whose close approach falls inside this interval and comes within reach of D."""
    p0, q0 = r0[j] - r0[i], v0[j] - v0[i]
    p1, q1 = r1[j] - r1[i], v1[j] - v1[i]
    g0 = np.einsum("ij,ij->i", p0, q0)
    g1 = np.einsum("ij,ij->i", p1, q1)
    m = (g0 < 0) & (g1 >= 0)
    if not m.any():
        return np.empty(0, int), np.empty(0), np.empty(0)
    idx = np.flatnonzero(m)
    P0, Q0, P1, Q1 = p0[idx], q0[idx] * dt, p1[idx], q1[idx] * dt
    lo, hi = np.zeros(len(idx)), np.ones(len(idx))
    for _ in range(iters):
        s = 0.5 * (lo + hi)
        pos, vel = _hermite(P0, Q0, P1, Q1, s)
        neg = np.einsum("ij,ij->i", pos, vel) < 0
        lo = np.where(neg, s, lo)
        hi = np.where(neg, hi, s)
    s = 0.5 * (lo + hi)
    d = np.linalg.norm(_hermite(P0, Q0, P1, Q1, s)[0], axis=1)
    keep = d <= D * 1.02 + 0.05        # small slack: the polish step decides
    return idx[keep], s[keep], d[keep]


def _hermite(P0, Q0, P1, Q1, s):
    s = s[:, None]
    s2, s3 = s * s, s * s * s
    pos = (2 * s3 - 3 * s2 + 1) * P0 + (s3 - 2 * s2 + s) * Q0 + (-2 * s3 + 3 * s2) * P1 + (s3 - s2) * Q1
    vel = (6 * s2 - 6 * s) * P0 + (3 * s2 - 4 * s + 1) * Q0 + (-6 * s2 + 6 * s) * P1 + (3 * s2 - 2 * s) * Q1
    return pos, vel                     # vel is d/ds; its sign is all the bisection needs


def refine_pair(cat: dict, i: int, j: int, t_guess: float, window: float = 600.0) -> dict:
    """Closest approach of one pair near t_guess (no distance cut-off)."""
    return _refine(cat, np.array([[i, j, t_guess, 0.0]]), np.inf, window, np.inf, newton=10)[0]


def _refine(cat, rows, D, dt, horizon, newton: int = 4) -> list[dict]:
    if not len(rows):
        return []
    i, j = rows[:, 0].astype(int), rows[:, 1].astype(int)
    t = rows[:, 2].copy()
    lo, hi = np.maximum(t - dt, 0), np.minimum(t + dt, horizon)
    for _ in range(newton):
        ri, vi = rv_pairs(cat, i, t)
        rj, vj = rv_pairs(cat, j, t)
        p, q = rj - ri, vj - vi
        acc = _accel(rj) - _accel(ri)
        g = np.einsum("ij,ij->i", p, q)
        gd = np.einsum("ij,ij->i", q, q) + np.einsum("ij,ij->i", p, acc)
        t = np.clip(t - g / np.where(np.abs(gd) > 1e-12, gd, 1e-12), lo, hi)
    ri, vi = rv_pairs(cat, i, t)
    rj, vj = rv_pairs(cat, j, t)
    miss = np.linalg.norm(rj - ri, axis=1)
    out = []
    for k in np.flatnonzero(miss <= D):
        out.append({"i": int(i[k]), "j": int(j[k]), "tca_s": float(t[k]), "miss_km": float(miss[k]),
                    "v_rel_kms": float(np.linalg.norm(vj[k] - vi[k])),
                    "r1": ri[k].tolist(), "v1": vi[k].tolist(), "r2": rj[k].tolist(), "v2": vj[k].tolist()})
    return out


def _accel(r):
    return -MU * r / np.linalg.norm(r, axis=1, keepdims=True) ** 3


def screen_one(cat: dict, obj: int, cfg: ScreenConfig) -> list[dict]:
    """One object against the whole catalog (used to re-screen a post-manoeuvre orbit)."""
    n = len(cat["a"])
    times = np.arange(0.0, cfg.horizon_s + cfg.dt_s / 2, cfg.dt_s)
    pad = cfg.threshold_km + V_REL_MAX * cfg.dt_s / 2
    others = np.delete(np.arange(n), obj)
    found = []
    prev = None
    for b0 in range(0, len(times), cfg.block):
        tb = times[b0:b0 + cfg.block]
        R, V = rv_grid(cat, tb)
        for k in range(len(tb)):
            r, v = R[k], V[k]
            d = np.linalg.norm(r[others] - r[obj], axis=1)
            near = others[d <= pad]
            if prev is not None:
                cand = np.union1d(prev[0], near)
                i = np.full(len(cand), obj)
                hit = _bracket(prev[1], prev[2], r, v, i, cand, cfg.dt_s, cfg.threshold_km)
                if hit[0].size:
                    found.append(np.column_stack([i[hit[0]], cand[hit[0]], prev[3] + hit[1] * cfg.dt_s, hit[2]]))
            prev = (near, r, v, tb[k])
    rows = np.concatenate(found) if found else np.empty((0, 4))
    ev = _refine(cat, rows, cfg.threshold_km, cfg.dt_s, cfg.horizon_s)
    ev.sort(key=lambda e: e["miss_km"])
    return ev


def brute_force_min(cat: dict, i: int, j: int, horizon_s: float, dt_s: float = 0.5) -> list[tuple[float, float]]:
    """Reference: every local minimum of one pair's distance on a dense grid (for completeness tests)."""
    ts = np.arange(0.0, horizon_s, dt_s)
    ri, _ = rv_pairs(cat, np.full(len(ts), i), ts)
    rj, _ = rv_pairs(cat, np.full(len(ts), j), ts)
    d = np.linalg.norm(rj - ri, axis=1)
    k = np.flatnonzero((d[1:-1] < d[:-2]) & (d[1:-1] <= d[2:])) + 1
    from scipy.optimize import minimize_scalar
    f = lambda t: float(np.linalg.norm(rv_pairs(cat, [j], [t])[0][0] - rv_pairs(cat, [i], [t])[0][0]))
    out = []
    for x in k:                           # Brent on the true trajectories around each sampled minimum
        res = minimize_scalar(f, bounds=(ts[x] - dt_s, ts[x] + dt_s), method="bounded", options={"xatol": 1e-5})
        out.append((float(res.x), float(res.fun)))
    return out


class _Clock:
    def __init__(self, acc: dict):
        self.acc = acc

    def __call__(self, name):
        return _Span(self.acc, name)


class _Span:
    def __init__(self, acc, name):
        self.acc, self.name = acc, name

    def __enter__(self):
        self.t = time.perf_counter()

    def __exit__(self, *a):
        self.acc[self.name] = self.acc.get(self.name, 0.0) + time.perf_counter() - self.t
