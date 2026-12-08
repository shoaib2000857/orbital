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
# Hard-body radius per object (m). Conservative, as conjunction assessment uses: a sphere that
# encloses solar arrays, not the bus alone.
RADIUS_M = {"payload": 5.0, "constellation": 4.0, "rocket_body": 6.0, "debris": 1.0}

# 1-sigma position uncertainty at epoch in RTN (km) and in-track growth per hour (km/h).
# SP: special-perturbations orbit determination quality, what a conjunction assessment service
#     screens with (owner GPS ephemeris for the constellation).
# TLE: general-perturbations element sets; kilometre-level in-track, used for SGP4 catalogs.
COVARIANCE = {
    "SP": {"payload": ((0.010, 0.050, 0.010), 0.020), "constellation": ((0.005, 0.020, 0.005), 0.010),
           "rocket_body": ((0.030, 0.150, 0.030), 0.050), "debris": ((0.050, 0.300, 0.050), 0.100)},
    "TLE": {"payload": ((0.10, 0.60, 0.10), 0.20), "constellation": ((0.08, 0.40, 0.08), 0.15),
            "rocket_body": ((0.20, 1.20, 0.20), 0.40), "debris": ((0.30, 2.00, 0.30), 0.80)},
}
SIGMA_RTN = {k: v[0] for k, v in COVARIANCE["SP"].items()}
SIGMA_GROWTH = {k: v[1] for k, v in COVARIANCE["SP"].items()}


def _empty():
    return {k: [] for k in ("a", "e", "i", "raan", "argp", "M0", "kind", "name")}


def _add(c, a, e, i, raan, argp, M0, kind, name):
    for k, v in zip(("a", "e", "i", "raan", "argp", "M0", "kind", "name"), (a, e, i, raan, argp, M0, kind, name)):
        c[k].append(v)


def synthetic_catalog(seed: int = 42, n_sso: int = 600, n_rb: int = 250, n_debris: int = 1500,
                      planes: int = 72, per_plane: int = 22, scenarios: int = 6,
                      breakup_age_days: float = 400.0) -> dict:
    rng = np.random.default_rng(seed)
    c = _empty()
    # 1. constellation shell: Walker-delta 53 deg: T/P/F at 550 km. The phasing factor F sets how far
    #    satellites in neighbouring planes are offset; F is chosen to maximise the minimum separation
    #    (71.5 km for 1584/72/65), so the shell does not conjunct with itself, as real operators ensure.
    T = planes * per_plane
    F = walker_phasing(planes, per_plane)
    for p in range(planes):
        for s in range(per_plane):
            _add(c, RE + 550 + rng.normal(0, 0.02), 1e-4, np.radians(53), TWO_PI * p / planes, 0.0,
                 TWO_PI * s / per_plane + TWO_PI * F * p / T, "constellation", f"SHELL-{p:02d}-{s:02d}")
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
    # 4. fragmentation debris cloud from a parent at 850 km, 98.6 deg. The breakup happened
    #    `breakup_age_days` ago: each fragment's own J2 drift since then spreads the cloud from a
    #    point into a ring and then a shell, as Fengyun-1C and Cosmos 2251 did.
    r0, v0 = coe2rv(np.array(RE + 850), np.array(1e-3), np.array(np.radians(98.6)), np.array(1.2), np.array(0.4), np.array(2.0))
    age = breakup_age_days * 86400.0
    for k in range(n_debris):
        dv = np.exp(rng.normal(np.log(0.08), 0.6))            # km/s, log-normal magnitude
        d = rng.normal(size=3); d /= np.linalg.norm(d)
        el = rv2coe(r0, v0 + dv * d)
        if el["a"] * (1 - el["e"]) < RE + 200:                 # re-entered: skip
            continue
        rd, wd, md = j2_rates(el["a"], el["e"], el["i"])
        _add(c, el["a"], el["e"], el["i"], el["raan"] + rd * age, el["argp"] + wd * age, el["M"] + md * age,
             "debris", f"DEB-{k:04d}")
    cat = {k: np.array(v) for k, v in c.items()}
    for _ in range(scenarios):
        cat = plant_conjunction(cat, rng)
    return cat


