"""Catalog sources.

* `synthetic_catalog()`: a realistic LEO population with no network needed:
  a Walker-like broadband constellation shell, sun-synchronous payloads, rocket
  bodies, and a debris cloud from a simulated fragmentation (isotropic Δv kicks
  from a parent orbit, NASA-SBM-flavoured log-normal Δv magnitudes). A few
  planted "scenario" debris objects guarantee close approaches for demos.
* `from_tles()`: real CelesTrak / Space-Track TLEs via SGP4 mean elements.
"""
from __future__ import annotations

import numpy as np

from .astro import MU, RE, TWO_PI, coe2rv, j2_rates, rv2coe

KINDS = ["payload", "constellation", "rocket_body", "debris"]
RADIUS_M = {"payload": 2.0, "constellation": 1.5, "rocket_body": 3.0, "debris": 0.3}
# 1-sigma position uncertainty at epoch in RTN (km) and in-track growth per hour (km/h)
SIGMA_RTN = {"payload": (0.03, 0.15, 0.03), "constellation": (0.02, 0.08, 0.02),
             "rocket_body": (0.08, 0.5, 0.08), "debris": (0.15, 1.2, 0.15)}
SIGMA_GROWTH = {"payload": 0.05, "constellation": 0.03, "rocket_body": 0.2, "debris": 0.5}


def _empty():
    return {k: [] for k in ("a", "e", "i", "raan", "argp", "M0", "kind", "name")}


def _add(c, a, e, i, raan, argp, M0, kind, name):
    for k, v in zip(("a", "e", "i", "raan", "argp", "M0", "kind", "name"), (a, e, i, raan, argp, M0, kind, name)):
        c[k].append(v)


def synthetic_catalog(seed: int = 42, n_sso: int = 600, n_rb: int = 250, n_debris: int = 1500,
                      planes: int = 72, per_plane: int = 22, scenarios: int = 4) -> dict:
    rng = np.random.default_rng(seed)
    c = _empty()
    # 1. constellation shell: 550 km, 53 deg, random in-plane phasing offsets per plane
    for p in range(planes):
        off = rng.uniform(0, TWO_PI)
        for s in range(per_plane):
            _add(c, RE + 550 + rng.normal(0, 0.3), 1e-4, np.radians(53), TWO_PI * p / planes, 0.0,
                 off + TWO_PI * s / per_plane, "constellation", f"SHELL-{p:02d}-{s:02d}")
    # 2. sun-synchronous payloads
    for k in range(n_sso):
        h = rng.uniform(480, 820)
        _add(c, RE + h, rng.uniform(1e-4, 2e-3), np.radians(rng.uniform(97.2, 98.8)), rng.uniform(0, TWO_PI),
             rng.uniform(0, TWO_PI), rng.uniform(0, TWO_PI), "payload", f"SSO-{k:04d}")
    # 3. rocket bodies on elliptical orbits
    for k in range(n_rb):
        hp, ha = sorted(rng.uniform(350, 1500, 2))
        a = RE + (hp + ha) / 2
        _add(c, a, (ha - hp) / (2 * a), np.radians(rng.choice([28.5, 51.6, 65, 74, 82, 98.5]) + rng.normal(0, 0.5)),
             rng.uniform(0, TWO_PI), rng.uniform(0, TWO_PI), rng.uniform(0, TWO_PI), "rocket_body", f"R/B-{k:04d}")
    # 4. fragmentation debris cloud from a parent at 850 km, 98.6 deg
    r0, v0 = coe2rv(np.array(RE + 850), np.array(1e-3), np.array(np.radians(98.6)), np.array(1.2), np.array(0.4), np.array(2.0))
    for k in range(n_debris):
        dv = np.exp(rng.normal(np.log(0.08), 0.6))            # km/s, log-normal magnitude
        d = rng.normal(size=3); d /= np.linalg.norm(d)
        el = rv2coe(r0, v0 + dv * d)
        if el["a"] * (1 - el["e"]) < RE + 200:                 # re-entered: skip
            continue
        _add(c, el["a"], el["e"], el["i"], el["raan"], el["argp"], el["M"], "debris", f"DEB-{k:04d}")
    cat = {k: np.array(v) for k, v in c.items()}
    for _ in range(scenarios):
        cat = plant_conjunction(cat, rng)
    return cat


def plant_conjunction(cat: dict, rng, t_ca: float | None = None, miss_km: float | None = None) -> dict:
    """Create a debris object that passes a random constellation satellite at t_ca with a
    given miss distance, by building its state at TCA and back-propagating the elements."""
    sats = np.where(cat["kind"] == "constellation")[0]
    tgt = int(rng.choice(sats))
    t_ca = float(t_ca if t_ca is not None else rng.uniform(1800, 5 * 3600))
    miss_km = float(miss_km if miss_km is not None else rng.uniform(0.05, 0.8))
    from .astro import propagate, rtn_basis
    r, v = propagate(cat, t_ca, np.array([tgt]))
    r, v = r[0], v[0]
    B = rtn_basis(r, v)
    # crossing geometry: debris velocity rotated about the radial axis by a random angle
    ang = rng.uniform(np.radians(40), np.radians(160))
    vt = np.linalg.norm(v)
    v_deb = vt * (np.cos(ang) * B[1] + np.sin(ang) * B[2]) + rng.normal(0, 0.01) * B[0]
    rel_dir = np.cross(v_deb - v, B[0]); rel_dir /= np.linalg.norm(rel_dir)
    r_deb = r + miss_km * (0.6 * B[0] + 0.8 * rel_dir) / np.linalg.norm(0.6 * B[0] + 0.8 * rel_dir)
    el = rv2coe(r_deb, v_deb)
    rd, wd, md = j2_rates(el["a"], el["e"], el["i"])
    new = {"a": el["a"], "e": el["e"], "i": el["i"], "raan": el["raan"] - rd * t_ca,
           "argp": el["argp"] - wd * t_ca, "M0": el["M"] - md * t_ca, "kind": "debris",
           "name": f"DEB-SCN-{len(cat['a'])}"}
    return {k: np.append(cat[k], new[k]) for k in cat}


def from_tles(lines: list[str]) -> dict:
    """Mean elements from TLE triples (name, line1, line2). Requires `sgp4`."""
    from sgp4.api import Satrec
    c = _empty()
    for k in range(0, len(lines) - 2, 3):
        s = Satrec.twoline2rv(lines[k + 1], lines[k + 2])
        n = s.no_kozai / 60.0                                   # rad/s
        a = (MU / n**2) ** (1 / 3)
        name = lines[k].strip()
        kind = "debris" if "DEB" in name else "rocket_body" if "R/B" in name else "payload"
        _add(c, a, s.ecco, s.inclo, s.nodeo, s.argpo, s.mo, kind, name)
    return {k: np.array(v) for k, v in c.items()}
