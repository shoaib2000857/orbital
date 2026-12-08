"""Orbital mechanics core: vectorised J2-secular propagation, Kepler solver,
element <-> state conversion, RTN frames. Units: km, s, rad."""
from __future__ import annotations

import numpy as np

MU = 398600.4418          # km^3/s^2
RE = 6378.137             # km
J2 = 1.08262668e-3
TWO_PI = 2 * np.pi


def kepler_E(M: np.ndarray, e: np.ndarray, iters: int = 12) -> np.ndarray:
    """Solve E - e sin E = M (vectorised Newton, starter from Danby)."""
    M = np.mod(M, TWO_PI)
    E = M + 0.85 * e * np.sign(np.sin(M))
    for _ in range(iters):
        f = E - e * np.sin(E) - M
        E = E - f / (1 - e * np.cos(E))
    return E


def j2_rates(a, e, i):
    """Secular drift of RAAN, argument of perigee and mean anomaly under J2."""
    n = np.sqrt(MU / a**3)
    p = a * (1 - e**2)
    k = 1.5 * n * J2 * (RE / p) ** 2
    ci = np.cos(i)
    raan_dot = -k * ci
    argp_dot = 0.5 * k * (5 * ci**2 - 1)
    m_dot = n + 0.5 * k * np.sqrt(1 - e**2) * (3 * ci**2 - 1)
    return raan_dot, argp_dot, m_dot


def elements_at(el: dict, t: float) -> tuple:
    rd, wd, md = j2_rates(el["a"], el["e"], el["i"])
    return el["a"], el["e"], el["i"], el["raan"] + rd * t, el["argp"] + wd * t, el["M0"] + md * t


def coe2rv(a, e, i, raan, argp, M):
    """Classical elements (arrays) -> ECI position, velocity (N,3)."""
    E = kepler_E(M, e)
    cE, sE = np.cos(E), np.sin(E)
    r = a * (1 - e * cE)
    sq = np.sqrt(1 - e**2)
    xp, yp = a * (cE - e), a * sq * sE
    f = np.sqrt(MU * a) / r
    vxp, vyp = -f * sE, f * sq * cE
    cO, sO, cw, sw, ci, si = np.cos(raan), np.sin(raan), np.cos(argp), np.sin(argp), np.cos(i), np.sin(i)
    # rotation matrix columns P (perifocal x) and Q (perifocal y) in ECI
    P = np.stack([cO * cw - sO * sw * ci, sO * cw + cO * sw * ci, sw * si], -1)
    Q = np.stack([-cO * sw - sO * cw * ci, -sO * sw + cO * cw * ci, cw * si], -1)
    rv = xp[..., None] * P + yp[..., None] * Q
    vv = vxp[..., None] * P + vyp[..., None] * Q
    return rv, vv


def rv2coe(r: np.ndarray, v: np.ndarray) -> dict:
    """Single state vector -> classical elements (non-equatorial, elliptic orbits)."""
    h = np.cross(r, v)
    nvec = np.cross([0, 0, 1.0], h)
    rn, vn = np.linalg.norm(r), np.linalg.norm(v)
    evec = ((vn**2 - MU / rn) * r - np.dot(r, v) * v) / MU
    e = np.linalg.norm(evec)
    a = 1 / (2 / rn - vn**2 / MU)
    i = np.arccos(h[2] / np.linalg.norm(h))
    raan = np.arctan2(nvec[1], nvec[0])
    argp = np.arccos(np.clip(np.dot(nvec, evec) / (np.linalg.norm(nvec) * e), -1, 1))
    if evec[2] < 0:
        argp = TWO_PI - argp
    nu = np.arccos(np.clip(np.dot(evec, r) / (e * rn), -1, 1))
    if np.dot(r, v) < 0:
        nu = TWO_PI - nu
    E = 2 * np.arctan2(np.sqrt(1 - e) * np.sin(nu / 2), np.sqrt(1 + e) * np.cos(nu / 2))
    M = E - e * np.sin(E)
    return {"a": a, "e": e, "i": i, "raan": raan, "argp": argp, "M": M}


def propagate(cat: dict, t: float, idx=None):
    """Positions/velocities of catalog objects (all, or `idx`) at time t seconds after epoch."""
    idx = np.arange(len(cat["a"])) if idx is None else np.asarray(idx)
    return rv_pairs(cat, idx, np.full(idx.shape, float(t)))


def rv_grid(cat: dict, times: np.ndarray):
    """States of every object at every time: arrays of shape (T, N, 3). One vectorised call."""
    times = np.asarray(times, float)
    if "satrec" in cat:
        jd, fr = cat["epoch_jd"]
        sa = cat.get("_satrec_array")
        if sa is None:
            from sgp4.api import SatrecArray
            sa = cat["_satrec_array"] = SatrecArray(list(cat["satrec"]))
        err, r, v = sa.sgp4(np.full(len(times), jd), fr + times / 86400.0)
        return _park(np.swapaxes(r, 0, 1), np.swapaxes(v, 0, 1), np.swapaxes(err, 0, 1) != 0)
    t = times[:, None]
    rd, wd, md = j2_rates(cat["a"], cat["e"], cat["i"])
    shape = (len(times), len(cat["a"]))
    b = lambda x: np.broadcast_to(x, shape)
    return coe2rv(b(cat["a"]), b(cat["e"]), b(cat["i"]), cat["raan"] + rd * t, cat["argp"] + wd * t, cat["M0"] + md * t)


def rv_pairs(cat: dict, idx: np.ndarray, t: np.ndarray):
    """State of object idx[k] at time t[k], for every k. Shapes (K, 3)."""
    idx, t = np.asarray(idx, int), np.asarray(t, float)
    if "satrec" in cat:
        jd, fr = cat["epoch_jd"]
        r, v = np.empty((len(idx), 3)), np.empty((len(idx), 3))
        bad = np.zeros(len(idx), bool)
        for o in np.unique(idx):
            m = idx == o
            e, rr, vv = cat["satrec"][o].sgp4_array(np.full(m.sum(), jd), fr + t[m] / 86400.0)
            r[m], v[m], bad[m] = rr, vv, e != 0
        return _park(r, v, bad)
    a, e, i = cat["a"][idx], cat["e"][idx], cat["i"][idx]
    rd, wd, md = j2_rates(a, e, i)
    return coe2rv(a, e, i, cat["raan"][idx] + rd * t, cat["argp"][idx] + wd * t, cat["M0"][idx] + md * t)


def _park(r, v, bad):
    """Objects SGP4 cannot propagate (decayed, diverged) are moved far apart so no screen sees them."""
    if bad.any():
        r, v = r.copy(), v.copy()
        k = np.nonzero(bad)
        r[k] = np.stack([1e7 * (1 + k[-1]), np.zeros(len(k[-1])), np.zeros(len(k[-1]))], -1)
        v[k] = 0.0
    return r, v


def rtn_basis(r: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Rows: radial, transverse (along-track), normal unit vectors."""
    R = r / np.linalg.norm(r)
    N = np.cross(r, v); N /= np.linalg.norm(N)
    T = np.cross(N, R)
    return np.stack([R, T, N])
