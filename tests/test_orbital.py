import numpy as np
import pytest

from orbital.astro import MU, RE, coe2rv, j2_rates, kepler_E, propagate, rv2coe, rv_grid, rv_pairs
from orbital.catalog import from_tles, plant_conjunction, synthetic_catalog
from orbital.cdm import to_cdm
from orbital.risk import assess, pc_2d, pc_circular_exact, pc_max, pc_monte_carlo, plan_maneuver, tier
from orbital.screen import ScreenConfig, ScreenStats, brute_force_min, refine_pair, screen, screen_one


def small_cat(seed=1, scenarios=0):
    return synthetic_catalog(seed=seed, n_sso=60, n_rb=20, n_debris=120, planes=8, per_plane=8, scenarios=scenarios)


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
    rd, _, _ = j2_rates(RE + 700, 0.0, np.radians(98.19))
    assert abs(np.degrees(rd) * 86400 - 0.9856) < 0.02


def test_grid_and_pair_propagation_agree():
    cat = small_cat()
    ts = np.array([0.0, 123.4, 4000.0])
    R, V = rv_grid(cat, ts)
    idx = np.array([0, 17, 200])
    r, v = rv_pairs(cat, idx, np.array([0.0, 123.4, 4000.0]))
    assert np.allclose(R[[0, 1, 2], idx], r) and np.allclose(V[[0, 1, 2], idx], v)
    assert np.allclose(propagate(cat, 123.4)[0], R[1])


def test_walker_shell_does_not_self_conjunct():
    cat = synthetic_catalog(n_sso=0, n_rb=0, n_debris=0, scenarios=0)
    ev = screen(cat, ScreenConfig(horizon_s=3600, threshold_km=20))
    assert ev == []


def test_screen_matches_brute_force_and_has_no_duplicates():
    cat = small_cat(seed=4, scenarios=3)
    D, H = 10.0, 5400.0
    ev = screen(cat, ScreenConfig(horizon_s=H, dt_s=30, threshold_km=D))
    keys = [(e["i"], e["j"], round(e["tca_s"])) for e in ev]
    assert len(keys) == len(set(keys))
    for e in ev[:15]:                     # each reported minimum is a real minimum of that pair
        ref = [m for m in brute_force_min(cat, e["i"], e["j"], H) if abs(m[0] - e["tca_s"]) < 1]
        assert ref and abs(ref[0][1] - e["miss_km"]) < 1e-3
    pairs = {(e["i"], e["j"]) for e in ev}
    rng = np.random.default_rng(0)        # and pairs it did not report have no minimum below D
    n = len(cat["a"])
    for _ in range(40):
        i, j = sorted(rng.choice(n, 2, replace=False))
        if (i, j) not in pairs:
            assert all(d > D for t, d in brute_force_min(cat, i, j, H, dt_s=2.0) if 30 < t < H - 30)


def test_planted_conjunction_is_found_precisely():
    rng = np.random.default_rng(0)
    cat = plant_conjunction(small_cat(), rng, t_ca=1800.0, miss_km=0.2)
    j = len(cat["a"]) - 1
    hits = [e for e in screen(cat, ScreenConfig(horizon_s=3600, threshold_km=2)) if j in (e["i"], e["j"])]
    assert hits and abs(hits[0]["tca_s"] - 1800) < 0.01 and abs(hits[0]["miss_km"] - 0.2) < 1e-3


def test_screen_one_agrees_with_full_screen():
    rng = np.random.default_rng(2)
    cat = plant_conjunction(small_cat(), rng, t_ca=2500.0, miss_km=0.5)
    j = len(cat["a"]) - 1
    full = [e for e in screen(cat, ScreenConfig(horizon_s=3600)) if j in (e["i"], e["j"])]
    one = screen_one(cat, j, ScreenConfig(horizon_s=3600, dt_s=30))
    assert {round(e["tca_s"]) for e in full} == {round(e["tca_s"]) for e in one}