def walker_phasing(planes: int, per_plane: int, alt_km: float = 550.0, inc_deg: float = 53.0) -> int:
    """The Walker phasing factor F in [0, planes) that maximises the shell's minimum self-separation
    over one orbit (brute force over F with a KD-tree; ~1 s for 72 planes)."""
    if (planes, per_plane) == (72, 22) and (alt_km, inc_deg) == (550.0, 53.0):
        return 65                                              # precomputed: min separation 71.5 km
    from scipy.spatial import cKDTree
    T = planes * per_plane
    p, s = np.repeat(np.arange(planes), per_plane), np.tile(np.arange(per_plane), planes)
    a, e, i = np.full(T, RE + alt_km), np.full(T, 1e-4), np.full(T, np.radians(inc_deg))
    rd, wd, md = j2_rates(a, e, i)
    period = TWO_PI / md[0]
    best = (-1.0, 0)
    for F in range(planes):
        M = TWO_PI * s / per_plane + TWO_PI * F * p / T
        sep = min(cKDTree(r).query(r, k=2)[0][:, 1].min()
                  for r in (coe2rv(a, e, i, TWO_PI * p / planes + rd * t, wd * t, M + md * t)[0]
                            for t in np.linspace(0, period, 120)))
        best = max(best, (sep, F))
    return best[1]


def plant_conjunction(cat: dict, rng, t_ca: float | None = None, miss_km: float | None = None) -> dict:
    """Create a debris object that passes a random constellation satellite at t_ca with a
    given miss distance, by building its state at TCA and back-propagating the elements."""
    sats = np.where(cat["kind"] == "constellation")[0]
    tgt = int(rng.choice(sats))
    t_ca = float(t_ca if t_ca is not None else rng.uniform(1800, 5 * 3600))
    miss_km = float(miss_km if miss_km is not None else np.exp(rng.uniform(np.log(0.005), np.log(0.3))))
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
    """A catalog from TLEs (name line + two element lines per object), propagated with SGP4.

    Times are seconds after the newest TLE epoch in the set. Mean elements are kept as well,
    for perigee/apogee and for the console; positions always come from SGP4 (TEME frame)."""
    from sgp4.api import Satrec
    c = _empty()
    sats = []
    lines = [l.rstrip() for l in lines if l.strip()]
    for k in range(0, len(lines) - 2, 3):
        if not (lines[k + 1].startswith("1 ") and lines[k + 2].startswith("2 ")):
            continue
        s = Satrec.twoline2rv(lines[k + 1], lines[k + 2])
        n = s.no_kozai / 60.0                                   # rad/s
        a = (MU / n**2) ** (1 / 3)
        name = lines[k].strip()
        _add(c, a, s.ecco, s.inclo, s.nodeo, s.argpo, s.mo, _kind_of(name), name)
        sats.append(s)
    cat = {k: np.array(v) for k, v in c.items()}
    epochs = np.array([s.jdsatepoch + s.jdsatepochF for s in sats])
    ref = float(epochs.max())
    cat["satrec"] = sats
    cat["epoch_jd"] = (float(np.floor(ref - 0.5) + 0.5), float(ref - (np.floor(ref - 0.5) + 0.5)))
    cat["tle_age_days"] = ref - epochs
    return cat


def load_tle_file(path) -> dict:
    from pathlib import Path
    return from_tles(Path(path).read_text().splitlines())


def _kind_of(name: str) -> str:
    u = name.upper()
    if " DEB" in u or u.endswith("DEB") or "DEBRIS" in u:
        return "debris"
    if "R/B" in u or "ROCKET" in u:
        return "rocket_body"
    if u.startswith(("STARLINK", "ONEWEB", "KUIPER", "QIANFAN", "GUOWANG")):
        return "constellation"
    return "payload"
