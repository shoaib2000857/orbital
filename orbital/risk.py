"""Collision probability and avoidance-manoeuvre planning.

Pc uses the standard short-encounter (Foster / Alfano) model: at TCA the
relative motion is assumed rectilinear, the combined position covariance is
projected onto the encounter (B-) plane perpendicular to the relative velocity,
and the 2-D Gaussian is integrated over the combined hard-body disc. The
integral is done with Gauss-Legendre quadrature in polar coordinates and
cross-checked by Monte Carlo.

Manoeuvre planning uses Clohessy-Wiltshire linearised relative motion: an
along-track Δv applied τ seconds before TCA displaces the satellite at TCA by
    radial  δx = 2Δv/n (1 - cos nτ)
    along   δy = Δv/n (4 sin nτ - 3nτ)
and we search for the smallest |Δv| that drives Pc below the threshold.
"""
from __future__ import annotations

import numpy as np

from .astro import MU, rtn_basis
from .catalog import RADIUS_M, SIGMA_GROWTH, SIGMA_RTN

_GL_X, _GL_W = np.polynomial.legendre.leggauss(48)


def covariance_eci(kind: str, r: np.ndarray, v: np.ndarray, t_s: float) -> np.ndarray:
    sr, st, sn = SIGMA_RTN[kind]
    st = st + SIGMA_GROWTH[kind] * t_s / 3600
    C_rtn = np.diag([sr**2, st**2, sn**2])
    B = rtn_basis(r, v)                    # rows = R, T, N in ECI
    return B.T @ C_rtn @ B


def encounter_frame(r1, v1, r2, v2):
    dr, dv = np.subtract(r2, r1), np.subtract(v2, v1)
    y = dv / np.linalg.norm(dv)
    z = np.cross(dr, dv); z /= np.linalg.norm(z)
    x = np.cross(y, z)
    return np.stack([x, z]), dr          # 2x3 projector onto the B-plane, relative position


def pc_2d(miss: np.ndarray, C: np.ndarray, R: float) -> float:
    """∫∫_{|u|<R} N(u; miss, C) du via polar Gauss-Legendre quadrature."""
    Ci = np.linalg.inv(C)
    norm = 1 / (2 * np.pi * np.sqrt(np.linalg.det(C)))
    rho = 0.5 * R * (_GL_X + 1)                          # [0, R]
    th = np.pi * (_GL_X + 1)                             # [0, 2π]
    P, T = np.meshgrid(rho, th, indexing="ij")
    U = np.stack([P * np.cos(T), P * np.sin(T)], -1) - miss
    q = np.einsum("...i,ij,...j->...", U, Ci, U)
    f = norm * np.exp(-0.5 * q) * P
    return float((0.5 * R) * np.pi * np.einsum("i,j,ij->", _GL_W, _GL_W, f))


def pc_monte_carlo(miss, C, R, n=400_000, seed=0) -> float:
    s = np.random.default_rng(seed).multivariate_normal(miss, C, size=n)
    return float(np.mean(np.einsum("ij,ij->i", s, s) < R * R))


def assess(event: dict, kinds: tuple[str, str]) -> dict:
    r1, v1, r2, v2 = (np.array(event[k]) for k in ("r1", "v1", "r2", "v2"))
    Pm, dr = encounter_frame(r1, v1, r2, v2)
    t = event["tca_s"]
    C = Pm @ (covariance_eci(kinds[0], r1, v1, t) + covariance_eci(kinds[1], r2, v2, t)) @ Pm.T
    miss = Pm @ dr
    R = (RADIUS_M[kinds[0]] + RADIUS_M[kinds[1]]) / 1000
    pc = pc_2d(miss, C, R)
    w, V = np.linalg.eigh(C)
    return {"pc": pc, "miss_bplane_km": miss.tolist(), "cov_bplane_km2": C.tolist(), "hbr_km": R,
            "ellipse": {"sigma_km": np.sqrt(w).tolist(), "angle_rad": float(np.arctan2(V[1, 1], V[0, 1]))}}


def plan_maneuver(event: dict, kinds: tuple[str, str], lead_s: float = 2700, pc_max: float = 1e-4,
                  dv_max_ms: float = 1.0, steps: int = 201) -> dict:
    """Sweep along-track Δv on object 1 (the manoeuvrable one) and return the Pc curve and the
    minimum-|Δv| burn that satisfies the threshold."""
    r1, v1, r2, v2 = (np.array(event[k]) for k in ("r1", "v1", "r2", "v2"))
    Pm, dr = encounter_frame(r1, v1, r2, v2)
    t = event["tca_s"]
    C = Pm @ (covariance_eci(kinds[0], r1, v1, t) + covariance_eci(kinds[1], r2, v2, t)) @ Pm.T
    R = (RADIUS_M[kinds[0]] + RADIUS_M[kinds[1]]) / 1000
    a = 1 / (2 / np.linalg.norm(r1) - np.dot(v1, v1) / MU)
    n = np.sqrt(MU / a**3)
    tau = min(lead_s, t) if t > 0 else lead_s
    B = rtn_basis(r1, v1)
    curve = []
    for dv_ms in np.linspace(-dv_max_ms, dv_max_ms, steps):
        dv = dv_ms / 1000
        dx = 2 * dv / n * (1 - np.cos(n * tau))
        dy = dv / n * (4 * np.sin(n * tau) - 3 * n * tau)
        shift = dx * B[0] + dy * B[1]                     # satellite moves; relative position moves opposite
        curve.append((float(dv_ms), pc_2d(Pm @ (dr - shift), C, R)))
    ok = [c for c in curve if c[1] <= pc_max]
    best = min(ok, key=lambda c: abs(c[0])) if ok else None
    return {"lead_s": tau, "pc_max": pc_max, "curve": curve,
            "burn": {"dv_ms": best[0], "pc_after": best[1]} if best else None}