def test_pc_quadrature_closed_form_and_monte_carlo():
    assert abs(pc_2d(np.zeros(2), np.eye(2) * 1e-4, 0.02) / pc_circular_exact(0.01, 0.02) - 1) < 1e-10
    C = np.array([[0.04, 0.01], [0.01, 0.25]]); miss = np.array([0.05, 0.1]); R = 0.02
    p, se = pc_monte_carlo(miss, C, R, n=2_000_000)
    assert abs(pc_2d(miss, C, R) - p) < 4 * se


def test_dilution_region():
    C = np.eye(2) * 1.0                   # 1 km sigma, 10 m miss: the peak needs a much smaller covariance
    assert pc_max(np.array([0.01, 0.0]), C, 0.005)["dilution"]
    C = np.eye(2) * 1e-4                  # 10 m sigma, 300 m miss: more uncertainty would raise Pc
    assert not pc_max(np.array([0.3, 0.0]), C, 0.005)["dilution"]


def _red_event():
    cat = synthetic_catalog()
    for e in screen(cat, ScreenConfig(horizon_s=3 * 3600)):
        if cat["kind"][e["i"]] == "debris":
            e.update(i=e["j"], j=e["i"], r1=e["r2"], v1=e["v2"], r2=e["r1"], v2=e["v1"])
        kinds = (cat["kind"][e["i"]], cat["kind"][e["j"]])
        if kinds[0] == "constellation" and tier(assess(e, kinds)["pc"]) == "red":
            return cat, e, kinds
    pytest.skip("no red event in this catalog")


def test_verified_maneuver_clears_the_threshold():
    cat, e, kinds = _red_event()
    m = plan_maneuver(e, kinds, cat=cat, rescreen_cfg=ScreenConfig(horizon_s=3 * 3600, dt_s=60))
    assert m["needed"] and m["burn"] and m["burn"]["verified"]
    assert m["burn"]["pc_after"] <= 1e-4 and m["burn"]["cw_error_m"] < 5
    after = refine_pair(__import__("orbital.risk", fromlist=["x"]).burned_catalog(
        cat, e["i"], max(0, e["tca_s"] - m["lead_s"]), m["burn"]["dv_ms"]), e["i"], e["j"], e["tca_s"])
    assert after["miss_km"] > e["miss_km"]


def test_cdm_has_required_fields():
    cat, e, kinds = _red_event()
    e["id"] = 0
    text = to_cdm(cat, e, assess(e, kinds))
    kv = dict(l.split("=", 1) for l in text.splitlines() if "=" in l)
    for k in ("CCSDS_CDM_VERS", "TCA", "MISS_DISTANCE", "COLLISION_PROBABILITY", "CR_R", "CN_N"):
        assert k in {x.strip() for x in kv}
    assert text.count("OBJECT                              = OBJECT") == 2


def test_sgp4_catalog_screens():
    sgp4 = pytest.importorskip("sgp4")
    from sgp4.api import WGS72, Satrec
    from sgp4.exporter import export_tle
    lines = []
    for k in range(40):
        s = Satrec()
        s.sgp4init(WGS72, "i", 10000 + k, 27000.0, 1e-5, 0.0, 0.0, 1e-3, (0.3 * k) % (2 * np.pi), np.radians(53 + k % 5),
                   (0.7 * k) % (2 * np.pi), 15.2 * 2 * np.pi / 1440, (0.15 * k) % (2 * np.pi))
        l1, l2 = export_tle(s)
        lines += [f"SAT-{k}", l1, l2]
    cat = from_tles(lines)
    assert len(cat["a"]) == 40 and "satrec" in cat
    R, _ = rv_grid(cat, np.array([0.0, 600.0]))
    assert np.all(np.abs(np.linalg.norm(R, axis=2) - (RE + 500)) < 300)
    ev = screen(cat, ScreenConfig(horizon_s=1800, threshold_km=200))
    assert all(e["miss_km"] <= 200 for e in ev)
