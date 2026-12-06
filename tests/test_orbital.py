import numpy as np

from orbital.astro import MU, RE, coe2rv, j2_rates, kepler_E, rv2coe
from orbital.catalog import plant_conjunction, synthetic_catalog
from orbital.risk import assess, pc_2d, pc_monte_carlo
from orbital.screen import ScreenConfig, refine_tca, screen


def test_kepler_solver():
    M = np.linspace(0, 6.2, 50); e = np.full(50, 0.3)
    E = kepler_E(M, e)
    assert np.allclose(E - e * np.sin(E), np.mod(M, 2 * np.pi), atol=1e-10)


def test_vis_viva_and_roundtrip():
    a, e, i, O, w, M = 7000.0, 0.01, 0.9, 1.0, 0.5, 2.0
    r, v = coe2rv(*(np.array(x) for x in (a, e, i, O, w, M)))
    assert np.isclose(np.dot(v, v), MU * (2 / np.linalg.norm(r) - 1 / a), rtol=1e-9)
    el = rv2coe(r, v)
    assert np.allclose([el["a"], el["e"], el["i"], el["raan"], el["argp"], el["M"]], [a, e, i, O, w, M], atol=1e-7)


def test_sun_synchronous_drift():
    # SSO at ~700 km must precess eastward ~0.9856 deg/day
    rd, _, _ = j2_rates(RE + 700, 0.0, np.radians(98.19))
    assert abs(np.degrees(rd) * 86400 - 0.9856) < 0.02


def test_pc_quadrature_matches_monte_carlo():
    C = np.array([[0.04, 0.01], [0.01, 0.25]]); miss = np.array([0.05, 0.1]); R = 0.02
    assert abs(pc_2d(miss, C, R) - pc_monte_carlo(miss, C, R, n=2_000_000)) < 2e-4


def test_planted_conjunction_is_found():
    rng = np.random.default_rng(0)
    cat = synthetic_catalog(seed=1, n_sso=50, n_rb=20, n_debris=50, planes=6, per_plane=6, scenarios=0)
    cat = plant_conjunction(cat, rng, t_ca=1800.0, miss_km=0.2)
    j = len(cat["a"]) - 1
    events = screen(cat, ScreenConfig(horizon_s=3600, dt_s=10, threshold_km=2))
    hits = [e for e in events if j in (e["i"], e["j"])]
    assert hits and abs(hits[0]["tca_s"] - 1800) < 5 and hits[0]["miss_km"] < 0.3
    r = assess(hits[0], (cat["kind"][hits[0]["i"]], cat["kind"][hits[0]["j"]]))
    assert 0 <= r["pc"] <= 1
